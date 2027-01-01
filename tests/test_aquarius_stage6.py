# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 6 tests: frontend model, .CAQ container, PNG capture,
disassembler, snapshots — all headless (no Tk in the test path).

Run:  python -m unittest tests.test_aquarius_stage6 -v

The tkinter layer (aquarius/frontend_tk.py) is a thin view over the
model and only needs a display for a manual visual pass; its logic
counterparts are all here.
"""

import base64
import hashlib
import json
import pathlib
import re
import struct
import sys
import unittest
import zlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.caq import build_caq, caq_pulses, parse_caq
from aquarius.disasm import disasm, disasm_one
from aquarius.png import grey_png, palette_png, rgb_png

ROMS = ROOT / "decoded" / "roms"
HAVE_ROMS = ((ROMS / "aq.u2").exists() and
             (ROMS / "aq2.u5").exists())


def _manifest_md5():
    for ln in (ROOT / "docs" / "aquarius" / "manifest.md5").read_text().splitlines():
        if ln.endswith("resources/roms/aq.u2"):
            return ln.split()[0]
    return None


# [C 2026-11-29] The frontend verifies aq.u2 against the manifest; a
# workspace holding only the MAME BIOS set (aq.u2 = 2ba1b5a5..., a
# documented variant, see docs/aquarius/test-media-inventory.md
# "hash discrepancy") cannot run the S1-default frontend tests, so
# skip rather than error when the dump does not match.
HAVE_MANIFEST_S1 = (HAVE_ROMS and
                    hashlib.md5((ROMS / "aq.u2").read_bytes()).hexdigest()
                    == _manifest_md5())


class TestCaq(unittest.TestCase):
    """Container round trips, pinned against a real dump layout."""

    def test_build_parse_round_trip(self):
        caq = build_caq(b"TEST", b"\x11\x22\x33")
        name, payload = parse_caq(caq)
        self.assertEqual(name, b"TEST")
        self.assertEqual(payload, b"\x11\x22\x33")
        self.assertTrue(caq.startswith(b"\xff" * 12 + b"\x00"))

    def test_payload_terminated_by_zero_run(self):
        # [C] 2026-11-29: layout derived from the real TOSEC dump
        # (Millypede 1983): 12 x $FF + $00, 6-byte name, repeat sync,
        # data ending at 10 consecutive $00 (END_ZEROS).
        caq = build_caq(b"AB", b"\x01\x02" + b"\x00" * 10 + b"\x77")
        name, payload = parse_caq(caq)
        self.assertEqual(name, b"AB")
        self.assertEqual(payload, b"\x01\x02")   # cut at the terminator

    def test_rejects_garbage(self):
        with self.assertRaises(ValueError):
            parse_caq(b"\x00" * 64)


class TestPng(unittest.TestCase):
    def _decode(self, png):
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        idat, ihdr = b"", b""
        i = 8
        while i < len(png):
            ln, tag = struct.unpack(">I4s", png[i:i + 8])
            body = png[i + 8:i + 8 + ln]
            crc = struct.unpack(">I", png[i + 8 + ln:i + 12 + ln])[0]
            self.assertEqual(crc, zlib.crc32(tag + body) & 0xFFFFFFFF)
            if tag == b"IHDR": ihdr = body
            if tag == b"IDAT": idat += body
            i += 12 + ln
        w, h, depth, ctype = struct.unpack(">IIBB", ihdr[:10])
        raw = zlib.decompress(idat)
        return w, h, depth, ctype, raw

    def test_grey_png(self):
        px = bytes(range(4))
        png = grey_png(2, 2, px)
        w, h, depth, ctype, raw = self._decode(png)
        self.assertEqual((w, h, depth, ctype), (2, 2, 8, 0))
        self.assertEqual(raw, b"\x00\x00\x01\x00\x02\x03")

    def test_rgb_png(self):
        px = bytes((255, 0, 0, 0, 255, 0))
        png = rgb_png(2, 1, px)
        w, h, depth, ctype, raw = self._decode(png)
        self.assertEqual((w, h, ctype), (2, 1, 2))
        self.assertEqual(raw, b"\x00\xff\x00\x00\x00\xff\x00")

    def test_palette_png_chunk_order(self):
        png = palette_png(2, 1, bytes((0, 1)), [(0, 0, 0), (255, 0, 0)])
        tags, i = [], 8
        while i < len(png):
            ln, tag = struct.unpack(">I4s", png[i:i + 8])
            tags.append(tag)
            i += 12 + ln
        self.assertEqual(tags, [b"IHDR", b"PLTE", b"IDAT", b"IEND"])
        w, h, depth, ctype, raw = self._decode(png)
        self.assertEqual((w, h, depth, ctype), (2, 1, 8, 3))
        self.assertEqual(raw, b"\x00\x00\x01")


class TestDisasm(unittest.TestCase):
    """Table-driven opcode checks + the ROM cross-check."""

    def test_spot_opcodes(self):
        cases = {
            b"\x00": "nop", b"\x76": "halt",
            b"\x3e\x42": "ld a,$42", b"\x21\x34\x12": "ld hl,$1234",
            b"\x7b": "ld a,e", b"\x47": "ld b,a",
            b"\x80": "add a, b", b"\xb0": "or b", b"\xa9": "xor c",
            b"\x86": "add a, (hl)", b"\xc6\x0f": "add a, $0f",
            b"\x04": "inc b", b"\x05": "dec b", b"\x2d": "dec l",
            b"\x34": "inc (hl)", b"\x1b": "dec de", b"\x23": "inc hl",
            b"\x19": "add hl,de",
            b"\x02": "ld (bc),a", b"\x1a": "ld a,(de)",
            b"\x32\x00\x30": "ld ($3000),a", b"\x3a\x00\x30": "ld a,($3000)",
            b"\xd3\xf7": "out ($f7),a", b"\xdb\xf6": "in a,($f6)",
            b"\xc3\x41\x00": "jp $0041", b"\xcd\x74\x1d": "call $1d74",
            b"\x28\x05": "jr z,",
            b"\xc5": "push bc", b"\xf1": "pop af",
            b"\xeb": "ex de,hl", b"\xf9": "ld sp,hl",
            b"\xcb\x00": "rlc b", b"\xcb\xfe": "set 7,(hl)",
            b"\xed\xb0": "ldir", b"\xed\xa0": "ldi",
            b"\xed\x47": "ld i,a", b"\xed\x57": "ld a,i",
            b"\xed\x5f": "ld a,r", b"\xed\x67": "rrd", b"\xed\x6f": "rld",
            b"\xed\x46": "im 0", b"\xed\x4e": "im 0",
            b"\xed\x56": "im 1", b"\xed\x76": "im 1",
            b"\xed\x5e": "im 2", b"\xed\x7e": "im 2",
            b"\xed\x6e": "im 0",
            b"\xdd\x21\x00\x30": "ld ix,$3000",
            b"\xdd\x34\x05": "inc (ix+5)",
        }
        for code, want in cases.items():
            got, ln = disasm_one(code, 0, 0)
            self.assertTrue(got.startswith(want),
                            f"{code.hex()}: {got!r} does not start {want!r}")
            self.assertEqual(ln, len(code))

    def test_jr_address_dependent(self):
        # relative jumps resolve against the instruction's own address:
        # 18 FD at $0041 branches to $0040.
        got, ln = disasm_one(b"\x18\xfd", 0, 0x41)
        self.assertEqual(got, "jr $0040")

    def test_disasm_listing(self):
        lines = disasm(b"\x00\x3e\x42\x76", 0x100, 3)
        self.assertEqual(len(lines), 3)
        self.assertIn("0100", lines[0])
        self.assertIn("nop", lines[0])

    @unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
    def test_against_rom_disassembly(self):
        # [S] Cross-check against the Kenny Millar ROM listing
        # (resources/tech/aqemu-rom-disassembly.txt): anchored labels
        # whose label line carries an instruction.  131/137 agree; the
        # 6 dissenting labels sit at addresses where the hand-listing's
        # label disagrees with the authenticated dump (the ROM is hash-
        # verified and boots by real execution; the listing is a 2000-
        # era manual document and cannot override the binary).
        rom = (ROMS / "aq.u2").read_bytes()
        ref = (ROOT / "resources" / "tech" /
               "aqemu-rom-disassembly.txt")
        pairs = []
        for ln in ref.read_text(errors="replace").splitlines():
            m = re.match(r"^l([0-9A-F]{4}):\s+([a-z][a-z0-9]*)", ln)
            if m:
                pairs.append((int(m.group(1), 16), m.group(2)))
        code_pairs = [p for p in pairs if p[1] != "defb"]
        agree = 0
        for addr, mn in code_pairs:
            got, _ = disasm_one(rom, addr, 0)
            if got.split()[0].lower() == mn:
                agree += 1
        self.assertGreaterEqual(agree / len(code_pairs), 0.94)


@unittest.skipUnless(HAVE_ROMS, "decoded ROMs not present")
class TestFrontendModel(unittest.TestCase):
    def _app(self, **kw):
        from aquarius.frontend_model import AquariusApp
        rom = (ROMS / "aq.u2").read_bytes()
        cg = (ROMS / "aq2.u5").read_bytes()
        return AquariusApp(rom, cg, **kw)

    def _boot(self, app):
        kb = app.machine.bus.keyboard
        app.machine.run(90)
        kb.key_down(45); app.machine.run(12); kb.key_up(45)
        app.machine.run(30)

    def _type(self, app, text, ret=True):
        kb = app.machine.bus.keyboard
        for ch in text:
            kb.press(ch); app.machine.run(14)
            kb.release(ch); app.machine.run(14)
        if ret:
            kb.press("\r"); app.machine.run(14)
            kb.release("\r"); app.machine.run(14)

    def _screen(self, app):
        from aquarius.video import frame_cells
        return "\n".join(
            "".join(chr(c) if 32 <= c < 127 else "." for c, _ in row)
            for row in frame_cells(app.machine.bus))

    def _require_manifest_s1(self):
        # [C 2026-11-29] from_directory verifies aq.u2 against the
        # manifest; skip when only the MAME-variant dump (2ba1b5a5...,
        # see docs/aquarius/test-media-inventory.md) is present.
        if not HAVE_MANIFEST_S1:
            self.skipTest("aq.u2 does not match manifest (MAME variant?)")

    def test_rom_verification(self):
        from aquarius.frontend_model import AquariusApp
        self._require_manifest_s1()
        # No explicit manifest: the default must resolve from the repo
        # root, not from rom_dir.parent (the old CLI-breaking bug).
        app = AquariusApp.from_directory(ROMS)
        self.assertEqual(len(app.rom_basic), 8192)
        self.assertEqual(len(app.chargen), 2048)

    def test_rom_verification_rejects_tampered_rom(self):
        import tempfile
        from aquarius.frontend_model import AquariusApp, RomError
        with tempfile.TemporaryDirectory() as d:
            d = pathlib.Path(d)
            rom = bytearray((ROMS / "aq.u2").read_bytes())
            rom[0] ^= 0xFF
            (d / "aq.u2").write_bytes(bytes(rom))
            (d / "aq2.u5").write_bytes((ROMS / "aq2.u5").read_bytes())
            with self.assertRaises(RomError):
                AquariusApp.from_directory(d)

    def test_from_directory_s2_variant(self):
        from aquarius.frontend_model import AquariusApp
        self._require_manifest_s1()
        if not (ROMS / "aq_s2.u2").exists():
            self.skipTest("S2 ROM not supplied")
        app = AquariusApp.from_directory(ROMS, rom_variant="s2")
        self.assertEqual(app.rom_basic, (ROMS / "aq_s2.u2").read_bytes())
        self.assertEqual(app.rom_variant, "s2")

    def test_from_directory_rejects_bad_variant(self):
        from aquarius.frontend_model import AquariusApp
        with self.assertRaises(ValueError):
            AquariusApp.from_directory(ROMS, rom_variant="bogus")

    def test_reconfigure_roms_s2_variant(self):
        self._require_manifest_s1()
        if not (ROMS / "aq_s2.u2").exists():
            self.skipTest("S2 ROM not supplied")
        app = self._app()
        app.reconfigure_roms(ROMS, rom_variant="s2")
        self.assertEqual(app.rom_variant, "s2")
        self.assertEqual(app.rom_basic, (ROMS / "aq_s2.u2").read_bytes())

    def test_boot_and_screenshot(self):
        app = self._app()
        self._boot(app)
        png = app.screenshot_png()
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        # lit pixels render white only when the cell's foreground colour
        # nibble is non-zero (Stage 2 renderer rule); give the splash
        # cells a white-on-black colour byte first.
        app.machine.bus.ram[0x400:0x800] = b"\xf0" * 0x400
        px = app.frame_pixels()
        self.assertGreater(px.count(255), 100)

    def test_pause_and_turbo(self):
        app = self._app()
        app.machine.run(30)
        app.paused = True
        self.assertEqual(app.tick(1), 0)
        app.paused = False
        f0 = app.machine.frames
        app.turbo = 10
        app.tick(2)
        self.assertEqual(app.machine.frames - f0, 20)

    def test_reconfigure(self):
        from aquarius.frontend_model import RAM_PACK_CHOICES
        app = self._app(ram_pack_kb=16)
        self.assertEqual(app.machine.bus.ram_pack_kb, 16)
        app.reconfigure(mini_expander=True)
        self.assertIsNotNone(app.machine.bus.ay)
        with self.assertRaises(ValueError):
            app.reconfigure(ram_pack_kb=99)

    def test_snapshot_round_trip(self):
        app = self._app()
        self._boot(app)
        self._type(app, "10 PRINT 42")
        app.machine.run(20)
        snap = app.snapshot()
        # a fresh machine does NOT have the program; restore brings it back
        app2 = self._app()
        app2.machine.run(30)
        app2.restore_snapshot(snap)
        self._type(app2, "LIST")
        self.assertIn("PRINT 42", self._screen(app2))

    def test_snapshot_restores_expansion_ram(self):
        app = self._app(ram_pack_kb=16)
        app.machine.bus.write(0x4000, 0x11)
        app.machine.bus.write(0x7FFF, 0x22)
        snap = app.snapshot()
        app2 = self._app(ram_pack_kb=16)
        app2.restore_snapshot(snap)
        self.assertEqual(app2.machine.bus.read(0x4000), 0x11)
        self.assertEqual(app2.machine.bus.read(0x7FFF), 0x22)

    def test_snapshot_rejects_mismatched_expansion(self):
        app = self._app(ram_pack_kb=16)
        snap = app.snapshot()
        app2 = self._app(ram_pack_kb=32)
        with self.assertRaises(ValueError):
            app2.restore_snapshot(snap)

    def test_snapshot_restores_ay_generator_state(self):
        app = self._app(mini_expander=True)
        ay = app.machine.bus.ay
        ay.address_w(7); ay.data_w(0x3E)
        ay.address_w(0); ay.data_w(0x40)
        ay.step(1234)
        snap = app.snapshot()
        app2 = self._app(mini_expander=True)
        app2.restore_snapshot(snap)
        self.assertEqual(app2.machine.bus.ay.state(), ay.state())

    def test_snapshot_restores_tape_and_recording(self):
        app = self._app()
        bus = app.machine.bus
        bus.set_tape_input([(100, 0), (200, 1), (300, 0)])
        bus.arm_tape()
        bus.tick(150)
        app.deck.record(1, 100)
        app.deck.record(0, 200)
        snap = app.snapshot()
        app2 = self._app()
        app2.restore_snapshot(snap)
        self.assertEqual(app2.machine.bus.tape_state(), bus.tape_state())
        self.assertEqual(app2.deck.state(), app.deck.state())

    def test_snapshot_clears_stale_audio(self):
        app = self._app()
        app.enable_audio()
        app.machine.run_frame()
        snap = app.snapshot()
        app.machine.run_frame()
        self.assertGreater(app.audio.pending_samples(), 0)
        app.restore_snapshot(snap)
        self.assertEqual(app.audio.pending_samples(), 0)

    def test_snapshot_save_load(self):
        import tempfile
        app = self._app()
        self._boot(app)
        self._type(app, "10 PRINT 7")
        app.machine.run(20)
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d) / "snap.json"
            app.save_snapshot(p)
            app2 = self._app()
            app2.load_snapshot(p)
        self._type(app2, "LIST")
        self.assertIn("PRINT 7", self._screen(app2))

    def test_caq_tape_round_trip_through_rom(self):
        # Machine A: type a program, CSAVE, eject as .CAQ.
        # Machine B: insert the .CAQ, CLOAD -> "Found: TEST".
        app = self._app()
        self._boot(app)
        self._type(app, '10 PRINT "HELLO"')
        self._type(app, 'CSAVE "TEST"')
        kb = app.machine.bus.keyboard
        kb.press("\r"); app.machine.run(14); kb.release("\r")
        app.machine.run(180)
        caq = app.record_caq()
        name, payload = parse_caq(caq)
        self.assertEqual(name, b"TEST")

        app2 = self._app()
        self._boot(app2)
        mounted = app2.insert_caq(caq)
        self.assertEqual(mounted, "TEST")
        self._type(app2, 'CLOAD "TEST"')
        kb = app2.machine.bus.keyboard
        kb.press("\r"); app2.machine.run(14); kb.release("\r")
        app2.machine.run(180)
        self.assertIn("Found", self._screen(app2))
        # and the program LISTs back
        self._type(app2, "LIST")
        self.assertIn("HELLO", self._screen(app2))


if __name__ == "__main__":
    unittest.main()
