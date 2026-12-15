//! sky-pirates-kit-patcher-cli: install the Sky Pirates Kit into a copy of
//! your own FFXII disc image.
//!
//!   sky-pirates-kit-patcher-cli --list
//!   sky-pirates-kit-patcher-cli <disc.iso>                       (identify only)
//!   sky-pirates-kit-patcher-cli <disc.iso> --patch [output.iso]  (patch a copy)
//!   sky-pirates-kit-patcher-cli (--steam | --gog) [folder] [--install | --uninstall]

use spk_core::steam::{self, GameState};
use spk_core::{
    current_bundles, enlarged_panel_available, hex, inspect, patch, suggested_output, DiscState,
};
use std::io::Write;
use std::path::Path;
use std::path::PathBuf;
use std::process::ExitCode;
use std::time::Instant;

fn usage() {
    eprintln!(
        "Sky Pirates Kit patcher {}\n\n\
         usage:\n  sky-pirates-kit-patcher-cli --list\n  sky-pirates-kit-patcher-cli <disc.iso>                        identify the disc\n  \
         sky-pirates-kit-patcher-cli <disc.iso> --patch [output.iso]   write a patched copy\n  \
         sky-pirates-kit-patcher-cli --steam [game folder] [--install | --uninstall]\n  \
         sky-pirates-kit-patcher-cli --gog   [game folder] [--install | --uninstall]\n\n\
         Omit the folder to find The Zodiac Age in the selected store. Omit the action to identify it.\n\
         Your original disc image is never modified. In the PC game folder only the kit's\n\
         own files are added and removed.",
        env!("CARGO_PKG_VERSION")
    );
}

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.is_empty() || args.iter().any(|a| a == "-h" || a == "--help") {
        usage();
        return ExitCode::from(2);
    }
    if args[0] == "--list" {
        match current_bundles().and_then(|ps2| Ok((ps2, steam::pc_bundles()?))) {
            Ok((list, pc)) => {
                for b in list {
                    let panel = match enlarged_panel_available(&b) {
                        Ok(true) => ", 1.5x chest panel, Omega warp fix, Music Player",
                        Ok(false) => "",
                        Err(e) => return fail(e),
                    };
                    println!(
                        "Sky Pirates Kit {:<12} {}  ({} kit bytes{panel})",
                        b.serial,
                        b.name,
                        b.changed_bytes()
                    );
                }
                match pc.first() {
                    Some(b) => println!(
                        "Sky Pirates Kit {:<12} {}  ({} game build(s), {} kit bytes)",
                        "PC",
                        b.display_name(None),
                        b.builds.len(),
                        b.bytes()
                    ),
                    None => println!("PC (Steam & GOG): no supported game build yet"),
                }
                return ExitCode::SUCCESS;
            }
            Err(e) => {
                eprintln!("error: {e}");
                return ExitCode::FAILURE;
            }
        }
    }
    if matches!(args[0].as_str(), "--steam" | "--gog") {
        return pc_command(&args[0], &args[1..]);
    }
    let input = PathBuf::from(&args[0]);
    let disc = match inspect(&input) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("error: {e}");
            return ExitCode::FAILURE;
        }
    };
    match &disc.state {
        DiscState::Supported(b) => println!(
            "{}: {} — supported, Sky Pirates Kit available",
            disc.boot.name, b.name
        ),
        DiscState::Upgradeable(b) => println!(
            "{}: {} — Sky Pirates Kit found; update available",
            disc.boot.name, b.name
        ),
        DiscState::AlreadyPatched(b) => {
            let panel = if disc.enlarged_chest_panel {
                " with the latest updates"
            } else {
                ""
            };
            println!(
                "{}: {} — already has Sky Pirates Kit{panel}",
                disc.boot.name, b.name
            )
        }
        DiscState::Unknown => println!(
            "{}: unknown disc (boot ELF SHA-256 {})",
            disc.boot.name,
            hex(&disc.elf_sha)
        ),
    }
    let Some(flag) = args.get(1) else {
        return ExitCode::SUCCESS;
    };
    if flag != "--patch" {
        usage();
        return ExitCode::from(2);
    }
    let bundle = match &disc.state {
        DiscState::Supported(b) | DiscState::Upgradeable(b) => b,
        _ => {
            eprintln!("nothing to do");
            return ExitCode::FAILURE;
        }
    };
    let output = args
        .get(2)
        .map(PathBuf::from)
        .unwrap_or_else(|| suggested_output(&input, bundle));
    println!("writing {}", output.display());
    let start = Instant::now();
    let mut last = 0u64;
    let result = patch(&input, &output, |done, total| {
        let pct = if total == 0 { 100 } else { done * 100 / total };
        if pct != last || done == total {
            last = pct;
            print!("\r  copying {pct:3}%");
            let _ = std::io::stdout().flush();
        }
    });
    println!();
    match result {
        Ok(r) => {
            println!(
                "done in {:.0} s: Sky Pirates Kit installed and verified ({} kit bytes).",
                start.elapsed().as_secs_f64(),
                r.bundle.changed_bytes()
            );
            if r.enlarged_chest_panel {
                println!("The 1.5x chest panel is included; no separate installer is needed.");
                println!("Warp To Omega preserves its fight state; use Rematch to reset it.");
            }
            if r.reference_dump {
                println!("The input matches the original reference dump.");
            } else {
                println!(
                    "The input boot program was hash-verified before patching; the final output was read back and verified."
                );
            }
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("error: {e}");
            ExitCode::FAILURE
        }
    }
}

fn fail(e: impl std::fmt::Display) -> ExitCode {
    eprintln!("error: {e}");
    ExitCode::FAILURE
}

fn shown(rel: &str) -> String {
    rel.replace('/', "\\")
}

/// Find the requested PC edition or use a manually selected game folder.
fn pc_command(store: &str, args: &[String]) -> ExitCode {
    let action = args
        .iter()
        .find(|a| *a == "--install" || *a == "--uninstall")
        .map(String::as_str);
    let named: Vec<&String> = args.iter().filter(|a| !a.starts_with("--")).collect();
    if named.len() > 1
        || args
            .iter()
            .any(|a| a.starts_with("--") && Some(a.as_str()) != action)
    {
        usage();
        return ExitCode::from(2);
    }
    let folder = match named.first() {
        Some(f) => PathBuf::from(f),
        None => {
            let (name, found) = match store {
                "--gog" => ("GOG", steam::find_gog_games()),
                _ => ("Steam", steam::find_games()),
            };
            if found.is_empty() {
                println!("Could not find The Zodiac Age for {name}. Specify the game folder:");
                println!("  sky-pirates-kit-patcher-cli {store} <game folder>");
                return ExitCode::FAILURE;
            }
            for f in &found {
                println!("found {}", f.display());
            }
            if found.len() > 1 && action.is_some() {
                return fail(format!("multiple {name} installations found. Specify the game folder"));
            }
            found[0].clone()
        }
    };
    let game = match steam::inspect(Path::new(&folder)) {
        Ok(g) => g,
        Err(e) => return fail(e),
    };
    match &game.state {
        GameState::Supported(b, build) => println!(
            "{}: {} build {build} -- supported, Sky Pirates Kit available",
            steam::PROGRAM, b.display_name(Some(&game.folder))
        ),
        GameState::Unknown => println!(
            "{}: SHA-256 {} -- not a game build the kit was tested on",
            steam::PROGRAM,
            hex(&game.program_sha)
        ),
    }
    match &game.installed {
        Some(i) => println!("installed: Sky Pirates Kit ({} files)", i.files.len()),
        None => println!("installed: no Sky Pirates Kit"),
    }
    match action {
        Some("--install") => match steam::install(&folder) {
            Ok(r) => {
                println!(
                    "Sky Pirates Kit installed and verified in {}:",
                    r.folder.display()
                );
                for f in &r.files {
                    println!("  added {}", shown(f));
                }
                ExitCode::SUCCESS
            }
            Err(e) => fail(e),
        },
        Some(_) => match steam::uninstall(&folder) {
            Ok(r) => {
                println!("Sky Pirates Kit uninstalled:");
                for f in &r.removed {
                    println!("  removed {}", shown(f));
                }
                for f in &r.kept {
                    println!("  kept {} (changed since the install)", shown(f));
                }
                for f in &r.missing {
                    println!("  already gone: {}", shown(f));
                }
                ExitCode::SUCCESS
            }
            Err(e) => fail(e),
        },
        None => ExitCode::SUCCESS,
    }
}
