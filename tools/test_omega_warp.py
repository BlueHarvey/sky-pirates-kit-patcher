"""Execute the shipped warp/rematch handlers against disposable RAM.

Needs unicorn==2.1.4 for CPU execution. No game files or GUI capture needed.
The game teleport call is stubbed; kit selection and flag writes execute
their original machine code. Old builds are controls that reproduce the bug.
"""
from pathlib import Path
import re
import struct
import unittest

from ps2_panel import Bundle, sparse_kit, u32

try:
    import unicorn as uc
    from unicorn import mips_const as mr, x86_const as xr
except ImportError:
    uc = None

ROOT = Path(__file__).resolve().parent.parent
SOURCE = (ROOT / 'core/src/omega.rs').read_text()
SITES = {s: int(p, 16) for s, p in re.findall(r'\("([A-Z0-9_.]+)", (0x[0-9a-f]+)\)', SOURCE)}
STEAM_SITE = int(re.search(r'const STEAM_SITE: usize = (0x[0-9a-f]+)', SOURCE)[1], 16)


def s16(v):
    return v if v < 0x8000 else v - 0x10000


def branch(pc, word):
    return pc + 4 + s16(word & 0xffff) * 4


def unique(items):
    assert len(items) == 1, items
    return items[0]


def ps2_layout(b, raw):
    off, addr, size = u32(raw, 0xd8), u32(raw, 0xdc), u32(raw, 0xe4)
    data = raw[off:off + size]
    words = list(struct.unpack(f'<{size // 4}I', data[:size // 4 * 4]))
    table = addr + SITES[b.serial] - off - 30
    sel = unique([i for i in range(len(words) - 17)
                  if words[i + 1] == 0x00112040 and words[i + 4] == 0x00831821
                  and ((words[i + 3] & 0xffff) << 16) + s16(words[i + 5] & 0xffff) == table])
    act = unique([i for i in range(len(words) - 22)
                  if words[i + 1] == 0x308207ff and words[i + 2] >> 16 == 0x1051
                  and words[i + 16] >> 16 == 0xa043])
    # The following dispatcher arm is REMATCH; its descriptors have stride 14.
    rem = act + 21
    assert words[rem + 4] == 0x00642818  # R5900 MULT a1,v1,a0
    desc_table = ((words[rem + 2] & 0xffff) << 16) + s16(words[rem + 3] & 0xffff)
    omega_desc = desc_table + 18 * 14
    pos = omega_desc - addr
    assert data[pos + 2:pos + 6] == b'\xaf\x0c\xb5\x3b'
    return dict(off=off, addr=addr, size=size, data=data,
                selector=addr + sel * 4, select_end=branch(addr + (sel + 15) * 4, words[sel + 15]),
                action=addr + act * 4, action_end=branch(addr + (act + 19) * 4, words[act + 19]),
                target=((words[sel + 12] & 0xffff) << 16) + s16(words[sel + 13] & 0xffff),
                global_hi=(words[sel + 12] & 0xffff) << 16,
                warp=(words[act + 4] & 0x03ffffff) << 2,
                undo=(words[rem + 10] & 0x03ffffff) << 2,
                rematch=addr + rem * 4,
                flags=((words[act + 12] & 0xffff) << 16 | (words[act + 13] & 0xffff))
                      + s16(words[act + 16] & 0xffff))


class Ps2Machine:
    def __init__(self, b, fixed):
        raw = sparse_kit(b)
        self.l = ps2_layout(b, raw)
        if fixed:
            raw[SITES[b.serial]:SITES[b.serial] + 2] = b'\0\0'
        l = self.l
        self.u = uc.Uc(uc.UC_ARCH_MIPS, uc.UC_MODE_MIPS64 | uc.UC_MODE_LITTLE_ENDIAN)
        self.u.mem_map(0x100000, 0x700000)
        self.u.mem_write(l['addr'], bytes(raw[l['off']:l['off'] + l['size']]))
        self.calls, self.writes = [], []
        self.result = 1
        self.u.hook_add(uc.UC_HOOK_CODE, self.code)
        self.u.hook_add(uc.UC_HOOK_MEM_WRITE, self.write)
        self.initial_context = self.u.context_save()

    def get(self, n):
        return self.u.reg_read(getattr(mr, f'UC_MIPS_REG_{n}'))

    def put(self, n, value):
        self.u.reg_write(getattr(mr, f'UC_MIPS_REG_{n}'), value & 0xffffffffffffffff)

    def code(self, u, pc, size, _):
        if pc == self.l['warp']:
            self.calls.append(self.get(4))
            self.put(2, self.result)
            u.reg_write(mr.UC_MIPS_REG_PC, self.get(31))
        elif pc == self.l['undo']:
            # Undo bookkeeping is outside this test. The flag-reset callee
            # runs unmodified below, including its actual stores.
            u.reg_write(mr.UC_MIPS_REG_PC, self.get(31))
        else:
            word = int.from_bytes(u.mem_read(pc, 4), 'little')
            if word >> 26 == 0 and word & 63 == 24 and word >> 11 & 31:
                # Unicorn lacks the EE's MULT-with-destination extension.
                value = (self.get(word >> 21 & 31) * self.get(word >> 16 & 31)) & 0xffffffff
                self.put(word >> 11 & 31, value if value < 0x80000000 else value - 0x100000000)
                u.reg_write(mr.UC_MIPS_REG_PC, pc + 4)

    def write(self, u, access, address, size, value, _):
        if self.l['flags'] <= address < self.l['flags'] + 0x1000:
            self.writes.append((address, size, value))

    def run(self, start, end):
        self.put(29, 0x7f0000)
        self.u.emu_start(start, end, count=300)
        assert self.u.reg_read(mr.UC_MIPS_REG_PC) == end

    def select(self, index):
        self.u.context_restore(self.initial_context)
        self.put(17, index)
        self.run(self.l['selector'], self.l['select_end'])

    def warp(self, value, success=1, current=0x123):
        self.u.context_restore(self.initial_context)
        self.u.mem_write(self.l['flags'] + 0xcaf, bytes([value]))
        self.calls.clear(); self.writes.clear(); self.result = success
        self.put(2, self.l['global_hi'])
        self.put(17, current)
        self.run(self.l['action'], self.l['action_end'])
        return self.u.mem_read(self.l['flags'] + 0xcaf, 1)[0]

    def rematch(self, value):
        self.u.context_restore(self.initial_context)
        self.u.mem_write(self.l['flags'] + 0xcaf, bytes([value]))
        self.u.mem_write(self.l['target'], (18).to_bytes(4, 'little'))
        self.calls.clear(); self.writes.clear(); self.result = 1
        self.put(4, 14)
        self.run(self.l['rematch'], self.l['action_end'])
        return self.u.mem_read(self.l['flags'] + 0xcaf, 1)[0]


def steam_dll():
    data = (ROOT / 'bundles/tza-steam-v24.spkw').read_bytes()
    pos = 8
    def text():
        nonlocal pos
        size = struct.unpack_from('<H', data, pos)[0]; pos += 2
        result = data[pos:pos + size].decode(); pos += size
        return result
    text(); text()
    count = u32(data, pos); pos += 4
    for _ in range(count): pos += 32; text()
    count = u32(data, pos); pos += 4
    for _ in range(count):
        path = text(); size = u32(data, pos); pos += 4
        blob = data[pos:pos + size]; pos += size
        if path == 'SkyPiratesKit/SkyPiratesKit.dll':
            return bytearray(blob)
    raise AssertionError('kit DLL missing')


class SteamMachine:
    BASE = 0x180000000
    FLAGS = 0x2164480

    def __init__(self, fixed):
        blob = steam_dll()
        assert blob[STEAM_SITE:STEAM_SITE + 2] == b'\xaf\x0c'
        if fixed:
            blob[STEAM_SITE:STEAM_SITE + 2] = b'\0\0'
        self.u = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_64)
        self.u.mem_map(self.BASE, 0x90000)
        pe = u32(blob, 0x3c)
        count, opt = struct.unpack_from('<H', blob, pe + 6)[0], struct.unpack_from('<H', blob, pe + 20)[0]
        for i in range(count):
            sh = pe + 24 + opt + i * 40
            va, size, ptr = struct.unpack_from('<III', blob, sh + 12)
            self.u.mem_write(self.BASE + va, bytes(blob[ptr:ptr + size]))
        self.u.mem_map(0x2164000, 0x3000)
        self.u.mem_map(0x700000, 0x10000)
        self.calls, self.writes = [], []
        self.result = 1
        self.u.hook_add(uc.UC_HOOK_CODE, self.code)
        self.u.hook_add(uc.UC_HOOK_MEM_WRITE, self.write)

    def code(self, u, pc, size, _):
        if pc == self.BASE + 0xbfe0:
            self.calls.append(u.reg_read(xr.UC_X86_REG_ECX))
            u.reg_write(xr.UC_X86_REG_EAX, self.result)
            sp = u.reg_read(xr.UC_X86_REG_RSP)
            ret = int.from_bytes(u.mem_read(sp, 8), 'little')
            u.reg_write(xr.UC_X86_REG_RSP, sp + 8)
            u.reg_write(xr.UC_X86_REG_RIP, ret)
        elif pc in (self.BASE + 0x3c6f, self.BASE + 0x49e2):
            u.emu_stop()

    def write(self, u, access, address, size, value, _):
        if self.FLAGS <= address < self.FLAGS + 0x1000:
            self.writes.append((address, size, value))

    def run(self, start, end):
        self.u.reg_write(xr.UC_X86_REG_RSP, 0x70ff00)
        self.u.emu_start(self.BASE + start, self.BASE + end, count=300)
        assert self.u.reg_read(xr.UC_X86_REG_RIP) in (self.BASE + end, self.BASE + 0x3c6f, self.BASE + 0x49e2)

    def select(self, index):
        self.u.reg_write(xr.UC_X86_REG_R14, self.BASE)
        self.u.reg_write(xr.UC_X86_REG_R8, index)
        self.run(0x3320, 0x33d6)
        self.target = self.u.reg_read(xr.UC_X86_REG_EDX)

    def warp(self, value, success=1, current=0x123):
        self.u.mem_write(self.FLAGS + 0xcaf, bytes([value]))
        self.calls.clear(); self.writes.clear(); self.result = success
        for reg, v in ((xr.UC_X86_REG_ESI, self.target), (xr.UC_X86_REG_R12, current),
                       (xr.UC_X86_REG_EBX, 5), (xr.UC_X86_REG_EDI, 0)):
            self.u.reg_write(reg, v)
        self.run(0x3e69, 0x3c6f)
        return self.u.mem_read(self.FLAGS + 0xcaf, 1)[0]

    def rematch(self, value):
        self.u.mem_write(self.FLAGS + 0xcaf, bytes([value]))
        self.u.mem_write(self.BASE + 0x493c8, bytes(32))
        self.calls.clear(); self.writes.clear(); self.result = 1
        self.u.reg_write(xr.UC_X86_REG_ESI, 18)
        self.u.reg_write(xr.UC_X86_REG_EDI, 0)
        self.run(0x3ca8, 0x49e2)
        return self.u.mem_read(self.FLAGS + 0xcaf, 1)[0]


@unittest.skipIf(uc is None, 'install unicorn==2.1.4 to run machine-code checks')
class OmegaTests(unittest.TestCase):
    def check_machine(self, machine, old):
        old.select(15)
        self.assertEqual(old.warp(0x82), 1, 'control must reproduce the unwanted reset')
        machine.select(15)
        for value in range(256):
            machine.select(15)
            self.assertEqual(machine.warp(value), value)
            self.assertEqual(machine.calls, [0x3bb5], 'same area and entrance')
            self.assertEqual(machine.writes, [], 'Warp To must issue no fight-state writes')
            self.assertEqual(machine.rematch(value), 1, 'Rematch must still enable Omega')
            self.assertEqual(machine.calls, [0x3bb5])
            self.assertEqual(len(machine.writes), 1)
        machine.select(15)
        self.assertEqual(machine.warp(0x82, success=0), 0x82)
        self.assertEqual(machine.writes, [])
        self.assertEqual(machine.warp(0x82, current=0x3b5), 0x82)
        self.assertEqual(machine.calls, [])
        self.assertEqual(machine.writes, [])

    def test_all_four_ps2_layouts(self):
        for edition in ('usa', 'germany', 'japan-korea', 'izjs'):
            with self.subTest(edition=edition):
                b = Bundle.read(ROOT / 'bundles' / f'{edition}-v24.spkb')
                self.check_machine(Ps2Machine(b, True), Ps2Machine(b, False))

    def test_steam_layout(self):
        self.check_machine(SteamMachine(True), SteamMachine(False))


if __name__ == '__main__':
    unittest.main()
