const { invoke, Channel } = window.__TAURI__.core;
const dialog = window.__TAURI__.dialog;

const $ = (id) => document.getElementById(id);
const displayDiscName = (name) => name.replace(/, v\d+(?:\.\d+)+(?=,|\))/g, "");
let input = null;
let output = null;
let busy = false;

function setMessage(text, kind) {
  const m = $("message");
  m.textContent = text;
  m.className = "message" + (kind ? " " + kind : "");
}

function refresh() {
  pcRefresh();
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
    const name = displayDiscName(d.name);
    badge.className = "badge " + d.state;
    if (d.state === "supported" || d.state === "upgrade") {
      badge.className = "badge supported";
      badge.textContent = d.state === "upgrade" ? "Upgrade available" : "Supported";
      $("install").textContent = d.state === "upgrade" ? "Update Sky Pirates Kit" : "Install Sky Pirates Kit";
      $("disc-text").textContent = d.state === "upgrade"
        ? `${name} — updates Sky Pirates Kit`
        : `${name} — installs Sky Pirates Kit`;
      output = d.suggested_output;
      showPath("output-path", output);
      setMessage("");
    } else if (d.state === "patched") {
      badge.textContent = "Already patched";
      $("disc-text").textContent = `${name} — already has Sky Pirates Kit`;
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
    await invoke("install", { input, output, onProgress: progress });
    $("bar").style.width = "100%";
    setMessage("Done: Sky Pirates Kit was installed successfully.", "ok");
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
      li.textContent = `${displayDiscName(e.name)} — Sky Pirates Kit` + (e.panel_1_5x ? ", 1.5× chest panel" : "");
      $("editions").appendChild(li);
    }
    const pc = await invoke("pc_edition");
    const li = document.createElement("li");
    li.textContent = pc
      ? `${pc.name} — Sky Pirates Kit`
      : "FINAL FANTASY XII THE ZODIAC AGE (Steam & GOG) — no supported game version yet";
    $("editions").appendChild(li);
  } catch (e) {
    setMessage(String(e), "bad");
  }
}

// ---- The Zodiac Age (Steam and GOG) ----------------------------------------
let pcState = null;

function pcMessage(text, kind) {
  const m = $("pc-message");
  m.textContent = text;
  m.className = "message" + (kind ? " " + kind : "");
}

function pcRefresh() {
  $("pc-install").disabled = busy || !pcState || pcState.state !== "supported" || pcState.installed !== 0;
  $("pc-uninstall").disabled = busy || !pcState || pcState.installed === 0;
  $("find-steam").disabled = busy;
  $("find-gog").disabled = busy;
  $("pc-choose").disabled = busy;
}

function clearPcSelection() {
  pcState = null;
  $("pc-status").hidden = true;
  showPath("pc-path", "No folder chosen");
  pcRefresh();
}

async function pcIdentify(folder) {
  clearPcSelection();
  showPath("pc-path", folder);
  const s = await invoke("pc_identify", { path: folder });
  pcState = s;
  const badge = $("pc-badge");
  let text;
  if (s.installed !== 0) {
    badge.className = "badge patched";
    badge.textContent = "Kit installed";
    text = s.name || "Sky Pirates Kit is installed in this game folder.";
  } else if (s.state === "supported") {
    badge.className = "badge supported";
    badge.textContent = "Supported";
    text = s.name;
  } else {
    badge.className = "badge unknown";
    badge.textContent = "Not supported yet";
    text = "The kit has not been tested on this version of the game " +
      `(FFXII_TZA.exe SHA-256 ${s.program_sha.slice(0, 16)}…).`;
  }
  $("pc-text").textContent = text;
  $("pc-status").hidden = false;
  pcMessage("");
}

async function pcChoose(store) {
  busy = true;
  refresh();
  try {
    if (store) {
      clearPcSelection();
      pcMessage(`Looking for The Zodiac Age on ${store}…`);
      const found = await invoke("pc_find", { store: store.toLowerCase() });
      if (!found.length) {
        pcMessage(`Could not find the ${store} installation. Use Choose folder…`, "bad");
        return;
      }
      if (found.length === 1) {
        await pcIdentify(found[0]);
        return;
      }
      pcMessage(`Found multiple ${store} installations. Choose the game folder to use.`);
    }
    const picked = await dialog.open({ multiple: false, directory: true });
    if (picked) await pcIdentify(picked);
  } catch (e) {
    pcMessage(String(e), "bad");
  } finally {
    busy = false;
    refresh();
  }
}

async function pcRun(command, doing) {
  const path = pcState.folder;
  busy = true;
  refresh();
  pcMessage(doing);
  let text, kind;
  try {
    text = await invoke(command, { path });
    kind = "ok";
  } catch (e) {
    text = String(e);
    kind = "bad";
  }
  try {
    await pcIdentify(path);
    pcMessage(text, kind);
  } catch (e) {
    pcMessage(`${text} ${e}`, "bad");
  } finally {
    busy = false;
    refresh();
  }
}

function showTab(pc) {
  $("panel-ps2").hidden = pc;
  $("panel-pc").hidden = !pc;
  $("tab-ps2").classList.toggle("active", !pc);
  $("tab-pc").classList.toggle("active", pc);
  $("tab-ps2").setAttribute("aria-selected", String(!pc));
  $("tab-pc").setAttribute("aria-selected", String(pc));
}

$("choose-input").addEventListener("click", chooseInput);
$("choose-output").addEventListener("click", chooseOutput);
$("install").addEventListener("click", install);
$("tab-ps2").addEventListener("click", () => showTab(false));
$("tab-pc").addEventListener("click", () => showTab(true));
$("find-steam").addEventListener("click", () => pcChoose("Steam"));
$("find-gog").addEventListener("click", () => pcChoose("GOG"));
$("pc-choose").addEventListener("click", () => pcChoose());
$("pc-install").addEventListener("click", () => pcRun("pc_install", "Installing…"));
$("pc-uninstall").addEventListener("click", () => pcRun("pc_uninstall", "Uninstalling…"));
listEditions();
refresh();
