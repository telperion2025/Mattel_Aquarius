# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4a tests: the MBF float core behind the evaluator.

The language bank's expression evaluator, PRINT, assignment, FOR/NEXT
and IF now run on 4-byte Microsoft Binary Format floats (fadd, fsub,
fmul, fdiv with round-to-nearest, fcmp, funpk/fpack, prf with MS
fixed/E-form formatting; design: synth/basic.asm header and
docs/aquarius/stage-10.md "10C-4" sections).  [C 2026-11-30]

Media-free: images build from source.

Regression pins from this stage's bugs:
- variables are re-read from their table each use: PRINT of a
  variable after an unrelated PRINT must show the variable, not the
  leftover FACC (the reversed fmov4 copied FACC INTO the variable).
- FOR/NEXT must terminate: fcmp clobbers B, so the step sign travels
  in RAM (STEPTMP), not in B.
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


class FloatCase(unittest.TestCase):

    def setUp(self):
        img = build()
        self.m = AquariusMachine(img["rom"], img["chargen"],
                                 lang_rom=img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    # helpers (same conventions as the 10C-2 suite) ---------------------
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

    # PRINT number formatting -----------------------------------------
    def test_01_fixed_format(self):
        self.assertEqual(self.command_output("PRINT 2+2"), ["4"])
        self.assertEqual(self.command_output("PRINT 2.5-0.25"),
                         ["2.25"])
        self.assertEqual(self.command_output("PRINT .5"), [".5"])
        self.assertEqual(self.command_output("PRINT 10/4"), ["2.5"])

    def test_02_six_digit_fractions(self):
        self.assertEqual(self.command_output("PRINT 1/3"), [".333333"])
        self.assertEqual(self.command_output("PRINT 100/3"),
                         ["33.3333"])
        self.assertEqual(self.command_output("PRINT -100/7"),
                         ["-14.2857"])

    def test_03_eform(self):
        self.assertEqual(self.command_output("PRINT 100000000"),
                         ["1E+08"])
        self.assertEqual(self.command_output("PRINT 0.001"), ["1E-03"])
        self.assertEqual(self.command_output("PRINT 0.0001"),
                         ["1E-04"])
        # 0.01 itself stays fixed (the boundary is < 0.01)
        self.assertEqual(self.command_output("PRINT 0.01"), [".01"])

    def test_04_negatives(self):
        self.assertEqual(self.command_output("PRINT -2.5*4"), ["-10"])
        self.assertEqual(self.command_output("PRINT -7/2"), ["-3.5"])
        self.assertEqual(self.command_output("PRINT -.5"), ["-.5"])

    def test_05_leading_space(self):
        # MS style: a printed number carries a leading space, so
        # adjacent numbers separate themselves [10C-4a]
        toks = self.command_output("PRINT 1+1;2+2")
        self.assertEqual(toks, ["2 4"])

    # variables --------------------------------------------------------
    def test_06_variable_reread(self):
        # regression: the reversed fmov4 copied the leftover FACC into
        # the variable, so PRINT A after another PRINT showed that
        # other value [C 2026-11-30]
        self.assertEqual(self.command_output("A=1.5"), [])
        self.assertEqual(self.command_output("PRINT 2+2"), ["4"])
        self.assertEqual(self.command_output("PRINT A"), ["1.5"])
        self.assertEqual(self.command_output("PRINT A*2"), ["3"])

    def test_07_float_assignment_arithmetic(self):
        self.assertEqual(self.command_output("X=3.75"), [])
        self.assertEqual(self.command_output("PRINT X*X"),
                         ["14.0625"])

    def test_08_vars_cleared_on_program_edit(self):
        # store_line clears the var table on any program change
        self.assertEqual(self.command_output("A=5"), [])
        self.program(["10 PRINT 99"])
        self.assertEqual(self.command_output("PRINT A"), ["0"])

    # control flow -----------------------------------------------------
    def test_09_for_next_terminates(self):
        # regression: the FOR exit test branched on a B clobbered by
        # fcmp, so the loop ran away [C 2026-11-30]
        self.program(["10 FOR I=1 TO 3", "20 PRINT I", "30 NEXT I"])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["1", "2", "3"])

    def test_10_for_step_half(self):
        self.program(["10 FOR I=1 TO 2 STEP .5",
                      "20 PRINT I", "30 NEXT I"])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["1", "1.5", "2"])

    def test_11_for_negative_step(self):
        self.program(["10 FOR I=3 TO 1 STEP -1",
                      "20 PRINT I", "30 NEXT I"])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["3", "2", "1"])

    def test_12_if_float_relops(self):
        self.assertEqual(
            self.command_output('IF 1.5<2.5 THEN PRINT "Y"'), ["Y"])
        self.assertEqual(
            self.command_output('IF 2.5<1.5 THEN PRINT "X"'), [])

    def test_13_if_chain_with_assignment(self):
        self.program(["10 X=2.5", "20 IF X*X>6 THEN PRINT \"BIG\"",
                      "30 IF X*X<7 THEN PRINT \"SMALL\""])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["BIG", "SMALL"])

    # errors -----------------------------------------------------------
    def test_14_division_by_zero(self):
        self.assertEqual(self.command_output("PRINT 1/0"),
                         ["?/0 ERROR"])
        # the REPL recovers
        self.assertEqual(self.command_output("PRINT 2+2"), ["4"])
