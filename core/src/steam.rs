//! The Steam and GOG versions of FINAL FANTASY XII THE ZODIAC AGE (Windows x64).
//!
//! Unlike a disc image the PC game is changed in place, so this module
//! adds exactly the kit's files and takes exactly those away again:
//!
//! - Choose the game folder or its `x64` subfolder containing `FFXII_TZA.exe`.
//! - A build of the game is recognised by the SHA-256 of FFXII_TZA.exe. A PC
//!   bundle (`.spkw`) lists the builds its kit was tested on and holds the
//!   kit's files: the loader `dinput8.dll` and `SkyPiratesKit\SkyPiratesKit.dll`.
//! - Install refuses a build no bundle lists and never replaces a file
//!   (another mod's `dinput8.dll`, for example). It writes each file as a new
//!   file, reads it back, and records it with its SHA-256 in
//!   `x64\SkyPiratesKit\installed.txt`; if anything fails, what it wrote is
//!   removed again.
//! - Uninstall removes the recorded files whose content is still what was
//!   installed, the files the kit itself writes (its log), the record, and
//!   the kit's folder if that is then empty. A recorded file changed since is
//!   kept and reported. Nothing else in the game folder is touched.

use crate::{hex, Cursor, Error, Result};
use sha2::{Digest, Sha256};
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};

pub const STEAM_APP_ID: u32 = 595520;
const GOG_GAME_ID: &str = "1103209100";
pub const PROGRAM: &str = "FFXII_TZA.exe";
pub const DEFAULT_INSTALL_DIR: &str = "FINAL FANTASY XII THE ZODIAC AGE";
pub const KIT_FOLDER: &str = "SkyPiratesKit";
pub const RECORD: &str = "SkyPiratesKit/installed.txt";
/// Files the kit itself writes while the game runs; uninstall removes them.
pub const KIT_WRITES: &[&str] = &[
    "SkyPiratesKit/SkyPiratesKit.log",
    "SkyPiratesKit/capture.bmp",
    "SkyPiratesKit/progress.txt",
    "SkyPiratesKit/settings.txt",
];

/// One kit release for the PC game.
#[derive(Clone, Debug)]
pub struct PcBundle {
    pub file: String,
    pub kit_version: u16,
    pub name: String,
    pub notes: String,
    /// SHA-256 of FFXII_TZA.exe and a label, per tested build.
    pub builds: Vec<([u8; 32], String)>,
    /// Path inside the x64 folder ('/'-separated) and content, loader first.
    pub files: Vec<(String, Vec<u8>)>,
}

/// A path inside the x64 folder: relative, '/'-separated, no `.` or `..`,
/// at most two parts, nothing a Windows file name cannot hold.
fn valid_path(rel: &str) -> bool {
    let parts: Vec<&str> = rel.split('/').collect();
    !rel.is_empty()
        && parts.len() <= 2
        && parts.iter().all(|p| {
            !p.is_empty()
                && *p != "."
                && *p != ".."
                && !p.ends_with('.')
                && !p.ends_with(' ')
                && !p.chars().any(|c| c < ' ' || "<>:\"\\|?*".contains(c))
        })
}

impl PcBundle {
    /// Format (little-endian): magic `SPKW`, u16 format (1), u16 kit version,
    /// str name, str notes, u32 build count, per build 32-byte SHA-256 of
    /// FFXII_TZA.exe and str label, u32 file count, per file str path and
    /// u32 length + bytes. str = u16 length + UTF-8.
    pub fn parse(file: &str, data: &[u8]) -> Result<PcBundle> {
        let mut c = Cursor { data, pos: 0 };
        if c.take(4)? != b"SPKW" {
            return Err(Error::Bundle(format!("{file}: wrong magic")));
        }
        if c.u16()? != 1 {
            return Err(Error::Bundle(format!("{file}: unknown format")));
        }
        let kit_version = c.u16()?;
        let name = c.string()?;
        let notes = c.string()?;
        let mut builds = Vec::new();
        for _ in 0..c.u32()? {
            builds.push((c.digest()?, c.string()?));
        }
        let mut files: Vec<(String, Vec<u8>)> = Vec::new();
        for _ in 0..c.u32()? {
            let path = c.string()?;
            if !valid_path(&path) || files.iter().any(|(p, _)| p.eq_ignore_ascii_case(&path)) || path == RECORD {
                return Err(Error::Bundle(format!("{file}: bad file path {path:?}")));
            }
            let len = c.u32()? as usize;
            files.push((path, c.take(len)?.to_vec()));
        }
        if c.pos != data.len() {
            return Err(Error::Bundle(format!("{file}: trailing bytes")));
        }
        if files.is_empty() {
            return Err(Error::Bundle(format!("{file}: no files")));
        }
        Ok(PcBundle { file: file.to_string(), kit_version, name, notes, builds, files })
    }

    pub fn bytes(&self) -> usize {
        self.files.iter().map(|(_, b)| b.len()).sum()
    }

    /// GOG v2 ships the exact Steam 1.0.4.0 program. Store metadata is used
    /// for display only. The program hash determines support for both.
    pub fn display_name(&self, x64: Option<&Path>) -> String {
        if self.file != "tza-steam-v24.spkw" {
            return self.name.clone();
        }
        let store = match x64 {
            Some(dir) if dir.parent().is_some_and(|root| {
                root.join(format!("goggame-{GOG_GAME_ID}.info")).is_file()
            }) || dir.join("Galaxy64.dll").is_file() => "GOG",
            Some(dir) if dir.join("steam_api64.dll").is_file() => "Steam",
            _ => "Steam & GOG",
        };
        format!("{DEFAULT_INSTALL_DIR} ({store})")
    }

    fn build_of(&self, sha: &[u8; 32]) -> Option<&str> {
        self.builds.iter().find(|(s, _)| s == sha).map(|(_, l)| l.as_str())
    }
}

/// Every PC bundle built into this program, newest kit first.
pub fn pc_bundles() -> Result<Vec<PcBundle>> {
    let mut v = crate::embedded::EMBEDDED_PC
        .iter()
        .map(|(name, data)| PcBundle::parse(name, data))
        .collect::<Result<Vec<_>>>()?;
    for bundle in &mut v {
        crate::omega::steam(bundle)?;
        if bundle.kit_version == 24 {
            let (_, dll) = bundle
                .files
                .iter_mut()
                .find(|(path, _)| path == "SkyPiratesKit/SkyPiratesKit.dll")
                .ok_or_else(|| Error::Bundle("Steam kit DLL missing".into()))?;
            crate::tza_update::apply(dll)?;
        }
    }
    v.sort_by(|a, b| b.kit_version.cmp(&a.kit_version));
    Ok(v)
}

/// The x64 folder (the one holding FFXII_TZA.exe) of a chosen folder: the
/// game folder itself or its x64 folder.
pub fn program_folder(chosen: &Path) -> Result<PathBuf> {
    for folder in [chosen.join("x64"), chosen.to_path_buf()] {
        if folder.join(PROGRAM).is_file() {
            return Ok(folder);
        }
    }
    Err(Error::Refused(format!(
        "no x64\\{PROGRAM} in {}: choose the Steam or GOG game folder or its x64 subfolder",
        chosen.display()
    )))
}

/// What the install record says.
#[derive(Clone, Debug)]
pub struct Installed {
    pub kit_version: u16,
    pub files: Vec<(String, [u8; 32])>,
}

fn sha256(bytes: &[u8]) -> [u8; 32] {
    Sha256::digest(bytes).into()
}

fn record_text(kit_version: u16, files: &[(String, Vec<u8>)]) -> String {
    let mut s = String::from(
        "Sky Pirates Kit install record. Remove the kit with the Sky Pirates Kit Patcher (Uninstall).\r\n",
    );
    s.push_str(&format!("kit {kit_version}\r\n"));
    for (rel, bytes) in files {
        s.push_str(&format!("file {} {rel}\r\n", hex(&sha256(bytes))));
    }
    s
}

fn parse_digest(text: &str) -> Option<[u8; 32]> {
    if text.len() != 64 {
        return None;
    }
    let mut out = [0u8; 32];
    for (i, b) in out.iter_mut().enumerate() {
        *b = u8::from_str_radix(text.get(i * 2..i * 2 + 2)?, 16).ok()?;
    }
    Some(out)
}

/// The install record in an x64 folder, if there is one.
pub fn read_record(folder: &Path) -> Result<Option<Installed>> {
    let text = match fs::read_to_string(folder.join(RECORD)) {
        Ok(t) => t,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(e) => return Err(e.into()),
    };
    let bad = || Error::Refused(format!("the install record {RECORD} is damaged; nothing was changed"));
    let mut kit_version = None;
    let mut files = Vec::new();
    for line in text.lines().skip(1) {
        if let Some(v) = line.strip_prefix("kit ") {
            kit_version = Some(v.trim().parse::<u16>().map_err(|_| bad())?);
        } else if let Some(rest) = line.strip_prefix("file ") {
            let (digest, rel) = rest.split_once(' ').ok_or_else(bad)?;
            let digest = parse_digest(digest).ok_or_else(bad)?;
            if !valid_path(rel) || rel == RECORD {
                return Err(bad());
            }
            files.push((rel.to_string(), digest));
        } else if !line.trim().is_empty() {
            return Err(bad());
        }
    }
    Ok(Some(Installed { kit_version: kit_version.ok_or_else(bad)?, files }))
}

#[derive(Clone, Debug)]
pub enum GameState {
    /// A build the newest bundle was tested on: the bundle and the build label.
    Supported(PcBundle, String),
    /// A build no bundle lists.
    Unknown,
}

#[derive(Clone, Debug)]
pub struct Game {
    /// The x64 folder.
    pub folder: PathBuf,
    pub program_sha: [u8; 32],
    pub state: GameState,
    pub installed: Option<Installed>,
}

pub fn inspect_with(chosen: &Path, bundles: &[PcBundle]) -> Result<Game> {
    let folder = program_folder(chosen)?;
    let program_sha = sha256(&fs::read(folder.join(PROGRAM))?);
    let state = bundles
        .iter()
        .find_map(|b| b.build_of(&program_sha).map(|l| GameState::Supported(b.clone(), l.to_string())))
        .unwrap_or(GameState::Unknown);
    let installed = read_record(&folder)?;
    Ok(Game { folder, program_sha, state, installed })
}

pub fn inspect(chosen: &Path) -> Result<Game> {
    inspect_with(chosen, &pc_bundles()?)
}

#[derive(Clone, Debug)]
pub struct InstallReport {
    pub kit_version: u16,
    pub build: String,
    pub folder: PathBuf,
    pub files: Vec<String>,
}

fn write_new(path: &Path, bytes: &[u8], written: &mut Vec<PathBuf>) -> Result<()> {
    let mut f = fs::OpenOptions::new().write(true).create_new(true).open(path)?;
    written.push(path.to_path_buf());
    f.write_all(bytes)?;
    f.sync_all()?;
    drop(f);
    if fs::read(path)? != bytes {
        return Err(Error::Refused(format!("verification failed: {} reads back differently", path.display())));
    }
    Ok(())
}

fn write_all(folder: &Path, bundle: &PcBundle, written: &mut Vec<PathBuf>, made: &mut Vec<PathBuf>) -> Result<()> {
    for (rel, bytes) in &bundle.files {
        let path = folder.join(rel);
        if let Some(parent) = path.parent() {
            if !parent.exists() {
                fs::create_dir(parent)?;
                made.push(parent.to_path_buf());
            }
        }
        write_new(&path, bytes, written)?;
    }
    write_new(&folder.join(RECORD), record_text(bundle.kit_version, &bundle.files).as_bytes(), written)
}

pub fn install_with(chosen: &Path, bundles: &[PcBundle]) -> Result<InstallReport> {
    let game = inspect_with(chosen, bundles)?;
    if game.installed.is_some() {
        return Err(Error::Refused(
            "Sky Pirates Kit is already installed in this game folder; uninstall it first".into(),
        ));
    }
    let (bundle, build) = match game.state {
        GameState::Supported(b, l) => (b, l),
        GameState::Unknown => {
            return Err(Error::Refused(format!(
                "this game version is not supported: {PROGRAM} has SHA-256 {}, which no kit release was tested on",
                hex(&game.program_sha)
            )))
        }
    };
    for (rel, _) in &bundle.files {
        if game.folder.join(rel).exists() {
            return Err(Error::Refused(format!(
                "{} already exists in the game's x64 folder (another mod?); nothing was changed",
                rel.replace('/', "\\")
            )));
        }
    }
    let (mut written, mut made) = (Vec::new(), Vec::new());
    if let Err(e) = write_all(&game.folder, &bundle, &mut written, &mut made) {
        for p in written.iter().rev() {
            let _ = fs::remove_file(p);
        }
        for d in made.iter().rev() {
            let _ = fs::remove_dir(d);
        }
        return Err(e);
    }
    Ok(InstallReport {
        kit_version: bundle.kit_version,
        build,
        folder: game.folder,
        files: bundle.files.iter().map(|(r, _)| r.clone()).collect(),
    })
}

pub fn install(chosen: &Path) -> Result<InstallReport> {
    install_with(chosen, &pc_bundles()?)
}

#[derive(Clone, Debug)]
pub struct UninstallReport {
    pub kit_version: u16,
    pub removed: Vec<String>,
    /// Recorded files changed since the install: left in place.
    pub kept: Vec<String>,
    /// Recorded files that were already gone.
    pub missing: Vec<String>,
}

pub fn uninstall(chosen: &Path) -> Result<UninstallReport> {
    let folder = program_folder(chosen)?;
    let record = read_record(&folder)?
        .ok_or_else(|| Error::Refused("the Sky Pirates Kit is not installed in this game folder".into()))?;
    let mut report =
        UninstallReport { kit_version: record.kit_version, removed: vec![], kept: vec![], missing: vec![] };
    for (rel, digest) in &record.files {
        let path = folder.join(rel);
        match fs::read(&path) {
            Ok(bytes) if sha256(&bytes) == *digest => match fs::remove_file(&path) {
                Ok(()) => report.removed.push(rel.clone()),
                Err(e) if e.kind() == io::ErrorKind::PermissionDenied && report.removed.is_empty() => {
                    return Err(Error::Refused(format!(
                        "{} is in use: close the game and try again (nothing was removed)",
                        rel.replace('/', "\\")
                    )))
                }
                Err(e) => return Err(e.into()),
            },
            Ok(_) => report.kept.push(rel.clone()),
            Err(e) if e.kind() == io::ErrorKind::NotFound => report.missing.push(rel.clone()),
            Err(e) => return Err(e.into()),
        }
    }
    for rel in KIT_WRITES {
        let path = folder.join(rel);
        if path.is_file() {
            fs::remove_file(&path)?;
            report.removed.push(rel.to_string());
        }
    }
    fs::remove_file(folder.join(RECORD))?;
    let kit = folder.join(KIT_FOLDER);
    if fs::read_dir(&kit).map(|mut d| d.next().is_none()).unwrap_or(false) {
        fs::remove_dir(&kit)?;
    }
    Ok(report)
}

// ---- Finding the game -------------------------------------------------------

/// Quoted strings of a Valve KeyValues (.vdf / .acf) text, in order.
fn vdf_strings(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut chars = text.chars();
    while let Some(c) = chars.next() {
        if c != '"' {
            continue;
        }
        let mut s = String::new();
        while let Some(c) = chars.next() {
            match c {
                '"' => break,
                '\\' => match chars.next() {
                    Some('n') => s.push('\n'),
                    Some('t') => s.push('\t'),
                    Some(other) => s.push(other),
                    None => break,
                },
                _ => s.push(c),
            }
        }
        out.push(s);
    }
    out
}

/// Every value of `key` in a KeyValues text.
pub fn vdf_values(text: &str, key: &str) -> Vec<String> {
    let s = vdf_strings(text);
    s.windows(2).filter(|w| w[0].eq_ignore_ascii_case(key)).map(|w| w[1].clone()).collect()
}

#[cfg(windows)]
mod registry {
    #[link(name = "advapi32")]
    extern "system" {
        fn RegGetValueW(key: isize, sub: *const u16, value: *const u16, flags: u32, kind: *mut u32,
                        data: *mut u16, bytes: *mut u32) -> i32;
    }
    pub const HKCU: isize = 0x8000_0001u32 as i32 as isize;
    pub const HKLM: isize = 0x8000_0002u32 as i32 as isize;
    const RRF_RT_REG_SZ: u32 = 0x2;

    fn wide(s: &str) -> Vec<u16> {
        s.encode_utf16().chain(Some(0)).collect()
    }

    pub fn string(root: isize, key: &str, value: &str) -> Option<String> {
        let (key, value) = (wide(key), wide(value));
        let mut buf = vec![0u16; 1024];
        let mut bytes = (buf.len() * 2) as u32;
        let r = unsafe {
            RegGetValueW(root, key.as_ptr(), value.as_ptr(), RRF_RT_REG_SZ, std::ptr::null_mut(),
                         buf.as_mut_ptr(), &mut bytes)
        };
        if r != 0 {
            return None;
        }
        let n = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
        Some(String::from_utf16_lossy(&buf[..n]))
    }
}

fn steam_folders() -> Vec<PathBuf> {
    let mut v: Vec<PathBuf> = Vec::new();
    #[cfg(windows)]
    {
        for (root, key, value) in [
            (registry::HKCU, "Software\\Valve\\Steam", "SteamPath"),
            (registry::HKLM, "SOFTWARE\\WOW6432Node\\Valve\\Steam", "InstallPath"),
            (registry::HKLM, "SOFTWARE\\Valve\\Steam", "InstallPath"),
        ] {
            if let Some(s) = registry::string(root, key, value) {
                v.push(PathBuf::from(s.replace('/', "\\")));
            }
        }
        v.push(PathBuf::from("C:\\Program Files (x86)\\Steam"));
    }
    v
}

fn same_folder(a: &Path, b: &Path) -> bool {
    a.to_string_lossy().trim_end_matches(['\\', '/']).eq_ignore_ascii_case(b.to_string_lossy().trim_end_matches(['\\', '/']))
}

/// Game folders of The Zodiac Age in these Steam folders' libraries.
pub fn find_games_in(steam: &[PathBuf]) -> Vec<PathBuf> {
    fn add(p: PathBuf, list: &mut Vec<PathBuf>) {
        if !list.iter().any(|q| same_folder(q, &p)) {
            list.push(p);
        }
    }
    let mut libraries: Vec<PathBuf> = Vec::new();
    for s in steam {
        add(s.clone(), &mut libraries);
        if let Ok(text) = fs::read_to_string(s.join("steamapps").join("libraryfolders.vdf")) {
            for p in vdf_values(&text, "path") {
                add(PathBuf::from(p), &mut libraries);
            }
        }
    }
    let mut games: Vec<PathBuf> = Vec::new();
    for lib in libraries {
        let apps = lib.join("steamapps");
        let dir = fs::read_to_string(apps.join(format!("appmanifest_{STEAM_APP_ID}.acf")))
            .ok()
            .and_then(|t| vdf_values(&t, "installdir").into_iter().next())
            .filter(|d| valid_path(d) && !d.contains('/'))
            .unwrap_or_else(|| DEFAULT_INSTALL_DIR.to_string());
        let game = apps.join("common").join(dir);
        if game.join("x64").join(PROGRAM).is_file() && !games.iter().any(|g| same_folder(g, &game)) {
            games.push(game);
        }
    }
    games
}

/// Game folders of The Zodiac Age that Steam on this PC knows.
pub fn find_games() -> Vec<PathBuf> {
    find_games_in(&steam_folders())
}

fn gog_games_in(candidates: &[PathBuf]) -> Vec<PathBuf> {
    let mut games = Vec::<PathBuf>::new();
    for game in candidates {
        if game.join("x64").join(PROGRAM).is_file()
            && !games.iter().any(|existing| same_folder(existing, game))
        {
            games.push(game.clone());
        }
    }
    games
}

/// GOG offline installers and Galaxy register the game path under its product ID.
pub fn find_gog_games() -> Vec<PathBuf> {
    #[cfg(windows)]
    {
        let mut candidates = Vec::new();
        for key in [r"SOFTWARE\WOW6432Node\GOG.com\Games", r"SOFTWARE\GOG.com\Games"] {
            let game_key = format!(r"{key}\{GOG_GAME_ID}");
            if let Some(path) = registry::string(registry::HKLM, &game_key, "path") {
                if Path::new(&path).is_absolute() {
                    candidates.push(PathBuf::from(path));
                }
            }
        }
        candidates.push(Path::new(r"C:\GOG Games").join(DEFAULT_INSTALL_DIR));
        if let Some(programs) = std::env::var_os("ProgramFiles(x86)") {
            candidates.push(PathBuf::from(programs).join(r"GOG Galaxy\Games").join(DEFAULT_INSTALL_DIR));
        }
        gog_games_in(&candidates)
    }
    #[cfg(not(windows))]
    Vec::new()
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::{AtomicU32, Ordering};

    static N: AtomicU32 = AtomicU32::new(0);

    fn scratch(name: &str) -> PathBuf {
        let p = std::env::temp_dir().join(format!(
            "spk-steam-test-{}-{}-{name}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        let _ = fs::remove_dir_all(&p);
        fs::create_dir_all(&p).unwrap();
        p
    }

    fn string(v: &mut Vec<u8>, s: &str) {
        v.extend((s.len() as u16).to_le_bytes());
        v.extend(s.as_bytes());
    }

    fn bundle_bytes(builds: &[[u8; 32]], files: &[(&str, &[u8])]) -> Vec<u8> {
        let mut v = b"SPKW".to_vec();
        v.extend(1u16.to_le_bytes());
        v.extend(24u16.to_le_bytes());
        string(&mut v, "FINAL FANTASY XII THE ZODIAC AGE (Steam)");
        string(&mut v, "test bundle");
        v.extend((builds.len() as u32).to_le_bytes());
        for b in builds {
            v.extend(b);
            string(&mut v, "test build");
        }
        v.extend((files.len() as u32).to_le_bytes());
        for (p, data) in files {
            string(&mut v, p);
            v.extend((data.len() as u32).to_le_bytes());
            v.extend(*data);
        }
        v
    }

    const PROGRAM_BYTES: &[u8] = b"not really FFXII_TZA.exe";
    const LOADER: &[u8] = b"loader bytes";
    const KIT: &[u8] = b"kit bytes";

    /// A game folder with x64\FFXII_TZA.exe and a bundle that knows it.
    fn game(name: &str) -> (PathBuf, Vec<PcBundle>) {
        let root = scratch(name);
        fs::create_dir(root.join("x64")).unwrap();
        fs::write(root.join("x64").join(PROGRAM), PROGRAM_BYTES).unwrap();
        fs::write(root.join("x64").join("FFXII_TZA.vbf"), b"game data").unwrap();
        let data = bundle_bytes(&[sha256(PROGRAM_BYTES)], &[("dinput8.dll", LOADER), ("SkyPiratesKit/SkyPiratesKit.dll", KIT)]);
        (root, vec![PcBundle::parse("test.spkw", &data).unwrap()])
    }

    fn listing(root: &Path) -> Vec<String> {
        let mut v = Vec::new();
        fn walk(base: &Path, dir: &Path, v: &mut Vec<String>) {
            for e in fs::read_dir(dir).unwrap() {
                let p = e.unwrap().path();
                let rel = p.strip_prefix(base).unwrap().to_string_lossy().replace('\\', "/");
                if p.is_dir() {
                    v.push(format!("{rel}/"));
                    walk(base, &p, v);
                } else {
                    v.push(format!("{rel} {}", hex(&sha256(&fs::read(&p).unwrap()))));
                }
            }
        }
        walk(root, root, &mut v);
        v.sort();
        v
    }

    #[test]
    fn bundle_parse_and_reject() {
        let good = bundle_bytes(&[[7; 32]], &[("dinput8.dll", LOADER)]);
        let b = PcBundle::parse("b", &good).unwrap();
        assert_eq!((b.kit_version, b.builds.len(), b.files.len(), b.bytes()), (24, 1, 1, LOADER.len()));
        for bad in ["../x.dll", "a/b/c.dll", "C:x.dll", "a\\b.dll", "", "x/", "con.", RECORD] {
            assert!(PcBundle::parse("b", &bundle_bytes(&[], &[(bad, b"x")])).is_err(), "{bad:?} accepted");
        }
        assert!(PcBundle::parse("b", &good[..good.len() - 1]).is_err());
        let mut long = good.clone();
        long.push(0);
        assert!(PcBundle::parse("b", &long).is_err());
        let dup = bundle_bytes(&[], &[("a.dll", b"1"), ("A.DLL", b"2")]);
        assert!(PcBundle::parse("b", &dup).is_err());
    }

    #[test]
    fn install_and_uninstall_leave_the_folder_as_it_was() {
        let (root, bundles) = game("cycle");
        let before = listing(&root);
        let game = inspect_with(&root, &bundles).unwrap();
        assert!(matches!(game.state, GameState::Supported(_, _)) && game.installed.is_none());
        let r = install_with(&root, &bundles).unwrap();
        assert_eq!(r.files, vec!["dinput8.dll", "SkyPiratesKit/SkyPiratesKit.dll"]);
        let x64 = root.join("x64");
        assert_eq!(fs::read(x64.join("dinput8.dll")).unwrap(), LOADER);
        assert_eq!(fs::read(x64.join("SkyPiratesKit/SkyPiratesKit.dll")).unwrap(), KIT);
        let installed = inspect_with(&root, &bundles).unwrap().installed.unwrap();
        assert_eq!((installed.kit_version, installed.files.len()), (24, 2));
        // A second install is refused and changes nothing.
        let middle = listing(&root);
        assert!(install_with(&root, &bundles).is_err());
        assert_eq!(listing(&root), middle);
        // The kit's own log, test progress and settings go too.
        fs::write(x64.join("SkyPiratesKit/SkyPiratesKit.log"), b"log").unwrap();
        fs::write(x64.join("SkyPiratesKit/progress.txt"), b"stage 1 passed").unwrap();
        fs::write(x64.join("SkyPiratesKit/settings.txt"), b"chest contents track: disabled").unwrap();
        let u = uninstall(&root).unwrap();
        assert_eq!(u.removed.len(), 5, "{u:?}");
        assert!(u.kept.is_empty() && u.missing.is_empty());
        assert_eq!(listing(&root), before);
        assert!(uninstall(&root).is_err(), "nothing left to uninstall");
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn the_x64_folder_can_be_chosen_too() {
        let (root, bundles) = game("x64");
        install_with(&root.join("x64"), &bundles).unwrap();
        assert!(root.join("x64/dinput8.dll").is_file());
        uninstall(&root.join("x64")).unwrap();
        assert!(!root.join("x64/dinput8.dll").exists());
        assert!(program_folder(&root.join("nowhere")).is_err());
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn unknown_build_is_refused() {
        let (root, bundles) = game("unknown");
        fs::write(root.join("x64").join(PROGRAM), b"another build").unwrap();
        let before = listing(&root);
        let game = inspect_with(&root, &bundles).unwrap();
        assert!(matches!(game.state, GameState::Unknown));
        let e = install_with(&root, &bundles).unwrap_err().to_string();
        assert!(e.contains(&hex(&sha256(b"another build"))), "{e}");
        assert_eq!(listing(&root), before);
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn another_mods_dll_is_never_replaced() {
        let (root, bundles) = game("foreign");
        fs::write(root.join("x64/dinput8.dll"), b"External File Loader").unwrap();
        let before = listing(&root);
        let e = install_with(&root, &bundles).unwrap_err().to_string();
        assert!(e.contains("dinput8.dll already exists"), "{e}");
        assert_eq!(listing(&root), before);
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn a_failed_install_removes_what_it_wrote() {
        let (root, bundles) = game("rollback");
        // A file named SkyPiratesKit where the kit's folder should go: the kit
        // DLL cannot be written after the loader was.
        fs::write(root.join("x64/SkyPiratesKit"), b"in the way").unwrap();
        let before = listing(&root);
        let e = install_with(&root, &bundles).unwrap_err();
        assert!(matches!(e, Error::Io(_)), "{e}");
        assert_eq!(listing(&root), before, "the loader written first must be removed again");
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn uninstall_keeps_changed_files_and_other_files() {
        let (root, bundles) = game("changed");
        install_with(&root, &bundles).unwrap();
        let x64 = root.join("x64");
        fs::write(x64.join("dinput8.dll"), b"replaced by another mod").unwrap();
        fs::write(x64.join("SkyPiratesKit/notes.txt"), b"the user's file").unwrap();
        let u = uninstall(&root).unwrap();
        assert_eq!(u.kept, vec!["dinput8.dll"]);
        assert_eq!(u.removed, vec!["SkyPiratesKit/SkyPiratesKit.dll"]);
        assert_eq!(fs::read(x64.join("dinput8.dll")).unwrap(), b"replaced by another mod");
        assert!(x64.join("SkyPiratesKit/notes.txt").is_file() && !x64.join(RECORD).exists());
        assert_eq!(fs::read(x64.join(PROGRAM)).unwrap(), PROGRAM_BYTES);
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn a_damaged_record_changes_nothing() {
        let (root, bundles) = game("record");
        install_with(&root, &bundles).unwrap();
        let record = root.join("x64").join(RECORD);
        let text = fs::read_to_string(&record).unwrap();
        fs::write(&record, text.replace("dinput8.dll", "../dinput8.dll")).unwrap();
        let before = listing(&root);
        assert!(uninstall(&root).is_err());
        assert_eq!(listing(&root), before);
        fs::remove_dir_all(&root).unwrap();
    }

    #[test]
    fn gog_discovery_preserves_priority_and_support_still_requires_an_exact_hash() {
        let root = scratch("gog");
        let custom = root.join("Custom library").join(DEFAULT_INSTALL_DIR);
        let default = root.join("GOG Games").join(DEFAULT_INSTALL_DIR);
        for folder in [&custom, &default] {
            fs::create_dir_all(folder.join("x64")).unwrap();
            fs::write(folder.join("x64").join(PROGRAM), b"unknown build").unwrap();
        }
        let found = gog_games_in(&[root.clone(), custom.clone(), default.clone(), custom.clone()]);
        assert_eq!(found, [custom.clone(), default]);
        let x64 = custom.join("x64");
        fs::write(custom.join("goggame-1103209100.info"), b"{}").unwrap();
        fs::write(x64.join("steam_api64.dll"), b"GOG compatibility DLL").unwrap();
        let bundles = pc_bundles().unwrap();
        let bundle = bundles.iter().find(|b| b.file == "tza-steam-v24.spkw").unwrap();
        assert_eq!(bundle.display_name(Some(&x64)), format!("{DEFAULT_INSTALL_DIR} (GOG)"));
        assert!(matches!(inspect_with(&custom, &bundles).unwrap().state, GameState::Unknown));
        assert!(install_with(&x64, &bundles).is_err());
        assert!(!x64.join("dinput8.dll").exists());
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn steam_libraries_are_found() {
        let steam = scratch("steam");
        let other = scratch("library");
        let vdf = format!(
            "\"libraryfolders\"\n{{\n\t\"0\"\n\t{{\n\t\t\"path\"\t\t\"{}\"\n\t}}\n\t\"1\"\n\t{{\n\t\t\"path\"\t\t\"{}\"\n\t\t\"apps\"\n\t\t{{\n\t\t\t\"595520\"\t\t\"1\"\n\t\t}}\n\t}}\n}}\n",
            steam.display().to_string().replace('\\', "\\\\"),
            other.display().to_string().replace('\\', "\\\\")
        );
        fs::create_dir_all(steam.join("steamapps")).unwrap();
        fs::write(steam.join("steamapps/libraryfolders.vdf"), vdf).unwrap();
        let apps = other.join("steamapps");
        fs::create_dir_all(apps.join("common/FFXII TZA/x64")).unwrap();
        fs::write(apps.join("common/FFXII TZA/x64").join(PROGRAM), b"x").unwrap();
        fs::write(apps.join("appmanifest_595520.acf"), "\"AppState\"\n{\n\t\"appid\"\t\t\"595520\"\n\t\"installdir\"\t\t\"FFXII TZA\"\n}\n").unwrap();
        let found = find_games_in(&[steam.clone()]);
        assert_eq!(found.len(), 1, "{found:?}");
        assert!(same_folder(&found[0], &apps.join("common").join("FFXII TZA")));
        assert_eq!(vdf_values("\"a\" \"x\\\\y\" \"A\" \"z\"", "a"), vec!["x\\y", "z"]);
        fs::remove_dir_all(&steam).unwrap();
        fs::remove_dir_all(&other).unwrap();
    }
}
