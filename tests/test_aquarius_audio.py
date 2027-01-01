# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Audio pipeline tests: sample rendering, AY mixing, and machine hookup."""

import pathlib
import struct
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.machine import AquariusMachine
from aquarius.memory import AquariusBus
from aquarius.sound import (
    AMPLITUDE, AudioEngine, SPEAKER_AMPLITUDE, render_samples,
)


def samples(pcm: bytes):
    return struct.unpack("<" + "h" * (len(pcm) // 2), pcm)


class TestRenderSamples(unittest.TestCase):
    def test_first_interval_is_rendered(self):
        # 10 T of level 1, then 10 T of level 0 at 1 sample/T.
        events = [(0, 1), (10, 0), (20, 1)]
        got = samples(render_samples(events, start_level=0,
                                     rate=1000, clock_hz=1000))
        self.assertEqual(len(got), 20)
        self.assertEqual(got[:10], (AMPLITUDE,) * 10)
        self.assertEqual(got[10:], (-AMPLITUDE,) * 10)

    def test_empty_events(self):
        self.assertEqual(render_samples([]), b"")


class TestAudioEngine(unittest.TestCase):
    def test_speaker_levels_become_samples(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800))
        engine = AudioEngine(bus, rate=1000, clock_hz=1000)
        bus.speaker_level = 1
        engine.tick(100)
        got = samples(engine.drain())
        self.assertEqual(len(got), 100)
        self.assertTrue(all(v == SPEAKER_AMPLITUDE for v in got))

        bus.speaker_level = 0
        engine.tick(100)
        got = samples(engine.drain())
        self.assertEqual(len(got), 100)
        self.assertTrue(all(v == 0 for v in got))

    def test_ay_tone_is_mixed(self):
        bus = AquariusBus(bytes(0x2000), bytes(0x800), mini_expander=True)
        ay = bus.ay
        ay.address_w(7); ay.data_w(0x3E)   # channel A tone on, noise off
        ay.address_w(8); ay.data_w(0x0F)   # channel A volume 15
        ay.address_w(0); ay.data_w(10)     # period 10

        engine = AudioEngine(bus, rate=1000, clock_hz=1000)
        engine.tick(1000)
        got = samples(engine.drain())
        self.assertEqual(len(got), 1000)
        self.assertGreater(max(got), 0)
        self.assertGreater(len(set(got)), 1)

    def test_machine_audio_hook(self):
        machine = AquariusMachine(None, None, no_rom=True)
        engine = AudioEngine(machine.bus, rate=1000, clock_hz=1000)
        machine.audio = engine
        machine.run_frame()
        self.assertGreater(engine.pending_samples(), 0)

    def test_app_audio_reattaches_after_reset(self):
        from aquarius.frontend_model import AquariusApp
        app = AquariusApp(None, None, no_rom=True)
        engine = app.enable_audio()
        self.assertIs(app.machine.audio, engine)
        app.reset()
        self.assertIsNotNone(app.audio)
        self.assertIs(app.machine.audio, app.audio)
        app.disable_audio()
        self.assertIsNone(app.audio)
        self.assertIsNone(app.machine.audio)


if __name__ == "__main__":
    unittest.main()
