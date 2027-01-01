#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Run a user-supplied ZEXALL/ZEXDOC CP/M binary against the Z80 core.

    python3 tools/run_zex.py path/to/zexall.com [--max-steps N]

The binary is not distributed with this repository; see
docs/aquarius/media.md.  ZEXALL is slow in pure Python, so start with a
bounded --max-steps smoke run.
"""

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.zex import run_com


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Run ZEXALL/ZEXDOC")
    ap.add_argument("binary", help="CP/M .com image (user-supplied)")
    ap.add_argument("--max-steps", type=int, default=0,
                    help="stop after N instructions (0 = unlimited)")
    args = ap.parse_args(argv)

    data = pathlib.Path(args.binary).read_bytes()
    status, steps = run_com(data, sys.stdout, max_steps=args.max_steps)
    print(f"\n[zex] status={status} instructions={steps}", file=sys.stderr)
    if status == 2:
        print("[zex] step limit reached; increase --max-steps",
              file=sys.stderr)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
