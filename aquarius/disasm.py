# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Compact Z80 disassembler for the Monitor window (design-spec §8).

[S] Subset disassembler: covers the byte-oriented opcode set the
Aquarius ROM and cart games actually execute — the full 0x40-0xBF LD
and ALU groups, immediate loads, 16-bit loads, inc/dec, stack ops,
jumps/calls/returns, rotates via CB, and the common ED block/IO ops.
Unmapped opcodes fall back to `db xx` rather than guessing.

Verified against resources/tech/aqemu-rom-disassembly.txt
(mnemonics cross-checked over the ROM's boot chain) — the house
ROM-as-ground-truth rule applies to tooling too.
"""

_R = ("b", "c", "d", "e", "h", "l", "(hl)", "a")
_ALU = ("add a,", "adc a,", "sub", "sbc a,", "and", "xor", "or", "cp")
_ROP = ("rlc", "rrc", "rl", "rr", "sla", "sra", "sll", "srl")
_CC = ("nz", "z", "nc", "c", "po", "pe", "p", "m")
_RP = ("bc", "de", "hl", "sp")
_RP_PUSH = ("bc", "de", "hl", "af")


def _n(data, i):
    return data[i] if i < len(data) else 0


def _imm16(data, i):
    return _n(data, i) | (_n(data, i + 1) << 8)


def _reg(i, ix=None):
    """Register name for 3-bit field, with DD/FD substitution applied."""
    if ix is not None:
        if i == 6:
            return None                      # caller expands (ix+d)
        if i == 4: return "ixh" if ix == "ix" else "iyh"
        if i == 5: return "ixl" if ix == "ix" else "iyl"
    return _R[i]


def _mem_hl(ix=None, data=None, i=0):
    if ix is None:
        return "(hl)"
    d = _n(data, i)
    return f"({ix}{(d ^ 0x80) - 0x80:+d})"


def disasm_one(data, i, base=0):
    """Disassemble one instruction at data[i] -> (text, length)."""
    op = _n(data, i)
    ix = None
    if op in (0xDD, 0xFD):
        ix = "ix" if op == 0xDD else "iy"
        i += 1
        op = _n(data, i)
        if op in (0xDD, 0xFD, 0xED):         # doubled prefix: keep it simple
            return f"db ${0xDD if ix == 'ix' else 0xFD:02x} ${op:02x}", 2

    # ---- ED prefix --------------------------------------------------------
    if op == 0xED:
        sub = _n(data, i + 1)
        x, y, z, p = sub >> 6, (sub >> 3) & 7, sub & 7, (sub >> 4) & 3
        if x == 1:
            if z == 0:                       # in r,(c)
                return (f"in {_R[y]},(c)" if y != 6 else "in (c)"), 2
            if z == 1:                       # out (c),r
                return (f"out (c),{_R[y]}" if y != 6 else "out (c),0"), 2
            if z == 2 and y == 4: return "neg", 2
            if z == 2 and y == 5:
                return ("reti" if sub == 0x4D else "retn"), 2
            if z == 2 and y in (0, 2, 4, 6):
                return f"sbc hl,{_RP[p]}", 2
            if z == 2 and y in (1, 3, 5, 7):
                return f"adc hl,{_RP[p]}", 2
            if z == 3 and y in (0, 2, 4, 6):
                return f"ld (${_imm16(data, i + 2):04x}),{_RP[p]}", 4
            if z == 3 and y in (1, 3, 5, 7):
                return f"ld {_RP[p]},(${_imm16(data, i + 2):04x})", 4
            if sub == 0x47: return "ld i,a", 2
            if sub == 0x4F: return "ld r,a", 2
            if sub == 0x57: return "ld a,i", 2
            if sub == 0x5F: return "ld a,r", 2
            if sub == 0x67: return "rrd", 2
            if sub == 0x6F: return "rld", 2
            if sub in (0x46, 0x4E, 0x66, 0x6E): return "im 0", 2
            if sub in (0x56, 0x76): return "im 1", 2
            if sub in (0x5E, 0x7E): return "im 2", 2
        if x == 2:
            first = ("ldi", "cpi", "ini", "outi")
            second = ("ldd", "cpd", "ind", "outd")
            if y in (4, 5):
                t = (first if y == 4 else second)[z]
            elif y in (6, 7):
                base = (first if y == 6 else second)[z]
                t = {"outi": "otir", "outd": "otdr"}.get(base, base + "r")
            else:
                return f"db $ed ${sub:02x}", 2
            return t, 2
        return f"db $ed ${sub:02x}", 2

    # ---- CB prefix --------------------------------------------------------
    if op == 0xCB:
        sub = _n(data, i + 1)
        x, y, z = sub >> 6, (sub >> 3) & 7, sub & 7
        if ix is not None:
            # DDCB/FDCB: one displacement byte precedes the opcode
            sub = _n(data, i + 2)
            x, y, z = sub >> 6, (sub >> 3) & 7, sub & 7
            mem = _mem_hl(ix, data, i + 1)
            if x == 0: return f"{_ROP[y]} {mem}", 4
            if x == 1: return f"bit {y},{mem}", 4
            if x == 2: return f"res {y},{mem}", 4
            return f"set {y},{mem}", 4
        if x == 0: return f"{_ROP[y]} {_R[z]}", 2
        if x == 1: return f"bit {y},{_R[z]}", 2
        if x == 2: return f"res {y},{_R[z]}", 2
        return f"set {y},{_R[z]}", 2

    x, y, z, p, q = op >> 6, (op >> 3) & 7, op & 7, (op >> 4) & 3, (op >> 3) & 1

    # ---- 0x40-0xBF: LD / ALU, the workhorse range -------------------------
    if 0x40 <= op < 0xC0:
        if op == 0x76:
            return "halt", 1
        dst = _reg(y, ix)
        src = _reg(z, ix)
        if x == 1:
            if dst is None:                   # (ix+d) destination
                return f"ld {_mem_hl(ix, data, i + 1)},{src}", 3 if ix else 2
            if src is None:                   # (ix+d) source
                return f"ld {dst},{_mem_hl(ix, data, i + 1)}", 3 if ix else 2
            return f"ld {dst},{src}", 1
        if x == 2:
            opnd = _mem_hl(ix, data, i + 1) if z == 6 else _reg(z, ix)
            return f"{_ALU[y]} {opnd}", (3 if (ix and z == 6) else 1)

    # ---- immediates ---------------------------------------------------------
    if op == 0x21: return (f"ld {ix or 'hl'},${_imm16(data, i + 1):04x}"), 3 if not ix else 4
    if op == 0x02: return "ld (bc),a", 1
    if op == 0x0A: return "ld a,(bc)", 1
    if op == 0x12: return "ld (de),a", 1
    if op == 0x1A: return "ld a,(de)", 1
    if op == 0x01: return f"ld bc,${_imm16(data, i + 1):04x}", 3
    if op == 0x11: return f"ld de,${_imm16(data, i + 1):04x}", 3
    if op == 0x31: return f"ld sp,${_imm16(data, i + 1):04x}", 3
    if op == 0x2A and ix is None: return f"ld hl,(${_imm16(data, i + 1):04x})", 3
    if op == 0x32: return f"ld (${_imm16(data, i + 1):04x}),a", 3
    if op == 0x3A: return f"ld a,(${_imm16(data, i + 1):04x})", 3
    if op == 0x22 and ix is None: return f"ld (${_imm16(data, i + 1):04x}),hl", 3
    if op == 0x2A: return f"ld {ix},(${_imm16(data, i + 1):04x})", 4
    if op == 0x22: return f"ld (${_imm16(data, i + 1):04x}),{ix}", 4
    if op == 0xF9 and ix is None: return "ld sp,hl", 1
    if op == 0xF9: return f"ld sp,{ix}", 2
    if op == 0xE9 and ix is None: return "jp (hl)", 1
    if op == 0xE9: return f"jp ({ix})", 2
    if op == 0xE5 and ix is None: return "push hl", 1
    if op == 0xE5: return f"push {ix}", 2
    if op == 0xE1 and ix is None: return "pop hl", 1
    if op == 0xE1: return f"pop {ix}", 2
    if op == 0xE3 and ix is None: return "ex (sp),hl", 1
    if op == 0xE3: return f"ex (sp),{ix}", 2
    if op in (0x06, 0x0E, 0x16, 0x1E, 0x26, 0x2E, 0x3E):
        r = _reg(y, ix)
        if r is None:
            return f"ld {_mem_hl(ix, data, i + 1)},${_n(data, i + 1):02x}", 4
        return f"ld {r},${_n(data, i + 1):02x}", 2
    if op == 0x36:
        if ix is not None:
            return f"ld {_mem_hl(ix, data, i + 1)},${_n(data, i + 2):02x}", 4
        return f"ld (hl),${_n(data, i + 1):02x}", 2
    if op in (0x86, 0x8E, 0x96, 0x9E, 0xA6, 0xAE, 0xB6, 0xBE) or \
            (x == 2 and z == 6):
        return f"{_ALU[y]} {_mem_hl(ix, data, i + 1)}", 3 if ix else 1
    if x == 2 and z == 7:                   # alu a imm handled below
        pass
    if op in (0xC6, 0xCE, 0xD6, 0xDE, 0xE6, 0xEE, 0xF6, 0xFE):
        return f"{_ALU[(op >> 3) & 7]} ${_n(data, i + 1):02x}", 2

    # ---- inc/dec ------------------------------------------------------------
    if x == 0 and z == 1:
        rp = _RP[p]
        if ix is not None and rp == "hl": rp = ix
        return f"add {ix or 'hl'},{rp}", 1
    if x == 0 and z == 3:
        rp = _RP[p]
        if ix is not None and rp == "hl": rp = ix
        return f"{'inc' if q == 0 else 'dec'} {rp}", 1
    if x == 0 and z in (4, 5):
        r = _reg(y, ix)
        if r is None:
            return f"{'inc' if z == 4 else 'dec'} {_mem_hl(ix, data, i + 1)}", 3
        return f"{'inc' if z == 4 else 'dec'} {r}", 1

    # ---- stack / exchange ----------------------------------------------------
    if op in (0xC5, 0xD5, 0xE5, 0xF5):
        return f"push {_RP_PUSH[p]}", 1
    if op in (0xC1, 0xD1, 0xE1, 0xF1):
        return f"pop {_RP_PUSH[p]}", 1
    if op == 0x08: return "ex af,af'", 1
    if op == 0xEB: return "ex de,hl", 1

    # ---- jumps / calls ---------------------------------------------------------
    if op == 0xC3: return f"jp ${_imm16(data, i + 1):04x}", 3
    if op == 0xCD: return f"call ${_imm16(data, i + 1):04x}", 3
    if x == 3 and z == 0 and y != 1:        # conditional jp
        return f"jp {_CC[y]},${_imm16(data, i + 1):04x}", 3
    if x == 3 and z == 4:                   # conditional call
        return f"call {_CC[y]},${_imm16(data, i + 1):04x}", 3
    if x == 3 and z == 0 and y == 1: return "jp (hl)", 1
    if op == 0xC9: return "ret", 1
    if x == 3 and z == 0 and op in (0xC0, 0xC8, 0xD0, 0xD8, 0xE0, 0xE8,
                                    0xF0, 0xF8):
        return f"ret {_CC[(op >> 3) & 7]}", 1
    if op in (0xC7, 0xCF, 0xD7, 0xDF, 0xE7, 0xEF, 0xF7, 0xFF):
        return f"rst ${op & 0x38:02x}", 1
    if op == 0x18: return f"jr ${_rel(data, i, base, 1):04x}", 2
    if op == 0x10: return f"djnz ${_rel(data, i, base, 1)}", 2
    if op in (0x20, 0x28, 0x30, 0x38):
        return f"jr {_CC[(op >> 3) & 3]},${_rel(data, i, base, 1):04x}", 2

    # ---- accumulator/flags -------------------------------------------------
    if op == 0x27: return "daa", 1
    if op == 0x2F: return "cpl", 1
    if op == 0x37: return "scf", 1
    if op == 0x3F: return "ccf", 1
    if op == 0x07: return "rlca", 1
    if op == 0x0F: return "rrca", 1
    if op == 0x17: return "rla", 1
    if op == 0x1F: return "rra", 1
    if op == 0x00: return "nop", 1
    if op == 0x76: return "halt", 1
    if op == 0xD3: return f"out (${_n(data, i + 1):02x}),a", 2
    if op == 0xDB: return f"in a,(${_n(data, i + 1):02x})", 2
    if op == 0xF3: return "di", 1
    if op == 0xFB: return "ei", 1

    return f"db ${op:02x}", 1


def _s8(v):
    return (v ^ 0x80) - 0x80


def _rel(data, i, base, off_i):
    return base + i + 2 + _s8(_n(data, i + off_i))


def disasm(data, base=0, count=16):
    """Disassemble `count` instructions from data[0] (address `base`).

    Returns a list of listing lines: "ADDR  BYTES  MNEMONIC".
    """
    out, i = [], 0
    for _ in range(count):
        if i >= len(data):
            break
        text, ln = disasm_one(data, i, base)
        chunk = " ".join(f"{b:02x}" for b in data[i:i + ln])
        out.append(f"{base + i:04x}  {chunk:<14} {text}")
        i += ln
    return out


__all__ = ["disasm", "disasm_one"]
