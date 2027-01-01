# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Z80 core regression tests (ROM-independent).

Each test pins a real-silicon behaviour that was wrong in this core
(originally found via golden-core lockstep diffing and ROM tracing; see
the shared-core notes in `docs/aquarius/design-spec.md`):

 1. CP: X/Y flags come from the operand, not the subtraction result.
 2. ADD HL,rp: N flag is cleared (not preserved).
 3. CCF: carry is COMPLEMENTED, not preserved.
 4. JP/CALL cc for PO/PE/P/M (opcodes 0xE2/0xEA/0xF2/0xFA and
    0xE4/0xEC/0xF4/0xFC) exist and test PV/S correctly.
 5. LD r,(IX/IY+d) and LD (IX/IY+d),r use the REAL H/L as the other
    operand; only pure reg-reg moves remap H/L to IXH/IxL.
 6. ED 47/4F/57/5F are LD I,A / LD R,A / LD A,I / LD A,R; the IM
    opcode slots are 46/4E/66/6E=IM0, 56/76=IM1, 5E/7E=IM2; ED 67/6F
    are RRD/RLD.
 7. INC/DEC (IX/IY+d) resolve the displacement once.
 8. INI/IND/OUTI/OUTD are 16 T (21 T repeating), not 12 T.
 9. Exhaustive CP/BIT/DAA flag conformance across all operands, values
    and input-flag combinations.
"""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from z80.core import Z80


class FlatBus:
    """Minimal flat bus: 8K read-only ROM at $0000, RAM above, 16-bit space."""

    def __init__(self, rom: bytes) -> None:
        self.rom = bytes(rom)
        self.ram = bytearray(0x10000)

    def read(self, addr: int) -> int:
        addr &= 0xFFFF
        return self.rom[addr] if addr < len(self.rom) else self.ram[addr]

    def write(self, addr: int, value: int) -> None:
        addr &= 0xFFFF
        self.ram[addr] = value & 0xFF

    def port_in(self, port: int) -> int:
        return 0xFF

    def port_out(self, port: int, value: int) -> None:
        pass

F_C, F_N, F_PV, F_H, F_Z, F_S = 0x01, 0x02, 0x04, 0x10, 0x40, 0x80
F3, F5 = 0x08, 0x20          # undocumented X/Y flag positions


def make_cpu(prog, ram=None):
    rom = bytearray(0x2000)
    for i, b in enumerate(prog):
        rom[i] = b
    bus = FlatBus(bytes(rom))
    for a, v in (ram or {}).items():
        bus.write(a, v)
    cpu = Z80()
    cpu.bus = bus
    return cpu, bus


class TestCPFlagsXY(unittest.TestCase):
    """CP takes the undocumented Y/X bits from the operand, not the result."""

    def test_cp_xy_from_operand(self):
        # A=0x00, B=0x08: the result 0xF8 has Y and X set, but the
        # operand has only X (bit 3).  Real silicon follows the operand.
        cpu, _ = make_cpu([0x3E, 0x00,      # LD A,0
                           0x06, 0x08,      # LD B,0x08
                           0xB8,            # CP B
                           0x76])
        for _ in range(10):
            cpu.step()
        self.assertEqual(cpu.f & F5, 0, "F5 must come from operand 0x08")
        self.assertEqual(cpu.f & F3, F3)
        self.assertEqual(cpu.f & F_C, F_C)     # borrow

    def test_cp_xy_set_from_operand_despite_zero_result(self):
        # A=0x28, B=0x28: result 0, operand has both Y and X.
        cpu, _ = make_cpu([0x3E, 0x28, 0x06, 0x28, 0xB8, 0x76])
        for _ in range(10):
            cpu.step()
        self.assertEqual(cpu.f & (F3 | F5), F3 | F5)

    def test_cp_xy_clear_with_zero_operand(self):
        # A=0x28, B=0x00: result has both bits, operand has none.
        cpu, _ = make_cpu([0x3E, 0x28, 0x06, 0x00, 0xB8, 0x76])
        for _ in range(10):
            cpu.step()
        self.assertEqual(cpu.f & (F3 | F5), 0)


class TestAddHlRpN(unittest.TestCase):
    def test_add_hl_clears_n(self):
        # ADD HL,BC must clear N; SCF sets N=0 already, so set N first
        # via ADD A with... simplest: LD A; ADD A (sets N=0)... use
        # SUB to set N=1 then ADD HL,BC must clear it.
        cpu, _ = make_cpu([0x3E, 0x01,      # LD A,1
                           0x97,            # SUB A -> N=1
                           0x01, 0x34, 0x12,  # LD BC,0x1234
                           0x21, 0x00, 0x00,  # LD HL,0
                           0x09,            # ADD HL,BC
                           0x76])
        for _ in range(12):
            cpu.step()
        self.assertEqual(cpu.f & F_N, 0, "ADD HL,rp must clear N")
        self.assertEqual((cpu.h << 8) | cpu.l, 0x1234)


class TestCCF(unittest.TestCase):
    def test_ccf_complements(self):
        # CCF with C=0 -> C=1
        cpu, _ = make_cpu([0x3F, 0x76])
        cpu.f = 0x00                     # C=0
        cpu.step(); cpu.step()
        self.assertEqual(cpu.f & F_C, F_C, "CCF must set carry when clear")
        cpu2, _ = make_cpu([0x3F, 0x76])
        cpu2.f = F_C                     # C=1
        cpu2.step(); cpu2.step()
        self.assertEqual(cpu2.f & F_C, 0, "CCF must clear carry when set")
        self.assertEqual(cpu2.f & F_H, F_H, "H gets old carry")


class TestJpCallConditions(unittest.TestCase):
    def test_jp_po_pe_p_m(self):
        # JP PO,nn (0xE2) jumps when PV clear
        cpu, _ = make_cpu([0xE2, 0x08, 0x00, 0x00, 0x00, 0x00,
                           0x00, 0x00, 0x76])
        cpu.f = 0x00                     # PV clear
        cpu.step()                     # JP PO,0x0008 (taken)
        self.assertEqual(cpu.pc, 0x08)
        # JP PE,nn (0xEA) jumps when PV set
        cpu2, _ = make_cpu([0xEA, 0x08, 0x00, 0x00, 0x00, 0x00,
                            0x00, 0x00, 0x76])
        cpu2.f = F_PV
        cpu2.step()
        self.assertEqual(cpu2.pc, 0x08)
        # JP P (0xF2) jumps when S clear; JP M (0xFA) when S set
        cpu3, _ = make_cpu([0xF2, 0x08, 0x00, 0x00, 0x00, 0x00,
                            0x00, 0x00, 0x76])
        cpu3.f = 0x00
        cpu3.step()
        self.assertEqual(cpu3.pc, 0x08)
        cpu4, _ = make_cpu([0xFA, 0x08, 0x00, 0x00, 0x00, 0x00,
                            0x00, 0x00, 0x76])
        cpu4.f = F_S
        cpu4.step()
        self.assertEqual(cpu4.pc, 0x08)

    def test_call_conditionals(self):
        # CALL PO,nn pushes and jumps; CALL PE,nn falls through
        cpu, _ = make_cpu([0xE4, 0x08, 0x00, 0x00, 0x76])
        cpu.f = 0x00
        cpu.sp = 0x3000                 # stack in user RAM
        cpu.step()                     # CALL PO,0x0008 (taken)
        self.assertEqual(cpu.pc, 0x08)
        self.assertEqual(cpu.sp, 0x2FFE)
        self.assertEqual(cpu.bus.read(0x2FFE), 0x03)   # return addr
        cpu2, _ = make_cpu([0xEC, 0x08, 0x00, 0x00, 0x76])
        cpu2.f = 0x00                     # PE not taken
        cpu2.sp = 0x3000
        cpu2.step()
        self.assertEqual(cpu2.pc, 0x03)  # falls through (HALT at 3)
        self.assertEqual(cpu2.sp, 0x3000)


class TestIndexedLdRealRegisters(unittest.TestCase):
    """DD/FD 0x40-0x7F: the non-(HL) operand is the REAL register."""

    def test_ld_l_from_iy(self):
        # FD 6E 00: LD L,(IY+0) loads the real L
        cpu, bus = make_cpu([0xFD, 0x21, 0x02, 0x23,   # LD IY,0x2302
                             0xFD, 0x6E, 0x00,         # LD L,(IY+0)
                             0x76], {0x2302: 0x54})
        for _ in range(10):
            cpu.step()
        self.assertEqual(cpu.l, 0x54)
        self.assertEqual(cpu.iy, 0x2302, "IY must be untouched")

    def test_ld_h_from_ix(self):
        cpu, bus = make_cpu([0xDD, 0x21, 0x02, 0x23,
                             0xDD, 0x66, 0x00, 0x76], {0x2302: 0x41})
        for _ in range(10):
            cpu.step()
        self.assertEqual(cpu.h, 0x41)
        self.assertEqual(cpu.ix, 0x2302)

    def test_ld_mem_from_real_h_l(self):
        # FD 74 02: LD (IY+2),H writes the REAL H, not IYH
        cpu, bus = make_cpu([0xFD, 0x21, 0x02, 0x23,   # LD IY,0x2302
                             0x26, 0x77,               # LD H,0x77
                             0xFD, 0x74, 0x02,         # LD (IY+2),H
                             0x76])
        for _ in range(12):
            cpu.step()
        self.assertEqual(bus.read(0x2304), 0x77)
        self.assertEqual(cpu.iy, 0x2302)
        # and LD (IY+3),L writes the real L (0x00 here)
        cpu2, bus2 = make_cpu([0xFD, 0x21, 0x02, 0x23,
                              0x2E, 0x55,               # LD L,0x55
                              0xFD, 0x75, 0x03, 0x76])
        for _ in range(12):
            cpu2.step()
        self.assertEqual(bus2.read(0x2305), 0x55)

    def test_reg_reg_still_remapped(self):
        # pure reg-reg under FD: LD H,L -> LD IYH,IYL (undocumented)
        cpu, _ = make_cpu([0xFD, 0x21, 0x12, 0x34,   # LD IY,0x3412
                           0xFD, 0x65,               # LD IYH,IYL
                           0x76])
        for _ in range(8):
            cpu.step()
        self.assertEqual(cpu.iy, 0x1212, "IYH := IYL remap must hold")

    def test_ixh_ixl_access(self):
        # LD IXH,n (DD 26) and reading it back via LD B,IXH (DD 44)
        cpu, _ = make_cpu([0xDD, 0x21, 0x00, 0x00,
                           0xDD, 0x26, 0x5A,         # LD IXH,0x5A
                           0xDD, 0x44,               # LD B,IXH
                           0x76])
        for _ in range(12):
            cpu.step()
        self.assertEqual(cpu.b, 0x5A)
        self.assertEqual((cpu.ix >> 8) & 0xFF, 0x5A)


class TestIndexedImmediateStore(unittest.TestCase):
    """DD/FD 36 d n must fetch the displacement before the immediate."""

    def _run(self, prefix, ix_reg):
        from z80.core import Bus, Z80
        bus = Bus()
        bus.ram[0:4] = bytes([prefix, 0x36, 0x02, 0x55])
        cpu = Z80(bus)
        cpu.pc = 0
        if ix_reg == "ix":
            cpu.ix = 0x8000
        else:
            cpu.iy = 0x8000
        cpu.step()
        return bus

    def test_ld_ix_d_n(self):
        bus = self._run(0xDD, "ix")
        self.assertEqual(bus.ram[0x8002], 0x55)
        self.assertEqual(bus.ram[0x8055], 0x00)

    def test_ld_iy_d_n(self):
        bus = self._run(0xFD, "iy")
        self.assertEqual(bus.ram[0x8002], 0x55)
        self.assertEqual(bus.ram[0x8055], 0x00)


class TestRetConditions(unittest.TestCase):
    """RET PO/PE/P/M (0xE0/0xE8/0xF0/0xF8) were missing from the opcode table
    (found 2026-11-29: the Aquarius S1 BASIC ROM raised KeyError on 0xE8)."""

    def _ret_case(self, opcode, f, expect_taken):
        prog = [0x3E, f,        # LD A,f  (sets F via LD? no -- use explicit)
                0x76]
        # Set flags directly: LD A,n then OR/AND to establish flags is messy;
        # simplest: SCF/CCF combos won't cover PV/S.  Use LD A,n + CP n-style.
        # Direct approach: LD HL,nn (no flag effect) then poke F via a
        # known flag-setting op is overkill; instead set f on the CPU directly.
        cpu = Z80()
        cpu.bus = FlatBus(b"")  # empty "ROM": all RAM, so writes stick
        cpu.f = f
        # Stack: push a return address, then RET cc; if taken, pc = retaddr.
        cpu.sp = 0x100
        cpu.bus.write(0x100, 0x34)
        cpu.bus.write(0x101, 0x12)
        cpu.pc = 0x0000
        cpu.bus.write(0x0000, opcode)
        cpu.bus.write(0x0001, 0x76)  # HALT after a not-taken RET
        cpu.step()                   # executes RET cc from address 0
        if expect_taken:
            self.assertEqual(cpu.pc, 0x1234)
        else:
            self.assertEqual(cpu.pc, 0x0001)

    def test_ret_po_pe_p_m(self):
        F_PV, F_S = 0x04, 0x80
        cases = [
            (0xE0, 0x00, True),    # RET PO, parity even? PO = parity odd/no overflow
            (0xE0, F_PV, False),
            (0xE8, F_PV, True),    # RET PE
            (0xE8, 0x00, False),
            (0xF0, 0x00, True),    # RET P (positive)
            (0xF0, F_S, False),
            (0xF8, F_S, True),    # RET M
            (0xF8, 0x00, False),
        ]
        for opcode, f, taken in cases:
            with self.subTest(opcode=hex(opcode), f=hex(f)):
                self._ret_case(opcode, f, taken)


class TestEdLoadRegisters(unittest.TestCase):
    """ED 47/4F/57/5F: the I/R load group (previously permuted)."""

    def test_ld_i_a(self):
        cpu, _ = make_cpu([0xED, 0x47, 0x76])
        cpu.a, cpu.i = 0x5A, 0x00
        self.assertEqual(cpu.step(), 9)
        self.assertEqual(cpu.i, 0x5A)
        self.assertEqual(cpu.a, 0x5A)     # A is not modified

    def test_ld_r_a(self):
        cpu, _ = make_cpu([0xED, 0x4F, 0x76])
        cpu.a = 0x81                      # includes the sticky bit 7
        self.assertEqual(cpu.step(), 9)
        self.assertEqual(cpu.r, 0x81)

    def test_ld_a_i_flags(self):
        cpu, _ = make_cpu([0xED, 0x57, 0x76])
        cpu.i, cpu.iff2 = 0x77, True
        cpu.f = F_C | F_H | F_N           # C preserved; H/N cleared
        self.assertEqual(cpu.step(), 9)
        self.assertEqual(cpu.a, 0x77)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & (F_H | F_N), 0)
        self.assertEqual(cpu.f & F_PV, F_PV)          # PV := IFF2
        self.assertEqual(cpu.f & (F_S | F_Z), 0)
        self.assertEqual(cpu.f & (F3 | F5), 0x77 & (F3 | F5))

    def test_ld_a_i_pv_clear_when_iff2_clear(self):
        cpu, _ = make_cpu([0xED, 0x57, 0x76])
        cpu.i, cpu.iff2 = 0x00, False
        cpu.step()
        self.assertEqual(cpu.f & F_PV, 0)

    def test_ld_a_r_loads_post_fetch_r(self):
        # ED and the sub-opcode are two M1 cycles, so R is two higher
        # than its value before the instruction (the core's +2 model).
        cpu, _ = make_cpu([0xED, 0x5F, 0x76])
        cpu.r, cpu.iff2 = 0x3E, False
        self.assertEqual(cpu.step(), 9)
        self.assertEqual(cpu.a, 0x40)
        self.assertEqual(cpu.f & F_PV, 0)

    def test_ld_a_r_preserves_bit7(self):
        cpu, _ = make_cpu([0xED, 0x5F, 0x76])
        cpu.r = 0x83
        cpu.step()
        self.assertEqual(cpu.a, 0x85)


class TestEdInterruptMode(unittest.TestCase):
    """All eight IM opcode slots must land on the correct mode."""

    def test_im_opcodes(self):
        cases = {
            0x46: 0, 0x4E: 0, 0x56: 1, 0x5E: 2,
            0x66: 0, 0x6E: 0, 0x76: 1, 0x7E: 2,
        }
        for opcode, want in cases.items():
            with self.subTest(opcode=hex(opcode)):
                cpu, _ = make_cpu([0xED, opcode, 0x76])
                cpu.im = 3
                self.assertEqual(cpu.step(), 8)
                self.assertEqual(cpu.im, want)


class TestEdNibbleRotates(unittest.TestCase):
    """RRD/RLD (ED 67/6F) rotate a nibble through A and (HL)."""

    def _run(self, opcode, a, mem, flags=0):
        cpu, bus = make_cpu([0xED, opcode, 0x76], {0x2000: mem})
        cpu.a, cpu.h, cpu.l, cpu.f = a, 0x20, 0x00, flags
        t = cpu.step()
        return cpu, bus, t

    def test_rrd(self):
        cpu, bus, t = self._run(0x67, 0x12, 0x34, F_C | F_H | F_N)
        self.assertEqual(cpu.a, 0x14)
        self.assertEqual(bus.read(0x2000), 0x23)
        self.assertEqual(t, 18)
        self.assertEqual(cpu.f & F_C, F_C)          # C preserved
        self.assertEqual(cpu.f & (F_H | F_N), 0)    # H/N cleared
        self.assertEqual(cpu.f & (F_S | F_Z), 0)
        self.assertEqual(cpu.f & F_PV, F_PV)        # parity of 0x14 is even

    def test_rld(self):
        cpu, bus, t = self._run(0x6F, 0x12, 0x34, F_C | F_H | F_N)
        self.assertEqual(cpu.a, 0x13)
        self.assertEqual(bus.read(0x2000), 0x42)
        self.assertEqual(t, 18)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & (F_H | F_N), 0)
        self.assertEqual(cpu.f & F_PV, 0)           # parity of 0x13 is odd

    def test_rrd_zero_result_sets_z_and_pv(self):
        cpu, bus, _ = self._run(0x67, 0x00, 0x80, F_C)
        self.assertEqual(cpu.a, 0x00)
        self.assertEqual(bus.read(0x2000), 0x08)
        self.assertEqual(cpu.f & F_Z, F_Z)
        self.assertEqual(cpu.f & F_PV, F_PV)        # parity of 0 is even
        self.assertEqual(cpu.f & F_S, 0)

    def test_rrd_xy_from_result(self):
        cpu, bus, _ = self._run(0x67, 0x20, 0x0F, F_C | F_H | F_N)
        self.assertEqual(cpu.a, 0x2F)
        self.assertEqual(bus.read(0x2000), 0x00)
        self.assertEqual(cpu.f & (F3 | F5), F3 | F5)


class TestIndexedIncDec(unittest.TestCase):
    """INC/DEC (IX+d)/(IY+d) must resolve the displacement once."""

    def test_inc_ix_d(self):
        cpu, bus = make_cpu([0xDD, 0x34, 0x10, 0x3E, 0x55])
        cpu.ix = 0x3000
        bus.write(0x3010, 0x41)
        self.assertEqual(cpu.step(), 23)
        self.assertEqual(bus.read(0x3010), 0x42)   # written at (IX+d)
        self.assertEqual(bus.read(0x3000), 0x00)   # not at IX
        self.assertEqual(cpu.pc, 3)                # one displacement only
        cpu.step()                                 # the following LD A,n
        self.assertEqual(cpu.a, 0x55)

    def test_dec_iy_negative_displacement(self):
        cpu, bus = make_cpu([0xFD, 0x35, 0xF0])
        cpu.iy = 0x3100
        bus.write(0x30F0, 0x01)
        self.assertEqual(cpu.step(), 23)
        self.assertEqual(bus.read(0x30F0), 0x00)
        self.assertEqual(bus.read(0x3100), 0x00)
        self.assertEqual(cpu.pc, 3)

    def test_inc_dec_hl_still_work(self):
        cpu, bus = make_cpu([0x34, 0x35, 0x76])
        cpu.h, cpu.l = 0x30, 0x00
        bus.write(0x3000, 0x41)
        self.assertEqual(cpu.step(), 11)
        self.assertEqual(bus.read(0x3000), 0x42)
        self.assertEqual(cpu.step(), 11)
        self.assertEqual(bus.read(0x3000), 0x41)


class TestEdBlockIoTiming(unittest.TestCase):
    """INI/IND/OUTI/OUTD are 16 T; the repeating forms are 21 T."""

    def _cpu(self, opcode, b=2):
        cpu, bus = make_cpu([0xED, opcode, 0x76])
        cpu.b, cpu.c = b, 0xFC
        cpu.h, cpu.l = 0x20, 0x00
        bus.write(0x2000, 0x33)
        return cpu

    def test_non_repeating_forms_are_16_t(self):
        for opcode in (0xA2, 0xAA, 0xA3, 0xAB):
            with self.subTest(opcode=hex(opcode)):
                self.assertEqual(self._cpu(opcode).step(), 16)

    def test_repeating_forms_are_21_t(self):
        for opcode in (0xB2, 0xB3):
            with self.subTest(opcode=hex(opcode)):
                cpu = self._cpu(opcode, b=2)
                self.assertEqual(cpu.step(), 21)
                self.assertEqual(cpu.b, 1)


class TestBitFlags(unittest.TestCase):
    """BIT takes Y/X from the operand (or WZ high byte for memory forms)."""

    def test_bit_xy_from_operand_when_bit_clear(self):
        # BIT 0,B with B=0x28: the tested bit is clear, but Y/X still
        # mirror the operand's bits 5/3.
        cpu, _ = make_cpu([0xCB, 0x40, 0x76])
        cpu.b, cpu.f = 0x28, F_C
        cpu.step()
        self.assertEqual(cpu.f & (F3 | F5), F3 | F5)
        self.assertEqual(cpu.f & F_Z, F_Z)
        self.assertEqual(cpu.f & F_PV, F_PV)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & F_H, F_H)

    def test_bit_zero_operand_clears_xy(self):
        cpu, _ = make_cpu([0xCB, 0x40, 0x76])
        cpu.b, cpu.f = 0x00, F_C
        cpu.step()
        self.assertEqual(cpu.f & (F3 | F5), 0)

    def test_bit7_sign_only_when_set(self):
        cpu, _ = make_cpu([0xCB, 0x78, 0x76])       # BIT 7,B
        cpu.b = 0x80
        cpu.step()
        self.assertEqual(cpu.f & F_S, F_S)
        self.assertEqual(cpu.f & F_Z, 0)
        cpu2, _ = make_cpu([0xCB, 0x78, 0x76])
        cpu2.b = 0x00
        cpu2.step()
        self.assertEqual(cpu2.f & F_S, 0)
        self.assertEqual(cpu2.f & F_Z, F_Z)

    def test_bit_hl_uses_wz_high_byte(self):
        # BIT 0,(HL) at HL=0x2800 with WZ=$2800: Y/X come from WZ,
        # not from the memory byte (0x00).
        cpu, bus = make_cpu([0xCB, 0x46, 0x76])
        cpu.h, cpu.l = 0x28, 0x00
        cpu.wz = 0x2800
        bus.write(0x2800, 0x00)
        cpu.step()
        self.assertEqual(cpu.f & (F3 | F5), F3 | F5)

    def test_ddcb_bit_uses_address_high_byte(self):
        # DD CB 05 46: BIT 0,(IX+5); IX=0x2800 -> address 0x2805.
        cpu, bus = make_cpu([0xDD, 0xCB, 0x05, 0x46, 0x76])
        cpu.ix = 0x2800
        bus.write(0x2805, 0x00)
        self.assertEqual(cpu.step(), 23)
        self.assertEqual(cpu.f & (F3 | F5), F3 | F5)


class TestDaa(unittest.TestCase):
    """DAA H/C on the subtract path follows MAME's daa()."""

    def _daa(self, a, f):
        cpu, _ = make_cpu([0x27, 0x76])
        cpu.a, cpu.f = a, f
        cpu.step()
        return cpu

    def test_daa_add_carry_and_half(self):
        # 0x9A + 0x66 -> 0x00 with C=1 and H=1, Z=1, even parity.
        cpu = self._daa(0x9A, 0)
        self.assertEqual(cpu.a, 0x00)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & F_H, F_H)
        self.assertEqual(cpu.f & F_Z, F_Z)
        self.assertEqual(cpu.f & F_PV, F_PV)
        self.assertEqual(cpu.f & F_N, 0)

    def test_daa_sub_recomputes_carry_from_old_a(self):
        # A=0xA0 after a subtraction: old C=0, but A > 0x99 must set C.
        # The old code kept C=0 on the subtract path.
        cpu = self._daa(0xA0, F_N)
        self.assertEqual(cpu.a, 0x40)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & F_N, F_N)
        self.assertEqual(cpu.f & F_H, 0)

    def test_daa_sub_half_borrow(self):
        # A=0xF1, N/H/C set -> subtract 0x66 -> 0x8B; H is the borrow
        # out of bit 3 (bit 4 of 0xF1 ^ 0x8B).  Old code cleared H here.
        cpu = self._daa(0xF1, F_N | F_H | F_C)
        self.assertEqual(cpu.a, 0x8B)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & F_H, F_H)
        self.assertEqual(cpu.f & F_N, F_N)


class TestFlagConformance(unittest.TestCase):
    """Exhaustive differential checks for the flag rules fixed in this pass.

    The reference formulas are transcribed independently of the core so a
    regression in _alu/_bit/_daa cannot silently agree with itself.
    """

    def test_cp_flags_all_operands(self):
        cpu, _ = make_cpu([0x76])
        for a in range(256):
            for v in range(256):
                cpu.a, cpu.f = a, 0
                cpu._alu(7, v)                  # CP
                r = (a - v) & 0xFF
                want = F_N
                if a < v:
                    want |= F_C
                if (a & 0x0F) < (v & 0x0F):
                    want |= F_H
                if ((a ^ v) & (a ^ r)) & 0x80:
                    want |= F_PV
                if r & 0x80:
                    want |= F_S
                if r == 0:
                    want |= F_Z
                want |= v & 0x28                # Y/X from the operand
                self.assertEqual(cpu.f, want, f"A={a:02X} v={v:02X}")

    def test_bit_flags_all_values(self):
        cpu, _ = make_cpu([0x76])
        for bit in range(8):
            for v in range(256):
                cpu.f = F_C
                cpu._bit(v, bit)
                want = F_C | F_H
                if not ((v >> bit) & 1):
                    want |= F_Z | F_PV
                want |= v & 0x28                # Y/X always from operand
                if bit == 7 and (v & 0x80):
                    want |= F_S
                self.assertEqual(cpu.f, want, f"bit={bit} v={v:02X}")

    def test_daa_flags_all_values_and_input_flags(self):
        for n in (0, 1):
            for h in (0, 1):
                for c in (0, 1):
                    for a in range(256):
                        cpu, _ = make_cpu([0x27, 0x76])
                        cpu.a = a
                        cpu.f = ((F_N if n else 0) | (F_H if h else 0) |
                                 (F_C if c else 0))
                        cpu._daa()

                        r = a
                        if h or (a & 0x0F) > 9:
                            r = (r - 6 if n else r + 6) & 0xFF
                        if c or a > 0x99:
                            r = (r - 0x60 if n else r + 0x60) & 0xFF

                        want = r & 0x28            # Y/X from result
                        if r & 0x80:
                            want |= F_S
                        if r == 0:
                            want |= F_Z
                        if bin(r).count("1") % 2 == 0:
                            want |= F_PV
                        if c or a > 0x99:
                            want |= F_C
                        if (a ^ r) & 0x10:
                            want |= F_H
                        if n:
                            want |= F_N
                        self.assertEqual(
                            cpu.f, want,
                            f"A={a:02X} N={n} H={h} C={c}")


class TestRRegister(unittest.TestCase):
    """R increments once per M1, including one per prefix byte."""

    def _r_after(self, prog):
        cpu, _ = make_cpu(prog)
        cpu.r = 0
        cpu.step()
        return cpu.r

    def test_plain_instruction(self):
        self.assertEqual(self._r_after([0x00]), 1)

    def test_ed_instruction(self):
        self.assertEqual(self._r_after([0xED, 0x47]), 2)

    def test_dd_instruction(self):
        self.assertEqual(self._r_after([0xDD, 0x21, 0x00, 0x00]), 2)

    def test_cb_instruction(self):
        self.assertEqual(self._r_after([0xCB, 0x00]), 2)

    def test_ddcb_instruction(self):
        self.assertEqual(self._r_after([0xDD, 0xCB, 0x00, 0x46]), 2)


class TestInterruptMode0(unittest.TestCase):
    def _cpu(self, vector):
        cpu, bus = make_cpu([0x76])
        cpu.sp = 0x8000
        cpu.pc = 0x1234
        cpu.im = 0
        cpu.iff1 = cpu.iff2 = True
        cpu.int_line = True
        cpu.bus.port_in = lambda port: vector
        return cpu, bus

    def test_rst_vector(self):
        cpu, bus = self._cpu(0xCF)          # RST $08
        self.assertEqual(cpu.step(), 13)
        self.assertEqual(cpu.pc, 0x0008)
        self.assertEqual(cpu.sp, 0x7FFE)
        self.assertEqual(bus.read(0x7FFE), 0x34)
        self.assertEqual(bus.read(0x7FFF), 0x12)
        self.assertEqual(cpu.wz, 0x0008)
        self.assertFalse(cpu.iff1)

    def test_nop_vector(self):
        cpu, _ = self._cpu(0x00)
        self.assertEqual(cpu.step(), 13)
        self.assertEqual(cpu.pc, 0x1234)

    def test_ei_vector_arms_delayed_enable(self):
        cpu, _ = self._cpu(0xFB)
        self.assertEqual(cpu.step(), 13)
        self.assertTrue(cpu._ei_pending)
        self.assertFalse(cpu.iff1)


class TestWzBitFlags(unittest.TestCase):
    """BIT (HL) takes Y/X from WZ, not from HL or the memory byte."""

    def _bit_after_load(self, load_addr):
        cpu, bus = make_cpu([
            0x3A, load_addr & 0xFF, load_addr >> 8,   # LD A,($nnnn)
            0x21, 0x00, 0x28,                         # LD HL,$2800
            0xCB, 0x46,                               # BIT 0,(HL)
            0x76,
        ])
        bus.write(load_addr, 0x00)
        bus.write(0x2800, 0x00)
        cpu.step()
        cpu.step()
        cpu.step()
        return cpu

    def test_wz_high_byte_with_no_xy(self):
        cpu = self._bit_after_load(0x1234)    # WZ high = $12
        self.assertEqual(cpu.f & (F3 | F5), 0)

    def test_wz_high_byte_with_xy(self):
        cpu = self._bit_after_load(0x2800)    # WZ high = $28
        self.assertEqual(cpu.f & (F3 | F5), F3 | F5)


class TestBlockIoFlags(unittest.TestCase):
    def test_ini_port_order_and_flags(self):
        cpu, bus = make_cpu([0xED, 0xA2, 0x76])
        cpu.b, cpu.c = 0x02, 0x34
        cpu.h, cpu.l = 0x30, 0x00
        ports = []
        cpu.bus.port_in = lambda port: ports.append(port) or 0x55
        self.assertEqual(cpu.step(), 16)
        self.assertEqual(ports, [0x0234])       # BC before B decrement
        self.assertEqual(cpu.b, 1)
        self.assertEqual((cpu.h << 8) | cpu.l, 0x3001)
        self.assertEqual(bus.read(0x3000), 0x55)
        self.assertEqual(cpu.wz, 0x0235)
        # t = (C+1)+v = $8A: no S/Z/YX from B=1, no H, even parity
        # of ((t & 7) ^ B) = 3, N=0, C=0.
        self.assertEqual(cpu.f, F_PV)

    def test_outi_port_order_and_flags(self):
        cpu, bus = make_cpu([0xED, 0xA3, 0x76])
        cpu.b, cpu.c = 0x02, 0x34
        cpu.h, cpu.l = 0x30, 0x00
        bus.write(0x3000, 0x55)
        ports = []
        cpu.bus.port_out = lambda port, value: ports.append((port, value))
        self.assertEqual(cpu.step(), 16)
        self.assertEqual(ports, [(0x0134, 0x55)])  # BC after B decrement
        self.assertEqual(cpu.b, 1)
        self.assertEqual((cpu.h << 8) | cpu.l, 0x3001)
        self.assertEqual(cpu.wz, 0x0135)
        self.assertEqual(cpu.f & F_H, F_H)
        self.assertEqual(cpu.f & F_PV, 0)   # parity of ((t & 7) ^ B) = 4
        self.assertEqual(cpu.f & F_N, 0)


class TestIncDecFlags(unittest.TestCase):
    def _run(self, opcode, value, flags=0):
        cpu, _ = make_cpu([opcode, 0x76])
        cpu.a = value
        cpu.f = flags
        cpu.step()
        return cpu

    def test_inc_pv_at_signed_boundary(self):
        self.assertEqual(self._run(0x3C, 0x7F).f & F_PV, F_PV)   # INC A
        self.assertEqual(self._run(0x3C, 0x80).f & F_PV, 0)

    def test_dec_pv_at_signed_boundary(self):
        self.assertEqual(self._run(0x3D, 0x80).f & F_PV, F_PV)   # DEC A
        self.assertEqual(self._run(0x3D, 0x81).f & F_PV, 0)


class TestIndexedAddUsesIndex(unittest.TestCase):
    def test_add_ix_ix(self):
        cpu, _ = make_cpu([0xDD, 0x29, 0x76])
        cpu.ix = 0x1234
        cpu.h, cpu.l = 0xFFFF, 0xFFFF
        cpu.step()
        self.assertEqual(cpu.ix, 0x2468)

    def test_add_iy_iy(self):
        cpu, _ = make_cpu([0xFD, 0x29, 0x76])
        cpu.iy = 0x0100
        cpu.h, cpu.l = 0xFFFF, 0xFFFF
        cpu.step()
        self.assertEqual(cpu.iy, 0x0200)


class TestLdiLddFlags(unittest.TestCase):
    def test_ldi_preserves_sz_and_sets_pv(self):
        cpu, bus = make_cpu([0xED, 0xA0, 0x76], {0x2000: 0x00})
        cpu.h, cpu.l = 0x20, 0x00
        cpu.d, cpu.e = 0x30, 0x00
        cpu.b, cpu.c = 0x00, 0x02       # BC becomes 1 after the op
        cpu.a = 0x00
        cpu.f = F_S | F_Z | F_H | F_N | F_C
        cpu.step()
        self.assertEqual(cpu.f & (F_S | F_Z), F_S | F_Z)
        self.assertEqual(cpu.f & F_PV, F_PV)
        self.assertEqual(cpu.f & F_C, F_C)
        self.assertEqual(cpu.f & (F_H | F_N), 0)

    def test_ldd_preserves_sz(self):
        cpu, bus = make_cpu([0xED, 0xA8, 0x76], {0x2000: 0x00})
        cpu.h, cpu.l = 0x20, 0x00
        cpu.d, cpu.e = 0x30, 0x00
        cpu.b, cpu.c = 0x00, 0x02
        cpu.f = F_S | F_Z | F_C
        cpu.step()
        self.assertEqual(cpu.f & (F_S | F_Z), F_S | F_Z)
        self.assertEqual(cpu.f & F_PV, F_PV)


class TestBlockTransferXYFlags(unittest.TestCase):
    def test_ldi_xy_come_from_a_plus_value(self):
        cpu, bus = make_cpu([0xED, 0xA0, 0x76], {0x2000: 0x02})
        cpu.h, cpu.l = 0x20, 0x00
        cpu.d, cpu.e = 0x30, 0x00
        cpu.b, cpu.c = 0x00, 0x02
        cpu.a, cpu.f = 0x00, 0
        cpu.step()
        # q = 2: F5 = q bit 1, F3 = q bit 3.
        self.assertEqual(cpu.f & (F3 | F5), F5)

    def test_cpi_xy_come_from_corrected_result(self):
        cpu, bus = make_cpu([0xED, 0xA1, 0x76], {0x2000: 0x00})
        cpu.h, cpu.l = 0x20, 0x00
        cpu.b, cpu.c = 0x00, 0x02
        cpu.a, cpu.f = 0x02, 0
        cpu.step()
        # result 2, no half borrow: F5 = bit 1, F3 = bit 3.
        self.assertEqual(cpu.f & (F3 | F5), F5)


if __name__ == "__main__":
    unittest.main()

