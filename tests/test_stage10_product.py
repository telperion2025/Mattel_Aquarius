# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 10 tests: the 24 KB synthetic product (monitor + language bank).

Product split (Andrew's decision, 2026-11-29): the 8 KB monitor product
stays a product with a byte-identical guarantee; the 24 KB product is a
SEPARATE image = monitor (low 8 KB, $0000) || language bank (high 16 KB,
mapped at the second cartridge window $A000-$DFFF  [C 2026-12-12; 12 KB
$A000-$CFFF "synth20" from 10C-4e2], entered with the
monitor's CALL A000).  [C 2026-11-29]
"""
import hashlib
import pathlib
import unittest

from aquarius.machine import AquariusMachine
from aquarius.memory import AquariusBus
from synth.build import build, LANG_BASE, LANG_SIZE

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROMS = ROOT / "decoded" / "roms"
MANIFEST = ROOT / "docs" / "aquarius" / "manifest.md5"

have_synth24 = (ROMS / "synth24.u2").exists()


def type_key(m, ch, press=8000, release=3500):
    m.bus.keyboard.press(ch)
    for _ in range(press):
        m.step()
    m.bus.keyboard.release(ch)
    for _ in range(release):
        m.step()


class TestBuild(unittest.TestCase):

    def test_sizes_and_determinism(self):
        img = build()
        self.assertEqual(len(img["rom"]), 8192)
        self.assertEqual(len(img["lang"]), 16384)  # [C 2026-12-12] 16 KB bank
        self.assertEqual(len(img["rom24"]), 24576)  # [C 2026-12-12] 24 KB product
        img2 = build()
        self.assertEqual(hashlib.sha256(img["rom24"]).hexdigest(),
                         hashlib.sha256(img2["rom24"]).hexdigest())

    def test_eight_k_product_unchanged(self):
        # byte-identical guarantee: the 8 KB product must not drift
        # [C 2026-11-30] re-pinned: pc_scroll src $3010/$3410 (col 16)
        # fixed to $3028/$3428 (row 1 col 0); a scroll had shifted the
        # screen left 16 bytes.  Approved monitor change.
        img = build()
        self.assertEqual(hashlib.sha256(img["rom"]).hexdigest(),
                         "3a7124ecca0216a663f0b4584289da3bbbc0c2ba"
                         "7487f3eba8a4b85b2a560e44")

    def test_rom24_is_monitor_plus_bank(self):
        img = build()
        self.assertEqual(img["rom24"][:8192], img["rom"])
        self.assertEqual(img["rom24"][8192:], img["lang"])


class TestLanguageBank(unittest.TestCase):

    def setUp(self):
        self.img = build()
        self.m = AquariusMachine(self.img["rom"], self.img["chargen"],
                                 lang_rom=self.img["lang"])
        self.m.run(30)

    def test_bank_mapped(self):
        # [C 2026-11-30] 10C-1: bank entry is ld (RETSP),sp = ED 73
        self.assertEqual(self.m.bus.read(LANG_BASE), 0xED)
        self.assertEqual(self.m.bus.read(LANG_BASE + 1), 0x73)
        self.assertEqual(self.m.bus.read(LANG_BASE + LANG_SIZE - 1), 0x00)

    def test_bank_read_only(self):
        self.m.bus.write(LANG_BASE, 0x42)
        self.assertEqual(self.m.bus.read(LANG_BASE), 0xED)

    def test_open_bus_without_bank(self):
        bus = AquariusBus(b"\x00" * 8192, b"\x00" * 2048)
        self.assertEqual(bus.read(LANG_BASE), 0xFF)
        self.assertEqual(bus.read(LANG_BASE + LANG_SIZE - 1), 0xFF)

    def test_expansion_ram_unaffected(self):
        m = AquariusMachine(self.img["rom"], self.img["chargen"],
                            ram_pack_kb=16, lang_rom=self.img["lang"])
        m.bus.write(0x5000, 0x5A)
        self.assertEqual(m.bus.read(0x5000), 0x5A)

    def test_call_enters_and_returns(self):
        # [C 2026-11-30, Stage 10C-1] the stub is now the 10C-1
        # expression REPL: banner, "]" prompt, BYE returns to monitor
        for ch in "CALL A000":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)
        text = self.m.bus.screen_text().decode("latin1")
        self.assertIn("SYNTH BASIC 0.1", text)
        self.assertIn("] ", text)
        for ch in "BYE":
            type_key(self.m, ch)
        type_key(self.m, "\r")
        self.m.run(80)
        text = self.m.bus.screen_text().decode("latin1")
        self.assertIn("BYE", text)
        # back at the monitor prompt
        self.assertIn("> ", text)


@unittest.skipUnless(have_synth24, "decoded synth24 image not present")
class TestSynth16Frontend(unittest.TestCase):

    def test_from_directory_synth24(self):
        from aquarius.frontend_model import AquariusApp
        app = AquariusApp.from_directory(
            str(ROMS), manifest=str(MANIFEST), rom_variant="synth24")
        self.assertEqual(app.rom_variant, "synth24")
        app.machine.run(30)
        text = app.machine.bus.screen_text().decode("latin1")
        self.assertIn("AQUARIUS SYNTH ROM 1.0", text)

    def test_manifest_md5(self):
        import hashlib
        expected = {}
        for line in MANIFEST.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                digest, path = line.split(None, 1)
                expected[path.strip()] = digest
        data = (ROMS / "synth24.u2").read_bytes()
        self.assertEqual(hashlib.md5(data).hexdigest(),
                         expected["decoded/roms/synth24.u2"])

    def test_dist_b64_matches(self):
        import base64
        b64 = (ROOT / "synth" / "dist" / "synth24.u2.b64").read_text()
        self.assertEqual(base64.b64decode(b64),
                         (ROMS / "synth24.u2").read_bytes())


if __name__ == "__main__":
    unittest.main()
