# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4b tests: INT/ABS/SGN/RND/SQR/^/AND/OR/NOT.

The language bank's expression grammar now has MS precedence layers
(OR < AND < NOT < relops < +- < */ < ^ < unary), comparisons yield
-1/0, AND/OR/NOT are 16-bit two's-complement bitwise on ft16 of each
operand, and eval_factor accepts SGN/INT/ABS/SQR/RND keyword-first
before single-letter variables.  RND is a documented LCG (seed' =
(25173*seed + 13849) mod 65536, value = seed'/65536) with bare / n>0
advance, RND(0) repeat, RND(n<0) reseed.  Design: docs/aquarius/
stage-10.md "10C-4b design decisions".  [C 2026-11-30]

Media-free: images build from source.

Regression pins from this stage's bugs:
- fpopde pops its own return address, so it must be called at the
  loop frame, never inside a helper whose own return sits between
  the pushed float and the helper.
- fl32 consumes (renormalizes) FWRK: it is not idempotent; INT's
  negative path re-adds -1 to the signed trunc in FACC instead.
- rnd_lcg takes its seed in BC; rnd_next must copy RNDSEED there.
"""
import unittest

from aquarius.machine import AquariusMachine
from synth.build import build
from synth.tokens import tokenize_body


def type_key(m, ch, press=8000, release=3500):
    m.bus.keyboard.press(ch)
    for _ in range(press):
        m.step()
    m.bus.keyboard.release(ch)
    for _ in range(release):
        m.step()


def rows_of(text):
    return [text[i:i + 40].rstrip() for i in range(0, len(text), 40)]


class FunctionCase(unittest.TestCase):

    def setUp(self):
        img = build()
        self.m = AquariusMachine(img["rom"], img["chargen"],
                                 lang_rom=img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    # helpers (same conventions as the 10C-2/10C-4 suites) ---------------
    def enter(self, line, settle=200):
        for ch in line:
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(settle)

    def command_output(self, line, settle=400, max_rows=8):
        self.enter(line, settle)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        flat = line.replace(" ", "")
        idx = max(i for i, r in enumerate(rows)
                  if flat in r.replace(" ", ""))
        out = []
        for r in rows[idx + 1:idx + 1 + max_rows]:
            if r.rstrip().startswith("]"):
                break
            if r.strip():
                out.append(r.strip())
        return out

    def program(self, lines, settle=200):
        for line in lines:
            self.enter(line, settle)

    # INT / ABS / SGN ----------------------------------------------------
    def test_01_int(self):
        self.assertEqual(self.command_output("PRINT INT(3.5)"), ["3"])
        self.assertEqual(self.command_output("PRINT INT(-3.5)"), ["-4"])
        self.assertEqual(self.command_output("PRINT INT(3)"), ["3"])
        self.assertEqual(self.command_output("PRINT INT(-3)"), ["-3"])
        self.assertEqual(self.command_output("PRINT INT(.5)"), ["0"])

    def test_02_abs(self):
        self.assertEqual(self.command_output("PRINT ABS(-2.5)"),
                         ["2.5"])
        self.assertEqual(self.command_output("PRINT ABS(2.5)"),
                         ["2.5"])
        self.assertEqual(self.command_output("PRINT ABS(0)"), ["0"])

    def test_03_sgn(self):
        self.assertEqual(self.command_output("PRINT SGN(-5)"), ["-1"])
        self.assertEqual(self.command_output("PRINT SGN(0)"), ["0"])
        self.assertEqual(self.command_output("PRINT SGN(5)"), ["1"])

    # SQR ----------------------------------------------------------------
    def test_04_sqr(self):
        self.assertEqual(self.command_output("PRINT SQR(16)"), ["4"])
        self.assertEqual(self.command_output("PRINT SQR(2)"),
                         ["1.41421"])
        self.assertEqual(self.command_output("PRINT SQR(.25)"), [".5"])
        self.assertEqual(self.command_output("PRINT SQR(0)"), ["0"])

    def test_05_sqr_negative_syntax(self):
        self.assertEqual(self.command_output("PRINT SQR(-1)"),
                         ["?SN ERROR"])

    # ^ ------------------------------------------------------------------
    def test_06_pow(self):
        self.assertEqual(self.command_output("PRINT 2^10"), ["1024"])
        self.assertEqual(self.command_output("PRINT 2^-2"), [".25"])
        self.assertEqual(self.command_output("PRINT 3^3"), ["27"])
        self.assertEqual(self.command_output("PRINT 0^0"), ["1"])
        self.assertEqual(self.command_output("PRINT 0^3"), ["0"])

    def test_07_pow_errors(self):
        self.assertEqual(self.command_output("PRINT 0^-1"),
                         ["?SN ERROR"])

    def test_08_pow_precedence_right_assoc(self):
        # 2^3^2 = 2^(3^2) = 512; -2^2 = -(2^2); unary + is transparent
        self.assertEqual(self.command_output("PRINT 2^3^2"), ["512"])
        self.assertEqual(self.command_output("PRINT -2^2"), ["-4"])
        self.assertEqual(self.command_output("PRINT 2+3*4^2"), ["50"])
        self.assertEqual(self.command_output("PRINT (2+3)*4"), ["20"])

    # comparisons / NOT / AND / OR ----------------------------------------
    def test_09_comparisons_yield_minus_one(self):
        self.assertEqual(self.command_output("PRINT 1=1"), ["-1"])
        self.assertEqual(self.command_output("PRINT 1=2"), ["0"])
        self.assertEqual(self.command_output("PRINT 2>1"), ["-1"])
        self.assertEqual(self.command_output("PRINT 2<1"), ["0"])

    def test_10_not(self):
        self.assertEqual(self.command_output("PRINT NOT 0"), ["-1"])
        self.assertEqual(self.command_output("PRINT NOT 1"), ["-2"])
        self.assertEqual(self.command_output("PRINT NOT 1=1"), ["0"])

    def test_11_and_or(self):
        self.assertEqual(self.command_output("PRINT 1=1 AND 2=2"),
                         ["-1"])
        self.assertEqual(self.command_output("PRINT 1=2 AND 1=1"),
                         ["0"])
        self.assertEqual(self.command_output("PRINT 1=1 OR 1=2"),
                         ["-1"])
        self.assertEqual(self.command_output("PRINT 1=2 OR 1=2"),
                         ["0"])
        # bitwise on the 16-bit words (MS doctrine)
        self.assertEqual(self.command_output("PRINT 2 AND 12"), ["0"])
        self.assertEqual(self.command_output("PRINT 2 OR 12"), ["14"])

    def test_12_if_boolean_grammar(self):
        self.program(["10 IF 1=1 AND 2=2 THEN PRINT 9",
                      "20 IF 1=2 OR 1=2 THEN PRINT 8",
                      "30 IF NOT 1=2 THEN PRINT 7"])
        self.assertEqual(self.command_output("RUN", settle=1200),
                         ["9", "7"])

    # keywords vs single-letter variables ---------------------------------
    def test_13_variables_survive_keywords(self):
        self.assertEqual(self.command_output("PRINT I"), ["0"])
        self.assertEqual(self.command_output("PRINT S"), ["0"])
        self.assertEqual(self.command_output("PRINT R"), ["0"])
        self.assertEqual(self.command_output("PRINT A"), ["0"])

    def test_14_keyword_letter_variables(self):
        self.program(["10 A=2.5", "20 PRINT ABS(A)",
                      "30 PRINT INT(A)", "40 I=3",
                      "50 PRINT I^2"])
        self.assertEqual(self.command_output("RUN", settle=1200),
                         ["2.5", "2", "9"])

    def test_15_paren_full_grammar(self):
        self.assertEqual(self.command_output("PRINT (1=1)"), ["-1"])
        self.assertEqual(self.command_output("PRINT (NOT 0)"), ["-1"])
        self.assertEqual(self.command_output("PRINT (2+3)^2"), ["25"])

    # errors ---------------------------------------------------------------
    def test_16_keyword_without_paren_syntax(self):
        self.assertEqual(self.command_output("PRINT INT 3"),
                         ["?SN ERROR"])

    # RND ------------------------------------------------------------------
    def test_17_rnd_deterministic_chain(self):
        # cold seed $0001: first advance = LCG(1)/65536, then the
        # documented chain
        self.assertEqual(self.command_output("X=RND(1)"), [])
        self.assertEqual(self.command_output("PRINT X"), [".595428"])
        self.assertEqual(self.command_output("PRINT RND(1)"),
                         [".932114"])
        self.assertEqual(self.command_output("PRINT RND(1)"),
                         [".308167"])

    def test_18_rnd_zero_repeats(self):
        self.assertEqual(self.command_output("PRINT RND(1)"),
                         [".595428"])
        self.assertEqual(self.command_output("PRINT RND(0)"),
                         [".595428"])
        self.assertEqual(self.command_output("PRINT RND(0)"),
                         [".595428"])

    def test_19_rnd_negative_reseeds(self):
        self.assertEqual(self.command_output("PRINT RND(-3)"),
                         [".0589905"])
        self.assertEqual(self.command_output("PRINT RND(1)"),
                         [".178635"])

    # KTAB parity -----------------------------------------------------------
    def test_20_ktab_matches_tokenizer(self):
        # the new function keywords must tokenize identically in the
        # bank's KTAB (CSAVE path) and synth/tokens.py
        want = tokenize_body("PRINT SGN(1) AND INT(2) OR ABS(3)")
        self.assertEqual(
            want,
            bytes([0x95, 0x20, 0xB2, ord("("), ord("1"), ord(")"), 0x20,
                   0xAD, 0x20, 0xB3, ord("("), ord("2"), ord(")"),
                   0x20, 0xAE, 0x20, 0xB4, ord("("), ord("3"),
                   ord(")")]))


if __name__ == "__main__":
    unittest.main()
