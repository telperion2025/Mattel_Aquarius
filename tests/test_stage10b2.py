# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10B-2 tests: monitor BLOAD/CALL and an ML title from the synth ROM.

Stage 10B gate 5 (docs/aquarius/stage-10.md): at least one TOSEC ML
title loads and launches from the synthetic ROM.  10B-1 met it through
the real S2 ROM; this module meets it through the Stage 9 monitor:

* ``BLOAD addr len`` loads a raw machine-code block with the Add On
  Electronics code-tape framing [C 2026-11-30, pinned in 10B-1]:
  [sync][6-byte name][NO second sync][raw data]; any 6-byte name is
  accepted, and termination is by length, not the 10-zero rule.
* ``CALL addr [sp]`` jumps to addr, optionally setting SP first: the
  game code ($396B-$4DDB) covers the monitor's stack at $3FE0, so the
  monitor now probes for a 16K+ RAM pack at boot and raises its own
  SP to $7FE0 when one is present.
* The preamble the N-Vaders bootstrap reads ($38D8 pointer, the DIM'd
  array header at $3964) is created by the real ROM's CLOAD+DIM; under
  the monitor it is reproduced with POKE (values pinned empirically
  against the real-ROM chain, 2026-11-30).

The full-chain test is media-gated (TOSEC corpus); the rest build
their tapes synthetically and run on a bare checkout.
"""

import base64
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from synth.build import build
from aquarius.machine import AquariusMachine
from aquarius.cassette import TapeDeck, byte_frame, gap_block

# media candidates (never committed)
_MEDIA_CANDIDATES = [
    Path(os.environ.get("AQUARIUS_MEDIA_DIR", "")),
    ROOT / "aq-media" / "caq",
    Path("/home/user/aq-media/caq"),
]
MEDIA = next((p for p in _MEDIA_CANDIDATES if p and
              (p / "N-Vaders (1983)(Add On Electronics)(Tape 2 of 2).caq").exists()),
             None)
HAVE_MEDIA = MEDIA is not None

# [C 2026-11-30] pinned against the real-ROM chain (see stage-10.md):
# after CLOAD + DIM A(1304), $38D8 = $3964 (array base), the array
# header at $3964 is 41 00 67 14 01 19 05 (name, size 0x1467 = 5220+3,
# one dimension, 1305 elements), and the CLOAD* fill starts at
# $396B = base+7 (five $00 framing bytes, then the code at $3970).
PRE_POKE = [(0x38D8, 0x64), (0x38D9, 0x39),
            (0x3964, 0x41), (0x3965, 0x00),
            (0x3966, 0x67), (0x3967, 0x14),
            (0x3968, 0x01), (0x3969, 0x19), (0x396A, 0x05)]
BLOAD_ADDR = 0x396B
BLOAD_LEN = 5220          # the DIM A(1304) array bound (0x1464)
CALL_ADDR = 0x396B         # base+7: five NOPs run into the code
CALL_SP = 0x7FE0           # top of the 16K pack window


def make_machine(**kw):
    img = build()
    m = AquariusMachine(img["rom"], img["chargen"], **kw)
    m.run(30)
    return m


def type_line(m, s):
    kb = m.bus.keyboard
    for ch in s:
        kb.press(ch)
        for _ in range(8000):
            m.step()
        kb.release(ch)
        for _ in range(3500):
            m.step()
    kb.press("\r")
    for _ in range(8000):
        m.step()
    kb.release("\r")
    for _ in range(3500):
        m.step()
    m.run(40)


def screen(m):
    return m.bus.screen_text().decode("latin1")


def code_tape_pulses(name, gap5, payload):
    """Pulse stream in the TOSEC code-tape framing (10B-1)."""
    out = list(gap_block())
    framing = bytes([0xFF] * 12 + [0x00]) + name + gap5 + payload
    for b in framing:
        out.extend(byte_frame(b))
    return out


class TestBootStackProbe(unittest.TestCase):
    """The boot probe raises SP above any tape-loaded program."""

    def _sp_store_stub(self, m):
        # LD (38F0),SP ; LD SP,3FE0 ; RET  at $38E0
        stub = bytes([0xED, 0x73, 0xF0, 0x38, 0x31, 0xE0, 0x3F, 0xC9])
        for i, b in enumerate(stub):
            type_line(m, "POKE %X %02X" % (0x38E0 + i, b))
        type_line(m, "CALL 38E0")
        return m.bus.read(0x38F0) | (m.bus.read(0x38F1) << 8)

    def test_bare_machine_keeps_base_stack(self):
        m = make_machine()
        sp = self._sp_store_stub(m)
        self.assertEqual(sp >> 8, 0x3F)

    def test_ram_pack_raises_stack(self):
        m = make_machine(ram_pack_kb=16)
        sp = self._sp_store_stub(m)
        self.assertEqual(sp >> 8, 0x7F)
        self.assertIn("> ", screen(m))       # monitor still alive


class TestBload(unittest.TestCase):
    """BLOAD reads the code-tape framing (no media needed)."""

    def _bload(self, payload, addr, length=None):
        # the five framing gap bytes count toward the read length, as
        # they do in the real ROM's array-bound fill
        m = make_machine()
        TapeDeck().play(m, code_tape_pulses(b"######", b"\x00" * 5, payload))
        n = len(payload) + 5 if length is None else length
        type_line(m, "BLOAD %X %X" % (addr, n))
        m.run(600)
        return m

    def test_bload_loads_block(self):
        # everything after the NAME lands at addr: the tape's five
        # gap bytes first, then the payload (matching the real ROM's
        # CLOAD* fill from array-base+7, verified in 10B-1)
        payload = bytes(range(0x40, 0x50))
        m = self._bload(payload, 0x3900)
        got = bytes(m.bus.read(0x3900 + i) for i in range(len(payload) + 5))
        self.assertEqual(got, b"\x00" * 5 + payload)
        self.assertIn("FOUND", screen(m))
        self.assertIn("> ", screen(m))         # monitor returned cleanly

    def test_bload_accepts_any_name(self):
        # the two-tape code blocks are all named "######", but the
        # monitor must not depend on it: any 6-byte name loads
        m = self._bload(b"\x01\x02", 0x3900)
        self.assertEqual(m.bus.read(0x3905), 0x01)


@unittest.skipUnless(HAVE_MEDIA, "TOSEC tape corpus not supplied")
class TestNvadersFromSynthRom(unittest.TestCase):
    """10B gate 5: N-Vaders loads and launches from the SYNTH ROM.

    The full chain: POKE the preamble the real ROM's CLOAD+DIM would
    have created, BLOAD the code tape to $396B (5220 bytes = the array
    bound), CALL $396B with SP=$7FE0.  Slow: ~65 s of tape reading.
    """

    def test_nvaders_boots_from_synth_rom(self):
        import time
        m = make_machine(ram_pack_kb=16)      # the game needs the pack
        for a, v in PRE_POKE:
            type_line(m, "POKE %X %02X" % (a, v))
        t2 = (MEDIA / "N-Vaders (1983)(Add On Electronics)(Tape 2 of 2).caq").read_bytes()
        # the file body: [sync][######][5x$00][5230 bytes data]; the
        # fill length is the array bound 5220 <= 5+5230, so no padding
        # is needed (unlike the real ROM's CLOAD*, the monitor read
        # stops exactly at the bound).
        TapeDeck().play(m, code_tape_pulses(b"######", b"\x00" * 5, t2[24:]))
        type_line(m, "BLOAD %X %X" % (BLOAD_ADDR, BLOAD_LEN))
        t0 = time.time()
        while "FOUND" not in screen(m) and time.time() - t0 < 150:
            m.run(200)
        self.assertIn("FOUND", screen(m))
        # the first tape bytes must sit at $3970 (5 framing zeros at
        # $396B-$396F, verified in the real-ROM chain)
        self.assertEqual(m.bus.read(0x3970), 0x2A)      # LD HL,($38D8)
        type_line(m, "CALL %X %X" % (CALL_ADDR, CALL_SP))
        t0 = time.time()
        s = screen(m)
        while ("N-VADERS" not in s or "ADD ON" not in s) and time.time() - t0 < 120:
            m.run(200)
            s = screen(m)
        self.assertIn("N-VADERS", s)
        self.assertIn("ADD ON ELECTRONICS", s)
        # the game owns the machine: pc runs in the loaded code
        self.assertGreaterEqual(m.cpu.pc, 0x396B)


if __name__ == "__main__":
    unittest.main()
