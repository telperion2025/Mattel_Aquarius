# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4d acceptance tests: INPUT, READ/DATA/RESTORE, plus the
factoring pass (parse_var, curch, fsto, gt_target, gt_line) that paid
for them.

Semantics pinned here [C 2026-12-01]:
  * INPUT var[,var...]: RUN mode only (direct mode is ?SN ERROR, because
    LBUF holds the direct statement); each target prints "? " and
    reads one line via the bank rdline into LBUF, evaluates it as a
    full expression and stores it.  A parse failure is a ?SN ERROR
    abort (no MS "?Redo" retry).  A bare letter is a valid variable
    reference (0), not an error.
  * DATA is inert at execution; READ pulls the next item (number
    literal) from the stored ASCII text, DATPTR walks forward across
    items and statements; exhausted program = ?SN ERROR (documented
    stand-in for MS "Out of data").
  * RESTORE, RUN, NEW, CLEAR reset DATPTR to 0 (uninitialized scan);
    within one RUN the cursor keeps its position.
  * The scan is raw ASCII: a quoted string containing "DATA" is a
    false match (Tier 1 limitation, documented in stage-10.md).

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


class DataCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def enter(self, line, settle=200):
        enter(self.m, line, settle)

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

    # READ / DATA --------------------------------------------------------
    def test_01_read_single(self):
        self.program(["10 DATA 42", "20 READ X", "30 PRINT X"])
        self.assertEqual(self.command_output("RUN"), ["42"])

    def test_02_read_comma_list(self):
        self.program(["10 DATA 1,2,3",
                      "20 READ X,Y,Z", "30 PRINT X+Y+Z"])
        self.assertEqual(self.command_output("RUN"), ["6"])

    def test_03_read_two_data_statements(self):
        self.program(["10 DATA 5", "20 DATA 7",
                      "30 READ X,Y", "40 PRINT X*Y"])
        self.assertEqual(self.command_output("RUN"), ["35"])

    def test_04_read_float_items(self):
        self.program(["10 DATA 1.5,0.25",
                      "20 READ X,Y", "30 PRINT X+Y"])
        self.assertEqual(self.command_output("RUN"), ["1.75"])

    def test_05_read_spaced_items(self):
        self.program(["10 DATA  4 , 6", "20 READ X,Y",
                      "30 PRINT X+Y"])
        self.assertEqual(self.command_output("RUN"), ["10"])

    def test_06_restore(self):
        self.program(["10 DATA 9", "20 READ X",
                      "30 RESTORE", "40 READ Y",
                      "50 PRINT X;Y"])
        self.assertEqual(self.command_output("RUN"), ["9 9"])

    def test_07_read_runs_are_independent(self):
        self.program(["10 DATA 8", "20 READ X",
                      "30 READ Y"])
        self.assertEqual(self.command_output("RUN"), ["?OD ERROR IN 30"])  # [C 2026-12-12] errors name the line

    def test_08_run_resets_datptr(self):
        # within one RUN the cursor stays put (test_07); a fresh RUN
        # resets it, so the same DATA reads again
        self.program(["10 DATA 3", "20 READ X", "30 PRINT X"])
        self.assertEqual(self.command_output("RUN"), ["3"])
        self.assertEqual(self.command_output("RUN"), ["3"])

    def test_09_no_data(self):
        self.program(["10 PRINT 1", "20 READ X"])
        self.assertEqual(self.command_output("RUN"), ["1", "?OD ERROR IN 20"])  # [C 2026-12-12] errors name the line

    def test_10_data_line_inert(self):
        self.program(["10 DATA 1,2,3", "20 PRINT 7"])
        self.assertEqual(self.command_output("RUN"), ["7"])

    def test_11_read_expressions_error(self):
        # DATA items are literals; an expression item is ?SN ERROR
        self.program(["10 DATA X", "20 READ A"])
        self.assertEqual(self.command_output("RUN"), ["?SN ERROR IN 20"])  # [C 2026-12-12] errors name the line

    # INPUT --------------------------------------------------------------
    def test_12_input_single(self):
        self.program(["10 INPUT X", "20 PRINT X*2"])
        self.enter("RUN", 400)
        self.enter("21", 400)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        self.assertTrue(any("42" in r for r in rows))
        self.assertTrue(any(r.strip().endswith("?") or "? " in r
                            for r in rows))

    def test_13_input_expression(self):
        self.program(["10 INPUT X", "20 PRINT X"])
        self.enter("RUN", 400)
        self.enter("3+4", 400)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        self.assertTrue(any("7" in r for r in rows))

    def test_14_input_two_vars(self):
        self.program(["10 INPUT X,Y", "20 PRINT X+Y"])
        self.enter("RUN", 400)
        self.enter("4", 400)
        self.enter("5", 400)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        self.assertTrue(any("9" in r for r in rows))

    def test_15_input_direct_mode(self):
        self.assertEqual(self.command_output("INPUT X"), ["?SN ERROR"])

    def test_16_input_parse_error(self):
        # a bare letter is a valid variable ref (0); "+" is not a
        # parseable expression: ?SN ERROR abort
        self.program(["10 INPUT X", "20 PRINT X"])
        self.enter("RUN", 400)
        self.enter("+", 400)
        rows = rows_of(self.m.bus.screen_text().decode("latin1"))
        self.assertTrue(any("?SN ERROR" in r for r in rows))


if __name__ == "__main__":
    unittest.main()
