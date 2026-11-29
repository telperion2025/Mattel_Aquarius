# Stage 0 — Z80 core transplant

**Status:** complete — shared Z80 core transplanted verbatim, all tests green.

> 2026-11-29 update: the core and its regression tests have since been
> repaired and extended (ED/IM/RRD/RLD, indexed INC/DEC, CP/BIT/DAA flags,
> block-I/O timing). The "unchanged" / "byte-identical" statements below
> describe the original transplant, not the current tree.

## What

- Copied `z80/core.py` unchanged from the `telperion2025/jupiter_ace` campaign
  repo (same file as the TRS-80 Model III's Stage 0 core, hardened through two
  complete emulators: all 252 documented opcodes, CB/ED/DD/FD/DDCB/FDCB
  blocks, X/Y flag bits, SLL, IXH/IXL/IYH/IYL, LD A,I / LD A,R rules, BIT
  n,(HL) flag sources, OUT (C),0, IM0/1/2, NMI, delayed EI, per-opcode T-state
  timing). [hand-off-flint.md Stage 0]
- Brought `tests/test_z80_regress.py` along unchanged (byte-identical; md5
  `78f9b843c92f939a706e76c346a7a836` both sides) plus the `ace.memory.AceBus`
  fixture it imports, and the `z80` package itself; all 13 regression tests pass
  without modification.

## Acceptance

- `python -m unittest tests.test_z80_regress` → OK (13 tests, 0.004 s).
- No changes to the core, its tests, or the bus fixture.

## Stage boundaries crossed

| Hand-off stage | Result |
|---|---|
| Stage 0 | Z80 core transplant — verbatim, green (this file) |
| Stage 1 | Memory map + bus + boot to BASIC — splash text asserted (`stage-1.md`) |
