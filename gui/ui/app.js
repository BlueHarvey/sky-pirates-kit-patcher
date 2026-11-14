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
    if (d.state === "supported") {
      badge.textContent = "Supported";
      $("disc-text").textContent = `${d.name} — installs Sky Pirates Kit v${d.kit_version}`;
      output = d.suggested_output;
      showPath("output-path", output);
      setMessage("");
    } else if (d.state === "patched") {
      badge.textContent = "Already patched";
      $("disc-text").textContent = `${d.name} — already has Sky Pirates Kit v${d.kit_version}. Choose your original disc image.`;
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
      `Done: Sky Pirates Kit v${r.kit_version} installed and verified. ` +
        (r.identical_to_tested
          ? "The new image is identical to the tested release."
          : "The boot program matches the tested release."),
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
      li.textContent = `${e.name} — Sky Pirates Kit v${e.kit_version}`;
      $("editions").appendChild(li);
    }
  } catch (e) {
    setMessage(String(e), "bad");
  }
}

$("choose-input").addEventListener("click", chooseInput);
$("choose-output").addEventListener("click", chooseOutput);
$("install").addEventListener("click", install);
listEditions();
refresh();
