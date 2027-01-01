#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""List (detokenize) a BASIC program from an Aquarius .caq tape image.

    python3 tools/caq_list.py PATH [PATH ...]

The .caq container is the standard cassette framing
([12 x $FF + $00][6-byte name][12 x $FF + $00][data]); the data is the
linked, tokenized BASIC program (see docs/aquarius/basic-format.md).
Non-BASIC data (machine-code tapes) is detected and reported as such.

Stage 10A [C 2026-11-29].  Token table: synth/tokens.py.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from synth.tokens import walk_program  # noqa: E402


def parse_caq(data: bytes):
    """Return (name, payload) from .caq framing, or None if not framed."""
    if len(data) < 40:
        return None
    if data[:13] != b"\xff" * 12 + b"\x00":
        return None
    name = data[13:19]
    if data[19:31] != b"\xff" * 12:
        return None
    k = data.find(b"\x00", 31)
    if k < 0:
        return None
    return name, data[k + 1:]


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print(__doc__)
        return 2
    status = 0
    for path in argv:
        p = pathlib.Path(path)
        data = p.read_bytes()
        parsed = parse_caq(data)
        if parsed is None:
            print(f"{p.name}: not a .caq cassette image (missing framing)")
            status = 1
            continue
        name, payload = parsed
        print(f"=== {p.name}  name={name!r}  {len(payload)} data bytes ===")
        try:
            lines = walk_program(payload)
        except ValueError as e:
            print(f"  not a BASIC program: {e}")
            status = 1
            continue
        for lineno, text in lines:
            print(f"{lineno:5d} {text}")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
