# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10C-4e5 acceptance tests: numeric 2-D arrays.

Semantics pinned here [spec in stage-10.md 10C-4e5]:
  * DIM A(m,n) creates (m+1)*(n+1) elements; element (i,j) sits at
    base + 4*(i*(n+1)+j), indices 0..m and 0..n.  Bounds are full
    expressions; a negative bound is ?SN ERROR; a bound > 255 is ?OM
    (beyond any pool).
  * Elements are ZEROED at DIM (as in 10C-4e4).
  * A(i,j) works as rvalue and assignment target anywhere a scalar
    does.  j >= cols, i >= rows (via linear >= count), a 2-D array
    referenced with one index, a 1-D array referenced with two, a
    negative index, or an undimensioned letter are all ?SN ERROR.
  * Re-DIM of a live letter is ?SN ERROR; clr_vars kills descriptors.
  * String arrays stay deferred: DIM A$(...) is ?SN ERROR.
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


class Array2DCase(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)

    def test_dim2d_zeroes_elements(self):
        enter(self.m, "DIM A(2,3)")
        enter(self.m, "PRINT A(1,1)")
        self.assertIn(" 0", text(self.m))

    def test_dim2d_assign_and_read(self):
        enter(self.m, "DIM A(2,3)")
        enter(self.m, "A(2,3)=7")
        enter(self.m, "PRINT A(2,3)")
        self.assertIn(" 7", text(self.m))

    def test_dim2d_expression_bounds(self):
        enter(self.m, "DIM A(1+1,2*2)")       # rows 3, cols 5
        enter(self.m, "A(2,4)=3")
        enter(self.m, "PRINT A(2,4)")
        self.assertIn(" 3", text(self.m))

    def test_dim2d_row_major_mapping(self):
        # A(0,cols-1) and A(1,0) are adjacent elements: setting one
        # must not disturb the other
        enter(self.m, "DIM A(2,3)")
        enter(self.m, "A(0,3)=5")
        enter(self.m, "A(1,0)=9")
        enter(self.m, "PRINT A(0,3);A(1,0)")
        self.assertIn(" 5 9", text(self.m))

    def test_dim2d_element_in_expression(self):
        enter(self.m, "DIM A(2,2)")
        enter(self.m, "A(1,2)=3")
        enter(self.m, "PRINT A(1,2)*2+A(0,0)")
        self.assertIn(" 6", text(self.m))

    def test_dim2d_row_out_of_range(self):
        enter(self.m, "DIM A(2,3)")           # rows = 3
        enter(self.m, "PRINT A(3,0)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_dim2d_col_out_of_range(self):
        enter(self.m, "DIM A(2,3)")           # cols = 4
        enter(self.m, "A(0,4)=1")
        self.assertIn("?BS ERROR", text(self.m))

    def test_dim2d_negative_index(self):
        enter(self.m, "DIM A(2,3)")
        enter(self.m, "PRINT A(-1,0)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_dim2d_negative_bound(self):
        enter(self.m, "DIM A(-1,2)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_2d_referenced_with_one_index(self):
        enter(self.m, "DIM A(2,3)")
        enter(self.m, "PRINT A(1)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_1d_referenced_with_two_indices(self):
        enter(self.m, "DIM B(3)")
        enter(self.m, "PRINT B(1,1)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_undimensioned_2d(self):
        enter(self.m, "PRINT C(1,1)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_redim_is_error(self):
        enter(self.m, "DIM A(2,3)")
        enter(self.m, "DIM A(1,1)")
        self.assertIn("?SN ERROR", text(self.m))

    def test_string_array_2d(self):
        # [C 2026-12-12] string arrays are supported now
        enter(self.m, "DIM A$(2,3)")
        enter(self.m, "A$(2,3)=\"Q\"")
        enter(self.m, "PRINT A$(2,3)")
        self.assertNotIn("?SN ERROR", text(self.m))
        self.assertIn("\nQ\n", text(self.m))

    def test_run_mode_2d(self):
        for line in ["10 DIM A(3,3)", "20 FOR I=0 TO 3",
                     "30 FOR J=0 TO 3", "40 A(I,J)=I*10+J",
                     "50 NEXT J", "60 NEXT I", "70 PRINT A(2,3);A(3,0)",
                     "RUN"]:
            enter(self.m, line)
        self.assertIn(" 23 30", text(self.m))

    def test_1d_still_works(self):
        enter(self.m, "DIM B(4)")
        enter(self.m, "B(3)=11")
        enter(self.m, "PRINT B(3)")
        self.assertIn(" 11", text(self.m))


if __name__ == "__main__":
    unittest.main()
