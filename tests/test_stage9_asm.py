# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 9 tests: the from-scratch Z80 assembler (synth/asm.py).

House conventions: stdlib-only, deterministic builds, spec before code
(docs/aquarius/stage-9.md, 2026-11-29 [S]/[C]).
"""
import unittest

from synth.asm import Assembler


def assemble(src):
    asm = Assembler(src)
    code = asm.assemble()
    asm.code = code
    return asm


class TestEncodings(unittest.TestCase):

    def check(self, src, expected):
        asm = assemble("    org $0400\n" + src)
        got = asm.code[0x400:0x400 + len(expected)]
        self.assertEqual(got, bytes(expected))

    def test_nop(self):
        self.check("nop\n", [0x00])

    def test_ld_a_n(self):
        self.check("ld a,$5a\n", [0x3e, 0x5a])

    def test_ld_r_r(self):
        self.check("ld a,b\n", [0x78])
        self.check("ld (hl),c\n", [0x71])
        # a is register index 7, not 0
        self.check("ld b,a\n", [0x47])

    def test_ld_hl_nn(self):
        self.check("ld hl,$3890\n", [0x21, 0x90, 0x38])

    def test_ld_hl_ref_nn(self):
        self.check("ld hl,($3880)\n", [0x2a, 0x80, 0x38])

    def test_alu_immediate_char(self):
        self.check("cp 'C'\n", [0xfe, 0x43])
        self.check("cp ' '\n", [0xfe, 0x20])
        self.check("cp ','\n", [0xfe, 0x2c])
        self.check("cp ';'\n", [0xfe, 0x3b])

    def test_jr_forward(self):
        # jr over one byte
        self.check("jr nc,skip\n    nop\nskip:\n    nop\n",
                   [0x30, 0x01, 0x00, 0x00])

    def test_djnz_backward(self):
        asm = assemble("    org $0400\nloop:\n    djnz loop\n")
        self.assertEqual(asm.code[0x400:0x402], b"\x10\xfe")

    def test_call_and_ret(self):
        self.check("call $041b\n", [0xcd, 0x1b, 0x04])
        self.check("ret\n", [0xc9])

    def test_push_pop(self):
        self.check("push bc\n", [0xc5])
        self.check("pop bc\n", [0xc1])

    def test_cb_group(self):
        self.check("rlca\n", [0x07])
        self.check("sla e\n", [0xcb, 0x23])

    def test_out_in(self):
        self.check("out ($fc),a\n", [0xd3, 0xfc])
        self.check("in a,($fc)\n", [0xdb, 0xfc])

    def test_equ_and_forward_ref(self):
        asm = assemble(
            "    org $0400\n"
            "VAL EQU $22\n"
            "    ld a,VAL\n"
            "    jr fwd\n"
            "    nop\n"
            "fwd:\n"
            "    cp VAL\n")
        self.assertEqual(asm.code[0x400:0x402], b"\x3e\x22")


class TestDeterminism(unittest.TestCase):

    def test_rom_assembles_identically_twice(self):
        import synth.build as b
        with open(b.ASM_PATH) as f:
            src = f.read()
        a1, a2 = Assembler(src), Assembler(src)
        self.assertEqual(a1.assemble(), a2.assemble())


if __name__ == "__main__":
    unittest.main()
