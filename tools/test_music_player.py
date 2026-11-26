"""Run the embedded Steam music code with controlled native audio responses.

Requires unicorn==2.1.4. No game files are needed for these sequencing tests.
"""

import struct
import unittest
from pathlib import Path

from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64, Uc
from unicorn.x86_const import (
    UC_X86_REG_R8, UC_X86_REG_R9, UC_X86_REG_RAX, UC_X86_REG_RCX,
    UC_X86_REG_RDX, UC_X86_REG_RIP, UC_X86_REG_RSP,
)

CODE_ROOT = 0x180000000
CODE_RVA = 0x8F000
CURRENT_MAP = 0x21654C4
INCOMING_MAP = 0x1EED064
CURRENT_TRACK = 0x215EF44
ACTION = CODE_ROOT + 0x48868
TRACK = CODE_ROOT + 0x4886C
PENDING_TICKS = CODE_ROOT + 0x8AC38
SCOPE = CODE_ROOT + 0x8AC3C
MAP_RECORDS = 0x2099D88
ROOM_AREA = 0x264F90
NATIVE_BGM = 0x26DE00
NATIVE_REQUEST = 0x361630
NATIVE_STATUS = 0x360C20
NATIVE_RELEASE = 0x360E50
NATIVE_STOP = 0x2DEDE0
NATIVE_PLAY = 0x2DECE0
KIT_FRAME = CODE_ROOT + 0xD1E0
KIT_LINK = CODE_ROOT + 0xB300
KIT_QUEUE = CODE_ROOT + 0x33D9
RETURN = 0x120000
STACK = 0x700FF8
MAP_TABLE = 0x520000
FRAME = 0x400
ROOM_AREAS = {289: 16, 307: 16, 701: 39, 698: 42, 762: 49}
ROOM_MUSIC = {289: 41, 307: 44, 701: 62, 698: 41, 762: 62}


class MusicPlayerTest(unittest.TestCase):
    def setUp(self):
        self.cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        addresses = (
            CURRENT_MAP, INCOMING_MAP, CURRENT_TRACK, ACTION, PENDING_TICKS, STACK,
            NATIVE_REQUEST, NATIVE_STATUS, NATIVE_RELEASE, NATIVE_STOP, NATIVE_PLAY,
            KIT_FRAME, KIT_LINK, KIT_QUEUE, RETURN,
            MAP_RECORDS, MAP_TABLE, ROOM_AREA, NATIVE_BGM,
        )
        for page in {address & ~0xfff for address in addresses}:
            self.cpu.mem_map(page, 0x1000)
        for target in (KIT_FRAME, KIT_LINK, KIT_QUEUE, ROOM_AREA, NATIVE_BGM,
                       NATIVE_REQUEST, NATIVE_STATUS, NATIVE_RELEASE, NATIVE_STOP, NATIVE_PLAY):
            self.cpu.mem_write(target, b"\xc3")
        code = Path(__file__).resolve().parents[1] / "bundles/tza-steam-v24-update.spku"
        blob = code.read_bytes()
        self.cpu.mem_map(CODE_ROOT + CODE_RVA, (len(blob) + 0xfff) & ~0xfff)
        self.cpu.mem_write(CODE_ROOT + CODE_RVA, blob)
        self.cpu.hook_add(UC_HOOK_CODE, self.on_instruction)
        self.put(CURRENT_MAP, 698)
        self.put(INCOMING_MAP, -1)
        self.put(CURRENT_TRACK, 41)
        self.put(ACTION, 13)
        self.cpu.mem_write(MAP_RECORDS, struct.pack("<Q", MAP_TABLE))
        self.put(MAP_TABLE + 4, 0x30)
        self.put(MAP_TABLE + 8, 0x2448)
        self.status = 4
        self.calls = []
        self.hooks = {}

    def put(self, address, value):
        self.cpu.mem_write(address, struct.pack("<i", value))

    def get(self, address):
        return struct.unpack("<i", self.cpu.mem_read(address, 4))[0]

    def return_to_caller(self):
        cpu = self.cpu
        stack = cpu.reg_read(UC_X86_REG_RSP)
        target = struct.unpack("<Q", cpu.mem_read(stack, 8))[0]
        cpu.reg_write(UC_X86_REG_RSP, stack + 8)
        cpu.reg_write(UC_X86_REG_RIP, target)

    def on_instruction(self, cpu, address, _, __):
        if address == KIT_FRAME:
            cpu.emu_stop()
            return
        if address == ROOM_AREA:
            cpu.reg_write(UC_X86_REG_RAX, ROOM_AREAS.get(cpu.reg_read(UC_X86_REG_RCX), 1))
            self.return_to_caller()
            return
        if address == NATIVE_BGM:
            cpu.reg_write(UC_X86_REG_RAX, ROOM_MUSIC[self.get(CURRENT_MAP)])
            self.return_to_caller()
            return
        if address == KIT_LINK:
            self.assertEqual(cpu.reg_read(UC_X86_REG_RDX), 0xE8)
            self.assertEqual(cpu.reg_read(UC_X86_REG_R8), NATIVE_BGM)
            self.hooks[cpu.reg_read(UC_X86_REG_RCX)] = cpu.reg_read(UC_X86_REG_R9)
            self.return_to_caller()
            return
        if address == KIT_QUEUE:
            self.put(ACTION, cpu.reg_read(UC_X86_REG_RCX))
            self.put(TRACK, cpu.reg_read(UC_X86_REG_RDX))
            self.return_to_caller()
            return
        actions = {
            NATIVE_REQUEST: "request", NATIVE_STATUS: "status",
            NATIVE_RELEASE: "release", NATIVE_STOP: "stop", NATIVE_PLAY: "play",
        }
        if address not in actions:
            return
        track = cpu.reg_read(UC_X86_REG_RCX)
        self.calls.append((actions[address], track))
        if address == NATIVE_STATUS:
            cpu.reg_write(UC_X86_REG_RAX, self.status)
        elif address == NATIVE_PLAY:
            self.put(CURRENT_TRACK, track)
        elif address in (NATIVE_RELEASE, NATIVE_STOP) and track == self.get(CURRENT_TRACK):
            self.put(CURRENT_TRACK, -1)
        self.return_to_caller()

    def run_entry(self, offset):
        self.cpu.reg_write(UC_X86_REG_RSP, STACK)
        self.cpu.mem_write(STACK, struct.pack("<Q", RETURN))
        self.cpu.emu_start(CODE_ROOT + CODE_RVA + offset, RETURN, count=320)
        self.assertIn(self.cpu.reg_read(UC_X86_REG_RIP), (KIT_FRAME, RETURN))
        return struct.unpack("<i", struct.pack("<I", self.cpu.reg_read(UC_X86_REG_RAX) & 0xffffffff))[0]

    def select(self, track):
        self.put(TRACK, track)
        self.assertEqual(self.run_entry(0x2C0), 1)

    def zone_music(self, room):
        self.put(CURRENT_MAP, room)
        hook = self.hooks[0x35CC46]
        return self.run_entry(hook - CODE_ROOT - CODE_RVA)

    def test_stop_and_revert_are_the_first_two_choices(self):
        for row, label, track in ((0, b"STOP MUSIC", 0), (1, b"REVERT TO ORIGINAL", 255), (2, b"TRACK 007", 7)):
            with self.subTest(row=row):
                entry = self.cpu.mem_read(CODE_ROOT + CODE_RVA + 0x801 + 24 * row, 23)
                self.assertEqual(entry.split(b"\0", 1)[0], label)
                self.cpu.reg_write(UC_X86_REG_R8, row)
                self.run_entry(0x290)
                self.assertEqual(self.get(TRACK), track)

    def test_play_and_stop(self):
        self.select(7)
        self.assertEqual(self.calls, [("release", 41), ("request", 7)])
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), -1)
        self.status = 5
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), 7)
        self.assertEqual(self.calls[-1], ("play", 7))
        self.select(0)
        self.assertEqual(self.get(CURRENT_TRACK), -1)
        self.assertEqual(self.get(PENDING_TICKS), 0)

    def test_same_area_zone_exit_and_reentry(self):
        self.put(CURRENT_MAP, 289)
        self.status = 5
        self.select(7)
        self.run_entry(FRAME)
        self.assertEqual(set(self.hooks), {0x345413, 0x345784, 0x35CC46})
        self.assertEqual(self.zone_music(307), 7)
        self.run_entry(FRAME)
        self.assertEqual(self.calls.count(("play", 7)), 1)
        self.assertEqual(self.zone_music(701), 62)
        self.assertEqual(self.get(SCOPE), 0)
        self.assertEqual(self.zone_music(289), 41)

    def test_replace_mute_and_restore_current_room_default(self):
        self.put(CURRENT_MAP, 289)
        self.status = 5
        self.select(7)
        self.run_entry(FRAME)
        self.assertEqual(self.zone_music(307), 7)
        self.select(35)
        self.run_entry(FRAME)
        self.assertEqual(self.zone_music(289), 35)
        self.select(0)
        self.assertEqual(self.zone_music(307), -1)
        self.select(255)
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), 44)
        self.assertEqual(self.get(SCOPE), 0)
        self.assertEqual(self.zone_music(289), 41)

    def test_warp_cancels_preload_without_displacing_destination_music(self):
        self.select(7)
        self.status = 5
        self.put(INCOMING_MAP, 762)
        self.run_entry(FRAME)
        self.put(CURRENT_MAP, 762)
        self.put(INCOMING_MAP, -1)
        self.put(CURRENT_TRACK, 62)
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), 62)
        self.assertEqual(self.get(PENDING_TICKS), 0)
        self.assertNotIn(("play", 7), self.calls)


if __name__ == "__main__":
    unittest.main()
