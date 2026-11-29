"""Deterministic build of the synthetic Aquarius ROM images (Stage 9).

Builds from synth/rom_synth.asm and synth/basic_stub.asm (via synth.asm)
and synth/chargen.py:

  synth/dist/synth.u2    8192-byte monitor product ($0000-$1FFF)
  synth/dist/synth2.u5   2048-byte chargen image
  synth/dist/synth16.u2  16384-byte product: monitor || language bank
                        (low half $0000-$1FFF, high half $A000-$BFFF)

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
LANG_SIZE = 8192             # [C 2026-11-29] Stage 10 language bank
LANG_BASE = 0xA000            # bank address (also the stub's org)        [C]

_HERE = os.path.dirname(os.path.abspath(__file__))
ASM_PATH = os.path.join(_HERE, "rom_synth.asm")
STUB_PATH = os.path.join(_HERE, "basic_stub.asm")
DIST_DIR = os.path.join(_HERE, "dist")


def build() -> dict:
    """Assemble and pad the images.

    Returns {"rom", "chargen", "lang", "rom16"} bytes: rom is the 8 KB
    monitor product (byte-identical guarantee), chargen the 2 KB charset,
    lang the 8 KB language bank ($A000-$BFFF, the BASIC half of the 16 KB
    product), rom16 = rom || lang the 16 KB product file.  [C 2026-11-29]
    """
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
    # [C 2026-11-29] Stage 10: assemble the 16 KB product's language bank
    with open(STUB_PATH, "r", encoding="utf-8") as fh:
        stub_source = fh.read()
    stub_full = Assembler(stub_source).assemble()
    if stub_full is None:
        raise RuntimeError("language bank assembler returned no image")
    # the stub assembles at org $A000, so the bank is the tail of its image
    stub = stub_full[LANG_BASE:]
    if len(stub) > LANG_SIZE:
        raise RuntimeError(
            "language bank overflow: %d bytes emitted, %d available"
            % (len(stub), LANG_SIZE))
    lang = bytes(stub) + b"\x00" * (LANG_SIZE - len(stub))
    return {"rom": rom, "chargen": chargen, "lang": lang,
            "rom16": rom + lang}


def main() -> int:
    images = build()
    os.makedirs(DIST_DIR, exist_ok=True)
    for name, data in (("synth.u2", images["rom"]),
                       ("synth2.u5", images["chargen"]),
                       ("synth16.u2", images["rom16"])):
        path = os.path.join(DIST_DIR, name)
        with open(path, "wb") as fh:
            fh.write(data)
        print("%s  %d bytes  sha256 %s" % (name, len(data),
                                          hashlib.sha256(data).hexdigest()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
