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
FIELD_LOADING = 0x2099DB8
CURRENT_TRACK = 0x215EF44
ACTION = CODE_ROOT + 0x48868
TRACK = CODE_ROOT + 0x4886C
PENDING_TICKS = CODE_ROOT + 0x8AC38
SCOPE = CODE_ROOT + 0x8AC3C
MAP_RECORDS = 0x2099D88
NATIVE_BGM = 0x26DE00
NATIVE_CUE = 0x360960
NATIVE_REQUEST = 0x361630
NATIVE_STATUS = 0x360C20
NATIVE_RELEASE = 0x360E50
NATIVE_STOP = 0x2DEDE0
NATIVE_PLAY = 0x2DECE0
NATIVE_PHASE = 0x35CA70
NATIVE_CLEAR = 0x360D70
NATIVE_CLEAR_INACTIVE = 0x360DD0
NATIVE_FADE = 0x2DEE50
NATIVE_DELAYED_STOP = 0x361170
NATIVE_CHANGE = 0x3614C0
KIT_FRAME = CODE_ROOT + 0xD1E0
KIT_LINK = CODE_ROOT + 0xB300
KIT_QUEUE = CODE_ROOT + 0x33D9
RETURN = 0x120000
STACK = 0x700FF8
MAP_TABLE = 0x520000
FRAME = 0x400
TRACK_LIST = 0x1200
FIELD_OBJECT = 0x520680
ROOM_RECORDS = {
    289: (196, 25, 128, 16), 307: (202, 25, 128, 16),
    480: (365, 8, 164, 26), 497: (379, 40, 167, 27),
    498: (380, 40, 167, 27), 500: (386, 40, 167, 27),
    501: (386, 40, 167, 1), 503: (382, 40, 168, 27),
    698: (557, 56, 216, 42), 701: (219, 57, 217, 39),
    762: (606, 64, 230, 49),
}
ROOM_MUSIC = {289: 41, 307: 44, 480: 88, 497: 56, 498: 56, 500: 56,
              501: 56, 503: 56, 698: 41, 701: 62, 762: 62}


class MusicPlayerTest(unittest.TestCase):
    def setUp(self):
        self.cpu = Uc(UC_ARCH_X86, UC_MODE_64)
        self.audio = {
            NATIVE_REQUEST: "request", NATIVE_STATUS: "status",
            NATIVE_RELEASE: "release", NATIVE_STOP: "stop", NATIVE_PLAY: "play",
            NATIVE_CUE: "script cue", NATIVE_PHASE: "native phase", NATIVE_CLEAR: "clear",
            NATIVE_CLEAR_INACTIVE: "clear inactive", NATIVE_FADE: "fade",
            NATIVE_DELAYED_STOP: "schedule stop", NATIVE_CHANGE: "schedule change",
        }
        addresses = (
            CURRENT_MAP, INCOMING_MAP, FIELD_LOADING, CURRENT_TRACK, ACTION, PENDING_TICKS, STACK,
            KIT_FRAME, KIT_LINK, KIT_QUEUE, RETURN,
            MAP_RECORDS, MAP_TABLE, MAP_TABLE + 0x1000, MAP_TABLE + 0x2000,
            NATIVE_BGM, *self.audio,
        )
        for page in {address & ~0xfff for address in addresses}:
            self.cpu.mem_map(page, 0x1000)
        for target in (KIT_FRAME, KIT_LINK, KIT_QUEUE, NATIVE_BGM, *self.audio):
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
        for room, record in ROOM_RECORDS.items():
            self.cpu.mem_write(MAP_TABLE + 0x30 + room * 8, struct.pack("<4H", *record))
        self.status = 4
        self.calls = []
        self.hooks = {}
        self.hook_signatures = {}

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
        if address == NATIVE_BGM:
            cpu.reg_write(UC_X86_REG_RAX, ROOM_MUSIC[self.get(CURRENT_MAP)])
            self.return_to_caller()
            return
        if address == KIT_LINK:
            site = cpu.reg_read(UC_X86_REG_RCX)
            self.hook_signatures[site] = cpu.reg_read(UC_X86_REG_RDX), cpu.reg_read(UC_X86_REG_R8)
            self.hooks[site] = cpu.reg_read(UC_X86_REG_R9)
            self.return_to_caller()
            return
        if address == KIT_QUEUE:
            self.put(ACTION, cpu.reg_read(UC_X86_REG_RCX))
            self.put(TRACK, cpu.reg_read(UC_X86_REG_RDX))
            self.return_to_caller()
            return
        if address not in self.audio:
            return
        track = cpu.reg_read(UC_X86_REG_RCX)
        if address in (NATIVE_CLEAR, NATIVE_CLEAR_INACTIVE):
            track = None
        self.calls.append((self.audio[address], track))
        if address == NATIVE_STATUS:
            cpu.reg_write(UC_X86_REG_RAX, self.status)
        elif address in (NATIVE_PLAY, NATIVE_CUE):
            self.put(CURRENT_TRACK, track)
        elif address == NATIVE_CLEAR or (
            address in (NATIVE_RELEASE, NATIVE_STOP) and track == self.get(CURRENT_TRACK)
        ):
            self.put(CURRENT_TRACK, -1)
        self.return_to_caller()

    def run_entry(self, offset):
        self.cpu.reg_write(UC_X86_REG_RSP, STACK)
        self.cpu.mem_write(STACK, struct.pack("<Q", RETURN))
        self.cpu.emu_start(CODE_ROOT + CODE_RVA + offset, RETURN, count=1200)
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
                entry = self.cpu.mem_read(CODE_ROOT + CODE_RVA + TRACK_LIST + 1 + 24 * row, 23)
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
        for site in (0x345413, 0x345784, 0x35CC46):
            self.assertEqual(self.hook_signatures[site], (0xE8, NATIVE_BGM))
        self.assertEqual(self.zone_music(307), 7)
        self.run_entry(FRAME)
        self.assertEqual(self.calls.count(("play", 7)), 1)
        self.assertEqual(self.zone_music(701), 62)
        self.run_entry(FRAME)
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

    def cue(self, track):
        self.assertEqual(self.hook_signatures[0x342FF9], (0xE9, NATIVE_CUE))
        return self.run_hook(0x342FF9, track)

    def run_hook(self, site, track):
        address = self.hooks[site]
        self.cpu.reg_write(UC_X86_REG_RCX, track & 0xffffffffffffffff)
        return self.run_entry(address - CODE_ROOT - CODE_RVA)

    def test_cerobi_zoning_preserves_the_playing_stream(self):
        self.put(CURRENT_MAP, 497)
        self.status = 5
        self.select(7)
        self.run_entry(FRAME)
        self.put(INCOMING_MAP, 498)
        self.put(FIELD_OBJECT + 0xc0, 9)
        self.calls.clear()

        self.run_hook(0x35C9CE, FIELD_OBJECT)
        self.assertEqual(self.get(FIELD_OBJECT + 0xc0), 2)
        self.run_hook(0x34502C, 7)
        self.run_hook(0x345628, 7)
        self.cpu.reg_write(UC_X86_REG_R8, 0)
        self.run_hook(0x345BC9, 7)
        self.run_hook(0x345BD5, 7)
        self.run_hook(0x262080, 7)
        self.run_hook(0x262090, 7)
        self.assertEqual(self.run_hook(0x2620A8, 56), 2)
        self.cue(-1)
        self.cue(7)
        self.cue(56)
        self.assertEqual(self.calls, [])
        self.run_hook(0x34561D, 0)
        self.assertEqual(self.calls, [("clear inactive", None)])
        self.assertEqual(self.get(CURRENT_TRACK), 7)
        self.put(CURRENT_MAP, 498)
        self.put(INCOMING_MAP, -1)
        self.run_entry(FRAME)
        self.assertEqual(self.calls, [("clear inactive", None)])

        self.put(INCOMING_MAP, 480)
        self.put(FIELD_OBJECT + 0xc0, 9)
        self.run_hook(0x35C9CE, FIELD_OBJECT)
        self.assertEqual(self.get(FIELD_OBJECT + 0xc0), 9)
        self.assertEqual(self.calls[-1], ("native phase", FIELD_OBJECT))
        self.run_hook(0x2620A8, 88)
        self.assertEqual(self.calls[-1], ("schedule change", 88))
        self.run_hook(0x34502C, 7)
        self.assertEqual(self.get(CURRENT_TRACK), -1)

    def test_cerobi_doorway_cue_cannot_replace_selection(self):
        self.put(CURRENT_MAP, 497)  # Old Elanise Road
        self.status = 5
        self.select(7)
        self.run_entry(FRAME)
        self.put(INCOMING_MAP, 498)  # Crossfield
        self.cue(56)
        self.assertEqual(self.get(CURRENT_TRACK), 7)
        self.put(FIELD_LOADING, 1)
        self.put(CURRENT_MAP, 480)  # A transient room ID must not end the visit.
        self.put(INCOMING_MAP, -1)
        self.run_entry(FRAME)
        self.assertEqual(self.get(SCOPE), 27)
        self.put(CURRENT_MAP, 501)  # An unnamed variant of Journey's Rest.
        self.put(FIELD_LOADING, 0)
        self.cue(56)
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), 7)
        self.assertEqual(self.get(SCOPE), 27)

        # Some room loads release the active stream. Restore only the choice.
        self.put(CURRENT_TRACK, -1)
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), 7)
        self.select(0)
        self.put(CURRENT_MAP, 503)  # North Liavell Hills
        self.cue(56)
        self.assertEqual(self.get(CURRENT_TRACK), -1)
        self.select(255)
        self.run_entry(FRAME)
        self.assertEqual(self.get(CURRENT_TRACK), 56)

    def test_cerobi_to_tchita_resumes_native_music(self):
        self.put(CURRENT_MAP, 498)
        self.status = 5
        self.select(7)
        self.run_entry(FRAME)
        self.put(INCOMING_MAP, 480)
        self.cue(88)
        self.assertEqual(self.get(CURRENT_TRACK), 88)
        self.put(CURRENT_MAP, 480)
        self.put(FIELD_LOADING, 1)
        self.run_entry(FRAME)
        self.assertEqual(self.get(SCOPE), 0)
        self.put(INCOMING_MAP, -1)
        self.put(FIELD_LOADING, 0)
        self.put(CURRENT_MAP, 497)
        self.cue(56)
        self.assertEqual(self.get(CURRENT_TRACK), 56)


if __name__ == "__main__":
    unittest.main()
