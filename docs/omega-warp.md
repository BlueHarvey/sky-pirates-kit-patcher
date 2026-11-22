# Omega Warp To fix

Patcher v0.11 installs this fix on PS2 and Steam, alongside the existing
1.5× PS2 chest panel. Kit v24 is still the verified base; its version number
is separate from the patcher version.

## Behavior

WARP TO's 18-entry boss-destination list has an extra flag-offset table.
In v24, only Omega (index 15) has a nonzero offset: `0x0caf`. After a
successful warp the handler writes `1` to that fight-state byte. Zero is
the existing sentinel for skipping the extra write.

`core/src/omega.rs` changes that one u16 table entry to zero. The map/entrance
value stays `0x3bb5` (zone `0x3b5`, entrance 7). The other 17 entries, all
machine instructions, and the independent REMATCH descriptor stay unchanged.
REMATCH still writes `1` through its own `0x0caf` descriptor and retains its
existing additional preparation and undo lifecycle.

| Build | WARP TO entry file offset | Untouched REMATCH entry |
|---|---|---|
| USA boot ELF | `0x40713e` | `0x407446` |
| Germany boot ELF | `0x40c20e` | `0x40c516` |
| Japan/Korea boot ELF | `0x3fea56` | `0x3fed5e` |
| IZJS boot ELF | `0x40f0ee` | `0x40f3f6` |
| Steam kit DLL | `0x24bd6` | `0x24ede` |

The original kit source remains unavailable. These offsets refer to the
verified, embedded kit builds, not to arbitrary game programs. PS2 requires
the full v24 ELF hash before the panel and Omega changes. For updates from
v0.10, known edits are reversed only in memory and the complete original
v24 hash must match before proceeding. Merely finding the two expected bytes
never makes an input supported.

On Steam the complete original kit DLL must match SHA-256
`af44364eaea61095dd5c7ee647103e90d38f8ace568972069f98b49642f574a3`
before the two-byte edit. The loader and game executable are unchanged. The
install record contains the corrected DLL's hash, so normal uninstall works.

## Validation

`cargo test -p spk-core` checks the exact two-byte change on all four PS2
builds, restoration, unexpected-data refusal, the Steam DLL hash guard,
unchanged loader, overlay verification, and existing Steam install/uninstall
behavior.

`tools/test_omega_warp.py` executes the shipped MIPS and x64 menu handlers
using Unicorn 2.1.4. The game teleport call is stubbed, so this checks the kit's
destination request and flag writes without running the game. The old
unmodified tables are controls that reproduce the unwanted write. For all
256 possible initial values on all five builds, the updated WARP TO handler
leaves fight-state memory untouched and requests the same destination;
REMATCH still sets the fight-state byte to `1`. Failed and same-area warp
paths are checked too. PS2 rematch undo bookkeeping is stubbed in this test;
its reset callee executes unmodified. The EE MULT-with-destination extension
is handled explicitly because Unicorn implements standard MIPS.

```
python -m pip install unicorn==2.1.4
python -m unittest discover -s tools -p test_omega_warp.py -v
python -m unittest discover -s tools -p test_large_panel.py -v
python tools/ps2_panel.py --check
```

Native CLI integration checks cover original/v24/v0.10 PS2 installs,
whole-image equality of install and upgrade, exactly two changed bytes
relative to the previous full USA ISO, final-build recognition, rejection
of tampering outside the edits, and existing-output preservation. A separate
test-only CLI exercises Steam old-record removal, corrected-DLL installation,
record hashes and uninstall against a disposable fake game file; the release
program retains its real supported-game hashes.

No new game or PCSX2 session was captured for this fix. The chest renderer
is byte-for-byte unchanged from its previous PCSX2 validation. These Omega
tests execute the kit code and installers, not a full Omega fight in game.
