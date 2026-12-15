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
struct PcView {
    /// The x64 folder.
    folder: String,
    program_sha: String,
    /// "supported" or "unknown".
    state: &'static str,
    name: String,
    /// Kit version in the install record; 0 when the kit is not installed.
    installed: u16,
}

/// The newest PC bundle, for the list of supported games.
#[tauri::command]
fn pc_edition() -> Result<Option<Edition>, String> {
    Ok(steam::pc_bundles()
        .map_err(|e| e.to_string())?
        .into_iter()
        .next()
        .map(|b| Edition {
            name: b.display_name(None),
            panel_1_5x: false,
        }))
}

#[derive(serde::Deserialize)]
#[serde(rename_all = "lowercase")]
enum Store {
    Steam,
    Gog,
}

#[tauri::command]
async fn pc_find(store: Store) -> Result<Vec<String>, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let games = match store {
            Store::Steam => steam::find_games(),
            Store::Gog => steam::find_gog_games(),
        };
        games
            .into_iter()
            .map(|p| p.to_string_lossy().to_string())
            .collect()
    })
    .await
    .map_err(|e| e.to_string())
}

#[tauri::command]
async fn pc_identify(path: String) -> Result<PcView, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let game = steam::inspect(&PathBuf::from(&path)).map_err(|e| e.to_string())?;
        let (state, name) = match &game.state {
            GameState::Supported(b, _) => ("supported", b.display_name(Some(&game.folder))),
            GameState::Unknown => ("unknown", String::new()),
        };
        Ok(PcView {
            folder: game.folder.to_string_lossy().to_string(),
            program_sha: hex(&game.program_sha),
            state,
            name,
            installed: game.installed.map_or(0, |i| i.kit_version),
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn pc_install(path: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        steam::install(&PathBuf::from(&path)).map_err(|e| e.to_string())?;
        Ok("Done: Sky Pirates Kit was installed successfully.".to_string())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn pc_uninstall(path: String) -> Result<String, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let r = steam::uninstall(&PathBuf::from(&path)).map_err(|e| e.to_string())?;
        let mut m = format!(
            "Done: Sky Pirates Kit uninstalled ({} files removed).",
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
            pc_edition,
            pc_find,
            pc_identify,
            pc_install,
            pc_uninstall
        ])
        .run(tauri::generate_context!())
        .expect("error while running the Sky Pirates Kit patcher");
}
