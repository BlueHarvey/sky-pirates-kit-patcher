"""Renderer bytecode, clipping, bounds and bundle checks; no game files needed."""
import random
import struct
import unittest
from pathlib import Path

from ps2_panel import Bundle, MARKER, resize_v24, routines, u32


def sign32(x):
    x &= 0xffffffff
    return x if x < 0x80000000 else x-0x100000000


class CPU:
    """Independent interpreter for the emitted leaf helpers, with delay slots."""
    def __init__(self, code, base):
        self.code = dict(enumerate(struct.unpack(f'<{len(code)//4}I', code)))
        self.base = base
        self.r = [i*0x10101010+0x1122334455660000 for i in range(32)]
        self.r[0], self.r[29], self.r[31] = 0, 0x700000, 0xdeadbeef
        self.mem, self.writes = {}, {}

    def instruction(self, pc):
        w = self.code[(pc-self.base)//4]
        op, rs, rt, rd, sh, fn = w >> 26, w >> 21 & 31, w >> 16 & 31, w >> 11 & 31, w >> 6 & 31, w & 63
        imm = w & 65535
        signed = imm if imm < 32768 else imm-65536
        target = None
        if op == 0:
            if fn == 0: self.r[rd] = sign32(self.r[rt] << sh)
            elif fn == 2: self.r[rd] = (self.r[rt] & 0xffffffff) >> sh
            elif fn == 8: target = self.r[rs]
            elif fn == 24: self.r[rd] = sign32(self.r[rs]*self.r[rt])  # EE MULT destination
            elif fn == 33: self.r[rd] = sign32(self.r[rs]+self.r[rt])
            elif fn == 35: self.r[rd] = sign32(self.r[rs]-self.r[rt])
            elif fn == 43: self.r[rd] = int((self.r[rs] & 0xffffffff) < (self.r[rt] & 0xffffffff))
            else: raise AssertionError(hex(w))
        elif op in (4, 5):
            taken = self.r[rs] == self.r[rt] if op == 4 else self.r[rs] != self.r[rt]
            target = pc+4+signed*4 if taken else pc+8
        elif op == 9: self.r[rt] = sign32(self.r[rs]+signed)
        elif op == 11: self.r[rt] = int((self.r[rs] & 0xffffffff) < (signed & 0xffffffff))
        elif op == 12: self.r[rt] = self.r[rs] & imm
        elif op == 15: self.r[rt] = sign32(imm << 16)
        elif op in (35, 55):
            value = self.mem.get(self.r[rs]+signed, 0)
            self.r[rt] = sign32(value) if op == 35 else value
        elif op in (43, 63):
            address = self.r[rs]+signed
            value = self.r[rt] & (0xffffffff if op == 43 else 0xffffffffffffffff)
            self.mem[address] = value
            if op == 43: self.writes[address] = value
        else: raise AssertionError(hex(w))
        self.r[0] = 0
        return target

    def run(self, address):
        pc = address
        for _ in range(300):
            target = self.instruction(pc)
            if target is not None:
                assert self.instruction(pc+4) is None, 'branch in a delay slot'
                if target == 0xdeadbeef: return
                pc = target
            else: pc += 4
        raise AssertionError('helper did not return')


class RendererTests(unittest.TestCase):
    def test_plot_coverage_and_register_contract(self):
        rng = random.Random(20261121)
        configurations = [(0x5b, 0xb564, 0xb568, 0xb560), (0x5b, 0xf564, 0xf568, 0xf560),
                          (0x5e, 0x7da4, 0x7da8, 0x7da0), (0x5b, 0x0da4, 0x0da8, 0x0da0)]
        for hi, start, rows, pixels in configurations:
            base = 0x600000
            code, labels = routines(base, hi, start, rows, pixels)
            addr = lambda low: (hi << 16) + (low if low < 32768 else low-65536)
            for height in (51, 71):
                for top in range(0, height, 8):
                    count = min(8, height-top)
                    cases = [(x, y) for x in (-1, 0, 1, 2, 194, 195, 196)
                             for y in (top-1, top, top+1, top+count-1, top+count)]
                    cases += [(rng.randrange(196), rng.randrange(top, top+count)) for _ in range(30)]
                    for x, y in cases:
                        cpu = CPU(code, base)
                        cpu.r[4:7] = [x, y, 0x80f6ffff]
                        saved = cpu.r[:]
                        cpu.mem = {addr(start): top, addr(rows): count, addr(pixels): 0x100000}
                        cpu.run(labels['plot'])
                        expected = {}
                        if 0 <= x < 196 and top <= y < top+count:
                            for yy in range(y*3//2, (y+1)*3//2):
                                for xx in range(x*3//2, (x+1)*3//2):
                                    expected[0x100000+((yy-top*3//2)*294+xx)*4] = 0x80f6ffff
                        self.assertEqual(cpu.writes, expected, (hi, top, x, y))
                        for r in range(32):
                            if r not in (2, 3, 5): self.assertEqual(cpu.r[r], saved[r], (r, x, y))

    def test_transfer_rounding_and_buffer_limit(self):
        code, labels = routines(0x600000, 0x5b, 0xb564, 0xb568, 0xb560)
        for n in range(1, 9):
            cpu = CPU(code, 0x600000)
            cpu.r[2], cpu.r[4] = n, 0
            cpu.run(labels['fill'])
            pixel_count = ((n*3+1)//2)*294
            self.assertEqual(cpu.r[17], pixel_count)
            self.assertLessEqual(pixel_count*4, 196*20*4)
            for top in range(0, 72, 8):
                cpu = CPU(code, 0x600000)
                cpu.mem = {0x5ab564: top, 0x5ab568: n}
                cpu.r[17] = pixel_count+3  # caller's delay slot
                cpu.run(labels['position'])
                self.assertEqual(cpu.r[2], top*3//2)
                self.assertEqual(cpu.r[17], (pixel_count+3)//4)
                cpu.run(labels['rows'])
                self.assertEqual(cpu.r[5], (n*3+1)//2)

    def test_each_release_bundle_and_refusal(self):
        # A sparse fixture, not a reconstructed game ELF: only the bundle's
        # own code/data and a minimal ELF header. No full-file hash assertions.
        for edition in ('usa', 'germany', 'japan-korea', 'izjs'):
            bundle = Bundle.read(Path(__file__).resolve().parent.parent/'bundles'/f'{edition}-v24.spkb')
            raw = bytearray(bundle.size)
            for off, data in bundle.runs: raw[off:off+len(data)] = data
            off = max(bundle.runs, key=lambda r: len(r[1]))[0]
            addr, size, memory = u32(raw, 0xdc), u32(raw, 0xe4), u32(raw, 0xe8)
            struct.pack_into('<I', raw, 28, 0x34)
            struct.pack_into('<HH', raw, 42, 32, 6)
            struct.pack_into('<8I', raw, 0xd4, 1, off, addr, addr, size, memory, 7, 0x1000)
            revised, info = resize_v24(raw)
            self.assertEqual(info['new_size'], [294, 107 if edition in ('izjs', 'japan-korea') else 77])
            self.assertEqual(len(info['instruction_sites']), 12)
            new_size = u32(revised, 0xe4)
            self.assertLess(new_size, 0x20000)
            self.assertEqual(revised[off+new_size-8:off+new_size], MARKER)
            allowed = set(range(0xe4, 0xec)) | set(range(off+memory, off+new_size))
            for location in info['instruction_sites']: allowed.update(range(location, location+4))
            for i, (a, b) in enumerate(zip(raw, revised)):
                if a != b: self.assertIn(i, allowed, (edition, hex(i)))
            bad = bytearray(raw)
            bad[info['instruction_sites'][0]+28] ^= 1
            with self.assertRaises(ValueError): resize_v24(bad)
            with self.assertRaises(ValueError): resize_v24(revised)
            bad = bytearray(raw)
            bad[off+size] = 1
            with self.assertRaises(ValueError): resize_v24(bad)


if __name__ == '__main__':
    unittest.main()
