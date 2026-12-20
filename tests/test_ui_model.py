"""Usability features of the frontend model (2026-12-20 UI pass).

Run:  python -m unittest tests.test_ui_model -v

Headless: typing text in (paste, Start BASIC), the host-key queue that
keeps fast typing from losing keys, copying the screen as text, and
the status-bar summary.  The tkinter layer only forwards to these.
"""

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius import app as appmod  # noqa: E402
from aquarius.frontend_model import AquariusApp  # noqa: E402


def _settle(app, frames):
    for _ in range(frames):
        app.tick()


def _finish_typing(app, limit=5000):
    for _ in range(limit):
        if not app.keys_pending:
            return
        app.tick()
    raise AssertionError("typing never finished")


class BuiltinTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.builtin = appmod.builtin_rom_dir(data=pathlib.Path(cls._tmp.name))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def basic(self):
        """The built-in ROM, booted into Synth BASIC via Start BASIC."""
        app = AquariusApp.from_directory(self.builtin, rom_variant="synth24",
                                         ram_pack_kb=16)
        _settle(app, 30)
        self.assertTrue(app.start_basic())
        _finish_typing(app)
        _settle(app, 40)
        self.assertIn("SYNTH BASIC", app.screen_as_text())
        return app


class TestTypeText(BuiltinTestCase):
    def test_paste_program_and_run(self):
        app = self.basic()
        queued, skipped = app.type_text(
            "10 FOR I=1 TO 5\r\n20 PRINT I*I;\n30 NEXT I\nRUN\n")
        self.assertEqual(skipped, 0)
        self.assertTrue(app.typing)
        self.assertIn("typing", app.summary())
        _finish_typing(app)
        _settle(app, 60)
        self.assertFalse(app.typing)
        self.assertIn(" 1 4 9 16 25", app.screen_as_text())

    def test_fast_host_keys_are_queued_not_lost(self):
        # Every key goes down before the previous one comes up, as with
        # a fast typist: nothing may be dropped.
        app = self.basic()
        prev = None
        for ch in "PRINT 6*7\r":
            self.assertTrue(app.key_down(ch))
            if prev is not None:
                app.key_up(prev)
            prev = ch
        app.key_up(prev)
        self.assertFalse(app.typing)    # typed keys don't count as a paste
        _finish_typing(app)
        _settle(app, 30)
        self.assertIn(" 42", app.screen_rows())

    def test_held_key_stays_down_until_released(self):
        app = self.basic()
        kb = app.machine.bus.keyboard
        app.key_down("q")
        _settle(app, 20)
        self.assertTrue(kb.held())
        app.key_up("q")
        _settle(app, 5)
        self.assertEqual(kb.held(), [])

    def test_lost_focus_releases_held_key(self):
        app = self.basic()
        kb = app.machine.bus.keyboard
        app.key_down("q")
        _settle(app, 5)
        app.release_keys()
        _settle(app, 5)
        self.assertEqual(kb.held(), [])

    def test_cancel_typing(self):
        app = self.basic()
        app.type_text("PRINT 1\n" * 20)
        _settle(app, 3)
        app.cancel_typing()
        self.assertFalse(app.typing)
        self.assertEqual(app.typing_left, 0)
        self.assertEqual(app.machine.bus.keyboard.held(), [])


class TestTextAndSummary(unittest.TestCase):
    def test_unknown_characters_are_skipped(self):
        app = AquariusApp(None, None, no_rom=True)
        self.assertEqual(app.type_text("A\u00e9\tB\n"), (4, 1))
        self.assertEqual(app.typing_left, 4)

    def test_start_basic_needs_builtin_rom(self):
        app = AquariusApp(None, None, no_rom=True)
        self.assertFalse(app.start_basic())
        self.assertFalse(app.typing)

    def test_screen_text_of_no_rom_shell(self):
        app = AquariusApp(None, None, no_rom=True)
        rows = app.screen_rows()
        self.assertEqual(len(rows), 24)
        text = app.screen_as_text()
        self.assertTrue(text.startswith("NO ROM IMAGE LOADED".center(40)
                                        .rstrip()))
        self.assertTrue(text.endswith("CPU pc pinned at $0038.\n"))

    def test_summary(self):
        app = AquariusApp(None, None, no_rom=True, ram_pack_kb=16,
                          mini_expander=True)
        self.assertEqual(app.summary(),
                         "No ROM \u00b7 16 KB RAM pack \u00b7 Mini Expander")
        app.turbo = 5
        self.assertIn("speed x5", app.summary())
        app.paused = True
        self.assertTrue(app.summary().endswith("PAUSED"))
        app.reconfigure(ram_pack_kb=0)
        self.assertIn("no RAM pack", app.summary())

    def test_tk_module_imports_without_tk(self):
        from aquarius import frontend_tk
        self.assertIn(frontend_tk.SCALE, frontend_tk.SCALE_CHOICES)
        self.assertIn("CALL A000", frontend_tk.GETTING_STARTED)


if __name__ == "__main__":
    unittest.main()
