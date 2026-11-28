"""Headless runner: boot a real Aquarius ROM image and dump state/screen.

ROM policy (house doctrine): ROMs are user-supplied and md5-verified, never
shipped.  The Aquarius BASIC ROMs decode from `resources/roms/*.b64` via
`python3 tools/decode_resources.py` (MD5-verified against
`docs/aquarius/manifest.md5`); tests refuse to run if decode fails.

Usage:
    python run_headless.py decoded/roms/aq_s2.u2 --frames 60 --screen

Stage 1 acceptance: run the real BASIC ROM, decode the VDP text layer, and
assert the boot banner ("BASIC" / "Press RETURN key to start").
"""

import argparse
import hashlib
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from aquarius.machine import AquariusMachine
from aquarius.video import frame_cells


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Headless Mattel Aquarius runner")
    ap.add_argument("rom", help="8 KB BASIC ROM image (user-supplied, decoded)")
    ap.add_argument("--charset", default=None, help="2 KB charset ROM (user-supplied)")
    ap.add_argument("--frames", type=int, default=60, help="PAL frames to execute (default 60)")
    ap.add_argument("--screen", action="store_true",
                    help="render the 40x24 VDP text layer as text after the run")
    args = ap.parse_args(argv)

    rom = pathlib.Path(args.rom).read_bytes()
    if len(rom) != 0x2000:
        print(f"ROM must be exactly 8 KB, refusing: {len(rom)} bytes", file=sys.stderr)
        return 2
    digest = hashlib.md5(rom).hexdigest()
    print(f"ROM md5 {digest}")
    chargen = (pathlib.Path(args.charset).read_bytes()
               if args.charset else pathlib.Path(
                   ROOT / "decoded" / "roms" / "aq2.u5").read_bytes())
    if len(chargen) != 0x800:
        print(f"Charset must be exactly 2 KB, refusing: {len(chargen)} bytes",
              file=sys.stderr)
        return 2

    m = AquariusMachine(rom, chargen, ram_pack_kb=0, cart=None, rom_variant="s2")
    m.run(args.frames)

    st = m.state()
    print(f"frames={st['frames']} tstates={st['total_tstates']} "
          f"pc={st['pc']:#06x} sp={st['sp']:#06x} halted={st['halted']}")
    if args.screen:
        cells = frame_cells(m.bus)
        for r, row in enumerate(cells):
            line = "".join(chr(ch) if 32 <= ch < 127 else "." for ch, _c in row)
            print(f"{r:2d} |{line}|")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
