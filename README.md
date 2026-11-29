# Mattel_Aquarius

From-scratch emulator project for the **Mattel Aquarius** home computer
(Radofin design, released by Mattel Electronics, June 1983). Part of the
Pre-1990 Emulation Campaign; also the demo engine for Dead Silicon Season 1,
episode 2, and a candidate Rogue port platform.

**Status: 0.99 (pre-release).** The emulator itself is feature-complete
(stages 0-8, 177 tests), but 1.0 is held back until: (1) the Git-history
media purge documented in `docs/aquarius/legal-cleanup.md` has been run
(`tools/purge_media_history.sh`), and (2) a synthetic, freely licensable
ROM exists so the project ships its own bootable system image
(see `docs/aquarius/design-spec.md` for the campaign context).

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
  targets is documented in `docs/aquarius/basic-format.md`
- CI: `.github/workflows/tests.yml` runs the unittest suite on Python
  3.12 and 3.13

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
  snapshots, screenshots, pause/turbo and a disassembly monitor.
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

> **Pressingly outstanding:** historical ROM/cartridge/tape blobs remain
> in Git history on the remote. The current tree is clean, but the history
> purge and force-push are still required; see
> `docs/aquarius/legal-cleanup.md`.
