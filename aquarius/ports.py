# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""I/O port decode for the Mattel Aquarius (Stage 1).

Port map (docs/aquarius/design-spec.md §2, I/O port map [C]):

    0xFC  cassette / speaker output (bit D0)   -- write = tone out, read = EAR
    0xFD  CP/M memory mapper (D0, write)        -- read = vertical sync (D0)
    0xFE  serial printer output (D0)           -- write = print, read = CTS
    0xFF  software lock XOR pattern (D0-D7, write-only)
    0xFF  keyboard row data (D0-D5, read)      -- IN A,(C) scan matrix
    $F7   AY-3-8910 register select (write-only)
    $F6   AY-3-8910 register data (read/write; regs 14/15 = hand
          controllers)                                [C, vdsteenoven + MAME]

(Corrected 2026-11-29: an earlier draft of the hand-off brief wrongly described
a TMS9928A on I/O ports $00-$07. The real Aquarius has no such VDP: video RAM
is memory-mapped at $3000/$3400 and no port block $00-$07 exists. The
fictitious VDP port decode was removed.)

The Z80 core issues I/O through `bus.port_in` / `bus.port_out`; the decode
policy lives here and nowhere else.
"""

from typing import Optional

# Storage / cassette / printer / keyboard / lock ports ------------------------
CASSETTE_OUT_PORT = 0xFC
VSYNC_PORT = 0xFD
PRINTER_PORT = 0xFE
KEYBOARD_PORT = 0xFF
LOCK_OUT_PORT = 0xFF
MINI_EXPANDER_BASE = 0xF0
MINI_EXPANDER_SPAN = 8          # $F0-$F7
# [C] 2026-11-29: the AY-3-8910 sits at $F7 (register select, write-only)
# and $F6 (register data, read/write) -- vdsteenoven PSG programming page
# and MAME aquarius mini.cpp agree.  The earlier "register index = port -
# $F0" decode was an invention of the Stage 3 stub and never matched a
# single cart access.
AY_SELECT_PORT = 0xF7
AY_DATA_PORT = 0xF6

# Keyboard scan masks the ROM uses via IN A,(C): high byte = column mask,
# 0x00 scans all columns at once, 0xFF^ (1<<n) scans column n.  [C, ROM
# disassembly KEYCHK2]
KEYBOARD_COLUMN_MASKS = (0x00, 0x7F, 0xBF, 0xDF, 0xEF, 0xF7, 0xFB, 0xFD, 0xFE)


def is_keyboard_port(port: int) -> bool:
    return (port & 0xFF) == KEYBOARD_PORT and (port >> 8) in KEYBOARD_COLUMN_MASKS


# Cassette input polarity [S 2026-12-12].  The input stage inverts: a bit
# cell written as OUT levels 0,1,0,1 reads back on port $FC as 1,0,1,0.
# Evidence: the ROM reader (CALCLAG $1b62) times rising edge to rising
# edge, i.e. one high half plus the following low half.  On an inverted
# input every such pair lies inside one bit cell, whatever the phase the
# reader enters at, which is what makes the post-"Found:" re-entry safe
# (ST_CLOAD prints the name between the name bytes and the second sync,
# so the reader re-enters at an arbitrary point).  On a non-inverted input
# half of the entry points measure a pair that straddles two cells, and
# CLOAD with a 5-6 character name wedged reading $7F forever.  MAME's CAQ
# synthesis agrees: each tone period is a sine that starts positive, i.e.
# reads 1 then 0 at the port.
TAPE_INPUT_INVERTED = True


def tape_input_bit(level: int) -> int:
    """Port $FC bit 0 for a tape signal level (as written: OUT bit 0)."""
    level &= 1
    return level ^ 1 if TAPE_INPUT_INVERTED else level


def decode_port_in(bus, port: int) -> int:
    """IN A,(C) decode -> value in A.

    The Aquarius decodes I/O on the low address byte (A0-A7) [C]: the tape
    routines use OUT/IN (C) with C=$FC while B holds working data, so the
    16-bit port number on the bus is $xxFC, not $00FC.
    """
    port &= 0xFFFF
    if is_keyboard_port(port):
        return bus.keyboard.scan_value((port >> 8) & 0xFF)
    p = port & 0xFF
    if p == CASSETTE_OUT_PORT:
        # Read = cassette input (EAR); the speaker shares the port for OUT.
        # The first tape read arms playback: this is the moment the ROM's
        # tape routines start sampling (nothing else reads $FC).
        bus.arm_tape()
        return tape_input_bit(bus.tape_level)
    if p == VSYNC_PORT:
        # Read = vertical sync (D0).
        return bus.vsync_level & 1
    if p == PRINTER_PORT:
        # Read = clear-to-send (D0).
        return getattr(bus, "printer_cts", 0xFF) & 1
    if p == AY_DATA_PORT:
        # Mini Expander: $F6 = AY-3-8910 register data (register 14/15
        # return the hand-controller ports when set to input).
        return bus.ay.data_r() if bus.ay is not None else 0xFF
    return 0xFF                       # open bus


def decode_port_out(bus, port: int, value: int) -> None:
    """OUT (C),n decode (low address byte only, as above)."""
    port &= 0xFFFF
    value &= 0xFF
    p = port & 0xFF
    if p == CASSETTE_OUT_PORT:
        # Cassette/speaker output (D0); fire the audio/cassette sinks.
        bus.speaker_level = value & 1
        if bus.cassette_sink is not None:
            bus.cassette_sink(bus, value & 1)
        if bus.audio_sink is not None:
            bus.audio_sink(bus, port, value)
        return
    if p == VSYNC_PORT:
        # CP/M memory mapper (D0, write); vsync is read-only here.
        return
    if p == PRINTER_PORT:
        bus.printer_sink = bus.printer_sink if bus.printer_sink is not None else (lambda b, v: None)
        if bus.printer_sink is not None:
            bus.printer_sink(bus, value)
        return
    if p == LOCK_OUT_PORT:
        # Software-lock XOR pattern (D0-D7, write-only).
        bus.software_lock = value
        return
    if p == AY_SELECT_PORT:
        # Mini Expander: $F7 = AY-3-8910 register select.  $F7 is
        # write-only; reading it is open bus.
        if bus.ay is not None:
            bus.ay.address_w(value)
        return
    if p == AY_DATA_PORT:
        # Mini Expander: $F6 = AY-3-8910 register data write.
        if bus.ay is not None:
            bus.ay.data_w(value)
        return
    # no other port block is decoded


__all__ = [
    "CASSETTE_OUT_PORT", "VSYNC_PORT",
    "PRINTER_PORT", "KEYBOARD_PORT", "LOCK_OUT_PORT", "MINI_EXPANDER_BASE",
    "MINI_EXPANDER_SPAN", "AY_SELECT_PORT", "AY_DATA_PORT", "KEYBOARD_COLUMN_MASKS",
    "is_keyboard_port", "decode_port_in", "decode_port_out",
    "TAPE_INPUT_INVERTED", "tape_input_bit",
]
