# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 9 tests: synthetic ROM tape SAVE/LOAD against the reference codec.

Covers the three documented guarantees (docs/aquarius/stage-9.md):
1. SAVE writes a waveform the reference decoder can parse byte-exactly.
2. LOAD restores an oracle tape (aquarius.cassette.file_block) byte-exactly.
3. Machine-to-machine SAVE -> LOAD round trip through the tape deck.

[C 2026-11-29]
"""
import unittest

from aquarius.cassette import TapeDeck, file_block, parse_file_block
from aquarius.machine import AquariusMachine
from synth.build import build

SAVE_FRAMES = 1600          # a full 1 KB SAVE completes well inside this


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


def screen(m):
    return m.bus.screen_text().decode("latin1")


class TestSave(unittest.TestCase):

    def test_save_parses_byte_exactly(self):
        m = make_machine()
        deck = TapeDeck()
        deck.attach_recorder(m)
        payload = bytes((i * 7 + 3) & 0xff for i in range(1024))
        for i, b in enumerate(payload):
            m.bus.write(0x3900 + i, b)
        type_line(m, 'SAVE "TEST"')
        m.run(SAVE_FRAMES)
        self.assertIn("SAVED.", screen(m))
        name, data = parse_file_block(deck.recorded_pulses())
        self.assertEqual(name, b"TEST\x00\x00")
        self.assertEqual(data, payload)


class TestLoadOracle(unittest.TestCase):

    def test_load_oracle_tape(self):
        payload = bytes(i & 0xff for i in range(1024))
        tape = file_block(b"TEST", payload)
        m = make_machine()
        TapeDeck().play(m, tape)
        type_line(m, 'LOAD "TEST"')
        for _ in range(8):
            m.run(500)
            if "FOUND" in screen(m):
                break
        self.assertIn("FOUND: TEST", screen(m))
        ram = bytes(m.bus.read(0x3900 + i) for i in range(1024))
        self.assertEqual(ram, payload)


class TestRoundTrip(unittest.TestCase):

    def test_save_then_load_between_machines(self):
        payload = bytes((i * 13 + 5) & 0xff for i in range(1024))
        ma = make_machine()
        deck = TapeDeck()
        deck.attach_recorder(ma)
        for i, b in enumerate(payload):
            ma.bus.write(0x3900 + i, b)
        type_line(ma, 'SAVE "ROUND"')
        ma.run(SAVE_FRAMES)
        self.assertIn("SAVED.", screen(ma))
        recording = deck.recorded_pulses()

        mb = make_machine()
        TapeDeck().play(mb, recording)
        type_line(mb, 'LOAD "ROUND"')
        for _ in range(8):
            mb.run(500)
            if "FOUND" in screen(mb):
                break
        self.assertIn("FOUND: ROUND", screen(mb))
        ram = bytes(mb.bus.read(0x3900 + i) for i in range(1024))
        self.assertEqual(ram, payload)


if __name__ == "__main__":
    unittest.main()
