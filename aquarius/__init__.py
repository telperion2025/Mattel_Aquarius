# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Mattel Aquarius emulator core (Python-first, from-scratch).

From-scratch software emulator of the Mattel Aquarius home computer
(Radofin design, released by Mattel Electronics, June 1983), per
docs/aquarius/design-spec.md and the Flint hand-off brief
(docs/aquarius/handoff-flint.md).

House doctrine: spec before code, [C]/[S]/[TBD] confidence marks in the
design spec, Python first (Numba/Cython escalation only if needed),
macOS/Linux targets, from-scratch cores, no third-party source in the
emulator code.

Module layout (mirrors docs/aquarius/design-spec.md):

    aquarius/cpu.py        thin binding to the shared Z80 campaign core
    aquarius/memory.py     64K map, cart slot, software-lock XOR
    aquarius/video.py      memory-mapped 40x24 text layer + renderer
    aquarius/ports.py      I/O port decode ($FC/$FD/$FE/$FF, $F0-$F7;
                          decoded on the low address byte only)
    aquarius/cassette.py   ROM-derived tone codec + virtual tape deck
    aquarius/sound.py      1-bit speaker channel + AY-3-8910 mixer hook
    aquarius/ay38910.py    from-scratch AY-3-8910 core
    aquarius/keyboard.py  8x6 matrix (ROM decode tables), host-key mapping
    aquarius/machine.py   wiring, reset, vsync timing, frame scheduler
    aquarius/frontend_tk.py  tkinter primary frontend
    aquarius/frontend_pygame.py  pygame secondary frontend
"""

__version__ = "0.1.0"
