# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Aquarius BASIC tokenized program format: token table, detokenizer,
tokenizer (Stage 10A).

The token byte values are the *file format* interface, treated exactly
like the cassette codec timings: pinned empirically against the
locally supplied S2 BASIC ROM (the oracle) running in our own emulator
(2026-11-29 [C], see docs/aquarius/basic-format.md for the probe
method and the verification record), cross-checked with the
keyword-table order in Millar's disassembly.  No code, strings, or
tables are transcribed from the ROMs.

Line record: [link lo][link hi][line# lo][line# hi][body][$00];
`link` is the absolute RAM address of the next line.  Numeric literals
stay ASCII.  Text after REM is stored verbatim (untokenized), as is
text inside quotes.

[S/C 2026-11-29]
"""

from typing import List, Tuple

# ---------------------------------------------------------------------------
# token table: token byte -> keyword text
# ---------------------------------------------------------------------------

TOKENS = {
    0x80: "END", 0x81: "FOR", 0x82: "NEXT", 0x83: "DATA",
    0x84: "INPUT", 0x85: "DIM", 0x86: "READ", 0x87: "LET",
    0x88: "GOTO", 0x89: "RUN", 0x8A: "IF", 0x8B: "RESTORE",
    0x8C: "GOSUB", 0x8D: "RETURN", 0x8E: "REM", 0x8F: "STOP",
    0x90: "ON", 0x91: "LPRINT", 0x92: "COPY", 0x93: "DEF",
    0x94: "POKE", 0x95: "PRINT", 0x96: "CONT", 0x97: "LIST",
    0x98: "LLIST", 0x99: "CLEAR", 0x9A: "CLOAD", 0x9B: "CSAVE",
    0x9C: "PSET", 0x9D: "PRESET", 0x9E: "SOUND", 0x9F: "NEW",
    0xA0: "TAB(", 0xA1: "TO", 0xA2: "FN", 0xA3: "SPC(",
    0xA4: "INKEY$", 0xA5: "THEN", 0xA6: "NOT", 0xA7: "STEP",
    0xA8: "+", 0xA9: "-", 0xAA: "*", 0xAB: "/",
    0xAC: "^", 0xAD: "AND", 0xAE: "OR",
    0xAF: ">", 0xB0: "=", 0xB1: "<",
    0xB2: "SGN", 0xB3: "INT", 0xB4: "ABS", 0xB5: "USR",
    0xB6: "FRE", 0xB7: "LPOS", 0xB8: "POS", 0xB9: "SQR",
    0xBA: "RND", 0xBB: "LOG", 0xBC: "EXP", 0xBD: "COS",
    0xBE: "SIN", 0xBF: "TAN", 0xC0: "ATN", 0xC1: "PEEK",
    0xC2: "LEN", 0xC3: "STR$", 0xC4: "VAL", 0xC5: "ASC",
    0xC6: "CHR$", 0xC7: "LEFT$", 0xC8: "RIGHT$", 0xC9: "MID$",
    0xCA: "POINT",
}
"""Every byte verified empirically against the S2 oracle 2026-11-29 [C].
Comparisons are token pairs: <= $B1$B0, >= $AF$B0, <> $B1$AF."""

_BY_TOKEN = dict(TOKENS)
_BY_KEYWORD = {}
for _t, _s in _BY_TOKEN.items():
    _BY_KEYWORD.setdefault(_s, _t)          # one token per keyword here
# longest keyword first so LEFT$ matches before LEN / L / etc.
_KEYWORDS = sorted(_BY_KEYWORD.items(),
                   key=lambda kv: len(kv[0]), reverse=True)


# ---------------------------------------------------------------------------
# detokenizer
# ---------------------------------------------------------------------------

def detokenize_body(body: bytes) -> str:
    """Tokenized line body -> source text (what LIST prints).

    Handles REM passthrough (everything after REM is verbatim) and
    quoted string literals.
    """
    if not body:
        return ""
    if body[0] == 0x8E:                      # REM
        tail = body[1:]
        return "REM" + tail.decode("latin1") if tail else "REM"
    out = []
    i = 0
    in_quote = False
    while i < len(body):
        b = body[i]
        if in_quote:
            c = chr(b)
            out.append(c)
            if c == '"':
                in_quote = False
            i += 1
            continue
        kw = _BY_TOKEN.get(b)
        if kw is not None:
            out.append(kw)
            i += 1
            continue
        c = chr(b)
        if c == '"':
            in_quote = True
        out.append(c)
        i += 1
    return "".join(out)


def walk_program(data: bytes) -> List[Tuple[int, str]]:
    """Program bytes -> [(line number, source text)], lowest line first.

    Raises ValueError if `data` does not look like a linked BASIC
    program (used by the inspector to detect non-BASIC tapes).
    """
    lines = []
    pos = 0
    seen = set()
    last = -1
    while pos + 4 <= len(data):
        link = data[pos] | (data[pos + 1] << 8)
        lineno = data[pos + 2] | (data[pos + 3] << 8)
        if link == 0 or lineno in seen or lineno < last:
            break
        end = data.find(b"\x00", pos + 4)
        if end < 0:
            # Final line: its $00 terminator was the first byte of the
            # 10-zero gap the codec cuts at, so the tail carries no
            # terminator (observed in oracle captures [C 2026-11-29]).
            end = len(data)
            last_line = True
        else:
            last_line = False
        # sanity: plausible next-line link in RAM ($3000-$C000) or 0
        if not (0x3000 <= link < 0xC000 or link == 0):
            raise ValueError("implausible link $%04X: not a BASIC program"
                             % link)
        if lineno > 63999:
            raise ValueError("implausible line number %d" % lineno)
        seen.add(lineno)
        last = lineno
        body = data[pos + 4:end]
        lines.append((lineno, detokenize_body(body)))
        if last_line:
            break
        pos = end + 1
    if not lines:
        raise ValueError("no program lines found")
    return lines


# ---------------------------------------------------------------------------
# tokenizer (for our own CSAVE once the interpreter exists)
# ---------------------------------------------------------------------------

def tokenize_body(text: str) -> bytes:
    """Source text (without line number) -> tokenized body.

    Mirrors the observed oracle behaviour: longest keyword match
    outside quotes; everything after REM is stored verbatim; string
    literals verbatim.  Case-insensitive keyword matching.
    """
    out = bytearray()
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == '"':                          # string literal: verbatim
            j = text.find('"', i + 1)
            j = n if j < 0 else j + 1
            out.extend(text[i:j].encode("latin1"))
            i = j
            continue
        matched = False
        upper_from = text.upper()
        for kw, token in _KEYWORDS:
            if upper_from.startswith(kw, i):
                out.append(token)
                i += len(kw)
                matched = True
                if kw == "REM":
                    out.extend(text[i:].encode("latin1"))
                    return bytes(out)
                break
        if matched:
            continue
        out.append(ord(c) & 0xFF)
        i += 1
    return bytes(out)


__all__ = ["TOKENS", "detokenize_body", "walk_program", "tokenize_body"]
