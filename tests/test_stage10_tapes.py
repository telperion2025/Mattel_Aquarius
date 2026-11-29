"""Stage 10B-1 tests: the TOSEC two-tape game format, empirically pinned.

Media-dependent (all tests skip when the locally supplied TOSEC corpus
or the decoded ROMs are absent, per docs/aquarius/media.md).

What is pinned here [C 2026-11-29, oracle = the S2 ROM in our emulator]:

* Tape 1 ("loader tape") of an Add On Electronics title is a standard
  CAQ: [sync][6-char name][sync][tokenized BASIC loader program].
  The N-Vaders loader is exactly seven lines ending in ``X=USR(0)``.
* The games require a RAM pack: on the stock 4 KB machine ``DIM A(1304)``
  raises ?OM (line 20).
* Tape 2 ("code tape") deviates from the CSAVE framing: after the
  6-byte name ``######`` come five $00 bytes and then raw machine code
  with NO second sync.  It is consumed by the ROM's CLOAD* path ($0c63):
  TAPELD1, BYTEREAD sync, an inline search for six '#' bytes (no
  "Found:" print, hence immune to the CLOAD re-entry phase race), then
  a fixed-length fill of the DIM'd array (5220 bytes for A(1304)),
  terminated by array size, not by the 10-zero rule.
* The data begins with an in-memory copy bootstrap
  (``LD HL,($38D8)`` ... ``LDIR`` to $39B0) and the TOSEC capture is
  ~43 bytes short of the array bound: the real tape continued past the
  capture cut, so the harness pads zero bytes.
* The full authentic chain (CLOAD the loader, RUN, CLOAD*A the code
  tape, POKE the USR vector, X=USR(0)) boots N-Vaders to its title
  screen through the real S2 ROM.

Also documented here: the CLOAD second-sync re-entry phase race (see
docs/aquarius/stage-10.md, "Open issues"): BASIC-file CLOAD with a
5-6 character tape name wedges in the sync re-entry after the
"Found:" print in our emulator, for our synthesized waveform AND for
the ROM's own CSAVE->CLOAD round trip; names of 4 characters or fewer
load.  The loader-tape workaround patches the CAQ name field to a
4-character name.
"""

import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Locally supplied media (never committed): TOSEC corpus location.
_MEDIA_CANDIDATES = [
    Path(os.environ.get("AQUARIUS_MEDIA_DIR", "")),
    Path(ROOT / "aq-media" / "caq"),
    Path("/home/user/aq-media/caq"),
]
MEDIA = next((p for p in _MEDIA_CANDIDATES if p and (p / "N-Vaders (1983)(Add On Electronics)(Tape 1 of 2).caq").exists()), None)

HAVE_MEDIA = MEDIA is not None


def _media_path(name):
    return MEDIA / name


HAVE_ROMS = (ROOT / "decoded" / "roms" / "aq_s2.u2").exists() and \
           (ROOT / "decoded" / "roms" / "aq2.u5").exists()


def _nvaders_tapes():
    return (
        _media_path("N-Vaders (1983)(Add On Electronics)(Tape 1 of 2).caq").read_bytes(),
        _media_path("N-Vaders (1983)(Add On Electronics)(Tape 2 of 2).caq").read_bytes(),
    )


@unittest.skipUnless(HAVE_MEDIA, "TOSEC tape corpus not supplied")
class TestLoaderTape(unittest.TestCase):
    """Tape 1: standard CAQ with a tokenized BASIC loader program."""

    def test_loader_tape_is_tokenized_basic(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from aquarius.caq import parse_caq
        from synth.tokens import walk_program
        t1, _ = _nvaders_tapes()
        name, data = parse_caq(t1)
        self.assertEqual(name, b"N-VADE")
        self.assertEqual(len(data), 89)
        lines = walk_program(data)
        self.assertEqual(
            lines,
            [(5, "U=0"), (10, "X=0"), (20, "DIMA(1304)"),
             (30, "CLOAD*A"), (40, "POKE14340,PEEK(14552)+7"),
             (50, "POKE14341,PEEK(14553)"), (60, "X=USR(0)")])
        # The load mechanism this pins: DIM reserves the array, CLOAD*A
        # fills it from the code tape, POKE 14340/14341 ($3804) sets the
        # USR vector, X=USR(0) launches the machine code.


@unittest.skipUnless(HAVE_MEDIA, "TOSEC tape corpus not supplied")
class TestCodeTape(unittest.TestCase):
    """Tape 2: the '######' machine-code block and its framing quirks."""

    def test_single_sync_hash_name_five_zero_gap(self):
        _, t2 = _nvaders_tapes()
        sync = b"\xff" * 12 + b"\x00"
        self.assertTrue(t2.startswith(sync))
        self.assertEqual(t2.count(sync), 1)          # NO second sync
        self.assertEqual(t2[13:19], b"######")      # six '#' name
        self.assertEqual(t2[19:24], b"\x00" * 5)    # 5-zero gap, then data
        self.assertEqual(len(t2), 5254)

    def test_data_starts_with_copy_bootstrap(self):
        # LD HL,($38D8); INC HL; INC HL; LD C,(HL); INC HL; LD B,(HL);
        # LD DE,$0043; ADD HL,DE; PUSH HL; PUSH BC; POP HL; OR A;
        # SBC HL,DE; ... INC HL; LD A,(HL); OR A; JR Z; LD DE,$39B0; LDIR
        _, t2 = _nvaders_tapes()
        data = t2[24:]
        self.assertTrue(data.startswith(bytes.fromhex("2ad83823234e2346")))
        self.assertIn(bytes.fromhex("11b039edb0"), data[:48])
        # CLOAD* terminates on array size, not on the 10-zero rule, so
        # long zero runs inside the data are expected (and present).
        self.assertIn(b"\x00" * 20, data)


@unittest.skipUnless(HAVE_MEDIA and HAVE_ROMS,
                     "TOSEC tape corpus and/or decoded ROMs not supplied")
class TestCloadPhaseRace(unittest.TestCase):
    """Documents the CLOAD second-sync re-entry phase race (open issue).

    A 5-6 character tape name makes the post-"Found:" sync re-entry
    false-lock (first sync byte reads $FF, every following byte $7F =
    start bit measured as a data bit) and the load never terminates.
    Names of 4 characters or fewer re-enter on-grid and load.  This is
    characterization of current behaviour, not desired behaviour; see
    docs/aquarius/stage-10.md "Open issues".
    """

    S2 = "aq_s2.u2"
    CHARGEN = "aq2.u5"

    def _boot(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from aquarius.machine import AquariusMachine
        rom = (ROOT / "decoded" / "roms" / self.S2).read_bytes()
        cg = (ROOT / "decoded" / "roms" / self.CHARGEN).read_bytes()
        m = AquariusMachine(rom, cg)
        m.run(90)
        kb = m.bus.keyboard
        kb.key_down(45); m.run(12); kb.key_up(45); m.run(30)
        return m

    def _type(self, m, text):
        kb = m.bus.keyboard
        for ch in text:
            kb.press(ch); m.run(14); kb.release(ch); m.run(14)
        kb.press("\r"); m.run(14); kb.release("\r"); m.run(14)

    def _ret(self, m):
        kb = m.bus.keyboard
        kb.press("\r"); m.run(14); kb.release("\r")

    def _screen(self, m):
        import sys
        sys.path.insert(0, str(ROOT))
        from aquarius.video import frame_cells
        return "\n".join(
            "".join(chr(c) if 32 <= c < 127 else "." for c, _ in row)
            for row in frame_cells(m.bus))

    def _load(self, tname, carg):
        import sys
        sys.path.insert(0, str(ROOT))
        from aquarius.cassette import file_block, TapeDeck
        prog = bytes.fromhex("08390a0095202248454c4c4f2200")
        m = self._boot()
        # S2 swallows the first line typed after boot
        self._type(m, "1 REM")
        TapeDeck().play(m, file_block(tname, prog))
        self._type(m, 'CLOAD "%s"' % carg)
        self._ret(m)                       # Press <PLAY>
        m.run(300)
        s = self._screen(m)
        i = s.find("Found:")
        ok = "Ok" in s[i:] if i >= 0 else False
        return m, ok

    def test_short_name_loads(self):
        _, ok = self._load(b"ABCD\x00\x00", "ABCD")
        self.assertTrue(ok)

    def test_six_char_name_wedges_in_sync_reentry(self):
        m, ok = self._load(b"ABCDEF", "ABCDEF")
        self.assertFalse(ok)
        # wedged inside the reader (BYTEREAD2/CALCLAG, $1b4d-$1b90)
        self.assertTrue(0x1b4d <= m.cpu.pc <= 0x1b90)


@unittest.skipUnless(HAVE_MEDIA and HAVE_ROMS,
                     "TOSEC tape corpus and/or decoded ROMs not supplied")
class TestFullChainBootsGame(unittest.TestCase):
    """10B acceptance: boot an Add On Electronics title from its tapes.

    The authentic two-tape chain, end to end, through the real S2 ROM:
    CLOAD the BASIC loader (name patched to 4 characters, see the phase
    race note), RUN, CLOAD*A fills DIM A(1304) from the '######' code
    tape (padded past the array bound because the TOSEC capture is
    short), the loader POKEs the USR vector and X=USR(0) launches the
    game.  Slow: ~5000 frames of tape reading (~70 s).
    """

    def test_nvaders_boots(self):
        import sys, time
        sys.path.insert(0, str(ROOT))
        from aquarius.machine import AquariusMachine
        from aquarius.cassette import TapeDeck, byte_frame, gap_block
        from aquarius.video import frame_cells
        t1, t2 = _nvaders_tapes()
        patched = t1[:13] + b"NVDE\x00\x00" + t1[19:]
        self.assertEqual(len(patched), len(t1))

        def pulses(caq, pad):
            out = list(gap_block())
            for b in caq:
                out.extend(byte_frame(b))
            for _ in range(pad):
                out.extend(byte_frame(0))
            return out

        rom = (ROOT / "decoded" / "roms" / "aq_s2.u2").read_bytes()
        cg = (ROOT / "decoded" / "roms" / "aq2.u5").read_bytes()
        m = AquariusMachine(rom, cg, ram_pack_kb=16)   # games need the pack
        m.run(90)
        kb = m.bus.keyboard
        kb.key_down(45); m.run(12); kb.key_up(45); m.run(30)

        def type_(text):
            for ch in text:
                kb.press(ch); m.run(14); kb.release(ch); m.run(14)
            kb.press("\r"); m.run(14); kb.release("\r"); m.run(14)

        def ret():
            kb.press("\r"); m.run(14); kb.release("\r")

        type_("1 REM")
        TapeDeck().play(m, pulses(patched, 10))
        type_('CLOAD "NVDE"'); ret()
        m.run(400)
        TapeDeck().play(m, pulses(t2, 320))   # CLOAD*: array-bound fill
        type_("RUN")
        m.run(150)
        ret()                                  # Press <PLAY> for CLOAD*
        t0 = time.time()
        m.run(5200)
        s = "\n".join("".join(chr(c) if 32 <= c < 127 else "."
                              for c, _ in row)
                      for row in frame_cells(m.bus))
        # the title screen may need a little more than the tape time
        deadline = t0 + 90
        while ("N-VADERS" not in s or "ADD ON" not in s) and time.time() < deadline:
            m.run(200)
            s = "\n".join("".join(chr(c) if 32 <= c < 127 else "."
                                  for c, _ in row)
                          for row in frame_cells(m.bus))
        self.assertIn("N-VADERS", s)
        self.assertIn("ADD ON ELECTRONICS", s)


if __name__ == "__main__":
    unittest.main()
