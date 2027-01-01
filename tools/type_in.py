# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Type a BASIC listing into the synthetic BASIC through the emulated keyboard.

Release gate 3 (Stage 10, "book listings") harness.  The listing is
entered key by key exactly as a reader would type it from a magazine
page, then RUN; the 40x24 text screen is returned for comparison.

Usage:
    python3 tools/type_in.py LISTING.bas [--input "5\r7\r"] [--frames 600]

[C 2026-12-12] original work.
"""

import argparse
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from aquarius.machine import AquariusMachine  # noqa: E402
from synth.build import build  # noqa: E402

PRESS, RELEASE = 8000, 3500


def type_key(m, ch, press=PRESS, release=RELEASE):
    m.bus.keyboard.press(ch)
    for _ in range(press):
        m.step()
    m.bus.keyboard.release(ch)
    for _ in range(release):
        m.step()


def screen_rows(m):
    t = m.bus.screen_text().decode("latin1")
    return [t[i:i + 40].rstrip() for i in range(0, len(t), 40)]


def boot_basic(img=None):
    """Boot the 24 KB synthetic product and enter the BASIC bank."""
    img = img or build()
    m = AquariusMachine(img["rom"], img["chargen"], lang_rom=img["lang"])
    m.run(30)
    for ch in "CALL A000\r":
        type_key(m, ch)
    m.run(80)
    return m


def listing_lines(text):
    """Program lines of a listing; blank lines and '#' comments skipped."""
    out = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        out.append(line.upper())
    return out


def type_in(m, lines, settle=40):
    for line in lines:
        for ch in line:
            type_key(m, ch)
        type_key(m, "\r")
        m.run(settle)


def run_listing(text, keys="", frames=600, img=None, key_gap=60):
    """Type `text` in, RUN it, feed `keys` (one at a time) and run on.

    Returns (machine, transcript) where transcript is the list of
    non-empty screen rows after the run.
    """
    m = boot_basic(img)
    type_in(m, listing_lines(text))
    type_in(m, ["RUN"], settle=frames)
    for ch in keys:
        type_key(m, ch)
        m.run(key_gap)
    return m, [r for r in screen_rows(m) if r]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("listing")
    ap.add_argument("--input", default="", help="keys to type after RUN "
                    "(\\r for RETURN)")
    ap.add_argument("--frames", type=int, default=600)
    a = ap.parse_args(argv)
    text = pathlib.Path(a.listing).read_text(encoding="latin1")
    keys = a.input.encode().decode("unicode_escape")
    _, rows = run_listing(text, keys, a.frames)
    print("\n".join(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
