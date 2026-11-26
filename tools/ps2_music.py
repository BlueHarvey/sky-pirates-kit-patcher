"""Build reversible area-music overlays from Kit v24 and the panel overlays."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from ps2_panel import Bundle, encode_overlay, resize_v24, sparse_kit, u32


@dataclass(frozen=True)
class Layout:
    more_count: int
    action_guard: int
    poll_guard: int
    poll_call: int
    music_count: int
    select_table: int
    render_row: int
    map_records: int
    native_default: int
    default_calls: tuple[int, ...]
    script_stop_wait: int
    game_segment: int = 0x180000


LAYOUTS = {
    "SLUS_209.63": Layout(
        0x5a16e0, 0x5a2628, 0x5a17dc, 0x5a2ba4, 0x5a193c, 0x5a1db4, 0x5a3b30,
        0x55c5b4, 0x1ecfc8, (0x1e48f0, 0x1fca54, 0x1fcdcc, 0x340aa0), 0x1e0f40,
    ),
    "SLES_543.56": Layout(
        0x5a56e0, 0x5a6628, 0x5a57dc, 0x5a6ba4, 0x5a593c, 0x5a5db4, 0x5a7bb8,
        0x5606b4, 0x1ed2b8, (0x1e4ba8, 0x1fce44, 0x1fd1dc, 0x341c60), 0x1e11f8,
    ),
    "SLPM_663.20": Layout(
        0x5dc6f0, 0x5dd634, 0x5dc7ec, 0x5ddbb0, 0x5dc94c, 0x5dcdc4, 0x5df0d8,
        0x593db4, 0x22c110, (0x223d70, 0x23baec, 0x23be64, 0x37ca68), 0x2203d0, 0x1c0000,
    ),
    "SLPM_667.50": Layout(
        0x5a4cc0, 0x5a5c48, 0x5a4dbc, 0x5a6200, 0x5a4f14, 0x5a539c, 0x5a7730,
        0x55f0b4, 0x1ed510, (0x1e4e08, 0x1fd084, 0x1fd41c, 0x3434b0), 0x1e1458,
    ),
}

TRACK_OFFSET = 0xa00

# Entry points in the native BGM group, relative to the Kit's PLAY BGM call.
# Each replacement resumes after the original stack setup saved by the guard.
PLAY_PROLOGUES = (
    ("PLAY_START", -0x138, 0x27bdfff0),
    ("PLAY_FADE", -0xc8, 0x27bdffe0),
    ("PLAY_RESUME", -0x38, 0x27bdfff0),
    ("PLAY_REPLACE", 0x40, 0x27bdffe0),
)

def assemble(assembler, defines, build_dir):
    with TemporaryDirectory(dir=build_dir) as tmp:
        obj = Path(tmp) / "ps2_music.o"
        source = Path(tmp) / "ps2_music.s"
        constants = "".join(f".equ {name}, {value:#x}\n" for name, value in defines.items())
        source.write_text(constants + Path(__file__).with_suffix(".s").read_text(encoding="ascii"), encoding="ascii")
        subprocess.run([assembler, "-EL", "-o", obj, source], check=True)
        data = obj.read_bytes()
    shoff = u32(data, 32)
    shsize, count, strings = struct.unpack_from("<HHH", data, 46)
    text_section = None
    strings_at = u32(data, shoff + strings * shsize + 16)
    for index in range(count):
        header = shoff + index * shsize
        name = strings_at + u32(data, header)
        if data[name:name+6] == b".text\0":
            text_section = index, u32(data, header + 16), u32(data, header + 20)
    if text_section is None:
        raise ValueError("Missing PS2 music code section")
    index, offset, size = text_section
    for header in range(shoff, shoff + count * shsize, shsize):
        if u32(data, header + 4) in (4, 9) and u32(data, header + 28) == index:
            raise ValueError("PS2 music code contains unresolved relocations")
    return data[offset:offset+size]


def signed16(word):
    return ((word & 0xffff) ^ 0x8000) - 0x8000


def jump_target(word):
    return (word & 0x03ffffff) << 2


def continuity_sites(layout, current, stop, clear):
    # These instructions were verified against the boot programs of each edition.
    # The offsets describe the native BGM group and the room loader's BGM phase.
    transition = layout.default_calls[3] - 0xb0
    return (
        ("STOP_BGM", stop, 0x27bdffe0, 0xffb00000),
        ("FADE_BGM", current + 0x80, 0x27bdffe0, 0xffb00000),
        ("RELEASE_SLOT", clear - 0xe0, 0x27bdffe0, 0xffb10008),
        ("SCHEDULE_STOP", clear + 0x600, 0x27bdffe0, 0xffb00000),
        ("FIELD_MUSIC", transition, 0x0c000000 | ((current + 0x60) >> 2), 0x2404ffff),
        ("WAIT_FOR_STOP", layout.script_stop_wait, 0x0c000000 | ((stop + 0x228) >> 2), None),
    )


def overlay(bundle, assembler, build_dir):
    layout = LAYOUTS[bundle.serial]
    resized, _ = resize_v24(sparse_kit(bundle))
    original = bytearray(resized)
    elf_offset, kit, _, panel_size = struct.unpack_from("<4I", original, 0xd8)
    for site in layout.default_calls:
        # The native call's expected word follows from its verified target.
        pos = site - layout.game_segment + 0x1000
        struct.pack_into("<I", original, pos, 0x0c000000 | (layout.native_default >> 2))

    def file_offset(address):
        return elf_offset + address - kit if address >= kit else address - layout.game_segment + 0x1000

    def word(address):
        return u32(original, file_offset(address))

    play = jump_target(word(layout.poll_guard + 0x3c))
    for _, displacement, prologue in PLAY_PROLOGUES:
        struct.pack_into("<II", original, file_offset(play + displacement), prologue, 0xffb00000)
    start = jump_target(word(layout.action_guard + 0x10))
    current = jump_target(word(start + 0x0c))
    stop = jump_target(word(start + 0x1c))
    clear = jump_target(word(start + 0x24))
    continuity = continuity_sites(layout, current, stop, clear)
    for _, address, first, second in continuity:
        struct.pack_into("<I", original, file_offset(address), first)
        if second is not None:
            struct.pack_into("<I", original, file_offset(address + 4), second)
    revised = bytearray(original)

    def replace(address, before, after):
        if word(address) != before:
            raise ValueError(f"{bundle.serial}: unexpected word at {address:#x}")
        struct.pack_into("<I", revised, file_offset(address), after)

    added_at = (panel_size + 15) & ~15
    base = kit + added_at
    table = base + TRACK_OFFSET
    pending = ((word(start + 0x2c) & 0xffff) << 16) + signed16(word(start + 0x30))
    old_table = ((word(layout.select_table) & 0xffff) << 16) + signed16(word(layout.select_table + 4))
    old_tracks = file_offset(old_table)
    count = word(layout.music_count) & 0xffff
    if count != 90 or not all(0 < n < 255 for n in original[old_tracks:old_tracks + count - 1]):
        raise ValueError(f"{bundle.serial}: invalid music menu track list")
    render = layout.render_row
    label_branch = render + 0x14
    current_map = jump_target(word(layout.action_guard - 8))
    field_ready = current_map + 0x10
    incoming_high = word(field_ready + 0x28)
    incoming_low = word(field_ready + 0x30)
    if incoming_high >> 16 != 0x3c04 or incoming_low >> 16 != 0x3484:
        raise ValueError(f"{bundle.serial}: invalid field readiness address")
    incoming_map = ((incoming_high & 0xffff) << 16) | (incoming_low & 0xffff)
    code = assemble(assembler, {
        "MUSIC_BASE": base,
        "TRACK_TABLE": table,
        "CURRENT_MAP": current_map,
        "FIELD_READY": field_ready,
        "INCOMING_MAP": incoming_map,
        "MAP_RECORDS": layout.map_records,
        "NATIVE_DEFAULT": layout.native_default,
        "CURRENT_BGM": current,
        "CLEAR_PRELOADS": clear,
        "REQUEST_BGM": jump_target(word(start + 0x54)),
        "BGM_STATUS": jump_target(word(layout.poll_guard + 0x28)),
        "PLAY_BGM": play,
        "KIT_PENDING": pending,
        "RENDER_STOP": render + 8,
        "RENDER_TRACK": render + 0x1c,
        "RENDER_LABEL": label_branch + 4 + signed16(word(label_branch)) * 4,
        "FIELD_MUSIC_DONE": layout.default_calls[3] + 0x78,
        "NATIVE_WAIT_FOR_STOP": stop + 0x228,
        **{name: address for name, address, _, _ in continuity},
        **{name: play + displacement for name, displacement, _ in PLAY_PROLOGUES},
    }, build_dir)
    if len(code) != TRACK_OFFSET:
        raise ValueError("Unexpected PS2 music extension layout")
    code += bytes([255]) + original[old_tracks:old_tracks + count - 1]
    code += bytes(-len(code) % 4)
    end = added_at + len(code)
    if end > 0x20000 or elf_offset + end > len(original) or any(original[elf_offset + panel_size:elf_offset + end]):
        raise ValueError(f"{bundle.serial}: no empty space for the music extension")
    revised[elf_offset + added_at:elf_offset + end] = code
    struct.pack_into("<II", revised, 0xe4, end, end)

    replace(layout.more_count, 0x27bdfff0, 0x03e00008)
    replace(layout.more_count + 4, 0xffbf0000, 0x24020000 | (10 if bundle.serial == "SLPM_667.50" else 9))
    replace(layout.music_count, 0x2402005a, 0x2402005b)
    replace(layout.action_guard, 0x24030049, 0)
    action_branch = word(layout.action_guard + 4)
    if action_branch >> 16 != 0x1443:
        raise ValueError(f"{bundle.serial}: invalid field music guard")
    replace(layout.action_guard + 4, action_branch, 0)
    replace(layout.action_guard + 0x10, 0x0c000000 | (start >> 2), 0x0c000000 | (base >> 2))
    replace(layout.poll_call, 0x0c000000 | ((layout.poll_guard - 0x30) >> 2), 0x0c000000 | ((base + 8) >> 2))
    replace(render, 0x56400006, 0x08000000 | ((base + 24) >> 2))
    replace(render + 4, word(render + 4), 0)
    table_hi, table_lo = (table + 0x8000) >> 16, table & 0xffff
    replace(render + 0x20, 0x24420000 | (old_table & 0xffff), 0x24420000 | table_lo)
    replace(layout.select_table, 0x3c020000 | ((old_table + 0x8000) >> 16), 0x3c020000 | table_hi)
    replace(layout.select_table + 4, 0x24420000 | (old_table & 0xffff), 0x24420000 | table_lo)
    for site in layout.default_calls:
        replace(site, 0x0c000000 | (layout.native_default >> 2), 0x0c000000 | ((base + 16) >> 2))
    for index, (_, displacement, prologue) in enumerate(PLAY_PROLOGUES):
        address = play + displacement
        replace(address, prologue, 0x08000000 | ((base + 0x20 + index * 8) >> 2))
        replace(address + 4, 0xffb00000, 0)
    for index, (_, address, first, second) in enumerate(continuity):
        entry = base + 0x640 + index * 8
        opcode = 0x0c000000 if second is None else 0x08000000
        replace(address, first, opcode | (entry >> 2))
        if second is not None:
            replace(address + 4, second, 0)

    return encode_overlay(bundle, original, revised, b"SPKM")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assembler", default="ee-as", help="path to the PS2DEV GNU assembler")
    parser.add_argument("--check", action="store_true", help="verify the checked-in overlays")
    args = parser.parse_args()
    bundles = Path(__file__).resolve().parents[1] / "bundles"
    for name in ("usa", "germany", "japan-korea", "izjs"):
        bundle = Bundle.read(bundles / f"{name}-v24.spkb")
        data = overlay(bundle, args.assembler, bundles)
        target = bundles / f"{name}-v24-area-music.spkm"
        if args.check:
            if target.read_bytes() != data:
                raise SystemExit(f"Overlay is not up to date: {target.name}")
        else:
            target.write_bytes(data)
        print(target.name)
