"""Packaging tests: the desktop-app entry point (aquarius/app.py).

Run:  python -m unittest tests.test_app -v

Everything here is headless: the built-in ROM decode, settings
persistence, start-up fallback order, ROM-variant detection for
File > Load ROM directory, and the --self-test smoke test that CI runs
against the frozen build.
"""

import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius import app as appmod  # noqa: E402
from aquarius.frontend_model import detect_rom_variant  # noqa: E402


class AppTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.data = pathlib.Path(self._tmp.name)
        self.builtin = appmod.builtin_rom_dir(data=self.data)

    def tearDown(self):
        self._tmp.cleanup()


class TestBuiltinRom(AppTestCase):
    def test_decodes_shipped_images(self):
        for name in ("synth24.u2", "synth2.u5", "synth.u2"):
            self.assertTrue((self.builtin / name).exists(), name)
        self.assertEqual((self.builtin / "synth24.u2").stat().st_size, 24576)

    def test_damaged_copy_is_replaced(self):
        rom = self.builtin / "synth24.u2"
        good = rom.read_bytes()
        rom.write_bytes(b"\0" * 10)
        appmod.builtin_rom_dir(data=self.data)
        self.assertEqual(rom.read_bytes(), good)

    def test_builtin_rom_passes_manifest(self):
        app, note = appmod.build_app(appmod.load_settings(self.data),
                                     self.builtin)
        self.assertFalse(app.no_rom)
        self.assertEqual(app.rom_variant, "synth24")
        self.assertEqual(app.ram_pack_kb, 16)
        self.assertIn("CALL A000", note)


class TestSettings(AppTestCase):
    def test_defaults_without_file(self):
        s = appmod.load_settings(self.data)
        self.assertEqual(s, {"rom_dir": None, "rom_variant": "synth24",
                             "ram_pack_kb": 16, "mini_expander": False,
                             "scale": 3})

    def test_round_trip(self):
        s = {"rom_dir": "/somewhere", "rom_variant": "s2",
             "ram_pack_kb": 32, "mini_expander": True, "scale": 4}
        appmod.save_settings(s, self.data)
        self.assertEqual(appmod.load_settings(self.data), s)

    def test_damaged_file_is_ignored(self):
        (self.data / "settings.json").write_text("{not json")
        self.assertEqual(appmod.load_settings(self.data)["rom_variant"],
                         "synth24")

    def test_bad_values_fall_back(self):
        (self.data / "settings.json").write_text(json.dumps(
            {"rom_dir": 5, "rom_variant": "zz", "ram_pack_kb": 7,
             "mini_expander": "yes", "scale": 9}))
        self.assertEqual(appmod.load_settings(self.data),
                         {"rom_dir": None, "rom_variant": "synth24",
                          "ram_pack_kb": 16, "mini_expander": False,
                          "scale": 3})

    def test_builtin_rom_is_not_remembered_as_user_folder(self):
        app, _ = appmod.build_app(appmod.load_settings(self.data),
                                  self.builtin)
        app.reconfigure(ram_pack_kb=48)
        s = appmod.settings_from_app(app, self.builtin)
        self.assertIsNone(s["rom_dir"])
        self.assertEqual(s["rom_variant"], "synth24")
        self.assertEqual(s["ram_pack_kb"], 48)

    def test_window_scale_is_remembered(self):
        app, _ = appmod.build_app(appmod.load_settings(self.data),
                                  self.builtin)
        s = appmod.settings_from_app(app, self.builtin, scale=1)
        appmod.save_settings(s, self.data)
        self.assertEqual(appmod.load_settings(self.data)["scale"], 1)
        self.assertEqual(
            appmod.settings_from_app(app, self.builtin, scale=7)["scale"], 3)

    def test_user_folder_is_remembered(self):
        user = self.data / "mine"
        user.mkdir()
        for name in ("synth24.u2", "synth2.u5"):
            (user / name).write_bytes((self.builtin / name).read_bytes())
        app, _ = appmod.build_app(appmod.load_settings(self.data),
                                  self.builtin)
        app.reconfigure_roms(user, rom_variant="synth24")
        s = appmod.settings_from_app(app, self.builtin)
        self.assertEqual(s["rom_dir"], str(user.resolve()))
        app2, note = appmod.build_app(s, self.builtin)
        self.assertEqual(pathlib.Path(app2.rom_dir), user.resolve())
        self.assertIn("ROMs loaded from", note)

    def test_data_dir_override(self):
        with mock.patch.dict(os.environ, {"AQUARIUS_DATA_DIR": "/x/y"}):
            self.assertEqual(appmod.data_dir(), pathlib.Path("/x/y"))


class TestStartupFallback(AppTestCase):
    def test_missing_user_folder_falls_back_to_builtin(self):
        s = appmod.load_settings(self.data)
        s.update(rom_dir=str(self.data / "gone"), rom_variant="s1")
        app, note = appmod.build_app(s, self.builtin)
        self.assertEqual(app.rom_variant, "synth24")
        self.assertIn("unusable", note)

    def test_broken_bundle_gives_no_rom_shell(self):
        empty = self.data / "empty"
        empty.mkdir()
        app, note = appmod.build_app(appmod.load_settings(self.data), empty)
        self.assertTrue(app.no_rom)
        self.assertIn("no-ROM shell", note)


class TestDetectVariant(AppTestCase):
    def test_prefers_current_variant(self):
        self.assertEqual(detect_rom_variant(self.builtin, "synth"), "synth")
        self.assertEqual(detect_rom_variant(self.builtin, "synth24"),
                         "synth24")

    def test_real_rom_folder_switches_away_from_synth(self):
        d = self.data / "real"
        d.mkdir()
        (d / "aq.u2").write_bytes(b"\0")
        (d / "aq2.u5").write_bytes(b"\0")
        self.assertEqual(detect_rom_variant(d, "synth24"), "s1")

    def test_empty_folder_keeps_default(self):
        d = self.data / "none"
        d.mkdir()
        self.assertEqual(detect_rom_variant(d, "s2"), "s2")


class TestSelfTest(AppTestCase):
    def test_self_test_passes(self):
        out = io.StringIO()
        self.assertEqual(appmod.self_test(self.builtin, out=out), 0)
        self.assertIn("self-test: PASS", out.getvalue())


if __name__ == "__main__":
    unittest.main()
