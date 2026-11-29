# Aquarius BASIC on tape: the tokenized program format

**Status:** verified 2026-11-29 [C] against the locally supplied S2 BASIC
ROM (`Aquarius BASIC (1982)(Microsoft).bin`, md5 c88469aa, same dump as
`aq_s2.u2`) running in our emulator, cross-checked with Millar's
disassembly (keyword table at $0245) as interface documentation. No
instruction sequence, data table, or text string is transcribed into
any synthetic source; the byte values below are the *file format*,
treated exactly like the cassette codec timings.

This document is the interface spec the synthetic BASIC (stage-10.md)
must load and write.

## File structure (CSAVE/CLOAD)

A BASIC program tape is the standard cassette file format:
`[12 x $FF + $00][6-byte name][12 x $FF + $00][program bytes]`.
CLOAD stops after 10 consecutive $00 (the next-file gap), exactly like
the binary loads of our Stage 9 monitor. CSAVE prompts
"Press <RECORD>" / "Press RETURN key to start"; the second RETURN arms
the write (two keystrokes, not one).

## Program line format

Each program line, stored lowest line first:

    [link lo][link hi][line# lo][line# hi][body...][$00]

- `link` is the absolute RAM address of the NEXT line's first byte
  (program text area starts in $39xx RAM). The last line's link points
  at the end-of-program sentinel; a zero/stop link terminates the walk.
- `line#` is little-endian.
- The body is tokenized text (below); numeric literals stay as their
  ASCII digits (no inline binary float is appended, unlike TRS-80
  Level II - verified with `X=3.5`, `GOTO 100`).
- The body ends with $00.

## Token values (empirically pinned, S2 ROM)

Keywords tokenize to $80+; in LIST output the token expands from the
keyword table whose first letter is stored +$80 (disassembly note).
Verified single-byte tokens:

| token | keyword | token | keyword |
|-------|---------|-------|---------|
| $80 | END | $95 | PRINT |
| $81 | FOR | $96 | CONT |
| $82 | NEXT | $97 | LIST |
| $83 | DATA | $98 | LLIST |
| $84 | INPUT | $99 | CLEAR |
| $85 | DIM | $9A | CLOAD |
| $86 | READ | $9B | CSAVE |
| $87 | LET | $9C | PSET |
| $88 | GOTO | $9D | PRESET |
| $89 | RUN | $9E | SOUND |
| $8A | IF | $9F | NEW |
| $8B | RESTORE | $A0 | TAB( |
| $8C | GOSUB | $A1 | TO |
| $8D | RETURN | $A2 | FN |
| $8E | REM | $A3 | SPC( |
| $8F | STOP | $A4 | INKEY$ |
| $90 | ON | $A5 | THEN |
| $91 | LPRINT | $A6 | NOT |
| $92 | COPY | $A7 | STEP |
| $93 | DEF | $AB | / |
| $94 | POKE | $DE | ^ |

Operators: `+` $A8, `-` $A9, `*` $AA, `/` $AB, `^` $DE (per
disassembly; verify at implementation time), `=` $B0, `<` $B1, `>` $AF.
Comparisons are **token pairs**: `<=` $B1$B0, `>=` $AF$B0, `<>` $B1$AF,
`= <$>` single $B0 (verified all five).
`AND`/`OR` sit between the arithmetic operators and the functions
(disassembly table position; exact bytes to pin during implementation).

Functions, continuing the keyword-table order:
`SGN $B2, INT $B3, ABS $B4, USR $B5, FRE $B6, LPOS $B7, POS $B8,
SQR $B9, RND $BA, LOG $BB, EXP $BC, COS $BD, SIN $BE, TAN $BF,
ATN $C0, PEEK $C1, LEN $C2, STR$ $C3, VAL $C4, ASC $C5, CHR$ $C6,
LEFT$ $C7, RIGHT$ $C8, MID$ $C9, POINT $CA`.
Verified empirically: RND $BA, LEN $C2, CHR$ $C6; the rest fit the
table order without gaps and match the S1 keyword table (same Microsoft
code lineage). Implementation must pin each one before relying on it.

Anything not in the table stays as literal ASCII (variable names,
string contents, digits, spaces, parentheses, commas, quotes).

## Open items for implementation time

- S1 (`aq.u2`) vs S2 (`aq_s2.u2`) token differences: this table is
  pinned against S2. The S1 keyword table (disassembly) has the same
  order for everything verified so far; S1 must be re-verified with
  locally supplied media before the loader claims S1 support.
- Exact `AND`/`OR` bytes; `$BC-$BE` in the disassembly annotation
  (Millar guessed "comparisons"; empirically they are the EXP/COS/SIN
  function slots, and his operator-ordering note is also wrong -
  empirical wins).
- The in-memory (non-tape) program layout: link addresses assume RAM
  base $39xx; confirm the exact program-area start for both ROMs.

## Harness quirks (test tooling, not machine bugs)

- The first line typed after S2 boot is swallowed (verified twice,
  even after a dummy keypress): test harnesses type a throwaway line
  first.
- CSAVE needs the extra RETURN after the "Press <RECORD>" prompt.
