// Window app around spk-core: pick a disc, see what it is, write a patched copy.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use spk_core::steam::{self, GameState};
use spk_core::{
    current_bundles, enlarged_panel_available, hex, inspect, patch, suggested_output, DiscState,
};
use std::path::PathBuf;
use tauri::ipc::Channel;

#[derive(Serialize)]
struct Edition {
    kit_version: u16,
    serial: String,
    name: String,
    panel_1_5x: bool,
}

#[derive(Serialize)]
struct DiscView {
    boot: String,
    state: &'static str,
    name: String,
    kit_version: u16,
    elf_sha: String,
    suggested_output: String,
    panel_1_5x: bool,
}

#[derive(Serialize, Clone)]
struct Progress {
    done: u64,
    total: u64,
}

#[derive(Serialize)]
struct Done {
    kit_version: u16,
    name: String,
    panel_1_5x: bool,
    output: String,
}

#[tauri::command]
fn editions() -> Result<Vec<Edition>, String> {
    current_bundles()
        .map_err(|e| e.to_string())?
        .into_iter()
        .map(|b| {
            let panel_1_5x = enlarged_panel_available(&b).map_err(|e| e.to_string())?;
            Ok(Edition {
                kit_version: b.kit_version,
                serial: b.serial,
                name: b.name,
                panel_1_5x,
            })
        })
        .collect()
}

#[tauri::command]
async fn identify(path: String) -> Result<DiscView, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let input = PathBuf::from(&path);
        let disc = inspect(&input).map_err(|e| e.to_string())?;
        let (state, name, kit_version, suggested, panel_1_5x) = match &disc.state {
            DiscState::Supported(b) => (
                "supported",
                b.name.clone(),
                b.kit_version,
                suggested_output(&input, b).to_string_lossy().to_string(),
                enlarged_panel_available(b).map_err(|e| e.to_string())?,
            ),
            DiscState::Upgradeable(b) => (
                "upgrade",
                b.name.clone(),
                b.kit_version,
                suggested_output(&input, b).to_string_lossy().to_string(),
                true,
            ),
            DiscState::AlreadyPatched(b) => (
                "patched",
                b.name.clone(),
                b.kit_version,
                String::new(),
                disc.enlarged_chest_panel,
            ),
            DiscState::Unknown => ("unknown", String::new(), 0, String::new(), false),
        };
        Ok(DiscView {
            boot: disc.boot.name,
            state,
            name,
            kit_version,
            elf_sha: hex(&disc.elf_sha),
            suggested_output: suggested,
            panel_1_5x,
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn install(
    input: String,
    output: String,
    on_progress: Channel<Progress>,
) -> Result<Done, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut last = u64::MAX;
        let report = patch(
            &PathBuf::from(&input),
            &PathBuf::from(&output),
            |done, total| {
                let step = if total == 0 { 0 } else { done * 200 / total };
                if step != last {
                    last = step;
                    let _ = on_progress.send(Progress { done, total });
                }
            },
        )
        .map_err(|e| e.to_string())?;
        Ok(Done {
            kit_version: report.bundle.kit_version,
            name: report.bundle.name,
            panel_1_5x: report.enlarged_chest_panel,
            output,
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[derive(Serialize)]
struct SteamView {
    /// The x64 folder.
    folder: String,
    program_sha: String,
    /// "supported" or "unknown".
    state: &'static str,
    name: String,
    build: String,
    kit_version: u16,
    /// Kit version in the install record; 0 when the kit is not installed.
    installed: u16,
}

/// The newest PC bundle, for the list of supported games: None when the kit
/// knows no build of the Steam game yet.
#[tauri::command]
fn steam_edition() -> Result<Option<Edition>, String> {
    Ok(steam::pc_bundles()
        .map_err(|e| e.to_string())?
        .into_iter()
        .next()
        .map(|b| Edition {
            kit_version: b.kit_version,
            serial: format!("{} build(s)", b.builds.len()),
            name: b.name,
            panel_1_5x: false,
        }))
}

/// Game folders Steam on this PC knows.
#[tauri::command]
async fn steam_find() -> Result<Vec<String>, String> {
    tauri::async_runtime::spawn_blocking(|| {
        steam::find_games()
            .into_iter()
            .map(|p| p.to_string_lossy().to_string())
            .collect()
    })
    .await
    .map_err(|e| e.to_string())
}

#[tauri::command]
async fn steam_identify(path: String) -> Result<SteamView, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let game = steam::inspect(&PathBuf::from(&path)).map_err(|e| e.to_string())?;
        let (state, name, build, kit_version) = match &game.state {
            GameState::Supported(b, l) => ("supported", b.name.clone(), l.clone(), b.kit_version),
            GameState::Unknown => ("unknown", String::new(), String::new(), 0),
        };
        Ok(SteamView {
            folder: game.folder.to_string_lossy().to_string(),
            program_sha: hex(&game.program_sha),
            state,
            name,
            build,
            kit_version,
            installed: game.installed.map_or(0, |i| i.kit_version),
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn steam_install(path: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let r = steam::install(&PathBuf::from(&path)).map_err(|e| e.to_string())?;
        Ok(format!(
            "Done: Sky Pirates Kit v{} installed and verified ({} files added). Start the game from Steam as usual.",
            r.kit_version,
            r.files.len()
        ))
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn steam_uninstall(path: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let r = steam::uninstall(&PathBuf::from(&path)).map_err(|e| e.to_string())?;
        let mut m = format!(
            "Done: Sky Pirates Kit v{} uninstalled ({} files removed).",
            r.kit_version,
            r.removed.len()
        );
        if !r.kept.is_empty() {
            m.push_str(&format!(
                " Kept, because they changed since the install: {}.",
                r.kept
                    .iter()
                    .map(|f| f.replace('/', "\\"))
                    .collect::<Vec<_>>()
                    .join(", ")
            ));
        }
        Ok(m)
    })
    .await
    .map_err(|e| e.to_string())?
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![
            editions,
            identify,
            install,
            steam_edition,
            steam_find,
            steam_identify,
            steam_install,
            steam_uninstall
        ])
        .run(tauri::generate_context!())
        .expect("error while running the Sky Pirates Kit patcher");
}
