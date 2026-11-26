"""Assemble the Steam Kit v24 extension with Clang."""

import argparse
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

# Track IDs with musicNNN.win.mab files in the supported Steam game.
TRACKS = (7, *range(15, 93), *range(94, 117), *range(200, 214))
ROW_SIZE = 24


def music_row(label, track):
    return struct.pack(f"<{ROW_SIZE - 1}sB", label.encode("ascii"), track)


def assemble(clang, build_dir):
    with TemporaryDirectory(dir=build_dir) as tmp:
        obj = Path(tmp) / "tza_update.obj"
        subprocess.run(
            [clang, "--target=x86_64-pc-windows-msvc", "-c",
             Path(__file__).with_suffix(".s"), "-o", obj],
            check=True,
        )
        data = obj.read_bytes()
    machine, sections, _, _, _, optional, _ = struct.unpack_from("<HHIIIHH", data)
    if machine != 0x8664 or optional:
        raise ValueError("Expected an x64 COFF object")
    for section in range(sections):
        name, _, _, size, offset, _, _, relocations, _, _ = struct.unpack_from(
            "<8sIIIIIIHHI", data, 20 + 40 * section
        )
        if name.rstrip(b"\0") == b".text":
            if relocations:
                raise ValueError("Extension must be position independent")
            labels = [music_row("STOP MUSIC", 0), music_row("REVERT TO ORIGINAL", 255)]
            labels.extend(music_row(f"TRACK {n:03d}", n) for n in TRACKS)
            return data[offset:offset + size] + bytes([len(labels)]) + b"".join(labels)
    raise ValueError("Extension is missing its code section")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clang", default="clang")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    code = assemble(args.clang, args.output.resolve().parent)
    args.output.write_bytes(code)
