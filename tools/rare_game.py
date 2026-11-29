"""Build the shared Rare Game Tracker and the verified Kit v24 hook overlays."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from ps2_music import LAYOUTS, jump_target, signed16
from ps2_panel import Bundle, encode_overlay, resize_v24, sparse_kit, u32


ROOT = Path(__file__).resolve().parents[1]
BUNDLES = ROOT / "bundles"
SOURCE = Path(__file__).resolve().parent
VM_LAYOUTS = {
    "SLUS_209.63": (0x55b8e0, 25, 18),
    "SLES_543.56": (0x55f9e0, 25, 18),
    "SLPM_663.20": (0x5930e0, 25, 18),
    "SLPM_667.50": (0x55e3e0, 30, 19),
}
PS2_LOOT_SEEDS = {
    "SLUS_209.63": 0x4b1700,
    "SLES_543.56": 0x4b5c10,
    "SLPM_663.20": 0x4ea0f0,
    "SLPM_667.50": 0x4b4310,
}
STEAM_BASE = 0x91000
STEAM_SYMBOLS = {
    "sample": 0x8ac48, "chest_tracking": 0x47204, "panel_pixels": 0x49950,
    "normal_frame": 0xd1e6, "skip_panel": 0xb280, "show_panel": 0xb262,
    "upload_panel": 0xdd30, "peek_rng": 0x9820,
}


def ps2_peek_rng(image, width_guard):
    # The original chest panel calls the read-only predictor at offsets -1..3.
    matches = []
    for start in range(width_guard + 0x54, width_guard + 0x60, 4):
        setup_a0, setup_a1, call, advance, limit = struct.unpack_from("<5I", image, start)
        if ((setup_a0, setup_a1, advance, limit) == (0x2644ffff, 0x0200282d, 0x26520001, 0x2a430005)
                and call >> 26 == 3):
            matches.append(jump_target(call))
    if len(matches) != 1:
        raise ValueError("unrecognized PS2 chest RNG predictor call")
    return matches[0]


def linked_text(path, base):
    image = path.read_bytes()
    if image[:4] != b"\x7fELF" or image[5] != 1:
        raise ValueError("expected a little-endian linked ELF")
    elf64 = image[4] == 2
    offset = struct.unpack_from("<Q" if elf64 else "<I", image, 40 if elf64 else 32)[0]
    size, count, name_index = struct.unpack_from("<HHH", image, 58 if elf64 else 46)
    header = "<IIQQQQIIQQ" if elf64 else "<10I"
    sections = [struct.unpack_from(header, image, offset + i * size) for i in range(count)]

    def body(section):
        return image[section[4]:section[4] + section[5]]

    def name(strings, start):
        return strings[start:strings.index(b"\0", start)].decode("ascii")

    names = body(sections[name_index])
    code_section = next(section for section in sections if name(names, section[0]) == ".text")
    if code_section[3] != base:
        raise ValueError("tracker code linked at an unexpected address")
    code = body(code_section)
    symtab = next(section for section in sections if section[1] == 2)
    syms = body(sections[symtab[6]])
    symbols = {}
    for item in struct.iter_unpack("<IBBHQQ" if elf64 else "<IIIBBH", body(symtab)):
        symbols[name(syms, item[0])] = item[4 if elf64 else 1]
    return code, symbols


def compile_tracker(zig, tmp, base, defines, *, steam):
    architecture = ["--target=x86_64-none-elf", "-fpie", "-mno-red-zone"] if steam else [
        "--target=mipsel-none-elf", "-march=mips2", "-mabi=32", "-mfp32", "-mno-abicalls", "-G0", "-fno-pic",
    ]
    native = "steam" if steam else "ps2"
    entry = "rare_frame" if steam else "rare_gate"
    c_obj, asm_obj = tmp / "tracker.o", tmp / "hooks.o"
    syntax = tmp / "hooks.s"
    src = (SOURCE / f"rare_game_{native}.s").read_text(encoding="ascii")
    constants = "" if steam else "".join(f".equ {key}, {value:#x}\n" for key, value in defines.items())
    syntax.write_text(constants + src, encoding="ascii")
    compiler = [zig, "clang", *architecture]
    subprocess.run([*compiler, "-Oz", "-ffreestanding", "-fno-builtin", "-fno-stack-protector",
                    "-fno-asynchronous-unwind-tables", "-c", SOURCE / "rare_game.c", "-o", c_obj,
                    *[f"-D{key}={value}" for key, value in defines.items() if key.endswith("_ACTOR")]], check=True)
    subprocess.run([*compiler, "-Wno-unused-command-line-argument", "-c", syntax, "-o", asm_obj], check=True)
    link = tmp / "tracker.ld"
    symbols = "".join(f"{key} = {value:#x};\n" for key, value in defines.items()) if steam else ""
    link.write_text(symbols + f"SECTIONS {{\n  .text {base:#x} : "
                    "{ *(.text*) *(.rodata*) *(.srodata*) *(.sdata*) }\n}\n", encoding="ascii")
    elf = tmp / "tracker.elf"
    subprocess.run([zig, "ld.lld", "-T", link, "-e", entry, "-o", elf, asm_obj, c_obj], check=True)
    return linked_text(elf, base)


def apply_music(path, raw):
    music = path.read_bytes()
    if music[:4] != b"SPKM":
        raise ValueError("expected the existing area music overlay")
    pos = 46 + struct.unpack_from("<H", music, 44)[0]
    run_count = u32(music, pos)
    pos += 4
    for _ in range(run_count):
        offset, length = struct.unpack_from("<II", music, pos)
        pos += 8 + length
        raw[offset:offset + length] = music[pos:pos + length]
        pos += length
    if pos != len(music):
        raise ValueError("unexpected area music overlay size")


def ps2(edition, zig, tmp):
    bundle = Bundle.read(BUNDLES / f"{edition}-v24.spkb")
    base = sparse_kit(bundle)
    original, panel = resize_v24(base)
    source = bytearray(original)
    apply_music(BUNDLES / f"{edition}-v24-area-music.spkm", source)
    out = bytearray(source)
    kit_offset, kit_base, _, current_size = struct.unpack_from("<4I", source, 0xd8)
    location = (current_size + 15) & ~15
    address = kit_base + location

    def game_address(offset):
        return kit_base + offset - kit_offset

    def kit_word(address):
        return u32(source, kit_offset + address - kit_base)

    layout = LAYOUTS[bundle.serial]
    map_getter = jump_target(kit_word(layout.action_guard - 8))
    map_address = ((kit_word(map_getter) & 0xffff) << 16) | (kit_word(map_getter + 4) & 0xffff)
    pixel, width_guard, transfer = (panel["instruction_sites"][i] for i in (0, 2, 4))
    transfer -= 12
    upload = transfer + 96
    old_rows = u32(source, upload)
    gate = width_guard - 0xb4
    branch, delay = u32(source, gate), u32(source, gate + 4)
    load_chest = u32(source, gate - 4)
    chest_hi = u32(source, gate - 8) & 0xffff
    pixel_hi = u32(base, pixel) & 0xffff
    if branch >> 16 != 0x1040 or delay >> 16 != 0x3c02 or load_chest >> 16 != 0x8c42 or old_rows >> 26 != 3:
        raise ValueError(f"{edition}: unrecognized panel control flow")

    vm, crypt_actor, spee_actor = VM_LAYOUTS[bundle.serial]
    code, entries = compile_tracker(zig, tmp, address, {
        "CURRENT_MAP": map_address, "FIELD_VM": vm,
        "LOOT_SEED": PS2_LOOT_SEEDS[bundle.serial],
        "SKIP_PANEL": game_address(gate) + 4 + signed16(branch) * 4,
        "SHOW_PANEL": game_address(gate + 8), "PANEL_DATA_HI": delay & 0xffff,
        "CHEST_TRACKING": (chest_hi << 16) + signed16(load_chest),
        "PANEL_PIXELS": (pixel_hi << 16) + signed16(u32(base, pixel + 52)),
        "PANEL_FIRST_ROW": (pixel_hi << 16) + signed16(u32(base, pixel + 4)),
        "PANEL_ROW_COUNT": (pixel_hi << 16) + signed16(u32(base, pixel + 12)),
        "PANEL_POSITION": panel["helpers"]["position"],
        "CHEST_ROWS": jump_target(old_rows), "CRYPT_ACTOR": crypt_actor, "SPEE_ACTOR": spee_actor,
        "PEEK_RNG": ps2_peek_rng(source, width_guard),
    }, steam=False)
    end = (location + len(code) + 3) & ~3
    if end >= 0x20000 or kit_offset + end > len(source) or any(source[kit_offset + current_size:kit_offset + end]):
        raise ValueError(f"{edition}: tracker exceeds the Kit's reserved memory")
    struct.pack_into("<II", out, 0xe4, end, end)
    struct.pack_into("<II", out, gate, 0x08000000 | (entries["rare_gate"] >> 2), 0)
    struct.pack_into("<I", out, upload, 0x0c000000 | (entries["rare_rows"] >> 2))
    # Six logical rows leave room for the wider chest strip in the stock
    # 196-by-20 scratch buffer. Compute the new size only for the chest panel.
    for site, before, after in (
        (width_guard + 56, 0x6442fec2, 0x0c000000 | (entries["panel_x"] >> 2)),
        (transfer + 12, 0x24050008, 0x24050006),
        (transfer + 20, 0x28430008, 0x28430006),
        (transfer + 112, 0x0c000000 | (panel["helpers"]["position"] >> 2),
         0x0c000000 | (entries["panel_position"] >> 2)),
        (transfer + 152, 0x24020126, 0x0c000000 | (entries["panel_width"] >> 2)),
    ):
        if u32(source, site) != before:
            raise ValueError(f"{edition}: unexpected chest width instruction at {site:#x}")
        struct.pack_into("<I", out, site, after)
    out[kit_offset + location:kit_offset + location + len(code)] = code
    return encode_overlay(bundle, source, out, b"SPKR", join_gap=16)


def steam(zig, tmp):
    code, entries = compile_tracker(zig, tmp, STEAM_BASE, STEAM_SYMBOLS, steam=True)
    return struct.pack("<4I", *(entries[symbol] for symbol in ("rare_frame", "rare_gate", "rare_rows", "panel_place"))) + code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zig", default="zig")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--build-dir", type=Path, default=ROOT / "target")
    args = parser.parse_args()
    args.build_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.build_dir.resolve()) as path:
        tmp = Path(path)
        outputs = {f"{edition}-v24-rare-game.spkr": ps2(edition, args.zig, tmp)
                   for edition in ("usa", "germany", "japan-korea", "izjs")}
        outputs["tza-steam-v24-rare-game.spku"] = steam(args.zig, tmp)
    for name, data in outputs.items():
        destination = BUNDLES / name
        if args.check:
            if destination.read_bytes() != data:
                raise ValueError(f"{name}: tracker bundle differs from source")
        else:
            destination.write_bytes(data)


if __name__ == "__main__":
    main()
