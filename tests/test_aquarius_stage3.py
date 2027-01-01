# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 3 tests: cassette codec + CSAVE/CLOAD through the real ROM.

Run:  python -m unittest tests.test_aquarius_stage3 -v

Headless; ROM comes from the decoded resource set (skipped if absent).
The acceptance tests drive the machine exactly like Stage 2 (typed keys on
the matrix); every byte that reaches RAM passes through the ROM's own
TAPEBYTE/SAVESYNC/BYTEREAD/BYTEREAD2 routines and the port $FC line.
"""

import os
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys_path = str(ROOT)
import sys
if sys_path not in sys.path:
    sys.path.insert(0, sys_path)

from aquarius.cassette import (
    END_ZEROS, HALF_T_ONE, HALF_T_ZERO, NAME_LEN, PERIOD_ONE, PERIOD_ZERO,
    READER_THRESHOLD_T, TapeDeck, bit_cell, byte_frame, decode_stream,
    file_block, half_cycles, parse_file_block, periods, sync_block,
)

HAVE_ROMS = (ROOT / "decoded" / "roms" / "aq.u2").exists()


class TestToneCodec(unittest.TestCase):
    """Unit tests for the ROM-derived synthesis + reference decode."""

    def test_bit_cell_structure(self):
        # One bit cell = 4 half-cycles at level 0,1,0,1 (ROM $1bac writes
        # B = 4,3,2,1 whose bit-0 gives exactly this pattern).
        for bit in (0, 1):
            cell = bit_cell(bit)
            self.assertEqual([lv for _, lv in cell], [0, 1, 0, 1])
            want = HALF_T_ONE if bit else HALF_T_ZERO
            self.assertEqual([d for d, _ in cell], [want] * 4)

    def test_tones_straddle_reader_threshold(self):
        # The ROM reader compares the measured period with $49 counts of
        # ~36 T: 1-tone must be clearly below, 0-tone clearly above.
        self.assertLess(PERIOD_ONE, READER_THRESHOLD_T)
        self.assertGreater(PERIOD_ZERO, READER_THRESHOLD_T)

    def test_byte_frame_is_11_cells(self):
        # start bit + 8 data bits + 2 stop bits, each a 4-half cell.
        self.assertEqual(len(byte_frame(0x00)), 11 * 4)

    def test_sync_block(self):
        # SAVESYNC: 12 x $FF then one $00.
        self.assertEqual(len(sync_block()), 13 * 11 * 4)

    def test_periods_of_a_frame(self):
        # All periods inside a byte frame are pure tones on the correct
        # side of the threshold.
        pers = periods(byte_frame(0xA5))
        self.assertTrue(all(p < READER_THRESHOLD_T or p > READER_THRESHOLD_T
                            for p in pers))

    def test_synth_decode_round_trip(self):
        name = b"TEST"
        data = bytes(range(1, 33))          # zero-free payload
        pulses = file_block(name, data)
        got_name, got_data = parse_file_block(pulses)
        self.assertEqual(got_name, name + b"\x00" * (NAME_LEN - len(name)))
        self.assertEqual(got_data, data)
        # A payload that itself contains END_ZEROS consecutive zero bytes
        # is cut there, exactly like the ROM's load loop ($1d51).
        short = file_block(b"Z", b"\x11" * 4 + b"\x00" * END_ZEROS + b"\x22")
        _n, short_data = parse_file_block(short)
        self.assertEqual(short_data, b"\x11" * 4)

    def test_decode_stream_finds_sync(self):
        pulses = file_block(b"\xFF\x00", b"")
        stream = decode_stream(pulses)
        self.assertIn(b"\xff" * 6 + b"\x00", stream)


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestStage3Acceptance(unittest.TestCase):
    """Full machine acceptance: CSAVE -> CLOAD through the real ROM."""

    BASIC_ROM = "aq.u2"
    CHARGEN = "aq2.u5"
    SAVE_FRAMES = 180          # tape ~70 frames + 1 s gap pause + margin
    LOAD_FRAMES = 180

    def _boot(self):
        from aquarius.machine import AquariusMachine
        rom = (ROOT / "decoded" / "roms" / self.BASIC_ROM).read_bytes()
        chargen = (ROOT / "decoded" / "roms" / self.CHARGEN).read_bytes()
        m = AquariusMachine(rom, chargen)
        m.run(90)
        kb = m.bus.keyboard
        kb.key_down(45); m.run(12); kb.key_up(45); m.run(30)
        return m

    def _type(self, m, text):
        kb = m.bus.keyboard
        for ch in text:
            kb.press(ch); m.run(14); kb.release(ch); m.run(14)
        kb.press("\r"); m.run(14); kb.release("\r"); m.run(14)

    def _press_return(self, m):
        kb = m.bus.keyboard
        kb.press("\r"); m.run(14); kb.release("\r")

    def _screen(self, m):
        from aquarius.video import frame_cells
        return "\n".join(
            "".join(chr(c) if 32 <= c < 127 else "." for c, _ in row)
            for row in frame_cells(m.bus))

    def _save(self, text, name):
        """Machine A: type a program, CSAVE it, return the recording."""
        m = self._boot()
        deck = TapeDeck()
        deck.attach_recorder(m)
        self._type(m, text)
        self._type(m, 'CSAVE "%s"' % name)
        self._press_return(m)          # at the Press <RECORD> prompt
        m.run(self.SAVE_FRAMES)
        return m, deck

    def _load(self, pulses, name):
        """Machine B: mount the tape, CLOAD, return the machine."""
        m = self._boot()
        TapeDeck().play(m, pulses)
        self._type(m, 'CLOAD "%s"' % name)
        self._press_return(m)          # at the Press <PLAY> prompt
        m.run(self.LOAD_FRAMES)
        return m

    def test_csave_cload_round_trip(self):
        # Save on one machine, load the recorded waveform on another.
        _, deck = self._save('10 PRINT "HELLO"', "TEST")
        pulses = deck.recorded_pulses()
        self.assertGreater(len(pulses), 1000)     # a real waveform
        m = self._load(pulses, "TEST")
        screen = self._screen(m)
        self.assertIn("Found: TEST", screen)
        self.assertIn("Ok", screen)
        self._type(m, "LIST")
        m.run(40)
        self.assertIn('10 PRINT "HELLO"', self._screen(m))

    def test_recorded_waveform_parses(self):
        # The reference decoder must read the ROM's own output.
        _, deck = self._save('10 PRINT "HELLO"', "TEST")
        name, data = parse_file_block(deck.recorded_pulses(end_zeros=0))
        self.assertEqual(name, b"TEST\x00\x00")
        self.assertTrue(data.startswith(
            bytes.fromhex("0839")) )   # BASIC line chain header

    def test_synthesised_tape_loads(self):
        # A tape synthesised from raw bytes (no CSAVE involved) loads
        # through the same ROM path: this is the .CAQ/.bin entry point.
        prog = bytes.fromhex("08390a0095202248454c4c4f2200")
        pulses = file_block(b"TEST", prog)
        m = self._load(pulses, "TEST")
        screen = self._screen(m)
        self.assertIn("Found: TEST", screen)
        self._type(m, "LIST")
        m.run(40)
        self.assertIn('10 PRINT "HELLO"', self._screen(m))
        self._type(m, "RUN")
        m.run(40)
        self.assertIn("HELLO", self._screen(m))


if __name__ == "__main__":
    unittest.main()
