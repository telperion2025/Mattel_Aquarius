# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-1 tests: the language-bank expression REPL.

The 16 KB product's language bank ($A000, entered with the monitor's
CALL A000) is an interactive expression evaluator with PRINT, LET
and BYE, 26 variables and error recovery.  [C 2026-11-30]
[10C-4a] Arithmetic is MBF float; the old 16-bit integer
wrap/truncation pins below were re-pinned to the float semantics
(7/2 = 3.5, 300*300 = 90000, no mod-2^16 wrap, numbers print with a
leading space).  Grammar and design: synth/basic.asm header and
docs/aquarius/stage-10.md "10C-1"/"10C-4a findings".

Media-free: builds the images from source, no ROM/tape files needed.

Each test boots a fresh machine so the screen never scrolls and the
rows a line produces are exactly the new rows on screen.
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


class ReplCase(unittest.TestCase):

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
        self.assertIn("] ", text)

    # helpers -------------------------------------------------------------
    def run_line(self, line):
        """Type one REPL line; return (before_rows, after_text)."""
        before = rows_of(self.m.bus.screen_text().decode("latin1"))
        for ch in line:
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(200)
        after = self.m.bus.screen_text().decode("latin1")
        return before, after

    def output_tokens(self, line):
        """Tokens of the line's OUTPUT.  No scroll, so the echoed
        command is the last row containing the typed text and the
        output follows immediately after it."""
        _, after = self.run_line(line)
        rows = rows_of(after)
        flat = line.replace(" ", "")
        idx = max(i for i, r in enumerate(rows)
                  if flat in r.replace(" ", ""))
        toks = []
        for r in rows[idx + 1:idx + 3]:
            r = r.rstrip()
            if r.endswith("]"):                # prompt printed in line
                r = r[:-1]
            toks.extend(r.split())
        return toks

    def assertPrints(self, line, expected):
        toks = self.output_tokens(line)
        self.assertIn(expected, toks,
                      "%r did not print %r (got %r)" % (line, expected, toks))

    def assertAssigns(self, line):
        bad = [r for r in self.output_tokens(line) if "?SN ERROR" in r]
        self.assertEqual([], bad, "assignment %r errored" % line)

    # tests ---------------------------------------------------------------
    def test_01_arithmetic_precedence(self):
        self.assertPrints("PRINT 2+2", "4")
        self.assertPrints("PRINT 2+3*4", "14")
        self.assertPrints("PRINT (2+3)*4", "20")
        self.assertPrints("PRINT 10-3-2", "5")

    def test_02_signed_arithmetic(self):
        self.assertPrints("PRINT -5", "-5")
        self.assertPrints("PRINT 7/2", "3.5")      # [10C-4a] float divide
        self.assertPrints("PRINT -7/2", "-3.5")
        self.assertPrints("PRINT -100/7", "-14.2857")

    def test_03_multiplication(self):
        # [10C-4a] float multiply: no mod-2^16 wrap
        self.assertPrints("PRINT 300*300", "90000")
        self.assertPrints("PRINT 123*45", "5535")

    def test_04_literals(self):
        self.assertPrints("PRINT 32000+767", "32767")
        # [10C-4a] float values: past-32767 literals and sums are legal
        self.assertPrints("PRINT 32000+768", "32768")
        self.assertPrints("PRINT 32768", "32768")
        self.assertPrints("PRINT 2+2", "4")              # still healthy

    def test_05_let_and_variables(self):
        self.assertAssigns("LET X=7")
        self.assertPrints("PRINT X", "7")
        self.assertAssigns("X=2+2")
        self.assertPrints("PRINT X", "4")
        self.assertPrints("PRINT X*3", "12")

    def test_06_keyword_vs_variable_dispatch(self):
        # a line starting with a keyword prefix that is really an
        # assignment must assign, not error
        self.assertAssigns("P=1")
        self.assertPrints("PRINT P", "1")
        self.assertAssigns("B=5")
        self.assertPrints("PRINT B", "5")
        # PRIT is neither keyword nor valid assignment
        self.assertPrints("PRIT 1", "?SN")

    def test_07_strings_and_separators(self):
        self.assertPrints('PRINT "HI"', "HI")
        # [10C-4a] numbers print with a leading space (MS style), so
        # adjacent numbers are separated by it; strings are verbatim
        toks = self.output_tokens("PRINT 1+1;2+2")
        self.assertEqual(["2", "4"], toks)
        self.assertPrints('PRINT "A";"B"', "AB")    # trailing separator

    def test_08_error_recovery(self):
        self.assertPrints("X=1/0", "?/0")
        self.assertPrints("PRINT 2+2", "4")          # REPL accepts next line
        self.assertPrints("PRINT (2+3", "?SN")   # unbalanced paren
        self.assertPrints("PRINT 2+2", "4")

    def test_09_bye_returns_to_monitor(self):
        before = self.m.bus.screen_text().decode("latin1")
        for ch in "BYE":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)
        after = self.m.bus.screen_text().decode("latin1")
        self.assertIn("BYE", after)
        # back at the monitor prompt
        self.assertIn("> ", after)


if __name__ == "__main__":
    unittest.main()
