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
  untouched.  The bank currently holds the Stage 10C entry stub
  (`synth/basic_stub.asm`): "SYNTH BASIC 0.1", a not-yet-implemented
  notice, and return to the monitor.  Emulator support: optional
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
3. **Book listings:** at least three real period magazine listings
   type in and RUN correctly.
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
10B-2 monitor BLOAD/CALL; one title boots.
10C-1 expression evaluator + PRINT/LET in the extended ROM.
10C-2 control flow (GOTO/IF/FOR), line editor, LIST/NEW/RUN.
10C-3 tape in the token format; oracle round-trip gate.
10C-4 Tier 1 completion; magazine-listing gate.

## Open decisions [TBD]

- Exact S1 vs S2 token differences (pin before claiming S1 support).
- TOSEC ML block structure and load addresses (10B-1).
- Float format confirmation (MBF) and rounding behaviour fidelity.
- Whether our dialect gets its own tape name extension marker.
- Emulator ROM-size plumbing details (frontend wiring for a second
  synth image).

## Out of scope

WAV tape rendering, printer models, disk, anything post-1990.
