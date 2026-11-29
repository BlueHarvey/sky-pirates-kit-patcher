//! Sky Pirates Kit disc patcher core.
//!
//! A disc image is identified by the SHA-256 of its boot ELF (named by
//! SYSTEM.CNF's BOOT2 line). An embedded bundle for that ELF holds only the
//! bytes the kit changes; the patcher copies the image, writes those bytes
//! into the boot ELF's extent. The v24 program is hash-verified before its
//! embedded panel overlay is applied, and the final program is read back
//! and verified. Nothing else on the disc changes.

use sha2::{Digest, Sha256};
use std::fmt;
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::Path;

mod embedded {
    include!(concat!(env!("OUT_DIR"), "/bundles.rs"));
}

mod music;
mod omega;
mod panel;
pub mod steam;
mod tza_update;

const SECTOR: u64 = 2048;
const COPY_CHUNK: usize = 8 << 20;

#[derive(Debug)]
pub enum Error {
    Io(io::Error),
    Disc(String),
    Bundle(String),
    Refused(String),
}

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        match self {
            Error::Io(e) => write!(f, "file error: {e}"),
            Error::Disc(m) => write!(f, "not a usable disc image: {m}"),
            Error::Bundle(m) => write!(f, "damaged patch bundle: {m}"),
            Error::Refused(m) => write!(f, "{m}"),
        }
    }
}

impl std::error::Error for Error {}

impl From<io::Error> for Error {
    fn from(e: io::Error) -> Self {
        Error::Io(e)
    }
}

pub type Result<T> = std::result::Result<T, Error>;

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// One kit release for one edition.
#[derive(Clone, Debug)]
pub struct Bundle {
    pub file: String,
    pub kit_version: u16,
    /// Boot ELF name, e.g. SLUS_209.63.
    pub serial: String,
    pub name: String,
    pub notes: String,
    pub elf_size: u32,
    pub original_elf_sha: [u8; 32],
    pub patched_elf_sha: [u8; 32],
    pub original_iso_sha: [u8; 32],
    pub patched_iso_sha: [u8; 32],
    pub runs: Vec<(u32, Vec<u8>)>,
}

struct Cursor<'a> {
    data: &'a [u8],
    pos: usize,
}

impl<'a> Cursor<'a> {
    fn take(&mut self, n: usize) -> Result<&'a [u8]> {
        let end = self.pos.checked_add(n).filter(|&e| e <= self.data.len());
        let end = end.ok_or_else(|| Error::Bundle("truncated".into()))?;
        let s = &self.data[self.pos..end];
        self.pos = end;
        Ok(s)
    }
    fn u16(&mut self) -> Result<u16> {
        Ok(u16::from_le_bytes(self.take(2)?.try_into().unwrap()))
    }
    fn u32(&mut self) -> Result<u32> {
        Ok(u32::from_le_bytes(self.take(4)?.try_into().unwrap()))
    }
    fn digest(&mut self) -> Result<[u8; 32]> {
        Ok(self.take(32)?.try_into().unwrap())
    }
    fn string(&mut self) -> Result<String> {
        let n = self.u16()? as usize;
        String::from_utf8(self.take(n)?.to_vec()).map_err(|_| Error::Bundle("bad text".into()))
    }
}

impl Bundle {
    pub fn parse(file: &str, data: &[u8]) -> Result<Bundle> {
        let mut c = Cursor { data, pos: 0 };
        if c.take(4)? != b"SPKB" {
            return Err(Error::Bundle(format!("{file}: wrong magic")));
        }
        if c.u16()? != 1 {
            return Err(Error::Bundle(format!("{file}: unknown format")));
        }
        let kit_version = c.u16()?;
        let serial = c.string()?;
        let name = c.string()?;
        let notes = c.string()?;
        let elf_size = c.u32()?;
        let original_elf_sha = c.digest()?;
        let patched_elf_sha = c.digest()?;
        let original_iso_sha = c.digest()?;
        let patched_iso_sha = c.digest()?;
        let count = c.u32()?;
        let mut runs = Vec::with_capacity(count as usize);
        for _ in 0..count {
            let offset = c.u32()?;
            let len = c.u32()? as usize;
            if offset as u64 + len as u64 > elf_size as u64 {
                return Err(Error::Bundle(format!("{file}: run outside the ELF")));
            }
            runs.push((offset, c.take(len)?.to_vec()));
        }
        if c.pos != data.len() {
            return Err(Error::Bundle(format!("{file}: trailing bytes")));
        }
        Ok(Bundle {
            file: file.to_string(),
            kit_version,
            serial,
            name,
            notes,
            elf_size,
            original_elf_sha,
            patched_elf_sha,
            original_iso_sha,
            patched_iso_sha,
            runs,
        })
    }

    /// Bytes the kit adds or changes.
    pub fn changed_bytes(&self) -> usize {
        self.runs.iter().map(|(_, r)| r.len()).sum()
    }
}

/// Every bundle built into this program, newest kit version first.
pub fn bundles() -> Result<Vec<Bundle>> {
    let mut v = embedded::EMBEDDED
        .iter()
        .map(|(name, data)| Bundle::parse(name, data))
        .collect::<Result<Vec<_>>>()?;
    v.sort_by(|a, b| {
        b.kit_version
            .cmp(&a.kit_version)
            .then(a.serial.cmp(&b.serial))
    });
    Ok(v)
}

/// What the patcher installs: the newest bundle of each supported disc, by
/// boot file name. Older bundles stay built in so that images already
/// patched with them are recognised and refused by name.
pub fn current_bundles() -> Result<Vec<Bundle>> {
    let mut v: Vec<Bundle> = Vec::new();
    for b in bundles()? {
        if !v.iter().any(|c| c.original_elf_sha == b.original_elf_sha) {
            v.push(b);
        }
    }
    v.sort_by(|a, b| a.serial.cmp(&b.serial));
    Ok(v)
}

/// Whether this release installs the enlarged PS2 chest panel for a bundle.
pub fn enlarged_panel_available(bundle: &Bundle) -> Result<bool> {
    Ok(panel::find(bundle)?.is_some())
}

fn read_at(f: &mut File, offset: u64, len: usize) -> Result<Vec<u8>> {
    f.seek(SeekFrom::Start(offset))?;
    let mut buf = vec![0u8; len];
    f.read_exact(&mut buf)
        .map_err(|_| Error::Disc("the file ends early".into()))?;
    Ok(buf)
}

fn both_endian(d: &[u8], at: usize) -> Result<u32> {
    let le = u32::from_le_bytes(d[at..at + 4].try_into().unwrap());
    let be = u32::from_be_bytes(d[at + 4..at + 8].try_into().unwrap());
    if le != be {
        return Err(Error::Disc("inconsistent ISO9660 record".into()));
    }
    Ok(le)
}

/// Where the boot ELF sits in a disc image.
#[derive(Clone, Debug)]
pub struct BootElf {
    pub name: String,
    pub offset: u64,
    pub size: u32,
}

/// Finds the boot ELF named by SYSTEM.CNF in the root directory.
pub fn find_boot_elf(f: &mut File) -> Result<BootElf> {
    let pvd = read_at(f, 16 * SECTOR, SECTOR as usize)?;
    if &pvd[..7] != b"\x01CD001\x01" {
        return Err(Error::Disc(
            "no ISO9660 primary volume descriptor (is this a PS2 .iso?)".into(),
        ));
    }
    let root_lba = both_endian(&pvd, 158)? as u64;
    let root_len = both_endian(&pvd, 166)? as usize;
    if root_len > 1 << 20 {
        return Err(Error::Disc("root directory too large".into()));
    }
    let root = read_at(f, root_lba * SECTOR, root_len)?;
    let mut files = Vec::new();
    let mut pos = 0usize;
    while pos < root.len() {
        let size = root[pos] as usize;
        if size == 0 {
            pos = (pos / SECTOR as usize + 1) * SECTOR as usize;
            continue;
        }
        if size < 34 || pos + size > root.len() || 33 + root[pos + 32] as usize > size {
            return Err(Error::Disc("damaged root directory".into()));
        }
        let rec = &root[pos..pos + size];
        let name = String::from_utf8_lossy(&rec[33..33 + rec[32] as usize]).to_string();
        if rec[25] & 0x02 == 0 {
            let base = name.split(';').next().unwrap_or("").to_ascii_uppercase();
            files.push((
                base,
                both_endian(rec, 2)? as u64 * SECTOR,
                both_endian(rec, 10)?,
            ));
        }
        pos += size;
    }
    let lookup = |n: &str| files.iter().find(|(name, _, _)| name == n).cloned();
    let (_, cnf_at, cnf_len) = lookup("SYSTEM.CNF")
        .ok_or_else(|| Error::Disc("no SYSTEM.CNF (not a PS2 game disc)".into()))?;
    if cnf_len > 4096 {
        return Err(Error::Disc("SYSTEM.CNF too large".into()));
    }
    let cnf = String::from_utf8_lossy(&read_at(f, cnf_at, cnf_len as usize)?).to_string();
    let boot = cnf
        .lines()
        .find(|l| {
            l.replace(' ', "")
                .to_ascii_uppercase()
                .starts_with("BOOT2=")
        })
        .ok_or_else(|| Error::Disc("SYSTEM.CNF has no BOOT2 line".into()))?;
    let name = boot
        .rsplit(|c| c == '\\' || c == ':')
        .next()
        .unwrap_or("")
        .split(';')
        .next()
        .unwrap_or("")
        .trim()
        .to_ascii_uppercase();
    let (_, offset, size) = lookup(&name)
        .ok_or_else(|| Error::Disc(format!("boot file {name} not in the root directory")))?;
    Ok(BootElf { name, offset, size })
}

/// What a disc image is, as far as the kit is concerned.
#[derive(Clone, Debug)]
pub enum DiscState {
    /// An unmodified disc the kit supports: the newest matching bundle.
    Supported(Bundle),
    /// A verified v24 disc that can receive the latest updates in a new copy.
    Upgradeable(Bundle),
    /// A disc that already carries this kit release.
    AlreadyPatched(Bundle),
    /// A PS2 disc the kit does not know.
    Unknown,
}

#[derive(Clone, Debug)]
pub struct Disc {
    pub boot: BootElf,
    pub elf_sha: [u8; 32],
    pub state: DiscState,
    /// The input already has the 1.5x panel, including the separate installer's output.
    pub enlarged_chest_panel: bool,
}

pub fn inspect(path: &Path) -> Result<Disc> {
    let mut f = File::open(path)?;
    let boot = find_boot_elf(&mut f)?;
    let elf = read_at(&mut f, boot.offset, boot.size as usize)?;
    let elf_sha: [u8; 32] = Sha256::digest(&elf).into();
    let all = bundles()?;
    let mut enlarged_chest_panel = false;
    let state = if let Some(b) = all.iter().find(|b| b.original_elf_sha == elf_sha) {
        DiscState::Supported(b.clone())
    } else if let Some(b) = all.iter().find(|b| b.patched_elf_sha == elf_sha) {
        if enlarged_panel_available(b)? {
            DiscState::Upgradeable(b.clone())
        } else {
            DiscState::AlreadyPatched(b.clone())
        }
    } else {
        let mut state = DiscState::Unknown;
        for b in all
            .iter()
            .filter(|b| b.serial == boot.name && b.elf_size == boot.size)
        {
            if let Some(p) = panel::find(b)? {
                if p.is_applied(&elf) {
                    enlarged_chest_panel = true;
                    state = DiscState::Upgradeable(b.clone());
                    break;
                }
                let mut restored = elf.clone();
                let has_tracker = panel::find_tracker(b)?.restore_extension(&mut restored);
                if !has_tracker {
                    panel::restore_previous_tracker(&mut restored, b)?;
                }
                let has_area_music = panel::AreaMusic::find(b)?.restore(&mut restored);
                if !has_area_music {
                    panel::AreaMusic::restore_previous(&mut restored, b)?;
                }
                if !omega::restore(&mut restored, b)? {
                    continue;
                }
                if p.is_applied(&restored) {
                    enlarged_chest_panel = true;
                    state = if has_tracker && has_area_music {
                        DiscState::AlreadyPatched(b.clone())
                    } else {
                        DiscState::Upgradeable(b.clone())
                    };
                    break;
                }
                if music::restore(&mut restored, b)? && p.is_applied(&restored) {
                    enlarged_chest_panel = true;
                    state = DiscState::Upgradeable(b.clone());
                    break;
                }
            }
        }
        state
    };
    Ok(Disc {
        boot,
        elf_sha,
        state,
        enlarged_chest_panel,
    })
}

/// Result of a successful patch.
#[derive(Clone, Debug)]
pub struct Report {
    pub bundle: Bundle,
    /// The input image matches the original reference dump.
    pub reference_dump: bool,
    pub enlarged_chest_panel: bool,
    pub output_bytes: u64,
}

/// Copies `input` to `output` and installs the kit. `progress(done, total)`
/// is called while copying. The output must not exist yet; it is removed
/// again if anything fails.
pub fn patch(input: &Path, output: &Path, mut progress: impl FnMut(u64, u64)) -> Result<Report> {
    if output.exists() {
        return Err(Error::Refused(format!(
            "{} already exists; choose a new file name",
            output.display()
        )));
    }
    let disc = inspect(input)?;
    let bundle = match disc.state {
        DiscState::Supported(b) | DiscState::Upgradeable(b) => b,
        DiscState::AlreadyPatched(_) => {
            return Err(Error::Refused(
                "this disc already has Sky Pirates Kit; use your original disc".into(),
            ));
        }
        DiscState::Unknown => {
            return Err(Error::Refused(format!(
                "unsupported disc: boot file {} with SHA-256 {} is not a known original FFXII disc",
                disc.boot.name,
                hex(&disc.elf_sha)
            )))
        }
    };
    if bundle.elf_size != disc.boot.size {
        return Err(Error::Bundle("boot ELF size differs".into()));
    }
    // Only remove an output that this call actually created. In particular,
    // a create_new race must never delete somebody else's existing file.
    let mut dst = OpenOptions::new()
        .write(true)
        .read(true)
        .create_new(true)
        .open(output)?;
    let result = write_patched(input, &mut dst, &disc.boot, &bundle, &mut progress);
    drop(dst);
    if result.is_err() {
        let _ = std::fs::remove_file(output);
    }
    result
}

fn write_patched(
    input: &Path,
    dst: &mut File,
    boot: &BootElf,
    bundle: &Bundle,
    progress: &mut impl FnMut(u64, u64),
) -> Result<Report> {
    let mut src = File::open(input)?;
    let total = src.metadata()?.len();
    let mut hasher = Sha256::new();
    let mut buf = vec![0u8; COPY_CHUNK];
    let mut done = 0u64;
    progress(0, total);
    loop {
        let n = src.read(&mut buf)?;
        if n == 0 {
            break;
        }
        hasher.update(&buf[..n]);
        dst.write_all(&buf[..n])?;
        done += n as u64;
        progress(done, total);
    }
    if done != total {
        return Err(Error::Disc("the input changed while copying".into()));
    }
    let input_sha: [u8; 32] = hasher.finalize().into();
    // Verify the actual copied boot program before applying either stage.
    let mut elf = read_at(dst, boot.offset, boot.size as usize)?;
    let copied_sha: [u8; 32] = Sha256::digest(&elf).into();
    if copied_sha == bundle.original_elf_sha {
        for (offset, bytes) in &bundle.runs {
            let start = *offset as usize;
            elf[start..start + bytes.len()].copy_from_slice(bytes);
        }
    } else if copied_sha != bundle.patched_elf_sha {
        // Earlier panel, Omega and music updates are valid upgrade inputs.
        // Undo known updates only in RAM, then require the complete base hash.
        let _ = omega::restore(&mut elf, bundle)?;
        let _ = music::restore(&mut elf, bundle)?;
        if let Some(p) = panel::find(bundle)? {
            if !panel::find_tracker(bundle)?.restore_extension(&mut elf) {
                panel::restore_previous_tracker(&mut elf, bundle)?;
            }
            if !panel::AreaMusic::find(bundle)?.restore(&mut elf) {
                panel::AreaMusic::restore_previous(&mut elf, bundle)?;
            }
            p.restore(&mut elf)?;
        }
    }
    let base_sha: [u8; 32] = Sha256::digest(&elf).into();
    if base_sha != bundle.patched_elf_sha {
        return Err(Error::Refused(format!(
            "verification failed: the boot ELF hash {} is not the verified kit's {}",
            hex(&base_sha),
            hex(&bundle.patched_elf_sha)
        )));
    }
    let overlay = panel::find(bundle)?;
    if let Some(p) = &overlay {
        p.apply(&mut elf)?;
    }
    omega::apply(&mut elf, bundle)?;
    if overlay.is_some() {
        panel::AreaMusic::find(bundle)?.apply(&mut elf)?;
        panel::find_tracker(bundle)?.apply_extension(&mut elf)?;
    }
    let expected: [u8; 32] = Sha256::digest(&elf).into();
    dst.seek(SeekFrom::Start(boot.offset))?;
    dst.write_all(&elf)?;
    dst.flush()?;
    dst.sync_all()?;
    let got: [u8; 32] = Sha256::digest(read_at(dst, boot.offset, boot.size as usize)?).into();
    if got != expected {
        return Err(Error::Refused(
            "the output boot program failed read-back verification".into(),
        ));
    }
    Ok(Report {
        bundle: bundle.clone(),
        reference_dump: input_sha == bundle.original_iso_sha,
        enlarged_chest_panel: overlay.is_some(),
        output_bytes: total,
    })
}

/// A suggested output name next to the input.
pub fn suggested_output(input: &Path, _bundle: &Bundle) -> std::path::PathBuf {
    let stem = input
        .file_stem()
        .map(|s| s.to_string_lossy().to_string())
        .unwrap_or_default();
    input.with_file_name(format!("{stem} (Sky Pirates Kit).iso"))
}
