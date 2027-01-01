# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Mattel Aquarius machine: CPU + bus + clock scheduler (Stage 1).

Ties the shared Z80 core to the Aquarius bus with a T-state scheduler.

Hardware constants [C]:

    * Z80A at 3.579545 MHz (7.15909 MHz master crystal / 2, per MAME)
    * NTSC frame 458 x 262 at 59.6611 Hz; vsync window ~2.8 ms
    * frame = 59,998 T-states

Stage 1 behaviour: one maskable video interrupt pulse per frame (IM1, vector
$0038); the Aquarius BASIC boot still has to prove whether its ROM depends on
INT (the scheduler exposes the switch for that test).

Acceptance (hand-off Stage 1): run 1M cycles, decode the text layer,
assert the boot banner text.
"""

from aquarius.memory import AquariusBus
from aquarius.cpu import AquariusCPU

# [C] 2026-11-29 reconciliation against MAME aquarius.cpp: the master
# crystal is 7.15909 MHz; the Z80 runs at crystal/2 = 3.579545 MHz, the
# frame is 458 pixel clocks x 262 lines (set_raw), so the field rate is
# 7159090/(458*262) = 59.6611 Hz and one frame is 458*262/2 = 59,998
# T-states.  The old 3.5 MHz / 58,333 T constants were nominal values
# from the FAQ, ~2.3% slow; they also left the AY clock (CPU/2, hardware
# true 1,789,773 Hz) inconsistent with the emulated CPU.
VIDEO_XTAL = 7_159_090            # master crystal, NTSC [C: MAME set_raw]
PIXELS_PER_LINE = 458             # pixel clocks per scanline [C: MAME]
FRAME_LINES = 262                 # lines per field, NTSC [C: MAME]
CLOCK_HZ = VIDEO_XTAL // 2        # Z80A clock = crystal/2 = 3.5795 MHz [C]
FRAME_HZ = VIDEO_XTAL / (PIXELS_PER_LINE * FRAME_LINES)   # 59.6611 Hz [C]
T_STATES_PER_FRAME = PIXELS_PER_LINE * FRAME_LINES // 2  # 59,998 T [C]
# Display structure: 192 visible lines, vsync window ~2.8 ms (NTSC 2.8 ms
# per MAME's vsync_r timing comment).
DISPLAY_LINES = 192              # visible display lines (stub)           [TBD]
VSYNC_LINE = 224                 # vertical sync generated after this line [S]
VSYNC_T = round(CLOCK_HZ * 2.8e-3)   # 9800 T per vsync window (NTSC)
LINE_T = T_STATES_PER_FRAME / FRAME_LINES   # ~229.0 T per line


class AquariusMachine:
    """One Mattel Aquarius: Z80 + Aquarius bus + frame scheduler."""

    def __init__(self, rom_basic: bytes, chargen: bytes, ram_pack_kb: int = 0,
                 cart: bytes = None, rom_variant: str = "s1",
                 mini_expander: bool = False, no_rom: bool = False,
                 lang_rom: bytes = None) -> None:
        self.bus = AquariusBus(rom_basic, chargen, ram_pack_kb=ram_pack_kb,
                                cart=cart, mini_expander=mini_expander,
                                no_rom=no_rom, lang_rom=lang_rom)
        self.cpu = AquariusCPU(self.bus)
        self.rom_variant = rom_variant        # "s1" (default) or "s2"
        self.total_tstates = 0
        self.frames = 0
        self.interrupts = True
        self._int_pending = False
        self.audio = None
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
        cpu.wz = 0x0000
        cpu._ei_pending = False
        cpu._ei_waited = False
        cpu.int_line = False
        cpu.nmi_line = False
        self.total_tstates = 0
        self.frames = 0
        self._int_pending = False
        self.bus.software_lock = 0x00
        self.bus.tstates = 0
        self.bus.vsync_level = 0

    # ---- Scheduler --------------------------------------------------------
    @staticmethod
    def vsync_level_at(tstates: int) -> int:
        """VSYNC line level at an absolute T-state.

        MAME's Aquarius model drives bit 0 of $FD low during the vertical
        sync/blank window and high during active scan; VSYNC_T is the
        hardware-true 2.8 ms window at the start of the frame.
        """
        return 0 if (tstates % T_STATES_PER_FRAME) < VSYNC_T else 1

    def step(self) -> int:
        """Execute one CPU instruction, return T-states consumed.

        INT is held at the level of ``_int_pending`` until the CPU accepts
        it, so a frame pulse is not lost when IFF1 is temporarily clear.
        """
        cpu = self.cpu
        cpu.int_line = self._int_pending
        accepted = self._int_pending and cpu.iff1
        dt = cpu.step()
        self.total_tstates += dt
        if accepted:
            self._int_pending = False
            cpu.int_line = False
        self.bus.tstates = self.total_tstates   # clock for tape recorders
        self.bus.vsync_level = self.vsync_level_at(self.total_tstates)
        if hasattr(self.bus, "tick"):
            self.bus.tick(dt)     # advance tape-input (EAR) playback
        if self.audio is not None:
            self.audio.tick(dt)
        return dt

    def run_frame(self) -> None:
        """Advance the machine by one NTSC frame (59,998 T-states).

        Asserts one maskable video interrupt for the frame.  The line stays
        asserted until accepted, so DI windows do not silently drop the
        frame tick.  VSYNC is recomputed after every instruction.
        """
        if self.interrupts:
            self._int_pending = True
        else:
            self._int_pending = False
            self.cpu.int_line = False
        start = self.total_tstates
        budget = start + T_STATES_PER_FRAME
        while self.total_tstates < budget:
            self.step()
        self.cpu.int_line = self._int_pending
        elapsed = self.total_tstates - start
        self.frames += 1
        # Mini Expander PSG runs at CPU / 2 [C: MAME DERIVED_CLOCK(1,2)].
        # With an audio engine attached, the engine clocks the PSG instead
        # so samples and register writes stay aligned.
        if self.bus.ay is not None and getattr(self, "audio", None) is None:
            self.bus.ay.step(elapsed // 2)
        self.bus.vsync_level = self.vsync_level_at(self.total_tstates)
        if self.frame_callback is not None:
            self.frame_callback(self)

    def run(self, frames: int) -> None:
        for _ in range(frames):
            self.run_frame()

    # ---- Snapshot (design-spec §9) ------------------------------------------
    def state(self) -> dict:
        c = self.cpu
        return {
            "version": 2,
            "a": c.a, "f": c.f, "b": c.b, "c": c.c, "d": c.d, "e": c.e,
            "h": c.h, "l": c.l, "af": c.get_af(), "bc": c.get_bc(),
            "de": c.get_de(), "hl": c.get_hl(),
            "ix": c.ix, "iy": c.iy, "sp": c.sp, "pc": c.pc,
            "i": c.i, "r": c.r, "wz": c.wz, "im": c.im, "halted": c.halted,
            "iff1": c.iff1, "iff2": c.iff2, "int_line": c.int_line,
            "int_pending": self._int_pending,
            "total_tstates": self.total_tstates, "frames": self.frames,
            "tstates": self.bus.tstates,
            "vsync_level": self.bus.vsync_level,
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
        c.wz = state.get("wz", 0)
        c.halted = state["halted"]
        c.iff1 = state.get("iff1", False)
        c.iff2 = state.get("iff2", False)
        c.int_line = state.get("int_line", False)
        self._int_pending = state.get("int_pending", False)
        self.total_tstates = state["total_tstates"]
        self.frames = state["frames"]
        self.bus.tstates = state.get("tstates", self.total_tstates)
        self.bus.vsync_level = state.get(
            "vsync_level", self.vsync_level_at(self.total_tstates))


__all__ = [
    "AquariusMachine", "CLOCK_HZ", "FRAME_HZ", "T_STATES_PER_FRAME",
    "FRAME_LINES", "DISPLAY_LINES", "VSYNC_LINE", "VSYNC_T", "LINE_T",
]
