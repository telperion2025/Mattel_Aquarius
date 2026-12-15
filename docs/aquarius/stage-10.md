# Stage 10 — A clean-room BASIC (spec; post-0.99 development)

**Status:** SPECIFICATION (2026-11-29 [S]). Andrew's decision (same
day): clone Mattel BASIC's *capability*, not its code — a synthetic
BASIC that (a) loads and runs programs stored in the Mattel tokenized
tape format, and (b) also accepts our own dialect extensions. The
synthetic ROM grows past 8 KB to hold it. 1.0 is deferred; this stage
has no release deadline.

## Why

The Stage 9 synthetic ROM made a bare checkout self-bootable with a
monitor, but the machine still has no language. BASIC is what the
Aquarius *was*: books, magazine listings, and the homebrew corpus are
BASIC programs. A clean-room BASIC closes the gap without licensing
anything from Mattel or Microsoft.

**Media census finding (2026-11-29 [C], decisive for scope):** the
pulled TOSEC tape corpus is **machine code, not BASIC**. All 39 .caq
tapes are ML loaders/games (Add On Electronics titles: small 145-146
byte loader tapes + big code tapes; Z80 opcodes verified in the data
blocks). The only BASIC in the corpus is `Window (2000)(PD)` (ASCII
listing) and the S2 BASIC ROM dump itself. So:

- Running the TOSEC titles needs a **machine-code LOAD**, not BASIC
  (Stage 9's monitor nearly has it; see Stage 10B below).
- The BASIC's audience is book/magazine listings, homebrew BASIC
  (Aquarius Lander etc.), and new programs in our own dialect.

## Goals

1. **Stage 10A — token-format tooling (Python side, emulator repo):**
   tokenizer/detokenizer per `docs/aquarius/basic-format.md`; CAQ
   program inspector (`LIST` a .caq offline); tests against program
   captures made with the locally supplied S2 ROM (the oracle
   doctrine, same as the cassette codec work).
2. **Stage 10B — ML tape loading (small, high value):** extend the
   Stage 9 monitor with `BLOAD "NAME"`-style loading of a code block
   to a RAM address and `CALL` to execute it, so the TOSEC ML tapes
   can be loaded and launched from the synthetic ROM. Requires
   pinning the TOSEC tapes' block structure (loader tape: header
   `09 39 05 00 55 b0 30 ...`; code tapes may carry their own nested
   file streams and load addresses [TBD]).
3. **Stage 10C — the interpreter (the campaign):** a BASIC
   interpreter written in our own Z80 assembly (synth/asm.py),
   linked into the synthetic ROM past 8 KB, accepting both the
   Mattel tokenized format and our dialect.

## Non-goals (unchanged from Stage 9 doctrine)

- No transcription from the ROMs or the Millar disassembly: the token
  byte values, line layout, and file framing are *interface* (like
  the cassette codec timings); error message wording, splash text,
  and code sequences are ours.
- No bit-perfect Mattel UX: our banner, our error wording, same
  *feel*.
- No synthetic cartridges.

## Architecture decisions [S]

- **Product split (Andrew's decision, 2026-11-29 [C], supersedes the
  original "one ROM grows" reading):** the 8 KB monitor product stays a
  product with a byte-identical guarantee (its sha256 is pinned in
  tests).  The 16 KB product is a SEPARATE image, `synth16.u2`:
  monitor (low 8 KB, $0000-$1FFF, identical bytes) || language bank
  (high 8 KB).  The language bank maps at $A000-$BFFF, the machine's
  second cartridge window, entered from the unchanged monitor via
  `CALL A000`.  This avoids the ROM-size collision entirely (the real
  ROM area is 8 KB and $3000+ must stay RAM for the program text), uses
  only a real Aquarius window, and leaves the $C000 cartridge slot
  untouched.  The bank now holds the Stage 10C-2 BASIC interpreter
  (`synth/basic.asm`, renamed from `basic_stub.asm` 2026-11-30):
  banner, "]" prompt, the 10C-1 expression REPL plus the program
  store, line editor, LIST/NEW/RUN, GOTO/IF/FOR/NEXT, ':'
  statement chaining (see "10C-2 findings"), and token-format
  CSAVE/CLOAD riding the monitor's own tape byte codec (see
  "10C-3 findings").  Emulator support: optional
  `lang_rom` (8 KB) on the bus, overriding $A000-$BFFF only when
  mounted (stock expansion-RAM behaviour otherwise); frontend variant
  `synth16` splits the 16 KB file at build/manifest boundaries.
- **Interpreter core:** classic Microsoft-style design (crunch on
  entry, linked line list in RAM, expression stack in RAM, RND and
  float arithmetic ours). Floats: 4-byte Microsoft Binary Format
  (the de-facto interchange for the token format's arithmetic
  behaviour) implemented from the published format description, not
  from ROM code [TBD: confirm no MBF code is transcribable anyway —
  arithmetic algorithms are ours].
- **Dialect:** Mattel syntax subset per the census below plus our
  extensions kept OFF the token range $80-$DE so Mattel-format files
  always round-trip.

## Proposed statement scope (assess-and-propose, per Andrew)

Tier 1 (runs essentially every book/magazine listing):
PRINT, LET, GOTO, IF/THEN, FOR/NEXT/STEP, GOSUB/RETURN, REM, END,
INPUT, READ/DATA/RESTORE, DIM (1-D/2-D), RUN, LIST, NEW, CLEAR,
CLOAD/CSAVE (token format), POKE/PEEK, STOP, CONT.

Tier 1 expressions: + - * / ^, comparisons (= < > <= >= <>), AND/OR/NOT,
INT/ABS/SGN/RND/SQR, LEN/VAL/ASC/CHR$/STR$/LEFT$/RIGHT$/MID$, string
concatenation, INKEY$.

Tier 2 (after Tier 1 proves out): trig + LOG/EXP, DEF FN, ON..GOTO,
TAB(/SPC(, SOUND, PSET/PRESET/POINT (needs the AY/VDP glue already in
the emulator), LPRINT/COPY only if a printer model ever exists (skip
otherwise), USR (handy with the Stage 9 monitor).

Deferred indefinitely: anything else.

## Acceptance gates

1. **Oracle round trip:** programs CSAVE'd by the real (locally
   supplied) ROM LOAD, LIST identically, and RUN producing identical
   screen output, in the synthetic BASIC. Direction: ours → real ROM
   too.
2. **Media tests:** the Tier 1 statement set, each driven through the
   emulator keyboard, compared against the real ROM's behaviour
   (oracle doctrine; skip-labelled on bare checkouts as usual).
3. **Book listings:** at least three original period-style listings
   (written for this project in the shape of 1983 magazine type-ins,
   committed under `tests/listings/`) type in through the emulated
   keyboard and RUN correctly (`tests/test_listings.py`).  Real
   magazine listings are not committed: they remain under their
   publishers' copyright.  (Andrew's decision, 2026-12-12 [C],
   replaces "three real period magazine listings".)
4. **Determinism:** both synth images rebuild bit-identically.
5. **Stage 10B:** at least one TOSEC ML title loads and launches from
   the synthetic ROM (target: an Add On Electronics two-tape game;
   pin the loader-tape header format first).

## Shakedown ladder

10A-1 token table pinned empirically, byte by byte, against the S2
ROM (basic-format.md table has the verified entries; each unverified
entry gets a probe line).
10A-2 detokenizer + `tools/caq_list.py`; tests on oracle captures.
10B-1 TOSEC loader-tape header decoded; ML block map documented.
(DONE [C 2026-11-29], see "10B-1 findings"; done against the real S2
ROM, tests in tests/test_stage10_tapes.py.)
10B-2 monitor BLOAD/CALL; one title boots.
(DONE [C 2026-11-30]: BLOAD + CALL [sp] in the Stage 9 monitor;
N-Vaders boots from the synthetic ROM, tests/test_stage10b2.py;
see "10B-2 findings".)
10C-1 expression evaluator + PRINT/LET in the extended ROM.
(DONE [C 2026-11-30]: the language bank is an interactive expression
REPL with PRINT/LET/BYE, signed 16-bit integers, 26 variables and
?SYNTAX error recovery; tests/test_stage10c1.py; see "10C-1
findings".)
10C-2 control flow (GOTO/IF/FOR), line editor, LIST/NEW/RUN.
(DONE [C 2026-11-30]: MS-shaped sorted records with links, replace/
delete by renumbering, LIST/NEW/RUN, direct + in-program GOTO,
IF/THEN (number or statements), FOR/NEXT with a 16-byte-frame
control stack and signed STEP, ':' chains; tests/test_stage10c2.py;
see "10C-2 design decisions" and "10C-2 findings".)
10C-3 tape in the token format; oracle round-trip gate.
(DONE [C 2026-11-30] except the media-gated oracle half: CSAVE/CLOAD
"NAME" in the bank, token records on the monitor's own byte codec,
stage-then-detok, LOADTOP, distinct ?OM for store and control-stack
overflow; tests/test_stage10c3.py (14 tests, media-free); MBF floats
moved to 10C-4 [C 2026-11-30].  The oracle round-trip gate against
real-S2 ROM dumps remains open until the media workspace is
available [TBD].)
10C-4 Tier 1 completion; magazine-listing gate.

## 10B-1 findings [C 2026-11-29]

Empirically pinned against the S2 ROM running in our emulator, using
the TOSEC N-Vaders two-tape set (Add On Electronics, 1983) as the
specimen. Committed tests: `tests/test_stage10_tapes.py` (media-gated).

**Tape 1 (loader tape) is a standard CAQ** holding a tokenized BASIC
loader: [sync][6-char name][sync][89-byte program]. The N-Vaders
loader is seven lines: `5 U=0`, `10 X=0`, `20 DIM A(1304)`,
`30 CLOAD*A`, `40 POKE 14340,PEEK(14552)+7`, `50 POKE 14341,PEEK(14553)`,
`60 X=USR(0)`. So the game load path is: the DIM reserves the array
(1305 elements x 4 bytes = 5220 bytes, write area $3977-$4DDB),
CLOAD*A fills it from tape 2, the POKEs set the USR vector at $3804
from the ROM's own $38D8/$38D9 pointer, and X=USR(0) jumps in.

**The games need a RAM pack.** On the stock 4 KB machine `DIM A(1304)`
raises ?OM in line 20; an AquariusMachine with ram_pack_kb=16 runs
the chain to completion. (So our emulator's expansion RAM packs are
now exercised by real titles, not just synthetic tests.)

**Tape 2 (code tape) breaks the CSAVE framing.** The whole file has
exactly ONE sync; then the 6-byte name `######`, then FIVE $00 bytes
(not ten), then raw machine code with no second sync. 5254 bytes
total. The CLOAD* path ($0c63: the CLOAD token followed by the `*`
operator token) goes TAPELD1 (Press <PLAY>) -> BYTEREAD sync ->
an inline search for SIX '#' bytes -> a fixed-length fill of the
DIM'd array until HL==DE. Consequences:

* No "Found:" print on this path, so it never hit the (since
  resolved, see "Resolved: CLOAD second-sync re-entry") re-entry
  race; termination is by array bound, NOT the 10-zero rule.
* The data starts with an in-memory copy bootstrap: `LD HL,($38D8)`,
  a length fixup, then `LD DE,$39B0; LDIR`, i.e. the loaded block
  relocates itself into the expansion RAM before running.
* The TOSEC capture is short of the array bound (the real tape
  continued past the capture cut): the read still needs ~57-142 more
  bytes. Harness pads ~320 zero byte-frames after the file. The full
  CLOAD*A read takes ~5000-6000 frames (~65 s wall).
* The TOSEC CAQ captures also lack the trailing 10-zero terminator
  that a CSAVE file has (stripped by the capture), so tape-1
  synthesizing likewise pads 10 zero byte-frames.

**Acceptance:** the full authentic chain (CLOAD the loader, RUN,
CLOAD*A the code tape, X=USR(0)) boots N-Vaders to its title screen
("N-VADERS", ". 1983 ADD ON ELECTRONICS LTD") through the real S2
ROM. Stage 10B gate 5 is met on the real-ROM side; the synthetic-ROM
side (our monitor BLOAD/CALL) remains for 10B-2.

## 10B-2 findings [C 2026-11-30]

Gate 5 is now met on BOTH sides: N-Vaders loads and launches from the
real S2 ROM (10B-1) and from the Stage 9 synthetic monitor (10B-2,
tests/test_stage10b2.py).  The monitor gained two commands; both are
specified, dated [S 2026-11-30], in synth/rom_synth.asm.

**BLOAD addr len** reads the Add On Electronics code-tape framing
pinned in 10B-1: [sync][6-byte name][NO second sync][raw data].  The
name is read but not compared (the code blocks are all named
"######"); everything after the name lands at addr -- the five $00
framing bytes included, exactly as the real ROM's CLOAD* fill writes
them from array-base+7 -- and the read stops at the given length, not
the 10-zero rule.  No padding is needed for the N-Vaders tape: the
stream after the name holds 5+5230 bytes, and the bound is 5220.

**CALL addr [sp]** jumps to addr, optionally setting SP first.  The
game code covers $396B-$4DDB, which includes the monitor's old stack
at $3FE0: without the SP argument the game's pushes corrupt its own
code (verified: the crash NOP-slides back into the monitor and
re-runs the previous command from a stale line buffer).  The optional
argument is guarded by BUFLEN so stale bytes from a previous longer
command are never parsed.

**The monitor's boot stack is now pack-aware.**  A write/read probe at
$6000 (an undecoded expansion window ignores writes and reads $FF)
detects a 16K+ RAM pack and raises the monitor's own SP from $3FE0 to
$7FE0, above any tape-loaded program.  Without this, BLOAD into the
game range clobbers the monitor's return address mid-read: the load
succeeds, but the RET lands in garbage and the prompt never returns.

**The preamble is monitor-side.**  On the real machine CLOAD + DIM
create the workspace the game bootstrap dereferences; under the
monitor it is reproduced with POKE (values pinned against the
real-ROM chain, 2026-11-30): $38D8/$38D9 = $3964 (array base), and the
array header at $3964 = 41 00 67 14 01 19 05 (name, byte size
$1467 = 5220+3, one dimension, 1305 elements).  The bootstrap reads
its LDIR length from $3966/$3967, scans to the first non-zero byte
from $39AB, and copies $1424 bytes to $39B0; entry at $396B runs five
NOPs into the code.  Chain: POKE preamble, BLOAD 396B 1464,
CALL 396B 7FE0 -> title screen, pc in the game.

**Inter-bank contract preserved.**  All 10B-2 monitor code is
appended at the image tail; PUTC $028B / PRSTR $0316 / NEWLINE $0306 (re-pinned 2026-11-30: the earlier $0286/$0311/$0301 figures were stale; the assembler label table is authoritative)
are byte-identical at their pinned addresses (verified against the
pre-10B-2 image), so the language bank needs no renumber.  The
assembler gained 16-bit ADC/SBC HL,rr (ED-prefixed).  The 8 KB
product sha256 pin moved to the rebuilt image (manifest md5s
updated; both .b64 products regenerated).

## 10C-4 design decisions [S 2026-11-30, spec before code]

10C-4 completes Tier 1 on top of the 10C-3 bank.  Sub-stage ladder
(each sub-stage ships green with its own commit):

**10C-4a: MBF float core.**  The numeric type of the whole
interpreter becomes the 4-byte Microsoft Binary Format single, built
from the published format description (clean-room, no ROM code
transcribed; the arithmetic algorithms are ours).  Representation:
`[exponent][m0][m1][m2|sign]` in RAM, exponent = excess-128, sign =
bit 7 of the third mantissa byte, mantissa = 23 stored bits with an
implicit leading 1 at the 0.5 weight, normalized 0.5 <= m < 1;
exponent 0 = exact zero.  (1.0 = 81 00 00 00, -2 = 82 00 00 80.)
Numeric literals accept an optional decimal part.  The evaluator's
value-in-HL convention becomes value-in-FACC (4 bytes of bank RAM),
with partial results pushed as two machine words, preserving the
recursive-descent shape.  Vars move OUT of the fixed $3A10 slot to a
fixed 104-byte table directly above PTOP (MS var-area doctrine):
the program text now owns PROG..PTOP, vars PTOP..PTOP+$68.  Any
program-text change (store, replace, delete, CLOAD insert) and RUN
and NEW clear the var table (documented divergence from MS, which
relocates it: acceptable for Tier 1, revisited with strings/arrays
in 10C-4e).  FOR/NEXT frames keep the lazy pointer design (limit@
and step@ point into the record text and re-evaluate per NEXT, now
as floats), so the 16-byte frame and the 6-frame depth are
unchanged.  Relations compare floats; IF/THEN tests nonzero; line
numbers, PEEK/POKE addresses and FOR indices convert MBF -> integer
where required.  PRINT formats MS-style: leading space for
non-negative, integers without a decimal point, up to 6 significant
digits, trailing zeros trimmed; values >= 1e8 or < 1e-2 (nonzero)
print in E+nn form [TBD: exact Aquarius digit count vs oracle, pin
when media available].  Division by zero is ?SYNTAX for now [TBD:
MS reports Division by zero error; revisit with error codes].
Overflow (exponent > 127 after biasing... i.e. raw exponent $FF) is
?SYNTAX [TBD: proper Overflow error message later].

**10C-4b: numeric functions + operators [TBD].**  INT, ABS, SGN,
RND (deterministic seeded PRNG, seed via RND(x) [TBD: exact MS RND
algorithm is format-visible behaviour... ours documents its own
sequence]), SQR (Newton), `^` (exp2/log2 or repeated multiply for
integer exponents [TBD]), AND/OR/NOT as 16-bit integer ops on the
float's integer conversion (MS 16-bit boolean doctrine).

**10C-4c: flow + machine statements [TBD].**  GOSUB/RETURN (return
address stack reusing the control-stack area with a distinct frame
tag, depth shared with FOR [TBD: exact sharing rule]), END, STOP
(prints Break + line), CONT [TBD: needs a stopped-state flag], CLEAR,
POKE/PEEK (integer contexts of the float engine).

**10C-4d: interactive + table data [TBD].**  INPUT (prompt "? ",
comma-separated list, string targets legal once 10C-4e lands),
READ/DATA/RESTORE (DATA scanned from the tokenized records at RUN
time, a DATPTR cursor into program text).

**10C-4e: strings + arrays [TBD].**  String vars A$..Z$ as
length+pointer descriptors above the var table, string space at the
top of the store area (grow-down from PROGEND or a string pointer
[TBD]); concatenation with the allocator moved above; LEN/VAL/ASC/
CHR$/STR$/LEFT$/RIGHT$/MID$, INKEY$ (b_getkey contract); DIM 1-D/2-D
float (and string) arrays above the var table with a descriptor
walk [TBD: exact layout].  This sub-stage re-opens the var-area
design from 10C-4a.

**10C-4f: gates [TBD].**  Three period-style listings (gate 3) typed in
and RUN; the oracle round-trip gate from 10C-3's open item; error
message fidelity pass (?SYNTAX/?OM/error strings vs the S2 oracle).

House notes: the stage runs under the regular-commit policy
(Andrew, 2026-11-30): every green verified sub-stage is pushed
immediately, and every in-progress file is mirrored to the
aquarius-emulator knowledge .wip backups after each edit.

## 10C-4a findings [C 2026-11-30]

10C-4a shipped green: the evaluator, PRINT, assignment, FOR/NEXT
and IF run on the MBF core (fadd/fsub/fmul/fdiv with round-to-
nearest, fcmp, funpk, fl16/fl32/ft16/ft32, prf fixed/E-form).
tests/test_stage10c4.py pins formats, variables and loops;
tests/test_stage10c1/10c2 re-pinned from the 16-bit integer
semantics to float semantics (7/2 = 3.5, 300*300 = 90000, no
mod-2^16 wrap, MS leading-space number printing).

Monitor fix (approved, first monitor change since 10C-1):
pc_scroll copied rows up from $3010/$3410, which is row 0 col 16,
not row 1 col 0 ($3028/$3428).  Every scroll shifted the screen
left 16 bytes, reading as a 24-column right shift.  No test had
ever scrolled before (10C-1..10C-3 pin scroll-free screens), so it
survived three stages.  synth.u2 AND synth16.u2 re-pinned (sha256
3a7124ec..., md5s in docs/aquarius/manifest.md5); the emulator's
LDIR was exonerated by a direct harness test first.

Bank core lessons [C 2026-11-30]:
- fmov4 copies (HL) -> (DE).  Three call sites loaded the pair
  reversed ("FOP = var" twice in x_next_body, "FACC = var" in
  eval_factor), copying FOP/FACC INTO the variable and zeroing it.
  The reversed FACC-site only looked right because FACC still held
  the previous statement's value.  Pinned by
  test_06_variable_reread.
- fcmp clobbers B (fc_both loads it with the left exponent for the
  exponent compare), so the FOR step sign now travels in RAM
  (STEPTMP low byte) between the step evaluation and the exit
  test; BIT keeps the fcmp carry.  Without this, NEXT always took
  the negative-step branch and the loop never terminated.  Pinned
  by test_09_for_next_terminates.
- multi-byte left-shift normalizers run lo -> mid -> hi (carry
  flows upward); or-instructions clear carry (two separate bugs);
  fmul/fdiv need explicit round-to-nearest or truncation drifts
  the x10 print scaling below 1 and mangles E-form; fdiv's pending
  quotient bit must not be applied twice (fd_qdone applies it).
- register-lifetime audit across calls: fsave destroys HL (pf_e3
  reorders), a digit held in E died to `ld de,FACC+4` (f_num),
  GTARG is el_stmt's pending-GOTO flag so pf's digit budget moved
  to TMPFR, and the harness SP sentinel must sit at monitor SP
  ($3FE0) or above or boot state corrupts and fakes cursor bugs.
- prf prints a leading space for non-negative numbers (MS
  doctrine), which also self-separates "PRINT 1+1;2+2" ("2 4").

Harvest note: fltest.py (the 1000-case fdiv oracle vs an exact
Python reference, 0 mismatches both signs) was a dev harness and
is not shipped; its coverage is folded into the printed-format
and loop pins above.

## 10C-4f design decisions [S 2026-12-04, spec before code]

The deferred string conversion functions (10C-4e design):
VAL, STR$, INKEY$.  All three are keyword-first matchers in
kwt_fn, reusing the EXISTING RSTR substrings kws_val / kws_str_d
/ kws_inkey_d (no new RSTR entries: the RSTR ordering is the
$80-$CA token contract).  [S]

- VAL(s): s is a full string expression (sparc, as the slice
  functions).  Leading spaces are skipped (MS); the bytes are
  copied to a scratch pool block, NUL-terminated; the cursor is
  switched to the block (original CURPTR saved and restored) and
  f_num parses the leading numeric (including a leading '-',
  which f_num now negates: expression literals never reach
  f_num on a '-', so this is VAL-only); the block is then ROLLED
  BACK (STRTOP restored), so VAL never leaks pool space.  A
  leading '-', '.', or digit parses; anything else (including
  the empty string) gives 0 (MS).  f_num rules apply: no
  E-notation (VAL("1E3") is 1, ours, documented), the numeric
  literal bound (exp >= $A1) is ?SYNTAX.
- STR$(expr): fk_paren + nums.  A new zero-page word CAPPTR
  $3A4E (0 = passthrough) gates the capture wrapper putc_v:
  prf's internal output sites (its six direct PUTC calls plus
  the digit path via putcb, which now routes through putc_v
  too) emit to the screen as before (CAPPTR = 0) or into a
  15-byte pool block (capture).  The result is the block with
  SLEN = the captured count via fss; STRTOP is trimmed to
  block+count, so STR$ never leaks.  The output format is
  exactly the printed number format (leading space for
  non-negatives, '-' for negatives, E-form past 1e8).
- INKEY$: bare keyword, NO parentheses (INKEY$( is ?SYNTAX via
  the downstream parse, documented).  One call to the monitor
  GETKEY contract, which is a NON-BLOCKING single matrix scan
  (A = 0 if no key): no key gives the empty string, a key gives
  a one-char pool string.  INKEY$ consumes the key.

## 10C-4f findings [C 2026-12-04]

All three shipped per spec: fval (sparc + scratch-block copy +
f_num with leading-'-' support, STRTOP rolled back so VAL
never leaks pool), fstr (CAPPTR $3A4E / putc_v capture of the
prf digit path; STRTOP trimmed to block+count so STR$ never
leaks; output = the printed-number format exactly), fink (bare
keyword, one non-blocking GETKEY scan, empty string on no key).
The bank grew 8921 -> 9152 of 12288 bytes (3136 free).
Monitor synth.u2 UNCHANGED (sha256 3a7124ec...).  synth20.u2
re-pinned: sha256 b8e44f4e650b2adac2c3c00f7ace993f296af4420
a5f40e615ba24bc3032cd8e, md5 8a78164bb7af45c34bbb282be2a053d0;
synth20.u2.b64 regenerated (single line, no trailing newline);
manifest re-pinned.

Tests: tests/test_stage10c4f.py, 21 tests, all green; full
regression sweep green (10C-1..4e4, product, frontend,
tokens/tapes/stage9, stage1-8/frontends/audio/b2; media skips
unchanged).  [C]

The Tier 1 function set is now complete.  Remaining 10C-4f
gates: the three period-style listings (gate 3) and the media oracle
round-trip vs the real S2 ROM (open since 10C-3).

## 10C-4g design decisions [S 2026-12-04, spec before code]

Closing the last two Tier 1 items: CONT and 2-D arrays.

**CONT.**  New zero-page state in the dormant monitor system area
(like TAPENM): STOPPED $38C8 (b), CONTLN $38CA (w).  STOP in program
mode saves the STOP line's link (the next record; the rest of the
line is discarded, MS behaviour) into CONTLN and sets STOPPED; a
direct-mode STOP sets STOPPED=0 (not continuable).  END clears
STOPPED (END is not continuable).  clr_vars also clears STOPPED, so
RUN/NEW/CLEAR/any program-text edit kill a pending CONT.  CONT takes
no argument; with STOPPED=0 it is ?SYNTAX (ours; MS prints Can't
continue); otherwise it clears STOPPED, loads CURLINE from CONTLN
(link 0 = STOP on the last line: just back to the prompt), zeroes
GTARG and enters the run loop.  kws_cont joins kwt_stmt (RSTR
unchanged, so the $80-$CA token contract is untouched).

**2-D arrays.**  Descriptors grow to [base w][count w][cols w]
(ARDSZ 104 -> 156; POLOFF follows automatically): cols = 0 marks a
1-D array.  DIM A(m,n): both bounds are full expressions, negative is
?SYNTAX, a bound > 255 is ?OM (beyond any pool: STRCAP-PROG caps the
element area at ~740 bytes), count = (m+1)*(n+1), element bytes =
count*4 with the same STRTOP/STRCAP ?OM guard, elements zeroed at DIM,
re-DIM still ?SYNTAX.  A(i,j) maps to base + 4*(i*cols+j); the linear
index is validated (j < cols, i < count, linear < count) and computed
by repeated addition (i < count <= ~184, so short and overflow-free).
A(i) on a 2-D array or A(i,j) on a 1-D array is ?SYNTAX.  ar_sub (VARID
set, cursor at '(') parses A(i) and A(i,j) and is shared by the
rvalue path f_arr and the assignment path xa_arr; ar_elem stays the
1-D validator (now also rejecting cols != 0).  String arrays stay
deferred.

## 10C-4g findings [C 2026-12-04]

CONT and 2-D arrays shipped per spec.  Bank 9152 -> 9433 of 12288
bytes (2855 free).  Monitor synth.u2 UNCHANGED (sha256 3a7124ec...);
synth20.u2 re-pinned: sha256 4e3fb7735ccc434dacef04345c18f3b2d62d6
427e8b9cb02d90b1c5a2e0ed82b, md5 924efd48ee4ae51c449685dbeea1478d;
synth20.u2.b64 regenerated (single line, no trailing newline).
Tests: tests/test_stage10c4g.py (CONT, 8 tests),
tests/test_stage10c4e5.py (2-D arrays, 16 tests), all green; full
regression sweep green (media skips unchanged).  [C]

Bugs fixed en route:

- Descriptor write missed an `inc hl`: the cols low byte overwrote
  the count high byte (count read back as 0x040C for DIM A(2,3)).
- ar_sub's i >= count check used `sbc hl,bc`, which clobbers HL; the
  multiply loop then ran with the difference (i-count) as the counter
  and overflowed to ?OM.  i is now re-pushed across the check.
- The first index must be stashed on the stack, not FWRK: the second
  eval_or/ft16 clobbers FWRK (float scratch).
- ar_elem's cols check must not clobber DE: it holds the array base
  for the final `add hl,de`.  The first version used E for the check
  and mis-addressed every element read/write after a FOR loop (the
  stray writes zeroed the descriptor, surfacing as ?SYNTAX on the next
  reference).  The check now push/pops DE around itself.

## 10C-4e4 design decisions [S 2026-12-04, spec before code]

Numeric one-dimensional arrays, completing the 10C-4e staged plan.  The memory layout is already reserved (4e design section): 26
array descriptors of [base w][count w] at PTOP + VARSZ + STRDSZ +
idx*4 (ARDSZ 104), element areas allocated from the string pool
(STRTOP upward, STRCAP $3F00 ceiling).  [S]

Semantics pinned before coding (ours where MS is underdetermined
or inconvenient for the synthetic dialect):

- DIM A(n): n is a full expression, evaluated and numeric-guarded
  (nums); n < 0 is ?SYNTAX.  The array has n+1 elements, indices
  0..n (MS convention).  Element bytes = (n+1)*4.
- Pool guard: STRTOP + (n+1)*4 > STRCAP is ?OM (b_om), the same
  ceiling as string allocation.  Stock ~750 free bytes cap n at
  roughly 180; a RAM-pack machine has the same pool because PTOP
  sits at $3B00 by design.
- Elements are ZEROED at DIM (ours: deterministic; MS leaves
  garbage in freshly DIM'd arrays).
- Re-DIM of a letter whose descriptor count is nonzero is
  ?SYNTAX (ours; MS has a specific re-DIM error).  clr_vars (RUN,
  NEW, CLEAR, any program-text change, CLOAD insert) zeroes the
  descriptors and resets STRTOP, so arrays die with the program.
- Reference A(i): i is a full expression; i < 0, i > n, or a
  reference to an undimensioned letter (count 0) is ?SYNTAX (our
  stand-in for MS bad subscript).  A(i) is an rvalue and an
  assignment target: A(i) = expr stores the MBF float into the
  element.  A(i) is usable anywhere a scalar is (expressions,
  PRINT, assignment).
- String arrays are DEFERRED: A$(...) and DIM A$(n) are ?SYNTAX
  this pass.  INPUT/READ accept scalar targets only this pass.
- DIM executes as an ordinary statement (kwt_stmt entry, kws_dim
  already in RSTR): reachable in RUN mode and in direct mode, and
  executes when reached in a running program.
- Descriptors hold [base w][count w]; base is the absolute
  address of element 0, count = n+1.  Element address =
  base + 4*i.

Plumbing: ar_dptr (A = letter idx -> HL = descriptor address),
ar_elem (VARID + cursor at '(' -> parses the index expression,
validates against the descriptor, HL = element address; shared
by the reference path f_arr and the assignment path xa_arr).
The scalar fallthrough in f_var gains a '(' check BEFORE the
plain-variable load; the string path f_vars rejects '(' .  [S]

## 10C-4e4 findings [C 2026-12-04]

Arrays shipped per spec: DIM A(n) (kwt_stmt entry, kws_dim from
RSTR), A(i) as rvalue (f_arr in the f_var fallthrough) and
assignment target (xa_arr in x_assign), full-expression sizes
and indices, elements zeroed at DIM, pool allocation from STRTOP
with the STRCAP ?OM guard, re-DIM/undimensioned/out-of-range/
negative all ?SYNTAX, string arrays deferred.  The bank grew
8921 bytes used of 12288 (3367 free); ar_dptr/ar_elem added next
to svarptr.  Monitor synth.u2 UNCHANGED (sha256 3a7124ec...);
synth20.u2 re-pinned: sha256 ef8565a64620eaeec09dc8e23615710008ac
cab454bc05a64854708b69f6f495, md5 425d6d68a4c79305dcb79dcbb95a46f5;
synth20.u2.b64 regenerated (single line, no trailing newline);
manifest re-pinned.

Tests: tests/test_stage10c4e4.py, 18 tests, all green; full
regression sweep green (10C-1..4e3, product, frontend,
tokens/tapes/stage9, stage1-8/frontends/audio/b2; media skips
unchanged).  [C]

Bugs fixed en route:

- The DIM element-zeroing LDIR copied ROM code bytes into the
  element area: the bytes-1 computation (`ld h,b / ld l,c /
  add / add / dec / ld b,h / ld c,l`) used HL as scratch and
  CLOBBERED HL, which was also the LDIR source pointer.  Fixed
  by pushing the base pointer across the computation (pop hl
  before ldir).  Symptom was unmistakable: fresh elements read
  back as float garbage that disassembled as rdline's code
  (call PRSTR/call NEWLINE sequences), traced in one bus.write
  hook run to a single ldir at the x_dim_body site.
- Reminder re-applied from 4e3: curch clobbers HL, so the index
  is pushed across the ')' check in f_arr and xa_arr.


## 10C-4e3 design decisions [S 2026-12-04, spec before code]

Scope: the string functions CHR$, LEFT$, RIGHT$, MID$ (VAL/STR$/INKEY$
stay deferred, design pinned in the 10C-4e design section).  All
four are keyword-first matchers added to `kwt_fn`, reusing the
EXISTING RSTR substrings `kws_chr_d`/`kws_left_d`/`kws_right_d`/
`kws_mid_d` (no duplicate kws_* labels: the RSTR ordering is the
$80-$CA token contract; a duplicate silently shifts every later
token index, the 10C-4e2 ASC trap).  [S]

Semantics pinned before coding (ours where MS is underdetermined
for the synthetic dialect):

- LEFT$(s,n) / RIGHT$(s,n): n is a full expression; negative n
  clamps to 0, n >= 256 clamps to 255; n >= len keeps the whole
  string.  Result is a zero-copy slice (SPTR/SLEN adjusted);
  assignment copies into the pool as in 4e2.
- MID$(s,start[,len]): start 0 is ?SYNTAX (ours; MS is ?FC, which
  we do not have); a start past the end or a negative len gives
  the empty string; an omitted len (sentinel $0100 pushed) or
  len >= 256 gives the whole tail; len is clamped to the
  remaining bytes.
- CHR$(n): n < 0 or n > 255 is ?SYNTAX; CHR$(0) is allowed (one
  pool byte, spool'd).
- The slice functions accept full string EXPRESSIONS as s, not
  only literals and variables; bare L, C, M, R stay numeric
  variables (kwt miss falls through to f_var).

Mechanics: `sparc` parses "(string" then ',' or ')' (like spar,
but leaves the cursor at the comma so the numeric argument parses
after the string); `snumarg` parses ",expr)" into A clamped
0..255 via ft16 (negative -> 0, high byte set -> $FF).  fleft/
fright share the fsl_done tail; fmid pushes start/len on the
stack across the remaining parses (b_err resets SP, so a parse
error with pushes live is safe).  [S]

## 10C-4e3 findings [C 2026-12-04]

All four functions shipped and verified; the bank grew 8277 ->
8601 bytes (3687 free of 12288).  Monitor synth.u2 UNCHANGED
(sha256 3a7124ec...).  synth20.u2 re-pinned: sha256 fd7cbf1b02ce
cea39885bfaa623e542c7e0229c0d2db12d62db786b724209884, md5
7c7a1a3f7f3a3812b5799e6c2c7df00d; synth20.u2.b64 regenerated
(single line, no trailing newline); manifest re-pinned.

Tests: tests/test_stage10c4e3.py, 23 tests (left/right basics,
clamping, var run-mode, mid with/without len, start-past-end,
negative len, start-0 syntax pin, mid-assign slice, chr basic/
concat/zero/over-range/negative, nested functions, expression
start, bare-variable fallthrough, LEN/ASC regression).  Full
sweep green: 10C-1/2/3, 4, 4b, 4c, 4d, 4e, product, frontend,
tokens/tapes/stage9, stage 1-8/frontends/audio/b2 (media skips
unchanged).  [C]

Bugs fixed en route (from the wip lineage):

- curch clobbers HL (the cursor): snumarg and fmid must push HL
  around the post-ft16 curch call or the ')' match reads a
  register value as the cursor and the statement hangs/errs.
- LEFT$/RIGHT$ first written with separate whole-string paths
  drifted; both now share fsl_done (fright additionally skips
  len-n bytes by advancing SPTR before fss).
- fmid's omitted-len path needs an explicit $0100 sentinel (not
  0) because 0 is a legal negative-clamp result and would be
  indistinguishable from "no argument" on the stack.

## 10C-4e2 design decisions [S 2026-12-01, spec before code]

The ported string core assembles clean but emits 8635 bytes against
the 8192-byte language bank (443 over), and even a minimal subset
stays ~278 over after every safe mechanical trim; the remaining bank
fat is oracle-verified float/tape/editor code.  Decision (Andrew,
2026-12-01): grow the product ROM instead of squeezing.  [C]

Product: the 16 KB `synth16` product becomes the 20 KB `synth20`
product, `synth20.u2` = monitor (low 8 KB) || language bank (high
12 KB).  The language bank window widens from `$A000-$BFFF` to
`$A000-$CFFF`: `LANG_SIZE` goes 0x2000 -> 0x3000 in `synth/build.py`
and `aquarius/memory.py`.  The lang window is tested before the
expansion and cartridge paths in the bus read/write, so a mounted
language ROM takes precedence over the cartridge slot for
`$C000-$CFFF`; this is a deliberate synthetic-machine design
decision (the 20 KB product and a cartridge are mutually
exclusive, which the real Mini Expander never had to express
because no real product put BASIC there).  `LANG_BASE` stays
$A000, so the monitor's `CALL A000` entry and the bank org are
unchanged; the bank assembles at org $A000 and may now emit up to
12288 bytes.  [C]

Naming: the rom variant `synth16` is replaced by `synth20`
(`ROM_VARIANTS`, `_ROM_FILES`, `_CHARGEN_FILES`, the 20480-byte size
check in `aquarius/frontend_model.py`, `synth/dist/synth20.u2` and
`synth/dist/synth20.u2.b64`, single-line b64, no trailing newline).
The clean-room product has no external users, so no legacy
`synth16` alias is kept.  Monitor `synth.u2` stays byte-identical
(its pin is untouched); only product-level artifacts change.  [C]

Contents of this pass (string core): string literals as values
(zero-copy SPTR/SLEN descriptors), `A$`..`Z$` variables (zero-copy
descriptors in RUN mode, pool copies in direct mode), assignment,
PRINT, comparison via a string-aware `er_do` with `stcmp`,
concatenation into the string pool with `?OM` on overflow, `INPUT
A$`, `LEN`, `ASC`; numeric contexts guarded with STRFL
(`?SYNTAX`).  Pool layout above PTOP per the 10C-4e design section.
[C]

## 10C-4e2 findings [C 2026-12-01]

Shipped with the ROM expansion above.  The string core landed at
8277 of 12288 bytes (4011 free).  synth20 sha256
3de8f2f829b63d74b8bfd4649b595212ce81b2ef639e01ad0ffb96391f8e6de0,
md5 67eed09b774eb4b878bb5bb96b5d1f68; monitor synth.u2 unchanged
(sha256 3a7124ec, md5 866c93e4).  [C]

Wip-bug fixes that the debug loop caught (all verified by
single-step traces with the assembler label table):

  * `svarptr` added STRDSZ (78) as the descriptor base, overlapping
    the 104-byte float table; descriptors sit above VARSZ.
  * `spool` stored the `sbc` difference instead of the new top, so
    the pool cursor jumped to a bogus address after the first
    allocation (spotted as STRTOP $FD20 with only two legit writes;
    the write hook showed the value was READ correctly and written
    wrong).
  * `spool` clobbers BC (STRCAP) and consumes A only via `ld e,a`;
    every caller that computes a length before `call spool` must
    reload it after: `xa_copy`, INPUT's `xis` copy, and the concat
    copy loops.  A shared `scopy` (src HL, dst DE, count C, zero-
    count guarded: a dec-based loop runs 256 times on 0) carries
    the copies.
  * The old `e1_sadd` computed the right length as `total - B`
    AFTER the left djnz loop had consumed B.
  * Operator guards (`*`, `/`, AND, OR) fired unconditionally
    before checking for the operator, so any bare string factor
    was a ?SYNTAX; they now fire only once the operator is seen.
  * `do_print`'s verbatim fast path for quotes made `PRINT "A"<"B"`
    print the literal then die on `<`; literals now flow through
    eval_or like any factor.
  * `xi_cont` returned on EOL but errored on `:`, so `INPUT A$:
    ...` aborted; it now chains via `es_next`.
  * `x_assign`'s numeric path stored garbage FACC for a string
    right side; a `nums` guard makes `A="X"` a ?SYNTAX.
  * ASC was missing from this lineage; added `fasc` + kwt_fn entry
    (the tokenizer's 75-entry RSTR keyword list already carries the
    ASC token: adding a duplicate kws_asc string there silently
    shifted every later token index, caught by the 4c full-set
    tokenization pin); `ASC("")` is ?SYNTAX, `LEN("")` is 0.
  * Bank init seeds STRTOP directly (PTOP+POLOFF); clr_vars clears
    VARSZ+STRDSZ+ARDSZ bytes and re-seeds STRTOP.

Debugging lesson: hook `bus.write` with `types.MethodType` and log
(addr, value, pc) against the assembler label table; combined with
single-step pc/register traces it pinned all of the above without
touching the emulator.  [C]

## 10C-4e1 findings [C 2026-12-01]

Compaction pass 3, shipped ahead of the string engine.  The full
10C-4e string implementation was built first and assembles clean,
but emits 9242 bytes against the 8192-byte bank (1050 over), and a
trimmed core (dropping MID$/LEFT$/RIGHT$/CHR$) still needs ~700
bytes with only 12 free at the 10C-4d close.  The complete string
implementation is banked intact in the project .wip
(basic.asm.10c4e-strings-wip) for reuse in 4e2/4e3.

What 4e1 shipped:

- kwt: a generic keyword-table matcher.  DE points at a table of
  [len b][chars w][tgt w] entries terminated by len 0; on a match
  the cursor sits past the keyword (kw semantics) and control goes
  to the entry's target; table exhausted returns NZ with the
  cursor untouched so the caller can fall back.  On a hit kwt
  pops the caller's resume address before pushing the target, so
  the handler's ret returns straight to kwt's caller: the naive
  push/ret jump leaves the resume address on the stack and every
  dispatched statement re-landed in es_top's fallback (?SYNTAX
  after every PRINT; caught by the 10C-4 suite).
- kwt_stmt (23 entries) replaces the es_top letter-matcher chain
  (x_print/x_bye/x_letlist/x_newnext/x_run/x_goto/x_if/x_data/
  x_for/x_end/x_stop/x_cscl/x_as); kw matches whole keywords only,
  so entry order carries no shadowing.  BYE trailing text now
  falls into x_assign without restcur: ?SYNTAX either way
  (documented, same visible behaviour).
- kwt_fn (INT/ABS/SGN/SQR/RND/PEEK -> fint/fabs/fsgn/fsqr/frnd/
  fpeek) replaces the fk_* letter chain in eval_factor; f_var
  re-reads the letter with curch after a miss (kwt clobbers A).
- er_do: shared relop tail factored out of the six er_r_* arms.
  er_do must be a stack trampoline: the arm's "call er_do" leaves
  its return address ABOVE the left operand's fpush'd float, and
  fpopde expects the float directly under its own frame.  er_do
  pops its return address and the two float words, pushes the
  return address back BELOW the float, then eval_expr/fpopde/jp
  fcmp; fcmp's ret carries the comparison flags straight to the
  arm's continuation.  (First cut without the shuffle returned
  into the float data at $4000; found by instruction-tracing the
  emulator against the bank labels.)
- pekc (ld hl,(CURPTR); ld a,(hl) helper) was assessed and
  dropped: ~2 bytes net, not worth the churn.

Bank: 286 free at close (was 12; kwt 254, er_do 20 after the
trampoline bytes).  Monitor synth.u2 unchanged
(sha256 3a7124ec..., md5 866c93e4).  Full suite green: 346 tests
across 10C-1/2/3/4/4b/4c/4d, product, tokens, tapes, stage9.

## 10C-4e design decisions [S 2026-12-01, spec before code]

Strings, then arrays, as a staged pass plan.  Stage 10C-4e stays
open across the sub-passes; each ships separately.

Sub-pass order:

- 4e1: compaction pass 3 (this document's findings section above;
  shipped because strings overflow the bank as-is).
- 4e2: string core.  String literals as values, A$..Z$ variables
  as zero-copy descriptors (2-byte length + 2-byte pointer into
  program/pool space), assignment, PRINT, comparison (= and <>
  only, MS-style -1/0), concatenation with +, INPUT A$, LEN, ASC.
- 4e3: string functions.  CHR$, LEFT$, RIGHT$, MID$.  VAL, STR$,
  INKEY$ deferred with their design pinned here: VAL parses a
  leading numeric from the string via f_num on a copied buffer;
  STR$ is the prf formatter pointed at a pool descriptor; INKEY$
  polls the monitor getkey non-blockingly.
- Then arrays: DIM A(n) numeric-only, pool-allocated, descriptors
  reserved in the variable layout; see the layout below.

String state and memory layout (pinned):

- STRFL $3A3E: type flag (0 numeric target, nonzero string).
- SLEN $3A3F, SPTR $3A40: current string value (length, pointer).
- STRTOP $3A42: pool high-water mark.
- SAVSTF: STRFL save slot in the TMPFR frame byte $3A4C.
- Above PTOP: float vars 104 bytes (VARSZ), string descriptors 78
  bytes (STRDSZ, 26 vars x 3 bytes: flag+len byte + pointer),
  array descriptors reserved 104 (ARDSZ), then the pool from
  PTOP+$11E (POLOFF = VARSZ+STRDSZ+ARDSZ) up to STRCAP $3F00.
- Zero-copy descriptors in RUN mode (point into program text);
  pool copies in direct mode (LBUF is reused).  clr_vars clears
  POLOFF bytes and resets STRTOP.
- EQUs that reference VARSZ must sit after the VARSZ EQU line:
  the assembler does not resolve forward references.

The .wip strings file (basic.asm.10c4e-strings-wip) implements
all of the above and assembles; re-apply it for 4e2 and add the
slice functions in 4e3.

## 10C-4d findings [C 2026-12-01]

Implemented to the design below.  All 16 tests in
tests/test_stage10c4d.py green; regression re-runs green across
10C-1/2/3/4/4b/4c, product/tokens/tapes and stage 9 (10C-2's 18 and
10C-4b's 20 run in halves; the full modules exceed a single test
window).  synth16 sha256
43256be66a468e3851b2f3279a31c6ac837f80fc599184bea7a3d26e95a856b5;
the monitor half is untouched (synth.u2 3a7124ec...).

Statement coverage: INPUT (RUN mode only, "? " prompt per target,
rdline into LBUF, eval_or per line), READ/DATA/RESTORE with DATPTR
($3A3C) reset by RUN/NEW/CLEAR via clr_vars, DATA inert via a
skiptoeol body.  Bank state at close: 18 free bytes.

The factoring pass, as specced: parse_var (x_assign/x_for/x_read/
x_input), curch (the 30-site skipsp/peek triple; A = cursor char and
HL = cursor on return), fsto (FACC to the VARID var; x_assign, x_for,
x_next, x_read, x_input), gt_target (shared GOTO/GOSUB line-number
parse), gt_line (shared el_goto/rl_goto resolution), x_stop tail into
x_end_body, and the five dead nops on the CLOAD end-gap path removed.

Bugs found and fixed while coding [C 2026-12-01]:

1. The first build overflowed the bank by 129 bytes; the curch
   factoring (30 sites x 5 bytes saved) plus fsto/gt_line paid for
   the new statements with 18 bytes to spare.
2. fd_next (find_data) collided with an existing fd_next label near
   the prnum path: the assembler allows duplicate labels silently and
   the last definition wins, so my `jr nz,fd_next` assembled with an
   out-of-range displacement.  Renamed fd_txt/fd_cl/fd_nxt.  Lesson
   re-confirmed: check every new label against the whole file.
3. READ across two DATA statements failed: after consuming the last
   item of a DATA line DATPTR sat on the record terminator, and the
   "DATPTR nonzero" path skipped the scan.  x_read_body now scans for
   the next "DATA" whenever the cursor sits at a NUL, so items chain
   across DATA statements.
4. PRINT X;Y emits "9 9", not "99": the ';' separator keeps the sign
   space (10C-4a printed-format pin).  Test expectation corrected.
5. INPUT of a bare letter is a valid variable reference (0), not a
   parse error; the parse-error pin uses "+" instead.  Documented in
   the test header.

Fourth mid-session sandbox wipe hit after the 10C-4d suite first went
green; recovery was the codeload tarball plus the .wip basic.asm
backup, with the test module and this doc section re-authored.  The
recovered bank rebuilt byte-identical (sha 43256be6...), and the full
10C-4d suite plus the regression sweep were re-run green from the
restored tree.

## 10C-4d design decisions [S 2026-12-01, spec before code]

Scope: INPUT, READ/DATA/RESTORE.  Bank space: 95 free at the 10C-4c
close, so 10C-4d ships with a factoring pass (see below).

* INPUT var[,var...]: prompt "? " per target; RUN mode only (direct
  = ?SYNTAX, documented: LBUF holds the direct statement); each
  target reads one line via the bank rdline into LBUF, evaluates it
  as a full eval_or expression and stores it to a float var; comma
  in the statement text continues the target list; a parse failure
  is a ?SYNTAX abort (no MS "?Redo" retry).  String prompts deferred
  to 10C-4e.
* DATA: inert at execution (skip to end of line); the READ scan is a
  raw scan over the stored ASCII records [PROG, PTOP) for the "DATA"
  substring.  A quoted string or REM containing "DATA" is a false
  match (Tier 1 limitation, documented).  In-memory records are raw
  ASCII (the keyword tokenizer is the CSAVE path only), so an ASCII
  scan is the correct contract.
* READ var[,var...]: DATPTR EQU $3A3C (free zero-page word between
  RNDLAST+4 and CSPTR $3A44).  DATPTR=0 uninitialized: the scan finds
  the first DATA from PROG (candidate fits while candidate+4 is
  before PTOP), else ?SYNTAX (MS: Out of data); else parse the item
  at DATPTR with f_num (literals only), consume one optional comma,
  DATPTR = position after.  When DATPTR sits at a record terminator
  (NUL), the next READ scans on for the next DATA keyword, so items
  chain across DATA statements.  A comma in the statement text
  continues the target list.
* RESTORE: DATPTR=0.  RUN, NEW and CLEAR also zero DATPTR; within
  one RUN the cursor keeps its position.
* Factoring pass, specced before code: parse_var helper (shared by
  x_assign, x_for_body, x_input, x_read), curch helper (the 30-site
  skipsp/ld (CURPTR)/ld a,(hl) peek triple), fsto helper (FACC to the
  VARID variable, shared by x_assign, x_for, x_next, x_read,
  x_input), shared GOTO/GOSUB target parser gt_target, shared
  el_goto/rl_goto gt_line helper, x_stop tail-jumping x_end_body,
  and removal of the five dead nops on the CLOAD end-gap path.

## 10C-4c findings [C 2026-12-01]

Implemented to the design below (work started 2026-11-30).  All 17
tests in tests/test_stage10c4c.py green; the 10C-1/2/3/4/4b suites,
stage10_product, stage10_tokens, stage10_tapes and the stage 9
modules still pass (regressions run per module, the suite no longer
fits one 300 s batch).  Bank: 8097 of 8192 bytes used, 95 free after
the compaction net of the new statements.  synth16 sha256
5630882ef834e27c42b4afc744f5febb48d7305b5c81a2635543cc783cb42f17;
the monitor half is untouched (synth.u2 3a7124ec...).  Bugs and
lessons, all [C 2026-11-30/12-01] unless noted:

- **clr_vars never cleared (latent since 10C-4a).**  A stray
  `inc hl` between `ld (hl),$00` and `ld de,(PTOP)` made HL equal DE,
  so LDIR copied every table byte onto itself instead of propagating
  the leading zero forward.  NEW and CLEAR therefore never reset the
  variable table; no earlier test covered NEW-then-PRINT, so it
  shipped through three green stages.  The new CLEAR test caught it.
  Fixed by keeping HL at the start byte (DE = start+1, count
  VARSZ-1).  Diagnosis path worth keeping: the RAM dump showed the
  table intact while clr_vars disassembled "correctly"; the step
  trace of a direct call (stub at $3800 = call/halt, SP seeded,
  m.cpu.pc) exposed HL=DE on the first LDIR iteration.
- **Duplicate x_cscl shadowed the new kw matcher.**  A splice
  recovered during an environment wipe left both the old chkch-style
  x_cscl and the new kw-based one in the source; the assembler takes
  the LAST definition of a duplicate label, so CLEAR matched the old
  block and fell to ?SYNTAX.  Removed.  The assembler accepting
  duplicate labels silently is a hazard; a duplicate-label error is
  [TBD] with the assembler tier.
- **Direct RETURN did not resume the run loop.**  x_return_body
  restored the frame and jumped es_top, which correctly finishes the
  caller line, but in direct mode the return lands in el_stmt, which
  saw GTARG=0 and went back to the prompt: a leftover GOSUB frame
  (GOTO unwinds nothing) resumed only one line and stopped.  Split a
  rl_tail label out of run_loop (the post-exec_stmt tail) and taught
  el_stmt: no pending GOTO but CURLINE != 0 -> continue at rl_tail.
  +7 bytes.  Matches MS behaviour: direct RETURN resumes and runs.
- **csv_tok hung on a bare `<`.**  ctk_lt's plain-'<' path stored
  the token but never wrote the advanced cursor back to TMPCUR, so
  ctk_loop re-tokenized the same '<' forever; any body containing a
  bare `<` hung CSAVE (the pair paths and ctk_gt were correct, and
  10C-3's relop tests only used pairs).  Found by the full-token-set
  parity test; +3 bytes (`ld (TMPCUR),hl`).
- **f_num literal bound.**  The first compaction bound ($82) fired on
  2.0: in MBF a value in [2^k, 2^(k+1)) has exponent $81+k, so the
  bound must be counted from 1.0 = $81.  Final bound exp >= $A1
  (2^30): larger literals stay ?SYNTAX but the 10C-4a pin
  "PRINT 100000000" -> "1E+08" survives its rounded mantissa.
- **The full-token-set parity test needs tape time.**  A full-set
  program runs to ~450 tape bytes and the ROM writer needs ~5 frames
  per byte, so the CSAVE recording window is m.run(3500); a shorter
  window truncates the block mid-program and looks like a tokenizer
  mismatch.
- Environment wipes twice destroyed /home/user/s10 mid-stage (and
  once ate the not-yet-pushed test file).  Recovery: .wip backups of
  basic.asm plus the codeload tarball; keep .wip copies of any new
  test file until it is pushed.

## 10C-4c design decisions [S 2026-11-30, spec before code]

GOSUB/RETURN, END, STOP, CLEAR, POKE/PEEK per the committed 10C-4
ladder (CONT stays [TBD]).  The bank was byte-full (8 free), so the
stage ships with a compaction pass; everything below is specced
before code, ours unless noted.

**Compaction (format-invisible).**  The old KTAB+RTAB keyword tables
(413 + 133 bytes) become RLEN (75 length bytes, token = $80+index)
plus RSTR (262 bytes of concatenated keyword text as labelled
substrings kws_end, kws_for, ..., operators kws_plus..kws_le).
Statement/function matchers use a new helper kw: HL = keyword chars
in RSTR, B = length; Z = matched and the cursor advanced, NZ = the
cursor untouched (compare position in DE; the assembler lacks
`cp (de)`, hence an ex de,hl trick).  csv_tok (the CSAVE tokenizer)
runs seven passes by keyword length over RLEN/RSTR, longest match
first, entry index in FPRN+4, pass length in FPRN+7, running RSTR
offset in STEPTMP (all idle scratch during tokenization).  The
detokenizer cl_dtoken indexes RLEN/RSTR directly (push/pop bc
protects cl_dloop's in-quote flag).  f_num is a digit loop
(FACC = FACC*10 + digit, fmul/fadd per digit) with digit flags in
FPRN+4..6 and the $A1 exponent bound above.

**GOSUB/RETURN.**  GOSUB pushes a 16-byte frame on the shared
control stack, same FRAMESZ as FOR: [$FF tag][pad][line w][cursor
w]; CSPTR+FRAMESZ must stay below CSLIMIT, else ?OM (6 frames fit
above CBASE).  RETURN: empty stack or a non-$FF top frame ->
?SYNTAX; else pop, restore line + cursor, resume the caller line at
es_top (direct-mode frames carry line 0 and finish the direct line;
program frames continue via the run loop).  A NAMED NEXT scans past
intervening GOSUB frames ($FF tag never matches a letter var) and
pops them when it finds its FOR frame, then restarts after the FOR
header; GOTO/END/STOP unwind nothing.

**END/STOP.**  Both zero CURLINE and GTARG; the run loop checks
CURLINE after exec_stmt and stops.  STOP first prints "BREAK IN "
plus the line number (prnum, no leading space; direct mode prints
BREAK IN 0); the rest of the line is discarded either way.

**CLEAR.**  clr_vars only: program text and the control stack are
untouched (unlike NEW).

**POKE/PEEK.**  POKE addr,val: two full eval_or expressions; addr
via ft16u (0..65535, ?SYNTAX outside or negative), value via ft16
with H=0 required (strict 0..255, ours); the store is a plain
`ld (hl),a` (ROM writes are bus no-ops).  PEEK(a): paren expression
through ft16u, single byte read back, ROM addresses read the
language bank fine.

## 10C-4b findings [C 2026-11-30]

Implemented to the design above; all 20 tests in
tests/test_stage10c4b.py green, the 10C-1/2/3/4 suites and
stage10_product/stage10_tokens still pass.  Bugs and lessons from
the bring-up, all [C 2026-11-30]:

- **fpopde owns its return address.**  fpush/fpop/fpopde pop their
  own return off the machine stack, so a helper called BETWEEN the
  fpush'd float and the fpopde gets its own return address eaten as
  operand data: the AND/OR chains initially routed fpopde through a
  shared bw_tail helper and the pop landed one word high, filling
  FOP with code addresses (a -1 left operand became 53 AB 81 00).
  The bitwise chains now call fpopde at the loop frame (e1_add
  style) and only the word conversion is shared (bw_words).  Same
  rule broken the other way by a "space saving" tail jump: `jp
  fpop` is invalid, fpop must be called.
- **fl32 is not idempotent.**  It renormalizes FWRK in place, so
  re-converting a stored trunc a second time re-bases the exponent
  (N=3 became 1.5*2^31).  INT's negative-fraction path now just
  adds -1 to the signed trunc already in FACC; the positive and
  integral paths return the FACC set before the fcmp integrality
  test (a first draft returned the fraction instead).
- **SQR's start point.**  The spec's g = (x+1)/2 start needs 127+
  Newton steps for large x; the implementation starts from the pure
  power of two g0 = 2^ceil(e/2 + 64) - 152 scale, within a factor of
  two of sqrt(x) for every exponent, so 12 fixed iterations with no
  early exit converge (verified 1e-6 to 1e6 vs exact).
- **Register contracts bite across helpers**: rnd_lcg takes its
  seed in BC (HL is its accumulator), rnd_next must copy RNDSEED
  there; and 13849 is $3619, not $3629 (the mistyped constant
  shifted the whole chain by +16 and the first typed RND exposed
  it).  The LCG now matches a Python reference over the chain, all
  three RND modes.
- **jr range across the growing bank**: keyword dispatch sits far
  from f_num, so the digit checks in eval_factor became `jp` (and
  the fk_ matchers `jp z,fk_*`); injected contract EQUs shift
  assembler line numbers by 8, so error line N means basic.asm N-8.
- **Bank fits again** by sharing: fk_paren reuses f_paren
  (skipsp + expect '('), the AND/OR loops share bw_words, and
  fmov4/fone/fzero/fadd/fdiv/fpop-tail call sites tail-jump where
  the callee is a plain `ret` routine.
- **Non-integer exponents**: x^n truncates n toward zero via ft16
  (PRINT 2^0.5 prints 1), consistent with the evaluator's integer
  doctrine; the oracle's LOG/EXP path stays [TBD] with the trig
  tier.
- RND(0) before any advancing RND prints 0: RNDLAST is zeroed at
  bank boot (cold seed $0001 per spec).

## 10C-4b design decisions [S 2026-11-30, spec before code]

Numeric functions and boolean operators, per the 10C-4 ladder.  All
decisions below are format-visible oracles where noted; the rest are
ours and documented.

**Precedence.**  Two new layers above the existing ones, MS order:
`eval_or` (lowest) > `eval_and` > `eval_not` > `eval_rel` (relops) >
`+ -` > `* /` > `^` (new layer between term and factor) > unary `-`.
`NOT` is right-associative (`NOT NOT X` legal); `AND`/`OR` are
left-associative chains.  IF's condition becomes `eval_or`; GOTO/FOR
sites still call `eval_expr` (no boolean context).

**Boolean doctrine (MS).**  Comparisons now yield -1 (true) / 0
(false), not 1.0: `AND`/`OR`/`NOT` are 16-bit two's-complement
BITWISE ops on the ft16 conversion of each operand (|v| >= 2^15 ->
?SYNTAX), result fl16'd back to FACC.  IF still tests nonzero, so
existing programs are unaffected, but PRINT of a comparison now
shows -1 like the oracle.  This re-pins 10C-4a's "true = 1.0" back
to the 10C-2 doctrine.

**Functions** (eval_factor, keyword-first; all take `(...)` except
RND which also allows a bare call):
- `INT(x)`: MS floor (largest integer <= x), 32-bit range via
  ft32/fl32; negative non-integers decrement one.
- `ABS(x)`: clear the sign bit of FACC+3.
- `SGN(x)`: -1 / 0 / 1.
- `RND`: deterministic 16-bit LCG of ours (documented, not MS's):
  seed' = (25173*seed + 13849) mod 65536, value = seed'/65536 in
  [0,1).  `RND(n>0)` and bare `RND` advance; `RND(0)` repeats the
  last value; `RND(n<0)` reseeds with ft16(n) then advances.
  Seed/last live at RNDSEED $3A36 / RNDLAST $3A38 (4 bytes).
  First seed at cold start: $0001.
- `SQR(x)`: Newton (g = (g + x/g)/2 from g = (x+1)/2), 16
  iterations with an early exit on g^2 == x; x < 0 -> ?SYNTAX;
  SQR(0) = 0.
- `x ^ n`: repeated squaring, exponent truncated toward zero;
  |n| >= 32768 -> ?SYNTAX; n < 0 computes 1 / x^-n; 0^0 = 1,
  0^-n -> ?SYNTAX.  Non-integer exponents are [TBD] (exp2/log2
  later; the oracle supports them, so this closes only when the
  trig tier lands).
- `INT/ABS/SGN/RND/SQR` join KTAB (SGN $B2, INT $B3, ABS $B4,
  SQR $B9, RND $BA, the 10A-1 pins) so CSAVE bytes stay identical
  to synth/tokens.py's tokenize_body.

## 10C-3 design decisions [S 2026-11-30, spec before code]

**Tape codec.**  CSAVE/CLOAD ride the monitor's own byte routines
(wbyte/rbyte/wr_sync/hunt_sync, tail-appended in 10B/Stage 9): the
build injects their addresses as contract EQUs (unpinned; only their
existence is validated, since only the monitor side must stay
byte-stable).  Cassette timings therefore cannot drift between banks.

**File format.**  CSAVE "NAME" writes `[sync 12xFF + 00][name 6][sync]`
then one record per program line: `[link w][line# w][tokenized body]
[$00]`, and finally `[tpause][10 x $00]`.  Links live in the
tokenized address space (the writer emits them via CURLINE like the
oracle's VCUR); the reader ignores their values.  The end rule is the
10-zero gap; mid-stream zero runs are at most 2 (body terminator plus
one), counted in a consecutive-zero counter C preserved across
inserts via VARID.

**Stage-then-detok.**  The reader stages the RAW tokenized body at
`[PTOP, PTOP+$3F]` first, then expands ASCII into `[PTOP+$40,
PTOP+$7F]` with the tape paused mid-byte.  Reason: the detokenizer's
RTAB walk for one token can exceed a tape bit cell and slip rbyte's
start bit (observed on late-table tokens).  With staging, the tape
loop per byte is rbyte + clc + one store, and the detok window is
never used as the detok INPUT (the stage is) nor as LBUF (LBUF is the
INPUT LINE the command came from; detoking over it destroyed the
command text es_next still had to check).

**tpause.**  After each record's terminator the writer idles the tape
level ~160kT.  The reader's O(store) work (detok + insert + relink)
runs behind that idle: an insert with no tape idle stalls the reader
past cell boundaries and slips it into a stable one-cell-behind
phase.  End-gap zeros with a run count >= 2 must NOT be detokenized
either (nothing was staged); detoking there reads RAM at PTOP as an
empty-body record and inserts mid-gap with no idle to hide behind.

**Name handling and merge.**  CLOAD "NAME" hunts the name, skips
mismatched files by their 10-zero gap, merges records over the
resident program through the ordinary insert path (replace/delete
semantics free), and prints "FOUND: NAME" only at cl_done (deferred:
printing between the name and the second sync slips cell framing,
the stage-9 lesson).  ?OM is now distinct: the store check on the
CLOAD path uses LOADTOP (see findings), the control-stack check fires
at frame 7 of 6, and cl_sto still ?OMs a body whose ASCII expansion
would overflow the detok window.

## 10C-3 findings [C 2026-11-30]

Eight bugs found and fixed this stage, all verified by rebuild plus
the round-trip smoke and the 14-test suite:

1. **cl_tmatch destroyed its pointer** loading the loop counter into
   D = the HIGH byte of the DE keyword pointer; expansions copied RAM
   garbage of coincidentally right length.  Counter now in L.
2. **cs_tail's `xor a` was outside the wbyte loop**: wbyte exits with
   A=$01 (stop-bit leftover clobbers AF per its contract), so
   end-gap zeros #2-#10 were written as $01.  `xor a` moved inside.
3. **End-gap continuation**: a staged-body zero with run count c==1
   is a record terminator (detok + insert); c>=2 must `jp cl_rec`
   with NO detok (see design: an empty-body insert mid-gap stalls the
   reader kT and shifts its phase; observed as a $01 storm).
4. **CURPTR**: cl_detok repurposes the parse cursor, so x_cload saves
   the post-name input cursor on the machine stack and cl_shown
   restores it before es_next.
5. **Detok output window moved off LBUF** to [PTOP+$40, PTOP+$7F];
   LBUF is the input line.  cl_bend recomputes the body length against
   the new window; cl_sto overflow now ?OMs instead of ?SYNTAX.
6. **cl_stage0 NUL-fills (GTARG)** before branching: the tape zero
   terminator is not itself staged, and stale nonzero bytes from
   earlier detok windows follow the staged body (record 50's body ran
   on into stale RAM).
7. **Stray ?SYNTAX after "FOUND:"**: after a direct command returns,
   el_stmt reads GTARG as a pending direct GOTO and calls find_line,
   which misses and errors.  csv_tok counted tokenized bytes into
   GTARG and cl_detok used GTARG as its cursor, so BOTH tape commands
   left it nonzero.  cs_tail and cl_shown now zero GTARG before
   `jp es_next`.  Lesson: the 10C-2 top-level commands never es_next
   from the direct loop; the es_next-into-dispatcher contract is wrong
   for direct commands.
8. **REM tail**: csv_tok tokenized keywords after REM while the 10A-1
   oracle tokenizer (and our own detokenizer) store the tail
   verbatim.  csv_tok now stops keyword matching at token $8e and
   copies the tail verbatim.

**The stack-collision bug (the big one).**  A 40-record crafted load
silently degenerated into an endless hunt after record 26, with no
error printed.  Mechanism: the CLOAD reader's call chain
(x_cload -> cl chain -> monitor rbyte/readbit pushes) floors the
machine stack near $3FCE, and every record expands through the stage
window [PTOP, PTOP+$3F] and the detok window [PTOP+$40, PTOP+$7F].
Once PTOP passes ~$3F65 those windows rise into the LIVE stack and
cl_sto's writes overwrite return addresses mid-record (record 26
survived by one byte; record 27's detok restarted endlessly after 7
stores).  The store-full guard PTOP+NEED <= PROGEND was necessary but
not sufficient on this path.  Fix: LOADTOP $3F00, a CLOAD-specific
ceiling checked at each record terminator (cl_chk) before detok, so
the highest window (LOADTOP + insert + $7F) stays clear of the stack
floor with ~$40 slack for intra-frame readbit pushes.  Typed-line
entry keeps the full range to PROGEND (its stack floor is ~$3FDE).
Lesson: RAM-window scratch buffers must be re-audited against the
SP floor of the DEEPEST call chain that uses them, not just against
static RAM boundaries.

**Harness gotchas.**  recorded_pulses() must extend a 0-duration
trailing pulse to one frame (playback tick() skips it, merging the
final two low halves and shifting the reader's bit phase one cell).
Crafted multi-record tapes need a real tpause (~160kT at the
stop-bit level 1) after EACH record: an edge-waiting reader cannot
resync inside an ACTIVE zero-byte run, it edge-locks mid-cell and
stays one cell behind; and a crafted $00 link-lo feeds the
consecutive-zero counter, so the record's own terminator arrives
with c>1 and is treated as end-gap (links must be cumulative
tokenized addresses, i.e. nonzero).  parse_file_block cuts data at
the first 10-zero run, which starts one byte early (the last body
terminator begins the gap run): data == expected[:-1].  The
10C-3 suite header documents all of these for future tests.

## 10C-2 design decisions [S 2026-11-30, spec before code]

**Program store.**  MS-format-shaped records `[link w][line# w][ASCII
body][$00]` at PROG $3B00..$3FDF; PTOP tracks the end.  Records are
physically sorted by line number; links are absolute next-record
addresses, $0000 on the last record.  Insert/replace/delete shift the
tail with LDIR/LDDR and relink by walking PTOP (a link is a hint;
the walk terminates on PTOP, not on $0000).  Replace = delete +
insert; a bare line number deletes.  Overflow of the store (and of
the control stack) reports ?SYNTAX for now; a distinct ?OM error is
[TBD 10C-3].

**Line entry.**  A leading number stores the line; NEW clears the
program, variables and FOR frames; LIST prints "line# body".  A line
without a number executes immediately.  A direct GOTO (and IF ...
THEN number typed directly) runs from the target to the end of the
program; inside RUN, GOTO sets a pending target (GTARG) that the run
loop resolves, so a missing target errors cleanly (?SYNTAX) and
errors unwind via ERRSP to the prompt with the program kept.

**Executor.**  One statement dispatcher (es_top) serves direct and
RUN lines; ':' chains statements; anything but ':' or end-of-line
after a statement is ?SYNTAX.  The run loop processes a record, THEN
follows its link, and advances by re-reading the link from CURLINE
so a FOR-restart (which rewinds CURLINE) is honoured.  IF evaluates
`expr [relop expr]` (relops < > <= >= <> =; true = -1) and either
GOTOs (THEN number), executes the rest of the line (THEN
statements), or skips to end-of-line when false.

**FOR/NEXT.**  16-byte frames on a control stack at CSBASE $3A90
(7 deep): varid, current record, restart cursor (the text position
after the FOR header), limit, step.  NEXT [var] searches top-down,
pops the frames above a match, adds the signed step and signed-
compares against the limit (continue iff var and limit straddle
correctly for the step's sign).  A restart jumps straight back into
the statement dispatcher with the frame's record and cursor, so the
loop body need not be re-tokenized or re-searched.

## 10C-2 findings [C 2026-11-30]

The interpreter was written, then debugged against the emulator with
a bus-write tracer plus a pc-window symbolicator (both throwaway
harnesses; the technique from 10C-1's direct-invoke work paid off
again).  Bugs found and fixed, in order:

1. relink originally walked BY LINKS and treated the $0000 placeholder
   as the end marker, mangling the last record's link; rewritten to
   walk by PTOP and write $0000 only on the record whose successor
   reaches PTOP.  Its bounds check also clobbered DE (the link-field
   address) mid-iteration; the link address now lives on the stack
   across the check.
2. The run loop and LIST tested link == $0000 BEFORE processing the
   record, so the last program line never executed or printed.  Both
   now process first and follow the link after.
3. The delete-shift LDDR destination was computed wrong (reclen -
   srcend, then a bogus negate).  LDDR copies (HL) -> (DE): HL must
   be the SRC end, DE the DST end.  The correct dst end is
   srcend - reclen, computed as sbc + neghl + ex de,hl.
4. The insert-shift LDDR used a double `ex de,hl` that destroyed the
   saved src end (after `add hl,de`, DE held NEED, not the src end),
   so the copy read from ~$0015 and trashed the whole workspace.
   One `ex de,hl` after computing the dst end keeps HL = src end.
5. store_line wrote the record's NUL terminator through (HL) after
   the body LDIR -- but HL ends at the SOURCE (the line buffer), not
   the destination.  The terminator is now written through DE (which
   LDIR leaves at the destination either way).  Until this fix, stale
   bytes silently extended every stored body and misaligned all
   following records.
6. find_line's walk branches were inverted (C means target <
   lineno, which is "missing", not "keep walking"); scmp's contract
   is C = HL < DE, Z = equal.
7. GOTO parsed its target without skipping the space after the
   keyword; f_num does not skip spaces itself, so every `GOTO n`
   errored.
8. The relation cursor handling left the parse cursor ON the relop
   (`dec hl` before the store), so the right operand parsed the
   relop character itself.
9. NEXT kept the step's sign in flags across a `pop af` that
   restored the compare's flags, so every positive-step loop took
   the negative-step branch after one iteration.  The step is now
   loaded into BC before the compare; BIT preserves carry, so one
   `bit 7,b` after scmp suffices.
10. RUN after NEW executed ghost records: NEW only moves PTOP, and
    the run loop walks links without consulting PTOP.  RUN now
    returns immediately on an empty store (PTOP == PROG).

State after 10C-2: 265 tests (238 suite incl. 58 media skips + 9 10C-1
+ 18 10C-2).  The monitor is untouched this stage, so the 8 KB
product pin and synth.u2 md5 are unchanged; synth16.u2 re-pinned.

## 10C-1 findings [C 2026-11-30]

**Scope.**  The language bank ($A000, entered via the monitor's
`CALL A000`) is an interactive expression evaluator: PRINT, LET (with
the bare `X=...` form), BYE, quoted strings, `;`/`,` separators (no
implicit column gap; a trailing separator suppresses the newline),
16-bit SIGNED integer arithmetic (literals 0..32767; `/` truncates
toward zero; `*` and `+`/`-` wrap mod 2^16; MBF floats remain the
10C-3 concern [TBD]), 26 integer variables A..Z (2 bytes each), and
`?SYNTAX` error recovery that unwinds to a clean prompt.  Grammar in
the `synth/basic.asm` header.  ASCII parsed directly, no
tokenization until 10C-3.

**Inter-bank contract, now build-enforced.**  `synth/build.py`
INJECTS the PUTC/PRSTR/NEWLINE/GETKEY EQUs into the bank source from
the monitor assembler's own label table and validates the pinned
addresses (putc $028B / prstr $0316 / newline $0306), so the bank
cannot drift from the monitor it calls into.  The monitor gained one
tail-appended contract entry, GETKEY ($067E via `b_getkey`: one
keyboard scan, A = key or 0); the bank builds its line input
(echo, backspace, uppercase, NUL-terminate) on top of it.  The 8 KB
product sha pin and the manifest md5s moved accordingly (procedure as
10B-2).  Every future monitor addition must stay tail-appended or
the build fails on the pin check.

**Workspace (base 4K RAM).**  CURPTR $3A00, WRPTR $3A02, ERRSP $3A04
(exec_line stack anchor for error unwinding), RETSP $3A06 (basic
entry anchor for BYE), VARID $3A08, TMPCUR $3A0A, VARS $3A10 (26x2),
LBUF $3A50 (64-byte line buffer).  Monitor occupies $3880-$38C5 +
SP $3FE0; no collisions.

**Emulator bugs found by writing real assembly (the point of the
exercise).**  None in the Z80 core this time; every failure traced
to interpreter-logic bugs, found and fixed in-session: (1) exec_line
consumed the keyword lead character before dispatch, so `X=2+2` and
`P=1` parsed one char late (keyword lead matching moved into the
x_print/x_bye/x_let handlers via chkch, so a keyword mismatch falls
back to assignment with the cursor intact); (2) f_num's mul10 kept
1x accumulator in DE instead of 2x, silently computing 9*n+digit
("PRINT 50*50" gave 45*45 = 2025); (3) f_paren and x_assign both
reloaded HL after evaluating, clobbering the value with the cursor
or the VARS pointer.  Direct-invoke register harness (poke regs, set
SP/pc, run to a HALT loop) proved smul/udiv16 correct in isolation
and pinned the bugs to the parse paths.

## Open issues

No open code issues.  (The CLOAD second-sync re-entry race below was
resolved 2026-12-12.)

## Resolved: CLOAD second-sync re-entry [C 2026-12-12]

**Symptom.** BASIC-file CLOAD with a 5-6 character tape name wedged
after printing "Found: <name>": the first second-sync byte decoded $FF,
then every byte $7F, forever (pc parked in BYTEREAD2/CALCLAG,
$1b4d-$1b90).  Names of 4 characters or fewer loaded.  Seen for our
synthesized waveforms and for the ROM's own CSAVE->CLOAD round trip.

**Root cause: cassette input polarity, not timing.**  A bit cell is
written as OUT levels 0,1,0,1 (four equal halves).  CALCLAG ($1b62)
waits for port 0, then port 1, then times one high half plus the
following low half, i.e. rising edge to rising edge, and each call
consumes exactly one cell.  The emulator fed the written level straight
to port $FC, so the rising edges sat at h1->h2 and h3->h4 and the
measured pair was either (h2,h3), inside the cell, or (h4,h1'), which
straddles two cells.  Which one depends only on where the reader
(re)enters, and it never changes afterwards.  ST_CLOAD prints the name
between the last name byte and the second sync; with 5-6 characters
the print (~12.7 kT measured, all opcode timings correct) ends inside
the second sync's start cell at h2, the cross-cell phase.  There a
stop->start or start->data boundary measures 1040+2072 = 3112 T > the
2628 T threshold, so a lone start cell reads as two 0 bits: $FF frames
decode as $7F and BYTEREAD's 6 x $FF never matches.

**Fix.** The cassette input stage inverts (`aquarius.ports.
TAPE_INPUT_INVERTED`, `tape_input_bit`): a cell written 0,1,0,1 reads
1,0,1,0.  Every rising-edge-to-rising-edge pair is then (h1,h2) or
(h3,h4) of one cell, so the reader is phase-proof from any entry point,
which is evidently what the ROM's design relies on.  [S] for the
circuit itself (no schematic check yet); [C] that it is what the ROM
needs, and it agrees with MAME's CAQ synthesis, where each tone period
is a sine that starts positive and so reads 1 then 0.  Past the end of
a tape the input is silence (tape level 0, port reads 1, as MAME reads
an idle deck); holding the last written level would leave the port low
forever and the synth monitor's readbit, which times the final low
half, never returned (the last BLOAD byte went missing).

The synthetic ROM's readers need no change: monitor readbit times one
low half, and low halves are inside a cell in both polarities.  Its
WRITER did: the bank's CSAVE left the line at the level wbyte ends on
(1) through its slow work (the count pass, keyword matching between
body bytes, tpause), stretching the last stop cell's final half by up
to ~200 kT.  Under the inverting input that half reads low, so the
Mattel ROM's CALCLAG in its (h3,h4) phase took it for a start bit and
readbit blocked through it (the 10C-3 tape tests failed).  The bank
now writes through `tw_byte`/`tw_sync`, which call the monitor's
wbyte/wr_sync and then drop the line to 0: an idle low line reads high
at the port, like silence, and merges with the next start cell's
leading high half.  Bank-side only, so the monitor image is unchanged
(synth.u2 sha256 3a7124ec...); synth20.u2 re-pinned: sha256
58d1dc48cdf9b51095fe07700a5ce4527e073f57e5ff51ddb202b24cedc5f27e,
md5 982e5c94d75060b39374a4c964d89de8.  The reference decoder
(`aquarius.cassette._calclag`) now reads port levels through the same
inversion.

Two unrelated latent bugs surfaced once the decoded synth images were
present (both tests skip on a bare checkout, so CI never ran them):
the manifest had lost the newline between the synth.u2 and synth2.u5
lines, and `AquariusApp.from_directory` still required the synth20
image to be 16384 bytes (the synth16 size) instead of 20480.

**Consequences.** The "patch CAQ names to <= 4 chars" workaround is no
longer needed (the full-chain test keeps its patched name so its
pinned run is unchanged).  Several 10C-3 tape notes (the "one cell
behind" phase slips, deferring "FOUND:" until after the data) were
written under the old polarity; they stay valid as defensive design
but the phase-slip class of bug is gone for the ROM reader.

Tests: `tests/test_stage10_tapes.py` `TestCalclagPhaseProof` (no
media: the inversion, every CALCLAG entry point measures one cell, and
second-sync re-entry from every half of the stop bits and sync decodes
$FF...$00, never $7F; all three fail on the old model) and
`TestCloadNameLengths` (real S2 ROM: 4, 5 and 6 character names and
plain CLOAD of a 6-character file all reach Ok and LIST the program).

## 10C-6: 1.0 release fixes from the listing gate [C 2026-12-12]

Gate 3 was re-worded (Andrew, 2026-12-12): three ORIGINAL period-style
listings (`tests/listings/guess.bas`, `tables.bas`, `sketch.bas`),
typed key by key through the emulated keyboard by `tools/type_in.py`
and checked row by row in `tests/test_listings.py`.  Typing them in
found the gaps below; each has a regression case in
`tests/test_stage10_release.py`.

- **REM** was never in the statement table: any program opening with
  a REM banner stopped with ?SYNTAX.
- **Variable names** were single letters.  Now MS rules: a letter,
  then letters/digits, two significant (`SCORE` is `SC`).  A name
  ends where a reserved word starts (TO THEN STEP GOTO GOSUB AND OR),
  so crunched `FORI=1TO3` and `IFA<BTHEN` parse.  Names are interned
  per kind (numeric, string, array/FN) into 26 slots each; the slot
  is the old letter index, so every VARID-keyed table is unchanged.
  The tables live at $3900-$399B (the monitor's dormant SAVE/LOAD
  payload area, like TAPENM).  A 27th name of one kind is ?OM.
- **FOR/NEXT**: a finished loop returned instead of chaining, so the
  rest of the line was dropped; `NEXT J,I` added.
- **PRINT**: trailing `;`/`,` keep the line open; `PRINT:` prints a
  blank line; `,` tabs to 14-column zones; juxtaposed items
  (`"S"5`) print as with `;`.  (A trailing space after numbers was
  added on 2026-12-12 and removed on 2026-12-13: the S2 oracle prints
  `PRINT "HI";5;-3` as `HI 5-3`, no trailing space.)
- **DEF FN** copied the rest of the line as its body; it now stops at
  `:`.
- **X=A(1)** stored into the array's slot: f_arr clobbered VARID, the
  assignment target.  f_arr now preserves it.
- **READ** into string variables (quoted or bare DATA items) and
  array elements; `READ X:stmt` chains (was ?SYNTAX).
- **INPUT "PROMPT";V**.
- **String garbage collection**: the pool never reclaimed anything.
  At a statement boundary with < 64 bytes free, `str_gc` compacts the
  live blocks (26 string descriptors + 26 array areas) in address
  order and relocates refs inside each moved block (shared and
  zero-copy substrings).  No string temporaries are live between
  statements, so this is safe.
- **SOUND(duration,period)** drives the 1-bit speaker on $FC
  (`duration` cycles, each half `period` loop counts), parentheses
  optional.  It used to start AY channel A (Mini Expander only) and
  leave it sounding.
- **Errors** start on a fresh line and name the running line:
  `?SYNTAX IN 20`, `?OM IN 70`.  Wording stays ours (MS: ?SN ERROR).
- **PRINT CHR$(11)** clears the screen (the monitor's `cls`, now a
  contract label).
- **PSET/PRESET/POINT** use the real 80 x 72 grid: 2 x 3 pixels per
  cell drawn with chargen mosaics at $A0-$BF/$E0-$FF (bits 5 and 7
  set; bit 0 TL, 1 TR, 2 ML, 3 MR, 4 BL, 6 BR).  The old 80 x 24
  version ORed raw bits into the character code and drew
  punctuation.  [TBD: confirm the mosaic code layout against the S2
  chargen oracle.]

- **String arrays** `DIM A$(n)` / `A$(i,j)`: elements are 4-byte
  [len][ptr][pad] slots in the same element areas, named in the array
  table with bit 7 of the second name byte set (so `A(` and `A$(` are
  distinct).  Assignment, reads, READ; `INPUT A$(i)` is not supported
  (?SYNTAX).  The GC walks string-array elements as refs too.
- **DIM lists** (`DIM A(2),B$(3)`) and MS **auto-DIM**: an array used
  before any DIM is dimensioned (10) on first use.
- **Two arrays overlapped** (PR #1 bug): `ar_dptr` computed 6 x slot
  but added 2 x slot, so a second array's descriptor overwrote the
  first's count.

**Product (Andrew's decision, 2026-12-12):** the fixes outgrew the
12 KB bank (12306 bytes), so the bank is now 16 KB at $A000-$DFFF and
the product is `synth24.u2` (24 KB), frontend variant `synth24`.
The monitor `synth.u2` is byte-identical; `synth2.u5` is re-pinned for
the mosaics.

**Still open for 1.0:** program space
(the store is $3B00-$3F60, about 1.1 KB, against about 1.7 KB for
stock BASIC on a 4 KB machine).  Andrew's decision (2026-12-13): 1.0
ships with the 4 KB limit; 16 KB RAM pack support is the 1.1 item
(done 2026-12-14, see "1.1: 16 KB RAM pack" below).

## 10C-7: oracle gates 1 and 2 [C 2026-12-13]

Run locally against the real S2 ROM (decoded from the backup bundle,
local use only, never committed; Andrew, 2026-12-13).

**Gate 1, tape round trip** (`tests/test_stage10_gate1.py`): a seven
line program typed into the real ROM and CSAVEd now CLOADs, LISTs
identically and RUNs with the same output in ours, and the reverse.

- The real ROM writes the record stream with no idle between records.
  Our CLOAD detokenized and inserted each record with the tape still
  running and slipped bit phase on the second record (our own CSAVE
  hid this with `tpause`).  CLOAD now has two phases: the raw stream
  is buffered (above PTOP, then slid to end at LOADTOP), then expanded
  record by record from RAM.  Inserts skip `clr_vars` while LOADFL is
  set (the table would overwrite unread records); CLOAD clears once at
  the end.  ?OM when the store reaches the unread records; a raw body
  over 63 bytes is still ?SN.  `tpause` stays in CSAVE (harmless, and
  older builds need it).
- `bk_hunt`: a sync hunt that aligns on bit cells (the real leader is
  met mid-frame); `readbit` joins the contract labels.
- `GOSUB 100:END` was ?SYNTAX: the target parse required the end of
  the line.  It now also stops at `:` (RETURN continues there).

**Gate 2, Tier 1 set** (`tests/test_stage10_gate2.py`): 30 short
programs covering the Tier 1 statements and functions; the real ROM's
output is pinned in the test (re-verified against the ROM when it is
present), so ours is checked on every checkout.  Letter case is
ignored (our messages are upper case).  Fixes:

- **Number printing** follows the MS rule: scale to six digits,
  round, print fixed when the leading digit's power is -2..5, else
  `d.dddddE+xx` (`1E+06`, `1.23457E+08`, `1E-05`; `.01` but
  `1E-03`).  It used to truncate (3.14159 printed 3.14158) and switch
  to E form only at 1E8.
- **E-notation literals** (`1E10`, `1.5E3`, `5E-1`, also in VAL); an
  `E` not followed by a digit is left for a name.  The fraction and
  exponent scale is applied as one multiply or divide by an exact
  power of ten.
- **Comma zones**: two per line (columns 0 and 14), as on the S2's 38
  column line; a third item goes to the next line.
- **Error messages** use the MS codes: `?SN ERROR` (was `?SYNTAX`),
  `?OM ERROR`, and the new `?UL` (missing line), `?/0`, `?BS`
  (subscript), `?RG` (RETURN without GOSUB), `?NF` (NEXT without
  FOR), `?OD` (out of DATA), `?OV` (float overflow).
- `synth/asm.py` had no NEG: a bare `neg` line was taken as a label
  and assembled to nothing.  NEG (ED 44) added.

Gate 4 (both images rebuild bit-identically) and gate 5 (TOSEC title
boot, `test_stage10b2`) pass.

## 1.1: 16 KB RAM pack [C 2026-12-14]

1.0 capped BASIC at the stock 4 KB (Andrew's decision, 2026-12-13):
the program store ran $3B00-$3F60, about 1.1 KB.  The emulator's bus
already modelled the packs; only the BASIC bank's ceilings were fixed
constants.

- **memcfg** runs once at BASIC entry and sets four words in the
  dormant DATAST area: STRCAPV $39B2 (string pool and array ceiling),
  LOADTOPV $39B4 (CLOAD store and buffer ceiling), TYPETOPV $39B6
  (typed-entry store ceiling) and GCTHRV $39B8 (STRCAPV - GCLOW, the
  statement-boundary GC trigger).  Every former use of the STRCAP,
  LOADTOP and TYPETOP constants reads these words instead.
- **Stock machine:** the words hold the 1.0 values ($3F00, $3F00,
  $3F60, $3EC0), so a bare machine behaves exactly as 1.0.
- **16K+ pack:** every ceiling moves up $4000 ($7F00, $7F00, $7F60,
  $7EC0): about 17.5 KB of program store, with vars and the string
  pool above it.  The ceilings exist to keep clear of the machine
  stack, so the pack is used only when the entry stack is in it
  (RETSP at $7F00 or above, as the monitor's pack-aware `rst_sp`
  leaves it at $7FE0) AND a non-destructive write/read probe at
  $6000 finds RAM.  `CALL A000 3FE0` or `CALL A000 7000` on a pack
  machine therefore keeps the stock ceilings: a stack below $7F00
  would sit under the raised ceilings (review fix, PR #4).
- **32 / 48 KB packs** get the same 16 KB window: the monitor's stack
  is at $7FE0 for any pack, and $A000 up is the language bank.
- Tests: `tests/test_ram_pack.py` (ceilings per configuration, probe
  is non-destructive, DIM A(2000), a 4 KB string array, CLOAD + RUN
  of a 2 KB program that is ?OM on a stock machine, BYE).

## Open decisions [TBD]

- Exact S1 vs S2 token differences (pin before claiming S1 support).
- Float format confirmation (MBF) and rounding behaviour fidelity.
- Whether our dialect gets its own tape name extension marker.
- Emulator ROM-size plumbing details (frontend wiring for a second
  synth image).

## Out of scope

WAV tape rendering, printer models, disk, anything post-1990.
