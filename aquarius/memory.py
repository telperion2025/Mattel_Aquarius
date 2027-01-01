# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Mattel Aquarius memory controller (Stage 1).

Implements the Stage 1 memory map per docs/aquarius/design-spec.md §2 and
docs/aquarius/handoff-flint.md Stage 1:

    $0000-$1FFF  8 KB Microsoft BASIC (subset), S1 variant (default) / S2
                 (`aq_s2.u2`) via the `rom_variant` switch     [C]
    $2000-$27FF  2 KB character generator ROM (charset)          [C]
    $3000-$3FFF  4 KB RAM bank (screen + colour + system + user)
                 screen $3000 (40x24 char matrix), colour $3400
                 (per-cell colour byte), system $3800, user $3900+   [C]
    $4000-$BFFF  16/32 KB expansion RAM (16 KB packs)           [C]
    $C000-$FFFF  16 KB cartridge slot (software-locked); the
                 48 KB expansion option's third pack lives here
                 when no cart is mounted                        [C]

Bus interface: the shared Z80 core drives everything through four methods,
so no Z80 knowledge lives here.  Personality lives here and nowhere else.
"""

from typing import Optional

from aquarius import ports as _ports

ROM_BASIC_SIZE = 0x2000        # 8 KB Microsoft BASIC (subset)          [C]
CHARGEN_SIZE = 0x800           # 2 KB character generator ROM          [C]
CHARGEN_BASE = 0x2000
ROM_END = 0x2FFF               # end of the BASIC+charset ROM region   [C]
RAM_BASE = 0x3000              # 4 KB stock RAM base                  [C]
RAM_SIZE = 0x1000              # 4 KB stock RAM (screen+colour+sys+usr)
SCREEN_RAM = 0x3000            # character matrix, 40x24 = 960 bytes  [C]
COLOUR_RAM = 0x3400            # per-cell colour byte                 [C]
SYSTEM_RAM = 0x3800            # BASIC/system variables, 256 B       [C]
USER_RAM = 0x3900              # user RAM upward                      [C]
CART_BASE = 0xC000             # 16 KB cartridge slot                 [C]
EXP_BASE = 0x4000              # Mini Expander RAM packs             [C]
LANG_BASE = 0xA000             # [C 2026-11-29] Stage 10: language
                               # bank (second cartridge window) for the
                               # synthetic product's BASIC half
LANG_SIZE = 0x4000             # 16 KB  [C 2026-12-12] (12 KB from
                               # 10C-4e2): the 24 KB product puts a 16 KB
                               # language bank at $A000-$DFFF; the lang
                               # check runs before the cartridge check, so
                               # a mounted language ROM takes precedence
                               # over the cart slot for $C000-$DFFF

TEXT_COLS = 40                 # 40x24 text                              [C]
TEXT_ROWS = 24
TEXT_BYTES = TEXT_COLS * TEXT_ROWS   # 960 bytes of character matrix

_OPEN_BUS = 0xFF
_PACK_SIZE = 0x4000            # one 16 KB expansion pack            [C]


class AquariusBus:
    """Bus/memory controller for the Mattel Aquarius.

    `rom_basic` is the user-supplied 8 KB BASIC ROM image; `chargen` the
    2 KB character generator ROM.  `ram_pack_kb` is the total expansion RAM
    (0 = stock 4 KB only, 16/32/48 = one 16 KB pack per 16 KB, mapped at
    $4000 upward; the 48 KB option's third pack sits in the cartridge
    window $C000-$FFFF when no cartridge is mounted).  The cartridge slot
    holds a user-supplied 16 KB game ROM (`cart`), if any; a mounted
    cartridge takes precedence over that third pack.
    """

    def __init__(self, rom_basic: bytes = None, chargen: bytes = None,
                 ram_pack_kb: int = 0, cart: Optional[bytes] = None,
                 mini_expander: bool = False,
                 no_rom: bool = False,
                 lang_rom: Optional[bytes] = None) -> None:
        # [C] 2026-11-29 (Stage 8): no_rom=True builds the documented
        # "no ROM" shell machine (design-spec §8 TBD #4): ROM and
        # chargen images absent, ROM region reads the floating bus
        # convention 0xFF, chargen glyphs read blank.  With no ROM the
        # CPU executes 0xFF (RST $38) whose fetch is again 0xFF, so
        # the machine runs with pc pinned at $38 -- deterministic, and
        # the closest honest model of real hardware without a ROM.
        if no_rom:
            rom_basic = b"\xff" * ROM_BASIC_SIZE
            chargen = bytes(CHARGEN_SIZE)
        if rom_basic is None or chargen is None:
            raise ValueError("ROM/chargen images required (or no_rom=True)")
        if len(rom_basic) != ROM_BASIC_SIZE:
            raise ValueError(
                f"ROM image must be exactly {ROM_BASIC_SIZE} bytes, got {len(rom_basic)}")
        if len(chargen) != CHARGEN_SIZE:
            raise ValueError(
                f"charset image must be exactly {CHARGEN_SIZE} bytes, got {len(chargen)}")
        if ram_pack_kb not in (0, 16, 32, 48):
            raise ValueError("ram_pack_kb must be one of 0, 16, 32, 48")
        self.rom_basic = bytes(rom_basic)
        self.chargen = bytes(chargen)
        # [C 2026-11-29] Stage 10: optional 8 KB language bank at
        # $A000-$BFFF (the machine's second cartridge window).  Holds the
        # BASIC half of the 16 KB synthetic product; read-only like any ROM.
        if lang_rom is not None and len(lang_rom) != LANG_SIZE:
            raise ValueError(
                f"language ROM image must be exactly {LANG_SIZE} bytes, "
                f"got {len(lang_rom)}")
        self.lang_rom = bytes(lang_rom) if lang_rom is not None else None
        self.ram_pack_kb = ram_pack_kb
        self.ram = bytearray(RAM_SIZE)          # $3000-$3FFF, 4 KB stock
        # Expansion RAM is modelled as 16 KB packs, matching the real 16K
        # and 32K RAM cartridges: pack 0 (and 1) live in the $4000-$BFFF
        # window, and a third pack (the 48 KB option) occupies the
        # cartridge window $C000-$FFFF when no cartridge is mounted.
        self._packs = [bytearray(_PACK_SIZE)
                       for _ in range(ram_pack_kb // 16)]
        self.cart = bytes(cart) if cart is not None else None
        # Mini Expander PSG: a from-scratch AY-3-8910 at $F7/$F6
        # (see aquarius/ay38910.py; grounded in the vdsteenoven PSG
        # article + MAME mini.cpp).  Absent on a bare Aquarius.
        if mini_expander:
            from aquarius.ay38910 import AY38910
            self.ay = AY38910()
        else:
            self.ay = None
        self.vsync_level = 0                    # vertical sync (port $FD, bit 0)
        self.printer_cts = 1                    # clear-to-send (port $FE, read)
        # ---- Audio / tape / printer sinks --------------------------------
        self.tape_level = 0                     # cassette/EAR level (port $FC)
        self.speaker_level = 0                 # 1-bit speaker out
        self.speaker_sink = None               # callable(bus) -> None
        self.cassette_sink = None              # callable(bus, level) -> None
        self.printer_sink = None               # callable(bus, value) -> None
        self.audio_sink = None                 # callable(bus, port, value) -> None
        # ---- Software lock ($FF write-only XOR pattern) -------------------
        self.software_lock = 0x00
        # ---- Tape input (EAR) playback queue --------------------------------
        self.tstates = 0                       # machine clock, for recorders
        self._tape_in: list = []               # [(duration_T, level), ...]
        self._tape_in_i = 0
        self._tape_in_left = 0
        self._tape_armed = False               # start playing at first $FC read
        self.ear_level = 0                     # cassette input polarity
        # ---- Keyboard (delegated to aquarius.keyboard) -------------------
        from aquarius.keyboard import KeyboardMatrix
        self.keyboard = KeyboardMatrix()

    # ---- Tape input ---------------------------------------------------------
    def set_tape_input(self, pulses) -> None:
        """Queue (duration_T, level) pulses as the tape-input (EAR) signal.

        Playback does not start immediately: it is armed by the first read
        of port $FC (see aquarius/ports.py), which is the moment the ROM's
        tape routines actually begin sampling -- nothing else reads $FC.
        """
        self._tape_in = [(int(d), int(lv) & 1) for d, lv in pulses]
        self._tape_in_i = 0
        self._tape_in_left = 0
        self._tape_armed = False
        self.ear_level = 0
        self.tape_level = 0
        if self._tape_in:
            self._tape_in_left = self._tape_in[0][0]

    def arm_tape(self) -> None:
        """Start tape playback (called on the first $FC read)."""
        if not self._tape_armed:
            self._tape_armed = True
            if self._tape_in:
                self.ear_level = self._tape_in[0][1]
                self.tape_level = self.ear_level

    def tick(self, dt: int) -> None:
        """Advance tape-input playback by ``dt`` T-states."""
        if not self._tape_armed:
            return
        pulses = self._tape_in
        while True:
            if self._tape_in_i >= len(pulses):
                # Past the end of the tape the input is silence (level 0,
                # which the inverting input stage reads as 1 [S 2026-12-12],
                # as MAME reads an idle cassette).  Holding the last written
                # level instead would leave the input low forever and a
                # reader timing the final low half would never return.
                self.ear_level = 0
                break
            if self._tape_in_left == 0:
                d, lv = pulses[self._tape_in_i]
                if d <= 0:
                    self._tape_in_i += 1
                    continue
                self._tape_in_left = d
                self.ear_level = lv
            if dt <= 0:
                break
            take = min(dt, self._tape_in_left)
            self._tape_in_left -= take
            dt -= take
            if self._tape_in_left == 0:
                self._tape_in_i += 1
        self.tape_level = self.ear_level

    # ---- Memory ----------------------------------------------------------
    def read(self, addr: int) -> int:
        addr &= 0xFFFF
        if 0x0000 <= addr < 0x2000:                       # BASIC ROM
            return self.rom_basic[addr]
        if 0x2000 <= addr < CHARGEN_BASE + CHARGEN_SIZE:  # character generator
            return self.chargen[addr - CHARGEN_BASE]
        if RAM_BASE <= addr < RAM_BASE + RAM_SIZE:       # stock RAM
            return self.ram[addr - RAM_BASE]
        # [C 2026-11-29] Stage 10: language bank (16 KB synth product's
        # BASIC half) in the second cartridge window, $A000-$BFFF; must be
        # tested before the $4000-$BFFF expansion window (it sits inside
        # that range).  It only overrides anything when a language ROM is
        # actually mounted; without one the window keeps its stock
        # behaviour (open bus / expansion RAM), so the 32/48 KB pack
        # mappings are unchanged.  The $C000 cartridge slot is unaffected.
        if (self.lang_rom is not None
                and LANG_BASE <= addr < LANG_BASE + LANG_SIZE):
            return self.lang_rom[addr - LANG_BASE]
        if EXP_BASE <= addr < CART_BASE:                 # expansion RAM
            return self._exp_read(addr)
        if CART_BASE <= addr < 0x10000:                  # cartridge slot
            # A mounted cartridge takes precedence; without one, a 48 KB
            # RAM configuration can use its third 16 KB pack here.
            if self.cart is not None:
                return self._cart_read(addr)
            return self._exp_read(addr)
        return _OPEN_BUS                                      # unmapped: open bus

    def write(self, addr: int, value: int) -> None:
        addr &= 0xFFFF
        value &= 0xFF
        if 0x0000 <= addr < 0x2000:                       # BASIC ROM: read-only
            return
        if 0x2000 <= addr < CHARGEN_BASE + CHARGEN_SIZE:  # chargen: read-only
            return
        if RAM_BASE <= addr < RAM_BASE + RAM_SIZE:       # stock RAM
            self.ram[addr - RAM_BASE] = value
            return
        # [C 2026-11-29] Stage 10: language ROM is read-only, but only
        # when one is mounted; without it writes fall through to the
        # stock expansion-window behaviour
        if (self.lang_rom is not None
                and LANG_BASE <= addr < LANG_BASE + LANG_SIZE):
            return
        if EXP_BASE <= addr < CART_BASE:                 # expansion RAM
            self._exp_write(addr, value)
            return
        if CART_BASE <= addr < 0x10000:                  # cartridge slot
            if self.cart is not None:
                self._cart_write(addr, value)
            else:
                self._exp_write(addr, value)
            return
        # unmapped / open-bus gaps: writes discarded

    # ---- Expansion RAM (16 KB packs at $4000+, third pack at $C000) ------
    def _exp_read(self, addr: int) -> int:
        off = addr - EXP_BASE
        idx = off // _PACK_SIZE
        if off < 0 or idx >= len(self._packs):
            return _OPEN_BUS
        return self._packs[idx][off % _PACK_SIZE]

    def _exp_write(self, addr: int, value: int) -> None:
        off = addr - EXP_BASE
        idx = off // _PACK_SIZE
        if off < 0 or idx >= len(self._packs):
            return
        self._packs[idx][off % _PACK_SIZE] = value

    def expansion_state(self) -> list:
        """Expansion RAM packs as raw bytes, for snapshots."""
        return [bytes(p) for p in self._packs]

    def restore_expansion(self, packs) -> None:
        """Restore pack contents; the count must match the configured size."""
        if len(packs) != len(self._packs):
            raise ValueError(
                f"expansion snapshot has {len(packs)} packs, machine has "
                f"{len(self._packs)} (ram_pack_kb={self.ram_pack_kb})")
        for dst, src in zip(self._packs, packs):
            if len(src) != _PACK_SIZE:
                raise ValueError(
                    f"expansion pack size {len(src)} != {_PACK_SIZE}")
            dst[:] = src

    def tape_state(self) -> dict:
        """Tape-input playback state for snapshots."""
        return {
            "pulses": self._tape_in,
            "index": self._tape_in_i,
            "left": self._tape_in_left,
            "armed": self._tape_armed,
            "ear": self.ear_level,
            "level": self.tape_level,
        }

    def restore_tape_state(self, state: dict) -> None:
        self._tape_in = [(int(d), int(lv) & 1)
                         for d, lv in state.get("pulses", [])]
        self._tape_in_i = int(state.get("index", 0))
        self._tape_in_left = int(state.get("left", 0))
        self._tape_armed = bool(state.get("armed", False))
        self.ear_level = int(state.get("ear", 0)) & 1
        self.tape_level = int(state.get("level", 0)) & 1

    # ---- Cartridge bus path (software lock) ----------------------------
    def _cart_read(self, addr: int) -> int:
        if self.cart is None:
            return _OPEN_BUS
        off = addr - CART_BASE
        if not (0 <= off < len(self.cart)):
            return _OPEN_BUS
        data = self.cart[off]
        if self.software_lock:
            data ^= self.software_lock       # XOR pattern on the external bus
        return data

    def _cart_write(self, addr: int, value: int) -> None:
        # Cartridges are ROM: writes to the slot are ignored (fixed
        # 2026-11-29 -- the old code mutated the cart image on every write,
        # so a stray POKE to $C000+ silently corrupted the cartridge).
        return

    # ---- Convenience views ------------------------------------------------
    def screen_text(self) -> bytes:
        """The 40x24 character matrix (960 bytes) at $3000."""
        return bytes(self.ram[0:TEXT_BYTES])

    def colour_ram(self) -> bytes:
        """The per-cell colour byte matrix at $3400 (1024 bytes)."""
        return bytes(self.ram[0x400:0x400 + 1024])

    def user_ram(self) -> bytearray:
        """The user area at $3900 upward (system variables end at $38FF)."""
        return bytearray(self.ram[0x900:0x900 + 0x100])

    def glyph(self, charcode: int) -> bytes:
        """8 glyph rows of character `charcode` (full 8-bit) from the chargen.

        [C] 2026-11-29: the chargen ROM is 2048 bytes = 256 glyphs; codes
        $80-$FF are the 80x72 block-graphics set (2x1 sub-blocks per
        cell: each glyph byte pattern is $00/$FF/$F0/$0F), not inverse
        video.  The old 7-bit mask returned glyph $00 for block codes.
        Verified against the real dump: glyph $80 = bottom-half block,
        $FE = right-half block, etc.
        """
        idx = (charcode & 0xFF) * 8
        return bytes(self.chargen[idx:idx + 8])

    # ---- Z80 Bus interface -----------------------------------------------
    def port_in(self, port: int) -> int:
        return _ports.decode_port_in(self, port)

    def port_out(self, port: int, value: int) -> None:
        return _ports.decode_port_out(self, port, value)


__all__ = [
    "AquariusBus", "ROM_BASIC_SIZE", "CHARGEN_SIZE", "CHARGEN_BASE", "ROM_END",
    "RAM_BASE", "RAM_SIZE", "SCREEN_RAM", "COLOUR_RAM", "SYSTEM_RAM", "USER_RAM",
    "CART_BASE", "EXP_BASE", "TEXT_COLS", "TEXT_ROWS", "TEXT_BYTES", "_OPEN_BUS",
]
