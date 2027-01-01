# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4e4 acceptance tests: numeric 1-D arrays.

Semantics pinned here [C 2026-12-04, spec in stage-10.md 4e4]:
  * DIM A(n) creates n+1 elements, indices 0..n; n < 0 is
    ?SN ERROR; pool overflow is ?OM.
  * Elements are ZEROED at DIM (ours: deterministic; MS leaves
    garbage).
  * A(i) works anywhere a scalar does: expressions, PRINT,
    assignment targets.  i is a full expression.
  * Index < 0, index > n, or an undimensioned letter is
    ?SN ERROR (our stand-in for MS bad subscript).
  * Re-DIM of a live letter is ?SN ERROR; clr_vars (RUN, NEW,
    program-text change) kills arrays with the descriptors.
  * [C 2026-12-12] superseded: string arrays are supported (10C-6).
  * (was) String arrays are deferred: A$(...) and DIM A$(n) are
    ?SN ERROR this pass.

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


class ArrayCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    # creation and element access

    def test_dim_zeroes_elements(self):
        enter(self.m, "DIM A(3)")
        enter(self.m, "PRINT A(2)")
        self.assertIn(" 0", text(self.m))

    def test_dim_assign_and_read(self):
        enter(self.m, "DIM A(4)")
        enter(self.m, "A(2)=7")
        enter(self.m, "PRINT A(2)")
        self.assertIn(" 7", text(self.m))

    def test_dim_top_index_valid(self):
        enter(self.m, "DIM A(5)")
        enter(self.m, "A(5)=9")
        enter(self.m, "PRINT A(5)")
        self.assertIn(" 9", text(self.m))

    def test_dim_expression_size(self):
        enter(self.m, "DIM A(2+1)")
        enter(self.m, "A(3)=5")
        enter(self.m, "PRINT A(3)")
        self.assertIn(" 5", text(self.m))

    def test_index_expression(self):
        enter(self.m, "DIM A(4)")
        enter(self.m, "A(1+2)=8")
        enter(self.m, "PRINT A(3)")
        self.assertIn(" 8", text(self.m))

    def test_index_variable(self):
        enter(self.m, "DIM A(4)")
        enter(self.m, "I=2")
        enter(self.m, "A(I)=6")
        enter(self.m, "PRINT A(I)")
        self.assertIn(" 6", text(self.m))

    def test_element_in_expression(self):
        enter(self.m, "DIM A(4)")
        enter(self.m, "A(2)=3")
        enter(self.m, "PRINT A(2)*2+A(0)")
        self.assertIn(" 6", text(self.m))

    # run mode

    def test_run_program_fills_array(self):
        for line in ["10 DIM A(4)", "20 FOR I=0 TO 4", "30 A(I)=I*I",
                     "40 NEXT I", "50 PRINT A(2);A(4)", "RUN"]:
            enter(self.m, line)
        self.assertIn(" 4 16", text(self.m))

    def test_run_rerun_works(self):
        # clr_vars kills the descriptors on RUN, so the program's
        # own DIM re-dimensions cleanly on every run
        for line in ["10 DIM A(2)", "20 A(1)=8", "30 PRINT A(1)", "RUN",
                     "RUN"]:
            enter(self.m, line)
        self.assertIn(" 8", text(self.m))

    def test_run_clears_direct_arrays(self):
        # a direct DIM dies when RUN clears the variables
        # [C 2026-12-12] proven via auto-DIM: after RUN, A is
        # undimensioned again, so A(5) re-dims to (10) and A(5) reads 0
        # where the DIM A(3) would have rejected index 5
        enter(self.m, "DIM A(3)")
        for line in ["10 PRINT 1", "RUN", "PRINT A(5)"]:
            enter(self.m, line)
        self.assertNotIn("?SN ERROR", text(self.m))
        self.assertTrue(text(self.m).endswith("PRINT A(5)\n 0\n]"))

    # errors

    def test_index_out_of_range(self):
        enter(self.m, "DIM A(5)")
        enter(self.m, "PRINT A(9)")
        self.assertIn("?BS ERROR", text(self.m))

    def test_index_negative(self):
        enter(self.m, "DIM A(5)")
        enter(self.m, "PRINT A(-1)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_undimensioned_reference(self):
        # [C 2026-12-12] MS auto-DIM: first use dimensions B(10)
        enter(self.m, "PRINT B(1)")
        self.assertIn(" 0", text(self.m))
        enter(self.m, "PRINT B(11)")
        self.assertIn("?BS ERROR", text(self.m))

    def test_dim_negative_size(self):
        enter(self.m, "DIM C(-1)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_redim_is_syntax(self):
        enter(self.m, "DIM A(5)")
        enter(self.m, "DIM A(2)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_dim_pool_overflow_is_om(self):
        enter(self.m, "DIM D(500)")
        self.assertIn("?OM", text(self.m))

    # string arrays [C 2026-12-12: no longer deferred]

    def test_dim_string_array(self):
        enter(self.m, "DIM A$(2)")
        enter(self.m, "A$(1)=\"HI\"")
        enter(self.m, "PRINT A$(1)")
        self.assertNotIn("?SN ERROR", text(self.m))
        self.assertIn("\nHI\n", text(self.m))

    def test_string_array_separate_from_numeric(self):
        enter(self.m, "DIM A(2)")
        enter(self.m, "A(1)=5")
        enter(self.m, "PRINT A$(1);A(1)")
        self.assertIn("\n 5", text(self.m))


if __name__ == "__main__":
    unittest.main()
