# Stage 9 — The synthetic ROM (spec; 0.99 release gate #2)

**Status:** IMPLEMENTED (2026-11-29 [C]). The synthetic ROM builds, boots,
and passes its full test suite (32 tests: assembler encodings, monitor
commands, tape SAVE/LOAD against the reference codec, frontend wiring).
The images are distributed as base64 under `synth/dist/` and decode via
`tools/decode_resources.py` into `decoded/roms/`. Remaining before the
1.0 release: the licence choice (decided 2026-12-15: MIT, see `synth/LICENCE`),
the Git-history media purge script (release gate #1,
`tools/purge_media_history.sh`) must be run locally, and Andrew's
manual tkinter visual pass. Originally specified 2026-11-29 [S].
This is the second of the two conditions holding the project at 0.99
(see README): a clean-room, freely licensable ROM image we can legally
distribute with the repository.

## Purpose

The original Aquarius ROMs (S1 BASIC `aq.u2`, charset `aq2.u5`, S2
`aq_s2.u2`) are not freely licensed and can never ship with this
repository. The Stage 8 no-ROM shell keeps a bare checkout usable, but
only a ROM of our own can make it **self-bootable**. This stage creates
that ROM: written from scratch by us, in our own assembly source,
licensed by the project, built by our own tools.

Doctrine (2026-11-29 [C], see `docs/aquarius/media.md`): the original
ROMs remain the **oracle**. They are obtained and used locally for
fidelity testing of the synthetic ROM; they are never committed or
distributed. The synthetic ROM is the freely distributable outcome.

## Goals and non-goals

**Goals**

- A synthetic system ROM (target 8 KB, memory-mapped at $0000-$1FFF
  like `aq.u2`) and a synthetic character-generator ROM (target 2 KB,
  at $2000-$27FF like `aq2.u5`), both binary images in the repo.
- Full assembly source and a from-scratch build tool in the repo, so
  the images are regenerable and auditable.
- An explicit licence statement for the ROM and its source.
- A fidelity test suite comparing the synthetic ROM's hardware-interface
  behaviour against the real ROMs (locally supplied), per the doctrine
  above.
- The emulator frontends accept the synthetic set as a first-class ROM
  configuration (it is NOT the shell; it boots through the normal
  path).

**Non-goals**

- Cloning Mattel BASIC. We do not re-implement the S1 BASIC interpreter
  line-for-line; a small, honestly-ours command language is enough (see
  Feature scope).
- Synthetic cartridges. Carts stay user-supplied (media.md).
- Bit-perfect visual identity with the Mattel splash. We want the same
  *machine feel* (boot flow, keyboard, cassette), not a counterfeit of
  Mattel's copyrighted screen text.
- Speed by external tools. The assembler is stdlib-only Python, per the
  campaign conventions.

## Licence position [S]

The assembly source and generated images are written from scratch for
this project. The design constraints come from the *hardware*
datasheets (Z80, AY-3-8910, the Aquarius memory/I/O map) and from our
own reverse-engineering notes about the machine's port conventions,
not from copying Mattel code. Kenny Millar's disassembly (retained,
freely distributable with credit) may be *read* as documentation of the
original's interface, but no instruction sequence, data table, or text
string is transcribed from it or from the ROM binary into the
synthetic source. Candidate licences: MIT or BSD-2 for the source;
the binary carries the same terms via a licence file and an in-image
copyright string of our own. Exact licence choice: [C 2026-12-15]
MIT, Andrew's decision "for the moment" (the pre-1990 campaign has no
house licence yet).

## Deliverables

1. A `synth/` package in the repo:
   - `synth/asm.py` — two-pass Z80 assembler (stdlib only). Pass 1:
     label table; pass 2: opcodes. Documented Z80 instruction set only.
   - `synth/rom_synth.asm` — system ROM source (8 KB target).
   - `synth/chargen_synth.asm` (or a generator) — charset ROM source.
   - `synth/build.py` — builds both images, prints final sizes and a
     SHA-256 of each output, and fails if a section overflows.
   - Built artefacts `synth/dist/synth.u2`, `synth/dist/synth2.u5`
     committed to the repo (they are ours; this is the whole point).
2. Manifest: the `synth/dist` hashes added to `docs/aquarius/manifest.md5`
   under a separate "synthetic (distributable)" section so
   `verify_roms.py` and the frontend can verify them like any ROM set,
   without implying they are Mattel images.
3. Frontend support: `AquariusApp` gains a synthetic ROM configuration
   (served by `reconfigure_roms`); tkinter gets a menu option; the
   no-ROM shell stays as the fallback when nothing is supplied.
4. Tests: `tests/test_stage9_*.py` per the acceptance section.
5. This document, updated from SPECIFICATION to complete when done.

## Hardware interface contract (the fidelity surface)

The synthetic ROM must drive the *actual* machine model through the
same conventions the real hardware and ROM use. Every item below is
already implemented and asserted in the emulator, so the synthetic
ROM gets these right or nothing works:

- **Memory map:** ROM $0000-$1FFF, charset $2000-$27FF, RAM $3000
  (screen $3000-$33E7, colour $3400-$37E7), cart $C000-$DFFF.
- **Keyboard (port $FF):** reads return RAW row bits, key down = 0,
  idle 0xFF; B holds the column mask (col 0 = $FE … col 7 = $7F); the
  ROM does IN / CPL / AND $3F itself. Debounce must tolerate ≥4 scans.
- **Cassette (port $FC):** the codec as reverse-engineered in Stage 3:
  each bit = 4 half-cycles (0,1,0,1), half-cycle ≈1051 T (1) /
  2075 T (0), frame = start 0 + 8 bits MSB-first + 2 stop 1s, sync =
  12×$FF + $00, reader threshold <73 counts. The synthetic ROM must
  CSAVE/CLOAD **bit-compatible** frames so tapes cross between real
  and synthetic ROMs inside the emulator.
- **Software latch (port $FF write):** cart key output / `LASTFF`
  convention as in Stage 4; the synthetic ROM writes 0 to the latch
  at boot like the real one (`xor a; out ($ff),a`), so the cart path
  sees a plain bus at $C000 until a cart raises its own key.
- **Reset flow:** RST $00 entry, stack pointer initialised from RAM
  top, interrupts as the machine model provides them.

## Feature scope [S]

Honest minimal machine language, ours, no Mattel strings:

1. **Boot:** init latch, clear and colour-fill the screen (own banner
   identity, exact wording [TBD]), print a version/licence line.
2. **Keyboard line editor:** character decode (own keymap generated
   from the scan layout), echo, backspace, RETURN submits.
3. **Commands [S]:** a minimal command set, roughly: `MEM` (hex dump),
   `POKE addr val`, `PEEK addr`, `CALL addr`, `SAVE "name"` /
   `LOAD "name"` via the cassette codec (the RAM region as payload),
   `CLS`, `HELP`, `VER`. A BASIC subset is explicitly deferred [TBD]:
   commands first; if a BASIC subset is wanted later it is a separate
   stage discussion.
4. **Monitor niceties:** `#` hex input convention, case tolerance,
   error strings of our own.

## Build tool: assembler requirements [S]

- Two-pass, stdlib-only, deterministic output (byte-identical images
  from the same source; asserted by test).
- Sections with fixed origins (`ORG`), `DB/DW/DS` data directives,
  `EQU`, labels, the documented Z80 instruction set as implemented by
  our own core, expression support limited to `+`/`-` and labels:
  enough for a ROM, not a macro language.
- No external assembler is used at any point, and no output of an
  external assembler is committed as ground truth.

## Fidelity and acceptance testing

Per the doctrine, the real ROMs are the oracle, used **locally**:

1. **Interface fidelity (hard gate):** in-emulator, with the real
   ROMs present, capture the port-access traces of key operations
   (boot, key press/release cycles, CSAVE, CLOAD, latch writes); the
   synthetic ROM must produce the same *interface behaviour*: same
   port decode, same raw-bit keyboard convention, same cassette bit
   framing, same latch law. Traces are compared structurally (ports
   and timing laws), never byte-for-byte against Mattel code.
2. **Tape cross-compatibility (hard gate):** CSAVE from the synthetic
   ROM, CLOAD by the real ROM, and vice versa, round-trips a program
   (mirrors the Stage 3 acceptance, now across ROMs).
3. **Cart coexistence:** with a cart mounted (locally supplied dump),
   the synthetic ROM writes latch 0 at boot and does not disturb the
   cart region; cart boot proceeds per the Stage 4 laws.
4. **Self-boot:** a bare checkout with only `synth/dist` present boots
   to the banner and runs the command set; no test requires media to
   pass, and CI on a fresh clone stays green.
5. **Size/licence:** images fit their slots; licence text present;
   build reproducibility (SHA-256) asserted.
6. Tests skip cleanly when `synth/dist` is absent.

## Shakedown ladder (house style)

1. Assembler unit tests: encoding table round-tripped against the
   core's own decoder (every instruction the assembler emits must
   disassemble back to it).
2. Build produces non-overlapping, correctly sized images.
3. Boot to banner on the real machine model (no media needed).
4. Keyboard echo and command loop.
5. Cassette CSAVE/CLOAD self-round-trip.
6. Cross-fidelity vs the real ROMs (requires locally supplied media;
   skip-labelled per testing.md).
7. Frontend menu and manifest verification wired in.

## Open decisions [TBD]

- ~~Exact licence (MIT vs BSD-2)~~ MIT [C 2026-12-15]; the in-image identity string.
- Whether the charset ROM is hand-authored glyph art, generated from a
  spec table, or a mix (licence-clean either way; the Mattel glyph
  bit patterns are not copied).
- BASIC subset: now or never (recommendation: never in Stage 9).
- Whether a second S2-style synthetic variant is ever wanted; one ROM
  first.

## Out of scope

History rewrite mechanics (`legal-cleanup.md`, release gate #1),
cart dumping, WAV rendering, and frontend work beyond menu wiring.

## Implementation notes (2026-11-29 [C])

Delivered as specified, with these concrete results and deviations:

- `synth/asm.py` two-pass assembler and `synth/rom_synth.asm` (monitor:
  VER, HELP, CLS, PEEK, POKE, MEM, CALL, SAVE, LOAD), `synth/chargen.py`
  .  [C 2026-11-30, Stage 10B-2] the command set grew by BLOAD addr
  len (raw code-tape block load, TOSEC framing) and CALL gained an
  optional stack-pointer argument; boot now probes for a 16K+ RAM
  pack and raises SP to $7FE0.  All new code is appended at the image
  tail: PUTC $028B / PRSTR $0316 / NEWLINE $0306 (re-pinned 2026-11-30: the earlier $0286/$0311/$0301 figures were stale; the assembler label table is authoritative) are unchanged.
  (own 5x7 font $20-$7F, quadrant blocks $80-$BF, dither $C0-$FF),
  `synth/build.py` (deterministic; `python3 -m synth.build`).
- Images: `synth/dist/synth.u2` (8192 B, sha256
  112eefc3916740be8af75f050711a2b24b2bdfb8cb03247c1b3229e8aabf23ef,
  md5 8bd218db144e64546936b52cd3dece3a) and `synth/dist/synth2.u5`
  (2048 B, sha256
  fedb6bcf03fe0072539040e881f4032766d09a0e02bf63d77cd2d07a612245de,
  md5 e69a4dafc723aa4281c1d699a2963174). Committed as `.b64`
  companions (the only binaries this repo distributes) and decoded by
  `tools/decode_resources.py` into `decoded/roms/`.
- Tape protocol matches the reference codec bit-for-bit: 12 x $FF + $00
  sync blocks, byte frames of start-0 + 8 data bits MSB-first + two
  stop-1 cells, each bit cell four half-cycles (levels 0,1,0,1), 0-bit
  halves ~2072 T, 1-bit halves ~1040 T, payload 1 KB from $3900.
- Bugs found and fixed while bringing the tape path up, recorded for
  the post-mortem: (a) `whalf` uses B as its delay counter, so `wbit`
  destroyed `wbyte`'s bit counter and SAVE looped forever writing
  data cells; `wbit` now preserves BC (and pops AF before BC, stack
  order matters); (b) the reader printed "FOUND: name" between the
  name and the second sync, and the printing time (thousands of T
  against a running tape) slipped the cell framing exactly one bit
  late, so every loaded byte read as (byte<<1)|1; all messages now
  print after the data phase; (c) `rdhex4` zeroed B inside its loop,
  turning the 4-digit limit into an unbounded parse that swallowed
  stale LINEBUF bytes from a previous longer command ("MEM 3000"
  after "PEEK 3000" dumped $0000); the digit count is now preserved
  across the `add hl,bc`.
- Frontend: "synth" is a first-class ROM variant
  (`AquariusApp.from_directory(..., rom_variant="synth")`,
  `File > Use synthetic ROM` in the tkinter frontend, CLI
  `--rom-variant synth`); the manifest section verifies the images
  like any ROM set.
- Tests: `tests/test_stage9_asm.py` (encodings, determinism),
  `tests/test_stage9_rom.py` (boot/banner/commands, MEM regression),
  `tests/test_stage9_tape.py` (SAVE parse, oracle LOAD, machine-to-
  machine round trip, all byte-exact), `tests/test_stage9_frontend.py`
  (variant tables, manifest md5s, .b64 vs decoded; skips cleanly on a
  bare checkout).
