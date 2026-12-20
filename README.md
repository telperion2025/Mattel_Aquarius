# Mattel_Aquarius

From-scratch emulator project for the **Mattel Aquarius** home computer
(Radofin design, released by Mattel Electronics, June 1983). Part of the
Pre-1990 Emulation Campaign; also the demo engine for Dead Silicon Season 1,
episode 2, and a candidate Rogue port platform.

**Status: 1.0** (all release gates passed 2026-12-13); 1.1 (16 KB RAM
pack for the synthetic BASIC, desktop app) is in progress on main.

**Desktop app:** `python3 -m aquarius.app` runs the emulator as the
packaged app does: it boots the project's own clean-room ROM (type
`CALL A000` for BASIC) and remembers your own ROM folder if you load
one. Builds for macOS (Apple silicon) and Linux are made by
`.github/workflows/package.yml` on `v*` tags; see `packaging/README.md`.

- Design specification: `docs/aquarius/design-spec.md`
- Reference resource collection: `docs/aquarius/resources.md`
- Media setup (user-supplied ROMs, cartridges, tapes):
  `docs/aquarius/media.md`
- MD5 verification manifest: `docs/aquarius/manifest.md5`
- Testing guide: `docs/aquarius/testing.md` (suite map, timing
  expectations, optional ZEXALL runner, the manual tkinter pass checklist)
- Stage 9 spec (synthetic ROM, release gate #2):
  `docs/aquarius/stage-9.md`
- Stage 10 spec (clean-room BASIC, post-0.99 development):
  `docs/aquarius/stage-10.md`; the tokenized BASIC tape format it
  targets is documented in `docs/aquarius/basic-format.md`.  The
  bootable product is `synth24.u2` (8 KB monitor + 16 KB BASIC bank;
  frontend variant `synth24`); type `CALL A000` at the monitor prompt
  to start BASIC.  With a 16 KB (or larger) RAM pack fitted, BASIC
  uses it: about 17.5 KB of program store instead of 1.1 KB (1.1;
  see the "1.1: 16 KB RAM pack" section of stage-10.md).  All five Stage 10 release gates pass (2026-12-13;
  gates 1, 2 and 5 checked against the real S2 ROM locally, with
  gate 2's oracle output pinned in `tests/test_stage10_gate2.py`).
- Type-in listings: `python3 tools/type_in.py tests/listings/guess.bas
  --input "50\r20\r37\r"` types a BASIC listing into the synthetic
  BASIC through the emulated keyboard and prints the screen
- CI: `.github/workflows/tests.yml` runs the unittest suite on Python
  3.12 and 3.13; `.github/workflows/package.yml` builds the app

ROMs, cartridge dumps, and tape images are **not distributed with this
repository**. Supply your own `aq.u2` + `aq2.u5` (and any cartridges/tapes)
under `decoded/roms/` or another directory, then verify them with:

```sh
python3 tools/verify_roms.py decoded/roms
```

The emulator also has a documented no-ROM shell, so the UI and test suite
run on a bare checkout. Do not commit media: `.gitignore` excludes the
usual media directories and `*.caq`.

## Frontends and known limitations

- **tkinter** is the primary frontend: ROM verification, no-ROM shell,
  RAM-pack sizes, Mini Expander, cartridge mount, `.CAQ` tape deck,
  snapshots, screenshots, pause/turbo and a disassembly monitor.  For
  everyday use: Help > Getting started (F1), Machine > Start BASIC
  (F2), Edit > Paste text to type a BASIC listing in, Edit > Copy
  screen text, View > Zoom (remembered by the app), shortcuts shown in
  the menus, and a status bar that always shows the ROM, memory and
  speed.  Fast typing is queued, so no keys are lost.
- **pygame** is the secondary frontend: colour display, audio and a
  headless-testable loop.
- **Audio is optional.** Both frontends try `pygame.mixer`; if pygame is
  not installed (or no mixer device is available) playback is a silent
  no-op. The core emulator and tests have no third-party dependencies.
- The no-ROM shell runs without media; ROM-dependent tests skip on a
  bare checkout.
- Out of scope for v1: Aquarius II, the floppy interface and full CP/M
  bank switching. Snapshot state covers CPU/RAM/expansion/AY/tape; the
  pending host audio buffer is intentionally discarded on restore.

House conventions: spec before code, [C]/[S]/[TBD] confidence marks,
Python-first (Numba/Cython escalation only if needed), macOS/Linux targets,
from-scratch cores, no third-party source in the emulator code.

> **History purged 2026-12-12:** ROM/cartridge/tape blobs were removed
> from all branches' Git history and force-pushed. Clones made before
> that date must be deleted and re-cloned, not pulled; see
> `docs/aquarius/legal-cleanup.md`.
