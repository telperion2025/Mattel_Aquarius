#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Verify user-supplied Aquarius media against docs/aquarius/manifest.md5.

The repository does not distribute ROMs, cartridge dumps, or tape images.
Point this tool at the directory containing your copies; it requires the
BASIC and charset ROMs and checks any other manifest-listed files present.

    python3 tools/verify_roms.py decoded/roms

Exit status: 0 = all checked files good, 1 = missing/mismatched media,
2 = bad invocation.
"""

import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "docs" / "aquarius" / "manifest.md5"
REQUIRED = ("aq.u2", "aq2.u5")


def load_expected() -> dict:
    """basename -> md5, from the repo manifest."""
    expected = {}
    for line in MANIFEST.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) == 2:
            expected[pathlib.Path(parts[1]).name] = parts[0].lower()
    return expected


def digest(path: pathlib.Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Verify user-supplied Aquarius media")
    ap.add_argument("directory", nargs="?", default=str(ROOT / "decoded" / "roms"),
                    help="media directory (default: decoded/roms)")
    args = ap.parse_args(argv)

    media = pathlib.Path(args.directory)
    if not media.is_dir():
        print(f"error: not a directory: {media}", file=sys.stderr)
        return 2

    expected = load_expected()
    failures = []

    for name in REQUIRED:
        path = media / name
        if not path.exists():
            failures.append(f"missing required file: {name}")
            continue
        got = digest(path)
        want = expected.get(name)
        if want is None:
            print(f"warning: {name} is not listed in {MANIFEST.name}")
        elif got != want:
            failures.append(f"{name}: md5 {got} != {want}")
        else:
            print(f"OK   {name}  {got}")

    for path in sorted(media.iterdir()):
        if not path.is_file() or path.name in REQUIRED:
            continue
        want = expected.get(path.name)
        if want is None:
            print(f"skip {path.name}  (not in manifest)")
            continue
        got = digest(path)
        if got != want:
            failures.append(f"{path.name}: md5 {got} != {want}")
        else:
            print(f"OK   {path.name}  {got}")

    if failures:
        print("", file=sys.stderr)
        for failure in failures:
            print(f"FAIL {failure}", file=sys.stderr)
        return 1

    print(f"\nAll checked media in {media} match the manifest.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
