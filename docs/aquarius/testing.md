# Testing the Mattel Aquarius emulator

**Status:** complete (2026-11-29) — 99 tests, ~2 minutes, all green at
HEAD. This is the testing guide for the whole suite: how to run it,
what each stage's tests prove, and the one manual pass that remains.

## Running the suite

Prerequisites: Python 3 (stdlib only — no third-party packages, no
native dependencies, no display), and the decoded resource set:

```
python3 tools/decode_resources.py     # one-time; verifies md5s
python3 -m unittest discover -s tests
```

Everything (ROMs, cart dumps, tape images) lives in `resources/` as
base64 text and decodes into `decoded/`. Tests that need the decoded
set are `skipUnless`-guarded, so the suite also runs (degraded) on a
bare checkout; a full green run requires the decode step.

Single stage, verbose:

```
python3 -m unittest tests.test_aquarius_stage4 -v
```

Expected: `Ran 99 tests ... OK`, about two minutes on a laptop (the
cart boots and cassette round trips dominate).

## Acceptance philosophy

One rule underlies every stage: **the ROM is the ground truth**.
Nothing is stubbed on the acceptance path. The machine boots the real
ROM, the tests type on the real keyboard matrix, and behaviour is
asserted on the real screen RAM:

- Keyboard input goes through the ROM's own scan/debounce/decode
  chain (press-and-hold patterns in the tests match the ROM's debounce
  needs, ~12-14 frames per key).
- Tape save/load runs the ROM's own TAPEBYTE/SAVESYNC/BYTEREAD
  routines over the port-$FC line.
- Cartridges boot through the ROM's XROMCHK signature check and
  checksum-derived key; a wrong key would crash visibly.
- PSG acceptance is the real carts programming the chip through the
  port decode on their own, observed live.
- Even the disassembler is cross-checked against the Kenny Millar ROM
  listing — a comparison that caught three real decoder bugs.

House conventions for tests: headless only, no GUI code in the tested
path (frontend logic lives in the model, `aquarius/frontend_model.py`),
[C]/[S]/[TBD] marks with dated notes where a test pins a fact.

## Suite map

| Test module | Stage | What it proves |
| --- | --- | --- |
| `test_z80_regress.py` | 0 | Shared Z80 core regression (inline FlatBus) |
| `test_aquarius_stage1.py` | 1 | Memory map, text layer, ports, video RAM |
| `test_aquarius_stage3.py` | 2-3 | Tone codec (ROM-derived), CSAVE→CLOAD round trip through the real ROM, synthesised-tape loads |
| `test_aquarius_stage4.py` | 4 | Cart software lock: ROM-derived keys ($86/$3A), title screens, gameplay/attract via the real dumps |
| `test_aquarius_stage5.py` | 5 | AY-3-8910 register semantics, envelope shapes, noise LFSR, port $F7/$F6 decode, cart sound-driver traffic |
| `test_aquarius_stage6.py` | 6 | .CAQ container, PNG encoder, disassembler opcodes + ROM cross-check, frontend model: ROM verify, snapshots, pause/turbo, CAQ tape round trip through the ROM |
| `test_aquarius_stage7.py` | 7 | Colour nibble order (ROM-empirical $06 fill), block-graphics glyphs, colour framebuffer, MAME clock constants |
| `test_aquarius_stage8.py` | 8 | No-ROM shell: floating bus, pc pinned at $38, banner, runtime ROM verification |

(Stage 2's machine-level acceptance lives inside the stage-3 module;
there is no `test_aquarius_stage2.py`.)

## Timing expectations

The machine constants are MAME-reconciled (Stage 7): 7.15909 MHz
crystal, Z80 at /2, 59,998 T per 59.6611 Hz frame. Tests are
frame-based, so they are insensitive to clock tweaks, but a few
calibrated numbers matter if you touch timing:

- key press-and-hold: ~12-14 frames (ROM debounce needs ≥4 scans)
- BASIC boot to Ok prompt: ~90 frames + RETURN
- cart boot to title: ~300 frames; cart + 320 frames of gameplay is
  the sound-driver acceptance window
- CSAVE/CLOAD: ~180 frames each

## The one manual pass: tkinter

The widget layer (`aquarius/frontend_tk.py`) cannot be tested here:
it needs a display and libtk, and the sandbox forbids package
installs. It is a thin view over the model, and everything it calls
is covered headless — but it deserves one manual pass on a
display-bearing host:

```
python3 -m aquarius.frontend_tk decoded/roms
```

Checklist:

1. Boot splash renders (black on cyan), RETURN reaches the Ok prompt.
2. Type `PRINT 2+2` — screen shows `4`.
3. File > Mount cartridge: pick
   `decoded/roms/tron-deadly-discs-1982-mattel.bin`; reset; title
   renders; SPACE starts the attract screen (with Mini Expander on,
   sound-driver port traffic shows in the Monitor).
4. Machine > Monitor window: registers, disassembly around pc, RAM
   dump update live; pause (F10) freezes them.
5. Turbo x50 visibly speeds the machine; RAM-pack radio and Mini
   Expander toggle rebuild the machine.
6. File > Screenshot: a colour PNG; File > Save/Load snapshot round
   trips a typed program.
7. Start with an empty ROM directory: the no-ROM shell banner appears;
   File > Load ROM directory verifies and boots the real machine.

## Interpreting failures

- Missing decoded resources → a wall of skips, not failures. Run
  `tools/decode_resources.py`.
- Anything asserting a specific screen string failing with a near-miss
  usually means typing was too fast: the debounce expectations above
  are floor values, not decoration.
- If a cart lock test fails with a key mismatch, suspect the cart
  dump, not the algorithm: the key is derived by the ROM from the
  cart's own header, so a corrupt byte anywhere in $E003-$E00F changes
  it.
