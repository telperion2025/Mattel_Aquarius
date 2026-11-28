# Stage 1 — Memory map + bus, boot to BASIC

**Status:** complete — Stage 1 acceptance green (2026-11-29).

## What

The Aquarius personality layer that lets the shared Z80 campaign core boot
the real Microsoft BASIC (subset) ROM and reach the boot splash:

- `aquarius/memory.py` — `AquariusBus`: 64K memory map
  - `$0000-$1FFF` BASIC ROM (user-supplied, S1 `aq.u2` default / S2 `aq_s2.u2`;
    read-only, 8 KB) [C]
  - `$2000-$27FF` character generator ROM, bus-visible (read-only, 2 KB) [C]
  - `$3000-$3FFF` 4 KB stock RAM (screen $3000 40x24 char matrix,
    colour $3400 per-cell, system $3800, user $3900+) [C]
  - `$4000-$BFFF` Mini-Expander RAM packs (16/32/48 KB selectable) [C]
  - `$C000-$FFFF` 16 KB cartridge slot, software-locked via $FF XOR
    pattern (pattern generation deferred; XOR behaviour on external bus) [C/S]
  - unmapped gaps read open bus ($FF); writes discarded
- `aquarius/ports.py` — I/O port decode
  - `$FC` cassette/speaker out (D0) / tape in (D0), shared 1-bit channel [C]
  - `$FD` vertical sync (read, D0); CP/M mapper (write, D0) [C]
  - `$FE` serial printer out (D0) / CTS (read, D0) [C]
  - `$FF` write: software-lock XOR pattern; read: keyboard row data [C]
  - `$F0-$F7` Mini Expander: AY-3-8910 register ports [S]
  - `$00-$07` **removed 2026-11-29**: the hand-off brief wrongly described a
    TMS9928A VDP on I/O ports; the real Aquarius has no VDP chip and no such
    port block (video RAM is memory-mapped at $3000/$3400)
- `aquarius/video.py` — `VDP` stub + 40x24 text-layer decode
  - VRAM 16K, name table at $0000 in text mode, 2 bytes per text entry
    (char + colour) [C]
  - 16-colour palette nibble layout: fg = high nibble, bg = low nibble
    [TBD #2 — nibble order pinned by ROM behaviour in Phase 1] [TBD]
  - flat framebuffer 40x24 cells x 8x8 pixels, greyscale 8bpp
- `aquarius/keyboard.py` — `KeyboardMatrix`: 8x6 scan matrix with ROM-scan
  protocol values (`IN A,(C)` semantics: full scan mask $00, key-down = 1,
  idle = 0, Shift bit 4 / Control bit 5) [C]
- `aquarius/machine.py` — `AquariusMachine` scheduler
  - Z80A 3.5 MHz, NTSC 60 Hz → 58333 T-states/frame [C, corrected 2026-11-29
    from an earlier 4 MHz/PAL assumption]
  - one maskable INT pulse/frame (IM1, vector $0038) [C/S]
  - vsync window $FD bit 0 (3.6 ms PAL) [C]
  - reset state per kernel boot vectors (PC=$0000, SP=$38A0, IM1) [C]

## Acceptance

- Real decoded BASIC ROM (`resources/roms/aq_s2.u2` + charset `aq2.u5`,
  MD5-verified via `python3 tools/decode_resources.py`) boots headless.
- Run 60 frames (~4.8M T-states ≈ 6M cycles); decode VDP text layer; assert
  boot splash text present: `"BASIC"` and `"Press RETURN key to start"`.
- `tests/test_aquarius_stage1.py` (17 tests) green; `tests/test_z80_regress.py`
  (13 tests) green unchanged; Z80 core tests are the shared campaign asset and
  must never regress.

## Stage boundaries crossed

| Hand-off stage | Result |
|---|---|
| Stage 0 | Z80 core transplant — verbatim, green (see `stage-0.md`) |
| Stage 1 | Memory map + bus + boot to BASIC — splash text asserted (this file) |
| Stage 2 | Keyboard + real TMS9928A render — keyboard scan protocol stub in place; host-key → scan acceptance pending |
| Stage 3 | AY-3-8910 PSG stub + cassette (.CAQ load) — AY register stub in place; cassette codec stub in place |
| Stage 4 | Carts (Night Stalker / TRON) — cart slot + software-lock XOR stub in place |

## Deferred to later stages

- Real TMS9928A renderer (palette bit-depth, vsync interrupt line hookup,
  sprite/scroll planes) — Stage 2.
- 6821 PIA bank switching of $2800-$3FFF RAM window — Stage 2.
- Ready/RE PL prompt path (requires RETURN-key decode through full ROM
  keyword tables) — Stage 2 acceptance ("type a BASIC line, see it echoed").
- Floppy ports $E8-$EA, CP/M mapper mode — stub only.
- Mini Expander RAM packs beyond 4 KB, joysticks — Stage 4.
