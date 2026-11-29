"""Exercise the actual PS2 and Steam tracker payloads on controlled VM state."""

import struct
import unittest

import unicorn as uc
from unicorn import mips_const as mips, x86_const as x64

from ps2_music import LAYOUTS, jump_target
from ps2_panel import Bundle, resize_v24, sparse_kit, u32
from rare_game import BUNDLES, PS2_LOOT_SEEDS, STEAM_BASE, VM_LAYOUTS, apply_music, ps2_peek_rng
from test_omega_warp import SteamMachine


SCRIPT = 0x720000
FILE = 0x721000
SCRATCH = 0x722000
ACTORS = 0x723000
ACTOR = 0x724000
POSE = 0x725000
STACK = 0x750000
RETURN = 0x760000
VISIBLE = 1 << 28
CRYPT = 1 << 27
READY = 1 << 26
PASSED = 1 << 25
ELIGIBLE = 1 << 24
GREEN = 0x808eefa5
WHITE = 0x80f6ffff
RNG_WORDS = (0x33333333, 0x33333334, 0x26666666, 0x26666667, 0x80000000)
STEAM_LOOT_SEED = 0x22c256c
NEXT_DROP_COLOR = 0x808ceaf8
CHEST_WIDTH = 232
CHEST_SCALED_WIDTH = 348


def put(cpu, at, value, fmt="I"):
    cpu.mem_write(at, struct.pack("<" + fmt, value))


def get(cpu, at):
    return u32(cpu.mem_read(at, 4), 0)


def drop_digits(cpu, pixels, offset, first=0, count=51, *, scaled=False):
    top = 13 + 9 * offset
    shade = NEXT_DROP_COLOR if offset == 0 else WHITE
    rows = []
    for y in range(max(top, first), min(first + count, top + 7)):
        row = y - first
        colors = []
        for x in range(213, 230):
            pixel = ((row + row // 2) * CHEST_SCALED_WIDTH + x + x // 2 if scaled
                     else row * CHEST_WIDTH + x)
            colors.append("#" if get(cpu, pixels + 4 * pixel) == shade else ".")
        rows.append("".join(colors))
    return rows


def percent_bitmap(roll):
    glyphs = (
        (14, 17, 19, 21, 25, 17, 14), (4, 12, 4, 4, 4, 4, 14), (14, 17, 1, 2, 4, 8, 31),
        (30, 1, 1, 14, 1, 1, 30), (2, 6, 10, 18, 31, 2, 2), (31, 16, 16, 30, 1, 1, 30),
        (14, 16, 16, 30, 17, 17, 14), (31, 1, 2, 4, 8, 8, 8), (14, 17, 17, 14, 17, 17, 14),
        (14, 17, 17, 15, 1, 1, 14), (25, 26, 2, 4, 8, 11, 19),
    )
    return [".".join("".join("#" if glyphs[digit][row] & mask else "." for mask in (16, 8, 4, 2, 1))
                     for digit in (roll // 10, roll % 10, 10)) for row in range(7)]


def untemper(draw):
    # Reverse MT19937's temper so the real Kit predictors read these draws.
    for shift, mask in ((-18, 0xffffffff), (15, 0xefc60000), (7, 0x9d2c5680), (-11, 0xffffffff)):
        value = draw
        for _ in range(5):
            shifted = value << shift if shift > 0 else value >> -shift
            value = draw ^ (shifted & mask)
        draw = value
    return draw


def make_field(cpu, vm, *, steam, crypt, actor_index):
    pointer = "Q" if steam else "I"
    stride = struct.calcsize(pointer)
    for offset, data in [(0, SCRIPT), (stride, ACTORS), (0x40 if steam else 0x2c, FILE),
                         (0x60 if steam else 0x3c, SCRATCH)]:
        put(cpu, vm + offset, data, pointer)
    put(cpu, vm + stride * 2, 1)
    put(cpu, SCRIPT, 0x8000000b)
    put(cpu, SCRIPT + 12, 0xa0)
    cpu.mem_write(SCRIPT + 0xa0, b"mfr_a02.src\0" if crypt else b"frs_a04.src\0")
    put(cpu, ACTORS, actor_index + 1)
    put(cpu, ACTORS + stride * (actor_index + 1), ACTOR, pointer)
    put(cpu, ACTOR, 0x60000000)
    put(cpu, ACTOR + (0xb8 if steam else 0x88), POSE, pointer)
    cpu.mem_write(POSE, bytes(12))


def ps2_tracker(edition):
    bundle = Bundle.read(BUNDLES / f"{edition}-v24.spkb")
    original, panel = resize_v24(sparse_kit(bundle))
    image = bytearray(original)
    apply_music(BUNDLES / f"{edition}-v24-area-music.spkm", image)
    data = (BUNDLES / f"{edition}-v24-rare-game.spkr").read_bytes()
    assert data[:4] == b"SPKR"
    at = 46 + struct.unpack_from("<H", data, 44)[0]
    count = u32(data, at)
    at += 4
    for _ in range(count):
        offset, size = struct.unpack_from("<II", data, at)
        at += 8
        assert image[offset:offset + size] == data[at:at + size]
        at += size
        image[offset:offset + size] = data[at:at + size]
        at += size
    assert at == len(data)
    return bundle, image, panel


class TrackerTest(unittest.TestCase):
    def test_steam_snapshot_and_chest_panel_precedence(self):
        machine = SteamMachine(fixed=False)
        cpu, kit = machine.u, machine.BASE
        map_address, incoming = 0x21654c4, 0x1eed064
        vm = 0x2098e10
        sample, chest_enabled, pixels = (kit + n for n in (0x8ac48, 0x47204, 0x49950))
        normal_frame, skip_panel, show_panel, upload = (kit + n for n in (0xd1e6, 0xb280, 0xb262, 0xdd30))
        cpu.mem_map(SCRIPT, 0x50000)
        cpu.mem_map(kit + 0x90000, 0x5000)
        cpu.mem_map(STEAM_LOOT_SEED & ~0xfff, 0x1000)
        for page in (incoming, vm, 0x2099db8):
            cpu.mem_map(page & ~0xfff, 0x1000)
        mt, index = 0x2eb3870, 0x2eb4230
        cpu.mem_map(mt & ~0xfff, 0x2000)
        put(cpu, kit + 0x36018, mt, "Q")
        put(cpu, kit + 0x36020, index, "Q")
        put(cpu, index, 1)
        for n, draw in enumerate(RNG_WORDS, start=1):
            put(cpu, mt + 4 * n, untemper(draw))
        payload = (BUNDLES / "tza-steam-v24-rare-game.spku").read_bytes()
        frame, gate, rows, _ = (kit + n for n in struct.unpack_from("<4I", payload))
        cpu.mem_write(kit + STEAM_BASE, payload[16:])

        def run(address, stop):
            cpu.reg_write(x64.UC_X86_REG_RSP, STACK - 8)
            if address == rows:
                put(cpu, STACK - 8 + 0x74, get(cpu, chest_enabled))
            cpu.emu_start(address, stop, count=400000)
            self.assertEqual(cpu.reg_read(x64.UC_X86_REG_RIP), stop)

        put(cpu, incoming, -1, "i")
        put(cpu, map_address, 540)
        make_field(cpu, vm, steam=True, crypt=True, actor_index=30)
        put(cpu, FILE + 0x14, 7.0, "f")
        put(cpu, FILE + 0x18, 10.0, "f")
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample), VISIBLE | CRYPT | READY | ELIGIBLE | 70)
        self.assertEqual(get(cpu, sample + 4), int.from_bytes(bytes((19, 20, 14, 15)), "little"))
        self.assertEqual(get(cpu, index), 1)
        put(cpu, index, 2)
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample + 4), int.from_bytes(bytes((20, 14, 15, 50)), "little"))
        put(cpu, index, -1, "i")
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample + 4), 0xffffffff)
        put(cpu, index, 1)
        put(cpu, FILE + 0x10, 1, "B")
        put(cpu, POSE, 256.0, "f")
        put(cpu, POSE + 8, 134.0, "f")
        run(frame, normal_frame)
        state = get(cpu, sample)
        self.assertTrue(state & PASSED)
        self.assertEqual((state >> 10 & 63, state >> 16 & 63), (29, 3))
        run(gate, show_panel)
        run(rows, upload)
        self.assertEqual(get(cpu, pixels + (6 * 196 + 177) * 4), GREEN)
        self.assertEqual(get(cpu, pixels + (13 * 196 + 140) * 4), GREEN)
        self.assertEqual(get(cpu, pixels + (23 * 196 + 140) * 4), WHITE)
        put(cpu, chest_enabled, 1)
        put(cpu, pixels, 0x12345678)
        run(rows, upload)
        self.assertEqual(get(cpu, pixels), 0x12345678)

        put(cpu, map_address, 154)
        make_field(cpu, vm, steam=True, crypt=False, actor_index=19)
        put(cpu, SCRATCH + 0x41, 1, "B")
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample), VISIBLE | READY | ELIGIBLE)
        put(cpu, FILE + 0x0d, 1, "B")
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample), VISIBLE | READY | ELIGIBLE | PASSED)
        put(cpu, POSE, 49.3, "f")
        put(cpu, POSE + 8, 72.3, "f")
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample), VISIBLE | READY | ELIGIBLE | PASSED | (17 << 10) | (28 << 16))
        put(cpu, chest_enabled, 0)
        run(rows, upload)
        self.assertEqual(get(cpu, pixels + (33 * 196 + 140) * 4), GREEN)
        self.assertEqual(get(cpu, pixels + (43 * 196 + 140) * 4), WHITE)
        put(cpu, incoming, 540)
        run(frame, normal_frame)
        self.assertEqual(get(cpu, sample), 0)
        self.assertEqual(get(cpu, sample + 4), 0xffffffff)
        run(gate, skip_panel)

    def test_steam_renders_tracker_after_the_compact_panel_prepares_chest_pixels(self):
        machine = SteamMachine(fixed=False)
        cpu, kit = machine.u, machine.BASE
        cpu.mem_map(kit + 0x90000, 0x5000)
        cpu.mem_map(STACK - 0x1000, 0x2000)
        cpu.mem_map(STEAM_LOOT_SEED & ~0xfff, 0x1000)
        report = STACK + 0x500
        put(cpu, kit + 0x36000, report, "Q")
        payload = (BUNDLES / "tza-steam-v24-rare-game.spku").read_bytes()
        _, gate, rows, place = struct.unpack_from("<4I", payload)
        cpu.mem_write(kit + STEAM_BASE, payload[16:])
        for site, opcode, target in ((0xb258, b"\xe9", gate), (0x37ad, b"\xe8", rows),
                                     (0x36ef, b"\xe8", place)):
            cpu.mem_write(kit + site, opcode + struct.pack("<i", target - site - 5))
        cpu.mem_write(kit + 0x36f4, b"\x90")

        # Execute the Kit's real 0x36a0 routine, including its call order and
        # upload arguments. Stub the original raster producer and DXGI edge.
        prepare, upload = kit + 0xa640, kit + 0xdd30
        cpu.mem_write(prepare, b"\xc3")
        cpu.mem_write(upload, b"\xc3")
        pixels = kit + 0x49950
        chest_pixel = 0x80a0a0a0
        calls = []

        def native_calls(cpu, pc, _size, _data):
            output = cpu.reg_read(x64.UC_X86_REG_RCX)
            if pc == prepare:
                calls.append(("prepare",))
                cpu.mem_write(pixels, struct.pack("<I", chest_pixel) * (196 * 51))
                put(cpu, pixels + (40 * 196 + 188) * 4, 0x12345678)
                put(cpu, output, 2424)
                cpu.reg_write(x64.UC_X86_REG_EAX, 1)
            elif pc == upload:
                sp = cpu.reg_read(x64.UC_X86_REG_RSP)
                width = get(cpu, sp + 0x48)
                calls.append(("upload", get(cpu, pixels), width, get(cpu, sp + 0x50), get(cpu, sp + 0x58)))
                put(cpu, output + 0xc, 2 * width)
                put(cpu, output + 0x10, 102)
                cpu.reg_write(x64.UC_X86_REG_RAX, output)

        cpu.hook_add(uc.UC_HOOK_CODE, native_calls, begin=prepare, end=prepare)
        cpu.hook_add(uc.UC_HOOK_CODE, native_calls, begin=upload, end=upload)
        # Present's stack holds the surface descriptor and fits a scale-two panel.
        sp = STACK + 0x200
        put(cpu, sp + 0x98, 1920)
        put(cpu, sp + 0x9c, 1080)
        put(cpu, sp + 0xa8, 28)

        chest_calls = [("prepare",), ("upload", chest_pixel, CHEST_WIDTH, 51, 1408)]
        for chest, sample, seed, rolls, expected in (
            (0, VISIBLE | CRYPT | READY | 55, 1, (), [("prepare",), ("upload", 0x80251a14, 196, 51, 1480)]),
            (1, 0, 1, (13, 7, 8, 91), chest_calls),
            (1, 0, 662824084, (7, 8, 91, 77), chest_calls),
            (0, 0, 1, (), []),
        ):
            with self.subTest(chest=chest, sample=sample, seed=seed):
                calls.clear()
                put(cpu, kit + 0x47204, chest)
                put(cpu, kit + 0x8ac48, sample)
                put(cpu, STEAM_LOOT_SEED, seed)
                cpu.reg_write(x64.UC_X86_REG_RSP, sp)
                cpu.reg_write(x64.UC_X86_REG_EBX, 2)
                cpu.reg_write(x64.UC_X86_REG_EDI, 1)
                cpu.emu_start(kit + 0xb258, kit + 0xb280, count=400000)
                self.assertEqual(cpu.reg_read(x64.UC_X86_REG_RIP), kit + 0xb280)
                self.assertEqual(calls, expected)
                if expected:
                    self.assertEqual(get(cpu, report + 0x74), 2424)
                    self.assertEqual(get(cpu, report + 0x78), expected[1][-1])
                if chest:
                    self.assertEqual(get(cpu, STEAM_LOOT_SEED), seed)
                    for offset, roll in enumerate(rolls):
                        self.assertEqual(drop_digits(cpu, pixels, offset), percent_bitmap(roll))
                    self.assertEqual(get(cpu, pixels + (40 * CHEST_WIDTH + 188) * 4), 0x12345678)
                    self.assertEqual(get(cpu, pixels + (50 * CHEST_WIDTH + 195) * 4), chest_pixel)

    def test_all_ps2_payloads_draw_from_the_live_field_layout(self):
        for edition in ("usa", "germany", "japan-korea", "izjs"):
            with self.subTest(edition=edition):
                self.check_ps2(edition)

    def check_ps2(self, edition):
        bundle, image, panel = ps2_tracker(edition)
        kit_offset, kit, _, size = struct.unpack_from("<4I", image, 0xd8)
        vm, crypt_actor, spee_actor = VM_LAYOUTS[bundle.serial]
        layout = LAYOUTS[bundle.serial]

        def address(offset):
            return kit + offset - kit_offset

        def file_offset(addr):
            return kit_offset + addr - kit

        map_getter = jump_target(u32(image, file_offset(layout.action_guard - 8)))
        map_offset = file_offset(map_getter)
        current_map = ((u32(image, map_offset) & 0xffff) << 16) | (u32(image, map_offset + 4) & 0xffff)
        transfer = panel["instruction_sites"][4] - 12
        rows = jump_target(u32(image, transfer + 96))
        row_offset = file_offset(rows)
        addr = lambda hi, lo: ((hi & 0xffff) << 16) + (lo & 0x7fff) - (lo & 0x8000)
        chest_enabled = addr(u32(image, row_offset), u32(image, row_offset + 4))
        original = sparse_kit(bundle)
        pixel = panel["instruction_sites"][0]
        buffer_ptr, first, count = [addr(u32(original, pixel), u32(original, pixel + n)) for n in (52, 4, 12)]
        gate_offset = panel["instruction_sites"][2] - 0xb4
        gate = jump_target(u32(image, gate_offset))
        show = address(gate_offset + 8)
        peek = file_offset(ps2_peek_rng(image, panel["instruction_sites"][2]))

        def absolute(hi, lo):
            return (u32(image, peek + hi) & 0xffff) << 16 | u32(image, peek + lo) & 0xffff

        remaining, cursor, mt = absolute(4, 12), absolute(20, 24), absolute(56, 64)

        cpu = uc.Uc(uc.UC_ARCH_MIPS, uc.UC_MODE_MIPS64 | uc.UC_MODE_LITTLE_ENDIAN)
        cpu.mem_map(0x100000, 0x700000)
        cpu.mem_write(kit, bytes(image[kit_offset:kit_offset + size]))
        put(cpu, remaining, 623)
        put(cpu, cursor, mt + 4)
        for n, draw in enumerate(RNG_WORDS, start=1):
            put(cpu, mt + 4 * n, untemper(draw))

        def run(address, stop):
            cpu.reg_write(mips.UC_MIPS_REG_SP, STACK)
            cpu.reg_write(mips.UC_MIPS_REG_RA, RETURN)
            cpu.emu_start(address, stop, count=400000)
            self.assertEqual(cpu.reg_read(mips.UC_MIPS_REG_PC), stop)

        put(cpu, current_map, 540)
        run(gate, show)
        make_field(cpu, vm, steam=False, crypt=True, actor_index=crypt_actor)
        put(cpu, FILE + 4, 1, "B")
        put(cpu, FILE + 8, 8.0, "f")
        put(cpu, FILE + 12, 10.0, "f")
        put(cpu, POSE, 256.0, "f")
        put(cpu, POSE + 8, 134.0, "f")
        put(cpu, buffer_ptr, 0x740000)
        put(cpu, first, 0)
        put(cpu, count, 8)
        run(rows, RETURN)
        self.assertEqual(get(cpu, 0x740000 + (9 * 294 + 265) * 4), GREEN)
        for start, expected in ((12, GREEN), (22, WHITE)):
            put(cpu, first, start)
            run(rows, RETURN)
            self.assertEqual(get(cpu, 0x740000 + (294 + 210) * 4), expected)
        self.assertEqual(get(cpu, remaining), 623)
        self.assertEqual(get(cpu, cursor), mt + 4)

        put(cpu, current_map, 154)
        make_field(cpu, vm, steam=False, crypt=False, actor_index=spee_actor)
        put(cpu, SCRATCH + 0x41, 1, "B")
        put(cpu, FILE + 1, 1, "B")
        put(cpu, POSE, 49.3, "f")
        put(cpu, POSE + 8, 72.3, "f")
        put(cpu, first, 24)
        run(rows, RETURN)
        self.assertEqual(get(cpu, 0x740000 + (10 * 294 + 247) * 4), GREEN)
        for start, expected in ((32, GREEN), (42, WHITE)):
            put(cpu, first, start)
            run(rows, RETURN)
            self.assertEqual(get(cpu, 0x740000 + (294 + 210) * 4), expected)

        put(cpu, chest_enabled, 1)
        normal = jump_target(u32(original, transfer + 96))
        # The native chest pass must run before DROP and keep its own pixels.
        cpu.mem_write(normal, struct.pack("<2I", 0x03e00008, 0))
        native_passes = []

        def native_rows(cpu, _pc, _size, _data):
            native_passes.append(get(cpu, first))
            physical_rows = (3 * get(cpu, count) + 1) // 2
            cpu.mem_write(0x740000, struct.pack("<I", 0x80251a14) * (294 * physical_rows))
            put(cpu, 0x740000 + (294 * physical_rows - 1) * 4, 0x12345678)

        cpu.hook_add(uc.UC_HOOK_CODE, native_rows, begin=normal, end=normal)
        seed = PS2_LOOT_SEEDS[bundle.serial]
        put(cpu, count, 6)
        self.assertEqual(u32(image, transfer + 12), 0x24050006)
        self.assertEqual(u32(image, transfer + 20), 0x28430006)
        for enabled, stride, panel_margin in ((0, 294, 318), (1, CHEST_SCALED_WIDTH, 372)):
            put(cpu, chest_enabled, enabled)
            run(jump_target(u32(image, transfer + 152)), RETURN)
            self.assertEqual(cpu.reg_read(mips.UC_MIPS_REG_V0), stride)
            cpu.reg_write(mips.UC_MIPS_REG_V0, 640)
            run(jump_target(u32(image, panel["instruction_sites"][2] + 56)), RETURN)
            self.assertEqual(cpu.reg_read(mips.UC_MIPS_REG_V0), 640 - panel_margin)
            for logical_rows in (3, 5, 6):
                height = (3 * logical_rows + 1) // 2
                put(cpu, count, logical_rows)
                cpu.reg_write(mips.UC_MIPS_REG_S1, 294 * height + 3)
                run(jump_target(u32(image, transfer + 112)), RETURN)
                qwc = cpu.reg_read(mips.UC_MIPS_REG_S1)
                self.assertEqual(qwc, (stride * height + 3) // 4)
                self.assertLessEqual(qwc * 16, 196 * 20 * 4)

        panel_height = panel["old_size"][1]
        for value, rolls in ((42, (94, 23, 9, 43)), (705894, (23, 9, 43, 26))):
            put(cpu, seed, value)
            native_passes.clear()
            digits = [[], [], [], []]
            for start in range(0, panel_height, 6):
                logical_rows = min(6, panel_height - start)
                height = (3 * logical_rows + 1) // 2
                put(cpu, first, start)
                put(cpu, count, logical_rows)
                run(rows, RETURN)
                for offset, bitmap in enumerate(digits):
                    bitmap.extend(drop_digits(cpu, 0x740000, offset, start, logical_rows, scaled=True))
                self.assertEqual(get(cpu, 0x740000 + ((height - 1) * CHEST_SCALED_WIDTH + 293) * 4),
                                 0x12345678)
            self.assertEqual(native_passes, list(range(0, panel_height, 6)))
            self.assertEqual(get(cpu, seed), value)
            self.assertEqual(digits, [percent_bitmap(roll) for roll in rolls])


if __name__ == "__main__":
    unittest.main()
