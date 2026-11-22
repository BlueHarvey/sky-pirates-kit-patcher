//! Omega's WARP TO entry must not request a fight-state write.
//!
//! In the verified v24 builds the 18-entry warp flag-offset table has one
//! nonzero entry: Omega, index 15, offset 0x0caf. Zero is the existing "no
//! extra write" sentinel used by every other destination. REMATCH has its
//! own descriptor (also 0x0caf), which is deliberately left unchanged.

use crate::{Bundle, Error, Result};
use sha2::{Digest, Sha256};

// ELF offsets of the u16 WARP TO flag-table entry, not the REMATCH entry.
const PS2_SITES: &[(&str, usize)] = &[
    ("SLUS_209.63", 0x40713e),
    ("SLES_543.56", 0x40c20e),
    ("SLPM_663.20", 0x3fea56),
    ("SLPM_667.50", 0x40f0ee),
];
const OLD: [u8; 2] = [0xaf, 0x0c];
const NEW: [u8; 2] = [0, 0];
const STEAM_SITE: usize = 0x24bd6;
const STEAM_BASE_SHA: [u8; 32] = [
    0xaf, 0x44, 0x36, 0x4e, 0xae, 0xa6, 0x10, 0x95, 0xdd, 0x5c, 0x7e, 0xe6, 0x47, 0x10, 0x3e, 0x90,
    0xd3, 0x8f, 0x8a, 0xce, 0x56, 0x89, 0x72, 0x06, 0x9f, 0x98, 0xb4, 0x96, 0x42, 0xf5, 0x74, 0xa3,
];

fn site(bundle: &Bundle) -> Result<Option<usize>> {
    if bundle.kit_version != 24 {
        return Ok(None);
    }
    PS2_SITES
        .iter()
        .find(|(s, _)| *s == bundle.serial)
        .map(|(_, p)| Some(*p))
        .ok_or_else(|| Error::Bundle(format!("no Omega warp fix for {}", bundle.serial)))
}

/// Called only after the complete v24 program has been verified and the
/// panel overlay applied. The two updates touch disjoint bytes.
pub(crate) fn apply(elf: &mut [u8], bundle: &Bundle) -> Result<()> {
    if let Some(p) = site(bundle)? {
        if elf.get(p..p + 2) != Some(OLD.as_slice()) {
            return Err(Error::Bundle(
                "unexpected Omega warp flag-table entry".into(),
            ));
        }
        elf[p..p + 2].copy_from_slice(&NEW);
    }
    Ok(())
}

/// Reverse only this edit in memory; the caller must then verify the whole
/// restored program against its known v24 hash (including undoing the panel).
pub(crate) fn restore(elf: &mut [u8], bundle: &Bundle) -> Result<bool> {
    if let Some(p) = site(bundle)? {
        if elf.get(p..p + 2) == Some(NEW.as_slice()) {
            elf[p..p + 2].copy_from_slice(&OLD);
            return Ok(true);
        }
    }
    Ok(false)
}

/// The Steam bundle contains the kit's own DLL, so apply the same two-byte
/// edit before install and before computing the install-record hashes.
pub(crate) fn steam(bundle: &mut crate::steam::PcBundle) -> Result<()> {
    if bundle.kit_version != 24 {
        return Ok(());
    }
    let (_, dll) = bundle
        .files
        .iter_mut()
        .find(|(p, _)| p == "SkyPiratesKit/SkyPiratesKit.dll")
        .ok_or_else(|| Error::Bundle("v24 Steam kit DLL missing".into()))?;
    let sha: [u8; 32] = Sha256::digest(&*dll).into();
    if sha != STEAM_BASE_SHA || dll.get(STEAM_SITE..STEAM_SITE + 2) != Some(OLD.as_slice()) {
        return Err(Error::Bundle(
            "unknown v24 Steam kit DLL; Omega fix refused".into(),
        ));
    }
    dll[STEAM_SITE..STEAM_SITE + 2].copy_from_slice(&NEW);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ps2_edit_is_exactly_the_warp_entry_and_reversible() {
        for b in crate::current_bundles().unwrap() {
            let mut elf = vec![0; b.elf_size as usize];
            for (p, bytes) in &b.runs {
                elf[*p as usize..*p as usize + bytes.len()].copy_from_slice(bytes);
            }
            let before = elf.clone();
            let p = site(&b).unwrap().unwrap();
            assert_eq!(&before[p..p + 2], &OLD);
            apply(&mut elf, &b).unwrap();
            let changes: Vec<_> = before
                .iter()
                .zip(&elf)
                .enumerate()
                .filter_map(|(i, (a, b))| (a != b).then_some(i))
                .collect();
            assert_eq!(changes, [p, p + 1]);
            assert!(restore(&mut elf, &b).unwrap());
            assert_eq!(elf, before);
        }
    }

    #[test]
    fn unexpected_ps2_bytes_are_never_overwritten() {
        let b = crate::current_bundles().unwrap().remove(0);
        let mut elf = vec![0x77; b.elf_size as usize];
        assert!(apply(&mut elf, &b).is_err());
        assert!(elf.iter().all(|v| *v == 0x77));
    }

    #[test]
    fn steam_edit_changes_only_two_kit_data_bytes() {
        for (name, bytes) in crate::embedded::EMBEDDED_PC {
            let mut b = crate::steam::PcBundle::parse(name, bytes).unwrap();
            let before = b.files.clone();
            steam(&mut b).unwrap();
            for ((path, old), (_, new)) in before.iter().zip(&b.files) {
                let changes: Vec<_> = old
                    .iter()
                    .zip(new)
                    .enumerate()
                    .filter_map(|(i, (a, b))| (a != b).then_some(i))
                    .collect();
                if path.ends_with("/SkyPiratesKit.dll") {
                    assert_eq!(changes, [STEAM_SITE, STEAM_SITE + 1]);
                } else {
                    assert!(changes.is_empty(), "loader must stay unchanged");
                }
            }
            let mut tampered = crate::steam::PcBundle::parse(name, bytes).unwrap();
            tampered
                .files
                .iter_mut()
                .find(|(p, _)| p.ends_with("/SkyPiratesKit.dll"))
                .unwrap()
                .1[0x1000] ^= 1;
            let kept = tampered.files.clone();
            assert!(steam(&mut tampered).is_err());
            assert_eq!(tampered.files, kept);
        }
    }
}
