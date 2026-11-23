"""Run the embedded Steam music code with controlled native audio responses.

Requires unicorn==2.1.4. No game files are needed for these sequencing tests.
"""

import struct
import unittest
from pathlib import Path

from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_64, Uc
from unicorn.x86_const import UC_X86_REG_RAX, UC_X86_REG_RCX, UC_X86_REG_RIP, UC_X86_REG_RSP

CODE_ROOT = 0x180000000
CODE_RVA = 0x8F000
CURRENT_MAP = 0x21654C4
INCOMING_MAP = 0x1EED064
CURRENT_TRACK = 0x215EF44
ACTION = CODE_ROOT + 0x48868
TRACK = CODE_ROOT + 0x4886C
PENDING_TICKS = CODE_ROOT + 0x8AC38
NATIVE_REQUEST = 0x361630
NATIVE_STATUS = 0x360C20
NATIVE_RELEASE = 0x360E50
NATIVE_STOP = 0x2DEDE0
NATIVE_PLAY = 0x2DECE0
KIT_FRAME = CODE_ROOT + 0xD1E0
RETURN = 0x120000
STACK = 0x700FF8


class MusicPlayerTest(unittest.TestCase):
    def setUp(self):
        self.cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        addresses = (
            CURRENT_MAP, INCOMING_MAP, CURRENT_TRACK, ACTION, PENDING_TICKS, STACK,
            NATIVE_REQUEST, NATIVE_STATUS, NATIVE_RELEASE, NATIVE_STOP, NATIVE_PLAY,
            KIT_FRAME, RETURN, CODE_ROOT + CODE_RVA,
        )
        for page in {address & ~0xfff for address in addresses}:
            self.cpu.mem_map(page, 0x1000)
        code = Path(__file__).resolve().parents[1] / "bundles/tza-steam-v24-update.spku"
        self.cpu.mem_write(CODE_ROOT + CODE_RVA, code.read_bytes())
        self.cpu.hook_add(UC_HOOK_CODE, self.on_instruction)
        self.put(CURRENT_MAP, 698)
        self.put(INCOMING_MAP, -1)
        self.put(CURRENT_TRACK, 41)
        self.put(ACTION, 13)
        self.status = 4
        self.calls = []

    def put(self, address, value):
        self.cpu.mem_write(address, struct.pack("<i", value))

    def get(self, address):
        return struct.unpack("<i", self.cpu.mem_read(address, 4))[0]

    def on_instruction(self, cpu, address, _, __):
        if address in (KIT_FRAME, RETURN):
            cpu.emu_stop()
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
        stack = cpu.reg_read(UC_X86_REG_RSP)
        target = struct.unpack("<Q", cpu.mem_read(stack, 8))[0]
        cpu.reg_write(UC_X86_REG_RSP, stack + 8)
        cpu.reg_write(UC_X86_REG_RIP, target)

    def run_entry(self, offset):
        self.cpu.reg_write(UC_X86_REG_RSP, STACK)
        self.cpu.mem_write(STACK, struct.pack("<Q", RETURN))
        self.cpu.emu_start(CODE_ROOT + CODE_RVA + offset, RETURN, count=160)
        self.assertIn(self.cpu.reg_read(UC_X86_REG_RIP), (KIT_FRAME, RETURN))

    def select(self, track):
        self.put(TRACK, track)
        self.run_entry(0x2C0)

    def test_play_and_stop(self):
        self.select(7)
        self.assertEqual(self.calls, [("release", 41), ("request", 7)])
        self.run_entry(0x380)
        self.assertEqual(self.get(CURRENT_TRACK), -1)
        self.status = 5
        self.run_entry(0x380)
        self.assertEqual(self.get(CURRENT_TRACK), 7)
        self.assertEqual(self.calls[-1], ("play", 7))
        self.select(0)
        self.assertEqual(self.get(CURRENT_TRACK), -1)
        self.assertEqual(self.get(PENDING_TICKS), 0)

    def test_warp_cancels_preload_without_displacing_destination_music(self):
        self.select(7)
        self.status = 5
        self.put(INCOMING_MAP, 762)
        self.run_entry(0x380)
        self.put(CURRENT_MAP, 762)
        self.put(INCOMING_MAP, -1)
        self.put(CURRENT_TRACK, 62)
        self.run_entry(0x380)
        self.assertEqual(self.get(CURRENT_TRACK), 62)
        self.assertEqual(self.get(PENDING_TICKS), 0)
        self.assertNotIn(("play", 7), self.calls)


if __name__ == "__main__":
    unittest.main()
