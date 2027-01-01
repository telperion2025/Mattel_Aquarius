# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Headless frontend-loop tests (no display or audio device required)."""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.frontend_pygame import FRAME_H, FRAME_W, StubDisplay, run
from aquarius.machine import AquariusMachine


class TestPygameLoop(unittest.TestCase):
    def test_stub_display_runs_requested_frames(self):
        machine = AquariusMachine(None, None, no_rom=True)
        display = StubDisplay()
        self.assertEqual(run(machine, display, max_frames=2), 2)
        self.assertEqual(len(display.frames), 2)
        for frame in display.frames:
            self.assertEqual(len(frame), FRAME_W * FRAME_H * 3)

    def test_quit_event_stops_loop(self):
        machine = AquariusMachine(None, None, no_rom=True)
        display = StubDisplay()
        display.events = [("quit", "")]
        self.assertEqual(run(machine, display, max_frames=10), 1)


class TestTkTiming(unittest.TestCase):
    def test_tick_matches_frame_rate(self):
        from aquarius.frontend_tk import TICK_MS
        from aquarius.machine import FRAME_HZ
        self.assertEqual(TICK_MS, round(1000 / FRAME_HZ))


if __name__ == "__main__":
    unittest.main()
