"""Mattel Aquarius keyboard: 8x6 scan matrix + host-key mapping (Stage 1/2).

The Aquarius keyboard is a 49-key rubber chiclet, 6 rows x 8 columns matrix
scanned via the Z80 high address bus (A15-A8) with IN A,(C) reads
($FF-block, column selected by the high byte of the port address) [C,
design-spec §2 / disassembly KEYCHK2].

The scan protocol (from the ROM disassembly):

    * IN A,(C) with BC=$00FF scans all columns at once: complemented row
      mask ($3F) in A, zero => no keys.
    * Single-column scans: B = $7F selects column 8, $BF column 7, etc. --
      the cleared bit position indexes the column; complemented row mask in
      A, zero => no keys in that column.
    * KEYDOWN -> KROWCNT computes scan code = column*6 + row; the key must be
      held >= 4 scans (debounce, SCANCNT caps at $46).
    * Shift / Control are observed at row bits 4 / 5 of the complemented
      column mask (KDECODE); the plain / shift / control lookup tables then
      resolve to ASCII.

Stage 1 implements the scan *acceptance* layer (scan values); the ROM's own
debounce/keyword-decode chain stays in the ROM.
"""
from typing import Optional


KEY_COLS = 8
KEY_ROWS = 6
KEY_COUNT = KEY_COLS * KEY_ROWS          # 48 matrix keys

# Host key -> matrix scan code (data keys: row = ASCII-ish position).
def _scan_code(col: int, row: int) -> int:
    return col * KEY_ROWS + row


class KeyboardMatrix:
    """8x6 key matrix with ROM-scan protocol values."""

    def __init__(self) -> None:
        self.keys = [False] * KEY_COUNT            # scan codes 0..47
        self.shift_down = False
        self.control_down = False
        self.last_scan = 0

    # ---- Host interface ------------------------------------------------------
    def key_down(self, scan_code: int) -> None:
        if 0 <= scan_code < KEY_COUNT:
            self.keys[scan_code] = True

    def key_up(self, scan_code: int) -> None:
        if 0 <= scan_code < KEY_COUNT:
            self.keys[scan_code] = False

    def key_clear(self) -> None:
        self.keys = [False] * KEY_COUNT
        self.shift_down = False
        self.control_down = False

    def set_shift(self, down: bool) -> None:
        self.shift_down = down

    def set_control(self, down: bool) -> None:
        self.control_down = down

    # ---- ROM scan protocol ---------------------------------------------------
    def scan_value(self, col_mask: int) -> int:
        """Value the ROM sees from IN A,(C) for the given column mask.

        Returns the complemented row mask (key down = 1), optionally with the
        Shift (bit 4) / Control (bit 5) rows asserted, per KDECODE.  A clear
        mask (0x00) scans all columns; a mask with cleared bits selects columns.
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
        value = rowbits & 0x3F
        if self.shift_down:
            value |= 1 << 4
        if self.control_down:
            value |= 1 << 5
        return value & 0x3F

    def held(self) -> list:
        """Scan codes currently held (data keys only)."""
        return [i for i, k in enumerate(self.keys) if k]

    def press(self, ch: str) -> None:
        """Host character -> scan press (shift + key). Stage 2 host layer."""
        m = host_key_to_scans(ch)
        if m is None:
            return
        shift, code = m
        self.set_shift(shift)
        self.key_down(code)

    def release(self, ch: str) -> None:
        m = host_key_to_scans(ch)
        if m is None:
            return
        shift, code = m
        self.set_shift(shift)
        self.key_up(code)


# Host-key -> scan translation (Stage 2 acceptance: type a BASIC line and see
# it echoed).  Simple layout: matrix scan code = col*6 + row; the host map
# assigns readable characters to scan codes.
HOST_KEYMAP: dict = {}


def _build_host_map() -> None:
    for i, ch in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ"):
        HOST_KEYMAP[ch] = (True, i)          # uppercase -> shift + letter
    for i, ch in enumerate("0123456789"):
        HOST_KEYMAP[ch] = (False, 26 + i)
    HOST_KEYMAP[" "] = (False, 36)
    HOST_KEYMAP["\r"] = (False, 37)


_build_host_map()


def host_key_to_scans(ch: str) -> Optional[tuple]:
    """Map one host character to (shift, scan_code), or None if unmapped."""
    return HOST_KEYMAP.get(ch)


__all__ = ["KeyboardMatrix", "KEY_COLS", "KEY_ROWS", "KEY_COUNT", "HOST_KEYMAP",
           "host_key_to_scans"]
