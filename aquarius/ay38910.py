"""From-scratch AY-3-8910 sound core (Mini Expander PSG, Stage 3/4).

Stage 3 stub (per docs/aquarius/design-spec.md §5 and hand-off Stage 3):
a from-scratch AY-3-8910 core with 3 square voices, noise, envelope and the
mixer control register, plus 2 joystick ports on its I/O ports $F0-$F7.

WARNING (added 2026-11-29, repo review): the register map below is an
INVENTED placeholder, not the real AY-3-8910.  The real chip has 16
registers: 0-5 tone period fine/coarse per channel, 6-7 noise period,
8-10 amplitude per channel (bits 0-3 level, bit 4 envelope), 11-12
envelope period, 13 envelope shape, 14-15 I/O ports; the mixer is
register 7 with ACTIVE-LOW enable bits.  Nothing in the repo verifies
this stub and no acceptance test depends on it.  Before any Stage 4
sound work, replace this map with the real one and verify against a
reference -- do not extend the stub below.

Placeholder register map (unverified, do not build on):

Register map (documented subset):

    0-7   channel frequencies (low/high byte + phase)   [S]
    8     noise control                                   [S]
    9     envelope generator control                     [S]
    10-25 envelope per channel (attack/decay/sustain/release) [S]
    26    control / mixer (bit i = channel i enabled)    [S]
    27+   (register file continues; wraps at 32 for the stub) [TBD]

The full behavioural fidelity (envelope, noise, joystick) lands in Stage 4;
the register plumbing here is the Stage 3 acceptance surface.

Register index protocol used by the host bus decode (aquarius/ports.py):
the Mini Expander base port $F0-$F7 is selected by OUT (C),n; register index
n & 0x1F selects the register, value n & 0xFF the data.
"""

REG_FREQ = tuple(range(0, 8))                    # freq regs 0-7           [S]
REG_NOISE = 8                                    # noise control            [S]
REG_ENV_CTRL = 9                                 # envelope generator ctrl [S]
REG_ENV = tuple(range(10, 26))                   # per-channel env regs 0-3 [S]
REG_CONTROL = 26                                 # control / mixer         [S]
REG_COUNT = 32                                   # register file size      [TBD]


class AY38910:
    """Stub AY-3-8910: square voices + noise + envelope + mixer."""

    def __init__(self) -> None:
        self.freq = [0] * 8                        # freq regs 0-7 (lo/hi byte pairs)
        self.noise = 0
        self.env_ctrl = 0
        self.env = [[0, 0, 0, 0] for _ in range(4)]    # ch -> (atk, dec, sus, rel)
        self.control = 0x07                         # all channels on (mixer)
        self.joystick = [False, False, False, False]  # 2 ports x 2 axes [S]
        self._phase = [0.0] * 3
        self._counter = [0] * 3

    # ---- Registers ---------------------------------------------------------
    def write_reg(self, index: int, value: int) -> None:
        index = index & 0x1F
        value = value & 0xFF
        if index in REG_FREQ:
            self.freq[index] = value
        elif index == REG_NOISE:
            self.noise = value
        elif index == REG_ENV_CTRL:
            self.env_ctrl = value
        elif index in REG_ENV:
            ch = index - 10
            atk, dec, sus, rel = self.env[ch]
            if index - 10 == 0:
                self.env[ch] = (value, dec, sus, rel)
            elif index - 10 == 1:
                self.env[ch] = (atk, value, sus, rel)
            elif index - 10 == 2:
                self.env[ch] = (atk, dec, value, rel)
            else:
                self.env[ch] = (atk, dec, sus, value)
        elif index == REG_CONTROL:
            self.control = value
        # register file continues past REG_CONTROL; stub ignores.

    def read_reg(self, index: int) -> int:
        index = index & 0x1F
        if index in REG_FREQ:
            return self.freq[index]
        if index == REG_NOISE:
            return self.noise
        if index == REG_ENV_CTRL:
            return self.env_ctrl
        if index in REG_ENV:
            return self.env[index - 10][index - 10]
        if index == REG_CONTROL:
            return self.control
        return 0

    # ---- Audio render (stub square) ---------------------------------------
    def render(self) -> dict:
        """Per-channel square-wave state; Stage 4 acceptance target."""
        return {
            "channels": [
                {
                    "freq_reg": i,
                    "freq": self.freq[i],
                    "phase": self._phase[i % 3],
                    "enabled": bool(self.control & (1 << (i % 3))),
                }
                for i in range(3)
            ],
            "noise": self.noise,
            "control": self.control,
        }


__all__ = [
    "AY38910", "REG_FREQ", "REG_NOISE", "REG_ENV_CTRL", "REG_CONTROL", "REG_COUNT",
]
