# Stage 6 — Frontend: tkinter app, .CAQ tapes, snapshots, screenshots

**Status:** complete (2026-11-29) — GUI-independent model with full
headless acceptance (81/81 tests green), tkinter view layered on top.
The widget layer itself needs a display-bearing host for a manual
visual pass [TBD]; every behaviour it calls is tested here headless.

## What

- `aquarius/frontend_model.py` — `AquariusApp`: the tested frontend
  brain. ROM loading with md5 verification against
  `docs/aquarius/manifest.md5` (ROM never committed; the loader
  refuses a mismatched image), machine configuration (RAM-pack sizes,
  Mini Expander toggle, cart slot), pause/turbo frame control,
  PNG screenshots, JSON state snapshots (CPU + RAM + lock + AY
  registers), and the virtual tape deck (mount .CAQ with auto-play;
  eject a CSAVE recording as .CAQ).
- `aquarius/caq.py` — the .CAQ container (design-spec §8's container
  item, closed). Format pinned empirically against the real preserved
  TOSEC dump (Millypede 1983) and consistent with our ROM-verified
  Stage 3 codec: `[12 × $FF + $00] [6-byte name] [12 × $FF + $00]
  [data ending at 10 × $00]` — i.e. the logical CSAVE byte stream
  without the gap leader and pause.
- `aquarius/png.py` — from-scratch PNG encoder (struct + zlib only;
  grey/RGB/palette, filter 0).
- `aquarius/disasm.py` — compact Z80 disassembler for the Monitor
  window. [S] subset: the byte-oriented main set (LD/ALU, immediates,
  inc/dec, stack, jumps/calls), CB rotates/bits, and the common ED
  ops (LDIR family, I/O, IM, 16-bit loads). Unmapped opcodes fall
  back to `db xx`.
- `aquarius/machine.py` — `restore(state)` counterpart to `state()`.
- `aquarius/frontend_tk.py` — the tkinter view: screen canvas
  (PGM-fed PhotoImage, 2x zoom), File menu (cart mount, tape insert,
  recording save, screenshot, snapshot save/load), Machine menu
  (RAM-pack radio, Mini Expander toggle, reset, pause, turbo x1-x50,
  Monitor), status bar, ROM-derived host-key mapping. tkinter is
  imported lazily so the module is importable without Tk. Run:
  `python -m aquarius.frontend_tk [rom_dir]`.
- `tests/test_aquarius_stage6.py` — 16 headless tests covering all of
  the above.

## Acceptance results

- **CAQ through the real ROM**: machine A types a program and CSAVEs
  it; the recording ejects as .CAQ; machine B mounts the .CAQ and the
  ROM's own CLOAD prints `Found: TEST` and LIST restores the program.
- **Snapshots**: a typed BASIC program survives a snapshot → fresh
  machine → restore cycle (LIST shows it), both in-memory and as a
  JSON file.
- **Disassembler vs ground truth**: cross-checked against the Kenny
  Millar ROM listing (`resources/tech/aqemu-rom-disassembly.txt`):
  131 of 137 anchored instruction labels agree. The 6 dissenting
  labels sit at addresses where the hand-listing disagrees with the
  authenticated dump — the ROM is hash-verified and boots by real
  execution, and the listing is a 2000-era manual document; it cannot
  override the binary. The comparison itself caught three real
  decoder bugs before it went green (ALU-group x-field, 8080-legacy
  `ld a,(de)` forms, `dec rp`).
- **PNG captures**: decoded round trip (chunks, CRCs, zlib, pixel
  data) for grey and RGB.
- **ROM verification**: `from_directory` verifies both images against
  the manifest and raises `RomError` on mismatch.

## Notes / house marks

- [TBD] Visual pass on the tkinter layer: this environment has no
  libtk, so `AquariusWindow` is verified by construction (thin view
  over the model) and needs Andrew's one manual run on a display
  host. Everything it calls is acceptance-tested.
- Design-spec §8's "ROM verify on load... falls back to a documented
  no-ROM shell [TBD #4]" — the verify half is done; the no-ROM shell
  remains open (a deliberately degraded mode is a decision worth its
  own pass, not a default).
- Screenshot greyscale follows the Stage 2 renderer rule (lit pixels
  render white only when the cell's foreground colour nibble is
  non-zero); colour PNG capture rides on the deferred colour-nibble
  work.
