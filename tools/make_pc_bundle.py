"""Make a Sky Pirates Kit bundle for the Steam version of The Zodiac Age (.spkw)
from a release build of the PC kit (source/pc/build.ps1 in the kit tree).

    python tools/make_pc_bundle.py <kit build folder> <out.spkw> --edition <tza_steam.h>
        --kit-version N --name "<name>" [--notes "<notes>"] [--test-build SHA=LABEL ...]

The bundle holds the kit's own two files, the loader (installed as
x64\\dinput8.dll) and the kit (x64\\SkyPiratesKit\\SkyPiratesKit.dll), and the
SHA-256 of every FFXII_TZA.exe build it was tested on. Those builds are read
from the edition header the kit was compiled with (ED_BUILDS), so the
patcher offers the kit for exactly the builds the kit itself accepts. No game
bytes: the files are the kit's own code.

--test-build adds a build the kit does not know, for testing the patcher
only (such a bundle is marked TEST in its notes and must never be shipped).
The script refuses a bundle without builds, files that are not 64-bit
Windows DLLs, and files that contain the builder's folder paths.

Format (little-endian): magic b"SPKW", u16 format (1), u16 kit version,
str name, str notes, u32 build count, per build 32-byte SHA-256 and str
label, u32 file count, per file str path and u32 length + bytes.
str = u16 length + UTF-8.
"""
import argparse
import hashlib
import os
import re
import struct
import sys
from pathlib import Path

FILES = [("dinput8.dll", "dinput8.dll"), ("SkyPiratesKit/SkyPiratesKit.dll", "SkyPiratesKit.dll")]


def text(s):
    b = s.encode("utf-8")
    return struct.pack("<H", len(b)) + b


def edition_builds(header):
    source = Path(header).read_text(encoding="utf-8")
    assert "#define ED_BUILDS" in source, f"{header}: no ED_BUILDS"
    # The definition: its line and every continuation line (ending in a backslash).
    lines = source.split("#define ED_BUILDS", 1)[1].splitlines()
    body = lines[0]
    for line in lines[1:]:
        if not body.rstrip().endswith("\\"):
            break
        body += "\n" + line
    builds = re.findall(r'\{\s*"([0-9a-f]{64})"\s*,\s*"([^"]*)"\s*\}', body)
    return [(bytes.fromhex(sha), label) for sha, label in builds]


def check_dll(path, data):
    assert data[:2] == b"MZ", f"{path}: not a Windows program file"
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    assert data[pe:pe + 4] == b"PE\0\0", f"{path}: no PE header"
    machine, = struct.unpack_from("<H", data, pe + 4)
    characteristics, = struct.unpack_from("<H", data, pe + 22)
    assert machine == 0x8664, f"{path}: not x64"
    assert characteristics & 0x2000, f"{path}: not a DLL"
    latin = data.decode("latin-1").lower()
    for folder in (os.environ.get("USERPROFILE", ""), str(Path(__file__).resolve().parents[1])):
        assert not folder or folder.lower() not in latin, f"{path}: contains a build folder path"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("build")
    ap.add_argument("out")
    ap.add_argument("--edition", required=True)
    ap.add_argument("--kit-version", type=int, required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--notes", default="")
    ap.add_argument("--test-build", action="append", default=[])
    a = ap.parse_args()

    builds = edition_builds(a.edition)
    notes = a.notes
    for spec in a.test_build:
        sha, _, label = spec.partition("=")
        assert re.fullmatch(r"[0-9a-f]{64}", sha), f"bad SHA-256 {sha!r}"
        builds.append((bytes.fromhex(sha), label or "test build"))
    if a.test_build:
        notes = ("TEST bundle: not for release. " + notes).strip()
    assert builds, "no game build: the kit knows none yet (editions/tza_steam.h ED_BUILDS)"

    out = b"SPKW" + struct.pack("<HH", 1, a.kit_version) + text(a.name) + text(notes)
    out += struct.pack("<I", len(builds))
    for sha, label in builds:
        out += sha + text(label)
    out += struct.pack("<I", len(FILES))
    for rel, name in FILES:
        data = (Path(a.build) / name).read_bytes()
        check_dll(name, data)
        out += text(rel) + struct.pack("<I", len(data)) + data
        print(f"{rel:34} {len(data):7} bytes  {hashlib.sha256(data).hexdigest()}")
    Path(a.out).write_bytes(out)
    print(f"{a.out}: {len(out)} bytes, {len(builds)} build(s), kit v{a.kit_version}"
          + (" (TEST)" if a.test_build else ""))


if __name__ == "__main__":
    try:
        main()
    except AssertionError as e:
        sys.exit(f"error: {e}")
