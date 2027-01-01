# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Two-pass Z80 assembler for the synthetic Aquarius ROM (Stage 9).

[S] 2026-11-29: original work, written from scratch for this project
(telperion2025/Mattel_Aquarius).  Stdlib only, deterministic, single file.

Design notes (bugs found and fixed during development, kept here so they
are not reintroduced):
  * conditional ret/call/jp stride is 8 (ret $C0+8*i, call $C4+8*i,
    jp $C2+8*i) over CC = nz,z,nc,c,po,pe,p,m
  * 16-bit inc/dec: $03 + $10*i + $08(dec); push/pop: $C5/$C1 + $10*i
  * 8-bit inc/dec: $04 + 8*i + 1(dec) with the r-field index b=0..l=5,
    (hl)=6, a=7  -- `a` is index 7, NOT 6
  * ALU register forms use the _REG8 index too (a = 7)
  * `ld (hl),n` and `ld (nn),a`-style forms must be matched before the
    generic (nn) forms; `ld sp,hl` before rr,nn; `in a,(n)` is DB n,
    `in a,(c)` is ED 78
  * immediates must be encoded from the ORIGINAL operand text (case
    sensitive), so char literals like 'C' are not lowercased to 'c'
  * pass 1 sizes forward references as 0 (_ZeroDict) so two-pass
    assembly works; pass 2 errors on any unknown symbol
  * comment stripping and operand splitting are quote-aware, so
    `';'` and `','` char literals do not confuse the parser
"""

from typing import Dict, List, Optional

__all__ = ["Assembler", "AsmError"]


class AsmError(Exception):
    pass


# ---------------------------------------------------------------------------
# register tables
# ---------------------------------------------------------------------------
_REG8 = ("b", "c", "d", "e", "h", "l", "(hl)", "a")     # r-field order; a = 7
_REG8_PURE = ("b", "c", "d", "e", "h", "l", "a")
_REG16 = ("bc", "de", "hl", "sp")                        # push/pop/inc/dec
_REG16_M = ("bc", "de", "hl", "af")                      # push/pop with af
_CC = ("nz", "z", "nc", "c", "po", "pe", "p", "m")

_SIMPLE = {
    "nop": 0x00, "halt": 0x76, "di": 0xF3, "ei": 0xFB,
    "rlca": 0x07, "rrca": 0x0F, "rla": 0x17, "rra": 0x1F,
    "daa": 0x27, "cpl": 0x2F, "scf": 0x37, "ccf": 0x3F, "exx": 0xD9,
}


class _ZeroDict(dict):
    """Pass-1 label view: unknown labels size as 0 without error."""

    def __missing__(self, key):
        return 0


# ---------------------------------------------------------------------------
# numeric / expression parsing
# ---------------------------------------------------------------------------
def _num(tok: str) -> Optional[int]:
    tok = tok.strip()
    try:
        if tok.startswith("$") and len(tok) > 1:
            return int(tok[1:], 16)
        if tok.startswith("%") and len(tok) > 1:
            return int(tok[1:], 2)
        return int(tok)
    except ValueError:
        return None


class _Atom:
    def eval(self, labels, pc):
        raise NotImplementedError


class _Number(_Atom):
    def __init__(self, v):
        self.v = v

    def eval(self, labels, pc):
        return self.v


class _Pc(_Atom):
    def eval(self, labels, pc):
        return pc


class _Label(_Atom):
    def __init__(self, name):
        self.name = name

    def eval(self, labels, pc):
        for n in (self.name, self.name.lower()):
            try:
                return labels[n]
            except KeyError:
                pass
        raise AsmError("unknown symbol %r" % self.name)


class _BinOp(_Atom):
    def __init__(self, op, lhs, rhs):
        self.op, self.lhs, self.rhs = op, lhs, rhs

    def eval(self, labels, pc):
        a = self.lhs.eval(labels, pc)
        b = self.rhs.eval(labels, pc)
        return a + b if self.op == "+" else a - b


def _char_literal(tok: str) -> Optional[int]:
    """Value of a 'c' / '\\c' / '\\'' char literal token, else None."""
    if len(tok) >= 3 and tok[0] == "'" and tok[-1] == "'":
        q = tok[1:-1]
        if q == "\\'":
            return 0x27
        if q == '\\"':
            return 0x22
        if len(q) == 1:
            return ord(q)
        if len(q) == 2 and q[0] == "\\":
            return ord(q[1])
    return None


def parse_expr(s: str):
    """Recursive-descent parser: expr := term (('+'|'-') term)*."""
    s = s.strip()

    def tokenize(src):
        toks, i = [], 0
        while i < len(src):
            c = src[i]
            if c == "'":
                j = i + 1
                while j < len(src):
                    if src[j] == "\\" and j + 1 < len(src):
                        j += 2
                        continue
                    if src[j] == "'":
                        j += 1
                        break
                    j += 1
                toks.append(src[i:j])
                i = j
            elif c in "+-(),":
                toks.append(c)
                i += 1
            elif c.isspace():
                i += 1
            else:
                j = i
                while j < len(src) and src[j] not in "+-(),":
                    j += 1
                toks.append(src[i:j])
                i = j
        return toks

    toks = tokenize(s)
    pos = [0]

    def peek():
        return toks[pos[0]] if pos[0] < len(toks) else None

    def take():
        t = toks[pos[0]]
        pos[0] += 1
        return t

    def term():
        t = peek()
        if t == "(":
            take()
            e = expr()
            if peek() != ")":
                raise AsmError("missing )")
            take()
            return e
        if t == "+":
            take()
            return term()
        if t == "-":
            take()
            return _BinOp("-", _Number(0), term())
        t = take()
        if t == "$" and (pos[0] >= len(toks) or toks[pos[0]] in "+-(),"):
            return _Pc()
        v = _num(t)
        if v is not None:
            return _Number(v)
        cv = _char_literal(t)
        if cv is not None:
            return _Number(cv)
        if t == "$":
            return _Number(0)
        return _Label(t)

    def expr():
        e = term()
        while peek() in ("+", "-"):
            op = take()
            e = _BinOp(op, e, term())
        return e

    return expr()


def _u8(v, ctx):
    if not -0x100 <= v < 0x100:
        raise AsmError("%s: byte out of range (%d)" % (ctx, v))
    return v & 0xFF


def _u16(v, ctx):
    if not -0x10000 <= v < 0x10000:
        raise AsmError("%s: word out of range (%d)" % (ctx, v))
    return v & 0xFFFF


def _imm8(s, labels, pc, ctx):
    try:
        return _u8(parse_expr(s).eval(labels, pc), ctx)
    except AsmError as e:
        if str(e).startswith("line"):
            raise
        raise AsmError("%s: %s (operand %r)" % (ctx, e, s)) from None


def _imm16(s, labels, pc, ctx):
    try:
        return _u16(parse_expr(s).eval(labels, pc), ctx)
    except AsmError as e:
        if str(e).startswith("line"):
            raise
        raise AsmError("%s: %s (operand %r)" % (ctx, e, s)) from None


# ---------------------------------------------------------------------------
# quote-aware lexing helpers
# ---------------------------------------------------------------------------
def _strip_comment(raw: str) -> str:
    """Drop a ; comment, but never inside quoted strings / char literals."""
    i, n, out = 0, len(raw), []
    while i < n:
        c = raw[i]
        if c in "\"'":
            q = c
            out.append(c)
            i += 1
            while i < n:
                out.append(raw[i])
                if raw[i] == "\\" and i + 1 < n:
                    i += 1
                    out.append(raw[i])
                elif raw[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if c == ";":
            break
        out.append(c)
        i += 1
    return "".join(out)


def _split_operands(rest: str) -> List[str]:
    if not rest:
        return []
    out, depth, cur = [], 0, []
    i, n = 0, len(rest)
    while i < n:
        c = rest[i]
        if c in "\"'":
            q = c
            cur.append(c)
            i += 1
            while i < n:
                cur.append(rest[i])
                if rest[i] == "\\" and i + 1 < n:
                    i += 1
                    cur.append(rest[i])
                elif rest[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        if c == "," and depth == 0:
            out.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append("".join(cur).strip())
    return [x for x in out if x != ""]


def _db_bytes(item: str) -> Optional[List[int]]:
    """Decode one db operand: "str", 'c', escapes, or None (numeric)."""
    if item.startswith("\""):
        q = item[1:-1] if item.endswith("\"") and len(item) > 1 else item[1:]
        out = []
        i = 0
        while i < len(q):
            ch = q[i]
            if ch == "\\" and i + 1 < len(q):
                nxt = q[i + 1]
                ch = {"n": "\n", "r": "\r", "t": "\t", "0": "\x00",
                      "\\": "\\", "\"": '"', "'": "'"}.get(nxt, nxt)
                i += 1
            out.append(ord(ch) & 0xFF)
            i += 1
        return out
    cv = _char_literal(item)
    if cv is not None:
        return [cv]
    return None


# ---------------------------------------------------------------------------
# instruction encoder
# ---------------------------------------------------------------------------
def _enc(op: str, operands: List[str], labels: Dict[str, int], pc: int,
         out: List[int], ctx: str, size_only: bool = False) -> None:

    def E(*vals):
        for v in (vals[0] if isinstance(vals[0], (list, tuple)) else vals):
            out.append(v & 0xFF)

    def imm8(s):
        return _imm8(s, _ZeroDict(labels) if size_only else labels, pc, ctx)

    def imm16(s):
        return _imm16(s, _ZeroDict(labels) if size_only else labels, pc, ctx)

    def rel(s, base):
        v = imm16(s) - (base + 1)
        if not size_only and not -128 <= v <= 127:
            raise AsmError("%s: jr out of range" % ctx)
        return v & 0xFF

    n = len(operands)

    # ---- no-operand ----
    if n == 0 and op in _SIMPLE:
        E(_SIMPLE[op])
        return
    if op == "reti" and n == 0:
        E(0xED, 0x45)
        return

    # ---- djnz / jr ----
    if op == "djnz" and n == 1:
        E(0x10, rel(operands[0], pc + 1))
        return
    if op == "jr" and n >= 1:
        base = pc + 1
        if n == 2:
            cc = operands[0].strip().lower()
            if cc not in _CC:
                raise AsmError("%s: bad condition %r" % (ctx, cc))
            E(0x20 + 8 * _CC.index(cc), rel(operands[1], base))
        else:
            E(0x18, rel(operands[0], base))
        return

    # ---- jp / call ----
    if op == "jp" and n == 2:
        cc = operands[0].strip().lower()
        if cc not in _CC:
            raise AsmError("%s: bad condition %r" % (ctx, cc))
        v = imm16(operands[1])
        E(0xC2 + 8 * _CC.index(cc), v & 0xFF, v >> 8)
        return
    if op == "jp" and n == 1:
        s = operands[0].strip().lower()
        if s == "(hl)":
            E(0xE9)
            return
        if s in _CC:
            raise AsmError("%s: jp %s needs a target" % (ctx, s))
        v = imm16(operands[0])
        E(0xC3, v & 0xFF, v >> 8)
        return
    if op == "call" and n == 2:
        cc = operands[0].strip().lower()
        if cc not in _CC:
            raise AsmError("%s: bad condition %r" % (ctx, cc))
        v = imm16(operands[1])
        E(0xC4 + 8 * _CC.index(cc), v & 0xFF, v >> 8)
        return
    if op == "call" and n == 1:
        v = imm16(operands[0])
        E(0xCD, v & 0xFF, v >> 8)
        return

    # ---- ret ----
    if op == "ret" and n == 0:
        E(0xC9)
        return
    if op == "ret" and n == 1:
        cc = operands[0].strip().lower()
        if cc not in _CC:
            raise AsmError("%s: bad condition %r" % (ctx, cc))
        E(0xC0 + 8 * _CC.index(cc))
        return

    # ---- rst ----
    if op == "rst" and n == 1:
        v = imm8(operands[0])
        if v & 0x07:
            raise AsmError("%s: rst target not multiple of 8" % ctx)
        E(0xC7 | v)
        return

    # ---- in / out ----
    if op == "in" and n == 1 and operands[0].strip().lower() == "(c)":
        E(0xED, 0x78)               # in a,(c)
        return
    if op == "in" and n == 2:
        d, s = (x.strip().lower() for x in operands)
        if d == "a" and s == "(c)":
            E(0xED, 0x78)           # in a,(c)
            return
        if d == "a" and s.startswith("("):
            E(0xDB, imm8(operands[1].strip()[1:-1]))  # in a,(n)
            return
        raise AsmError("%s: bad in" % ctx)
    if op == "out" and n == 2 and operands[0].strip().lower() == "(c)":
        s = operands[1].strip().lower()
        if s != "a":
            raise AsmError("%s: only out (c),a supported" % ctx)
        E(0xED, 0x79)
        return
    if op == "out" and n == 2:
        d, s = (x.strip().lower() for x in operands)
        if d.startswith("(") and s == "a":
            E(0xD3, imm8(operands[0].strip()[1:-1]))
            return
        raise AsmError("%s: bad out" % ctx)

    # ---- inc / dec ----
    if op in ("inc", "dec") and n == 1:
        s = operands[0].strip().lower()
        if s in _REG8:
            E(0x04 + _REG8.index(s) * 8 + (1 if op == "dec" else 0))
            return
        if s == "(hl)":
            E(0x34 if op == "inc" else 0x35)
            return
        if s in _REG16:
            E(0x03 + 0x10 * _REG16.index(s) +
              (0x08 if op == "dec" else 0))
            return
        raise AsmError("%s: bad %s target %r" % (ctx, op, s))

    # ---- push / pop ----
    if op in ("push", "pop") and n == 1:
        s = operands[0].strip().lower()
        if s in _REG16_M:
            E((0xC5 if op == "push" else 0xC1) +
              0x10 * _REG16_M.index(s))
            return
        raise AsmError("%s: bad %s %r" % (ctx, op, s))

    # ---- ex ----
    if op == "ex" and n == 2:
        d, s = (x.strip().lower() for x in operands)
        if d == "de" and s == "hl":
            E(0xEB)
            return
        if d == "(sp)" and s == "hl":
            E(0xE3)
            return
        if d == "af" and s.endswith("'"):
            E(0x08)
            return
        raise AsmError("%s: bad ex" % ctx)

    # ---- ALU ----
    if op in ("add", "adc", "sub", "sbc", "and", "xor", "or", "cp"):
        if op == "add" and n == 2 and operands[0].strip().lower() == "hl":
            s = operands[1].strip().lower()
            if s not in _REG16:
                raise AsmError("%s: add hl supports bc/de/hl/sp" % ctx)
            E(0x09 + 0x10 * _REG16.index(s))
            return
        # 16-bit ADC/SBC HL,rr (ED-prefixed) [S 2026-11-30, Stage 10B-2]
        if op in ("adc", "sbc") and n == 2 and \
                operands[0].strip().lower() == "hl":
            s = operands[1].strip().lower()
            if s not in _REG16:
                raise AsmError("%s: %s hl supports bc/de/hl/sp" % (ctx, op))
            E(0xED)
            E((0x4A if op == "adc" else 0x42) + 0x10 * _REG16.index(s))
            return
        if n == 2 and operands[0].strip().lower() == "a":
            operands = [operands[1]]
            n = 1
        if n == 1:
            orig = operands[0].strip()
            s = orig.lower()
            base = {"add": 0x80, "adc": 0x88, "sub": 0x90, "sbc": 0x98,
                    "and": 0xA0, "xor": 0xA8, "or": 0xB0, "cp": 0xB8}[op]
            if s in _REG8_PURE:
                E(base + _REG8.index(s))     # _REG8 index: a = 7
                return
            if s == "(hl)":
                E(base + 6)
                return
            if s.startswith("("):
                raise AsmError("%s: unsupported memory operand %s" % (ctx, s))
            E(base + 0x46, imm8(orig))
            return
        raise AsmError("%s: bad %s operands" % (ctx, op))

    # ---- ld family ----
    if op == "ld" and n == 2:
        d, s = (x.strip() for x in operands)
        dl, sl = d.lower(), s.lower()
        # sp,hl first
        if dl == "sp" and sl == "hl":
            E(0xF9)
            return
        # rr,nn
        if dl in _REG16 and not sl.startswith("("):
            v = imm16(s)
            E([0x01, 0x11, 0x21, 0x31][_REG16.index(dl)], v & 0xFF, v >> 8)
            return
        # a,(bc)/(de) and reverses
        if dl == "a" and sl in ("(bc)", "(de)"):
            E(0x0A if sl == "(bc)" else 0x1A)
            return
        if dl in ("(bc)", "(de)") and sl == "a":
            E(0x02 if dl == "(bc)" else 0x12)
            return
        # (hl) forms BEFORE generic (nn)
        if dl == "a" and sl == "(hl)":
            E(0x7E)
            return
        if dl == "(hl)" and sl == "a":
            E(0x77)
            return
        if dl in _REG8 and sl == "(hl)":
            E(0x46 + _REG8.index(dl) * 8)
            return
        if dl == "(hl)" and sl in _REG8:
            E(0x70 + _REG8.index(sl))
            return
        if dl == "(hl)":
            E(0x36, imm8(s))
            return
        # a,(nn) / (nn),a
        if dl == "a" and sl.startswith("("):
            v = imm16(sl[1:-1])
            E(0x3A, v & 0xFF, v >> 8)
            return
        if dl.startswith("(") and sl == "a":
            v = imm16(d[1:-1])
            E(0x32, v & 0xFF, v >> 8)
            return
        # rr,(nn) / (nn),rr; hl uses the plain 2A/22 forms, ED for bc/de/sp
        if dl in _REG16 and sl.startswith("("):
            v = imm16(sl[1:-1])
            if dl == "hl":
                E(0x2A, v & 0xFF, v >> 8)
            else:
                E(0xED, {"bc": 0x4B, "de": 0x5B, "sp": 0x7B}[dl],
                  v & 0xFF, v >> 8)
            return
        if dl.startswith("(") and sl in _REG16:
            v = imm16(d[1:-1])
            if sl == "hl":
                E(0x22, v & 0xFF, v >> 8)
            else:
                E(0xED, {"bc": 0x43, "de": 0x53, "sp": 0x73}[sl],
                  v & 0xFF, v >> 8)
            return
        # r,r'
        if dl in _REG8 and sl in _REG8:
            E(0x40 + _REG8.index(dl) * 8 + _REG8.index(sl))
            return
        # r,n
        if dl in _REG8:
            E(0x06 + _REG8.index(dl) * 8, imm8(s))
            return
        raise AsmError("%s: bad ld %s,%s" % (ctx, d, s))

    # ---- CB group ----
    if op in ("rlc", "rrc", "rl", "rr", "sla", "sra", "srl") and n == 1:
        s = operands[0].strip().lower()
        if s not in _REG8:
            raise AsmError("%s: bad %s %s" % (ctx, op, s))
        base = {"rlc": 0x00, "rrc": 0x08, "rl": 0x10, "rr": 0x18,
                "sla": 0x20, "sra": 0x28, "srl": 0x38}[op]
        E(0xCB, base + _REG8.index(s))
        return
    if op in ("bit", "res", "set") and n == 2:
        b = _num(operands[0])
        if b is None or not (0 <= b <= 7):
            raise AsmError("%s: bad %s number %r" % (ctx, op, operands[0]))
        s = operands[1].strip().lower()
        if s not in _REG8:
            raise AsmError("%s: bad %s target %s" % (ctx, op, s))
        base = {"bit": 0x40, "res": 0x80, "set": 0xC0}[op]
        E(0xCB, base + b * 8 + _REG8.index(s))
        return

    # ---- block ops ----
    if op == "ldir" and n == 0:
        E(0xED, 0xB0)
        return
    if op == "lddr" and n == 0:
        E(0xED, 0xB8)
        return
    if op == "ldi" and n == 0:
        E(0xED, 0xA0)
        return
    if op == "neg" and n == 0:          # [C 2026-12-13]
        E(0xED, 0x44)
        return

    raise AsmError("%s: unknown instruction %r" % (ctx, op))


def _instr_size(op, operands, labels, pc, ctx):
    scratch: List[int] = []
    _enc(op, operands, _ZeroDict(labels), pc, scratch, ctx, size_only=True)
    return len(scratch)


# ---------------------------------------------------------------------------
# the assembler proper
# ---------------------------------------------------------------------------
class Assembler:
    def __init__(self, source: str):
        self.source = source
        self.labels: Dict[str, int] = {}

    @staticmethod
    def _lines(source: str):
        for no, raw in enumerate(source.splitlines(), 1):
            line = _strip_comment(raw).strip()
            if line:
                yield no, line

    @staticmethod
    def _label_of(line: str):
        import re as _re
        labels: List[str] = []
        while True:
            m = _re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*", line)
            if m:
                labels.append(m.group(1))
                line = line[m.end():]
                continue
            m = _re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s+[Ee][Qq][Uu]\s+(.*)$",
                          line)
            if m:
                labels.append(m.group(1))
                line = line[m.end(1):].strip()
                return labels, line
            m = _re.match(r"^([A-Za-z_][A-Za-z0-9_]*)$", line)
            if m and m.group(1).lower() not in _MNEMONIC_WORDS:
                labels.append(m.group(1))
                return labels, ""
            return labels, line

    # ---- pass 1 ----
    def _pass1(self) -> Dict[str, int]:
        labels: Dict[str, int] = {}
        pc = 0
        for no, line in self._lines(self.source):
            ctx = "line %d" % no
            lnames, rest = self._label_of(line)
            for name in lnames:
                labels[name] = pc
                labels.setdefault(name.lower(), pc)
            if not rest:
                continue
            parts = rest.split(None, 1)
            op = parts[0].lower()
            argstr = parts[1] if len(parts) > 1 else ""
            if op == "org":
                pc = _imm16(argstr, labels, pc, ctx)
                continue
            if op == "equ":
                if lnames:
                    val = _imm16(argstr, labels, pc, ctx)
                    labels[lnames[-1]] = val
                    labels[lnames[-1].lower()] = val
                continue
            if op in ("db", "defb", "byte"):
                pc += self._db_size(argstr, labels, ctx)
                continue
            if op in ("dw", "defw", "word"):
                pc += 2 * len(_split_operands(argstr))
                continue
            if op in ("ds", "defs"):
                cnt = _imm16(argstr.split(",")[0], labels, pc, ctx)
                pc += cnt
                continue
            operands = _split_operands(argstr)
            pc += _instr_size(op, operands, labels, pc, ctx)
        return labels

    def _db_size(self, argstr, labels, ctx):
        size = 0
        for item in _split_operands(argstr):
            b = _db_bytes(item)
            size += len(b) if b is not None else 1
        return size

    # ---- pass 2 ----
    def assemble(self) -> bytes:
        labels = self._pass1()
        self.labels = labels
        pc = 0
        img = bytearray()
        for no, line in self._lines(self.source):
            ctx = "line %d" % no
            lnames, rest = self._label_of(line)
            if not rest:
                continue
            parts = rest.split(None, 1)
            op = parts[0].lower()
            argstr = parts[1] if len(parts) > 1 else ""
            if op == "org":
                newpc = _imm16(argstr, labels, pc, ctx)
                if newpc < pc:
                    raise AsmError("%s: org went backwards" % ctx)
                img.extend(b"\x00" * (newpc - pc))
                pc = newpc
                continue
            if op == "equ":
                continue
            if op in ("db", "defb", "byte"):
                for item in _split_operands(argstr):
                    b = _db_bytes(item)
                    if b is not None:
                        for v in b:
                            img.append(v)
                            pc += 1
                    else:
                        img.append(_imm8(item, labels, pc, ctx))
                        pc += 1
                continue
            if op in ("dw", "defw", "word"):
                for item in _split_operands(argstr):
                    v = _imm16(item, labels, pc, ctx)
                    img.extend((v & 0xFF, v >> 8))
                    pc += 2
                continue
            if op in ("ds", "defs"):
                cnt = _imm16(argstr.split(",")[0], labels, pc, ctx)
                img.extend(b"\x00" * cnt)
                pc += cnt
                continue
            operands = _split_operands(argstr)
            buf: List[int] = []
            _enc(op, operands, labels, pc, buf, ctx)
            img.extend(buf)
            pc += len(buf)
        return bytes(img)


_MNEMONIC_WORDS = {
    "ld", "jp", "jr", "call", "ret", "reti", "rst", "in", "out",
    "inc", "dec", "push", "pop", "ex", "exx", "add", "adc", "sub", "sbc",
    "and", "xor", "or", "cp", "rlc", "rrc", "rl", "rr", "sla", "sra",
    "srl", "bit", "res", "set", "ldir", "lddr", "ldi", "nop", "halt",
    "di", "ei", "daa", "cpl", "scf", "ccf", "rlca", "rrca", "rla", "rra",
    "neg",   # [C 2026-12-13] was missing: a bare `neg' became a label
    "db", "dw", "ds", "defb", "defw", "defs", "byte", "word", "org", "equ",
}
