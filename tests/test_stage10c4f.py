# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4f acceptance tests: VAL, STR$, INKEY$.

Semantics pinned here [C 2026-12-04, spec in stage-10.md 4f]:
  * VAL(s): leading numeric from a full string expression;
    leading spaces are skipped (MS); anything non-numeric first
    (including the empty string) gives 0; no E-notation (ours);
    the scratch block is rolled back, so VAL never leaks pool.
  * STR$(expr): exactly the printed-number format (leading
    space for non-negatives, '-' for negatives, E-form past
    1e8); capture via CAPPTR/putc_v; STRTOP trimmed, no leak.
  * INKEY$: bare keyword, non-blocking single matrix scan; no
    key gives the empty string, a held key is consumed and
    returned as a one-char string.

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


class ValCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def test_val_numeric(self):
        enter(self.m, 'PRINT VAL("12.5")')
        self.assertIn(" 12.5", text(self.m))

    def test_val_trailing_garbage_stops_parse(self):
        enter(self.m, 'PRINT VAL("42ABC")')
        self.assertIn(" 42", text(self.m))

    def test_val_nonnumeric_is_zero(self):
        enter(self.m, 'PRINT VAL("ABC")')
        self.assertIn(" 0", text(self.m))

    def test_val_empty_is_zero(self):
        enter(self.m, 'PRINT VAL("")')
        self.assertIn(" 0", text(self.m))

    def test_val_from_string_var(self):
        enter(self.m, 'A$="3.5"')
        enter(self.m, "PRINT VAL(A$)")
        self.assertIn(" 3.5", text(self.m))

    def test_val_skips_leading_spaces(self):
        enter(self.m, 'PRINT VAL("  7")')
        self.assertIn(" 7", text(self.m))

    def test_val_all_spaces_is_zero(self):
        enter(self.m, 'PRINT VAL("   ")')
        self.assertIn(" 0", text(self.m))

    def test_val_negative(self):
        enter(self.m, 'PRINT VAL("-2.5")')
        self.assertIn("-2.5", text(self.m))

    def test_val_leading_dot(self):
        enter(self.m, 'PRINT VAL(".5")')
        self.assertIn(" .5", text(self.m))

    def test_val_str_roundtrip(self):
        enter(self.m, "PRINT VAL(STR$(99))")
        self.assertIn(" 99", text(self.m))

    def test_val_no_pool_leak(self):
        # 200 iterations x 5 scratch bytes would overflow the
        # ~750-byte pool if the scratch block were not rolled back
        for line in ["10 FOR I=1 TO 200", "20 X=VAL(\"12345\")",
                     "30 NEXT I", "40 PRINT 1", "RUN"]:
            enter(self.m, line)
        self.assertIn(" 1", text(self.m))


class StrCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def test_str_positive_keeps_sign_space(self):
        enter(self.m, "PRINT STR$(5)")
        self.assertIn(" 5", text(self.m))

    def test_str_zero(self):
        enter(self.m, "PRINT LEN(STR$(0))")
        self.assertIn(" 2", text(self.m))

    def test_str_negative(self):
        enter(self.m, "A$=STR$(-3.25)")
        enter(self.m, "PRINT A$")
        self.assertIn("-3.25", text(self.m))

    def test_str_fraction_format(self):
        # " .333333" = 8 chars, same as the printed form
        enter(self.m, "PRINT LEN(STR$(1/3))")
        self.assertIn(" 8", text(self.m))

    def test_str_eform(self):
        # >= 1e8 prints d.dddddE+nn; " 1E+08" = 6 chars
        enter(self.m, "PRINT LEN(STR$(100000000))")
        self.assertIn(" 6", text(self.m))

    def test_str_concat(self):
        enter(self.m, 'PRINT "N"+STR$(1)')
        self.assertIn("N 1", text(self.m))

    def test_str_no_pool_leak(self):
        # 200 iterations x ~4 bytes would exhaust the pool if the
        # capture block were not trimmed back
        for line in ["10 FOR I=1 TO 200", "20 A$=STR$(I)",
                     "30 NEXT I", "40 PRINT 1", "RUN"]:
            enter(self.m, line)
        self.assertIn(" 1", text(self.m))


class InkeyCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def test_inkey_no_key_is_empty(self):
        enter(self.m, "A$=INKEY$")
        enter(self.m, "PRINT LEN(A$)")
        self.assertIn(" 0", text(self.m))

    def test_inkey_catches_held_key(self):
        for line in ["10 A$=INKEY$", '20 IF A$="" THEN 10',
                     "30 PRINT A$"]:
            enter(self.m, line)
        enter(self.m, "RUN")
        self.m.bus.keyboard.press("Q")
        self.m.run(50)          # frames: the poll loop scans fast
        self.m.bus.keyboard.release("Q")
        self.m.run(3)
        self.assertIn("Q", text(self.m))

    def test_inkey_parens_rejected(self):
        # bare keyword only: INKEY$( leaves '(' in the stream.  [C
        # 2026-12-12] PRINT now juxtaposes items (MS), so the '(1)' is a
        # second item: no key -> "" then 1; as an expression it fails
        enter(self.m, "PRINT INKEY$(1)")
        self.assertIn(" 1", text(self.m))
        enter(self.m, "A$=INKEY$(1)")
        self.assertIn("?SN ERROR", text(self.m))


if __name__ == "__main__":
    unittest.main()
