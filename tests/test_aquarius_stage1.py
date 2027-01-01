# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 1 tests: Aquarius memory map, text layer, boot acceptance.

Run:  python -m unittest discover -s tests -v
Headless: no display, no audio; ROM comes from the decoded resource set
(refuses to run if the decode fails).
"""

import os
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys_path = str(ROOT)
import sys
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)

from aquarius.memory import (AquariusBus, CHARGEN_BASE, CHARGEN_SIZE, COLOUR_RAM,
                             CART_BASE, EXP_BASE, RAM_BASE, ROM_BASIC_SIZE,
                             SCREEN_RAM, USER_RAM)
from aquarius.machine import AquariusMachine, CLOCK_HZ, FRAME_HZ, T_STATES_PER_FRAME
from aquarius.ports import (CASSETTE_OUT_PORT, KEYBOARD_PORT, MINI_EXPANDER_BASE,
                             PRINTER_PORT, VSYNC_PORT)
from aquarius.video import TEXT_COLS, TEXT_ROWS, frame_cells, frame_bytes
from aquarius import keyboard as aq_keyboard


HAVE_ROMS = ((ROOT / "decoded" / "roms" / "aq.u2").exists() and
             (ROOT / "decoded" / "roms" / "aq2.u5").exists())


def decoded(name: str) -> bytes:
    return (ROOT / "decoded" / "roms" / name).read_bytes()


class TestMemoryMap(unittest.TestCase):
    def test_rom_sizes(self):
        self.assertEqual(ROM_BASIC_SIZE, 0x2000)
        self.assertEqual(CHARGEN_SIZE, 0x800)

    def test_basic_rom_read_only(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        bus.write(0x0010, 0xAA)
        self.assertEqual(bus.read(0x0010), 0x00)

    def test_chargen_read_only(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        bus.write(0x2000, 0x55)
        self.assertEqual(bus.read(0x2000), 0x00)

    def test_stock_ram_screen_colour_system_user(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        bus.write(SCREEN_RAM + 5, 0x41)
        self.assertEqual(bus.read(SCREEN_RAM + 5), 0x41)
        bus.write(COLOUR_RAM + 3, 0x72)
        self.assertEqual(bus.read(COLOUR_RAM + 3), 0x72)
        bus.write(USER_RAM + 0x10, 0x99)
        self.assertEqual(bus.read(USER_RAM + 0x10), 0x99)

    def test_ram_base(self):
        self.assertEqual(RAM_BASE, 0x3000)

    def test_unmapped_open_bus(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        self.assertEqual(bus.read(0x7000), 0xFF)
        self.assertEqual(bus.read(0xD000), 0xFF)


class TestExpansionRam(unittest.TestCase):
    """Every advertised RAM-pack size must actually back its advertised
    bytes.  Regression: _PACK_SIZE was 0x400 while only three packs were
    allocated, so a '16 KB' pack backed just 3 KB and $4400 upward read
    open bus."""

    def _bus(self, kb, cart=None):
        return AquariusBus(bytes(0x2000), bytes(0x800),
                           ram_pack_kb=kb, cart=cart)

    def test_stock_has_no_expansion(self):
        bus = self._bus(0)
        self.assertEqual(bus.read(EXP_BASE), 0xFF)
        self.assertEqual(bus.read(CART_BASE), 0xFF)

    def test_each_size_backs_every_16k_block(self):
        for kb in (16, 32, 48):
            with self.subTest(kb=kb):
                bus = self._bus(kb)
                for block in range(kb // 16):
                    base = EXP_BASE + block * 0x4000
                    first, last = base, base + 0x3FFF
                    bus.write(first, 0x10 + block)
                    bus.write(last, 0xA0 + block)
                    self.assertEqual(bus.read(first), 0x10 + block,
                                     f"{kb} KB: first byte of block {block}")
                    self.assertEqual(bus.read(last), 0xA0 + block,
                                     f"{kb} KB: last byte of block {block}")

    def test_bytes_beyond_the_selected_size_are_open_bus(self):
        # 16 KB stops at $7FFF; 32 KB stops at $BFFF.  (48 KB fills the
        # entire $4000-$FFFF window when no cart is mounted.)
        self.assertEqual(self._bus(16).read(0x8000), 0xFF)
        self.assertEqual(self._bus(32).read(CART_BASE), 0xFF)
        self.assertEqual(self._bus(16).read(0x4000 + 16 * 1024), 0xFF)

    def test_cart_takes_precedence_over_third_pack(self):
        cart = bytes([0x11]) * 0x4000
        bus = self._bus(48, cart=cart)
        # The 48 KB pack is still present below the cart window ...
        bus.write(EXP_BASE, 0x5A)
        self.assertEqual(bus.read(EXP_BASE), 0x5A)
        # ... but $C000-$FFFF is the ROM, and writes to it are ignored.
        bus.write(CART_BASE, 0x99)
        self.assertEqual(bus.read(CART_BASE), 0x11)


class TestScheduler(unittest.TestCase):
    """VSYNC level and held-interrupt behaviour."""

    def _machine(self):
        from aquarius.machine import (AquariusMachine, T_STATES_PER_FRAME,
                                      VSYNC_T)
        return AquariusMachine(None, None, no_rom=True), T_STATES_PER_FRAME, VSYNC_T

    def test_vsync_waveform(self):
        m, frame_t, vsync_t = self._machine()
        self.assertEqual(m.vsync_level_at(0), 0)
        self.assertEqual(m.vsync_level_at(vsync_t - 1), 0)
        self.assertEqual(m.vsync_level_at(vsync_t), 1)
        self.assertEqual(m.vsync_level_at(frame_t - 1), 1)
        self.assertEqual(m.vsync_level_at(frame_t), 0)
        self.assertEqual(m.vsync_level_at(frame_t + vsync_t), 1)

    def test_interrupt_is_held_until_accepted(self):
        m, _, _ = self._machine()
        m.cpu.iff1 = m.cpu.iff2 = False
        m.run_frame()
        self.assertTrue(m._int_pending)
        self.assertTrue(m.cpu.int_line)

        m.cpu.iff1 = m.cpu.iff2 = True
        m.step()
        self.assertFalse(m._int_pending)
        self.assertFalse(m.cpu.int_line)
        self.assertEqual(m.cpu.pc, 0x0038)

    def test_disabled_interrupts_leave_line_clear(self):
        m, _, _ = self._machine()
        m.interrupts = False
        m.run_frame()
        self.assertFalse(m._int_pending)
        self.assertFalse(m.cpu.int_line)

    def test_interrupt_cycles_are_counted(self):
        m, frame_t, _ = self._machine()
        m.cpu.iff1 = m.cpu.iff2 = True
        m.run_frame()
        # The frame budget plus at most one instruction of overshoot; the
        # old implementation discarded the accepted interrupt's 13 T.
        self.assertGreaterEqual(m.total_tstates, frame_t)
        self.assertFalse(m._int_pending)


class TestTextLayer(unittest.TestCase):
    def test_frame_cells_shape(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        cells = frame_cells(bus)
        self.assertEqual(len(cells), TEXT_ROWS)
        self.assertEqual(len(cells[0]), TEXT_COLS)
        self.assertEqual(len(bus.screen_text()), 960)

    def test_frame_bytes_size(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        fb = frame_bytes(bus)
        self.assertEqual(len(fb), TEXT_COLS * TEXT_ROWS * 8 * 8)

    def test_text_after_bus_write(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        bus.write(SCREEN_RAM, 0x41)
        bus.write(COLOUR_RAM, 0x71)
        cells = frame_cells(bus)
        self.assertEqual(cells[0][0], (0x41, 0x71))


class TestPorts(unittest.TestCase):
    def test_port_constants(self):
        self.assertEqual(CASSETTE_OUT_PORT, 0xFC)
        self.assertEqual(VSYNC_PORT, 0xFD)
        self.assertEqual(PRINTER_PORT, 0xFE)
        self.assertEqual(KEYBOARD_PORT, 0xFF)
        self.assertEqual(MINI_EXPANDER_BASE, 0xF0)

    def test_undecoded_ports_open_bus(self):
        from aquarius.memory import AquariusBus
        from aquarius.ports import decode_port_in, decode_port_out
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        # Ports $00-$03 are not decoded on a real Aquarius (no VDP chip).
        for port in (0x00, 0x01, 0x02, 0x03):
            decode_port_out(bus, port, 0x42)
            self.assertEqual(decode_port_in(bus, port), 0xFF)

    def test_keyboard_port_mask(self):
        from aquarius.ports import is_keyboard_port
        self.assertTrue(is_keyboard_port(0x00FF))
        self.assertTrue(is_keyboard_port(0x7FFF))
        self.assertFalse(is_keyboard_port(0x00FC))

    def test_cassette_speaker_ports(self):
        from aquarius.memory import AquariusBus
        from aquarius.ports import decode_port_in, decode_port_out
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        decode_port_out(bus, CASSETTE_OUT_PORT, 0x01)
        self.assertEqual(bus.speaker_level, 1)
        # the cassette input stage inverts the tape signal [S 2026-12-12]
        self.assertEqual(decode_port_in(bus, CASSETTE_OUT_PORT),
                         bus.tape_level ^ 1)


class TestKeyboardScan(unittest.TestCase):
    """RAW port semantics: the ROM complements the value itself (KEYCHK2:
    in a,(c); cpl; and $3f), so a pressed key reads LOW (0) and idle rows
    read HIGH (1)."""

    def test_scan_idle(self):
        km = aq_keyboard.KeyboardMatrix()
        self.assertEqual(km.scan_value(0x00), 0xFF)    # idle -> all rows high

    def test_scan_key_down(self):
        km = aq_keyboard.KeyboardMatrix()
        km.key_down(0)                                # internal col 0, row 0
        v = km.scan_value(0x00)
        self.assertEqual(v & 1, 0)                    # key down -> bit LOW
        self.assertEqual((v >> 1) & 1, 1)            # other rows stay high
        km.key_up(0)
        self.assertEqual(km.scan_value(0x00), 0xFF)

    def test_scan_single_column_selects(self):
        km = aq_keyboard.KeyboardMatrix()
        km.key_down(aq_keyboard.SHIFT_KEY)           # ROM column 8, bit 4
        # B=$7F scans ROM column 8 only: SHIFT reads LOW there...
        v = km.scan_value(0x7F)
        self.assertEqual((v >> 4) & 1, 0)
        # ...and B=$FE (ROM column 1) does not see it.
        self.assertEqual(km.scan_value(0xFE), 0xFF)

    def test_host_map_matches_rom_tables(self):
        # RETURN is ROM scan code 4 (natural table): column 1, row bit 3.
        self.assertEqual(aq_keyboard.host_key_to_scans("\r"), (False, 7 * 6 + 3))
        # 'P' is the shifted form of 'p' (scan code 10): same key, SHIFT held.
        p_plain = aq_keyboard.host_key_to_scans("p")
        p_shift = aq_keyboard.host_key_to_scans("P")
        self.assertEqual(p_plain[1], p_shift[1])
        self.assertFalse(p_plain[0])
        self.assertTrue(p_shift[0])


@unittest.skipUnless((ROOT / "decoded" / "roms" / "aq_s2.u2").exists(),
                     "user-supplied ROMs missing; see docs/aquarius/media.md")
class TestBootAcceptance(unittest.TestCase):
    def test_boot_banner_text(self):
        rom = decoded("aq_s2.u2")
        chargen = decoded("aq2.u5")
        m = AquariusMachine(rom, chargen, ram_pack_kb=0, cart=None, rom_variant="s2")
        m.run(60)
        cells = frame_cells(m.bus)
        flat = "".join(chr(ch) if 32 <= ch < 127 else "." for row in cells for ch, _c in row)
        self.assertIn("BASIC", flat)
        self.assertIn("Press RETURN", flat)


@unittest.skipUnless(HAVE_ROMS, "user-supplied ROMs not present")
class TestStage2Acceptance(unittest.TestCase):
    """Stage 2: splash -> BASIC transition via RETURN, then a typed line.

    Everything goes through the real ROM keyboard scan / debounce /
    decode chain: raw row bits at port $FF, ROM debounce (>=4 scans),
    natural+shift decode tables, and the RET PE fix in z80/core.py.
    """

    ROM_VARIANT = "s1"
    BASIC_ROM = "aq.u2"

    def _boot(self):
        rom = decoded(self.BASIC_ROM)
        chargen = decoded("aq2.u5")
        m = AquariusMachine(rom, chargen)
        m.run(90)                       # splash settles
        return m

    def _rows(self, m):
        return ["".join(chr(c) if 32 <= c < 127 else "."
                        for c, _ in row) for row in frame_cells(m.bus)]

    def test_return_enters_basic(self):
        m = self._boot()
        kb = m.bus.keyboard
        kb.key_down(45)                  # RETURN = internal index 45
        m.run(12)
        kb.key_up(45)
        m.run(30)
        flat = "\n".join(self._rows(m))
        self.assertIn("Copyright", flat)
        self.assertIn("Ok", flat)

    def test_typed_print_2_plus_2(self):
        m = self._boot()
        kb = m.bus.keyboard
        kb.key_down(45); m.run(12); kb.key_up(45); m.run(30)

        def type_char(ch):
            kb.press(ch); m.run(14); kb.release(ch); m.run(14)

        for ch in "PRINT 2+2":
            type_char(ch)
        kb.press("\r"); m.run(14); kb.release("\r"); m.run(30)
        rows = self._rows(m)
        echo = next(i for i, row in enumerate(rows) if "PRINT 2+2" in row)
        result = next(row.strip() for row in rows[echo + 1:] if row.strip())
        self.assertEqual(result, "4")        # the evaluated line itself
        self.assertIn("Ok", "\n".join(rows[echo + 1:]))


if __name__ == "__main__":
    unittest.main()
