const { invoke, Channel } = window.__TAURI__.core;
const dialog = window.__TAURI__.dialog;

const $ = (id) => document.getElementById(id);
let input = null;
let output = null;
let busy = false;

function setMessage(text, kind) {
  const m = $("message");
  m.textContent = text;
  m.className = "message" + (kind ? " " + kind : "");
}

function refresh() {
  steamRefresh();
  $("install").disabled = busy || !input || !output;
  $("choose-input").disabled = busy;
  $("choose-output").disabled = busy || !output;
}

function showPath(id, path) {
  const el = $(id);
  el.textContent = path || "—";
  el.title = path || "";
}

async function chooseInput() {
  const picked = await dialog.open({
    multiple: false,
    directory: false,
    filters: [{ name: "PS2 disc image", extensions: ["iso", "ISO"] }],
  });
  if (!picked) return;
  input = picked;
  output = null;
  showPath("input-path", input);
  showPath("output-path", null);
  setMessage("Reading the disc…");
  $("disc-status").hidden = true;
  refresh();
  try {
    const d = await invoke("identify", { path: input });
    const badge = $("badge");
    badge.className = "badge " + d.state;
    if (d.state === "supported" || d.state === "upgrade") {
      badge.className = "badge supported";
      badge.textContent = d.state === "upgrade" ? "Upgrade available" : "Supported";
      $("install").textContent = d.state === "upgrade" ? "Update Sky Pirates Kit" : "Install Sky Pirates Kit";
      $("disc-text").textContent = d.state === "upgrade"
        ? `${d.name} — Sky Pirates Kit v${d.kit_version} found. Updates the Omega warp behavior and includes the 1.5× chest panel in a new copy.`
        : `${d.name} — installs Sky Pirates Kit v${d.kit_version}` + (d.panel_1_5x ? " with the 1.5× chest panel and Omega warp fix" : "");
      output = d.suggested_output;
      showPath("output-path", output);
      setMessage("");
    } else if (d.state === "patched") {
      badge.textContent = "Already patched";
      $("disc-text").textContent = `${d.name} — already has Sky Pirates Kit v${d.kit_version}` +
        (d.panel_1_5x ? " with the 1.5× chest panel and Omega warp fix. No update needed." : ". Choose your original disc image.");
      setMessage("");
    } else {
      badge.textContent = "Not supported";
      $("disc-text").textContent = `Boot file ${d.boot} is not a supported original FFXII disc.`;
      setMessage("");
    }
    $("disc-status").hidden = false;
  } catch (e) {
    setMessage(String(e), "bad");
  }
  refresh();
}

async function chooseOutput() {
  const picked = await dialog.save({
    defaultPath: output || undefined,
    filters: [{ name: "PS2 disc image", extensions: ["iso"] }],
  });
  if (!picked) return;
  output = picked;
  showPath("output-path", output);
  refresh();
}

async function install() {
  busy = true;
  refresh();
  $("progress").hidden = false;
  $("bar").style.width = "0%";
  setMessage("Copying and installing…");
  const progress = new Channel();
  progress.onmessage = (p) => {
    const pct = p.total ? (100 * p.done) / p.total : 100;
    $("bar").style.width = pct.toFixed(1) + "%";
  };
  try {
    const r = await invoke("install", { input, output, onProgress: progress });
    $("bar").style.width = "100%";
    setMessage(
      `Done: Sky Pirates Kit v${r.kit_version}` +
        (r.panel_1_5x ? " with the 1.5× chest panel and Omega warp fix" : "") + " installed and verified.",
      "ok"
    );
  } catch (e) {
    setMessage(String(e), "bad");
  }
  busy = false;
  refresh();
}

async function listEditions() {
  try {
    const list = await invoke("editions");
    $("editions").innerHTML = "";
    for (const e of list) {
      const li = document.createElement("li");
      li.textContent = `${e.name} — Sky Pirates Kit v${e.kit_version}` + (e.panel_1_5x ? ", 1.5× chest panel" : "");
      $("editions").appendChild(li);
    }
    const pc = await invoke("steam_edition");
    const li = document.createElement("li");
    li.textContent = pc
      ? `${pc.name} — Sky Pirates Kit v${pc.kit_version} (${pc.serial})`
      : "FINAL FANTASY XII THE ZODIAC AGE (Steam) — no supported game version yet";
    $("editions").appendChild(li);
  } catch (e) {
    setMessage(String(e), "bad");
  }
}

// ---- Steam: The Zodiac Age -----------------------------------------------
let steamFolder = null;
let steamState = null;

function steamMessage(text, kind) {
  const m = $("steam-message");
  m.textContent = text;
  m.className = "message" + (kind ? " " + kind : "");
}

function steamRefresh() {
  const s = steamState;
  $("steam-install").disabled = busy || !s || s.state !== "supported" || s.installed !== 0;
  $("steam-uninstall").disabled = busy || !s || s.installed === 0;
  $("steam-find").disabled = busy;
  $("steam-choose").disabled = busy;
}

async function steamIdentify(folder) {
  steamFolder = folder;
  steamState = null;
  showPath("steam-path", folder);
  $("steam-status").hidden = true;
  steamRefresh();
  try {
    const s = await invoke("steam_identify", { path: folder });
    steamState = s;
    const badge = $("steam-badge");
    let text;
    if (s.installed !== 0) {
      badge.className = "badge patched";
      badge.textContent = "Kit installed";
      text = `Sky Pirates Kit v${s.installed} is installed in this game folder.`;
    } else if (s.state === "supported") {
      badge.className = "badge supported";
      badge.textContent = "Supported";
      text = `${s.name}, build ${s.build} — installs Sky Pirates Kit v${s.kit_version}`;
    } else {
      badge.className = "badge unknown";
      badge.textContent = "Not supported yet";
      text = "The kit has not been tested on this version of the game " +
        `(FFXII_TZA.exe SHA-256 ${s.program_sha.slice(0, 16)}…).`;
    }
    $("steam-text").textContent = text;
    $("steam-status").hidden = false;
    steamMessage("");
  } catch (e) {
    steamMessage(String(e), "bad");
  }
  steamRefresh();
}

async function steamFind() {
  steamMessage("Looking in Steam's libraries…");
  try {
    const found = await invoke("steam_find");
    if (!found.length) {
      steamMessage("Steam has no FINAL FANTASY XII THE ZODIAC AGE folder on this PC. Use Choose folder…", "bad");
      return;
    }
    await steamIdentify(found[0]);
  } catch (e) {
    steamMessage(String(e), "bad");
  }
}

async function steamChoose() {
  const picked = await dialog.open({ multiple: false, directory: true });
  if (picked) await steamIdentify(picked);
}

async function steamRun(command, doing) {
  busy = true;
  refresh();
  steamMessage(doing);
  let text, kind;
  try {
    text = await invoke(command, { path: steamFolder });
    kind = "ok";
  } catch (e) {
    text = String(e);
    kind = "bad";
  }
  busy = false;
  await steamIdentify(steamFolder);
  steamMessage(text, kind);
  refresh();
}

function showTab(steam) {
  $("panel-ps2").hidden = steam;
  $("panel-steam").hidden = !steam;
  $("tab-ps2").classList.toggle("active", !steam);
  $("tab-steam").classList.toggle("active", steam);
  $("tab-ps2").setAttribute("aria-selected", String(!steam));
  $("tab-steam").setAttribute("aria-selected", String(steam));
}

$("choose-input").addEventListener("click", chooseInput);
$("choose-output").addEventListener("click", chooseOutput);
$("install").addEventListener("click", install);
$("tab-ps2").addEventListener("click", () => showTab(false));
$("tab-steam").addEventListener("click", () => showTab(true));
$("steam-find").addEventListener("click", steamFind);
$("steam-choose").addEventListener("click", steamChoose);
$("steam-install").addEventListener("click", () => steamRun("steam_install", "Installing…"));
$("steam-uninstall").addEventListener("click", () => steamRun("steam_uninstall", "Uninstalling…"));
listEditions();
refresh();
