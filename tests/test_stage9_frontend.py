# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Stage 9 tests: frontend wiring for the synthetic ROM variant.

Checks the "synth" ROM variant plumbing (AquariusApp.from_directory /
reconfigure_roms), manifest verification of the distributed images, and
the decode tool path.  Skips cleanly when the decoded synth images are
not present (bare checkout without running tools/decode_resources.py).

[C 2026-11-29]
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
ROMS = ROOT / "decoded" / "roms"
MANIFEST = ROOT / "docs" / "aquarius" / "manifest.md5"

have_synth = (ROMS / "synth.u2").exists() and (ROMS / "synth2.u5").exists()


class TestVariants(unittest.TestCase):

    def test_variant_tables(self):
        from aquarius.frontend_model import ROM_VARIANTS, _CHARGEN_FILES, _ROM_FILES
        # [C 2026-12-12] Stage 10 product is "synth24" (24 KB; was synth24)
        self.assertEqual(ROM_VARIANTS, ("s1", "s2", "synth", "synth24"))
        self.assertEqual(_ROM_FILES["synth"], "synth.u2")
        self.assertEqual(_ROM_FILES["synth24"], "synth24.u2")
        self.assertEqual(_CHARGEN_FILES["synth"], "synth2.u5")
        self.assertEqual(_CHARGEN_FILES["synth24"], "synth2.u5")
        self.assertEqual(_CHARGEN_FILES["s1"], "aq2.u5")

    def test_bogus_variant_rejected(self):
        from aquarius.frontend_model import AquariusApp
        with self.assertRaises(ValueError):
            AquariusApp.from_directory(str(ROMS), rom_variant="bogus")


@unittest.skipUnless(have_synth, "decoded synth images not present")
class TestSynthApp(unittest.TestCase):

    def test_from_directory_synth(self):
        from aquarius.frontend_model import AquariusApp
        app = AquariusApp.from_directory(
            str(ROMS), manifest=str(MANIFEST), rom_variant="synth")
        self.assertEqual(app.rom_variant, "synth")
        app.machine.run(30)
        text = app.machine.bus.screen_text().decode("latin1")
        self.assertIn("AQUARIUS SYNTH ROM 1.0", text)

    def test_manifest_md5s(self):
        import hashlib
        expected = {}
        for line in MANIFEST.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                digest, path = line.split(None, 1)
                expected[path.strip()] = digest
        for name in ("synth.u2", "synth2.u5"):
            data = (ROMS / name).read_bytes()
            self.assertEqual(hashlib.md5(data).hexdigest(),
                             expected[f"decoded/roms/{name}"],
                             f"{name} does not match the manifest")

    def test_dist_b64_matches_decoded(self):
        import base64
        import hashlib
        for name in ("synth.u2", "synth2.u5"):
            b64 = (ROOT / "synth" / "dist" / f"{name}.b64").read_text()
            decoded = base64.b64decode(b64)
            self.assertEqual(hashlib.md5(decoded).hexdigest(),
                             hashlib.md5((ROMS / name).read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
