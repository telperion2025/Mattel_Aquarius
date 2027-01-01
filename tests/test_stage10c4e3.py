# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4e3 acceptance tests: string functions.

Semantics pinned here [C 2026-12-04, spec in stage-10.md 4e3]:
  * LEFT$(s,n) / RIGHT$(s,n): n is a full expression, clamped
    0..255 (negative -> 0, >= 256 -> 255); n >= len keeps the
    whole string.  Results are zero-copy slices; assignment
    copies into the pool as in 4e2.
  * MID$(s,start[,len]): start 0 is ?SN ERROR (ours; MS is ?FC);
    a start past the end, or a negative len, gives the empty
    string; omitted or >= 256 len gives the whole tail.
  * CHR$(n): n < 0 or > 255 is ?SN ERROR; CHR$(0) is allowed.
  * The slice functions accept string expressions, not only
    literals and variables.
  * Bare L, C, M, R stay numeric variables (kwt miss).

[S 2026-12-04, spec before code]
"""
import unittest

from aquarius.machine import AquariusMachine
from synth.build import build


def type_key(m, ch, press=8000, release=3500):
    m.bus.keyboard.press(ch)
    for _ in range(press):
        m.step()
    m.bus.keyboard.release(ch)
    for _ in range(release):
        m.step()


def rows_of(text):
    return [text[i:i + 40].rstrip() for i in range(0, len(text), 40)]


def enter(m, line, settle=200):
    for ch in line:
        type_key(m, ch)
    type_key(m, "\r")
    m.run(settle)


def screen(m):
    return [r for r in rows_of(m.bus.screen_text().decode("latin1")) if r]


def text(m):
    return "\n".join(screen(m))


class StringFunctionsCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    # LEFT$ / RIGHT$

    def test_left_basic(self):
        enter(self.m, 'PRINT LEFT$("ABCDE",2)')
        self.assertIn("AB", text(self.m))

    def test_left_whole(self):
        enter(self.m, 'PRINT "<"; LEFT$("AB",5); ">"')
        self.assertIn("<AB>", text(self.m))

    def test_left_zero(self):
        enter(self.m, 'PRINT "<"; LEFT$("AB",0); ">"')
        self.assertIn("<>", text(self.m))

    def test_left_negative_clamps_zero(self):
        enter(self.m, 'PRINT "<"; LEFT$("AB",-1); ">"')
        self.assertIn("<>", text(self.m))

    def test_right_basic(self):
        enter(self.m, 'PRINT RIGHT$("ABCDE",3)')
        self.assertIn("CDE", text(self.m))

    def test_right_whole(self):
        enter(self.m, 'PRINT "<"; RIGHT$("AB",9); ">"')
        self.assertIn("<AB>", text(self.m))

    def test_left_var_run(self):
        enter(self.m, '10 A$="ABCDE": PRINT LEFT$(A$,2)+RIGHT$(A$,2)')
        enter(self.m, 'RUN')
        self.assertIn("ABDE", text(self.m))

    # MID$

    def test_mid_basic(self):
        enter(self.m, 'PRINT MID$("ABCDE",2,3)')
        self.assertIn("BCD", text(self.m))

    def test_mid_no_len(self):
        enter(self.m, 'PRINT MID$("ABCDE",2)')
        self.assertIn("BCDE", text(self.m))

    def test_mid_len_over_remaining(self):
        enter(self.m, 'PRINT "<"; MID$("ABCDE",4,9); ">"')
        self.assertIn("<DE>", text(self.m))

    def test_mid_start_past_end(self):
        enter(self.m, 'PRINT "<"; MID$("ABCDE",9,1); ">"')
        self.assertIn("<>", text(self.m))

    def test_mid_negative_len(self):
        enter(self.m, 'PRINT "<"; MID$("ABCDE",2,-1); ">"')
        self.assertIn("<>", text(self.m))

    def test_mid_start_zero_is_syntax(self):
        enter(self.m, 'PRINT MID$("ABCDE",0,1)')
        self.assertIn("?SN ERROR", text(self.m))

    def test_mid_assign_slice(self):
        # a slice assigned to a variable must survive the next line
        enter(self.m, 'A$=MID$("ABCDE",2,3)')
        enter(self.m, 'PRINT A$')
        self.assertIn("BCD", text(self.m))

    # CHR$

    def test_chr_basic(self):
        enter(self.m, 'PRINT CHR$(65)')
        self.assertIn("A", text(self.m))

    def test_chr_concat(self):
        enter(self.m, 'PRINT CHR$(65)+CHR$(66)')
        self.assertIn("AB", text(self.m))

    def test_chr_zero(self):
        enter(self.m, 'A$=CHR$(0)+CHR$(33): PRINT A$')
        self.assertIn("!", text(self.m))

    def test_chr_over_range(self):
        enter(self.m, 'PRINT CHR$(256)')
        self.assertIn("?SN ERROR", text(self.m))

    def test_chr_negative(self):
        enter(self.m, 'PRINT CHR$(-1)')
        self.assertIn("?SN ERROR", text(self.m))

    # expressions as arguments

    def test_nested_functions(self):
        enter(self.m, 'PRINT LEFT$("ABCDE",LEN("BC"))')
        self.assertIn("AB", text(self.m))

    def test_expression_start(self):
        enter(self.m, 'PRINT MID$("ABCDE",1+1,2*2)')
        self.assertIn("BCDE", text(self.m))

    # regressions

    def test_bare_variables_still_work(self):
        enter(self.m, 'L=5: M=6: PRINT L*M')
        self.assertIn("30", text(self.m))

    def test_len_asc_regression(self):
        enter(self.m, 'PRINT LEN("HI"); ASC("A")')
        self.assertIn("2 65", text(self.m))


if __name__ == "__main__":
    unittest.main()
