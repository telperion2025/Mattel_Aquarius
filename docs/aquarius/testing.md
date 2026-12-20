# Testing the Mattel Aquarius emulator

**Status:** complete (2026-11-29) — 177 tests, ~2 minutes, all green at
HEAD. This is the testing guide for the whole suite: how to run it,
what each stage's tests prove, and the one manual pass that remains.

## Running the suite

Prerequisites: Python 3 (stdlib only — no third-party packages, no
native dependencies, no display), and a user-supplied ROM set (see
`docs/aquarius/media.md`):

```
python3 tools/verify_roms.py decoded/roms   # aq.u2 + aq2.u5
python3 -m unittest discover -s tests
```

No ROMs, cart dumps, or tape images are distributed with the repository.
Place your copies in `decoded/roms/` (or pass another directory to the
frontend). Tests that need them are `skipUnless`-guarded, so the suite
also runs (degraded) on a bare checkout; a full green run needs the two
required ROMs.

Single stage, verbose:

```
python3 -m unittest tests.test_aquarius_stage4 -v
```

Expected: `Ran 177 tests ... OK`, about two minutes on a laptop (the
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
| `test_aquarius_audio.py` | 2-5 | Sample rendering, AY tone mixing, speaker levels, machine audio hook, reset reattachment |
| `test_aquarius_frontends.py` | 6-7 | Headless pygame loop (RGB frames, quit), Tk tick rate |
| `test_zex.py` | 0 | Minimal CP/M BDOS harness used by the ZEXALL/ZEXDOC runner |
| `test_listings.py` | 10 | Release gate 3: three original period-style listings typed in through the keyboard and RUN, screens checked row by row |
| `test_stage10_release.py` | 10 | 1.0 BASIC fixes found by the listings (REM, names, PRINT, READ/INPUT, string GC, SOUND, errors, CHR$(11), PSET) |
| `test_stage10_gate1.py` | 10 | Release gate 1: CSAVE on the real S2 ROM, CLOAD/LIST/RUN in ours, and the reverse (needs the decoded ROMs) |
| `test_stage10_gate2.py` | 10 | Release gate 2: 30 Tier 1 programs against the S2 ROM's pinned output (pins re-checked against the ROM when present) |
| `test_ram_pack.py` | 1.1 | Synthetic BASIC on a 16 KB RAM pack: ceilings per configuration, big arrays/strings, CLOAD + RUN of a program too big for stock RAM |

(Stage 2's machine-level acceptance lives inside the stage-3 module;
there is no `test_aquarius_stage2.py`.)

### Optional CPU conformance

The focused tests cover the ED/IM/RRD/RLD, indexed, CP/BIT/DAA and
block-I/O rules.  For a full instruction-level run, supply a CP/M
`zexall.com` or `zexdoc.com` (not distributed) and use:

```sh
python3 tools/run_zex.py path/to/zexall.com --max-steps 1000000
```

The harness traps BDOS functions 0, 2 and 9.  ZEXALL is very slow under
CPython; run it with `pypy3` for a practical full pass, or use a bounded
`--max-steps` smoke run.

**Latest full run (2026-11-29):** ZEXDOC and ZEXALL both completed with
**0 CRC errors** (5,764,169,474 instructions each).  PyPy 3.12 took about
three minutes per binary.  The run exposed and fixed four documented/
undocumented flag bugs: DEC's signed-overflow boundary, `ADD IX,IX` /
`ADD IY,IY` using HL, LDI/LDD clearing S/Z, and the swapped Y/X bits in
LDI/LDD/CPI/CPD.  Binaries are GPL-2.0, not stored here; source:
<https://github.com/agn453/ZEXALL>.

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
- VSYNC: low for the first 2.8 ms (`VSYNC_T`) of each 59,998 T frame,
  high during active scan
- audio: 44,100 samples/s; the engine clocks the AY at CPU/2

## The one manual pass: tkinter

The widget layer (`aquarius/frontend_tk.py`) cannot be tested here:
it needs a display and libtk, and the sandbox forbids package
installs. Host audio is optional: install `pygame` to enable
`pygame.mixer` playback; without it the frontend runs silently. It is a thin view over the model, and everything it calls
is covered headless — but it deserves one manual pass on a
display-bearing host:

```
python3 -m aquarius.frontend_tk decoded/roms
```

[C 2026-12-15] Partial pass under Xvfb (Tk 8.6.14, Linux, the
PyInstaller build of `aquarius/app.py` with the built-in synth24 ROM,
keys sent with xdotool): the screen renders, typed keys reach the
machine (`CALL A000`, `PRINT 6*7` shows 42), the File and Machine
menus open, a RAM-pack change and File > Quit persist the settings,
and the window holds 59-60 fps.  The run found and fixed two bugs: Tk
rejected the base64 PPM so the screen never drew, and the frame
scheduling held the machine to about a third of real speed.  Items
3-8 below (real ROMs, carts, audio) still need a desktop pass.

[C 2026-12-20] Usability pass, checked under Xvfb (Tk 8.6, Linux,
`python3 -m aquarius.app`, keys and clicks sent with xdotool): F2
starts BASIC; fast typing (10 ms between keys) loses no characters;
Ctrl+Shift+V types a pasted listing in and RUN works; F10 shows the
PAUSED overlay; F1 opens Getting started; the File and Machine menus
show their shortcuts; View > Zoom 2x resizes the window and
Ctrl+Shift+Q saves it in settings.json.  The model side (key queue,
paste, Start BASIC, copy screen, status summary) is covered headless
by `tests/test_ui_model.py`.  macOS (Cmd shortcuts, the application
menu's Quit) still needs a pass on a Mac.

Checklist:

1. Boot splash renders (black on cyan), RETURN reaches the Ok prompt.
2. Type `PRINT 2+2` — screen shows `4`.
3. File > Mount cartridge: pick
   `decoded/roms/tron-deadly-discs-1982-mattel.bin`; reset; title
   renders; SPACE starts the attract screen (with Mini Expander on,
   sound-driver port traffic shows in the Monitor).
4. Machine > Monitor (debugger) window: registers, disassembly around pc, RAM
   dump update live; pause (F10) freezes them.
5. Turbo x50 visibly speeds the machine; RAM-pack radio and Mini
   Expander toggle rebuild the machine.
6. File > Screenshot: a colour PNG; File > Save/Load snapshot round
   trips a typed program.
7. Start with an empty ROM directory: the no-ROM shell banner appears;
   File > Load ROM folder verifies and boots the real machine.
8. With `pygame` installed, load a sound-producing cart (TRON) and
   confirm AY + 1-bit speaker audio; without pygame, confirm the UI
   still runs silently.

## Interpreting failures

- Missing user-supplied ROMs → a wall of skips, not failures. See
  `docs/aquarius/media.md` and run `tools/verify_roms.py decoded/roms`.
- Anything asserting a specific screen string failing with a near-miss
  usually means typing was too fast: the debounce expectations above
  are floor values, not decoration.
- If a cart lock test fails with a key mismatch, suspect the cart
  dump, not the algorithm: the key is derived by the ROM from the
  cart's own header, so a corrupt byte anywhere in $E003-$E00F changes
  it.
