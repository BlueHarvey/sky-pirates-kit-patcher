// Window app around spk-core: pick a disc, see what it is, write a patched copy.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde::Serialize;
use spk_core::{current_bundles, hex, inspect, patch, suggested_output, DiscState};
use std::path::PathBuf;
use tauri::ipc::Channel;

#[derive(Serialize)]
struct Edition {
    kit_version: u16,
    serial: String,
    name: String,
}

#[derive(Serialize)]
struct DiscView {
    boot: String,
    state: &'static str,
    name: String,
    kit_version: u16,
    elf_sha: String,
    suggested_output: String,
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
    identical_to_tested: bool,
    output: String,
}

#[tauri::command]
fn editions() -> Result<Vec<Edition>, String> {
    Ok(current_bundles()
        .map_err(|e| e.to_string())?
        .into_iter()
        .map(|b| Edition { kit_version: b.kit_version, serial: b.serial, name: b.name })
        .collect())
}

#[tauri::command]
async fn identify(path: String) -> Result<DiscView, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let input = PathBuf::from(&path);
        let disc = inspect(&input).map_err(|e| e.to_string())?;
        let (state, name, kit_version, suggested) = match &disc.state {
            DiscState::Supported(b) => (
                "supported",
                b.name.clone(),
                b.kit_version,
                suggested_output(&input, b).to_string_lossy().to_string(),
            ),
            DiscState::AlreadyPatched(b) => ("patched", b.name.clone(), b.kit_version, String::new()),
            DiscState::Unknown => ("unknown", String::new(), 0, String::new()),
        };
        Ok(DiscView {
            boot: disc.boot.name,
            state,
            name,
            kit_version,
            elf_sha: hex(&disc.elf_sha),
            suggested_output: suggested,
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn install(input: String, output: String, on_progress: Channel<Progress>) -> Result<Done, String> {
    tauri::async_runtime::spawn_blocking(move || {
        let mut last = u64::MAX;
        let report = patch(&PathBuf::from(&input), &PathBuf::from(&output), |done, total| {
            let step = if total == 0 { 0 } else { done * 200 / total };
            if step != last {
                last = step;
                let _ = on_progress.send(Progress { done, total });
            }
        })
        .map_err(|e| e.to_string())?;
        Ok(Done {
            kit_version: report.bundle.kit_version,
            name: report.bundle.name,
            identical_to_tested: report.identical_to_tested,
            output,
        })
    })
    .await
    .map_err(|e| e.to_string())?
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .invoke_handler(tauri::generate_handler![editions, identify, install])
        .run(tauri::generate_context!())
        .expect("error while running the Sky Pirates Kit patcher");
}
