"""Generate the regular patcher's embedded 1.5x PS2 panel overlays.

The original kit source is unavailable. This build tool transforms its v24
renderer, checking every instruction, and emits reversible overlays that
the Rust core applies only after full-ELF SHA-256 verification. Python is
needed to regenerate these assets, not to build or run the regular patcher.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct


WIDTH = 196
SCALED_WIDTH = 294
STRIP_ROWS = 8  # logical rows; at 1.5x this is at most 12 physical rows
MARKER = b"SPK15X01"


def u32(b, off):
    return struct.unpack_from("<I", b, off)[0]


def digest(b):
    return hashlib.sha256(b).digest()


@dataclass
class Bundle:
    serial: str
    name: str
    size: int
    original_sha: bytes
    patched_sha: bytes
    runs: list[tuple[int, bytes]]

    @classmethod
    def read(cls, path):
        b = Path(path).read_bytes()
        if b[:8] != b"SPKB\x01\x00\x18\x00":
            raise ValueError("Expected a v24 SPKB bundle")
        pos = 8

        def string():
            nonlocal pos
            n = struct.unpack_from("<H", b, pos)[0]
            pos += 2
            out = b[pos:pos+n].decode("utf-8")
            pos += n
            return out

        serial, name = string(), string()
        string()  # release notes
        size = u32(b, pos)
        pos += 4
        original_sha, patched_sha = b[pos:pos+32], b[pos+32:pos+64]
        pos += 128
        count = u32(b, pos)
        pos += 4
        runs = []
        for _ in range(count):
            off, n = struct.unpack_from("<II", b, pos)
            pos += 8
            data = b[pos:pos+n]
            pos += n
            if len(data) != n or off+n > size:
                raise ValueError("Invalid bundle extent")
            runs.append((off, data))
        if pos != len(b):
            raise ValueError("Invalid bundle length")
        return cls(serial, name, size, original_sha, patched_sha, runs)

    def prepare(self, raw):
        h = digest(raw)
        if len(raw) != self.size:
            raise ValueError("Wrong boot ELF size")
        if h == self.original_sha:
            raw = bytearray(raw)
            for off, data in self.runs:
                raw[off:off+len(data)] = data
        if digest(raw) != self.patched_sha:
            raise ValueError("This is neither the supported original nor Kit v24")
        return bytearray(raw)


class Assembler:
    """Small explicit encoder for the R5900 instructions used below."""
    def __init__(self, base):
        self.base, self.words, self.labels, self.fixups = base, [], {}, []

    def emit(self, word):
        self.words.append(word)

    def label(self, name):
        self.labels[name] = self.base + len(self.words)*4

    def i(self, op, rt, rs, value):
        self.emit(op << 26 | rs << 21 | rt << 16 | (value & 0xffff))

    def r(self, op, rd, rs, rt=0, shift=0):
        self.emit(rs << 21 | rt << 16 | rd << 11 | shift << 6 | op)

    def branch(self, op, rs, rt, label):
        self.fixups.append((len(self.words), label))
        self.i(op, rt, rs, 0)

    def finish(self):
        for i, name in self.fixups:
            self.words[i] |= ((self.labels[name]-(self.base+i*4+4))//4) & 0xffff
        return struct.pack(f"<{len(self.words)}I", *self.words)


def routines(base, global_hi, strip_start, strip_rows, pixels):
    a = Assembler(base)
    # plot(x=a0,y=a1,colour=a2). Keep the original leaf's register contract:
    # preserve every register except v0/v1/a1, including compiler temporaries.
    a.label("plot")
    a.i(9, 29, 29, -32)
    for rt, off in ((8, 0), (9, 8), (10, 16)):
        a.i(63, rt, 29, off)
    a.i(11, 2, 4, WIDTH)
    a.branch(4, 2, 0, "return")
    a.r(2, 8, 0, 4, 1)
    a.r(33, 8, 8, 4)  # x + floor(x/2)
    a.i(15, 2, 0, global_hi)
    a.i(35, 3, 2, strip_start)
    a.i(35, 2, 2, strip_rows)
    a.r(35, 5, 5, 3)  # logical y within this strip
    a.r(43, 2, 5, 2)
    a.branch(4, 2, 0, "return")
    a.r(2, 2, 0, 5, 1)
    a.i(12, 10, 5, 1)
    a.r(33, 5, 5, 2)
    a.r(33, 10, 10, 5)  # final physical y, inclusive
    a.i(12, 9, 4, 1)  # odd source columns are duplicated
    a.label("row")
    a.i(9, 2, 0, SCALED_WIDTH)
    a.r(24, 3, 5, 2)  # R5900 MULT rd,rs,rt (also sets HI/LO)
    a.r(33, 3, 3, 8)
    a.r(0, 3, 0, 3, 2)
    a.i(15, 2, 0, global_hi)
    a.i(35, 2, 2, pixels)
    a.r(33, 3, 3, 2)
    a.i(43, 6, 3, 0)
    a.branch(4, 9, 0, "next")
    a.emit(0)
    a.i(43, 6, 3, 4)
    a.label("next")
    a.branch(5, 5, 10, "row")
    a.i(9, 5, 5, 1)
    a.label("return")
    for rt, off in ((8, 0), (9, 8), (10, 16)):
        a.i(55, rt, 29, off)
    a.r(8, 0, 31)
    a.i(9, 29, 29, 32)

    # The loop and all Latin/Japanese font clipping remain in logical pixels.
    # Scale only the buffer size and GS transfer coordinates/dimensions.
    a.label("fill")
    a.i(12, 4, 4, 0x100)  # preserve the original DMA-busy test
    a.r(2, 3, 0, 2, 1)
    a.r(33, 3, 3, 2)
    a.i(12, 2, 2, 1)
    a.r(33, 2, 2, 3)
    a.i(9, 3, 0, SCALED_WIDTH)
    a.r(24, 17, 2, 3)
    a.r(8, 0, 31)
    a.emit(0)
    a.label("position")
    a.i(15, 2, 0, global_hi)
    a.i(35, 2, 2, strip_start)
    a.r(2, 4, 0, 2, 1)
    a.r(33, 2, 2, 4)
    a.r(2, 17, 0, 17, 2)  # ceil(pixel count / 4), after +3 in delay slot
    a.r(8, 0, 31)
    a.emit(0)
    a.label("rows")
    a.i(15, 5, 0, global_hi)
    a.i(35, 5, 5, strip_rows)
    a.r(2, 3, 0, 5, 1)
    a.r(33, 3, 3, 5)
    a.i(12, 5, 5, 1)
    a.r(33, 5, 5, 3)
    a.r(8, 0, 31)
    a.emit(0)
    return a.finish(), a.labels


def resize_v24(raw):
    """Accept only an already hash-verified v24 ELF; validate every code site."""
    raw = bytearray(raw)
    phoff, phsize, phcount = u32(raw, 28), *struct.unpack_from("<HH", raw, 42)
    segment = None
    for i in range(phcount):
        ph = phoff+i*phsize
        typ, off, addr, _, size, memsize, flags, _ = struct.unpack_from("<8I", raw, ph)
        if typ == 1 and flags == 7 and memsize > size and size < 0x10000 and addr > 0x500000:
            segment = ph, off, addr, size, memsize
    if segment is None:
        raise ValueError("Kit segment not found")
    ph, off, addr, size, memsize = segment
    payload = raw[off:off+size]

    def unique(words):
        pattern = struct.pack(f"<{len(words)}I", *words)
        found = [i for i in range(0, len(payload)-len(pattern)+1, 4)
                 if payload[i:i+len(pattern)] == pattern]
        if len(found) != 1:
            raise ValueError("Unexpected renderer signature")
        return found[0]

    pixel = unique([0x2c8300c4, 0x10600008, 0x240200c4, 0x00a21818]) - 28
    global_hi = u32(payload, pixel) & 0xffff
    strip_start = u32(payload, pixel+4) & 0xffff
    strip_rows = u32(payload, pixel+12) & 0xffff
    pixels = u32(payload, pixel+52) & 0xffff
    candidates = [(h, i) for h in (51, 71) for i in range(0, len(payload)-16, 4)
                  if u32(payload, i) == 0x24020000+h
                  and u32(payload, i+4) == 0x3463a000
                  and u32(payload, i+12) == 0x24050014]
    if len(candidates) != 1:
        raise ValueError("Unexpected panel transfer routine")
    height, transfer = candidates[0]
    code_at = (memsize+15) & ~15
    code, labels = routines(addr+code_at, global_hi, strip_start, strip_rows, pixels)
    added_size = code_at+len(code)+len(MARKER)
    # The kit already reserves 128 KiB before the game's heap on every disc.
    # Put helpers after its BSS and stay inside that reservation; do not move it.
    if added_size >= 0x20000 or off+added_size > len(raw):
        raise ValueError("No reserved space for the renderer helpers")
    if any(raw[off+size:off+added_size]):
        raise ValueError("Expected zero padding after the kit; refusing to overwrite data")

    changes = []

    def word(relative, old, new):
        location = off+relative
        if u32(raw, location) != old:
            raise ValueError(f"Unexpected instruction at ELF offset {location:#x}")
        struct.pack_into("<I", raw, location, new)
        changes.append(location)

    def call(label):
        return 0x0c000000 | (labels[label] >> 2)

    word(pixel, 0x3c020000+global_hi, 0x08000000 | (labels["plot"] >> 2))
    word(pixel+4, 0x8c430000+strip_start, 0)
    guard = unique([0x2ca200f4, 0x1440ffdf, 0xffa30040])
    word(guard, 0x2ca200f4, 0x2ca20156)  # width + 48 minimum
    word(guard+56, 0x6442ff24, 0x6442fec2)  # width + 24 right margin
    word(transfer+12, 0x24050014, 0x24050008)
    word(transfer+20, 0x28430014, 0x28430008)
    word(transfer+36, 0x30840100, call("fill"))
    word(transfer+48, 0x00438818, 0)
    word(transfer+112, 0x8e420000+strip_start, call("position"))
    word(transfer+116, 0x00118882, 0x26310003)
    word(transfer+128, 0x8e650000+strip_rows, call("rows"))
    word(transfer+152, 0x240200c4, 0x24020126)
    raw[off+code_at:off+code_at+len(code)] = code
    raw[off+code_at+len(code):off+added_size] = MARKER
    struct.pack_into("<II", raw, ph+16, added_size, added_size)
    return bytes(raw), {
        "old_size": [WIDTH, height], "new_size": [SCALED_WIDTH, (height*3+1)//2],
        "segment": [off, addr, size, memsize], "helpers": labels,
        "code_size": len(code), "instruction_sites": changes,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def sparse_kit(bundle):
    """Only kit-owned bytes and a minimal header; no original game data."""
    raw = bytearray(bundle.size)
    for off, data in bundle.runs:
        raw[off:off+len(data)] = data
    off = max(bundle.runs, key=lambda run: len(run[1]))[0]
    addr, size, memory = u32(raw, 0xdc), u32(raw, 0xe4), u32(raw, 0xe8)
    struct.pack_into("<I", raw, 28, 0x34)
    struct.pack_into("<HH", raw, 42, 32, 6)
    struct.pack_into("<8I", raw, 0xd4, 1, off, addr, addr, size, memory, 7, 0x1000)
    return raw


def overlay(bundle):
    original = sparse_kit(bundle)
    revised, _ = resize_v24(original)
    return encode_overlay(bundle, original, revised, b"SPKP")


def encode_overlay(bundle, original, revised, magic, join_gap=0):
    runs = []
    for off in range(0, len(original), 4):
        if original[off:off+4] != revised[off:off+4]:
            if runs and off - (runs[-1][0] + len(runs[-1][1])) <= join_gap:
                start, old, new = runs[-1]
                end = start + len(old)
                runs[-1] = start, old+original[end:off+4], new+revised[end:off+4]
            else:
                runs.append((off, original[off:off+4], revised[off:off+4]))
    serial = bundle.serial.encode("utf-8")
    data = magic+struct.pack("<HHI", 1, 24, bundle.size)+bundle.patched_sha
    data += struct.pack("<H", len(serial))+serial+struct.pack("<I", len(runs))
    for off, old, new in runs:
        data += struct.pack("<II", off, len(old))+old+new
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate embedded PS2 panel overlays for the regular Rust patcher")
    parser.add_argument("--check", action="store_true", help="check reproducible output without writing")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent.parent
    for edition in ("usa", "germany", "japan-korea", "izjs"):
        bundle = Bundle.read(root/"bundles"/f"{edition}-v24.spkb")
        data = overlay(bundle)
        target = root/"bundles"/f"{edition}-v24-panel15.spkp"
        if args.check:
            if not target.exists() or target.read_bytes() != data:
                raise SystemExit(f"Overlay is not up to date: {target.name}")
        else:
            target.write_bytes(data)
        print(f"{target.name}: {len(data)} bytes")
