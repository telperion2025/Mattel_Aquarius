# Stage 7 — Colour RAM pinned, block graphics, master clock

**Status:** complete (2026-11-29) — colour-nibble semantics closed with
ROM-empirical evidence, the block-graphics render bug fixed, and the
machine timing reconciled with MAME. 92/92 tests green.

## Colour RAM (TBD #2 closed)

- **Nibble order pinned by the ROM itself**: the boot code fills
  colour RAM with **$06** across the screen — fg nibble 0 (black) on
  bg nibble 6 (cyan), the machine's famous default appearance. High
  nibble = foreground, low nibble = background. The existing code
  order was right; it now carries [C] evidence instead of [TBD].
- **New `frame_buffer_colour(bus)`**: RGB framebuffer, lit pixels take
  the cell's fg colour, unlit its bg colour. Screenshots (PNG) and the
  tkinter screen are now colour (RGB PNG / PPM); the greyscale
  contract (`frame_buffer`/`frame_bytes`) is kept for the pygame
  frontend and legacy tests.

## Block graphics — a real bug found and fixed

- The chargen ROM is 2048 bytes = **256 glyphs**. Codes $80-$FF are the
  block-graphics set: coarse 2x1 sub-blocks ($80 bottom-half, $88
  bottom-quarter, $FE right-half...) plus fine detail/dither glyphs
  ($81 left-column line, $AA/$55 dithers). Coarse patterns are about
  two-thirds of the byte vocabulary.
- The old renderer treated bit 7 of the character code as **inverse
  video** and masked the glyph index to 7 bits, so every block code
  rendered glyph $00 (inverted = blank). The Stage 4 "block-graphics
  maze" screens were therefore rendering wrong pixels all along.
- Fix: `glyph()` indexes the full 8 bits; the renderer draws the glyph
  directly. Inverse video on the real Aquarius is done by **swapping
  the colour nibbles in colour RAM**, not by a character bit (tested:
  same glyph, swapped nibbles, different render).
- `glyph()`'s old docstring claim of a 7-bit chargen is corrected with
  a dated note in `memory.py`.

## Master clock reconciled with MAME

[C] The FAQ's nominal "4 MHz" / our Stage 1 "3.5 MHz / 58,333 T" were
placeholder numbers. MAME `aquarius.cpp` runs the machine off a
7.15909 MHz crystal: Z80 at crystal/2 = 3.579545 MHz, video
`set_raw(7.15909 MHz, 458, 0, 352, 262, ...)`, so:

- `FRAME_HZ = 7159090 / (458 x 262) = 59.6611 Hz`
- `T_STATES_PER_FRAME = 458 x 262 / 2 = 59,998 T`
- the AY clock (CPU/2 = 1,789,772.5 Hz) is now consistent with the
  emulated CPU; the hardware-true `AY_CLOCK_HZ = 1,789,773` (=
  111861 x 16 from the vdsteenoven formula) agrees within half a cycle
  — the Stage 5 "2.3% sharp against our own clock" TBD is closed.

All 81 pre-existing tests stayed green under the new timing with zero
recalibration: the suite is frame-based and the tape codec is
T-threshold-based, neither of which the nominal clock underpinned.

## Notes / house marks

- The pygame secondary frontend keeps its greyscale blit contract
  unchanged and inherits the block-graphics fix through `frame_bytes`.
- The stage-6 note "greyscale screenshots... ride on the deferred
  colour-nibble work" is superseded: screenshots are colour now.
