# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4g acceptance tests: CONT (resume after STOP).

Semantics pinned here [spec in stage-10.md 10C-4g]:
  * STOP in a program prints BREAK IN <line>, discards the rest of
    the line, and saves the next record as the resume point.
  * CONT with no stop pending is ?SN ERROR (ours; MS says Can't
    continue).  CONT after END, after a direct-mode STOP, or after
    RUN/NEW/edit (clr_vars) is likewise ?SN ERROR.
  * CONT resumes at the record after the STOP line via the run loop.
  * STOP on the last line saves link 0: CONT just returns to the
    prompt.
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


class ContCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def test_cont_without_stop_is_error(self):
        enter(self.m, "CONT")
        self.assertIn("?SN ERROR", text(self.m))

    def test_stop_then_cont_resumes_next_line(self):
        for line in ["10 PRINT \"X\";1", "20 STOP", "30 PRINT \"X\";2",
                     "RUN"]:
            enter(self.m, line)
        t = text(self.m)
        self.assertIn("X 1", t)
        self.assertIn("BREAK IN 20", t)
        self.assertNotIn("X 2", t)
        enter(self.m, "CONT")
        self.assertIn("X 2", text(self.m))

    def test_cont_after_end_is_error(self):
        for line in ["10 PRINT \"Y\";1", "20 END", "30 PRINT \"Y\";2",
                     "RUN", "CONT"]:
            enter(self.m, line)
        t = text(self.m)
        self.assertIn("Y 1", t)
        self.assertNotIn("Y 2", t)
        self.assertIn("?SN ERROR", t)

    def test_direct_stop_then_cont_is_error(self):
        enter(self.m, "STOP")
        self.assertIn("BREAK IN 0", text(self.m))
        enter(self.m, "CONT")
        self.assertIn("?SN ERROR", text(self.m))

    def test_run_kills_pending_cont(self):
        for line in ["10 STOP", "RUN", "RUN", "CONT"]:
            enter(self.m, line)
        # the second RUN re-stops (BREAK IN 10 twice), and CONT after
        # it resumes at link 0: prompt only, no error
        t = text(self.m)
        self.assertEqual(t.count("BREAK IN 10"), 2)
        self.assertNotIn("?SN ERROR", t)

    def test_stop_on_last_line_cont_is_quiet(self):
        for line in ["10 PRINT \"Z\";1", "20 STOP", "RUN", "CONT"]:
            enter(self.m, line)
        t = text(self.m)
        self.assertIn("Z 1", t)
        self.assertIn("BREAK IN 20", t)
        self.assertNotIn("?SN ERROR", t)

    def test_cont_with_argument_is_error(self):
        enter(self.m, "10 STOP")
        enter(self.m, "RUN")
        enter(self.m, "CONT 10")
        self.assertIn("?SN ERROR", text(self.m))

    def test_cont_inside_running_program(self):
        # CONT reached while a program runs resumes the saved record
        for line in ["10 PRINT \"W\";1", "20 STOP", "30 PRINT \"W\";2",
                     "40 CONT", "RUN", "CONT"]:
            enter(self.m, line)
        self.assertIn("W 2", text(self.m))


if __name__ == "__main__":
    unittest.main()
