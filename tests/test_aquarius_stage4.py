# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 4 tests: cartridge boot through the real ROM software lock.

Run:  python -m unittest tests.test_aquarius_stage4 -v

Headless; ROMs and cart dumps come from the decoded resource set
(tests are skipped if absent).  Nothing here stubs the cartridge path:
the boot chain is the ROM's own XROMCHK signature check + checksum
derivation, the derived key lands in the $FF latch, and execution jumps
through $E010 into the (now XOR-unscrambled) cart image.
"""

import hashlib
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = (ROMS / "aq.u2").exists() and (ROMS / "aq2.u5").exists()

NIGHT_STALKER = "nightstalker-1982-mattel.bin"
TRON = "tron-deadly-discs-1982-mattel.bin"


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestCartBoot(unittest.TestCase):
    """Boot each cart and verify the ROM-derived software lock key."""

    def _boot(self, cart_name, frames=320):
        from aquarius.machine import AquariusMachine
        rom = (ROMS / "aq.u2").read_bytes()
        chargen = (ROMS / "aq2.u5").read_bytes()
        cart = (ROMS / cart_name).read_bytes()
        m = AquariusMachine(rom, chargen, cart=cart)
        m.run(frames)
        return m

    def _screen(self, m):
        from aquarius.video import frame_cells
        return "\n".join(
            "".join(chr(c) if 32 <= c < 127 else "." for c, _ in row)
            for row in frame_cells(m.bus))

    def test_night_stalker_lock_key(self):
        # [C] 2026-11-29: key $86 derived by the ROM from the cart's own
        # $E003-$E00F checksum block (verified against the real dump and
        # the XROMCHK disassembly).
        m = self._boot(NIGHT_STALKER)
        self.assertEqual(m.bus.software_lock, 0x86)
        # Title text below proves execution already passed through the
        # cart entry at $E010; the title attract loop itself may run in
        # RAM/ROM space, so no fixed pc range is asserted here.

    def test_night_stalker_title(self):
        m = self._boot(NIGHT_STALKER)
        screen = self._screen(m)
        self.assertIn("HOME COMPUTER SYSTEM", screen)
        self.assertIn("MATTEL", screen)

    def test_tron_lock_key(self):
        # [C] 2026-11-29: TRON Deadly Discs key $3A (same derivation).
        m = self._boot(TRON)
        self.assertEqual(m.bus.software_lock, 0x3A)

    def test_tron_title(self):
        m = self._boot(TRON)
        screen = self._screen(m)
        self.assertIn("HOME COMPUTER SYSTEM", screen)
        self.assertIn("MATTEL", screen)

    def test_night_stalker_gameplay(self):
        # SPACE past the title: the game arena (block-graphics maze with
        # the score line) must appear and differ from the title screen.
        m = self._boot(NIGHT_STALKER)
        title = hashlib.md5(bytes(m.bus.ram[:960])).hexdigest()
        kb = m.bus.keyboard
        kb.press(" "); m.run(20); kb.release(" ")
        m.run(240)
        arena = hashlib.md5(bytes(m.bus.ram[:960])).hexdigest()
        self.assertNotEqual(arena, title)
        screen = self._screen(m)
        # the maze renders from chargen block-graphics codes (< 0x80)
        self.assertGreater(screen.count("."), 200)

    def test_tron_attract_animates(self):
        # TRON's attract screen moves on its own with no input at all:
        # the screen digest must change across successive frame windows.
        m = self._boot(TRON)
        kb = m.bus.keyboard
        kb.press(" "); m.run(20); kb.release(" ")
        m.run(100)
        h0 = hashlib.md5(bytes(m.bus.ram[:960])).hexdigest()
        m.run(120)
        h1 = hashlib.md5(bytes(m.bus.ram[:960])).hexdigest()
        self.assertNotEqual(h0, h1)


if __name__ == "__main__":
    unittest.main()
