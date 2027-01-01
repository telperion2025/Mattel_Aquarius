# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Minimal from-scratch PNG encoder (no external dependencies).

Greyscale 8-bit and RGB 8-bit, no interlace — enough for emulator
screenshots and headless PNG frame captures (design-spec §8, headless
harness).  Pure stdlib: struct + zlib.
"""

import struct
import zlib


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data +
            struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def _encode(width: int, height: int, rows, color_type: int,
            palette: bytes = None) -> bytes:
    """rows: iterable of `height` scanlines, each a packed pixel row
    (1 byte/pixel grey, 3 bytes/pixel RGB), WITHOUT the PNG filter byte.
    `palette` (PLTE payload) is inserted before IDAT for indexed images.
    """
    raw = bytearray()
    for row in rows:
        raw.append(0)                      # filter type 0 (None)
        raw += row
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    out = (b"\x89PNG\r\n\x1a\n" +
           _chunk(b"IHDR", ihdr))
    if palette is not None:
        out += _chunk(b"PLTE", palette)
    return (out +
            _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            _chunk(b"IEND", b""))


def grey_png(width: int, height: int, pixels: bytes) -> bytes:
    """PNG from a flat 8bpp greyscale buffer (0-255), row-major."""
    if len(pixels) != width * height:
        raise ValueError("pixel buffer size mismatch")
    rows = (pixels[y * width:(y + 1) * width] for y in range(height))
    return _encode(width, height, rows, 0)


def rgb_png(width: int, height: int, pixels: bytes) -> bytes:
    """PNG from a flat RGB buffer, row-major."""
    if len(pixels) != width * height * 3:
        raise ValueError("pixel buffer size mismatch")
    rows = (pixels[y * width * 3:(y + 1) * width * 3]
            for y in range(height))
    return _encode(width, height, rows, 2)


def palette_png(width: int, height: int, indices: bytes, palette) -> bytes:
    """PNG with an indexed palette; palette = up to 256 (r, g, b) tuples."""
    pal = bytearray()
    for r, g, b in palette:
        pal += bytes((r & 0xFF, g & 0xFF, b & 0xFF))
    rows = (indices[y * width:(y + 1) * width] for y in range(height))
    return _encode(width, height, rows, 3, palette=bytes(pal))


__all__ = ["grey_png", "rgb_png", "palette_png"]
