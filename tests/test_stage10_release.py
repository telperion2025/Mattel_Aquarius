# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""1.0 release fixes to the synthetic BASIC, found by typing in listings.

[C 2026-12-12] Each case is a bug or gap the period-style listings
(tests/test_listings.py) exposed:

  * REM was not a statement (any program opening with REM stopped).
  * Variable names: MS rules, a letter then letters/digits, two
    significant; crunched FORI=1TO3 / IFA=BTHEN parse.
  * A finished FOR loop dropped the rest of its line; NEXT J,I.
  * PRINT: trailing ';'/',', PRINT:PRINT, 14-column comma zones,
    juxtaposed items, no trailing space after numbers (S2
    oracle, 2026-12-13).
  * DEF FN's body ends at ':'.
  * X=A(1) stored into the array's slot instead of X.
  * READ into string variables and array elements; READ ...:stmt.
  * INPUT "PROMPT";V.
  * String pool compaction (garbage collection) between statements.
  * SOUND(duration,period) on the 1-bit speaker, parentheses optional.
  * Errors start on a fresh line and name the running line.
  * PRINT CHR$(11) clears the screen.
  * PSET/PRESET/POINT on the 80 x 72 mosaic grid.
  * String arrays DIM A$(n) (assign, read back, READ, GC), DIM lists,
    MS auto-DIM (10) on first use, and two arrays no longer overlap
    (ar_dptr spaced 6-byte descriptors 2 bytes apart).
"""
import unittest

from aquarius.machine import AquariusMachine
from synth.build import build
from tools.type_in import boot_basic, type_in, screen_rows

IMG = None


def img():
    global IMG
    if IMG is None:
        IMG = build()
    return IMG


def run(lines, settle=150):
    m = boot_basic(img())
    type_in(m, lines)
    type_in(m, ["RUN"], settle=settle)
    rows = [r for r in screen_rows(m) if r]
    i = max(k for k, r in enumerate(rows) if r == "] RUN")
    return m, rows[i + 1:]


class Release(unittest.TestCase):

    def out(self, lines, settle=150):
        return run(lines, settle)[1]

    def test_rem(self):
        self.assertEqual(self.out(["10 REM ** TITLE **",
                                   "20 PRINT 1:REM X:PRINT 9"]),
                         [" 1", "]"])

    def test_long_names(self):
        self.assertEqual(self.out(["10 SC=5:SCX=6:HI=7:X1=2:X2=3",
                                   "20 PRINT SC;HI;X1;X2"]),
                         [" 6 7 2 3", "]"])  # SCX is SC

    def test_crunched(self):
        self.assertEqual(self.out(["10 FORI=1TO3:PRINTI;:NEXTI",
                                   "20 A=1:B=2:IFA<BTHENPRINT\"Y\""]),
                         [" 1 2 3Y", "]"])

    def test_for_rest_of_line_and_next_list(self):
        self.assertEqual(self.out([
            "10 FOR I=1 TO 2:FOR J=1 TO 2:PRINT I*10+J;:NEXT J,I:PRINT \"E\""]),
            [" 11 12 21 22E", "]"])

    def test_print_forms(self):
        self.assertEqual(self.out(["10 PRINT \"A\";:PRINT \"B\"",
                                   "20 PRINT:PRINT \"S\"5",
                                   "30 PRINT 1,2"]),
                         ["AB", "S 5", " 1             2", "]"])

    def test_def_fn_ends_at_colon(self):
        self.assertEqual(self.out(["10 DEF FN SQ(XX)=XX*XX:PRINT FN SQ(4)"]),
                         [" 16", "]"])

    def test_array_rvalue_keeps_target(self):
        self.assertEqual(self.out(["10 DIM A(3):A(1)=7:X=A(1):PRINT X;A(0)"]),
                         [" 7 0", "]"])

    def test_read_strings_and_arrays(self):
        self.assertEqual(self.out([
            "10 DIM S(2):READ S(1),A$,B$,X:PRINT S(1);A$;B$;X",
            "20 DATA 5,\"HI, YOU\",BARE,-2"]),
            [" 5HI, YOUBARE-2", "]"])

    def test_input_prompt(self):
        m, _ = run(["10 INPUT \"AGE\";A:PRINT A*2"], settle=60)
        type_in(m, ["21"], settle=60)
        rows = [r for r in screen_rows(m) if r]
        self.assertEqual(rows[-2:], [" 42", "]"])
        self.assertIn("AGE? 21", rows)

    def test_string_gc(self):
        # ~40 bytes of garbage per pass, far past the pool: needs GC
        self.assertEqual(self.out([
            "10 K$=\"KEEP\":FOR I=1 TO 60",
            "20 A$=STR$(I)+\"XXXXXXXXXXXXXXXXXXXXXXXXXXXXXX\"",
            "30 NEXT I:PRINT K$;LEFT$(A$,3)"], settle=1500),
            ["KEEP 60", "]"])

    def test_sound_speaker(self):
        m = boot_basic(img())
        type_in(m, ["10 SOUND(4,10):SOUND 2,10:PRINT \"S\""])
        levels = []
        step = m.step

        def watch():
            t = step()
            levels.append(m.bus.speaker_level)
            return t
        m.step = watch
        type_in(m, ["RUN"], settle=60)
        rows = [r for r in screen_rows(m) if r]
        self.assertEqual(rows[-2:], ["S", "]"])
        edges = sum(1 for a, b in zip(levels, levels[1:]) if a != b)
        self.assertEqual(edges, 12)       # (4 + 2) cycles, 2 edges each

    def test_error_names_line(self):
        self.assertEqual(self.out(["10 PRINT 1;:X=1/", "20 PRINT 2"]),
                         [" 1", "?SN ERROR IN 10", "]"])

    def test_chr11_clears(self):
        m = boot_basic(img())
        type_in(m, ["10 PRINT CHR$(11);\"TOP\"", "RUN"], settle=150)
        self.assertEqual(screen_rows(m)[:2], ["TOP", "]"])

    def test_pset_mosaic(self):
        m, rows = run(["10 PSET(10,60):PSET(11,62):PSET(13,71)",
                       "20 PRINT POINT(10,60);POINT(11,61);POINT(11,62)",
                       "30 PRESET(10,60):PRINT POINT(10,60)"])
        self.assertEqual(rows[:2], ["-1 0-1", " 0"])

    def test_two_arrays_do_not_overlap(self):
        self.assertEqual(self.out([
            "10 DIM A(2),B(2):A(1)=5:B(1)=7:A(2)=9",
            "20 PRINT A(1);B(1);A(2);B(2)"]),
            [" 5 7 9 0", "]"])

    def test_auto_dim(self):
        self.assertEqual(self.out(["10 A(3)=4:B$(10)=\"X\"",
                                   "20 PRINT A(3);B$(10);A(10)",
                                   "30 A(11)=1"]),
                         [" 4X 0", "?BS ERROR IN 30", "]"])

    def test_string_array(self):
        self.assertEqual(self.out([
            "10 DIM N$(3):N$(1)=\"AB\":N$(2)=N$(1)+\"C\":READ N$(3)",
            "20 PRINT N$(1);N$(2);N$(3);LEN(N$(0))",
            "30 DATA XY"]),
            ["ABABCXY 0", "]"])

    def test_string_array_gc(self):
        self.assertEqual(self.out([
            "10 DIM K$(2),W$(5):FOR I=0 TO 5",
            "20 W$(I)=STR$(I)+\"ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZ\":NEXT I",
            "30 FOR J=1 TO 30:T$=STR$(J)+\"QQQQQQQQQQQQQQQQQQQQQQ\":NEXT J",
            "40 PRINT LEFT$(W$(3),4);LEFT$(W$(5),4);LEFT$(T$,4)"],
            settle=1500),
            [" 3ZZ 5ZZ 30Q", "]"])


if __name__ == "__main__":
    unittest.main()
