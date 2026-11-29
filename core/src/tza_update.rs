//! Attach the Steam v24 updates to the verified kit.

use crate::{Error, Result};

const CODE: &[u8] = include_bytes!("../../bundles/tza-steam-v24-update.spku");
const TRACKER: &[u8] = include_bytes!("../../bundles/tza-steam-v24-rare-game.spku");
const CODE_RVA: u32 = 0x8f000;
const TRACKER_RVA: u32 = 0x91000;
const CODE_FILE_OFFSET: usize = 0x37600;

pub(crate) fn apply(dll: &mut Vec<u8>) -> Result<()> {
    if dll.len() != CODE_FILE_OFFSET {
        return Err(Error::Bundle("unexpected Steam kit size".into()));
    }

    const TEXT_RVA: u32 = 0x1000;
    const TEXT_OFFSET: usize = 0x400;
    let at = |rva: u32| TEXT_OFFSET + (rva - TEXT_RVA) as usize;
    let tracker_code = &TRACKER[16..];
    let tracker_target = |i: usize| {
        u32::from_le_bytes(TRACKER[4 * i..4 * i + 4].try_into().unwrap())
    };
    let tracker_offset = (TRACKER_RVA - CODE_RVA) as usize;
    let extension_size = tracker_offset + tracker_code.len();
    if CODE.len() > tracker_offset
        || !(0..4).all(|i| (TRACKER_RVA..CODE_RVA + extension_size as u32).contains(&tracker_target(i)))
    {
        return Err(Error::Bundle("invalid Steam rare game tracker layout".into()));
    }

    // The existing Omega update checks the entire kit DLL before this code
    // runs. These signatures also keep the extension sites self-checking.
    let branches: &[(u32, &[u8], u8, u32)] = &[
        (0x4147, b"\xe8\x94\x7e\0\0", 0xe8, CODE_RVA),
        (0xc0e1, b"\xc6\x04\x25\xec\x4d\x16\x02\x02\x40\x88\x34\x25\xed\x4d\x16\x02", 0xe9, CODE_RVA + 0x180),
        (0xd794, b"\xe8\xf7\x63\xff\xff", 0xe8, CODE_RVA + 0x2c0),
        (0x7b56, b"\xe8\x85\x56\0\0", 0xe8, CODE_RVA + 0x400),
        (0xd1e0, b"\x40\x53\x41\x55\x41\x56", 0xe9, tracker_target(0)),
        (0xb258, b"\x8b\x05\xa6\xbf\x03\x00\x85\xc0\x74\x1e", 0xe9, tracker_target(1)),
        (0x36ef, b"\x69\xfe\xdc\0\0\0", 0xe8, tracker_target(3)),
        // The compact panel prepares its own chest pixels at 0x3707. Hook
        // its texture upload so that preparation cannot overwrite the map.
        (0x37ad, b"\xe8\x7e\xa5\x00\x00", 0xe8, tracker_target(2)),
    ];
    let tables: &[(u32, u32, u32)] = &[
        (0x3b6c, 0x3b13, 0x200), // Music item count
        (0x3498, 0x2eb9, 0x220), // Open Music Player from More
        (0x2ae0, 0x284b, 0x250), // Render a music item
        (0x345c, 0x33de, 0x290), // Confirm a music item
    ];

    let mut edits: Vec<(usize, &[u8], Vec<u8>)> = Vec::new();
    for &(site, before, opcode, target) in branches {
        let mut after = vec![0x90; before.len()];
        after[0] = opcode;
        let displacement = target as i32 - site as i32 - 5;
        after[1..5].copy_from_slice(&displacement.to_le_bytes());
        edits.push((at(site), before, after));
    }
    let table_before: Vec<_> = tables.iter().map(|(_, old, _)| old.to_le_bytes()).collect();
    for (&(site, _, target), old) in tables.iter().zip(&table_before) {
        edits.push((at(site), old, (CODE_RVA + target).to_le_bytes().to_vec()));
    }
    edits.extend([
        (at(0x18e2), b"\x44\x0f\x44\xc9".as_slice(), vec![0x90; 4]),
        (at(0x2de6), b"\x41\x0f\x44\xc1".as_slice(), vec![0x90; 4]),
        (at(0x38bf), b"\x09".as_slice(), vec![10]), // Include Music and Back
    ]);

    // PE/COFF headers of this verified DLL. Append read/execute code and
    // reserve the music state and the tracker sample in writable .data.
    let pe = u32::from_le_bytes(dll[0x3c..0x40].try_into().unwrap()) as usize;
    let optional = pe + 24;
    let section = 0x2f8;
    let raw_size = (extension_size as u32).next_multiple_of(0x200);
    if dll.get(section..section + 40) != Some(&[0; 40])
        || dll.get(pe + 6..pe + 8) != Some(&[6, 0])
        || dll.get(0x260..0x264) != Some(&0x54c30u32.to_le_bytes())
        || dll.get(optional + 56..optional + 60) != Some(&CODE_RVA.to_le_bytes())
        || raw_size > 0x4000
    {
        return Err(Error::Bundle("unexpected Steam kit PE headers".into()));
    }
    for (offset, before, _) in &edits {
        if dll.get(*offset..*offset + before.len()) != Some(*before) {
            return Err(Error::Bundle(format!("unexpected Steam kit bytes at {offset:#x}")));
        }
    }
    for (offset, _, after) in edits {
        dll[offset..offset + after.len()].copy_from_slice(&after);
    }

    dll[pe + 6..pe + 8].copy_from_slice(&7u16.to_le_bytes());
    dll[optional + 4..optional + 8].copy_from_slice(&(0x23c00 + raw_size).to_le_bytes());
    let image_size = CODE_RVA + (extension_size as u32).next_multiple_of(0x1000);
    dll[optional + 56..optional + 60].copy_from_slice(&image_size.to_le_bytes());
    dll[0x260..0x264].copy_from_slice(&0x54c50u32.to_le_bytes());
    dll[section..section + 8].copy_from_slice(b".spkfix\0");
    for (at, value) in [
        (8, extension_size as u32),
        (12, CODE_RVA),
        (16, raw_size),
        (20, CODE_FILE_OFFSET as u32),
        (36, 0x60000020), // CNT_CODE | MEM_EXECUTE | MEM_READ
    ] {
        dll[section + at..section + at + 4].copy_from_slice(&value.to_le_bytes());
    }
    dll.extend_from_slice(CODE);
    dll.resize(CODE_FILE_OFFSET + tracker_offset, 0);
    dll.extend_from_slice(tracker_code);
    dll.resize(CODE_FILE_OFFSET + raw_size as usize, 0);
    Ok(())
}
