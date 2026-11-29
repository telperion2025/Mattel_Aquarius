# Stage 2 — Keyboard + typed-line acceptance

**Status:** complete (2026-11-29) — real keyboard matrix on ROM-correct
semantics, boot splash → `Ok` via RETURN through the real ROM scan/debounce/
decode chain, and a typed `PRINT 2+2` → `4` acceptance test, all green.

(Note 2026-11-29: earlier drafts of this doc and the Stage 1 code described the
renderer as a "TMS9928A render". That was an error from the hand-off brief:
the Aquarius has no VDP chip; video RAM is memory-mapped. The fictional VDP
port stub has been removed from the code; the renderer itself is unchanged.)

## What

- `aquarius/video.py`: `frame_buffer()` / `frame_bytes()` — flat greyscale
  framebuffer (40x24 cells x 8x8 px, row-major) from the chargen glyph set,
  inverse-video bit (0x80) handling, foreground nibble from the per-cell
  colour byte (high nibble = fg, low = bg; [TBD #2]).  Block graphics
  (chars >= 0x80, 80x72 2x1 sub-cells) deferred.  Frontends only blit
  (design-spec §4).
- `aquarius/keyboard.py` — rewritten against the real ROM protocol
  (verified from the ROM disassembly, KEYCHK2/KROWCNT/KCOLCNT/KDECODE at
  $1ea2-$1f36, and the decode tables at $1f38/$1f66):
  - Port $FF must return **raw** row bits: key down = 0, idle = 1 (0xFF).
    The ROM does `IN A,(C); CPL; AND $3F` itself — the earlier
    pre-complemented scan value was wrong.
  - Column select: B=$FE selects ROM column 0 … B=$7F column 7. Internal
    key index = col*6 + row, with internal col c ↔ ROM col 7-c.
  - SHIFT = internal col 0 row 4 (`SHIFT_KEY=4`); CTRL = col 0 row 5
    (`CTRL_KEY=5`), both physical keys on the matrix.
  - RETURN = ROM scan code 4 = **internal index 45**; the ROM debounce
    requires the key held for ≥4 scan passes, so acceptance tests hold
    keys ~12-14 frames.
  - Decode tables `ROM_NATURAL_TABLE` / `ROM_SHIFT_TABLE` transcribed from
    ROM $1f38/$1f66 (scans 1-46); `_HOST_KEYMAP` is generated inverted
    from the tables, so the host map can never drift from the ROM's.
- `z80/core.py` — **campaign-core bug fix**: the RET cc table loop
  registered only cc 0-3, so `RET PO/PE/P/M` (0xE0/0xE8/0xF0/0xF8) were
  missing and raised `KeyError`. The Aquarius S1 BASIC ROM hits 0xE8 (RET PE)
  during boot-to-BASIC. Fixed to register all 8 conditions. The same defect
  exists in the shared core in the jupiter_ace and Tandy_TRS80_Model_3
  repos (core files were identical pre-fix) — patch pending there.
  Regression coverage: `TestRetConditions` in `tests/test_z80_regress.py`.

## Acceptance

- Boot splash: `"BASIC"` + `"Press RETURN key to start"` rendered from the
  real chargen + colour RAM (Stage 1) — green.
- RETURN held on the matrix → splash transitions to
  `"Copyright (C) 1982 by Microsoft Inc."` + `"Ok"` prompt — green
  (`TestStage2Acceptance.test_return_enters_basic`).
- Typed line `PRINT 2+2` (each char press/release ~14 frames, RETURN to
  execute) echoes the line and prints `4` — green
  (`TestStage2Acceptance.test_typed_print_2_plus_2`).
- Suite: 34/34 green (`python -m unittest discover -s tests`).

## Deferred

- Real PAL/NTSC field timing in the frame scheduler (frame timing landed
  in Stage 1; NTSC 3.5MHz/60Hz corrected then).
- 6821 PIA bank switching of the RAM window.
- Frontends (tkinter/pygame) blit of `frame_buffer`.

## Stage boundaries crossed

| Hand-off stage | Result |
|---|---|
| Stage 0 | Z80 core transplant — verbatim, green (`stage-0.md`) |
| Stage 1 | Memory map + bus + boot to BASIC — splash text asserted (`stage-1.md`) |
| Stage 2 | Keyboard on ROM-correct raw protocol + typed-line acceptance — complete (`this file`) |
| Stage 3 | AY-3-8910 PSG stub + cassette (.CAQ load) — AY stub + cassette codec landed |
| Stage 4 | Carts (Night Stalker / TRON) — cart slot + software-lock XOR landed |
