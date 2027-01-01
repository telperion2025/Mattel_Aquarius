# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tests for the minimal CP/M harness used by the ZEXALL/ZEXDOC runner."""

import io
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.zex import run_com


def _com(program: bytes, message: bytes = b"") -> bytes:
    body = program.ljust(0x10, b"\x00")
    return body + message


class TestZexHarness(unittest.TestCase):
    def test_bdos_print_string_and_warm_boot(self):
        # LD DE,$0110; LD C,9; CALL $0005; JP $0000
        program = bytes([0x11, 0x10, 0x01, 0x0E, 0x09,
                         0xCD, 0x05, 0x00, 0xC3, 0x00, 0x00])
        out = io.StringIO()
        status, steps = run_com(_com(program, b"HELLO$"), out)
        self.assertEqual(status, 0)
        self.assertIn("HELLO", out.getvalue())
        self.assertGreater(steps, 0)

    def test_bdos_console_output(self):
        # LD E,'A'; LD C,2; CALL $0005; JP $0000
        program = bytes([0x1E, 0x41, 0x0E, 0x02,
                         0xCD, 0x05, 0x00, 0xC3, 0x00, 0x00])
        out = io.StringIO()
        status, _ = run_com(_com(program), out)
        self.assertEqual(status, 0)
        self.assertEqual(out.getvalue(), "A")

    def test_step_limit(self):
        # Infinite loop: JR $ (0x18 0xFE)
        out = io.StringIO()
        status, steps = run_com(_com(bytes([0x18, 0xFE])), out,
                                max_steps=100)
        self.assertEqual(status, 2)
        self.assertEqual(steps, 100)


if __name__ == "__main__":
    unittest.main()
