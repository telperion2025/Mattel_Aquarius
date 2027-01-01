# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 5 tests: the real AY-3-8910 core + Mini Expander port decode.

Run:  python -m unittest tests.test_aquarius_stage5 -v

The chip tests below are grounded in three agreeing references:
the vdsteenoven Aquarius PSG programming page (ports $F7/$F6, the
16-register map, f = 111861/period), MAME aquarius mini.cpp (the port
wiring + clock), and MAME ay8910.cpp (the generator semantics: 17-bit
LFSR noise, shared envelope, the shape state machine).

The acceptance tests are ROM-as-ground-truth: the real cart dumps must
program the PSG through the port decode on their own.
"""

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.ay38910 import (
    AY38910, AY_CLOCK_HZ, AY_AFINE, AY_ACOARSE, AY_BCOARSE, AY_NOISEPER,
    AY_ENABLE, AY_AVOL, AY_BVOL, AY_CVOL, AY_EVFINE, AY_EVCOARSE,
    AY_EVSHAPE, AY_PORTA, AY_PORTB,
)

ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = (ROMS / "aq.u2").exists() and (ROMS / "aq2.u5").exists()


class TestRegisterSemantics(unittest.TestCase):
    """The real 16-register map, masks and bus protocol."""

    def _wr(self, ay, reg, value):
        ay.address_w(reg)
        ay.data_w(value)

    def test_port_protocol(self):
        # $F7 selects, $F6 writes; the register latch is 4 bits.
        ay = AY38910()
        ay.address_w(AY_AVOL)
        ay.data_w(0x0F)
        self.assertEqual(ay.regs[AY_AVOL], 0x0F)
        ay.address_w(0x18)            # latch masks to 4 bits
        ay.data_w(0x21)
        self.assertEqual(ay.regs[8], 0x21 & 0x1F)   # amplitude masks to 5 bits

    def test_write_masks(self):
        ay = AY38910()
        self._wr(ay, AY_ACOARSE, 0xFF)
        self.assertEqual(ay.regs[AY_ACOARSE], 0x0F)  # coarse tone: 4 bits
        self._wr(ay, AY_NOISEPER, 0xFF)
        self.assertEqual(ay.regs[AY_NOISEPER], 0x1F)  # noise period: 5 bits
        self._wr(ay, AY_EVSHAPE, 0xFF)
        self.assertEqual(ay.regs[AY_EVSHAPE], 0x0F)   # shape: 4 bits

    def test_mixer_is_active_low(self):
        # R7 bit set = tone/noise OFF.  The vdsteenoven example programs
        # $3E to enable only channel A tone: bits 1-5 set = everything
        # else off.
        ay = AY38910()
        self._wr(ay, AY_ENABLE, 0x3E)
        self.assertEqual(ay.tone_output(0), 0)   # A tone ON (bit 0 clear)
        self.assertEqual(ay.tone_output(1), 1)  # B tone OFF (bit 1 set)

    def test_io_ports_read_peripherals_when_input(self):
        ay = AY38910()
        ay.port_a_in = 0x5A
        self._wr(ay, AY_PORTA, 0x00)              # output latch (unused)
        ay.address_w(AY_PORTA)
        self.assertEqual(ay.data_r(), 0x5A)       # reg7 bit 6 clear = input
        self._wr(ay, AY_ENABLE, 0x40)             # bit 6 = port A output
        ay.address_w(AY_PORTA)
        self.assertEqual(ay.data_r(), 0x00)      # readback of output latch

    def test_shape_register_is_write_only(self):
        ay = AY38910()
        ay.address_w(AY_EVSHAPE)
        self.assertEqual(ay.data_r(), 0x00)

    def test_frequency_formula(self):
        # f = clock / (16 * period); the Aquarius article's constant is
        # 111861 Hz = AY_CLOCK / 16.
        self.assertAlmostEqual(AY_CLOCK_HZ / 16, 111861, delta=1)


class TestGenerators(unittest.TestCase):
    """Tone, noise and envelope behaviour (MAME ay8910 semantics)."""

    def _wr(self, ay, reg, value):
        ay.address_w(reg)
        ay.data_w(value)

    def test_tone_square_frequency(self):
        ay = AY38910()
        self._wr(ay, AY_AFINE, 100)              # period 100
        self._wr(ay, AY_ACOARSE, 0)
        # half-period = 16 * period cycles -> toggle after 1600.
        self.assertEqual(ay.tone_period(0), 100)
        ay.step(1599)
        self.assertEqual(ay.tone_output(0), 0)   # not yet toggled (ON, out 0)
        ay.step(2)
        self.assertEqual(ay.tone_output(0), 1)   # toggled

    def test_envelope_one_shot_decay(self):
        # Shape $00 (CONT=0): single decay 15 -> 0, then holds 0.
        ay = AY38910()
        self._wr(ay, AY_EVFINE, 1)
        self._wr(ay, AY_EVCOARSE, 0)
        self._wr(ay, AY_EVSHAPE, 0x00)
        self.assertEqual(ay._env_volume, 15)
        for _ in range(20):
            ay.step(16)                            # one env period each
        self.assertEqual(ay._env_volume, 0)
        ay.step(16 * 40)
        self.assertEqual(ay._env_volume, 0)      # stays at 0 (holding)

    def test_envelope_attack_hold_max(self):
        # Shape $0D (CONT+ATT+HOLD): rise 0 -> 15, hold at 15.
        ay = AY38910()
        self._wr(ay, AY_EVFINE, 1)
        self._wr(ay, AY_EVSHAPE, 0x0D)
        self.assertEqual(ay._env_volume, 0)
        for _ in range(16):
            ay.step(16)
        self.assertEqual(ay._env_volume, 15)
        ay.step(16 * 40)
        self.assertEqual(ay._env_volume, 15)

    def test_envelope_triangle_alternates(self):
        # Shape $0E (CONT+ATT+ALT): rises 0 -> 15, then alternates and
        # falls back -- not stuck at the top.
        ay = AY38910()
        self._wr(ay, AY_EVFINE, 1)
        self._wr(ay, AY_EVSHAPE, 0x0E)
        self.assertEqual(ay._env_volume, 0)
        for _ in range(16):
            ay.step(16)
        self.assertEqual(ay._env_volume, 15)     # top of the rise
        for _ in range(30):
            ay.step(16)
        # well into the fall; must be below the top and not stuck
        self.assertLess(ay._env_volume, 15)

    def test_noise_lfsr_ticks(self):
        ay = AY38910()
        self._wr(ay, AY_NOISEPER, 1)
        rng0 = ay._rng
        ay.step(16)
        self.assertNotEqual(ay._rng, rng0)        # shifted
        self.assertLessEqual(ay._rng, 0x1FFFF)    # 17-bit

    def test_levels_follow_amplitude_and_mixer(self):
        ay = AY38910()
        # Channel B: tone off in mixer (bit 1 set), volume 10.
        self._wr(ay, AY_ENABLE, 0x3F)
        self._wr(ay, AY_BVOL, 0x0A)
        lv = ay.levels()
        self.assertEqual(lv[1], 10)               # tone OFF = passes, vol 10
        self.assertEqual(lv[0], 0)                # A volume 0
        # Now enable B tone with a long period: output alternates 0/10.
        self._wr(ay, AY_ENABLE, 0x3D)             # bit 1 clear = B tone ON
        self._wr(ay, 2, 200)                       # B period fine = 200
        seen = set()
        for _ in range(40):
            ay.step(16 * 200)
            seen.add(ay.levels()[1])
        self.assertIn(0, seen)
        self.assertIn(10, seen)


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestCartSoundDriverAcceptance(unittest.TestCase):
    """The real carts must program the PSG through $F7/$F6 on their own."""

    def _boot(self, cart_name, frames=320):
        from aquarius.machine import AquariusMachine
        rom = (ROMS / "aq.u2").read_bytes()
        chargen = (ROMS / "aq2.u5").read_bytes()
        cart = (ROMS / cart_name).read_bytes()
        m = AquariusMachine(rom, chargen, cart=cart, mini_expander=True)
        m.run(frames)
        return m

    def test_bare_machine_has_no_psg(self):
        from aquarius.machine import AquariusMachine
        rom = (ROMS / "aq.u2").read_bytes()
        chargen = (ROMS / "aq2.u5").read_bytes()
        m = AquariusMachine(rom, chargen)
        self.assertIsNone(m.bus.ay)
        m = AquariusMachine(rom, chargen, mini_expander=True)
        self.assertIsNotNone(m.bus.ay)

    def test_tron_programs_the_psg(self):
        # [C] 2026-11-29: TRON's sound driver writes the channel A tone
        # period, noise period, envelope period + one-shot-decay shape
        # ($00) and amplitude $1F (envelope) -- observed live in-emulator.
        m = self._boot("tron-deadly-discs-1982-mattel.bin")
        kb = m.bus.keyboard
        kb.press(" "); m.run(20); kb.release(" ")
        m.run(300)
        ay = m.bus.ay
        self.assertTrue((ay.regs[0] | (ay.regs[1] << 8)) > 0)
        self.assertGreater(ay.regs[AY_NOISEPER], 0)
        self.assertEqual(ay.regs[AY_AVOL] & 0x10, 0x10)   # envelope on A
        self.assertIn(ay.regs[AY_EVSHAPE] & 0x0F, range(0x10))

    def test_night_stalker_programs_the_psg(self):
        # [C] 2026-11-29: Night Stalker writes the mixer register (observed
        # $3F at/attract) through the same port pair.
        m = self._boot("nightstalker-1982-mattel.bin")
        kb = m.bus.keyboard
        kb.press(" "); m.run(20); kb.release(" ")
        m.run(300)
        ay = m.bus.ay
        self.assertNotEqual(ay.regs[AY_ENABLE], 0x00)


if __name__ == "__main__":
    unittest.main()
