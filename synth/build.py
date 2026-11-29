"""Deterministic build of the synthetic Aquarius ROM images (Stage 9).

Builds from synth/rom_synth.asm (via synth.asm) and synth/chargen.py:

  synth/dist/synth.u2   8192-byte character ROM image ($0000-$1FFF)
  synth/dist/synth2.u5  2048-byte chargen image

Run as a module:  python3 -m synth.build

[S] 2026-11-29: original work, clean-room (see synth/rom_synth.asm header
and synth/LICENCE).  The build is pure stdlib and byte-for-byte
deterministic.
"""

import hashlib
import os

from .asm import Assembler
from .chargen import build_chargen

ROM_SIZE = 8192
CHARGEN_SIZE = 2048

_HERE = os.path.dirname(os.path.abspath(__file__))
ASM_PATH = os.path.join(_HERE, "rom_synth.asm")
DIST_DIR = os.path.join(_HERE, "dist")


def build() -> dict:
    """Assemble and pad both images.  Returns {"rom", "chargen"} bytes."""
    with open(ASM_PATH, "r", encoding="utf-8") as fh:
        source = fh.read()
    code = Assembler(source).assemble()
    if code is None:
        raise RuntimeError("assembler returned no image")
    if len(code) > ROM_SIZE:
        raise RuntimeError(
            "ROM overflow: %d bytes emitted, %d available" % (len(code), ROM_SIZE))
    rom = bytes(code) + b"\x00" * (ROM_SIZE - len(code))
    chargen = build_chargen()
    if len(chargen) != CHARGEN_SIZE:
        raise RuntimeError("chargen size mismatch: %d" % len(chargen))
    return {"rom": rom, "chargen": chargen}


def main() -> int:
    images = build()
    os.makedirs(DIST_DIR, exist_ok=True)
    for name, data in (("synth.u2", images["rom"]),
                       ("synth2.u5", images["chargen"])):
        path = os.path.join(DIST_DIR, name)
        with open(path, "wb") as fh:
            fh.write(data)
        print("%s  %d bytes  sha256 %s" % (name, len(data),
                                          hashlib.sha256(data).hexdigest()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
