# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Mattel Aquarius CPU layer: thin binding to the shared Z80 campaign core.

The Z80 core is the shared campaign asset, originally transplanted from
the Jupiter Ace / TRS-80 Model III project and now maintained at
``z80/core.py`` in this repo (see docs/aquarius/handoff-flint.md for the
historical Stage 0 brief):

    * full documented instruction set: all 252 documented opcodes, the
      CB/ED/DD/FD/DDCB/FDCB blocks;
    * the undocumented corners real software leans on: X/Y flag bits, SLL,
      IXH/IXL/IYH/IYL, LD A,I / LD A,R rules, BIT n,(HL) flag sources,
      OUT (C),0, IM1/IM2 (IM0 accepted as IM1), NMI, delayed EI,
      per-opcode T-state timing;
    * deterministic, bus-agnostic core: memory and I/O are methods on the
      `Bus` object handed in at construction.

All Aquarius personality lives in the bus / machine layer (aquarius/memory.py,
aquarius/machine.py); this module only binds the core.

Stage ladder: docs/aquarius/design-spec.md §shakedown ladder, hand-off brief
docs/aquarius/handoff-flint.md.
"""

from z80.core import Bus, Z80

AquariusCPU = Z80


__all__ = ["Bus", "Z80", "AquariusCPU"]
