"""Stage 1 tests: Aquarius memory map, VDP text layer, boot acceptance.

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
                             RAM_BASE, ROM_BASIC_SIZE, SCREEN_RAM, USER_RAM)
from aquarius.machine import AquariusMachine, CLOCK_HZ, FRAME_HZ, T_STATES_PER_FRAME
from aquarius.ports import (CASSETTE_OUT_PORT, KEYBOARD_PORT, MINI_EXPANDER_BASE,
                             PRINTER_PORT, VDP_REG_READ_PORT, VDP_REG_WRITE_PORT,
                             VDP_VRAM_READ_PORT, VDP_VRAM_WRITE_PORT, VSYNC_PORT)
from aquarius.video import VDP, TEXT_COLS, TEXT_ROWS, frame_cells, frame_bytes
from aquarius import keyboard as aq_keyboard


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


class TestVDPTextLayer(unittest.TestCase):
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

    def test_vdp_reg_and_vram(self):
        vdp = VDP()
        vdp.write_reg(0x00)
        self.assertEqual(vdp.read_reg(), 0)
        vdp.write_vram(0x41)
        vdp._vram_cursor = 0
        self.assertEqual(vdp.read_vram(), 0x41)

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

    def test_vdp_ports_decode(self):
        from aquarius.memory import AquariusBus
        from aquarius.ports import decode_port_in, decode_port_out
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        bus.vdp = VDP()
        decode_port_out(bus, VDP_REG_WRITE_PORT, 0x00)
        self.assertEqual(decode_port_in(bus, VDP_REG_READ_PORT), 0)
        decode_port_out(bus, VDP_VRAM_WRITE_PORT, 0x42)
        bus.vdp._vram_cursor = 0
        self.assertEqual(decode_port_in(bus, VDP_VRAM_READ_PORT), 0x42)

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
        self.assertEqual(decode_port_in(bus, CASSETTE_OUT_PORT), bus.tape_level)


class TestKeyboardScan(unittest.TestCase):
    def test_scan_idle(self):
        km = aq_keyboard.KeyboardMatrix()
        self.assertEqual(km.scan_value(0x00), 0)      # idle -> no keys down

    def test_scan_key_down(self):
        km = aq_keyboard.KeyboardMatrix()
        km.key_down(0)                                # scan code 0 = col 0 row 0
        v = km.scan_value(0x00)
        self.assertEqual(v & 1, 1)                    # key down -> bit set
        km.key_up(0)
        self.assertEqual(km.scan_value(0x00), 0)


@unittest.skipUnless((ROOT / "decoded" / "roms" / "aq_s2.u2").exists(),
                     "decoded Aquarius ROM set missing; run python3 tools/decode_resources.py")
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


if __name__ == "__main__":
    unittest.main()
