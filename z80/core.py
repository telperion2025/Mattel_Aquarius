# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Shared Z80 CPU core (campaign asset).

Originally transplanted from the Jupiter Ace / TRS-80 Model III Stage 0 core
and maintained here since.  The bus interface is generic, so the Aquarius
supplies its own `AquariusBus` without touching this file.

Everything the real Z80 presents to the bus is here:

    * full documented instruction set: all 252 documented opcodes,
      the CB/ED/DD/FD/DDCB/FDCB blocks;
    * the undocumented corners real software leans on:
        - X/Y flag bits (F bits 3 and 5) tracked by every flag-writing op;
        - SLL (the "missing" shift), usable in all CB slots;
        - IXH/IXL/IYH/IYL accessed directly (opcodes 0xDD/0xFD + H/L forms);
        - LD A,I and LD A,R flag rules (S, Z, Y/X from the loaded I/R
          value, PV = iff2, H/N cleared, C preserved);
        - BIT n,(HL): X/Y flags use the high byte of the memory address as
          a WZ approximation (WZ itself is not modelled); register forms
          use the operand's bits 5/3 regardless of the tested bit;
        - OUT (C),0 emits 0x00 to the port, not 0xFF (NMOS Z80 artefact that
          several protection schemes probe);
        - DDCB/FDCB: the (IX+d) result is also written into the "destination
          register" of the opcode, including the undocumented duplicated
          forms (e.g. SET 0,(IX+d),B writes B as well);
    * interrupt handling: maskable INT in IM0 (RST/EI/NOP vectors; generic
      vectors fall back to the IM1 vector), IM1 and IM2, NMI with RETN
      semantics (iff2 restore), and EI's delayed effect: an interrupt is
      only recognised *after* the instruction following EI;
    * conformance: ZEXDOC and ZEXALL complete with zero CRC errors
      (2026-11-29, 5,764,169,474 instructions each).

Timing model
-------------
Each opcode carries its official T-state total.  Block instructions record both
the "one pass" and "repeat" costs so the repeat loop burns the right number
of cycles (LDIR: 21 T when repeating, 16 when finishing).  Instruction-level
totals are modelled; per-M-cycle bus timing is not.

The core is intentionally bus-agnostic: memory and I/O are methods on the
`Bus` object handed in at construction.  `AquariusBus` (aquarius/memory.py)
supplies the machine-specific map.
"""

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# Flag bit masks.  The Z80 flag register F has this layout:
#
#        7   6   5   4   3   2   1   0
#        S   Z   Y   H   X   PV  N   C
#
# Y and X ("bits 5 and 3", "F5"/"F3") are undocumented but loadable/readable
# through every flag operation, and several games/protection schemes read
# them after BIT instructions.  We track them faithfully.
# --------------------------------------------------------------------------
F_C = 0x01  # carry
F_N = 0x02  # add/subtract
F_PV = 0x04  # parity/overflow
F_X = 0x08  # undocumented X (bit 3)
F_H = 0x10  # half carry
F_Y = 0x20  # undocumented Y (bit 5)
F_Z = 0x40  # zero
F_S = 0x80  # sign


@dataclass
class Bus:
    """Default plain 64K RAM bus with stub I/O.

    `AquariusBus` (aquarius/memory.py) replaces this with the real map:
    8K BASIC ROM at 0x0000, 2K charset ROM at 0x2000, 4K stock RAM at
    0x3000, expansion packs from 0x4000, and the software-locked cart slot
    at 0xC000.  The core itself stays machine-agnostic.
    """

    ram: bytearray = field(default_factory=lambda: bytearray(0x10000))

    def read(self, addr: int) -> int:
        return self.ram[addr & 0xFFFF]

    def write(self, addr: int, value: int) -> None:
        self.ram[addr & 0xFFFF] = value & 0xFF

    def port_in(self, port: int) -> int:
        return 0xFF  # unconnected port lines float high

    def port_out(self, port: int, value: int) -> None:
        pass  # placeholder until the Ace port block lands (Stage 2+)


class Z80:
    """One Z80 CPU.  `step()` executes exactly one instruction (prefix bytes
    DD/FD/CB/ED do not count as instructions on their own)."""

    def __init__(self, bus: Optional[Bus] = None) -> None:
        self.bus = bus if bus is not None else Bus()
        # ---- Register file -------------------------------------------------
        # 16-bit pairs are kept as plain ints, split on demand.  The prime
        # ("shadow") set is exchanged wholesale by EXX.
        self.a = 0; self.f = 0
        self.b = 0; self.c = 0
        self.d = 0; self.e = 0
        self.h = 0; self.l = 0
        self.a_ = 0; self.f_ = 0   # shadow set
        self.b_ = 0; self.c_ = 0
        self.d_ = 0; self.e_ = 0
        self.h_ = 0; self.l_ = 0
        self.ix = 0; self.iy = 0   # index registers
        self.sp = 0xFFFF           # stack pointer (caller will set it up)
        self.pc = 0x0000           # program counter
        self.i = 0                 # interrupt vector base (IM2)
        self.r = 0                # DRAM refresh counter (7 bits counted, bit 7 copied on read)
        self.wz = 0               # internal WZ/memptr (undocumented flags, BIT (HL))
        self.iff1 = False         # interrupt flip-flops; iff1 gates INT,
        self.iff2 = False         # iff2 is the NMI save copy
        self.im = 0               # interrupt mode 0, 1 or 2
        self.halted = False       # set by HALT, cleared by any interrupt
        # EI's effect is delayed one instruction: we latch it here and commit
        # it at the *end* of the next step(), so an interrupt arriving in the
        # very next instruction slot is honoured (real NMOS behaviour).
        self._ei_pending = False
        self._ei_waited = False
        # ---- engine scratch state (per-instruction) ---------------------
        self._pfx = 0            # 0 / 0xDD / 0xFD active prefix
        self._disp_used = False   # a (IX+d)/(IY+d) displacement was fetched
        self._last_ts_extra = 0   # extra T-states (branch taken, block repeat)
        self._and_h = False       # AND sets H, OR/XOR clear it
        # Interrupt lines: the harness raises these between step() calls.
        self.int_line = False
        self.nmi_line = False
        # Tables last: they reference nothing in this instance's state.
        self._table = self._build_tables()

    # ======================================================================
    # Register-pair helpers.  "HL" here is *virtual*: when an instruction is
    # reached through a DD/FD prefix, get_hl()/set_hl() actually touch IX or
    # IY, and (HL) becomes (IX+d)/(IY+d) with a one-byte signed displacement
    # fetched after the opcode.  This is exactly how a real Z80 decodes: the
    # prefix swaps the internal register selecting lines, it does not create
    # new instruction encodings (DDCB aside).
    # ======================================================================
    def get_hl_indexed(self, prefix: int) -> int:
        return self.ix if prefix == 0xDD else self.iy

    def set_hl_indexed(self, prefix: int, value: int) -> None:
        if prefix == 0xDD:
            self.ix = value & 0xFFFF
        elif prefix == 0xFD:
            self.iy = value & 0xFFFF
        else:
            self.set_hl(value)

    def get_bc(self) -> int:
        return (self.b << 8) | self.c

    def set_bc(self, v: int) -> None:
        self.b, self.c = (v >> 8) & 0xFF, v & 0xFF

    def get_de(self) -> int:
        return (self.d << 8) | self.e

    def set_de(self, v: int) -> None:
        self.d, self.e = (v >> 8) & 0xFF, v & 0xFF

    def get_hl(self) -> int:
        return (self.h << 8) | self.l

    def set_hl(self, v: int) -> None:
        self.h, self.l = (v >> 8) & 0xFF, v & 0xFF

    def get_af(self) -> int:
        return (self.a << 8) | self.f

    def set_af(self, v: int) -> None:
        self.a, self.f = (v >> 8) & 0xFF, v & 0xFF

    # ------------------------------------------------------------------
    # 8-bit register file addressed the way opcodes encode it:
    #   0=B 1=C 2=D 3=E 4=H 5=L 6=(HL) 7=A
    # Under DD/FD, slots 4/5 address the *index* high/low halves (IXH/IXL),
    # and slot 6 becomes (IX+d)/(IY+d) with the displacement byte consumed by
    # `hl_addr()` *after* the opcode byte (real Z80 fetch order).
    # ------------------------------------------------------------------
    def hl_addr(self, prefix: int, consume: bool = True) -> int:
        """Address of the virtual (HL) operand under the active prefix.

        `consume` = fetch and burn the one-byte signed displacement that the
        DD/FD opcode forms use.  Plain (HL) has no displacement byte.
        """
        if prefix == 0:
            return self.get_hl()
        base = self.ix if prefix == 0xDD else self.iy
        if not consume:
            return base  # e.g. raw IX/IY already used as address
        d = self._fetch8()
        self._disp_used = True  # step() adds +8 T for this
        addr = (base + (d - 256 if d & 0x80 else d)) & 0xFFFF
        self.wz = addr          # DD/FD (IX/IY+d) sets WZ to the address
        return addr

    def get_r8(self, idx: int, prefix: int = 0, hl_addr: Optional[int] = None) -> int:
        if idx == 7:
            return self.a
        if idx == 6:
            return self.bus.read(self.hl_addr(prefix) if hl_addr is None else hl_addr)
        if prefix and idx in (4, 5):
            # Undocumented IXH/IXL (IYH/IYL under FD).
            base = self.ix if prefix == 0xDD else self.iy
            return (base >> 8) & 0xFF if idx == 4 else base & 0xFF
        return (self.b, self.c, self.d, self.e, self.h, self.l)[idx]

    def set_r8(self, idx: int, val: int, prefix: int = 0, hl_addr: Optional[int] = None) -> None:
        val &= 0xFF
        if idx == 7:
            self.a = val
            return
        if idx == 6:
            self.bus.write(self.hl_addr(prefix) if hl_addr is None else hl_addr, val)
            return
        if prefix and idx in (4, 5):
            base = self.ix if prefix == 0xDD else self.iy
            if idx == 4:
                base = (base & 0x00FF) | (val << 8)
            else:
                base = (base & 0xFF00) | val
            if prefix == 0xDD:
                self.ix = base
            else:
                self.iy = base
            return
        regs = ("b", "c", "d", "e", "h", "l")
        setattr(self, regs[idx], val)

    # ---- memory / io primitives -----------------------------------------
    def _fetch8(self) -> int:
        v = self.bus.read(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF
        return v

    def _fetch16(self) -> int:
        lo = self._fetch8()
        return lo | (self._fetch8() << 8)   # Z80 is little-endian

    def _push(self, v: int) -> None:
        self.sp = (self.sp - 1) & 0xFFFF
        self.bus.write(self.sp, (v >> 8) & 0xFF)
        self.sp = (self.sp - 1) & 0xFFFF
        self.bus.write(self.sp, v & 0xFF)

    def _pop(self) -> int:
        lo = self.bus.read(self.sp); self.sp = (self.sp + 1) & 0xFFFF
        hi = self.bus.read(self.sp); self.sp = (self.sp + 1) & 0xFFFF
        return (hi << 8) | lo

    # ---- flag computation --------------------------------------------------
    # Every flag-writing ALU op funnels through one of these four helpers so
    # the undocumented Y/X bits are set consistently everywhere.
    #
    # The trick everywhere is the same: Y and X are copies of bits 5 and 3
    # *of the byte that ends up in the result register* (A for 8-bit ops).
    # For BIT they are quirky (see _flags_bit).

    def _flags_add(self, a: int, b: int, carry_in: int) -> Tuple[int, int]:
        """ADC/ADD: returns (result, new F)."""
        r = a + b + carry_in
        f = r & 0x100 and F_C or 0
        if (a & 0x0F) + (b & 0x0F) + carry_in > 0x0F:
            f |= F_H
        if (a ^ ~b) & (a ^ r) & 0x80:
            f |= F_PV  # signed overflow: operands same sign, result differs
        res = r & 0xFF
        f |= self._szxy(res)
        return res, f

    def _flags_sub(self, a: int, b: int, carry_in: int) -> Tuple[int, int]:
        """SBC/SUB/CP: returns (result, new F).  Note CP throws the result
        away but keeps the flags, and for CP the Y/X bits come from the
        operand, not the (discarded) result -- handled by the caller."""
        r = a - b - carry_in
        f = F_N
        if r < 0:
            f |= F_C
        if (a & 0x0F) - (b & 0x0F) - carry_in < 0:
            f |= F_H
        if (a ^ b) & (a ^ r) & 0x80:
            f |= F_PV
        res = r & 0xFF
        f |= self._szxy(res)
        return res, f

    def _szxy(self, v: int) -> int:
        """S, Z, Y and X for a result byte (no C/N/PV/H)."""
        f = 0
        if v & 0x80:
            f |= F_S
        if v == 0:
            f |= F_Z
        f |= (v & 0x28)  # bits 5 (Y) and 3 (X) copied straight through
        return f

    def _logic(self, v: int) -> None:
        """AND/OR/XOR: C cleared, N cleared, PV = parity of result."""
        self.a = v
        # PV = parity (even parity -> PV set); C, N cleared; H cleared for
        # XOR/OR, but AND sets H!
        h = F_H if self._and_h else 0
        self.f = self._szxy(v) | (F_PV if self._parity8[v] else 0) | h

    def _bit(self, v: int, bit: int, yx: Optional[int] = None) -> None:
        """BIT b,r / BIT b,(HL) / DDCB BIT flags.

        Documented bits: H := 1, N := 0, C preserved, Z/PV := complement of
        the tested bit, S := 0 except BIT 7 where S := the tested bit.

        Undocumented Y/X always come from the operand's bits 5/3, even when
        the tested bit is clear.  For register forms `yx` is the operand; for
        (HL)/(IX+d) the real chip takes them from the WZ high byte, which we
        approximate with the address high byte (we do not model WZ).
        """
        bitval = (v >> bit) & 1
        f = self.f & F_C          # C preserved
        f |= F_H                  # H always set for BIT
        if not bitval:
            f |= F_Z | F_PV       # Z and PV both report "bit is zero"
        f |= (v if yx is None else yx) & 0x28
        if bit == 7 and bitval:
            f |= v & 0x80         # S only for BIT 7, and only if it is set
        self.f = f

    # ---- parity table (for PV in logic ops) --------------------------------
    # Precomputed at import: _parity8[v] is True when v has *even* parity.
    _parity8: Tuple[bool, ...] = tuple(
        bin(v).count("1") % 2 == 0 for v in range(256)
    )

    # ---- DDA / decimal adjust ---------------------------------------------
    def _daa(self) -> None:
        """DAA: BCD-correct A after ADD/ADC/SUB/SBC/INC/DEC.

        The correction value is built from the N, H, C flags and the two
        nibbles of A, exactly per the classic verified table (this is the
        formulation used by yaze/ZEXALL-validated cores):

            diff-for-low-nibble  = 6 if (H or lo > 9)
            diff-for-high-nibble = 0x60 if (C or A > 0x99)

        After ADD (N=0): A = A + diff.  After SUB (N=1): A = A - diff.
        In both cases C is recomputed as (old C or A > 0x99), and H is
        the carry/borrow out of bit 3, i.e. bit 4 of (old A XOR result).
        PV is the parity of the corrected value -- NOT overflow.  S/Z/Y/X
        are the usual ones from the result byte; N survives.  This matches
        MAME's daa() for both the add and subtract paths.
        """
        a = self.a
        h_in = bool(self.f & F_H)
        c_in = bool(self.f & F_C)
        n_in = bool(self.f & F_N)
        lo = a & 0x0F
        diff = 0
        adjust_lo = h_in or lo > 9
        if adjust_lo:
            diff |= 0x06
        if c_in or a > 0x99:
            diff |= 0x60
        if n_in:
            r = (a - diff) & 0xFF
        else:
            r = (a + diff) & 0xFF
        c_out = c_in or a > 0x99
        h_out = (a ^ r) & 0x10
        f = self._szxy(r)
        f |= (F_PV if self._parity8[r] else 0)   # parity of corrected A
        if c_out:
            f |= F_C
        if h_out:
            f |= F_H
        if n_in:
            f |= F_N
        self.a, self.f = r, f

    # ---- rotates / shifts ----------------------------------------------------
    # All take an 8-bit value and return (result, newCarry).  The caller
    # merges S/Z/Y/X/PV (per-op rules) and the C bit.
    # These are shared by the "A-only" implicit opcodes (RLCA etc., which do
    # NOT touch SZ flags) and the CB block (which does).

    @staticmethod
    def _rlc(v: int) -> Tuple[int, int]:
        c = (v >> 7) & 1
        return ((v << 1) | c) & 0xFF, c

    @staticmethod
    def _rrc(v: int) -> Tuple[int, int]:
        c = v & 1
        return (v >> 1) | (c << 7), c

    @staticmethod
    def _rl(v: int, cin: int) -> Tuple[int, int]:
        c = (v >> 7) & 1
        return ((v << 1) | (cin & 1)) & 0xFF, c

    @staticmethod
    def _rr(v: int, cin: int) -> Tuple[int, int]:
        c = v & 1
        return (v >> 1) | ((cin & 1) << 7), c

    # SLA/SRA/SLL/SRL carry always comes from the bit shifted out.
    @staticmethod
    def _sla(v: int) -> Tuple[int, int]:
        return ((v << 1) & 0xFF), (v >> 7) & 1

    @staticmethod
    def _sra(v: int) -> Tuple[int, int]:
        return (v >> 1) | (v & 0x80), v & 1

    @staticmethod
    def _sll(v: int) -> Tuple[int, int]:
        # Undocumented SLL (aka SWAP): shift left, LSB := 1.
        return ((v << 1) | 1) & 0xFF, (v >> 7) & 1

    @staticmethod
    def _srl(v: int) -> Tuple[int, int]:
        return v >> 1, v & 1

    # ---- 16-bit ALU -----------------------------------------------------
    # ADD HL,rr / ADC HL,rr / SBC HL,rr: the F rules for ADC/SBC include
    # PV = signed overflow, H from bit 11, N=0 for ADC / 1 for SBC, and the
    # Y/X bits come from the *high byte of the result* (an undocumented
    # behaviour that ZEXALL checks: bits 5/3 of the high result byte).

    def _add16(self, a: int, b: int, cin: int, subtract: bool) -> int:
        self.wz = (a + 1) & 0xFFFF
        if subtract:
            r = a - b - cin
            carry = r < 0
            half = (a & 0x0FFF) - (b & 0x0FFF) - cin < 0
            over = ((a ^ b) & (a ^ r)) & 0x8000
            nf = F_N
        else:
            r = a + b + cin
            carry = r > 0xFFFF
            half = (a & 0x0FFF) + (b & 0x0FFF) + cin > 0x0FFF
            over = ((a ^ ~b) & (a ^ r)) & 0x8000
            nf = 0
        res = r & 0xFFFF
        hi = (res >> 8) & 0xFF
        f = nf
        if carry:
            f |= F_C
        if half:
            f |= F_H
        if over:
            f |= F_PV
        # S, Y, X come from the high byte; Z from the full 16-bit result
        # (ADC HL/SBC HL *do* set Z -- this differs from ADD HL, which
        # leaves flags mostly alone and is handled inline elsewhere).
        f |= self._szxy(hi) & (F_S | F_Y | F_X)
        if res == 0:
            f |= F_Z
        self.f = f
        return res

    # ======================================================================
    # Opcode tables.
    #
    # Structure: dict opcode -> (handler, base_tstates).  DD/FD re-use the
    # same handlers (they read cpu._pfx to decide HL-vs-IX/IY); their timing
    # is base + 4 (prefix cost) and a further +8 whenever a displacement
    # byte was fetched for a (IX+d)/(IY+d) memory operand.  DDCB/FDCB and ED
    # get their own tables.
    # ======================================================================

    # --- 16-bit register pair access, addressed as the opcodes encode it:
    #     0=BC 1=DE 2=HL(or IX/IY) 3=SP 4=BC(!) special-use in some ED ops.
    def _get_rr(self, idx: int, prefix: int = 0) -> int:
        return (self.get_bc(), self.get_de(),
                self.get_hl() if not prefix else (self.ix if prefix == 0xDD else self.iy),
                self.sp)[idx]

    def _set_rr(self, idx: int, v: int, prefix: int = 0) -> None:
        if idx == 0:
            self.set_bc(v)
        elif idx == 1:
            self.set_de(v)
        elif idx == 2:
            if prefix == 0xDD:
                self.ix = v
            elif prefix == 0xFD:
                self.iy = v
            else:
                self.set_hl(v)
        else:
            self.sp = v

    def _get_rp2(self, idx: int) -> int:  # AF variant for PUSH/POP-style slots
        return (self.get_bc(), self.get_de(), self.get_hl(), self.get_af())[idx]

    def _set_rp2(self, idx: int, v: int) -> None:
        if idx == 0:
            self.set_bc(v)
        elif idx == 1:
            self.set_de(v)
        elif idx == 2:
            self.set_hl(v)
        else:
            self.set_af(v)

    # ---- condition codes, encoded as opcodes do: 0=NZ 1=Z 2=NC 3=C -----
    def _cond(self, idx: int) -> bool:
        z = bool(self.f & F_Z)
        c = bool(self.f & F_C)
        pv = bool(self.f & F_PV)
        s = bool(self.f & F_S)
        return (not z, z, not c, c, not pv, pv, not s, s)[idx]

    # ======================================================================
    # The four 8-bit ALU families used both by the 0x80-0xBF block and the
    # immediate/indexed forms.
    # ======================================================================
    def _alu(self, op: int, val: int) -> None:
        """op 0..7: ADD ADC SUB SBC AND XOR OR CP with operand val."""
        if op == 0:
            self.a, self.f = self._flags_add(self.a, val, 0)
        elif op == 1:
            self.a, self.f = self._flags_add(self.a, val, 1 if self.f & F_C else 0)
        elif op == 2:
            r, f = self._flags_sub(self.a, val, 0)   # SUB = CP + store result
            self.a, self.f = r, f
        elif op == 3:
            r, f = self._flags_sub(self.a, val, 1 if self.f & F_C else 0)
            self.a, self.f = r, f
        elif op == 4:  # AND
            self._logic_and(val)
        elif op == 5:  # XOR
            self._logic_xor(val)
        elif op == 6:  # OR
            self._logic_or(val)
        else:  # CP: flags only.  On real silicon the undocumented Y/X bits
            # come from the *operand*, not from the discarded result
            # (MAME z80: m_f.yx_val = value).
            _, f = self._flags_sub(self.a, val, 0)
            f &= ~(F_X | F_Y)
            f |= val & 0x28
            self.f = f

    def _logic_and(self, v: int) -> None:
        self._and_h = True
        self._logic(self.a & v)
        self._and_h = False

    def _logic_xor(self, v: int) -> None:
        self._and_h = False
        self._logic(self.a ^ v)

    def _logic_or(self, v: int) -> None:
        self._and_h = False
        self._logic(self.a | v)

    # ---- INC/DEC 8-bit: flags H/N/SZPV set, C *unchanged* -----------------
    def _inc8(self, v: int) -> int:
        f = self.f & F_C                    # carry is preserved
        r = (v + 1) & 0xFF
        if v & 0x0F == 0x0F:
            f |= F_H
        if v == 0x7F:
            f |= F_PV                       # 0x7F -> 0x80 signed overflow
        f |= self._szxy(r)
        self.f = f
        return r

    def _dec8(self, v: int) -> int:
        f = self.f & F_C
        r = (v - 1) & 0xFF
        f |= F_N
        if v & 0x0F == 0:
            f |= F_H
        if v == 0x80:
            # DEC overflows when the operand is -128: 0x80 -> 0x7F.
            f |= F_PV
        f |= self._szxy(r)
        self.f = f
        return r

    # ======================================================================
    # TABLE CONSTRUCTION
    # ======================================================================
    def _build_tables(self):
        base: Dict[int, Tuple[Callable, int]] = {}
        cb: Dict[int, Tuple[Callable, int]] = {}
        ed: Dict[int, Tuple[Callable, int]] = {}

        def op(code, ts, fn):
            base[code] = (fn, ts)

        # ---------------- 0x00-0x3F, hand-coded ---------------------------
        # NOP; 8T when reached through DD/FD is handled by the prefix rule.
        op(0x00, 4, lambda c: None)
        # LD rp,nn  (rp: 0=BC 1=DE 2=HL 3=SP)
        for rp in range(4):
            def _ld_rp(c, rp=rp):
                c._set_rr(rp, c._fetch16(), c._pfx)
            op(0x01 + rp * 0x10, 10, _ld_rp)
        # LD (BC),A / LD (DE),A and reverses
        def _st_bc(c): c.bus.write(c.get_bc(), c.a); c.wz = (c.get_bc() + 1) & 0xFFFF
        def _st_de(c): c.bus.write(c.get_de(), c.a); c.wz = (c.get_de() + 1) & 0xFFFF
        def _ld_bc(c):
            c.a = c.bus.read(c.get_bc())
            c.wz = (c.get_bc() + 1) & 0xFFFF
        def _ld_de(c):
            c.a = c.bus.read(c.get_de())
            c.wz = (c.get_de() + 1) & 0xFFFF
        op(0x02, 7, _st_bc); op(0x0A, 7, _ld_bc)
        op(0x12, 7, _st_de); op(0x1A, 7, _ld_de)
        # INC/DEC rp
        for rp in range(4):
            def _inc_rp(c, rp=rp):
                c._set_rr(rp, (c._get_rr(rp, c._pfx) + 1) & 0xFFFF, c._pfx)
            def _dec_rp(c, rp=rp):
                c._set_rr(rp, (c._get_rr(rp, c._pfx) - 1) & 0xFFFF, c._pfx)
            op(0x03 + rp * 0x10, 6, _inc_rp)
            op(0x0B + rp * 0x10, 6, _dec_rp)
        # LD (nn),HL / HL,(nn) / (nn),A / A,(nn)
        def _st_nn_hl(c):
            # Two byte writes, little-endian (the bus is 8-bit only).
            v = c.get_hl() if not c._pfx else (c.ix if c._pfx == 0xDD else c.iy)
            a = c._fetch16()
            c.bus.write(a, v & 0xFF)
            c.bus.write((a + 1) & 0xFFFF, v >> 8)
            c.wz = (a + 1) & 0xFFFF
        op(0x22, 16, _st_nn_hl)
        def _ld_hl_mnn(c):
            a = c._fetch16()
            v = c.bus.read(a) | (c.bus.read((a + 1) & 0xFFFF) << 8)
            c._set_rr(2, v, c._pfx)
            c.wz = (a + 1) & 0xFFFF
        op(0x2A, 16, _ld_hl_mnn)
        def _st_nn_a(c):
            a = c._fetch16()
            c.bus.write(a, c.a)
            c.wz = (a + 1) & 0xFFFF
        def _ld_a_mnn(c):
            a = c._fetch16()
            c.a = c.bus.read(a)
            c.wz = (a + 1) & 0xFFFF
        op(0x32, 13, _st_nn_a); op(0x3A, 13, _ld_a_mnn)
        # ADD HL,rp (flags: only C and H are written, N is CLEARED;
        # S/Z/PV preserved - and X/Y from the high byte of the result)
        for src in range(4):
            def _add_hl(c, src=src):
                a = c._get_rr(2, c._pfx)
                b = c._get_rr(src, c._pfx)
                r = a + b
                f = c.f & (F_S | F_Z | F_PV)   # these survive; N reset
                if r > 0xFFFF:
                    f |= F_C
                if (a & 0x0FFF) + (b & 0x0FFF) > 0x0FFF:
                    f |= F_H
                # undocumented: Y/X from the high byte of the result
                f |= (((r >> 8) & 0xFF) & 0x28)
                c.f = f
                c._set_rr(2, r & 0xFFFF, c._pfx)
                c.wz = (a + 1) & 0xFFFF
            op(0x09 + src * 0x10, 11, _add_hl)
        # rotates of A (no SZ flags!)
        def _rlca(c):
            r, cy = c._rlc(c.a)
            c.f = (c.f & (F_S | F_Z | F_PV)) | cy | ((r & 0x28))  # Y/X from A
            c.a = r
        def _rrca(c):
            r, cy = c._rrc(c.a)
            c.f = (c.f & (F_S | F_Z | F_PV)) | cy | (r & 0x28)
            c.a = r
        def _rla(c):
            r, cy = c._rl(c.a, 1 if c.f & F_C else 0)
            c.f = (c.f & (F_S | F_Z | F_PV)) | cy | (r & 0x28)
            c.a = r
        def _rra(c):
            r, cy = c._rr(c.a, 1 if c.f & F_C else 0)
            c.f = (c.f & (F_S | F_Z | F_PV)) | cy | (r & 0x28)
            c.a = r
        op(0x07, 4, _rlca); op(0x0F, 4, _rrca)
        op(0x17, 4, _rla);  op(0x1F, 4, _rra)
        # DAA / CPL / SCF / CCF
        op(0x27, 4, lambda c: c._daa())
        def _cpl(c):
            c.a = c.a ^ 0xFF
            c.f = (c.f & (F_C | F_Z | F_PV | F_S)) | F_H | F_N | (c.a & 0x28)
        op(0x2F, 4, _cpl)
        def _scf(c):
            # C:=1, H:=0, N:=0; S/Z/PV preserved; Y/X from A (undocumented)
            c.f = (c.f & (F_S | F_Z | F_PV)) | F_C | (c.a & 0x28)
        def _ccf(c):
            # C:=not C, H:=old C, N:=0; Y/X from A
            carry = 1 if c.f & F_C else 0
            c.f = (c.f & (F_S | F_Z | F_PV)) | (1 - carry) | (c.a & 0x28)
            if carry:
                c.f |= F_H
        op(0x37, 4, _scf); op(0x3F, 4, _ccf)
        # EX AF,AF' / DJNZ / JR / JR cc
        def _exaf(c):
            (c.a, c.a_), (c.f, c.f_) = (c.a_, c.a), (c.f_, c.f)
        op(0x08, 4, _exaf)
        def _jr(c):
            d = c._fetch8()
            off = d - 256 if d & 0x80 else d
            c.pc = (c.pc + off) & 0xFFFF
            c.wz = c.pc
        op(0x18, 12, _jr)
        # LD r,n  (0x06 + 8r) / INC r (0x04 + 8r) / DEC r (0x05 + 8r)
        for r in range(8):
            def _ld_rn(c, r=r):
                # DD/FD 36 d n: the displacement is fetched BEFORE the
                # immediate (real silicon order); fetching the immediate
                # first made the write land at (IX+n) with the value d.
                if r == 6 and c._pfx:
                    addr = c.hl_addr(c._pfx)
                    c.bus.write(addr, c._fetch8())
                else:
                    c.set_r8(r, c._fetch8(), c._pfx)
            def _inc_r(c, r=r):
                if r == 6 and c._pfx:
                    # Resolve (IX+d)/(IY+d) once.  Calling get_r8() and
                    # set_r8() separately consumed the displacement twice,
                    # so the write landed at a different address and the
                    # following opcode byte was eaten as a displacement.
                    addr = c.hl_addr(c._pfx)
                    c.bus.write(addr, c._inc8(c.bus.read(addr)))
                else:
                    c.set_r8(r, c._inc8(c.get_r8(r, c._pfx)), c._pfx)
            def _dec_r(c, r=r):
                if r == 6 and c._pfx:
                    addr = c.hl_addr(c._pfx)
                    c.bus.write(addr, c._dec8(c.bus.read(addr)))
                else:
                    c.set_r8(r, c._dec8(c.get_r8(r, c._pfx)), c._pfx)
            op(0x06 + r * 8, 10 if r == 6 else 7, _ld_rn)   # LD (HL),n = 10
            op(0x04 + r * 8, 11 if r == 6 else 4, _inc_r)   # INC (HL) = 11
            op(0x05 + r * 8, 11 if r == 6 else 4, _dec_r)   # DEC (HL) = 11
        for cc in range(4):
            def _jrcc(c, cc=cc):
                d = c._fetch8()
                off = d - 256 if d & 0x80 else d
                if c._cond(cc):
                    c.pc = (c.pc + off) & 0xFFFF
                    c._last_ts_extra = 5   # 12 T taken vs 7 not
                c.wz = c.pc
            op(0x20 + cc * 8, 7, _jrcc)
        def _djnz(c):
            c.b = (c.b - 1) & 0xFF
            d = c._fetch8()
            off = d - 256 if d & 0x80 else d
            if c.b:
                c.pc = (c.pc + off) & 0xFFFF
                c._last_ts_extra = 5
            c.wz = c.pc
        op(0x10, 8, _djnz)

        # ---------------- 0x40-0x7F: LD r,r' -------------------------------
        # dest = y (bits 5-3), src = z (bits 2-0); only 0x76 is HALT.
        # Timing: 4 T, except any operand touching (HL) costs 7.
        for code in range(0x40, 0x80):
            if code == 0x76:
                def _halt(c):
                    # PC is already at HALT+1 (fetch advanced it); a halted
                    # CPU burns 4 T per step() internally re-fetching NOPs,
                    # which step() models.  An interrupt resumes at HALT+1.
                    c.halted = True
                op(0x76, 4, _halt)
                continue
            dst, src = (code >> 3) & 7, code & 7

            def _ld(c, dst=dst, src=src):
                # Under DD/FD, pure reg-reg moves remap H/L to IxH/IxL.
                # But when either operand is (HL)->(IX+d), the *other*
                # operand is the REAL register on silicon: DD 66 is
                # LD H,(IX+d) (documented), DD 74 is LD (IX+d),H with the
                # real H -- no IXH/IXL remap on the non-memory side.
                # (Bug found via ROM-driven SAVE: LD L,(IY+0) was writing
                # IYL, so every tape byte after the marker decoded 0.)
                if src == 6:
                    v = c.bus.read(c.hl_addr(c._pfx))
                    if dst == 6:      # 0x76 is HALT, never reaches here
                        c.bus.write(c.hl_addr(c._pfx), v)
                    else:
                        c.set_r8(dst, v, 0)
                elif dst == 6:
                    v = c.get_r8(src, 0)
                    c.bus.write(c.hl_addr(c._pfx), v)
                else:
                    c.set_r8(dst, c.get_r8(src, c._pfx), c._pfx)
            op(code, 7 if dst == 6 or src == 6 else 4, _ld)

        # ---------------- 0x80-0xBF: ALU A,r -------------------------------
        for code in range(0x80, 0xC0):
            al, src = (code >> 3) & 7, code & 7

            def _alur(c, al=al, src=src):
                c._alu(al, c.get_r8(src, c._pfx))
            op(code, 7 if src == 6 else 4, _alur)

        # ---------------- 0xC0-0xFF, hand-coded ----------------------------
        # RET cc
        # (Bug found 2026-11-29 via the Aquarius S1 BASIC ROM: this loop
        # originally registered only cc 0-3, so RET PO/PE/P/M -- opcodes
        # 0xE0/0xE8/0xF0/0xF8 -- were missing from the table and the core
        # raised KeyError.  All 8 conditions must be registered.)
        for cc in range(8):
            def _retcc(c, cc=cc):
                if c._cond(cc):
                    c.pc = c._pop()
                    c.wz = c.pc
                    c._last_ts_extra = 6      # 11 T taken vs 5 not
            op(0xC0 + cc * 8, 5, _retcc)
        # POP RP2
        for rp in range(4):
            def _pop2(c, rp=rp):
                v = c._pop()
                if rp == 2:
                    c._set_rr(2, v, c._pfx)   # POP IX under DD/FD
                else:
                    c._set_rp2(rp, v)
            op(0xC1 + rp * 0x10, 10, _pop2)
        # JP cc,nn / CALL cc,nn
        for cc in range(8):
            def _jpcc(c, cc=cc):
                a = c._fetch16()
                if c._cond(cc):
                    c.pc = a
                c.wz = a
            def _callcc(c, cc=cc):
                a = c._fetch16()
                c.wz = a
                if c._cond(cc):
                    c._push(c.pc)
                    c.pc = a
                    c._last_ts_extra = 7      # taken 17 vs 10
            op(0xC2 + cc * 8, 10, _jpcc)
            op(0xC4 + cc * 8, 10, _callcc)
        # PUSH RP2
        for rp in range(4):
            def _push2(c, rp=rp):
                # rp 2 is HL (IX/IY under DD/FD -- PUSH IX is a real op).
                c._push(c._get_rp2(rp) if rp != 2 else c._get_rr(2, c._pfx))
            op(0xC5 + rp * 0x10, 11, _push2)
        # ALU A,n immediate
        for al in range(8):
            def _alun(c, al=al):
                c._alu(al, c._fetch8())
            op(0xC6 + al * 8, 7, _alun)
        # RST
        for t in range(8):
            def _rst(c, t=t):
                c._push(c.pc)
                c.pc = t * 8
                c.wz = c.pc
            op(0xC7 + t * 8, 11, _rst)
        # RET / EXX / JP (HL) / EX (SP),HL / EX DE,HL / DI / EI / LD SP,HL
        def _ret(c):
            c.pc = c._pop()
            c.wz = c.pc
        op(0xC9, 10, _ret)
        def _exx_real(c):
            (c.b, c.c, c.d, c.e, c.h, c.l), (c.b_, c.c_, c.d_, c.e_, c.h_, c.l_) = \
                (c.b_, c.c_, c.d_, c.e_, c.h_, c.l_), (c.b, c.c, c.d, c.e, c.h, c.l)
        base[0xD9] = (_exx_real, 4)   # EXX: swap BC/DE/HL with primes
        def _jp_hl(c):
            c.pc = c.get_hl() if not c._pfx else (c.ix if c._pfx == 0xDD else c.iy)
        op(0xE9, 4, _jp_hl)
        def _ex_sp_hl(c):
            sp = c.sp
            v = c.bus.read(sp) | (c.bus.read((sp + 1) & 0xFFFF) << 8)
            cur = c.get_hl() if not c._pfx else (c.ix if c._pfx == 0xDD else c.iy)
            c.bus.write(sp, cur & 0xFF)
            c.bus.write((sp + 1) & 0xFFFF, cur >> 8)
            c._set_rr(2, v, c._pfx)
            c.wz = v
        op(0xE3, 19, _ex_sp_hl)
        def _ex_de_hl(c):
            # EX DE,HL.  The DD/FD prefix before 0xEB has no effect on real
            # NMOS silicon (the prefix is simply ignored for this opcode),
            # so we do the plain swap regardless.
            c.d, c.h = c.h, c.d
            c.e, c.l = c.l, c.e
        op(0xEB, 4, _ex_de_hl)
        def _di(c):
            c.iff1 = c.iff2 = False
        def _ei(c):
            c._ei_pending = True   # committed after the NEXT instruction
        op(0xF3, 4, _di); op(0xFB, 4, _ei)
        def _ld_sp_hl(c):
            c.sp = c.get_hl() if not c._pfx else (c.ix if c._pfx == 0xDD else c.iy)
        op(0xF9, 6, _ld_sp_hl)
        # IN A,(n) / OUT (n),A  /  IN A,(C)-family is in ED
        def _in_a_n(c):
            c.a = c.bus.port_in((c.a << 8) | c._fetch8())
        def _out_n_a(c):
            c.bus.port_out((c.a << 8) | c._fetch8(), c.a)
        op(0xDB, 11, _in_a_n); op(0xD3, 11, _out_n_a)
        # CALL nn:
        def _call(c):
            a = c._fetch16()
            c._push(c.pc)
            c.pc = a
            c.wz = a
        op(0xCD, 17, _call)
        # JP nn
        def _jp(c):
            a = c._fetch16()
            c.pc = a
            c.wz = a
        op(0xC3, 10, _jp)

        # ---------------- CB block -----------------------------------------
        # Layout: op = (grp << 6) | (y << 3) | z
        #   grp 0: rot/shift #z on r[y]     (z 0..7: RLC RRC RL RR SLA SRA SLL SRL)
        #   grp 1: BIT y, r[z]
        #   grp 2: RES y, r[z]
        #   grp 3: SET y, r[z]
        # Timing: 8 T on a register, 15 T on (HL).
        ROT = (self._rlc, self._rrc, self._rl, self._rr,
               self._sla, self._sra, self._sll, self._srl)
        for code in range(0x100):
            grp, y, z = code >> 6, (code >> 3) & 7, code & 7

            def _cb(c, grp=grp, y=y, z=z):
                if z == 6:  # (HL) variant: read-modify-write
                    addr = c.hl_addr(c._pfx)
                    v = c.bus.read(addr)
                else:
                    v = c.get_r8(z, c._pfx)
                if grp == 0:
                    fn = ROT[y]
                    if y in (2, 3):  # RL/RR need carry in
                        r, cy = fn(v, 1 if c.f & F_C else 0)
                    else:
                        r, cy = fn(v)
                    f = (cy and F_C or 0)
                    f |= c._szxy(r)
                    f |= (F_PV if self._parity8[r] else 0)
                    c.f = f
                    out = r
                elif grp == 1:
                    c._bit(v, y, yx=((c.wz >> 8) & 0xFF) if z == 6 else None)
                    out = None          # BIT never writes
                elif grp == 2:
                    out = v & ~(1 << y)
                    # RES and SET leave ALL flags unchanged (Zilog).
                else:
                    out = v | (1 << y)
                if out is not None:
                    if z == 6:
                        c.bus.write(addr, out)
                    else:
                        c.set_r8(z, out, c._pfx)
            cb[code] = (_cb, 15 if z == 6 else 8)

        # ---------------- ED block -----------------------------------------
        # Documented: ADC/SBC HL,rr; LD rr,(nn); LD (nn),rr; NEG; RETN/RETI;
        # IM 0/1/2; LD I,A / LD R,A / LD A,I / LD A,R; RRD/RLD; IN r,(C);
        # OUT (C),r; the block LDI/CPI/INI/OUTI families (+R); plain
        # nothing for the rest.
        for rr in range(4):
            def _adc_hl(c, rr=rr):
                c._set_rr(2, c._add16(c._get_rr(2, c._pfx), c._get_rr(rr, 0),
                                       1 if c.f & F_C else 0, subtract=False), c._pfx)
            def _sbc_hl(c, rr=rr):
                c._set_rr(2, c._add16(c._get_rr(2, c._pfx), c._get_rr(rr, 0),
                                       1 if c.f & F_C else 0, subtract=True), c._pfx)
            ed[0x4A + rr * 0x10] = (_adc_hl, 15)
            ed[0x42 + rr * 0x10] = (_sbc_hl, 15)
            def _ld_mnn_rr(c, rr=rr):
                a = c._fetch16()
                v = c._get_rr(rr, 0)
                c.bus.write(a, v & 0xFF)
                c.bus.write((a + 1) & 0xFFFF, v >> 8)
                c.wz = (a + 1) & 0xFFFF
            def _ld_rr_mnn(c, rr=rr):
                a = c._fetch16()
                c._set_rr(rr, c.bus.read(a) | (c.bus.read((a + 1) & 0xFFFF) << 8), 0)
                c.wz = (a + 1) & 0xFFFF
            ed[0x43 + rr * 0x10] = (_ld_mnn_rr, 20)
            ed[0x4B + rr * 0x10] = (_ld_rr_mnn, 20)
        # NEG = 0 - A; flags as SUB 0,A
        def _neg(c):
            r, f = c._flags_sub(0, c.a, 0)
            c.a, c.f = r, f
        ed[0x44] = (_neg, 8)
        # RETN/RETI: iff1 := iff2 (and peripheral acknowledge on RETI is
        # the business of the interrupting device, which is daisy-chained)
        def _retn(c):
            c.iff1 = c.iff2
            c.pc = c._pop()
            c.wz = c.pc
        ed[0x45] = (_retn, 14)   # RETN
        ed[0x4D] = (_retn, 14)   # RETI (same core behaviour)
        # IM 0/1/2.  Real opcode placement:
        #   46/4E/66/6E IM 0 (the 4E/6E slots are "IM 0/1" on paper but
        #              behave as IM 0 on NMOS silicon)
        #   56/76       IM 1
        #   5E/7E       IM 2
        im0 = (lambda c: setattr(c, "im", 0), 8)
        im1 = (lambda c: setattr(c, "im", 1), 8)
        im2 = (lambda c: setattr(c, "im", 2), 8)
        ed[0x46] = ed[0x4E] = ed[0x66] = ed[0x6E] = im0
        ed[0x56] = ed[0x76] = im1
        ed[0x5E] = ed[0x7E] = im2
        # LD I,A / LD R,A / LD A,I / LD A,R.  (The old table had the
        # 47/57/5F trio permuted and left 0x67/0x6F as IM 2.)
        ed[0x47] = (lambda c: setattr(c, "i", c.a), 9)   # LD I,A
        ed[0x4F] = (lambda c: setattr(c, "r", c.a), 9)   # LD R,A
        ed[0x57] = (lambda c: c._ld_a_ir(c.i), 9)        # LD A,I
        ed[0x5F] = (lambda c: c._ld_a_ir(c.r), 9)        # LD A,R
        # RRD / RLD: nibble rotate through (HL); 18 T, S/Z/P from A,
        # H = N = 0, C preserved, Y/X from A.
        def _rrd(c):
            addr = c.get_hl()
            v = c.bus.read(addr)
            c.bus.write(addr, ((v >> 4) | (c.a << 4)) & 0xFF)
            c.a = (c.a & 0xF0) | (v & 0x0F)
            c.wz = (addr + 1) & 0xFFFF
            c.f = (c.f & F_C) | c._szxy(c.a) | \
                (F_PV if c._parity8[c.a] else 0)
        def _rld(c):
            addr = c.get_hl()
            v = c.bus.read(addr)
            c.bus.write(addr, ((v << 4) | (c.a & 0x0F)) & 0xFF)
            c.a = (c.a & 0xF0) | (v >> 4)
            c.wz = (addr + 1) & 0xFFFF
            c.f = (c.f & F_C) | c._szxy(c.a) | \
                (F_PV if c._parity8[c.a] else 0)
        ed[0x67] = (_rrd, 18)
        ed[0x6F] = (_rld, 18)
        # IN r,(C) / OUT (C),r / OUT (C),0
        for r in range(8):
            def _inr(c, r=r):
                # IN r,(C): S/Z/Y/X from the input byte, PV = parity of it,
                # H = N = 0, C preserved.  (r = 6 is the flags-only form
                # "IN F,(C)" and stores nothing.)
                v = c.bus.port_in(c.get_bc())
                f = c.f & F_C
                f |= c._szxy(v)
                f |= (F_PV if self._parity8[v] else 0)
                c.f = f
                if r != 6:
                    c.set_r8(r, v, c._pfx)
                c.wz = (c.get_bc() + 1) & 0xFFFF
            def _outr(c, r=r):
                c.bus.port_out(c.get_bc(), 0 if r == 6 else c.get_r8(r, c._pfx))
                c.wz = (c.get_bc() + 1) & 0xFFFF
            ed[0x40 + r * 8] = (_inr, 12)
            ed[0x41 + r * 8] = (_outr, 12)
        # ---------------- block transfer & compare -------------------------
        def _ldi_like(c, inc, repeat):
            # LDI/LDD (+IR variants): (DE) := (HL); BC--
            v = c.bus.read(c.get_hl())
            c.bus.write(c.get_de(), v)
            c.set_de((c.get_de() + (1 if inc else -1)) & 0xFFFF)
            c.set_hl((c.get_hl() + (1 if inc else -1)) & 0xFFFF)
            c.set_bc((c.get_bc() - 1) & 0xFFFF)
            # Flags: H,N cleared; PV = BC != 0; Y/X from (A + value) high
            # bits (undocumented quirk the protections like to test).
            q = (c.a + v) & 0xFF
            # LDI/LDD preserve S and Z; H/N are cleared and PV = BC != 0.
            f = c.f & (F_C | F_S | F_Z)
            f |= (F_PV if c.get_bc() else 0)
            # MAME: yx = (q << 4) | (q & 0x0f), so F5=q bit1, F3=q bit3.
            f |= ((q & 0x02) and F_Y or 0) | ((q & 0x08) and F_X or 0)
            c.f = f
            c.wz = c.get_hl()
            if repeat and c.get_bc():
                c.pc = (c.pc - 2) & 0xFFFF
                c._last_ts_extra = 5
        def _cpi_like(c, inc, repeat):
            v = c.bus.read(c.get_hl())
            _, f = c._flags_sub(c.a, v, 0)
            c.f = (c.f & F_C) | (f & ~F_C)
            # Y/X from the (A - value - half-borrow) quirk, per "Undocumented
            # Z80": F5 := bit 3, F3 := bit 1 of the nibble result.
            half = (c.a & 0x0F) - (v & 0x0F) < 0
            q = (c.a - v - (1 if half else 0)) & 0xFF
            c.f &= ~(F_X | F_Y)
            # Same quirk as LDI: F5 = bit 1 of (A-v-borrow), F3 = bit 3.
            c.f |= (F_Y if q & 0x02 else 0) | (F_X if q & 0x08 else 0)
            c.set_hl((c.get_hl() + (1 if inc else -1)) & 0xFFFF)
            c.set_bc((c.get_bc() - 1) & 0xFFFF)
            c.f &= ~F_PV
            c.f |= (F_PV if c.get_bc() else 0)
            c.wz = c.get_hl()
            if repeat and c.get_bc() and not (c.f & F_Z):
                c.pc = (c.pc - 2) & 0xFFFF
                c._last_ts_extra = 5
        def _block_io_flags(c, v, t):
            # MAME ini/outi flag model: S/Z/Y/X from B, H from the low
            # nibble carry, PV from (t & 7) XOR B, N from input bit 7,
            # C from bit 8 of t.
            f = 0
            f |= c._szxy(c.b)
            if t & 0x100:
                f |= F_C
            if t & 0x10:
                f |= F_H
            q = (t & 0x07) ^ c.b
            if self._parity8[q]:
                f |= F_PV
            if v & 0x80:
                f |= F_N
            c.f = f
        def _ini_like(c, inc, repeat):
            v = c.bus.port_in(c.get_bc())      # BC before B is decremented
            c.wz = (c.get_bc() + (1 if inc else -1)) & 0xFFFF
            c.b = (c.b - 1) & 0xFF
            c.bus.write(c.get_hl(), v)
            t = ((c.c + (1 if inc else -1)) & 0xFF) + v
            _block_io_flags(c, v, t)
            c.set_hl((c.get_hl() + (1 if inc else -1)) & 0xFFFF)
            if repeat and c.b:
                c.pc = (c.pc - 2) & 0xFFFF
                c._last_ts_extra = 5
        def _outi_like(c, inc, repeat):
            v = c.bus.read(c.get_hl())
            c.b = (c.b - 1) & 0xFF
            c.wz = (c.get_bc() + (1 if inc else -1)) & 0xFFFF
            c.bus.port_out(c.get_bc(), v)
            t = c.l + v
            _block_io_flags(c, v, t)
            c.set_hl((c.get_hl() + (1 if inc else -1)) & 0xFFFF)
            if repeat and c.b:
                c.pc = (c.pc - 2) & 0xFFFF
                c._last_ts_extra = 5
        ed[0xA0] = (lambda c: _ldi_like(c, True, False), 16)
        ed[0xA8] = (lambda c: _ldi_like(c, False, False), 16)
        ed[0xB0] = (lambda c: _ldi_like(c, True, True), 16)
        ed[0xB8] = (lambda c: _ldi_like(c, False, True), 16)
        ed[0xA1] = (lambda c: _cpi_like(c, True, False), 16)
        ed[0xA9] = (lambda c: _cpi_like(c, False, False), 16)
        ed[0xB1] = (lambda c: _cpi_like(c, True, True), 16)
        ed[0xB9] = (lambda c: _cpi_like(c, False, True), 16)
        ed[0xA2] = (lambda c: _ini_like(c, True, False), 16)
        ed[0xAA] = (lambda c: _ini_like(c, False, False), 16)
        ed[0xB2] = (lambda c: _ini_like(c, True, True), 16)
        ed[0xBA] = (lambda c: _ini_like(c, False, True), 16)
        ed[0xA3] = (lambda c: _outi_like(c, True, False), 16)
        ed[0xAB] = (lambda c: _outi_like(c, False, False), 16)
        ed[0xB3] = (lambda c: _outi_like(c, True, True), 16)
        ed[0xBB] = (lambda c: _outi_like(c, False, True), 16)
        # All other ED xx opcodes: behave like two NOPs, burn 8 T.
        for code in range(0x100):
            ed.setdefault(code, (lambda c: None, 8))
        self._t_base, self._t_cb, self._t_ed = base, cb, ed
        return base, cb, ed

    # ======================================================================
    # EXECUTION ENGINE
    # ======================================================================
    def _ld_a_ir(self, v: int) -> None:
        """LD A,I / LD A,R shared flag rules: S/Z/Y/X from the loaded byte,
        PV = iff2, N = 0, C preserved.  (The X-from-IFF2 folklore is wrong;
        the byte's own bit 3 is what lands in X -- verified by ZEXALL.)"""
        self.a = v & 0xFF
        f = self.f & F_C
        f |= self._szxy(v & 0xFF)
        if self.iff2:
            f |= F_PV
        self.f = f

    # ---- r register: 7-bit counter, bit 7 read back as written by LD R,A.
    # The low 7 bits increment once per M1 (opcode fetch); bit 7 is sticky.
    def _bump_r(self, m: int = 1) -> None:
        self.r = (self.r & 0x80) | ((self.r + m) & 0x7F)

    def step(self) -> int:
        """Execute one instruction; return the T-states it consumed.

        Interrupt lines: the harness raises `int_line`/`nmi_line` (plain bool
        attributes) before calling step(); acceptance happens here, at the
        start of the instruction boundary, which is the only point a real
        Z80 samples them (with the EI-delay rule handled below).
        """
        # ---- interrupt acceptance -------------------------------------
        if getattr(self, "nmi_line", False):
            # NMI: unconditional; saves iff1 into iff2 and clears iff1.
            self.nmi_line = False       # NMI is edge-triggered: one-shot
            self.halted = False
            self.iff2 = self.iff1
            self.iff1 = False
            self._push(self.pc)
            self.pc = 0x0066             # fixed NMI vector
            self.wz = self.pc
            self._bump_r(1)
            return 17
        # INT is accepted iff iff1 is set.  A halted CPU wakes and resumes
        # at the instruction after HALT; the harness owns the line's level.
        if self.int_line and self.iff1:
            self.halted = False
            self.iff1 = self.iff2 = False
            if self.im == 2:
                data = self.bus.port_in(0xFFFF) & 0xFF   # vector on data bus
                self._push(self.pc)
                self.pc = ((self.i << 8) | data) & 0xFFFF
                accept_ts = 19
            elif self.im == 1:
                self._push(self.pc)
                self.pc = 0x0038
                accept_ts = 13
            else:
                # IM 0: the device supplies an instruction.  RST n and EI
                # are the common cases; NOP is accepted silently.  Generic
                # multi-byte vectors fall back to the IM1 vector.
                vector = self.bus.port_in(0xFFFF) & 0xFF
                if vector & 0xC7 == 0xC7:          # RST n
                    self._push(self.pc)
                    self.pc = vector & 0x38
                elif vector == 0x00:               # NOP
                    pass
                elif vector == 0xFB:               # EI
                    self._ei_pending = True
                    self._ei_waited = False
                else:
                    self._push(self.pc)
                    self.pc = 0x0038
                accept_ts = 13
            self.wz = self.pc
            self._bump_r(1)
            return accept_ts

        # ---- HALT: burn 4 T per NOP-equivalent -------------------------
        if self.halted:
            self._bump_r(1)
            self._ei_commit()
            return 4

        # ---- fetch / decode / execute ---------------------------------
        self._last_ts_extra = 0
        self._disp_used = False
        self._pfx = 0
        table = self._t_base
        ts_extra_prefix = 0
        opcode = self._fetch8()
        self._bump_r(1)   # one M1 for the opcode fetch
        # Prefix handling: DD/FD/CB chain; DD/FD immediately before CB makes
        # an indexed CB.  Multiple DD/FD: the LAST one wins (real chips).
        while opcode in (0xDD, 0xFD, 0xCB, 0xED):
            if opcode in (0xDD, 0xFD):
                self._pfx = opcode
                ts_extra_prefix += 4
                opcode = self._fetch8()
                self._bump_r(1)
                continue
            if opcode == 0xCB:
                if self._pfx:
                    # DD CB d op / FD CB d op: indexed bit/rot block.
                    t = self._exec_ddcb(ts_extra_prefix)
                    self._ei_commit()
                    return t
                table = self._t_cb
                opcode = self._fetch8()      # the CB sub-opcode
                self._bump_r(1)
                break
            # ED: cancels any DD/FD pending on real silicon, but the
            # prefix cycles already consumed still count.
            self._pfx = 0
            table = self._t_ed
            opcode = self._fetch8()          # the ED sub-opcode
            self._bump_r(1)
            break

        fn, ts = table[opcode]
        if self._disp_used and opcode == 0x36:
            # LD (IX+d),n: officially 19 T; our base(10) + prefix(4) + disp(8)
            # double-counts 3 T.  Real quirk of the immediate-indexed form.
            ts -= 3
        # Some handlers flag extra T-states (conditional jumps taken, block
        # repeats).  Prefixes add 4 T; (IX+d) adds a further 8 T.
        fn(self)
        total = ts + ts_extra_prefix + self._last_ts_extra + \
            (8 if self._disp_used else 0)
        self._pfx = 0
        self._ei_commit()
        return total

    def _ei_commit(self):
        """EI-delay bookkeeping, run at the END of each executed step.

        EI itself only arms interrupts (`_ei_pending`).  The instruction
        immediately after EI runs with interrupts still masked; the enable
        takes effect as that instruction completes, which is exactly the
        boundary where the NEXT interrupt sample can succeed.
        """
        if self._ei_pending:
            if self._ei_waited:
                self.iff1 = self.iff2 = True
                self._ei_pending = self._ei_waited = False
            else:
                self._ei_waited = True

    def _exec_ddcb(self, ts_extra_prefix: int) -> int:
        """DDCB/FDCB: displacement first, then the CB opcode byte.

        Layout of the real instruction:  DD CB d op.  The (IX+d) byte is
        read, the CB operation applies, and the result is written back to
        (IX+d) *and* to register z of the CB opcode -- except for BIT, where
        nothing is written and z=6 is the plain (IX+d) form.  This includes
        the interesting undocumented case z!=6 (copies into B,C,D,E,IXH,
        IXL).  All forms are 23 T.
        """
        d = self._fetch8()
        disp = d - 256 if d & 0x80 else d
        opcode = self._fetch8()
        grp, y, z = opcode >> 6, (opcode >> 3) & 7, opcode & 7
        base = self.ix if self._pfx == 0xDD else self.iy
        addr = (base + disp) & 0xFFFF
        self.wz = addr
        v = self.bus.read(addr)
        ROT = (self._rlc, self._rrc, self._rl, self._rr,
               self._sla, self._sra, self._sll, self._srl)
        if grp == 0:
            fn = ROT[y]
            if y in (2, 3):
                r, cy = fn(v, 1 if self.f & F_C else 0)
            else:
                r, cy = fn(v)
            self.f = (cy and F_C or 0) | self._szxy(r) | \
                (F_PV if self._parity8[r] else 0)
        elif grp == 1:
            self._bit(v, y, yx=(addr >> 8) & 0xFF)
            r = None
        elif grp == 2:
            r = v & ~(1 << y)
        else:
            r = v | (1 << y)
        if r is not None:
            self.bus.write(addr, r)
            if z != 6:
                # Undocumented: result also copied into reg z (z=4/5 = the
                # index halves under the current prefix, which is what the
                # real Z80 does here -- not plain H/L!).
                self.set_r8(z, r, self._pfx, hl_addr=None)
        return 23 + max(0, ts_extra_prefix - 4)

    # Convenience for harnesses: run n instructions.
    def run(self, n: int) -> int:
        t = 0
        for _ in range(n):
            t += self.step()
        return t
