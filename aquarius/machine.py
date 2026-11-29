"""Mattel Aquarius machine: CPU + bus + clock scheduler (Stage 1).

Ties the shared Z80 core to the Aquarius bus with a T-state scheduler.

Hardware constants [C / TBD]:

    * Z80A at 3.5 MHz (NTSC machine; MAME's aquarius driver and the
      ArcadeDB machine page both state 3.5 MHz)      [C, corrected 2026-11-29
      from an earlier 4 MHz assumption]
    * NTSC field rate 60 Hz (the Aquarius is a US/NTSC machine; vsync
      window ~2.8 ms)                               [C, corrected 2026-11-29
      from an earlier PAL/50 Hz assumption]
    * frame = 3.5 MHz / 60 Hz = 58333 T-states

Stage 1 behaviour: one maskable video interrupt pulse per frame (IM1, vector
$0038), the pattern the Ace machine adopted after its ROM was verified; the
Aquarius BASIC boot still has to prove whether its ROM depends on INT
(the scheduler exposes the switch for that test).

Acceptance (hand-off Stage 1): run 1M cycles, decode the text layer,
assert the boot banner text.
"""

from aquarius.memory import AquariusBus
from aquarius.cpu import AquariusCPU

CLOCK_HZ = 3_500_000             # Z80A clock, NTSC machine [C]
FRAME_HZ = 60                    # NTSC field rate [C]
T_STATES_PER_FRAME = round(CLOCK_HZ / FRAME_HZ)   # 58333
# Video frame structure [C: design-spec §4]: NTSC frame = 262 lines, display
# on first 192, vertical sync after line ~224; vsync window ~2.8 ms = 9800 T.
FRAME_LINES = 262                # NTSC lines per frame (stub; cosmetic) [TBD]
DISPLAY_LINES = 192              # visible display lines (stub)           [TBD]
VSYNC_LINE = 224                 # vertical sync generated after this line [S]
VSYNC_T = round(CLOCK_HZ * 2.8e-3)   # 9800 T per vsync window (NTSC)
LINE_T = T_STATES_PER_FRAME / FRAME_LINES   # ~222.6 T per line


class AquariusMachine:
    """One Mattel Aquarius: Z80 + Aquarius bus + frame scheduler."""

    def __init__(self, rom_basic: bytes, chargen: bytes, ram_pack_kb: int = 0,
                 cart: bytes = None, rom_variant: str = "s1",
                 mini_expander: bool = False) -> None:
        self.bus = AquariusBus(rom_basic, chargen, ram_pack_kb=ram_pack_kb,
                                cart=cart, mini_expander=mini_expander)
        self.cpu = AquariusCPU(self.bus)
        self.rom_variant = rom_variant        # "s1" (default) or "s2"
        self.total_tstates = 0
        self.frames = 0
        self.interrupts = True
        self.frame_callback = None
        self._reset()

    # ---- Reset ------------------------------------------------------------
    def _reset(self) -> None:
        cpu = self.cpu
        cpu.pc = 0x0000            # Aquarius power-on: Z80 starts at $0000 [C]
        cpu.sp = 0x38A0            # kernel's boot SP (START2: ld sp,$38A0) [C]
        cpu.im = 0x01              # IM1 (INT vector $0038)               [C/S]
        cpu.halted = False
        cpu.iff1 = False
        cpu.iff2 = False
        cpu.a = 0x00; cpu.f = 0x00
        cpu.b = 0x00; cpu.c = 0x00
        cpu.d = 0x00; cpu.e = 0x00
        cpu.h = 0x00; cpu.l = 0x00
        cpu.ix = 0x0000; cpu.iy = 0x0000
        cpu.i = 0x0000
        cpu.r = 0x00
        cpu._ei_pending = False
        cpu._ei_waited = False
        self.total_tstates = 0
        self.frames = 0
        self.bus.software_lock = 0x00

    # ---- Scheduler --------------------------------------------------------
    def step(self) -> int:
        """Execute one CPU instruction, return T-states consumed."""
        return self.cpu.step()

    def _pulse_interrupt(self) -> None:
        """One-frame INT pulse (raises then completes acceptance)."""
        cpu = self.cpu
        cpu.int_line = True
        cpu.step()
        cpu.int_line = False

    def run_frame(self) -> None:
        """Advance the machine by one NTSC frame (58333 T-states).

        Issues the single video interrupt pulse first; the CPU accepts it
        at the next instruction boundary where iff1 allows.
        """
        if self.interrupts:
            self._pulse_interrupt()
        budget = self.total_tstates + T_STATES_PER_FRAME
        while self.total_tstates < budget:
            dt = self.cpu.step()
            self.total_tstates += dt
            self.bus.tstates = self.total_tstates   # clock for tape recorders
            if hasattr(self.bus, "tick"):
                self.bus.tick(dt)     # advance tape-input (EAR) playback
        self.frames += 1
        # Mini Expander PSG runs at CPU / 2 [C: MAME DERIVED_CLOCK(1,2)].
        if self.bus.ay is not None:
            self.bus.ay.step(T_STATES_PER_FRAME // 2)
        self.bus.vsync_level = 1 if (self.total_tstates % T_STATES_PER_FRAME) < VSYNC_T else 0
        if self.frame_callback is not None:
            self.frame_callback(self)

    def run(self, frames: int) -> None:
        for _ in range(frames):
            self.run_frame()

    # ---- Snapshot (design-spec §9) ------------------------------------------
    def state(self) -> dict:
        c = self.cpu
        return {
            "version": 1,
            "a": c.a, "f": c.f, "b": c.b, "c": c.c, "d": c.d, "e": c.e,
            "h": c.h, "l": c.l, "af": c.get_af(), "bc": c.get_bc(),
            "de": c.get_de(), "hl": c.get_hl(),
            "ix": c.ix, "iy": c.iy, "sp": c.sp, "pc": c.pc,
            "i": c.i, "r": c.r, "im": c.im, "halted": c.halted,
            "total_tstates": self.total_tstates, "frames": self.frames,
        }

    def restore(self, state: dict) -> None:
        """Restore a state() snapshot (registers + machine counters).

        RAM/pack contents are NOT part of state(); the frontend model
        snapshot layers them on top (see aquarius/frontend_model.py).
        """
        c = self.cpu
        c.a = state["a"]; c.f = state["f"]
        c.b = state["b"]; c.c = state["c"]
        c.d = state["d"]; c.e = state["e"]
        c.h = state["h"]; c.l = state["l"]
        c.ix = state["ix"]; c.iy = state["iy"]
        c.sp = state["sp"]; c.pc = state["pc"]
        c.i = state["i"]; c.r = state["r"]; c.im = state["im"]
        c.halted = state["halted"]
        self.total_tstates = state["total_tstates"]
        self.frames = state["frames"]


__all__ = [
    "AquariusMachine", "CLOCK_HZ", "FRAME_HZ", "T_STATES_PER_FRAME",
    "FRAME_LINES", "DISPLAY_LINES", "VSYNC_LINE", "VSYNC_T", "LINE_T",
]
