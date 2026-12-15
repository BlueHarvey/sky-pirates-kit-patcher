# Sky Pirates Kit Patcher

Install the Sky Pirates Kit in a **copy** of your own Final Fantasy XII PS2
disc image or in FINAL FANTASY XII THE ZODIAC AGE on **Steam or GOG**.
The PC installer adds the kit's files alongside the game and supports uninstall.

| Program | What it is |
|---|---|
| `sky-pirates-kit-patcher` | Window app. Choose a PS2 ISO to write a patched copy, or find a Steam or GOG game folder to install or uninstall the kit. |
| `sky-pirates-kit-patcher-cli` | Command line. Use `--list`, `<disc.iso>` (identify), `<disc.iso> --patch [output.iso]`, `--steam`, or `--gog`. |

## Download

Windows programs are attached to each GitHub release. Patcher v0.14 installs
Sky Pirates Kit v24 on all four supported discs below and on Steam and GOG
(FFXII_TZA.exe 1.0.4.0). The window app uses the Microsoft Edge WebView2
runtime, which Windows 10 and 11 already include. The patcher version (0.14)
and the kit version (v24) are numbered separately. The regular window app
and command-line program both include the larger PS2 chest panel.

## New in v0.14

Close the game, open **The Zodiac Age (Steam & GOG)**, and select **Find GOG**
or **Find Steam**. Check the displayed folder and click **Install Sky Pirates Kit**.
Use **Choose folder…** for a custom installation. Once you're in the field,
press **F8** to open the kit.

The command-line patcher accepts `--gog` and `--steam`. Without an action it
identifies the game and reports the current installation. You can also pass
the game folder or its `x64` subfolder explicitly.

```powershell
.\sky-pirates-kit-patcher-cli.exe --gog
.\sky-pirates-kit-patcher-cli.exe --gog --install
.\sky-pirates-kit-patcher-cli.exe --gog "C:\GOG Games\FINAL FANTASY XII THE ZODIAC AGE" --uninstall
```

## Since v0.12

- **Rare Game Tracker** appears in **Walk of Stolen Truths** for Crypt Bunny
  and **Sun-dappled Path** for Spee. It shows the spawn requirement, progress
  and the game's recorded roll result. Gold marks the possible spawn points
  on a north-up zone map. Green shows the enemy's position once the game
  supplies it. The tracker shares the in-game panel with **CHEST CONTENTS
  TRACK**. Turn chest tracking off to see the Rare Game Tracker in those
  two zones. This works on all four supported PS2 editions and Steam.
- The Rare Game Tracker's **ROLL** column uses the same RNG predictor as
  the chest panel. **+0** is the next draw, and **+1** through **+3** are
  the following draws. Green values are below the spawn cutoff (20 for
  Crypt Bunny or 15 for Spee). Combat and other game events can use draws
  before the spawn check. **SPAWN ROLL PASSED** shows the game's result.
- **CHEST CONTENTS TRACK** shows the next four enemy-loot rolls (00–99%)
  in a **DROP** column on the right. The highlighted **+0** row is the next
  draw. These use the same RNG as Crypt Bunny's spawn location. The game can
  consume other draws before checking a drop.
- On Steam, **LOAD STATE** places the party at the saved position during area
  entry. This also skips the special teleporter arrival for Shemhazai and
  Zeromus when you load a state.
- On PS2 and Steam, **MORE → MUSIC PLAYER** is available in the field.
  A selected track keeps playing from its current position when you move
  between rooms of the same named area, including Rabanastre's streets,
  gates, and shops and Cerobi Steppe's field zones.
  Room scripts that start their own music leave the selection in effect.
  Leaving the area ends the selection.
  **NO MUSIC** on PS2 and **STOP MUSIC** on Steam keep the area quiet.
  **REVERT TO ORIGINAL**, directly below that option, restores the default
  music for the room you are in. You can pick a new track at any time. Music
  choices apply to the current visit. The Steam menu lists tracks by their
  in-game IDs.

The PS2 tab uses the shorter ISO-copy instruction. Both tabs use the shorter
installation completion message. The extra Omega/update paragraph has been
removed from the Steam tab.

## Since v0.11: Omega warp preserves fight state

**WARP TO → OMEGA MARK XII** now only requests the same area and entrance.
It no longer writes Omega's fight-state flag. **REMATCH** retains its existing
reset behavior, so use that option to enable another fight. This applies to
all four PS2 editions and to Steam.

The regular patcher includes this fix and the 1.5× PS2 panel. Original PS2
images, base Kit v24 images, and images enlarged by v0.10 or its separate
panel installer can all be used to write an updated copy. On Steam, uninstall
the existing kit with the patcher and install again; game files are preserved.
See [implementation and validation](docs/omega-warp.md).

## Since v0.10: larger PS2 chest panel

The regular patcher now installs the **1.5× CHEST CONTENTS TRACK panel** on
all four PS2 editions, including its text and the Japanese item-name glyphs.
No separate panel installer or Python runtime is needed.

| PS2 edition | Original panel | Panel with DROP column |
|---|---|---|
| USA, Germany | 196 × 51 | **348 × 77** |
| Japan/Korea, IZJS | 196 × 71 | **348 × 107** |

The half pixel of height is rounded up. The Steam chest panel is 232 logical
pixels wide, including the DROP column.

Choose an original image to install the kit, or an existing **Kit v24** image
to install the latest updates. Both paths write a new copy. Images enlarged by
v0.10 or the earlier separate panel installer can receive the Omega fix.
Images with all current updates are recognized and need no update. Older
kits still require the original image.

Boot the new ISO normally and load in-game memory-card saves. Old PCSX2
savestates contain the old program code and can restore the old panel.

The separate kit source is unavailable, so the renderer update is generated
from the existing verified v24 bundles. Both native Rust programs embed the
same overlays and verify the complete v24 boot-program hash before applying
them. The final boot program is read back and hash-checked. See
[the implementation and validation notes](docs/ps2-panel.md).

## How it works

1. Reads the ISO9660 root directory, finds `SYSTEM.CNF`, and takes the boot
   program named on its `BOOT2` line (e.g. `SLUS_209.63`).
2. Hashes that boot program (SHA-256) and looks for an embedded **bundle**
   made for exactly that original. A verified v24 disc can receive the
   latest updates; older kits, unknown discs and fully updated images are
   recognized and refused.
3. Copies the image and verifies its v24 boot program after applying the
   base bundle (or directly for a v24 upgrade). It applies the embedded
   renderer overlay, Omega warp fix and area Music Player update. It writes the
   final boot program and verifies its SHA-256 on read-back. If anything
   fails, its own half-written copy is removed.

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
| USA, v1.00, NTSC | SLUS_209.63 | v24 |
| Germany, v1.00, PAL | SLES_543.56 | v24 |
| Japan / Korea, v1.03, NTSC | SLPM_663.20 | v24 |
| International Zodiac Job System, v1.00, NTSC | SLPM_667.50 | v24 |

Kit v24 leaves Air Cutter Remora out of REMATCH (14 bosses): its arena plays
the fight's opening scene only during the prologue, so after the story's own
Remora fight the game stopped at its gate. A save that still has Remora's
fight set up by an earlier kit's rematch is put back to "won" when it loads.
Kit v23 added the RNG overlay to CHEST CONTENTS TRACK (v22); RESET JOB (v20,
v21) is IZJS only. Other discs (other regions, the USA demo) are reported as
unknown. Images carrying v19, v20, v22, v23 or v24 are recognized; v24 can be upgraded,
while older kits require your original image.

## PC versions (The Zodiac Age)

| Game | Program | Kit |
|---|---|---|
| FINAL FANTASY XII THE ZODIAC AGE (Steam), 1.0.4.0 | `x64\FFXII_TZA.exe`, SHA-256 `73461d08…` | v24 |
| FINAL FANTASY XII THE ZODIAC AGE (GOG), 1.0.4.0 GOG v2 | `x64\FFXII_TZA.exe`, SHA-256 `73461d08…` | v24 |

The two stores ship the same executable for these builds. Both use the same
verified PC kit, whose startup log identifies this shared build as Steam.

The kit brings the PS2 kit's menu and features to PC. F8, or
LB + LT + RB + D-pad Right on a controller, opens it in the field. SAVE STATE
/ LOAD STATE, SAVE GAME / LOAD GAME (the game's own save screen, anywhere),
GIL / LP / EXP, WARP TO, ADD ITEMS, CHANGE HP / MP, REMATCH, ONE HIT K.O,
STATUS EFFECT / AILMENT, GET ALL, FILL LICENSES and RESET JOB (both job
boards), CHEST CONTENTS TRACK with its panel, and MUSIC PLAYER. The PS2's
Unused Map and the Air Cutter Remora rematch are unavailable on PC. The
kit writes a log to `x64\SkyPiratesKit\SkyPiratesKit.log`.
Other versions of the program are reported as not supported; on them the
kit, if copied by hand, only writes its log and stays off.

If a game-test build of the kit is installed, uninstall it first (this
patcher's Uninstall removes it too).

1. **Find Steam** searches Steam's libraries using its registry entry,
   `steamapps/libraryfolders.vdf` and `appmanifest_595520.acf`. **Find GOG**
   checks the registered game path for GOG product `1103209100`, then
   `C:\GOG Games` and the default GOG Galaxy games directory.
2. **Build.** The SHA-256 of `FFXII_TZA.exe` must be one a PC bundle
   (`bundles/*.spkw`, format in `tools/make_pc_bundle.py`) was tested on.
3. **Install** adds `x64\dinput8.dll` (the kit's loader) and
   `x64\SkyPiratesKit\SkyPiratesKit.dll`, each written as a new file and read
   back, then the record `x64\SkyPiratesKit\installed.txt` with each file's
   SHA-256. It refuses if any of these files already exists (for example
   another mod's `dinput8.dll`) and removes what it wrote if anything fails.
   No game file is changed, so Steam updates and "Verify integrity of game
   files" do not conflict with it.
4. **Uninstall** removes the recorded files whose content is unchanged, the
   kit's log and the record, and the kit's folder if it is then empty. A
   recorded file changed since is kept and named. While the game runs,
   nothing is removed ("close the game and try again").

The shared PC bundle (`bundles/tza-steam-v<N>.spkw`) holds the kit's own two DLLs
and the build hashes, no game bytes. `make_pc_bundle.py` reads the builds from the kit's edition header, so
the patcher offers the kit for exactly the builds the kit accepts.

To rebuild the Steam update's embedded code with Clang and Python, run
`python tools/tza_update.py bundles/tza-steam-v24-update.spku`. The extension
uses the installed game's music and is applied only to the verified v24 kit.
Regenerate the four PS2 Music Player overlays with
`python tools/ps2_music.py --assembler <path to ee-as>` using the PS2DEV
GNU assembler. Both patcher programs embed the generated overlays.

Regenerate the PS2 and Steam Rare Game Tracker overlays with
`python tools/rare_game.py --zig <path to zig>` using Zig 0.15.2.
`python -m unittest discover -s tools -p test_rare_game.py -v` exercises the
compiled tracker routines with Unicorn on all five supported builds.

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

For the Steam version: build the PC kit (`source/pc/build.ps1` in the kit
tree) with the tested builds in `source/pc/editions/tza_steam.h`, then
`python tools/make_pc_bundle.py <kit build folder> bundles/tza-steam-v<N>.spkw --edition <tza_steam.h> --kit-version N --name "FINAL FANTASY XII THE ZODIAC AGE (Steam)"`.
A test build of the patcher can add bundles from another folder at compile
time (`SPK_TEST_BUNDLES=<folder>`, with its own `CARGO_TARGET_DIR`); release
builds never set it.

For a PS2 disc:

1. Build and test the kit ISO for that edition with the kit's own build
   (`source/build.ps1 -Edition <id>` in the kit tree; the kit source is not
   part of this repository).
2. `python tools/make_bundle.py <original.iso> <kit.iso> bundles/<id>-v<N>.spkb --kit-version N --name "<edition name>"`
3. Rebuild the patcher; the bundle is embedded automatically. The patcher
   installs and lists only the newest bundle of each disc; older bundles can
   stay so that images patched with them are recognised.

Historical checks for patcher 0.9 (the smaller-panel releases): from the original images the patcher writes images
byte-identical to the tested v24 releases (USA SHA-256 `c75095bd…`, Germany
`50a64e93…`, Japan/Korea `67993e83…`, IZJS `a9e14fad…`) and names images that
already carry a kit by their version. On a copy of the Steam game's x64
folder (program 1.0.4.0) it installs exactly the loader, the kit and the
record, and uninstall (also of a game-test kit) leaves the folder exactly as
before.
