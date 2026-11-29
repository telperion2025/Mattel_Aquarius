# Mattel_Aquarius

From-scratch emulator project for the **Mattel Aquarius** home computer
(Radofin design, released by Mattel Electronics, June 1983). Part of the
Pre-1990 Emulation Campaign; also the demo engine for Dead Silicon Season 1,
episode 2, and a candidate Rogue port platform.

- Design specification: `docs/aquarius/design-spec.md`
- Reference resource collection: `docs/aquarius/resources.md`
- ROMs / tape images / tech references: `resources/` (binaries stored as
  base64 text; decode with `python3 tools/decode_resources.py`)
- MD5 verification manifest: `docs/aquarius/manifest.md5`
- Testing guide: `docs/aquarius/testing.md` (suite map, timing
  expectations, the manual tkinter pass checklist)

House conventions: spec before code, [C]/[S]/[TBD] confidence marks,
Python-first (Numba/Cython escalation only if needed), macOS/Linux targets,
from-scratch cores, no third-party source in the emulator code.
