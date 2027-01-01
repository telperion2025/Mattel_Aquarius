# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4e acceptance tests: the string core.

Semantics pinned here [C 2026-12-01]:
  * A string value is the descriptor SLEN/SPTR with STRFL=1.  String
    literals are zero-copy (SPTR into the line text); A$..Z$ hold
    descriptors: in RUN mode assignment is zero-copy into the stored
    records, in direct mode the text is copied into the string pool
    (LBUF is reused by the next line).
  * Pool: PTOP+POLOFF..STRCAP, bump-allocated; clr_vars (NEW, RUN,
    CLEAR, CLOAD/CSAVE) resets STRTOP; bank init seeds it.  Concise
    concat allocates from the pool; > 255 bytes or a full pool is ?OM.
  * PRINT prints string values via the expression path (the old
    verbatim fast path is gone, so PRINT "A"<"B" evaluates).
  * String relops compare byte-wise (stcmp); AND/OR/NOT/*//^ reject
    strings; '+' concatenates.  A string in a numeric context is
    ?SN ERROR, a number assigned to A$ is ?SN ERROR.
  * INPUT A$ (RUN mode only) copies the raw typed line into the pool;
    INPUT chains via es_next so a colon after INPUT continues the
    line.  ASC("") is ?SN ERROR (the statement aborts), LEN("") is 0.

[S 2026-12-01, spec before code]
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


class StringCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def test_print_literal(self):
        enter(self.m, 'PRINT "X"')
        self.assertIn("X", text(self.m))

    def test_literal_pair_semicolon(self):
        enter(self.m, 'PRINT "AB"; "CD"')
        self.assertIn("ABCD", text(self.m))

    def test_assign_and_print_direct(self):
        # direct mode: the pool copy keeps the value alive past LBUF
        enter(self.m, 'A$="HI"')
        enter(self.m, 'PRINT A$')
        self.assertIn("HI", text(self.m))
        self.assertNotIn("?SN ERROR", text(self.m))

    def test_concat(self):
        enter(self.m, 'A$="HI"')
        enter(self.m, 'PRINT A$+"B"')
        self.assertIn("HIB", text(self.m))

    def test_concat_literals(self):
        enter(self.m, 'PRINT "A"+"B"="AB"')
        self.assertIn("-1", text(self.m))

    def test_len_asc(self):
        enter(self.m, 'PRINT LEN("ABC"); ASC("AB")')
        self.assertIn("3 65", text(self.m))

    def test_len_empty(self):
        enter(self.m, 'B$="": PRINT LEN(B$);"."')
        self.assertIn("0.", text(self.m))

    def test_asc_empty_is_syntax(self):
        enter(self.m, 'PRINT ASC("")')
        self.assertIn("?SN ERROR", text(self.m))

    def test_string_relops(self):
        enter(self.m, 'PRINT "A"<"B"; "B"<"A"; "A"<"A"')
        self.assertIn("-1 0 0", text(self.m))

    def test_string_eq_var(self):
        enter(self.m, 'A$="HI": PRINT A$="HI"; A$="XY"')
        self.assertIn("-1 0", text(self.m))

    def test_if_string(self):
        enter(self.m, '10 A$="Y": IF A$="Y" THEN PRINT "MATCH"')
        enter(self.m, 'RUN')
        self.assertIn("MATCH", text(self.m))

    def test_input_string_run(self):
        enter(self.m, '10 INPUT A$: PRINT A$+"!": INPUT B: PRINT B*2')
        enter(self.m, 'RUN')
        enter(self.m, 'HELLO')
        enter(self.m, '21')
        self.assertIn("HELLO!", text(self.m))
        self.assertIn("42", text(self.m))

    def test_run_zerocopy(self):
        # RUN mode: descriptors point into the stored records
        enter(self.m, '10 A$="Z": PRINT A$')
        enter(self.m, 'RUN')
        self.assertIn("Z", text(self.m))

    def test_number_into_string_var(self):
        enter(self.m, 'A$=5')
        self.assertIn("?SN ERROR", text(self.m))

    def test_string_into_numeric_var(self):
        enter(self.m, 'A="X"')
        self.assertIn("?SN ERROR", text(self.m))

    def test_unterminated_literal(self):
        enter(self.m, 'PRINT "X')
        self.assertIn("?SN ERROR", text(self.m))

    def test_numeric_regression(self):
        enter(self.m, 'PRINT 2+2; 3*3; 2^3')
        self.assertIn("4 9 8", text(self.m))


if __name__ == "__main__":
    unittest.main()
