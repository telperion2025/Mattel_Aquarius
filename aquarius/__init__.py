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
    aquarius/memory.py     64K map, cart slot, software-lock XOR, VDP attach
    aquarius/video.py      TMS9928A VDP stub + 40x24 text-layer decode
    aquarius/ports.py      I/O port decode ($FC/$FD/$FE/$FF, $F0-$F7, $00-$07)
    aquarius/cassette.py   .WAV-out tone writer + edge-measuring loader
    aquarius/sound.py      1-bit speaker channel + AY-3-8910 mixer hook
    aquarius/ay38910.py    from-scratch AY-3-8910 core
    aquarius/keyboard.py  6x8 matrix, host-key mapping, scan acceptance
    aquarius/machine.py   wiring, reset, vsync timing, frame scheduler
    aquarius/frontend_tk.py  tkinter primary frontend
    aquarius/frontend_pygame.py  pygame secondary frontend
"""

__version__ = "0.1.0"
