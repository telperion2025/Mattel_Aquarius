# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 8 tests: the documented no-ROM shell (design-spec §8 TBD #4).

Run:  python -m unittest tests.test_aquarius_stage8 -v

The shell is a real machine model without ROMs: the ROM region reads
the floating-bus convention 0xFF, so the CPU executes 0xFF (RST $38)
whose fetch is again 0xFF and pc deterministically pins at $0038.  The
banner is drawn by the emulator into text RAM (documented as emulator
behaviour, not machine behaviour).
"""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = (ROMS / "aq.u2").exists()


class TestNoRomBus(unittest.TestCase):
    def test_requires_explicit_no_rom(self):
        from aquarius.memory import AquariusBus
        with self.assertRaises(ValueError):
            AquariusBus(None, None)

    def test_floating_bus_convention(self):
        from aquarius.memory import AquariusBus
        bus = AquariusBus(no_rom=True)
        self.assertEqual(bus.read(0x0000), 0xFF)
        self.assertEqual(bus.read(0x1FFF), 0xFF)
        self.assertEqual(bus.glyph(0x41), b"\x00" * 8)  # blank chargen
        # RAM still works: the machine model is complete without ROMs
        bus.write(0x3000, 0x41)
        self.assertEqual(bus.read(0x3000), 0x41)


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestNoRomShell(unittest.TestCase):
    def _screen(self, app):
        from aquarius.video import frame_cells
        return "\n".join(
            "".join(chr(c) if 32 <= c < 127 else "." for c, _ in row)
            for row in frame_cells(app.machine.bus))

    def test_machine_pins_pc_at_rst38(self):
        from aquarius.machine import AquariusMachine
        m = AquariusMachine(None, None, no_rom=True)
        m.run(300)
        self.assertEqual(m.cpu.pc, 0x38)

    def test_shell_banner(self):
        from aquarius.frontend_model import AquariusApp
        app = AquariusApp(None, None, no_rom=True)
        screen = self._screen(app)
        self.assertIn("NO ROM IMAGE LOADED", screen)
        self.assertIn("Load ROM directory", screen)
        # banner keeps the machine's default look: black on cyan
        colour = bytes(app.machine.bus.colour_ram())
        self.assertGreater(colour.count(0x06), 900)

    def test_shell_recovers_with_verified_roms(self):
        import hashlib
        from aquarius.frontend_model import AquariusApp
        # [C 2026-11-29] reconfigure_roms verifies aq.u2 against the
        # manifest; skip when only the MAME-variant dump is present.
        manifest_md5 = None
        for ln in (ROOT / "docs" / "aquarius" /
                   "manifest.md5").read_text().splitlines():
            if ln.endswith("resources/roms/aq.u2"):
                manifest_md5 = ln.split()[0]
        if hashlib.md5((ROMS / "aq.u2").read_bytes()).hexdigest() != manifest_md5:
            self.skipTest("aq.u2 does not match manifest (MAME variant?)")
        app = AquariusApp(None, None, no_rom=True)
        app.reconfigure_roms(ROMS)          # default manifest is module-relative
        self.assertFalse(app.no_rom)
        app.machine.run(90)
        kb = app.machine.bus.keyboard
        kb.key_down(45); app.machine.run(12); kb.key_up(45)
        app.machine.run(30)
        self.assertIn("Copyright", self._screen(app))

    def test_shell_rejects_tampered_roms(self):
        import tempfile
        from aquarius.frontend_model import AquariusApp, RomError
        app = AquariusApp(None, None, no_rom=True)
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            for name in ("aq.u2", "aq2.u5"):
                data = bytearray((ROMS / name).read_bytes())
                data[0] ^= 0xFF                       # tamper
                (d / name).write_bytes(bytes(data))
            with self.assertRaises(RomError):
                app.reconfigure_roms(d)
        # shell survives the failed load
        self.assertTrue(app.no_rom)
        self.assertIn("NO ROM IMAGE LOADED", self._screen(app))

    def test_from_directory_missing_dir_raises(self):
        from aquarius.frontend_model import AquariusApp, RomError
        with self.assertRaises((RomError, FileNotFoundError)):
            AquariusApp.from_directory("/nonexistent/rom/dir")


if __name__ == "__main__":
    unittest.main()
