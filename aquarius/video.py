"""Mattel Aquarius video: TMS9928A VDP stub + 40x24 text-layer decode.

Stage 1 (per docs/aquarius/handoff-flint.md): the VDP (TMS9928A) is not
memory-mapped; it hangs off I/O ports ($00-$03 for write reg / read reg /
VRAM write / VRAM read).  Stage 1 stubs the VDP with a raw VRAM dump plus a
text-layer decode instead of a real renderer; the acceptance test reads the
name table, not pixels.

Text mode [C, design-spec §4 / FAQ]: 40x24 character matrix at $3000 (960
bytes), colour matrix at $3400 (one colour byte per cell, high nibble =
foreground, low nibble = background).  Block graphics: 80x72 pixels as 2x1
character-cell sub-blocks via the chargen glyph set above ASCII [C].

Renderer contract (design-spec §4): the renderer produces a flat framebuffer
(320x192 greyscale, 8bpp) that frontends only blit; per-cell dirty tracking
for speed (deferred to Stage 2 when the real renderer lands).
"""

VRAM_SIZE = 0x4000                 # TMS9928A-style 16K VRAM
NAME_TABLE_BASE = 0x0000          # name table at VRAM offset 0 in text mode
NAME_BYTES = 960 * 2               # 2 bytes per text name entry (char, colour)

TEXT_COLS = 40                     # 40x24 text                              [C]
TEXT_ROWS = 24
TEXT_BYTES = TEXT_COLS * TEXT_ROWS   # 960 bytes of character matrix

# 16-colour palette [TBD #2 -> Phase 1]: colour byte = fg<<4 | bg; fg/bg index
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


class VDP:
    """Stubbed TMS9928A: VRAM + registers + text-layer decode."""

    def __init__(self) -> None:
        self.vram = bytearray(VRAM_SIZE)
        self.reg = 0x00                # current VDP register value
        self._vram_cursor = 0         # VRAM byte-address cursor for port ops
        self.mode = 0x00               # 0 = text mode (default)

    # ---- Registers (port $00 write / $01 read) ---------------------------
    def write_reg(self, value: int) -> None:
        self.reg = value & 0x3F
        self.mode = self.reg & 0x07     # mode field (0 = text)

    def read_reg(self) -> int:
        return self.reg & 0x3F

    # ---- VRAM (port $02 write / $03 read) -------------------------------
    def write_vram(self, value: int) -> None:
        addr = self._vram_cursor & (VRAM_SIZE - 1)
        self.vram[addr] = value & 0xFF
        self._vram_cursor = (addr + 1) & (VRAM_SIZE - 1)

    def read_vram(self) -> int:
        addr = self._vram_cursor & (VRAM_SIZE - 1)
        v = self.vram[addr]
        self._vram_cursor = (addr + 1) & (VRAM_SIZE - 1)
        return v

    # ---- Text layer --------------------------------------------------------
    def text_cells(self, bus) -> list:
        """The 40x24 text layer as a list of 24 rows of (char, colour) cells."""
        return frame_cells(bus)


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

    Stage 2 real renderer (text mode): per cell, per pixel row y / column x, the
    pixel is lit when the chargen glyph bit (7-x) of row y is set, inverted when
    the cell code carries the inverse bit (0x80); the cell foreground comes from
    the per-cell colour byte (high nibble = fg, low nibble = bg; nibble order
    pinned by ROM behaviour in Phase 1, [TBD #2]).

    Unlit pixels render black in the greyscale buffer; lit pixels render white
    when the foreground nibble is non-zero.  Block graphics (char codes >= 0x80,
    80x72 2x1 sub-cells) land with the real TMS9928A renderer in Stage 2
    acceptance.
    """
    cells = frame_cells(bus)
    out = bytearray()
    width_px = TEXT_COLS * 8
    for r, row in enumerate(cells):
        for y in range(8):
            for c, (char, colour) in enumerate(row):
                fg = cell_foreground(colour)
                inv = bool(char & 0x80)
                glyph = bus.glyph(char & 0x7F) if bus.glyph is not None else b"\x00" * 8
                for x in range(8):
                    lit = ((glyph[y] >> (7 - x)) & 1) != 0
                    if inv:
                        lit = not lit
                    out.append(255 if (lit and fg) else 0)
    return bytes(out)


def frame_bytes(bus) -> bytes:
    """Flat greyscale framebuffer of the text layer (Stage 1/2 render)."""
    return frame_buffer(bus)


__all__ = [
    "VDP", "VRAM_SIZE", "NAME_TABLE_BASE", "NAME_BYTES", "COLOUR_NAMES",
    "COLOUR_RGB", "TEXT_COLS", "TEXT_ROWS", "TEXT_BYTES", "frame_cells",
    "frame_buffer", "frame_bytes", "cell_foreground", "cell_background",
]
