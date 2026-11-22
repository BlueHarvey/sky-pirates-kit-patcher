# PS2 panel integration

Patcher v0.10 installs Kit v24 plus the 1.5× panel in both its native Rust
programs. The Steam bundle and game files are unchanged. The original kit
source could not be recovered from the accessible PC or release attachments;
this update uses its existing v24 machine code as the verified base.

## Renderer

`tools/ps2_panel.py` contains the explicit R5900 encoder and transformation.
It checks all original instruction sites and reserved padding. Source-pixel
coordinates and font clipping remain logical; plotting and GS transfers use
physical coordinates. Eight logical rows become at most twelve physical
rows, so the larger panel fits the existing scratch buffer. Helpers are
placed after the kit's BSS inside its existing 128 KiB reservation. The
pixel routine preserves the original callee's register contract.

The changes are limited to twelve renderer instructions, the kit segment's
file/memory sizes, and its added helpers. The box and glyphs scale together.
The right margin and rendering guards remain unchanged. RNG, chest
predictions, game hooks and Steam code are not changed.

## Embedded overlays

Generate or verify the assets with the Python standard library:

```
python tools/ps2_panel.py
python tools/ps2_panel.py --check
python -m unittest discover -s tools -p test_large_panel.py -v
```

Only kit-owned bytes and a minimal segment header are needed for generation;
no game files are included. The checked-in `bundles/*-v24-panel15.spkp` files
are embedded by `core/build.rs`. Python is not a build or runtime dependency
for the regular Rust programs.

SPKP format, little endian:

- `SPKP`, u16 format 1, u16 base kit version, u32 ELF size;
- 32-byte SHA-256 of the complete base v24 ELF;
- u16 length and UTF-8 disc serial;
- u32 run count, then u32 ELF offset, u32 length, old bytes and new bytes.

Runs must be ordered, disjoint and inside the ELF. Before applying them,
`core/src/panel.rs` requires the full base hash and all old bytes. To recognize
an already-enlarged image, it requires every new byte, restores the old runs
in memory and checks the complete base hash. A marker by itself is never
accepted. This also recognizes the separate installer's output.

The core accepts original images and verified v24 images. It creates the
output exclusively, verifies the actually copied boot program, applies the
renderer overlay and checks the final program on read-back. Cleanup only
removes an output created by that call; a failed exclusive create cannot
remove an existing file.

## Validation

The renderer tests independently execute the emitted R5900 instructions to
check pixel coverage, clipping, register preservation, transfer rounding and
buffer bounds. They validate instruction signatures and permitted changes
for all four supported v24 bundles. Rust tests cover the overlay codec,
whole-program verification and refusal of tampering outside the edited runs.
Existing Steam installation/uninstallation tests remain applicable.

The USA output was rendered in PCSX2 2.4.0 with Vulkan at native resolution,
100% speed (30 game FPS, 60 VPS), using the user's USA Undub disc and a staged,
disposable prologue scene. The overlay was enabled away from a chest, so the
CHEST column shows `-`. Temporary controller-test code was removed. A fresh
boot of the finished ISO loaded the new helpers; a code-matched disposable
state was used for the final comparison. Input image hashes were unchanged.
Chest opening itself and a physical PS2 were not tested. The other three
layouts have automated bytecode/signature coverage, not gameplay tests.

v0.10's native-program integration checks are recorded with its GitHub
release: original-image install, v24 upgrade, recognition of already-enlarged
images, unknown-build and existing-output refusals, and the window-app flow.
