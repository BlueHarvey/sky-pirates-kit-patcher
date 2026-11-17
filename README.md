# Sky Pirates Kit Patcher

Installs the Sky Pirates Kit into a **copy** of your own Final Fantasy XII PS2
disc image. The original file is never changed. Written in Rust; the window
app uses Tauri.

| Program | What it is |
|---|---|
| `sky-pirates-kit-patcher` | Window app: choose your `.iso`, see what it is, write a patched copy. |
| `sky-pirates-kit-patcher-cli` | Command line: `--list`, `<disc.iso>` (identify), `<disc.iso> --patch [output.iso]`. |

## Download

Windows programs are attached to each GitHub release. Patcher v0.6 installs
Sky Pirates Kit v20 on the IZJS disc and v19 on the other three supported
discs below. The window app uses the Microsoft Edge WebView2 runtime, which
Windows 10 and 11 already include. The patcher version (0.6) and the kit
versions (v19, v20) are numbered separately.

## How it works

1. Reads the ISO9660 root directory, finds `SYSTEM.CNF`, and takes the boot
   program named on its `BOOT2` line (e.g. `SLUS_209.63`).
2. Hashes that boot program (SHA-256) and looks for an embedded **bundle**
   made for exactly that original. Already-patched discs and unknown discs
   are recognised and refused.
3. Copies the image, writes the bundle's byte runs into the boot program's
   extent, re-reads it and checks its SHA-256 against the tested release. If
   anything fails, the half-written output is deleted.

A bundle (`bundles/*.spkb`, format in `tools/make_bundle.py`) contains only
the bytes the kit changes in the boot program: its payload, its program
header, its hook jumps and heap-start instructions. A run bridges a short
unchanged gap only where the original bytes are zero, and `make_bundle.py`
refuses to write a bundle that would carry any non-zero byte of the original.
It contains no game data, so the patcher can be shared; everyone supplies
their own disc. This repository holds no disc images or game files either.

## Supported discs

| Edition | Boot file | Kit |
|---|---|---|
| USA, v1.00, NTSC | SLUS_209.63 | v19 |
| Germany, v1.00, PAL | SLES_543.56 | v19 |
| Japan / Korea, v1.03, NTSC | SLPM_663.20 | v19 |
| International Zodiac Job System, v1.00, NTSC | SLPM_667.50 | v20 |

Kit v20 adds RESET JOB on the IZJS disc only; the other discs have nothing
new, so they stay on v19. Other discs (other regions, the USA demo) are
reported as unknown. An image that already has a kit, including an IZJS
image with v19, is recognised and refused: patch your original image.

## Building

Needs Rust (stable). The window app also needs the
[Tauri prerequisites](https://v2.tauri.app/start/prerequisites/) of your system
(WebView2 on Windows, WebKitGTK on Linux; nothing extra on macOS).

```
cargo build --release -p spk-patcher-cli    # target/release/sky-pirates-kit-patcher-cli
cargo build --release -p spk-patcher-gui    # target/release/sky-pirates-kit-patcher
```

For the Windows release downloads, `pwsh tools/build-release.ps1` builds both
programs into `target/dist/release` with the builder's folder paths remapped
out of the binaries, and checks that none remain.

Each operating system builds its own programs (a Windows PC cannot build the
macOS app). For installers instead of plain programs, use the Tauri CLI in
`gui/` (`cargo tauri build`).

## Adding a release or an edition

1. Build and test the kit ISO for that edition with the kit's own build
   (`source/build.ps1 -Edition <id>` in the kit tree; the kit source is not
   part of this repository).
2. `python tools/make_bundle.py <original.iso> <kit.iso> bundles/<id>-v<N>.spkb --kit-version N --name "<edition name>"`
3. Rebuild the patcher; the bundle is embedded automatically. The patcher
   installs and lists only the newest bundle of each disc; older bundles can
   stay so that images patched with them are recognised.

Verified (patcher 0.6): from the original images the patcher writes images
byte-identical to the tested releases (USA v19 SHA-256 `1c1a4bf4…`, Germany
v19 `0196df01…`, Japan/Korea v19 `fe5bae9d…`, IZJS v20 `39bc9adb…`), in
under a minute each on an SSD, and refuses images that already carry a kit
(IZJS v19 and v20 included) by name.
