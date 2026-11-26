"""Execute the shipped PS2 music extension with controlled native audio calls."""

from pathlib import Path
import struct
import unittest

import unicorn as uc
from unicorn import mips_const as mr

from ps2_music import LAYOUTS, jump_target, signed16
from ps2_panel import Bundle, resize_v24, sparse_kit, u32


BUNDLES = Path(__file__).resolve().parents[1] / "bundles"
ROOM_AREAS = {289: 16, 307: 16, 701: 39}
ROOM_MUSIC = {289: 41, 307: 44, 701: 62}
RETURN = 0x780000
STACK = 0x7F0000
MAP_TABLE = 0x760000


def apply_overlay(path, raw):
    stem = path.stem.removesuffix("-v24")
    data = (BUNDLES / f"{stem}-v24-area-music.spkm").read_bytes()
    assert data[:4] == b"SPKM"
    at = 44
    at += 2 + struct.unpack_from("<H", data, at)[0]
    count = u32(data, at)
    at += 4
    updated = bytearray(raw)
    for _ in range(count):
        offset, length = struct.unpack_from("<II", data, at)
        at += 8
        updated[offset:offset + length] = data[at + length:at + 2 * length]
        at += 2 * length
    assert at == len(data)
    return updated


class Ps2MusicMachine:
    def __init__(self, path):
        bundle = Bundle.read(path)
        self.layout = layout = LAYOUTS[bundle.serial]
        original, _ = resize_v24(sparse_kit(bundle))
        elf_offset, self.kit = struct.unpack_from("<II", original, 0xd8)
        revised = apply_overlay(path, original)

        def word(address, source=revised):
            return u32(source, elf_offset + address - self.kit)

        start = jump_target(word(layout.action_guard + 0x10, original))
        self.select_entry = jump_target(word(layout.action_guard + 0x10))
        self.poll_entry = jump_target(word(layout.poll_call))
        self.render_entry = jump_target(word(layout.render_row))
        hooks = {jump_target(u32(revised, address - layout.game_segment + 0x1000))
                 for address in layout.default_calls}
        assert len(hooks) == 1
        self.bgm_entry = hooks.pop()
        self.row_count = word(layout.music_count) & 0xffff
        self.row_table = self.select_entry + 0x440
        label_branch = layout.render_row + 0x14
        self.render_label = label_branch + 4 + signed16(word(label_branch, original)) * 4
        self.native = {
            jump_target(word(layout.action_guard - 8)): "room",
            layout.room_area: "area",
            layout.native_default: "default",
            jump_target(word(start + 0x0c, original)): "current",
            jump_target(word(start + 0x1c, original)): "stop",
            jump_target(word(start + 0x24, original)): "clear",
            jump_target(word(start + 0x54, original)): "request",
            jump_target(word(layout.poll_guard + 0x28, original)): "status",
            jump_target(word(layout.poll_guard + 0x3c, original)): "play",
        }
        self.cpu = uc.Uc(uc.UC_ARCH_MIPS, uc.UC_MODE_MIPS64 | uc.UC_MODE_LITTLE_ENDIAN)
        self.cpu.mem_map(0x100000, 0x700000)
        self.cpu.mem_write(self.kit, bytes(revised[elf_offset:elf_offset + u32(revised, 0xe4)]))
        self.cpu.mem_write(layout.map_records, struct.pack("<I", MAP_TABLE))
        self.cpu.mem_write(MAP_TABLE + 4, struct.pack("<II", 0x30, 0x2448))
        self.cpu.hook_add(uc.UC_HOOK_CODE, self.on_instruction)
        self.room = 289
        self.current = ROOM_MUSIC[self.room]
        self.status = 4
        self.calls = []

    def on_instruction(self, cpu, pc, _size, _data):
        if pc == self.render_label:
            self.label = bytes(cpu.mem_read(cpu.reg_read(mr.UC_MIPS_REG_A0), 20)).split(b"\0")[0]
            cpu.emu_stop()
            return
        action = self.native.get(pc)
        if action is None:
            return
        track = cpu.reg_read(mr.UC_MIPS_REG_A0)
        result = 0
        if action == "room":
            result = self.room
        elif action == "area":
            result = ROOM_AREAS.get(track, 1)
        elif action == "default":
            result = ROOM_MUSIC[self.room]
        elif action == "current":
            result = self.current
        elif action == "status":
            result = self.status
        elif action == "stop":
            self.calls.append(("stop", track))
            self.current = -1
        elif action == "play":
            self.calls.append(("play", track))
            self.current = track
        elif action == "request":
            self.calls.append(("request", track))
        cpu.reg_write(mr.UC_MIPS_REG_V0, result & 0xffffffffffffffff)
        cpu.reg_write(mr.UC_MIPS_REG_PC, cpu.reg_read(mr.UC_MIPS_REG_RA))

    def run(self, entry, arg=0, stop=RETURN):
        self.cpu.reg_write(mr.UC_MIPS_REG_SP, STACK)
        self.cpu.reg_write(mr.UC_MIPS_REG_RA, RETURN)
        self.cpu.reg_write(mr.UC_MIPS_REG_A0, arg)
        self.cpu.emu_start(entry, RETURN, count=320)
        assert self.cpu.reg_read(mr.UC_MIPS_REG_PC) == stop
        result = self.cpu.reg_read(mr.UC_MIPS_REG_V0) & 0xffffffff
        return result if result < 0x80000000 else result - 0x100000000

    def select(self, track):
        self.run(self.select_entry, track)

    def poll(self):
        self.run(self.poll_entry)

    def zone_music(self, room):
        self.room = room
        return self.run(self.bgm_entry)


class Ps2AreaMusicTests(unittest.TestCase):
    def test_region_scope_and_revert_on_all_discs(self):
        for path in sorted(BUNDLES.glob("*-v24.spkb")):
            with self.subTest(edition=path.name):
                game = Ps2MusicMachine(path)
                self.assertEqual(game.row_count, 91)
                self.assertEqual(bytes(game.cpu.mem_read(game.row_table, 3)), b"\xff\x0f\x10")
                game.cpu.reg_write(mr.UC_MIPS_REG_S2, 1)
                game.run(game.render_entry, stop=game.render_label)
                self.assertEqual(game.label, b"REVERT TO ORIGINAL")

                game.select(15)
                game.poll()
                self.assertEqual(game.current, -1)
                game.status = 5
                game.poll()
                self.assertEqual(game.current, 15)
                self.assertEqual(game.zone_music(307), 15)
                game.poll()
                self.assertEqual(game.calls.count(("play", 15)), 1)

                game.select(16)
                game.poll()
                self.assertEqual(game.zone_music(289), 16)
                game.select(0)
                self.assertEqual(game.current, -1)
                self.assertEqual(game.zone_music(307), -1)
                game.select(255)
                game.poll()
                self.assertEqual(game.current, 44)
                self.assertEqual(game.zone_music(289), 41)

                game.status = 4
                game.select(17)
                self.assertEqual(game.zone_music(701), 62)
                game.status = 5
                game.poll()
                self.assertNotIn(("play", 17), game.calls)
                self.assertEqual(game.zone_music(307), 44)


if __name__ == "__main__":
    unittest.main()
