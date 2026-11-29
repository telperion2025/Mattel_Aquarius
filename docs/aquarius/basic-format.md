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
| $94 | POKE | $AC | ^ |

Operators (all empirically verified 2026-11-29 [C]): `+` $A8, `-` $A9,
`*` $AA, `/` $AB, `^` $AC, `=` $B0, `<` $B1, `>` $AF, `AND` $AD,
`OR` $AE.
Comparisons are **token pairs**: `<=` $B1$B0, `>=` $AF$B0, `<>` $B1$AF,
`= <$>` single $B0 (verified all five).
Millar's disassembly annotation `$DE` for `^`, and his note that
`$BC-$BE` are comparison slots, are wrong: `$BC-$BE` are the EXP/COS/
SIN function slots and `^` is $AC. Empirical capture wins.

Functions, continuing the keyword-table order:
`SGN $B2, INT $B3, ABS $B4, USR $B5, FRE $B6, LPOS $B7, POS $B8,
SQR $B9, RND $BA, LOG $BB, EXP $BC, COS $BD, SIN $BE, TAN $BF,
ATN $C0, PEEK $C1, LEN $C2, STR$ $C3, VAL $C4, ASC $C5, CHR$ $C6,
LEFT$ $C7, RIGHT$ $C8, MID$ $C9, POINT $CA`.
All 75 token bytes $80-$CA are verified empirically 2026-11-29 [C]
against the S2 oracle: every statement keyword, TAB(/TO/FN/SPC(/
INKEY$/THEN/NOT/STEP, all eleven operators, and all 25 functions,
captured as actual CSAVE bytes through our emulator's cassette deck.
The complete pinned table lives in `synth/tokens.py` (TOKENS dict,
75 entries) and is regression-pinned by `tests/test_stage10_tokens.py`
against the oracle-captured probe program. The S1 keyword table has the
same order for everything spot-checked so far (same Microsoft lineage);
S1 support still needs its own capture pass before the loader claims it.

Anything not in the table stays as literal ASCII (variable names,
string contents, digits, spaces, parentheses, commas, quotes).
REM and quoting rules (verified 2026-11-29 [C]): everything after the
REM token ($8E) is stored verbatim to end of line (no further
tokenizing); quoted string contents are likewise stored verbatim.
"FNA" tokenizes as the FN token ($A2) followed by literal "A".

## End-of-tape quirk

The standard file format's 10-zero gap detection strips the final
line's $00 terminator from a captured block: a real CSAVE-captured
program's LAST line body runs to the end of the block with no
terminator byte. Walkers therefore accept a final line without $00
(`synth/tokens.py: walk_program`, `tools/caq_list.py`); the last-line
link still points at the end-of-program sentinel position, so the walk
is unambiguous.

## Open items for implementation time

- S1 (`aq.u2`) vs S2 (`aq_s2.u2`) token differences: this table is
  pinned against S2. The S1 keyword table (disassembly) has the same
  order for everything verified so far; S1 must be re-verified with
  locally supplied media before the loader claims S1 support.
- The in-memory (non-tape) program layout: link addresses assume RAM
  base $39xx; confirm the exact program-area start for both ROMs.

## Harness quirks (test tooling, not machine bugs)

- The first line typed after S2 boot is swallowed (verified twice,
  even after a dummy keypress): test harnesses type a throwaway line
  first.
- CSAVE needs the extra RETURN after the "Press <RECORD>" prompt.
