#!/usr/bin/env python3
"""Decode the base64 resource files in resources/ into decoded/ and verify MD5s.

Binary resources (ROMs, tape images, emulators) are stored in this repo as
base64 text because the initial bulk commit was made
through a text-only API.
Run this script once after cloning:

    python3 tools/decode_resources.py

Decoded files land under decoded/, mirroring the resources/ tree, and every
file's MD5 is checked against docs/aquarius/manifest.md5.
"""
import base64
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "resources"
OUT = ROOT / "decoded"
MANIFEST = ROOT / "docs" / "aquarius" / "manifest.md5"


def main() -> int:
    expected = {}
    for line in MANIFEST.read_text().splitlines():
        line = line.strip()
        if line:
            digest, path = line.split(None, 1)
            expected[path.strip()] = digest

    failures = []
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
        digest = hashlib.md5(src.read_bytes()).hexdigest()
        want = expected.get(str(src.relative_to(ROOT)))
        if want != digest:
            failures.append(str(src))
            print(f"{src.relative_to(ROOT)}  MISMATCH")

    if failures:
        print(f"\n{len(failures)} file(s) failed verification", file=sys.stderr)
        return 1
    print("\nAll resources decoded and verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
