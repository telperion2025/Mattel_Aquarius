# Stage 8 — The no-ROM shell (design-spec §8 TBD #4, closed)

**Status:** complete (2026-11-29) — the frontend now starts without
ROM images and recovers with verified ones. Full suite green
(132 tests at the time of writing).

## The shell is a real machine model

With no ROM image (the repo never commits ROMs), `AquariusBus(no_rom=True)`
models the machine honestly rather than faking a boot:

- ROM region reads the floating-bus convention **0xFF**; chargen reads
  blank. RAM, RAM packs, the cart slot, the keyboard, the AY and the
  tape deck are all still live.
- The CPU executes 0xFF, which is **RST $38**; the fetch at $0038 is
  again 0xFF, so pc deterministically pins at $0038. That is the
  closest honest model of a real Aquarius without a ROM, and it is
  asserted in tests.
- The frontend's banner ("NO ROM IMAGE LOADED / Use File > Load ROM
  directory...") is drawn by the emulator straight into text RAM and
  is documented as **emulator behaviour, not machine behaviour** —
  nothing pretends the machine booted.

## Runtime ROM loading

- `AquariusApp.reconfigure_roms(rom_dir)` loads and md5-verifies the
  ROM set at runtime (same manifest checks as boot) and swaps the
  shell into a normal machine; a failed verification (tampered image)
  raises `RomError` and the shell survives unchanged.
- The tkinter frontend: a **File > Load ROM directory** menu entry,
  and `main()` now falls back to the shell instead of refusing to
  start when ROMs are missing — the original spec asked for exactly
  this ("falls back to a documented 'no ROM' shell").
- Bug fixed along the way: the default manifest path in
  `from_directory` was resolved relative to the ROM directory's
  parent (wrong for any layout but the repo root); it is now
  module-relative (`aquarius/../docs/aquarius/manifest.md5`).

## What remains on the whole project

One item, and it is not code: the manual tkinter visual pass on a
display-bearing host (this sandbox has no libtk and package
installation is forbidden, so the widget layer is verified by
construction and by the model-level tests only). Everything else in
the design spec is closed: stages 0-8 complete, all acceptance green.
