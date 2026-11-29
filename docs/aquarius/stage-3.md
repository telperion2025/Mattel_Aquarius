# Stage 3 — Cassette: CSAVE/CLOAD through the real ROM

**Status:** complete (2026-11-29) — tape save/load round trip and
synthesised-tape load both work through the ROM's own tape routines,
44/44 tests green.

## What

- `aquarius/cassette.py` — rewritten as the ROM-derived tone codec +
  virtual tape deck (the old Flint codec's constants were wrong: it
  modelled a generic 1200-baud UART with 0.6/1.2 ms mark/space halves at
  a fictional 4 MHz clock; the real format is quite different — see
  below).
- `aquarius/memory.py` — tape playback queue (`set_tape_input`) now arms
  on the first `$FC` read and drives `tape_level`; `bus.tstates` exposes
  the machine clock to recorders.
- `aquarius/ports.py` — **port decode fixed to the low address byte**
  (A0-A7) [C]: the ROM's tape routines do `OUT/IN (C)` with `C=$FC`
  while B holds working data, so the 16-bit port on the bus is `$xxFC`.
  The old full-16-bit decode never matched a single tape OUT — CSAVE
  silently recorded nothing. Base ports ($FC/$FD/$FE/$FF) now decode on
  the low byte; keyboard scan (B = column mask, C = $FF) unchanged.
- `aquarius/machine.py` — publishes `bus.tstates` each step.

## The real tape protocol (all verified from the ROM disassembly,
`resources/tech/aqemu-rom-disassembly.txt`, and empirically against the
running ROM)

- `TAPEBYTE $1b8a`: one start bit (0), 8 data bits MSB-first, 2 stop
  bits (1). Each bit cell (`$1bac`) is 4 half-cycles on port `$FC` at
  levels 0,1,0,1 (B counts 4,3,2,1), each half-cycle a `dec h; jr nz`
  delay of $40 (1 bit, ~1051 T measured) or $80 (0 bit, ~2075 T).
- `SAVESYNC $1bbc`: 12 × `$FF` then one `$00`, each framed.
- `BYTEREAD $1bce` (sync search): 6 consecutive `$FF` then `$00`.
- `BYTEREAD2 $1b4d` (byte reader): hunts a long (0-tone) period as the
  start bit, then 8 × CALCLAG (`$1b62`): each call counts ~36 T loop
  iterations over one measured tone period; count < $49 (73) → 1 bit.
  Phase note: a tape starts with a 0-half after silence, which aligns
  the reader into "pure pair" measurement — verified by feeding the ROM
  synthesised names of $FF/$00/$80…/$01/$AA/$55, all decoded
  byte-perfectly.
- File format (`ST_CSAVE`/`ST_CLOAD`): `[16 × $00 gap + ~1 s pause]
  [sync] [6-byte name] [sync] [program bytes BASTART..BASEND]`. The
  load loop ends after 10 consecutive `$00` bytes; name mismatch →
  "Skip: <name>", read the gap, try the next file; match → "Found:
  <name>". CSAVE requires a name operand (`CSAVE "TEST"`; bare CSAVE
  gives "?MO Error").
- Half-cycle durations measured from the ROM's own OUT timestamps in the
  emulator: 1-tone ≈ 1051 T, 0-tone ≈ 2075 T (+ ~41 T loop overhead on
  each cell's 4th half). Synthesis uses 1040/2072 T — comfortably either
  side of the reader's ~2628 T decision threshold.

## Acceptance (all green, `tests/test_aquarius_stage3.py`)

- Round trip: machine A types `10 PRINT "HELLO"` + `CSAVE "TEST"`; the
  deck records every `$FC` OUT; machine B types `CLOAD "TEST"`, plays
  the recording → "Found: TEST" → Ok → `LIST` shows the line.
- Reference decoder: the recorded ROM waveform parses back to name
  `TEST` + program bytes matching RAM byte-for-byte.
- Synthesised tape: `file_block(b"TEST", prog)` (built purely from raw
  bytes, no CSAVE involved) → `CLOAD "TEST"` → Found → `LIST` → `RUN`
  prints HELLO. This is the entry point for loading external images.
- Unit tests: bit-cell structure, tone/threshold margins, sync framing,
  synth→parse round trip, zero-run truncation semantics.

## Tape deck model

`TapeDeck.record` captures `(tstates, level)` of every `$FC` write;
`recorded_pulses()` returns the waveform with 10 trailing `$00` frames
(the load loop's terminator, which on a real tape is the next file's
gap). `TapeDeck.play(machine, pulses)` mounts a waveform; playback is
armed by the first `$FC` **read** — the moment the ROM actually starts
sampling, i.e. when CLOAD gets past its "Press <PLAY>" RETURN.

## Deferred

- TOSEC `.bin` images (`decoded/tapes/.../Various/*.zip`) are raw memory
  dumps without the CSAVE framing or a load address; loading them needs
  either per-title address metadata or the games' own loaders. [TBD]
- Real `.wav` capture/playback (the pulse model is the codec; WAV
  rendering is a frontend concern).
