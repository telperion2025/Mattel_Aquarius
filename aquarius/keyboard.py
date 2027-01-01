# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Mattel Aquarius keyboard: 8x6 scan matrix + host-key mapping (Stage 1/2).

The Aquarius keyboard is a 48-key rubber chiclet, 6 rows x 8 columns matrix
scanned via IN A,(C) reads of the $FF port block (the Z80 high address byte
B selects the column) [C, design-spec §2 / ROM disassembly KEYCHK2].

Scan protocol (from the ROM disassembly, verified against the S1 ROM):

    * IN A,(C) returns the RAW row bits: a pressed key pulls its row bit
      LOW (0).  The ROM complements the value itself (KEYCHK2: `in a,(c);
      cpl; and $3f`), so the port read must NOT pre-complement.
    * B = $00 scans all columns at once; B with one bit cleared selects one
      column (B=$7F is column 8, $BF column 7, ..., $FE column 1).
    * KROWCNT/KCOLCNT compute scan code = rom_column*6 + row_bit + 1, where
      rom_column counts from B=$FE (column 1) to B=$7F (column 8).  The
      natural lookup table at ROM $1f38 maps scan codes 1..46 to ASCII;
      scan codes 47/48 (column 8, row bits 4/5) are SHIFT and CTRL, which
      KDECODE tests directly (bit 4 / bit 5 of the raw column-8 read).
    * Internal key index = col*6 + row with internal col 0..7 mapping to
      the B-mask high bit first, so internal col c corresponds to ROM
      column 8-c (internal col 0 = B=$7F = ROM column 8).
    * A key is only decoded after 4 successive scans (ROM debounce; SCANCNT
      caps at $46), so a key must be HELD for the ROM to see it.

Stage 2 adds the host layer: the keymap below is the real matrix layout
taken from the ROM's own natural/shift lookup tables (scan code -> ASCII),
inverted to host character -> (needs_shift, internal index) and validated
by typing through the ROM into the emulated screen.
"""
from typing import Optional


KEY_COLS = 8
KEY_ROWS = 6
KEY_COUNT = KEY_COLS * KEY_ROWS          # 48 matrix keys


# ROM natural lookup table (ROM $1f38, scan codes 1..46 -> ASCII), from the
# ROM disassembly; index = scan code = rom_col*6 + row_bit + 1.
ROM_NATURAL_TABLE = (
    None,
    "=", "\x08", ":", "\r", ";", ".",          # ROM column 0 (B=$FE)
    "-", "/", "0", "p", "l", ",",               # ROM column 1 (B=$FD)
    "9", "o", "k", "m", "n", "j",               # ROM column 2 (B=$FB)
    "8", "i", "7", "u", "h", "b",               # ROM column 3 (B=$F7)
    "6", "y", "g", "v", "c", "f",               # ROM column 4 (B=$EF)
    "5", "t", "4", "r", "d", "x",               # ROM column 5 (B=$DF)
    "3", "e", "s", "z", " ", "a",               # ROM column 6 (B=$BF)
    "2", "w", "1", "q", None, None,             # ROM column 7 (B=$7F) + SHIFT/CTRL
)

# ROM shift lookup table (ROM $1f66, positions 1..46; misalignments in an
# earlier transcription fixed against the defb string lengths: 29 + 9 + 1 + 3).
# None = not typeable (SHIFT/CTRL keys).  shift+space stays a space.
ROM_SHIFT_TABLE = (
    None,
    "+", "\\", "*", "\r", "@", ">",           # ROM column 0 (B=$FE)
    "_", "^", "?", "P", "L", "<",               # ROM column 1 (B=$FD)
    ")", "O", "K", "M", "N", "J",               # ROM column 2 (B=$FB)
    "(", "I", "'", "U", "H", "B",               # ROM column 3 (B=$F7)
    "&", "Y", "G", "V", "C", "F",               # ROM column 4 (B=$EF)
    "%", "T", "$", "R", "D", "X",               # ROM column 5 (B=$DF)
    "#", "E", "S", "Z", " ", "A",               # ROM column 6 (B=$BF)
    '"', "W", "!", "Q", None, None,             # ROM column 7 (B=$7F)
)

# Internal key layout: index = col*6 + row (internal col 0..7 = ROM column 8..1).
# SHIFT = internal col 0, row 4 (ROM column 8, row bit 4); CTRL = row 5.
SHIFT_KEY = 0 * KEY_ROWS + 4
CTRL_KEY = 0 * KEY_ROWS + 5


class KeyboardMatrix:
    """8x6 key matrix with raw ROM-scan protocol values."""

    def __init__(self) -> None:
        self.keys = [False] * KEY_COUNT            # internal indices 0..47
        self.last_scan = 0

    # ---- Host interface ------------------------------------------------------
    def key_down(self, idx: int) -> None:
        if 0 <= idx < KEY_COUNT:
            self.keys[idx] = True

    def key_up(self, idx: int) -> None:
        if 0 <= idx < KEY_COUNT:
            self.keys[idx] = False

    def key_clear(self) -> None:
        self.keys = [False] * KEY_COUNT

    def set_shift(self, down: bool) -> None:
        """SHIFT is a physical key (ROM column 8, row bit 4)."""
        self.keys[SHIFT_KEY] = down

    def set_control(self, down: bool) -> None:
        """CTRL is a physical key (ROM column 8, row bit 5)."""
        self.keys[CTRL_KEY] = down

    # ---- ROM scan protocol ---------------------------------------------------
    def scan_value(self, col_mask: int) -> int:
        """RAW value the ROM sees from IN A,(C) for the given column mask.

        A pressed key pulls its row bit LOW (0); the ROM complements the
        value itself (KEYCHK2 does `in a,(c); cpl`).  Bits 6-7 are undriven
        (1).  A mask of 0x00 scans all columns at once; otherwise the
        cleared bit selects the column (bit 7 clear = ROM column 8 =
        internal col 0).
        """
        col_mask &= 0xFF
        cols = range(KEY_COLS) if col_mask == 0x00 else [
            i for i in range(KEY_COLS) if not ((col_mask >> (KEY_COLS - 1 - i)) & 1)
        ]
        rowbits = 0
        for c in cols:
            for r in range(KEY_ROWS):
                if self.keys[c * KEY_ROWS + r]:
                    rowbits |= 1 << r
        return (0xFF ^ (rowbits & 0x3F)) | 0xC0

    def held(self) -> list:
        """Internal indices currently held."""
        return [i for i, k in enumerate(self.keys) if k]

    def press(self, ch: str) -> None:
        """Host character -> matrix press (SHIFT held down with the key)."""
        m = host_key_to_scans(ch)
        if m is None:
            return
        needs_shift, idx = m
        if needs_shift:
            self.set_shift(True)
        self.key_down(idx)

    def release(self, ch: str) -> None:
        """Release the key for a host character (and SHIFT if it was used)."""
        m = host_key_to_scans(ch)
        if m is None:
            return
        needs_shift, idx = m
        self.key_up(idx)
        if needs_shift:
            self.set_shift(False)


_HOST_KEYMAP: dict = {}


def _build_host_map() -> None:
    """Invert the ROM tables: host character -> (needs_shift, internal index)."""
    for scan_code in range(1, 47):
        row_bit = (scan_code - 1) % KEY_ROWS
        rom_col = (scan_code - 1) // KEY_ROWS
        col = KEY_COLS - 1 - rom_col          # ROM column 1 (B=$FE) = internal 7
        idx = col * KEY_ROWS + row_bit
        natural = ROM_NATURAL_TABLE[scan_code]
        shifted = ROM_SHIFT_TABLE[scan_code]
        if natural is not None:
            _HOST_KEYMAP.setdefault(natural, (False, idx))
        if shifted is not None and shifted != natural:
            _HOST_KEYMAP.setdefault(shifted, (True, idx))


_build_host_map()


def host_key_to_scans(ch: str) -> Optional[tuple]:
    """Map one host character to (needs_shift, internal index), or None."""
    return _HOST_KEYMAP.get(ch)


__all__ = ["KeyboardMatrix", "KEY_COLS", "KEY_ROWS", "KEY_COUNT",
           "ROM_NATURAL_TABLE", "ROM_SHIFT_TABLE", "SHIFT_KEY", "CTRL_KEY",
           "host_key_to_scans"]
