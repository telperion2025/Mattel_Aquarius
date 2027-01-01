# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 9 tests: the synthetic ROM monitor (boot, banner, commands).

Builds the ROM from source via synth.build (no media required) and
drives it through the emulator keyboard.  [C 2026-11-29]
"""
import unittest

from aquarius.machine import AquariusMachine
from synth.build import build


def make_machine():
    img = build()
    m = AquariusMachine(img["rom"], img["chargen"])
    m.run(30)
    return m


def type_key(m, ch, press=8000, release=3500):
    m.bus.keyboard.press(ch)
    for _ in range(press):
        m.step()
    m.bus.keyboard.release(ch)
    for _ in range(release):
        m.step()


def type_line(m, s):
    for ch in s:
        type_key(m, ch)
    type_key(m, "\r")
    m.run(40)


def screen(m):
    return m.bus.screen_text().decode("latin1")


class TestBoot(unittest.TestCase):

    def test_banner(self):
        m = make_machine()
        text = screen(m)
        self.assertIn("AQUARIUS SYNTH ROM 1.0", text)
        self.assertIn("TYPE HELP FOR COMMANDS", text)
        self.assertIn("> ", text)

    def test_software_lock_value_zero(self):
        img = build()
        # lock byte at $077F must be 0 (documented in stage-9.md)
        self.assertEqual(img["rom"][0x77f], 0x00)

    def test_build_deterministic(self):
        import hashlib
        h1 = hashlib.sha256(build()["rom"]).hexdigest()
        h2 = hashlib.sha256(build()["rom"]).hexdigest()
        self.assertEqual(h1, h2)

    def test_sizes(self):
        img = build()
        self.assertEqual(len(img["rom"]), 8192)
        self.assertEqual(len(img["chargen"]), 2048)


class TestCommands(unittest.TestCase):

    def test_ver(self):
        m = make_machine()
        type_line(m, "VER")
        self.assertIn("SYNTH ROM 1.0", screen(m))

    def test_help(self):
        m = make_machine()
        type_line(m, "HELP")
        text = screen(m)
        for cmd in ("CLS", "VER", "HELP", "PEEK", "POKE", "MEM",
                    "CALL", "SAVE", "LOAD"):
            self.assertIn(cmd, text)

    def test_peek_poke_roundtrip(self):
        m = make_machine()
        type_line(m, "POKE 3100 5A")
        type_line(m, "PEEK 3100")
        self.assertIn("5A", screen(m))
        self.assertEqual(m.bus.read(0x3100), 0x5A)

    def test_mem_after_another_command(self):
        # regression (2026-11-29 [C]): rdhex4 used to parse unbounded
        # digits and read stale LINEBUF bytes after a previous longer
        # command, so "MEM 3000" after "PEEK 3000" dumped $0000.
        m = make_machine()
        type_line(m, "PEEK 3000")
        type_line(m, "MEM 3000")
        self.assertIn("3000 ", screen(m))
        self.assertNotIn("0000 ", screen(m))

    def test_bad_command(self):
        m = make_machine()
        type_line(m, "XYZ")
        self.assertIn("?SYNTAX", screen(m))

    def test_cls(self):
        m = make_machine()
        type_line(m, "CLS")
        # only the prompt remains
        self.assertEqual(screen(m).strip(), ">")


if __name__ == "__main__":
    unittest.main()
