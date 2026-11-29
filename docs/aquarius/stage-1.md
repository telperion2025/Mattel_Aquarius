# Stage 1 — Memory map + bus, boot to BASIC

**Status:** complete — Stage 1 acceptance green (2026-11-29).

(Corrected 2026-11-29, repo review: this file still described the fictional
TMS9928A renderer, the old pre-complemented keyboard protocol, a "3.6 ms PAL"
vsync and wrong frame math.  The sections below now describe what actually
shipped; the corrections are dated, per house style.)

## What

The Aquarius personality layer that lets the shared Z80 campaign core boot
the real Microsoft BASIC (subset) ROM and reach the boot splash:

- `aquarius/memory.py` — `AquariusBus`: 64K memory map
  - `$0000-$1FFF` BASIC ROM (user-supplied `decoded/roms/aq.u2`, S1
    default / `aq_s2.u2` S2; read-only, 8 KB) [C]
  - `$2000-$27FF` character generator ROM, bus-visible (read-only, 2 KB) [C]
  - `$3000-$3FFF` 4 KB stock RAM (screen $3000 40x24 char matrix,
    colour $3400 per-cell, system $3800, user $3900+) [C]
  - `$4000-$BFFF` expansion RAM as 16 KB packs (16 or 32 KB) [C]
  - `$C000-$FFFF` 16 KB cartridge slot, software-locked via $FF XOR
    pattern on reads; cart writes are ignored (ROM).  With no cartridge
    mounted, the 48 KB expansion option's third 16 KB pack maps here [C/S]
  - unmapped gaps read open bus ($FF); writes discarded
- `aquarius/ports.py` — I/O port decode, **low address byte only** [C,
  fixed 2026-11-29: the ROM's `OUT/IN (C)` uses C=$FC with working data in
  B, so a full-16-bit decode never saw a tape port access]
  - `$FC` cassette/speaker out (D0) / tape in (D0), shared 1-bit channel [C]
  - `$FD` vertical sync (read, D0); CP/M mapper (write, D0) [C]
  - `$FE` serial printer out (D0) / CTS (read, D0) [C]
  - `$FF` write: software-lock XOR pattern; read: keyboard row data
    (RAW bits: key down = 0, idle = 0xFF; the ROM complements itself) [C]
  - `$F0-$F7` Mini Expander: AY-3-8910 register ports [S]
  - `$00-$07` **never existed**: the hand-off brief wrongly described a
    TMS9928A VDP on I/O ports; the real Aquarius has no VDP chip (video
    RAM is memory-mapped at $3000/$3400) and no such port block
- `aquarius/video.py` — 40x24 text-layer decode + renderer
  - character matrix $3000, colour matrix $3400 (one byte per cell,
    fg = high nibble, bg = low nibble [TBD #2]) [C]
  - flat greyscale framebuffer 40x24 cells x 8x8 pixels, 8bpp;
    inverse-video bit 0x80; frontends only blit (design-spec §4)
  - (The old "`VDP` stub / VRAM 16K name table" description was fiction.)
- `aquarius/keyboard.py` — `KeyboardMatrix`: 8-column x 6-row matrix,
  raw scan protocol (`IN A,(C)` returns raw row bits, key down = 0;
  ROM col 0 = B=$FE ... col 7 = B=$7F; SHIFT/CTRL are physical keys in
  column 0) [C, corrected with Stage 2 — full detail in `stage-2.md`]
- `aquarius/machine.py` — `AquariusMachine` scheduler
  - Z80A 3.579545 MHz (7.15909 MHz crystal / 2), NTSC 59.6611 Hz →
    59,998 T-states/frame [C, reconciled against MAME in Stage 7]
  - one maskable INT pulse/frame (IM1, vector $0038) [C/S]
  - vsync window $FD bit 0 (~2.8 ms NTSC = 9800 T) [C]
  - reset state per kernel boot vectors (PC=$0000, SP=$38A0, IM1) [C]

## Acceptance

- Real user-supplied BASIC ROM (`decoded/roms/aq_s2.u2` + charset
  `aq2.u5`, MD5-verified via `python3 tools/verify_roms.py`) boots headless.
- Run 60 frames (60 x 59,998 ≈ 3.6M T-states); decode the memory-mapped
  text layer; assert boot splash text present: `"BASIC"` and
  `"Press RETURN key to start"`.
- `tests/test_aquarius_stage1.py` green; `tests/test_z80_regress.py`
  green unchanged; Z80 core tests are the shared campaign asset and
  must never regress.

## Stage boundaries crossed

| Hand-off stage | Result |
|---|---|
| Stage 0 | Z80 core transplant — verbatim, green (see `stage-0.md`) |
| Stage 1 | Memory map + bus + boot to BASIC — splash text asserted (this file) |
| Stage 2 | Keyboard + typed-line acceptance — complete (`stage-2.md`) |
| Stage 3 | Cassette CSAVE/CLOAD through the real ROM — complete (`stage-3.md`) |
| Stage 4 | Carts (Night Stalker / TRON) — cart slot + software-lock XOR stub in place |

## Deferred to later stages

- Block-graphics glyphs (char codes >= 0x80, 80x72 2x1 sub-cells) [TBD].
- 6821 PIA bank switching of the RAM window [TBD].
- Floppy ports $E8-$EA, CP/M mapper mode — stub only.
- Mini Expander RAM packs beyond 4 KB, joysticks — Stage 4.
