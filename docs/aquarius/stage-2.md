# Stage 2 — Keyboard + real colour-aware text render

**Status:** in progress — real (colour-aware) text renderer landed; keyboard

(Note 2026-11-29: earlier drafts of this doc and the Stage 1 code described the
renderer as a "TMS9928A render". That was an error from the hand-off brief:
the Aquarius has no VDP chip; video RAM is memory-mapped. The fictional VDP
port stub has been removed from the code; the renderer itself is unchanged.)
scan protocol + host-key layer landed; typing acceptance pending the boot
splash RETURN-key decode.

## What

- `aquarius/video.py`: `frame_buffer()` / `frame_bytes()` — flat greyscale
  framebuffer (40x24 cells x 8x8 px, row-major) from the chargen glyph set,
  inverse-video bit (0x80) handling, foreground nibble from the per-cell
  colour byte (high nibble = fg, low = bg; [TBD #2]).  Block graphics
  (chars >= 0x80, 80x72 2x1 sub-cells) deferred with the real TMS9928A
  renderer.  Frontends only blit (design-spec §4).
- `aquarius/keyboard.py`: `KeyboardMatrix` scan protocol (`IN A,(C)`:
  full-scan mask 0x00, complemented row mask, key-down = 1, idle = 0, Shift
  bit 4 / Control bit 5), host interface (`key_down/up/clear`, `press/release`),
  host-key → scan map (A-Z, 0-9, space, RETURN).

## Acceptance

- Boot splash: `"BASIC"` + `"Press RETURN key to start"` rendered from the
  real chargen + colour RAM (Stage 1) — still green.
- Typed BASIC line echo: **pending** — requires the splash → `READY` transition
  (RETURN key decode through ROM KEYCHK/KLOOKUP), which is not yet observable
  headless.

## Deferred

- Real TMS9928A vertical/horizontal counters, sprite planes, PAL/NTSC field
  timing in the frame scheduler (frame timing landed in Stage 1).
- 6821 PIA bank switching of the RAM window.
- Frontends (tkinter/pygame) blit of `frame_buffer`.

## Stage boundaries crossed

| Hand-off stage | Result |
|---|---|
| Stage 0 | Z80 core transplant — verbatim, green (`stage-0.md`) |
| Stage 1 | Memory map + bus + boot to BASIC — splash text asserted (`stage-1.md`) |
| Stage 2 | Keyboard + real TMS9928A render — scan protocol + colour-aware render landed (`this file`) |
| Stage 3 | AY-3-8910 PSG stub + cassette (.CAQ load) — AY stub + cassette codec landed |
| Stage 4 | Carts (Night Stalker / TRON) — cart slot + software-lock XOR landed |
