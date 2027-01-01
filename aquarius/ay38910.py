# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""From-scratch AY-3-8910 sound core (Mini Expander PSG).

[C] 2026-11-29: this file REPLACED the Stage 3 placeholder stub whose
register map was invented (32-register fantasy file).  The stub's own
warning said to rewrite against a reference before any sound work; this
rewrite is grounded in three sources that agree:

  1. vdsteenoven.com/aquarius/psgprog.html — the Aquarius PSG
     programming article: port $F7 selects the register, port $F6
     reads/writes it; the real 16-register map; tone frequency =
     111861 / period (so f = clock / (16 * period), i.e. an AY clock
     of 111861 * 16 = 1789776 Hz = 7.15909 MHz / 4).
  2. MAME src/devices/bus/aquarius/mini.cpp — the Mini Expander
     device: OUT $F7 -> ay->address_w, OUT/IN $F6 -> ay->data_w /
     ay->data_r, AY clock = CPU / 2 (CPU = 7.15909 MHz / 2), and the
     hand controllers are read through the AY's own I/O registers
     14/15 (port A/B), NOT through separate ports.
  3. MAME src/devices/sound/ay8910.{h,cpp} — generator semantics,
     transplanted below:
       - 17-bit noise LFSR, input bit = bit0 XOR bit3, output = bit 0
         ("verified on AY-3-8910 and YM2149 chips", MAME comment).
       - tone square wave: f = clock / (16 * period), period 0 -> 1.
       - ONE envelope generator shared by all three channels (the
         classic 8910; per-channel envelopes only exist on the
         AY8930 extended mode).
       - envelope shape state machine (set_shape + clock) mirrored
         exactly from MAME's envelope_t.

Register map (the real one, 16 registers):

    0/1   channel A tone period fine / coarse (coarse & $0F)
    2/3   channel B tone period fine / coarse (coarse & $0F)
    4/5   channel C tone period fine / coarse (coarse & $0F)
    6     noise period (& $1F)
    7     mixer: bits 0-2 tone OFF (ACTIVE LOW), bits 3-5 noise OFF,
          bit 6 port A output enable, bit 7 port B output enable
    8-10  per-channel amplitude: bits 0-3 fixed volume, bit 4 = use
          envelope generator
    11/12 envelope period fine / coarse (coarse & $0F)
    13    envelope shape/cycle: b3 CONT, b2 ATT, b1 ALT, b0 HOLD
          (write-only: restarts the envelope generator)
    14/15 I/O ports A / B (hand controllers; bit set in reg 7 = output)

Port wiring is in aquarius/ports.py; this module is pure chip.
"""

# AY clock: 7.15909 MHz / 4 (CPU 3.5795 MHz, chip runs at CPU / 2).
# [C] MAME DERIVED_CLOCK(1,2) from the 3.5795 MHz bus; equals
# 111861 * 16 Hz from the vdsteenoven formula.
AY_CLOCK_HZ = 1_789_773

REG_COUNT = 16

# Register indices (names per the GI datasheet / MAME).
AY_AFINE, AY_ACOARSE = 0, 1
AY_BFINE, AY_BCOARSE = 2, 3
AY_CFINE, AY_CCOARSE = 4, 5
AY_NOISEPER = 6
AY_ENABLE = 7
AY_AVOL, AY_BVOL, AY_CVOL = 8, 9, 10
AY_EVFINE, AY_EVCOARSE = 11, 12
AY_EVSHAPE = 13
AY_PORTA, AY_PORTB = 14, 15

_ENV_MASK = 0x0F          # 4-bit envelope step counter


class AY38910:
    """Behavioural AY-3-8910: 16 registers, 3 square voices, 17-bit-LFSR
    noise, one shared envelope generator, I/O ports A/B for the Mini
    Expander hand controllers.

    The host never touches registers directly: it writes the register
    index to `address_w` (port $F7) and the value through `data_w`
    (port $F6), exactly as the Aquarius hardware does.  `step(cycles)`
    advances the generators; `levels()` returns the three 4-bit
    channel outputs (0-15) for the host's audio mixer.
    """

    def __init__(self, clock_hz: int = AY_CLOCK_HZ) -> None:
        self.clock_hz = clock_hz
        self.regs = [0] * REG_COUNT
        self.regs[AY_ENABLE] = 0x00       # mixer: all tone+noise ON at reset
        self._latch = 0                    # register select latch (port $F7)
        # ---- tone generators (per channel) ------------------------------
        self._tone_count = [0, 0, 0]
        self._tone_out = [0, 0, 0]         # square output bits
        # ---- noise generator ----------------------------------------------
        self._rng = 1                      # 17-bit LFSR (must be non-zero)
        self._noise_count = 0
        # ---- envelope generator (shared, classic 8910) -------------------
        self._env_count = 0
        self._env_step = 0                 # MAME envelope_t.step
        self._env_attack = 0
        self._env_hold = 0
        self._env_alternate = 0
        self._env_holding = 0
        self._env_volume = 0
        # ---- I/O ports (hand controllers; idle = all lines high) ----------
        self.port_a_in = 0xFF
        self.port_b_in = 0xFF

    # ---- Bus interface (the only entry points hardware has) --------------
    def address_w(self, value: int) -> None:
        """OUT ($F7),A: select the register for subsequent $F6 access."""
        self._latch = value & 0x0F

    def data_w(self, value: int) -> None:
        """OUT ($F6),A: write the latched register."""
        r = self._latch
        value &= 0xFF
        if r in (AY_ACOARSE, AY_BCOARSE, AY_CCOARSE, AY_EVCOARSE):
            value &= 0x0F
        elif r == AY_NOISEPER:
            value &= 0x1F
        elif r in (AY_AVOL, AY_BVOL, AY_CVOL):
            value &= 0x1F
        elif r == AY_EVSHAPE:
            value &= 0x0F
        if r == AY_EVSHAPE:
            self.regs[r] = value
            self._set_shape(value)
        else:
            self.regs[r] = value

    def data_r(self) -> int:
        """IN A,($F6): read the latched register."""
        r = self._latch
        if r == AY_PORTA:
            # bit 6 of reg 7 set = output: read back the output latch;
            # input: read the peripheral (hand controller).
            return self.regs[AY_PORTA] if (self.regs[AY_ENABLE] & 0x40) \
                else self.port_a_in
        if r == AY_PORTB:
            return self.regs[AY_PORTB] if (self.regs[AY_ENABLE] & 0x80) \
                else self.port_b_in
        if r == AY_EVSHAPE:
            return 0x00                    # write-only on the real chip
        return self.regs[r]

    # ---- Envelope shape state machine (MAME envelope_t, transplanted) ----
    def _set_shape(self, shape: int) -> None:
        self._env_attack = _ENV_MASK if (shape & 0x04) else 0x00
        if (shape & 0x08) == 0:
            # Continue = 0: map to the equivalent Continue = 1 shape.
            self._env_hold = 1
            self._env_alternate = self._env_attack
        else:
            self._env_hold = shape & 0x01
            self._env_alternate = shape & 0x02
        self._env_step = _ENV_MASK
        self._env_holding = 0
        self._env_volume = self._env_step ^ self._env_attack

    def _clock_envelope(self) -> None:
        if self._env_holding:
            return
        self._env_count += 1
        period = self._env_period()
        if self._env_count >= period:
            self._env_count = 0
            self._env_step -= 1
            if self._env_step < 0:
                if self._env_hold:
                    if self._env_alternate:
                        self._env_attack ^= _ENV_MASK
                    self._env_holding = 1
                    self._env_step = 0
                else:
                    # looped an odd number of times -> invert the output
                    if self._env_alternate and (self._env_step & (_ENV_MASK + 1)):
                        self._env_attack ^= _ENV_MASK
                    self._env_step &= _ENV_MASK
        self._env_volume = self._env_step ^ self._env_attack

    # ---- Periods -----------------------------------------------------------
    def tone_period(self, chan: int) -> int:
        fine = self.regs[AY_AFINE + chan * 2]
        coarse = self.regs[AY_ACOARSE + chan * 2]
        return max(1, (coarse << 8) | fine)

    def noise_period(self) -> int:
        return max(1, self.regs[AY_NOISEPER] & 0x1F)

    def _env_period(self) -> int:
        p = (self.regs[AY_EVCOARSE] << 8) | self.regs[AY_EVFINE]
        return max(1, p)

    # ---- Clocking -----------------------------------------------------------
    def step(self, cycles: int) -> None:
        """Advance the generators by `cycles` PSG clock cycles.

        Tone / noise / envelope each count at clock/16 (the same
        division that yields f = clock / (16 * period) for tones).
        """
        cycles = int(cycles)
        if cycles <= 0:
            return
        self._sub_clock = getattr(self, "_sub_clock", 0) + cycles
        units, self._sub_clock = divmod(self._sub_clock, 16)
        for _ in range(units):
            for chan in range(3):
                self._tone_count[chan] += 1
                if self._tone_count[chan] >= self.tone_period(chan):
                    self._tone_count[chan] = 0
                    self._tone_out[chan] ^= 1
            self._noise_count += 1
            if self._noise_count >= self.noise_period():
                self._noise_count = 0
                # 17-bit LFSR: input = bit0 XOR bit3 (MAME, chip-verified).
                self._rng = (self._rng >> 1) | \
                    (((self._rng & 1) ^ ((self._rng >> 3) & 1)) << 16)
            self._clock_envelope()

    # ---- Snapshot state ----------------------------------------------------
    def state(self) -> dict:
        return {
            "regs": list(self.regs),
            "latch": self._latch,
            "tone_count": list(self._tone_count),
            "tone_out": list(self._tone_out),
            "rng": self._rng,
            "noise_count": self._noise_count,
            "env_count": self._env_count,
            "env_step": self._env_step,
            "env_attack": self._env_attack,
            "env_hold": self._env_hold,
            "env_alternate": self._env_alternate,
            "env_holding": self._env_holding,
            "env_volume": self._env_volume,
            "sub_clock": getattr(self, "_sub_clock", 0),
            "port_a_in": self.port_a_in,
            "port_b_in": self.port_b_in,
        }

    def restore(self, state: dict) -> None:
        self.regs = list(state.get("regs", [0] * REG_COUNT))
        self._latch = int(state.get("latch", 0)) & 0x0F
        self._tone_count = list(state.get("tone_count", [0, 0, 0]))
        self._tone_out = list(state.get("tone_out", [0, 0, 0]))
        self._rng = int(state.get("rng", 1)) & 0x1FFFF
        self._noise_count = int(state.get("noise_count", 0))
        self._env_count = int(state.get("env_count", 0))
        self._env_step = int(state.get("env_step", 0))
        self._env_attack = int(state.get("env_attack", 0))
        self._env_hold = int(state.get("env_hold", 0))
        self._env_alternate = int(state.get("env_alternate", 0))
        self._env_holding = int(state.get("env_holding", 0))
        self._env_volume = int(state.get("env_volume", 0))
        self._sub_clock = int(state.get("sub_clock", 0))
        self.port_a_in = int(state.get("port_a_in", 0xFF)) & 0xFF
        self.port_b_in = int(state.get("port_b_in", 0xFF)) & 0xFF

    # ---- Output -------------------------------------------------------------
    def tone_output(self, chan: int) -> int:
        """1 = square wave high (or tone disabled = passes)."""
        if self.regs[AY_ENABLE] & (1 << chan):
            return 1                        # mixer bit set = tone OFF
        return self._tone_out[chan]

    def noise_output(self) -> int:
        return self._rng & 1

    def levels(self):
        """Per-channel 4-bit output levels (0-15), tone AND noise gated.

        A channel is silent only while both its enabled waveform(s)
        are low; the amplitude register (bits 0-3, or the envelope
        generator when bit 4 is set) scales the result.
        """
        mixer = self.regs[AY_ENABLE]
        noise = self.noise_output()
        out = []
        for chan in range(3):
            tone = self.tone_output(chan)
            n = noise if not (mixer & (1 << (3 + chan))) else 1
            amp = self.regs[AY_AVOL + chan] & 0x1F
            if amp & 0x10:
                vol = self._env_volume
            else:
                vol = amp & 0x0F
            out.append(vol if (tone and n) else 0)
        return tuple(out)


__all__ = [
    "AY38910", "AY_CLOCK_HZ", "REG_COUNT",
    "AY_AFINE", "AY_ACOARSE", "AY_BFINE", "AY_BCOARSE", "AY_CFINE",
    "AY_CCOARSE", "AY_NOISEPER", "AY_ENABLE", "AY_AVOL", "AY_BVOL",
    "AY_CVOL", "AY_EVFINE", "AY_EVCOARSE", "AY_EVSHAPE", "AY_PORTA",
    "AY_PORTB",
]
