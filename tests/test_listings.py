# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Release gate 3: three period-style listings type in and RUN correctly.

Stage 10 acceptance gate 3 (docs/aquarius/stage-10.md, amended
2026-12-12): three ORIGINAL listings written for this project in the
shape of 1983 magazine type-ins (tests/listings/*.bas) are typed into
the synthetic BASIC key by key through the emulated keyboard, RUN,
and the screen is compared row by row.  Real magazine listings are
not committed (publishers' copyright).

Each listing leans on the idioms period listings use: REM banners,
PRINT CHR$(11), TAB(, INPUT with a prompt, RND, two-letter variable
names, READ/DATA into 2-D arrays and string variables, GOSUB, string
building with STR$/RIGHT$, screen POKEs at 12328+, PEEK, DEF FN,
ON..GOTO, PSET/POINT and SOUND.  [C 2026-12-12]
"""
import pathlib
import unittest

from synth.build import build
from tools.type_in import run_listing, screen_rows

HERE = pathlib.Path(__file__).resolve().parent / "listings"
IMG = None


def run(name, keys=""):
    global IMG
    if IMG is None:
        IMG = build()
    text = (HERE / name).read_text(encoding="latin1")
    m, _ = run_listing(text, keys, frames=600, img=IMG)
    return m, screen_rows(m)


class NumberHunt(unittest.TestCase):

    def test_guessing_game(self):
        _, rows = run("guess.bas", "50\r20\r37\r")
        self.assertEqual(rows[:16], [
            "",
            "            NUMBER HUNT",
            "",
            "I AM THINKING OF A NUMBER",
            "FROM 1 TO 100.",
            "",
            "YOUR GUESS? 50",
            "TOO HIGH",
            "",
            "YOUR GUESS? 20",
            "TOO LOW",
            "",
            "YOUR GUESS? 37",
            "YOU GOT IT IN 3 TRIES!",
            "WELL DONE!",
            "]",
        ])


class ScoreTable(unittest.TestCase):

    def test_table(self):
        _, rows = run("tables.bas")
        self.assertEqual(rows[16:24], [
            "] RUN",
            "PLAYER  R1  R2  R3 TOTAL",
            "  A     12   7  30    49",
            "  B     25  25   1    51",
            "  C      9  40   2    51",
            "  D     18  18  18    54",
            "BEST:D WITH 54",
            "]",
        ])


class SketchBox(unittest.TestCase):

    def test_screen(self):
        m, rows = run("sketch.bas")
        self.assertEqual(rows[2], " " + "*" * 38)
        for r in range(3, 7):
            self.assertEqual(rows[r], " *" + " " * 36 + "*")
        self.assertEqual(rows[7], " " + "*" * 38)
        self.assertEqual(rows[10], "BORDER 42 DOTS 40")
        self.assertEqual(rows[11], "]")
        # PSET(20..59, 60): the top band of row 20, cells 10..29, both
        # pixels lit -> mosaic $A3
        cells = bytes(m.bus.read(0x3000 + 20 * 40 + c) for c in range(40))
        self.assertEqual(cells[10:30], b"\xa3" * 20)
        self.assertEqual(cells[:10], b" " * 10)


if __name__ == "__main__":
    unittest.main()
