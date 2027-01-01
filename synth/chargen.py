# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Character generator for the synthetic Aquarius ROM (Stage 9).

[S] 2026-11-29: original 2 KB chargen, written from scratch for this
project.  No glyph data is copied from the Mattel ROM's character generator
or from any third-party font: these are hand-authored bit patterns.

Layout (256 glyphs x 8 bytes = 2048 bytes, matching the Aquarius 2 KB
chargen, which the video layer reads as glyph[y] bit (7-x) for pixel x):

  $00-$1F  blank (control range; the monitor never prints these)
  $20-$7F  5x7 ASCII font, top-aligned in 8 rows, columns 1-5 of 8
  $80-$9F  quadrant block graphics: low nibble bit n lights quadrant n
           (1 = top-left, 2 = top-right, 4 = bottom-left, 8 = bottom-right)
  $A0-$BF, $E0-$FF  2 x 3 mosaics (BASIC's PSET grid, 80 x 72): bits 5
           and 7 set; bit 0 top-left, 1 top-right, 2 middle-left,
           3 middle-right, 4 bottom-left, 6 bottom-right; $FF is solid
           [C 2026-12-12; replaced quadrants $A0-$BF and the 75%/solid
           $E0-$FF]
  $C0-$DF  50% dither patterns

Glyph row byte: pixel at character column x (0-7) is bit (7-x); the 5x7
font uses screen columns 1-5, so font column fx (0-4) sets bit (6-fx).
"""

from typing import Dict, List

GLYPH_COUNT = 256
GLYPH_BYTES = 8


# ---------------------------------------------------------------------------
# 5x7 ASCII font, hand-authored.  Each glyph is a list of up to 7 strings
# of up to 5 characters, '#' = lit.
# ---------------------------------------------------------------------------
_F: Dict[int, List[str]] = {
    0x20: [],                                   # space
    0x21: ["#", "#", "#", "", "#", "#"],          # !
    0x22: ["## ##", " ## ", "    ", "    ", "    ", "    "],  # "
    0x23: [" # # ", "#####", " # # ", "#####", " # # ", "    "],  # ?
    0x24: ["  #  ", " ### ", "# #  ", " ### ", "  # #", " ### ", "  #  "],  # $ (7 rows)
    0x25: ["##  #", "## # ", "  #  ", " # ##", "#  ##", "    "],  # %
    0x26: [" ##  ", "#   #", " ##  ", "#  # ", "# # #", " ### ", "    "],  # &
    0x27: ["#", "#", "  ", "  ", "  ", "  "],      # '
    0x28: ["  #", " # ", " # ", " # ", " # ", "  #", "  "],  # (
    0x29: ["#  ", "  #", "  #", "  #", "  #", "#  ", "  "],  # )
    0x2A: ["  #  ", "# # #", " ### ", "# # #", "  #  ", "    "],  # *
    0x2B: ["     ", "  #  ", "  #  ", "#####", "  #  ", "  #  ", "     "],  # +
    0x2C: ["  ", "  ", "  ", "  ", " #", "# "],    # ,
    0x2D: ["     ", "     ", "     ", "#####", "     ", "     "],  # -
    0x2E: ["", "", "", "#", "#"],                   # .
    0x2F: ["    #", "   # ", "  #  ", " #   ", "#    ", "     "],  # /
    0x30: [" ### ", "#   #", "#  ##", "# # #", "##  #", "#   #", " ### "],  # 0
    0x31: ["  #  ", " ##  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],  # 1
    0x32: [" ### ", "#   #", "    #", "  ## ", " #   ", "#    ", "#####"],  # 2
    0x33: ["#####", "    #", "   # ", "  ## ", "    #", "#   #", " ### "],  # 3
    0x34: ["   # ", "  ## ", " # # ", "#  # ", "#####", "   # ", "   # "],  # 4
    0x35: ["#####", "#    ", "#### ", "    #", "    #", "#   #", " ### "],  # 5
    0x36: ["  ### ", " #   ", "#    ", "#### ", "#   #", "#   #", " ### "],  # 6
    0x37: ["#####", "    #", "   # ", "  #  ", " #   ", " #   ", " #   "],  # 7
    0x38: [" ### ", "#   #", "#   #", " ### ", "#   #", "#   #", " ### "],  # 8
    0x39: [" ### ", "#   #", "#   #", " ####", "    #", "   # ", " ##  "],  # 9
    0x3A: ["", "#", "", "#", "#"],                   # :
    0x3B: ["  ", " #", "", " #", "# "],              # ;
    0x3C: ["   #", "  # ", " #  ", "#   ", " #  ", "  # ", "   #"],  # <
    0x3D: ["     ", "     ", "#####", "     ", "#####", "     "],  # =
    0x3E: ["#   ", " #  ", "  # ", "   #", "  # ", " #  ", "#   "],  # >
    0x3F: [" ### ", "#   #", "    #", "  ## ", " #   ", "     ", " #   "],  # ?
    0x40: [" ### ", "#   #", "#  ##", "# # #", "# ## ", "#    ", " ####"],  # @
    0x41: [" ### ", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],  # A
    0x42: ["#### ", "#   #", "#   #", "#### ", "#   #", "#   #", "#### "],  # B
    0x43: [" ####", "#    ", "#    ", "#    ", "#    ", "#    ", " ####"],  # C
    0x44: ["#### ", "#   #", "#   #", "#   #", "#   #", "#   #", "#### "],  # D
    0x45: ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#####"],  # E
    0x46: ["#####", "#    ", "#    ", "#### ", "#    ", "#    ", "#    "],  # F
    0x47: [" ####", "#    ", "#    ", "#  ##", "#   #", "#   #", " ####"],  # G
    0x48: ["#   #", "#   #", "#   #", "#####", "#   #", "#   #", "#   #"],  # H
    0x49: [" ### ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],  # I
    0x4A: ["  ###", "   # ", "   # ", "   # ", "   # ", "#  # ", " ##  "],  # J
    0x4B: ["#   #", "#  # ", "# #  ", "##   ", "# #  ", "#  # ", "#   #"],  # K
    0x4C: ["#    ", "#    ", "#    ", "#    ", "#    ", "#    ", "#####"],  # L
    0x4D: ["#   #", "## ##", "# # #", "#   #", "#   #", "#   #", "#   #"],  # M
    0x4E: ["#   #", "##  #", "# # #", "#  ##", "#   #", "#   #", "#   #"],  # N
    0x4F: [" ### ", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],  # O
    0x50: ["#### ", "#   #", "#   #", "#### ", "#    ", "#    ", "#    "],  # P
    0x51: [" ### ", "#   #", "#   #", "#   #", "# # #", "#  # ", " ## #"],  # Q
    0x52: ["#### ", "#   #", "#   #", "#### ", "# #  ", "#  # ", "#   #"],  # R
    0x53: [" ####", "#    ", "#    ", " ### ", "    #", "    #", "#### "],  # S
    0x54: ["#####", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  "],  # T
    0x55: ["#   #", "#   #", "#   #", "#   #", "#   #", "#   #", " ### "],  # U
    0x56: ["#   #", "#   #", "#   #", "#   #", "#   #", " # # ", "  #  "],  # V
    0x57: ["#   #", "#   #", "#   #", "# # #", "# # #", "## ##", "#   #"],  # W
    0x58: ["#   #", "#   #", " # # ", "  #  ", " # # ", "#   #", "#   #"],  # X
    0x59: ["#   #", "#   #", " # # ", "  #  ", "  #  ", "  #  ", "  #  "],  # Y
    0x5A: ["#####", "    #", "   # ", "  #  ", " #   ", "#    ", "#####"],  # Z
    0x5B: [" ## ", " #  ", " #  ", " #  ", " #  ", " #  ", " ## "],  # [
    0x5C: ["#    ", " #   ", "  #  ", "   # ", "    #", "     "],  # backslash
    0x5D: [" ## ", "  # ", "  # ", "  # ", "  # ", "  # ", " ## "],  # ]
    0x5E: ["  #  ", " # # ", "#   #", "     ", "     "],  # ^
    0x5F: ["", "", "", "", "", "#####"],              # _
    0x60: ["# ", " #", "  ", "  ", "  "],              # `
    0x61: ["     ", "     ", " ### ", "    #", " ####", "#   #", " ####"],  # a
    0x62: ["#    ", "#    ", "#### ", "#   #", "#   #", "#   #", "#### "],  # b
    0x63: ["     ", "     ", " ####", "#    ", "#    ", "#    ", " ####"],  # c
    0x64: ["    #", "    #", " ####", "#   #", "#   #", "#   #", " ####"],  # d
    0x65: ["     ", "     ", " ### ", "#   #", "#####", "#    ", " ### "],  # e
    0x66: ["  ## ", " #  #", " #   ", "###  ", " #   ", " #   ", " #   "],  # f
    0x67: ["     ", " ####", "#   #", "#   #", " ####", "    #", " ### "],  # g
    0x68: ["#    ", "#    ", "#### ", "#   #", "#   #", "#   #", "#   #"],  # h
    0x69: ["  #  ", "     ", " ##  ", "  #  ", "  #  ", "  #  ", " ### "],  # i
    0x6A: ["   # ", "     ", "  ## ", "   # ", "   # ", "#  # ", " ##  "],  # j
    0x6B: ["#    ", "#    ", "#  # ", "# #  ", "##   ", "# #  ", "#  # "],  # k
    0x6C: [" ##  ", "  #  ", "  #  ", "  #  ", "  #  ", "  #  ", " ### "],  # l
    0x6D: ["     ", "     ", "## # ", "# # #", "# # #", "#   #", "#   #"],  # m
    0x6E: ["     ", "     ", "#### ", "#   #", "#   #", "#   #", "#   #"],  # n
    0x6F: ["     ", "     ", " ### ", "#   #", "#   #", "#   #", " ### "],  # o
    0x70: ["     ", "#### ", "#   #", "#### ", "#    ", "#    ", "#    "],  # p
    0x71: ["     ", " ####", "#   #", "#   #", " ####", "    #", "    #"],  # q
    0x72: ["     ", "     ", "# ## ", "##   ", "#    ", "#    ", "#    "],  # r
    0x73: ["     ", "     ", " ####", "#    ", " ### ", "    #", "#### "],  # s
    0x74: ["#    ", "#    ", "#####", "#    ", "#    ", "#    ", " #  #"],  # t
    0x75: ["     ", "     ", "#   #", "#   #", "#   #", "#   #", " ####"],  # u
    0x76: ["     ", "     ", "#   #", "#   #", "#   #", " # # ", "  #  "],  # v
    0x77: ["     ", "     ", "#   #", "# # #", "# # #", "# # #", " # # "],  # w
    0x78: ["     ", "     ", "#   #", " # # ", "  #  ", " # # ", "#   #"],  # x
    0x79: ["     ", "#   #", "#   #", "#   #", " ####", "    #", " ### "],  # y
    0x7A: ["     ", "     ", "#####", "   # ", "  #  ", " #   ", "#####"],  # z
    0x7B: ["   #", "  # ", "  # ", "#   ", "  # ", "  # ", "   #"],  # {
    0x7C: ["#", "#", "#", "#", "#", "#", "#"],          # |
    0x7D: ["#   ", " #  ", " #  ", "  # ", " #  ", " #  ", "#   "],  # }
    0x7E: ["     ", " # # ", "# # #", " # # ", "     "],  # ~ (approx)
}


def _font_glyph(code: int) -> bytes:
    """8 bytes for one 5x7 font glyph."""
    rows = _F.get(code, [])
    out = bytearray(8)
    for y in range(min(7, len(rows))):
        row = rows[y]
        b = 0
        for fx, ch in enumerate(row[:5]):
            if ch == "#":
                b |= 1 << (6 - fx)     # screen column fx+1 -> bit 7-(fx+1)
        out[y] = b
    return bytes(out)


def _block_glyph(code: int) -> bytes:
    """Quadrant block: low nibble lights quadrants.

    bit 1 top-left, bit 2 top-right, bit 4 bottom-left, bit 8 bottom-right.
    Each quadrant is 4x4 pixels (columns 0-3 / 4-7, rows 0-3 / 4-7).
    """
    n = code & 0x0F
    out = bytearray(8)
    for y in range(8):
        b = 0
        if y < 4:
            if n & 1:
                b |= 0xF0
            if n & 2:
                b |= 0x0F
        else:
            if n & 4:
                b |= 0xF0
            if n & 8:
                b |= 0x0F
        out[y] = b
    return bytes(out)


_MOSAIC_BITS = ((0, 0, 0x01), (0, 1, 0x02), (1, 0, 0x04),
                (1, 1, 0x08), (2, 0, 0x10), (2, 1, 0x40))
_MOSAIC_ROWS = ((0, 1, 2), (3, 4), (5, 6, 7))   # 3 / 2 / 3 pixel rows


def _mosaic_glyph(code: int) -> bytes:
    """2 x 3 mosaic: see the module docstring for the bit layout."""
    out = bytearray(8)
    for band, side, bit in _MOSAIC_BITS:
        if code & bit:
            for y in _MOSAIC_ROWS[band]:
                out[y] |= 0xF0 if side == 0 else 0x0F
    return bytes(out)


def _dither_glyph(code: int) -> bytes:
    """$C0-$DF 50% checker dither, $E0-$EF 75% pattern, $F0-$FF solid."""
    out = bytearray(8)
    if 0xC0 <= code <= 0xDF:
        for y in range(8):
            out[y] = 0xAA if (y & 1) == 0 else 0x55
    elif 0xE0 <= code <= 0xEF:
        for y in range(8):
            out[y] = 0xDD if (y & 1) == 0 else 0x77
    else:
        for y in range(8):
            out[y] = 0xFF
    return bytes(out)


def build_chargen() -> bytes:
    """The full deterministic 2048-byte synthetic chargen."""
    out = bytearray(GLYPH_COUNT * GLYPH_BYTES)
    for code in range(0x20, 0x80):
        g = _font_glyph(code)
        out[code * 8:code * 8 + 8] = g
    for code in range(0x80, 0x100):
        if code & 0xA0 == 0xA0:
            g = _mosaic_glyph(code)
        elif code < 0xC0:
            g = _block_glyph(code)
        else:
            g = _dither_glyph(code)
        out[code * 8:code * 8 + 8] = g
    return bytes(out)


__all__ = ["build_chargen", "GLYPH_COUNT", "GLYPH_BYTES"]
