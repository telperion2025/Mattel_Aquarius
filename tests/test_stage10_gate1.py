# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10 release gate 1: tape round trip against the real S2 ROM.

[C 2026-12-13] Oracle doctrine: the real Mattel S2 BASIC is the
reference.  A program typed into the real ROM and CSAVEd must CLOAD,
LIST and RUN in the synthetic BASIC, and a program CSAVEd by the
synthetic BASIC must CLOAD, LIST and RUN in the real ROM, with the same
RUN output both ways.

What this gate found: the real ROM writes the record stream with no
idle between records, while our CLOAD detokenized and inserted each
record with the tape still running, so it slipped bit phase on the
second record and never finished.  CLOAD now buffers the raw stream
first and expands it from RAM (synth/basic.asm, cl_matched).  The sync
hunt also aligns on bit cells now (bk_hunt), since the real ROM's
leader is met mid-frame.

Media-dependent: skips without the locally supplied decoded ROMs
(decoded/roms/aq_s2.u2, aq2.u5; never committed, docs/aquarius/media.md).
"""
import unittest
from pathlib import Path

from aquarius.machine import AquariusMachine
from aquarius.cassette import TapeDeck, parse_file_block
from synth.build import build
from tools.type_in import boot_basic, type_in, screen_rows

ROOT = Path(__file__).resolve().parent.parent
ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = (ROMS / "aq_s2.u2").exists() and (ROMS / "aq2.u5").exists()

PROG = [
    '10 REM GATE',
    '20 DIM A(5):FOR I=0 TO 5:A(I)=I*I:NEXT I',
    '30 S=0:FOR I=0 TO 5:S=S+A(I):NEXT I:PRINT "SUM";S',
    '40 A$="AQUA":PRINT LEFT$(A$,2);LEN(A$)',
    '50 IF S>50 THEN PRINT "BIG"',
    '60 GOSUB 100:END',
    '100 PRINT INT(7/2);ABS(-4);SGN(-2):RETURN',
]
RUN_OUT = ["SUM 55", "AQ 4", "BIG", " 3 4-1"]

IMG = None


def img():
    global IMG
    if IMG is None:
        IMG = build()
    return IMG


def boot_real():
    m = AquariusMachine((ROMS / "aq_s2.u2").read_bytes(),
                        (ROMS / "aq2.u5").read_bytes(), rom_variant="s2")
    m.run(90)
    kb = m.bus.keyboard
    kb.key_down(45)          # RETURN at the S2 title screen
    m.run(12)
    kb.key_up(45)
    m.run(30)
    return m


def rtype(m, text, gap=14):
    kb = m.bus.keyboard
    for ch in text + "\r":
        kb.press(ch)
        m.run(gap)
        kb.release(ch)
        m.run(gap)


def rpress_return(m):
    kb = m.bus.keyboard
    kb.press("\r")
    m.run(14)
    kb.release("\r")


def real_rows(m):
    t = m.bus.screen_text().decode("latin1")
    # the S2 screen keeps column 0 as a border
    return [t[i + 1:i + 40].rstrip() for i in range(0, len(t), 40)]


def after(rows, marker):
    rows = [r for r in rows if r]
    i = max(k for k, r in enumerate(rows) if r.endswith(marker))
    return rows[i + 1:]


@unittest.skipUnless(HAVE_ROMS, "decoded S2 ROMs not supplied")
class Gate1RoundTrip(unittest.TestCase):

    def test_real_csave_to_synth(self):
        r = boot_real()
        deck = TapeDeck()
        deck.attach_recorder(r)
        for line in PROG:
            rtype(r, line)
        rtype(r, 'CSAVE "GATE"')
        rpress_return(r)     # "Press RETURN key to start"
        r.run(300)
        name, _ = parse_file_block(deck.recorded_pulses(end_zeros=0))
        self.assertEqual(name, b"GATE\x00\x00")

        s = boot_basic(img())
        TapeDeck().play(s, deck.recorded_pulses())
        type_in(s, ['CLOAD "GATE"'], settle=50)
        s.run(900)
        type_in(s, ["LIST"], settle=100)
        rows = after(screen_rows(s), "CLOAD \"GATE\"")
        self.assertEqual(rows[0], "FOUND: GATE")
        listing = after(screen_rows(s), "] LIST")
        # LIST wraps at 40 columns and a line can fill a row exactly,
        # so compare the run-together text
        self.assertEqual("".join(listing[:-1]), "".join(PROG))
        type_in(s, ["RUN"], settle=150)
        self.assertEqual(after(screen_rows(s), "] RUN")[:4], RUN_OUT)

    def test_synth_csave_to_real(self):
        s = boot_basic(img())
        deck = TapeDeck()
        deck.attach_recorder(s)
        type_in(s, PROG + ['CSAVE "GATE"'], settle=50)
        s.run(2000)
        self.assertEqual([r for r in screen_rows(s) if r][-1], "]")

        r = boot_real()
        TapeDeck().play(r, deck.recorded_pulses())
        rtype(r, 'CLOAD "GATE"')
        r.run(30)
        rpress_return(r)
        r.run(900)
        self.assertIn("Found: GATE", real_rows(r))
        rtype(r, "LIST")
        r.run(60)
        listing = after(real_rows(r), "LIST")
        # the S2 screen wraps at 38 columns; compare run-together text
        self.assertEqual("".join(listing[:listing.index("Ok")]),
                         "".join(PROG))
        rtype(r, "RUN")
        r.run(100)
        self.assertEqual(after(real_rows(r), "RUN")[:4], RUN_OUT)


if __name__ == "__main__":
    unittest.main()
