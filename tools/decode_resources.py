#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Verify the repository's reference resources and decode any .b64 files.

The repository does not distribute ROMs, cartridge dumps, or tape images;
supply those yourself (see docs/aquarius/media.md) and verify them with
`tools/verify_roms.py`. This helper remains for the plain-text reference
collection and any legacy base64 fixtures under resources/.

Run:

    python3 tools/decode_resources.py

Decoded .b64 files land under decoded/, mirroring the resources/ tree, and
every file is MD5-checked against docs/aquarius/manifest.md5.
"""
import base64
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "resources"
SYNTH_DIST = ROOT / "synth" / "dist"      # [C 2026-11-29] Stage 9 distributables
OUT = ROOT / "decoded"
MANIFEST = ROOT / "docs" / "aquarius" / "manifest.md5"


def main() -> int:
    expected = {}
    for line in MANIFEST.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            digest, path = line.split(None, 1)
            expected[path.strip()] = digest

    failures = []
    # [C 2026-11-29] Stage 9: the synthetic ROM images are OUR OWN clean-room
    # binaries and freely distributable, so they ship as .b64 under
    # synth/dist/ and decode into decoded/roms/ next to the user-supplied
    # oracle ROMs (which the synthetic variant never touches).
    for src in sorted(SYNTH_DIST.glob("*.b64")):
        dest = OUT / "roms" / src.name.removesuffix(".b64")
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = base64.b64decode(src.read_text())
        dest.write_bytes(data)
        digest = hashlib.md5(data).hexdigest()
        rel = str(dest.relative_to(ROOT))
        want = expected.get(rel)
        status = "OK" if want == digest else f"MISMATCH (expected {want})"
        if want != digest:
            failures.append(str(dest))
        print(f"{rel}  md5={digest}  {status}")
    for src in sorted(RESOURCES.rglob("*.b64")):
        rel = src.relative_to(RESOURCES).with_suffix("")  # strip .b64
        dest = OUT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        data = base64.b64decode(src.read_text())
        dest.write_bytes(data)
        digest = hashlib.md5(data).hexdigest()
        want = expected.get(str(src.relative_to(ROOT)).removesuffix(".b64"))
        status = "OK" if want == digest else f"MISMATCH (expected {want})"
        if want != digest:
            failures.append(str(dest))
        print(f"{dest.relative_to(ROOT)}  md5={digest}  {status}")

    # also verify plain-text resources
    for src in sorted(RESOURCES.rglob("*")):
        if src.suffix == ".b64" or src.is_dir():
            continue
        rel = str(src.relative_to(ROOT))
        want = expected.get(rel)
        if want is None:
            continue                       # docs / credits / unlisted fixtures
        digest = hashlib.md5(src.read_bytes()).hexdigest()
        if want != digest:
            failures.append(str(src))
            print(f"{rel}  MISMATCH")

    if failures:
        print(f"\n{len(failures)} file(s) failed verification", file=sys.stderr)
        return 1
    print("\nAll present reference resources verified "
          "(ROM/media are user-supplied; see docs/aquarius/media.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
