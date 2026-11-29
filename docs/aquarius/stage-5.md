# Stage 5 — Sound: the real AY-3-8910 (Mini Expander PSG)

**Status:** complete (2026-11-29) — the invented Stage 3 stub was
replaced with a from-scratch behavioural AY-3-8910 grounded in three
agreeing references; the real cart dumps program it through the
verified port decode on their own. 65/65 tests green.

## What

- `aquarius/ay38910.py` — full rewrite. Real 16-register map, 3 square
  voices, 17-bit LFSR noise, one shared envelope generator (the
  classic 8910; per-channel envelopes only exist on the AY8930
  extended mode), I/O ports A/B for the hand controllers, cycle-true
  `step(cycles)` clocking and a `levels()` mixer output. The do-not-
  extend warning is gone: the file is now built on reference ground
  truth, not the old fantasy register file.
- `aquarius/ports.py` — Mini Expander decode fixed [C]: **$F7 = AY
  register select (write-only), $F6 = AY register data (read/write)**.
  The old "register index = port - $F0" decode over $F0-$F7 was an
  invention of the stub and never matched a single cart access. $F7
  reads and all other ports in the block are open bus.
- `aquarius/memory.py` / `aquarius/machine.py` — the PSG is attached
  only when a Mini Expander is present (`mini_expander=True` on
  `AquariusMachine`/`AquariusBus`); a bare Aquarius has `bus.ay =
  None`, as on real hardware. The machine steps the chip at CPU/2
  (MAME `DERIVED_CLOCK(1,2)`) each frame.
- `tests/test_aquarius_stage5.py` — 15 tests: register semantics and
  masks, active-low mixer, envelope shapes, noise LFSR, tone
  frequency, port protocol, and cart acceptance.

## Ground truth (three sources, all in agreement)

1. **vdsteenoven.com/aquarius/psgprog.html** — the Aquarius PSG
   programming article: port $F7 selects the register, port $F6
   reads/writes it; the 16-register map; tone frequency =
   111861 / period, i.e. f = clock/(16·period) with an AY clock of
   111861 × 16 = 1789776 Hz.
2. **MAME `src/devices/bus/aquarius/mini.cpp`** — the Mini Expander
   device: `OUT $F7 → ay->address_w`, `OUT $F6 → ay->data_w`,
   `IN $F6 → ay->data_r`; AY clock = CPU/2, CPU = 7.15909 MHz/2; the
   hand controllers are read through the AY's own I/O registers 14/15
   (port A/B) — there are no separate joystick ports.
3. **MAME `src/devices/sound/ay8910.cpp`** — generator semantics,
   transplanted: 17-bit noise LFSR with input bit = bit0⊕bit3
   ("verified on AY-3-8910 and YM2149 chips"), and the envelope shape
   state machine (CONT/ATT/ALT/HOLD) mirrored from `envelope_t`,
   including the Continue=0 → equivalent Continue=1 shape mapping.

## Acceptance: the real games drive the PSG

Observed live in-emulator (port traffic logged through the new
decode), not synthesised:

- **TRON: Deadly Discs** — the sound driver programs channel A: tone
  period $0384, noise period $1F, amplitude $1F (envelope on),
  envelope period $2710, shape $00 (one-shot decay), mixer $37: a
  textbook envelope-shaped noise burst. ~2800 port operations over the
  title + 300 frames of gameplay.
- **Night Stalker** — writes the mixer register ($3F at attract) and
  re-selects registers continuously (~930 port operations).

Both acceptance tests boot the real dumps with `mini_expander=True`
and assert this traffic — the same ROM-as-ground-truth standard as
every other stage.

## Notes / house marks

- [C] 2026-11-29: design-spec §2's port-map row "$F0-$F7 Mini
  Expander [S]" is now resolved to $F7/$F6 [C]; the old [S] entry and
  the stub's invented decode are corrected in `ports.py`.
- [TBD]: the emulator's machine clock is 3.5 MHz nominal (58333 T per
  frame, per the Stage 1 timing decision), while MAME runs the CPU at
  7.15909/2 = 3.5795 MHz; the AY here uses the hardware-true
  1789773 Hz, so pitch is exact at the register level but ~2.3% sharp
  against this emulator's own CPU clock. Reconciling the master clock
  is a separate, machine-wide timing decision — not smuggled into a
  sound stage.
- [TBD]: static scans of the descrambled carts found stray `IN
  A,($F5)` (Night Stalker) and `OUT ($F2)` / `IN ($F3)` (TRON) byte
  pairs; they sit in data-ish regions and no reference documents any
  device below $F6, so they are treated as false positives (the
  games' relocated RAM code makes static scanning unreliable anyway).
  The runtime log shows no such port accesses.
- Audio *output* (WAV/speaker sink) is deliberately not part of this
  stage: the core exposes `levels()`; the frontend stage will wire a
  mixer.
