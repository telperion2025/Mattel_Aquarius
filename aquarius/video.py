# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Mattel Aquarius video: memory-mapped 40x24 text layer + renderer.

(Corrected 2026-11-29: an earlier draft of the hand-off brief wrongly claimed a
TMS9928A VDP on I/O ports. The real Aquarius has no VDP chip at all: the
character matrix is plain RAM at $3000 and the colour matrix at $3400. The
fictitious VDP class and its port block were removed.)

Text mode [C, design-spec §4 / FAQ]: 40x24 character matrix at $3000 (960
bytes), colour matrix at $3400 (one colour byte per cell, high nibble =
foreground, low nibble = background [C, closed 2026-11-29: the ROM's own
boot fill is $06 = black on cyan]).  Block graphics: 80x72 pixels as 2x1
character-cell sub-blocks via the chargen glyph set above ASCII [C].

Renderer contract (design-spec §4): the renderer produces a flat framebuffer
(320x192 greyscale, 8bpp) that frontends only blit; per-cell dirty tracking
for speed (deferred to Stage 2 when the real renderer lands).
"""

TEXT_COLS = 40                     # 40x24 text                              [C]
TEXT_ROWS = 24
TEXT_BYTES = TEXT_COLS * TEXT_ROWS   # 960 bytes of character matrix

# 16-colour palette [C, TBD #2 closed 2026-11-29]: colour byte = fg<<4 | bg; fg/bg index
# into this table (0-7 normal, 8-15 bright variants).
COLOUR_NAMES = (
    "black", "blue", "red", "magenta", "green", "cyan", "yellow", "white",
    "orange", "pink", "grey", "brown", "teal", "lime", "violet", "cyan-bright",
)
COLOUR_RGB = (
    (0, 0, 0), (0, 0, 128), (128, 0, 0), (128, 0, 128), (0, 128, 0), (0, 128, 128),
    (128, 128, 0), (128, 128, 128), (255, 140, 0), (255, 120, 180), (160, 160, 160),
    (139, 69, 19), (0, 128, 128), (0, 255, 0), (128, 0, 255), (0, 255, 255),
)


def frame_cells(bus) -> list:
    """The 40x24 text layer as a list of 24 rows of (char, colour) cells."""
    screen = bus.screen_text()
    colour = bus.colour_ram()
    cells = []
    for r in range(TEXT_ROWS):
        row = []
        for c in range(TEXT_COLS):
            idx = r * TEXT_COLS + c
            row.append((screen[idx], colour[idx] if idx < len(colour) else 0))
        cells.append(row)
    return cells


def cell_foreground(colour: int) -> int:
    """Foreground colour index of a per-cell colour byte (high nibble)."""
    return (colour >> 4) & 0x0F


def cell_background(colour: int) -> int:
    """Background colour index of a per-cell colour byte (low nibble)."""
    return colour & 0x0F


def frame_buffer(bus) -> bytes:
    """Flat framebuffer of the current text layer, 40x24 cells x 8x8 pixels,
    8bpp greyscale (0 = black, 255 = white) per pixel, row-major, top row first.

    [C] 2026-11-29 rewrite: codes >= $80 are the block-graphics glyphs of
    the 2 KB chargen (80x72 display as 2x1 sub-blocks per cell), NOT
    inverse video -- the old `char & 0x7F` + invert-on-bit-7 behaviour
    rendered glyph $00 for every block code.  Inverse video on the real
    Aquarius is done by swapping the colour nibbles in colour RAM, not
    by a character bit.  Nibble order (TBD #2) is now closed: the ROM's
    own boot fill of colour RAM is $06 = black foreground on cyan
    background -- high nibble = fg, low nibble = bg.

    Greyscale keeps the legacy contract (lit = white when fg non-zero);
    use frame_buffer_colour for the RGB render.
    """
    cells = frame_cells(bus)
    out = bytearray()
    for r, row in enumerate(cells):
        for y in range(8):
            for c, (char, colour) in enumerate(row):
                fg = cell_foreground(colour)
                glyph = bus.glyph(char & 0xFF) if bus.glyph is not None \
                    else b"\x00" * 8
                for x in range(8):
                    lit = ((glyph[y] >> (7 - x)) & 1) != 0
                    out.append(255 if (lit and fg) else 0)
    return bytes(out)


def _pixel_row(bits: int, fg: bytes, bg: bytes) -> bytes:
    """8 RGB pixels for one glyph row byte (MSB = leftmost pixel)."""
    fg, bg = bytes(fg), bytes(bg)
    return b"".join(fg if (bits >> (7 - x)) & 1 else bg for x in range(8))


# [C 2026-12-15] packaging perf: (glyph row byte, fg, bg) -> 24 bytes.
# At most 256 x 16 x 16 entries; output is byte-identical to the old
# per-pixel loop (which made one frame cost ~11 ms and held the tkinter
# window to about a third of real speed).
_ROW_CACHE = {}


def frame_buffer_colour(bus) -> bytes:
    """RGB framebuffer of the text layer, 40x24 cells x 8x8 pixels x 3
    bytes, row-major.  Lit pixels take the cell's foreground colour,
    unlit pixels its background colour (nibble order above, [C])."""
    cells = frame_cells(bus)
    blank = b"\x00" * 8
    out = []
    cache = _ROW_CACHE
    for row in cells:
        spans = []
        for char, colour in row:
            fgi = cell_foreground(colour) & 0x0F
            bgi = cell_background(colour) & 0x0F
            glyph = bus.glyph(char & 0xFF) if bus.glyph is not None \
                else blank
            spans.append((glyph, fgi, bgi))
        for y in range(8):
            for glyph, fgi, bgi in spans:
                key = (glyph[y], fgi, bgi)
                px = cache.get(key)
                if px is None:
                    px = cache[key] = _pixel_row(
                        glyph[y], COLOUR_RGB[fgi], COLOUR_RGB[bgi])
                out.append(px)
    return b"".join(out)


def frame_bytes(bus) -> bytes:
    """Flat greyscale framebuffer of the text layer (Stage 1/2 render)."""

    return frame_buffer(bus)


__all__ = [
    "TEXT_COLS", "TEXT_ROWS", "TEXT_BYTES", "COLOUR_NAMES", "COLOUR_RGB",
    "frame_cells", "frame_buffer", "frame_buffer_colour", "frame_bytes",
    "cell_foreground", "cell_background",
]
