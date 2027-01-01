# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-2 tests: program store, line editor, control flow.

The 16 KB product's language bank ($A000, entered with the monitor's
CALL A000) now stores numbered program lines as MS-shaped records,
supports LIST / NEW / RUN / GOTO / IF-THEN / FOR-NEXT with a control
stack, ':' statement chaining, and line replace/delete.  Design:
synth/basic.asm header and docs/aquarius/stage-10.md "10C-2 design
decisions".  [C 2026-11-30]

Media-free: builds the images from source, no ROM/tape files needed.

Each test boots a fresh machine so the screen never scrolls; program
lines are typed one at a time and the output of the final command is
the rows after its echo row.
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


class ProgramCase(unittest.TestCase):

    def setUp(self):
        img = build()
        self.m = AquariusMachine(img["rom"], img["chargen"],
                                 lang_rom=img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)
        text = self.m.bus.screen_text().decode("latin1")
        self.assertIn("SYNTH BASIC 0.1", text)

    # helpers -------------------------------------------------------------
    def enter(self, line, settle=200):
        """Type one line at the REPL and let it settle."""
        for ch in line:
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(settle)

    def program(self, lines, settle=200):
        for line in lines:
            self.enter(line, settle)

    def command_output(self, line, settle=400, max_rows=8):
        """Run a command; return the output rows after its echo row
        (everything up to the next fresh prompt)."""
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

    # line editor ----------------------------------------------------------
    def test_01_store_list_run(self):
        self.program(['10 PRINT "HELLO"', '20 PRINT 2+2'])
        self.assertEqual(self.command_output("LIST"),
                         ["10 PRINT \"HELLO\"", "20 PRINT 2+2"])
        self.assertEqual(self.command_output("RUN"), ["HELLO", "4"])

    def test_02_replace_line(self):
        self.program(['10 PRINT "OLD"', '10 PRINT "NEW"'])
        self.assertEqual(self.command_output("LIST"),
                         ["10 PRINT \"NEW\""])
        self.assertEqual(self.command_output("RUN"), ["NEW"])

    def test_03_delete_line(self):
        self.program(['10 PRINT 1', '20 PRINT 2', '10'])
        self.assertEqual(self.command_output("LIST"),
                         ["20 PRINT 2"])
        self.assertEqual(self.command_output("RUN"), ["2"])

    def test_04_insert_between(self):
        self.program(['10 PRINT 1', '30 PRINT 3', '20 PRINT 2'])
        self.assertEqual(self.command_output("LIST"),
                         ["10 PRINT 1", "20 PRINT 2", "30 PRINT 3"])
        self.assertEqual(self.command_output("RUN"), ["1", "2", "3"])

    def test_05_new_clears(self):
        self.program(['10 PRINT 1', '20 PRINT 2'])
        self.enter("NEW")
        self.assertEqual(self.command_output("LIST"), [])
        self.assertEqual(self.command_output("RUN"), [])

    # control flow ----------------------------------------------------------
    def test_06_goto_forward(self):
        self.program(['10 GOTO 30', '20 PRINT 7', '30 PRINT 8'])
        self.assertEqual(self.command_output("RUN"), ["8"])

    def test_07_direct_goto(self):
        self.program(['10 PRINT 7', '20 PRINT 8'])
        self.assertEqual(self.command_output("GOTO 20"), ["8"])

    def test_08_if_true_and_false(self):
        self.program(['10 IF 1>2 THEN PRINT 9',
                      '20 IF 1<2 THEN PRINT 6'])
        self.assertEqual(self.command_output("RUN"), ["6"])

    def test_09_if_then_number_loop(self):
        self.program(['10 X=1', '20 PRINT X', '30 X=X+1',
                      '40 IF X<4 THEN 20'])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["1", "2", "3"])

    def test_10_colon_chain(self):
        self.program(['10 X=5:PRINT X:PRINT X*2'])
        self.assertEqual(self.command_output("RUN"), ["5", "10"])

    def test_11_for_next(self):
        self.program(['10 FOR I=1 TO 3', '20 PRINT I', '30 NEXT'])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["1", "2", "3"])

    def test_12_for_next_step_negative(self):
        self.program(['10 FOR I=3 TO 1 STEP -1',
                      '20 PRINT I', '30 NEXT I'])
        self.assertEqual(self.command_output("RUN", settle=2000),
                         ["3", "2", "1"])

    def test_13_nested_for(self):
        self.program(['10 FOR I=1 TO 2', '20 FOR J=1 TO 2',
                      '30 PRINT I;J', '40 NEXT J', '50 NEXT I'])
        self.assertEqual(self.command_output("RUN", settle=3000),
                         # [10C-4a] numbers print MS-style with a
                         # leading space, so I;J reads "1 1" now
                         ["1 1", "1 2", "2 1", "2 2"])

    # errors ------------------------------------------------------------------
    def test_14_next_without_for(self):
        self.program(['10 PRINT 1', '20 NEXT'])
        out = self.command_output("RUN")
        self.assertIn("?NF ERROR IN 20", out)  # [C 2026-12-12] errors name the line

    def test_15_goto_missing_target(self):
        self.program(['10 GOTO 50'])
        out = self.command_output("RUN")
        self.assertIn("?UL ERROR IN 10", out)  # [C 2026-12-12] errors name the line
        # the program is kept: LIST still works after the error
        self.assertEqual(self.command_output("LIST"), ["10 GOTO 50"])

    def test_16_error_recovery_in_run(self):
        self.program(['10 PRINT 1+', '20 PRINT 2'])
        out = self.command_output("RUN")
        self.assertIn("?SN ERROR IN 10", out)  # [C 2026-12-12] errors name the line
        # next command still works
        self.assertEqual(self.command_output("PRINT 7"), ["7"])

    # dispatch ------------------------------------------------------------------
    def test_17_keyword_letters_assign(self):
        # every new keyword lead letter still allows variables
        self.assertEqual(self.command_output('N=3:PRINT N'), ["3"])
        self.assertEqual(self.command_output('L=4:PRINT L'), ["4"])
        self.assertEqual(self.command_output('R=5:PRINT R'), ["5"])
        self.assertEqual(self.command_output('G=6:PRINT G'), ["6"])
        self.assertEqual(self.command_output('I=7:PRINT I'), ["7"])
        self.assertEqual(self.command_output('F=8:PRINT F'), ["8"])

    def test_18_relops(self):
        self.program(['10 IF 2<=2 THEN PRINT 11',
                      '20 IF 3>=4 THEN PRINT 22',
                      '30 IF 3<>3 THEN PRINT 33',
                      '40 IF 1=1 THEN PRINT 44'])
        self.assertEqual(self.command_output("RUN"), ["11", "44"])


if __name__ == "__main__":
    unittest.main()
