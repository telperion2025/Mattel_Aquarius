# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Deterministic build of the synthetic Aquarius ROM images (Stage 9).

Builds from synth/rom_synth.asm and synth/basic.asm (via synth.asm)
and synth/chargen.py:

  synth/dist/synth.u2    8192-byte monitor product ($0000-$1FFF)
  synth/dist/synth2.u5   2048-byte chargen image
  synth/dist/synth24.u2  24576-byte product: monitor || language bank
                        (low 8 KB $0000-$1FFF, high 16 KB $A000-$DFFF)
                        [C 2026-12-12; was synth20, 12 KB bank, 2026-12-01]

Run as a module:  python3 -m synth.build

[S] 2026-11-29: original work, clean-room (see synth/rom_synth.asm header
and synth/LICENCE).  The build is pure stdlib and byte-for-byte
deterministic.
"""

import hashlib
import os

from .asm import Assembler
from .chargen import build_chargen

# [C 2026-11-30, Stage 10C-1] inter-bank contract: the language bank
# calls into the monitor by pinned address.  These are the only
# monitor symbols the bank may use; every monitor addition must be
# tail-appended or the pins below catch the drift.
CONTRACT_LABELS = ("putc", "prstr", "newline", "getkey",
                   # [C 2026-11-30, Stage 10C-3] tape codec: the bank
                   # calls the monitor's own byte-level routines so the
                   # cassette timings cannot drift between banks.  Not
                   # address-pinned: the monitor grows by tail-appending,
                   # so these float; only their existence is validated.
                   "wbyte", "rbyte", "wr_sync", "hunt_sync",
                   # [C 2026-12-12] PRINT CHR$(11) clears the screen
                   "cls",
                   # [C 2026-12-13] the bank's cell-aligned sync hunt
                   "readbit")
CONTRACT_PINS = {"putc": 0x028b, "prstr": 0x0316, "newline": 0x0306}
INJECT_MARKER = ("; PUTC / PRSTR / NEWLINE / GETKEY EQUs are injected "
                 "above this line by")

ROM_SIZE = 8192
CHARGEN_SIZE = 2048
LANG_SIZE = 16384            # 16 KB  [C 2026-12-12] the 24 KB
                              # product's language bank ($A000-$DFFF)
LANG_BASE = 0xA000            # bank address (also the bank's org)   [C 2026-11-30]

_HERE = os.path.dirname(os.path.abspath(__file__))
ASM_PATH = os.path.join(_HERE, "rom_synth.asm")
STUB_PATH = os.path.join(_HERE, "basic.asm")
DIST_DIR = os.path.join(_HERE, "dist")


def build() -> dict:
    """Assemble and pad the images.

    Returns {"rom", "chargen", "lang", "rom24"} bytes: rom is the 8 KB
    monitor product (byte-identical guarantee), chargen the 2 KB charset,
    lang the 16 KB language bank ($A000-$DFFF, the BASIC half of the 24 KB
    product), rom24 = rom || lang the 24 KB product file.  [C 2026-12-12]
    """
    with open(ASM_PATH, "r", encoding="utf-8") as fh:
        source = fh.read()
    monitor = Assembler(source)
    code = monitor.assemble()
    if code is None:
        raise RuntimeError("assembler returned no image")
    # [C 2026-11-29] Stage 10: assemble the 16 KB product's language bank
    with open(STUB_PATH, "r", encoding="utf-8") as fh:
        bank_source_text = fh.read()
    # [C 2026-11-30] inject the contract EQUs from the monitor's own
    # label table and pin the fixed addresses, so the bank cannot
    # silently drift from the monitor it calls into
    contract_lines = []
    for name in CONTRACT_LABELS:
        if name not in monitor.labels:
            raise RuntimeError(
                "monitor label %r missing: contract broken" % name)
        addr = monitor.labels[name]
        if name in CONTRACT_PINS and addr != CONTRACT_PINS[name]:
            raise RuntimeError(
                "contract pin moved: %s is $%04x, expected $%04x "
                "(all monitor additions must be tail-appended)"
                % (name, addr, CONTRACT_PINS[name]))
        contract_lines.append("%s EQU $%04x" % (name.upper(), addr))
    contract_block = "\n".join(contract_lines) + "\n"
    if INJECT_MARKER not in bank_source_text:
        raise RuntimeError("basic.asm contract injection marker missing")
    bank_source = bank_source_text.replace(
        INJECT_MARKER, contract_block + INJECT_MARKER, 1)
    if len(code) > ROM_SIZE:
        raise RuntimeError(
            "ROM overflow: %d bytes emitted, %d available" % (len(code), ROM_SIZE))
    rom = bytes(code) + b"\x00" * (ROM_SIZE - len(code))
    chargen = build_chargen()
    if len(chargen) != CHARGEN_SIZE:
        raise RuntimeError("chargen size mismatch: %d" % len(chargen))
    bank_full = Assembler(bank_source).assemble()
    if bank_full is None:
        raise RuntimeError("language bank assembler returned no image")
    # the bank assembles at org $A000, so the bank is the tail of its image
    bank = bank_full[LANG_BASE:]
    if len(bank) > LANG_SIZE:
        raise RuntimeError(
            "language bank overflow: %d bytes emitted, %d available"
            % (len(bank), LANG_SIZE))
    lang = bytes(bank) + b"\x00" * (LANG_SIZE - len(bank))
    return {"rom": rom, "chargen": chargen, "lang": lang,
            "rom24": rom + lang}


def main() -> int:
    images = build()
    os.makedirs(DIST_DIR, exist_ok=True)
    for name, data in (("synth.u2", images["rom"]),
                       ("synth2.u5", images["chargen"]),
                       ("synth24.u2", images["rom24"])):
        path = os.path.join(DIST_DIR, name)
        with open(path, "wb") as fh:
            fh.write(data)
        print("%s  %d bytes  sha256 %s" % (name, len(data),
                                          hashlib.sha256(data).hexdigest()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
