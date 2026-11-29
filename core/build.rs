//! Embeds every `bundles/*.spkb` (PS2 discs) and `bundles/*.spkw` (the Steam
//! game) file into the library. A test build may add the bundles of the
//! folder named by SPK_TEST_BUNDLES; release builds never set it.
use std::{env, fs, path::Path, path::PathBuf};

fn bundles(dir: &Path, ext: &str) -> Vec<PathBuf> {
    println!("cargo:rerun-if-changed={}", dir.display());
    let mut names: Vec<PathBuf> = fs::read_dir(dir)
        .map(|it| {
            it.filter_map(|e| e.ok())
                .map(|e| e.path())
                .filter(|p| p.extension().map_or(false, |x| x == ext))
                .collect()
        })
        .unwrap_or_default();
    names.sort();
    names
}

fn table(name: &str, files: &[PathBuf]) -> String {
    let mut code = format!("pub static {name}: &[(&str, &[u8])] = &[\n");
    for p in files {
        println!("cargo:rerun-if-changed={}", p.display());
        let abs = fs::canonicalize(p).unwrap();
        code.push_str(&format!(
            "    ({:?}, include_bytes!({:?})),\n",
            p.file_name().unwrap().to_string_lossy(),
            abs.to_string_lossy()
        ));
    }
    code.push_str("];\n");
    code
}

fn main() {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR")).join("../bundles");
    let mut ps2 = bundles(&dir, "spkb");
    let mut pc = bundles(&dir, "spkw");
    let mut panels = bundles(&dir, "spkp");
    let music = bundles(&dir, "spkm");
    let tracker = bundles(&dir, "spkr");
    println!("cargo:rerun-if-env-changed=SPK_TEST_BUNDLES");
    if let Ok(extra) = env::var("SPK_TEST_BUNDLES") {
        ps2.extend(bundles(Path::new(&extra), "spkb"));
        pc.extend(bundles(Path::new(&extra), "spkw"));
        panels.extend(bundles(Path::new(&extra), "spkp"));
    }
    let code = table("EMBEDDED", &ps2)
        + &table("EMBEDDED_PC", &pc)
        + &table("EMBEDDED_PS2_PANEL", &panels)
        + &table("EMBEDDED_PS2_MUSIC", &music)
        + &table("EMBEDDED_PS2_TRACKER", &tracker);
    fs::write(
        Path::new(&env::var("OUT_DIR").unwrap()).join("bundles.rs"),
        code,
    )
    .unwrap();
}
