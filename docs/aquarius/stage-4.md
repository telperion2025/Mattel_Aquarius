# Stage 4 — Cartridges: software lock + two real games booting

**Status:** complete (2026-11-29) — both preserved cart dumps (Night
Stalker, TRON: Deadly Discs) boot through the ROM's own signature
check, checksum-derived key and XOR-unscrambled cart bus, reach their
title screens, and run (Night Stalker into its maze arena; TRON's
attract screen animates on its own). 50/50 tests green.

## What

- `tests/test_aquarius_stage4.py` — acceptance: boot each cart, assert
  the ROM-derived latch key ($86 / $3A), title text, and post-SPACE
  gameplay/attract behaviour.
- No emulator code changes were needed for this stage: the cart read
  path (16 K at $C000, XOR with the $FF latch value, plain header
  window) already matched the hardware. This stage is verification of
  that mechanism against the real ROM and real dumps — the campaign
  standard of ROM-as-ground-truth, this time with the lock algorithm
  fully spelled out and each key independently derived by the ROM
  itself inside the emulator.

## The real boot chain (verified against
`resources/tech/aqemu-rom-disassembly.txt` and the running ROM)

1. **Reset → START2 $0041**: `xor a; out ($ff),a` — latch starts at 0,
   so the whole cart bus reads *plain* at first.
2. **XROMCHK signature check**: reads $E00F downward in steps of 2 and
   checks `ld a,(de); rrca; rrca; add a,e; cp (hl)` against the table
   at $0081 (`2b 37 24 24 33 2c`, 7 iterations, $00-terminated,
   ending at DE=$E003). If it fails → control falls back to the
   BASIC/tape boot path; no cart is mounted. Both dumps pass.
3. **Key derivation**: a checksum over the 12 bytes $E003–$E00E with
   weights (A += byte + b, b counting $0C down), then XOR with the
   byte at $E00F → the per-cart key. The ROM writes it to the $FF
   latch, stores it at LASTFF, and jumps through $E010.
4. **From then on** the $FF latch holds the key and the cart bus is
   XOR-unscrambled with it; the header window $E003–$E00F stays plain
   (latch transparent there).

Per-cart keys derived by the ROM inside the emulator:

| Cart | Key | Check |
| --- | --- | --- |
| Night Stalker (1982) | $86 | latch == $86 after boot; "MATTEL" plaintext visible |
| TRON: Deadly Discs (1982) | $3A | latch == $3A after boot; "MATTEL" plaintext visible |

The elegance worth recording: the key is derived from the cart's own
header checksum, so each cart is scrambled with a different byte and
the ROM never stores any key. A wrong key yields a garbage bus and
the jump through $E010 crashes immediately — which is exactly what
the acceptance test would catch.

## Acceptance results

- **Night Stalker**: title ("HOME COMPUTER SYSTEM", "© 1982 MATTEL",
  block-graphics Mattel logo) → SPACE → the maze arena renders from
  chargen block-graphics codes with the score line at the bottom; the
  machine responds to further key presses. The title attract loop
  itself runs with pc in RAM/ROM space (the cart relocates code), so
  no fixed pc range is asserted.
- **TRON: Deadly Discs**: title → SPACE → attract screen that
  animates with no input at all (screen digest changes across
  successive 120-frame windows), the recognisable TRON corridor
  pattern rendering from block codes.

## Notes / house marks

- [C] 2026-11-29: design-spec §7 said the lock pattern was "generated
  from cartridge data on boot [C]... acceptance deferred [TBD #3]" —
  that TBD is now closed: the pattern is the checksum-derived key
  above, and acceptance is two real preserved games. The "pattern
  gated to 0 during I/O operations" phrasing in the spec is
  inaccurate in detail: it is the *header window* $E003–$E00F that is
  plain (transparent to the latch), not I/O cycles generally.
- The AY-3-8910 sound stub remains a stub (do-not-extend warning
  intact); sound is not part of Stage 4 acceptance.
- Colour nibble handling and frontends (tkinter etc.) remain
  deferred items from the design spec, untouched by this stage.
