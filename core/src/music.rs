//! Recognize the first field music update for upgrades from patcher v0.12.

use crate::{Bundle, Error, Result};

struct Ps2Layout {
    serial: &'static str,
    segment: u32,
    count: u32,
    action: u32,
    poll: u32,
    action_branch: u32,
    count_with_music: u16,
}

// Addresses in the kit's ELF load segment. The action and poll addresses
// identify the original "li v1, 0x49" (Unused Map) instructions.
const PS2: &[Ps2Layout] = &[
    Ps2Layout {
        serial: "SLUS_209.63", segment: 0x59f000, count: 0x5a16e0,
        action: 0x5a2628, poll: 0x5a17dc, action_branch: 0x1443fedc, count_with_music: 9,
    },
    Ps2Layout {
        serial: "SLES_543.56", segment: 0x5a3000, count: 0x5a56e0,
        action: 0x5a6628, poll: 0x5a57dc, action_branch: 0x1443fedc, count_with_music: 9,
    },
    Ps2Layout {
        serial: "SLPM_663.20", segment: 0x5da000, count: 0x5dc6f0,
        action: 0x5dd634, poll: 0x5dc7ec, action_branch: 0x1443fefe, count_with_music: 9,
    },
    Ps2Layout {
        serial: "SLPM_667.50", segment: 0x5a2000, count: 0x5a4cc0,
        action: 0x5a5c48, poll: 0x5a4dbc, action_branch: 0x1443fed3, count_with_music: 10,
    },
];

fn change(elf: &mut [u8], bundle: &Bundle, reverse: bool) -> Result<bool> {
    if bundle.kit_version != 24 {
        return Ok(false);
    }
    let layout = PS2
        .iter()
        .find(|layout| layout.serial == bundle.serial)
        .ok_or_else(|| Error::Bundle(format!("missing PS2 music layout for {}", bundle.serial)))?;
    // The v24 payload is the largest bundle run, starting at its ELF load offset.
    let segment_offset = bundle
        .runs
        .iter()
        .max_by_key(|(_, data)| data.len())
        .ok_or_else(|| Error::Bundle("missing PS2 kit segment".into()))?
        .0 as usize;
    let current_map = layout.segment + if layout.serial == "SLPM_663.20" { 8 } else { 0 };

    // Returning the full item count frees the old map-call instruction at
    // count+8. Use that word to remember the map which queued the song. It's
    // written before starting the request and read only while a song is pending.
    let queued_map = layout.count + 8;
    let high = (queued_map + 0x8000) >> 16;
    let low = queued_map & 0xffff;
    let load_map_high = 0x3c030000 | high; // lui v1, high
    let words = [
        (layout.count, 0x27bdfff0, 0x03e00008), // jr ra
        (layout.count + 4, 0xffbf0000, 0x24020000 | u32::from(layout.count_with_music)),
        (queued_map, 0x0c000000 | (current_map >> 2), 0),
        (layout.action, 0x24030049, load_map_high),
        (layout.action + 4, layout.action_branch, 0xac620000 | low), // sw v0, low(v1)
        // The kit's four-instruction current-map helper writes only v0.
        // Load the high part in its jal delay slot.
        (layout.poll - 4, 0, load_map_high),
        (layout.poll, 0x24030049, 0x8c630000 | low), // lw v1, low(v1)
    ];
    let offset = |address| segment_offset + (address - layout.segment) as usize;
    for (address, old, new) in words {
        let pos = offset(address);
        let expected = if reverse { new } else { old };
        if elf.get(pos..pos + 4) != Some(expected.to_le_bytes().as_slice()) {
            if reverse {
                return Ok(false);
            }
            return Err(Error::Bundle(format!("unexpected PS2 music instruction at {address:#x}")));
        }
    }
    for (address, old, new) in words {
        let pos = offset(address);
        let replacement = if reverse { old } else { new };
        elf[pos..pos + 4].copy_from_slice(&replacement.to_le_bytes());
    }
    Ok(true)
}

/// Recreate the legacy music changes for compatibility tests.
#[cfg(test)]
pub(crate) fn apply(elf: &mut [u8], bundle: &Bundle) -> Result<()> {
    change(elf, bundle, false).map(|_| ())
}

/// Remove the legacy music changes before checking the whole program hash.
pub(crate) fn restore(elf: &mut [u8], bundle: &Bundle) -> Result<bool> {
    change(elf, bundle, true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_ps2_music_editions_validate_and_round_trip() {
        for bundle in crate::current_bundles().unwrap() {
            let mut elf = vec![0; bundle.elf_size as usize];
            for (offset, data) in &bundle.runs {
                let start = *offset as usize;
                elf[start..start + data.len()].copy_from_slice(data);
            }
            let base = elf.clone();
            assert!(!restore(&mut elf, &bundle).unwrap());
            apply(&mut elf, &bundle).unwrap();
            assert_ne!(elf, base);
            assert!(apply(&mut elf, &bundle).is_err());
            assert!(restore(&mut elf, &bundle).unwrap());
            assert_eq!(elf, base);
        }
    }
}
