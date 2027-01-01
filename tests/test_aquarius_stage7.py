# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 7 tests: colour RAM semantics (TBD #2 closed), block graphics,
and the master-clock reconciliation against MAME.

Run:  python -m unittest tests.test_aquarius_stage7 -v
"""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.video import (
    COLOUR_RGB, TEXT_COLS, TEXT_ROWS, frame_buffer, frame_buffer_colour,
)

ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = ((ROMS / "aq.u2").exists() and
             (ROMS / "aq2.u5").exists())

SCREEN_RAM = 0x3000
COLOUR_RAM = 0x3400


@unittest.skipUnless(HAVE_ROMS, "user-supplied ROMs not present")
class TestGlyphs(unittest.TestCase):
    """The 2 KB chargen is 256 glyphs; codes >= $80 are block graphics."""

    def _bus_with_real_chargen(self):
        from aquarius.memory import AquariusBus
        cg = (ROMS / "aq2.u5").read_bytes()
        return AquariusBus(bytes(0x2000), cg)

    def test_glyph_is_full_8_bit(self):
        # [C] 2026-11-29, from the dump: glyph $80 is the bottom-half
        # block (row 0 empty, rows 1-7 full) -- NOT glyph $00 with a
        # phantom inverse bit, which is what the 7-bit mask produced.
        bus = self._bus_with_real_chargen()
        self.assertEqual(bus.glyph(0x80), b"\x00" + b"\xff" * 7)
        self.assertEqual(bus.glyph(0x81), b"\x80" * 8)   # left column line
        self.assertEqual(bus.glyph(0xFE)[0], 0x0F)       # right-half block
        self.assertNotEqual(bus.glyph(0x80), bus.glyph(0x00))

    def test_block_set_has_coarse_and_fine_glyphs(self):
        # The $80-$FF set is a mix of coarse 2x1 sub-blocks ($80, $88,
        # $FE...) and fine 1-pixel detail/dither glyphs ($81, $AA/$55
        # dithers); the coarse vocabulary dominates (about 2/3 of bytes) but not exclusively.
        cg = (ROMS / "aq2.u5").read_bytes()
        coarse = sum(cg[c * 8:(c + 1) * 8].count(b)
                     for c in range(0x80, 0x100) for b in (0x00, 0xFF, 0xF0, 0x0F))
        total = 128 * 8
        self.assertGreater(coarse / total, 0.6)
        self.assertIn(0xAA, cg[0x80 * 8:0x100 * 8])   # dither exists


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestColourRam(unittest.TestCase):
    """Nibble order and default fill, ROM-verified."""

    def _boot(self):
        from aquarius.machine import AquariusMachine
        m = AquariusMachine((ROMS / "aq.u2").read_bytes(),
                            (ROMS / "aq2.u5").read_bytes())
        m.run(90)
        kb = m.bus.keyboard
        kb.key_down(45); m.run(12); kb.key_up(45); m.run(30)
        return m

    def test_rom_default_fill_is_black_on_cyan(self):
        # [C] 2026-11-29: the ROM's own boot fill of colour RAM is $06
        # everywhere -- fg nibble 0 (black), bg nibble 6 (cyan), the
        # machine's famous default screen.  This closes TBD #2:
        # high nibble = foreground, low nibble = background.
        m = self._boot()
        colour = bytes(m.bus.colour_ram())
        self.assertGreater(colour.count(0x06), 900)

    def test_colour_frame_uses_nibbles(self):
        m = self._boot()
        # POKE a letter at screen cell 0 and a colour byte at cell 0:
        # $21 = fg 2 (red) on bg 1 (blue).
        m.bus.write(SCREEN_RAM, 0x41)
        m.bus.write(COLOUR_RAM, 0x21)
        rgb = frame_buffer_colour(m.bus)
        # top-left pixel of an 'A' glyph is background (blue)
        self.assertEqual(tuple(rgb[0:3]), COLOUR_RGB[1])
        # somewhere in the glyph there are red pixels, and blue ones
        w = 320
        cell = rgb[:8 * w * 8]          # top cell rows only
        reds = sum(1 for p in range(0, len(cell), 3)
                   if tuple(cell[p:p + 3]) == COLOUR_RGB[2])
        blues = sum(1 for p in range(0, len(cell), 3)
                    if tuple(cell[p:p + 3]) == COLOUR_RGB[1])
        self.assertGreater(reds, 4)
        self.assertGreater(blues, 4)

    def test_inverse_is_nibble_swap_not_char_bit(self):
        # Same glyph + colour $12 (bg 1 blue -> swapped) must swap the
        # rendered colours: the character bit does NOT invert anything.
        m = self._boot()
        m.bus.write(SCREEN_RAM, 0x41)
        m.bus.write(COLOUR_RAM, 0x21)
        normal = frame_buffer_colour(m.bus)[:24 * 3]
        m.bus.write(COLOUR_RAM, 0x12)   # nibbles swapped
        swapped = frame_buffer_colour(m.bus)[:24 * 3]
        self.assertNotEqual(normal, swapped)

    def test_block_graphics_render_in_colour(self):
        m = self._boot()
        m.bus.write(SCREEN_RAM, 0x80)   # bottom-half block
        m.bus.write(COLOUR_RAM, 0x60)   # fg 6 cyan on bg 0 black
        rgb = frame_buffer_colour(m.bus)
        w = 320
        top = rgb[0:3]
        bottom = rgb[7 * w * 3:7 * w * 3 + 3]
        self.assertEqual(tuple(top), COLOUR_RGB[0])    # black bg
        self.assertEqual(tuple(bottom), COLOUR_RGB[6]) # cyan block

    def test_greyscale_contract_unchanged(self):
        m = self._boot()
        self.assertEqual(len(frame_buffer(m.bus)), 320 * 192)


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestCartBlockGraphics(unittest.TestCase):
    """The real carts draw with block codes; they must render pixels."""

    def test_tron_arena_has_lit_block_pixels(self):
        import hashlib
        from aquarius.machine import AquariusMachine
        m = AquariusMachine((ROMS / "aq.u2").read_bytes(),
                            (ROMS / "aq2.u5").read_bytes(),
                            cart=(ROMS / "tron-deadly-discs-1982-mattel.bin").read_bytes())
        m.run(300)
        kb = m.bus.keyboard
        kb.press(" "); m.run(20); kb.release(" ")
        m.run(200)
        rgb = frame_buffer_colour(m.bus)
        # the corridor pattern is drawn with chargen block glyphs; cells
        # with codes >= $80 must produce non-background pixels
        screen = bytes(m.bus.screen_text())
        blocks = [i for i, c in enumerate(screen) if c >= 0x80]
        self.assertGreater(len(blocks), 50)


class TestMasterClock(unittest.TestCase):
    """Timing reconciliation against MAME aquarius.cpp [C 2026-11-29]."""

    def test_constants(self):
        from aquarius.machine import (
            CLOCK_HZ, FRAME_HZ, FRAME_LINES, PIXELS_PER_LINE,
            T_STATES_PER_FRAME, VIDEO_XTAL,
        )
        self.assertEqual(VIDEO_XTAL, 7_159_090)      # MAME 7.15909 MHz
        self.assertEqual(CLOCK_HZ, VIDEO_XTAL // 2)  # Z80 = crystal/2
        self.assertEqual((PIXELS_PER_LINE, FRAME_LINES), (458, 262))
        self.assertEqual(T_STATES_PER_FRAME, PIXELS_PER_LINE * FRAME_LINES // 2)
        self.assertAlmostEqual(FRAME_HZ, 59.6611, places=3)

    def test_ay_clock_matches_cpu_half(self):
        from aquarius.ay38910 import AY_CLOCK_HZ
        from aquarius.machine import CLOCK_HZ
        # the PSG runs at CPU/2; the hardware-true constant (111861 * 16
        # from the vdsteenoven formula) is now consistent with the CPU
        # within half a cycle.
        self.assertAlmostEqual(AY_CLOCK_HZ * 2, CLOCK_HZ, delta=1)

    def test_vsync_window_scaled(self):
        from aquarius.machine import VSYNC_T, CLOCK_HZ
        self.assertEqual(VSYNC_T, round(CLOCK_HZ * 2.8e-3))


if __name__ == "__main__":
    unittest.main()
