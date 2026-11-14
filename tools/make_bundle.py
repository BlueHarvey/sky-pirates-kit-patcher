"""Make a Sky Pirates Kit patch bundle (.spkb) from an original disc image and
the kit release built from it.

The bundle holds only what the kit changes in the boot ELF (its payload, its
program header, its hook jumps and heap-start instructions), as the byte runs
that differ, plus SHA-256 digests of the original and patched boot ELF. A run
bridges short unchanged gaps only where the original is zero, and the script
refuses to write a bundle that would carry any non-zero original byte. It
holds no game bytes, so the patcher can be shared; users supply their own
disc.

Format (little-endian):
  magic b"SPKB", u16 format (1), u16 kit version
  str edition serial (e.g. SLUS_209.63), str edition name, str notes
  u32 boot ELF size, 32-byte original ELF SHA-256, 32-byte patched ELF SHA-256
  32-byte original ISO SHA-256 (informational: other dumps of the same disc
  may differ outside the ELF), 32-byte patched ISO SHA-256 (same)
  u32 run count, then per run: u32 ELF offset, u32 length, bytes
  str = u16 length + UTF-8
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

SECTOR = 2048


def both_endian(data, offset):
    little, big = struct.unpack_from("<I", data, offset)[0], struct.unpack_from(">I", data, offset + 4)[0]
    assert little == big, "inconsistent ISO extent"
    return little


def read_at(stream, offset, length):
    stream.seek(offset)
    data = stream.read(length)
    assert len(data) == length, "truncated ISO"
    return data


def root_files(stream):
    pvd = read_at(stream, 16 * SECTOR, SECTOR)
    assert pvd[:7] == b"\x01CD001\x01", "no ISO9660 primary volume descriptor"
    root = read_at(stream, both_endian(pvd, 158) * SECTOR, both_endian(pvd, 166))
    files, pos = {}, 0
    while pos < len(root):
        size = root[pos]
        if not size:
            pos = (pos // SECTOR + 1) * SECTOR
            continue
        rec = root[pos:pos + size]
        name = rec[33:33 + rec[32]].decode("ascii", "replace")
        if not rec[25] & 0x02:
            files[name.split(";")[0].upper()] = (both_endian(rec, 2) * SECTOR, both_endian(rec, 10))
        pos += size
    return files


def boot_elf(stream):
    files = root_files(stream)
    cnf = read_at(stream, *files["SYSTEM.CNF"]).decode("ascii", "replace")
    boot = next(line for line in cnf.splitlines() if line.replace(" ", "").upper().startswith("BOOT2="))
    name = boot.split("\\")[-1].split(";")[0].upper()
    start, size = files[name]
    return name, start, size


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 << 20):
            h.update(chunk)
    return h.digest()


def runs(a, b):
    """Byte runs where b differs from a. A run bridges a gap of up to 7
    unchanged bytes only where the original bytes there are zero (padding),
    so a bundle never carries a non-zero byte of the original."""
    out, i, n = [], 0, len(a)
    while i < n:
        if a[i] == b[i]:
            i += 1
            continue
        j = i
        while j < n:
            if a[j] != b[j]:
                j += 1
                continue
            k = j
            while k < n and k - j < 8 and a[k] == b[k] == 0:
                k += 1
            if k < n and k - j < 8 and a[k] != b[k]:
                j = k
                continue
            break
        out.append((i, b[i:j]))
        i = j
    return out


def original_bytes_carried(a, changes):
    """Non-zero bytes of the original that the runs would carry (must be 0)."""
    return sum(1 for off, raw in changes for k, v in enumerate(raw) if v == a[off + k] != 0)


def s(text):
    raw = text.encode("utf-8")
    return struct.pack("<H", len(raw)) + raw


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("original", type=Path)
    ap.add_argument("patched", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--kit-version", type=int, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--notes", default="")
    args = ap.parse_args()
    with open(args.original, "rb") as o, open(args.patched, "rb") as p:
        name, start, size = boot_elf(o)
        name2, start2, size2 = boot_elf(p)
        assert (name, start, size) == (name2, start2, size2), "the two images differ in boot layout"
        orig, new = read_at(o, start, size), read_at(p, start, size)
    changes = runs(orig, new)
    assert original_bytes_carried(orig, changes) == 0, "a run would carry original bytes"
    changed = sum(len(r) for _, r in changes)
    blob = b"SPKB" + struct.pack("<HH", 1, args.kit_version) + s(name) + s(args.name) + s(args.notes)
    blob += struct.pack("<I", size) + hashlib.sha256(orig).digest() + hashlib.sha256(new).digest()
    blob += sha_file(args.original) + sha_file(args.patched)
    blob += struct.pack("<I", len(changes))
    for off, raw in changes:
        blob += struct.pack("<II", off, len(raw)) + raw
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(blob)
    print(f"{args.output.name}: {name}, ELF {size} bytes, {len(changes)} runs, {changed} kit bytes, "
          f"bundle {len(blob)} bytes")
    for off, raw in changes:
        print(f"  ELF +0x{off:06x} {len(raw)} bytes")


if __name__ == "__main__":
    sys.exit(main())
