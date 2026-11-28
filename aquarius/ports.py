"""I/O port decode for the Mattel Aquarius (Stage 1).

Port map (docs/aquarius/design-spec.md §2, I/O port map [C]):

    0xFC  cassette / speaker output (bit D0)   -- write = tone out, read = EAR
    0xFD  CP/M memory mapper (D0, write)        -- read = vertical sync (D0)
    0xFE  serial printer output (D0)           -- write = print, read = CTS
    0xFF  software lock XOR pattern (D0-D7, write-only)
    0xFF  keyboard row data (D0-D5, read)      -- IN A,(C) scan matrix
    $F0-$F7  Mini Expander: AY-3-8910 + 2 joysticks  [S]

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
AY_REG_BASE = 0xF0

# Keyboard scan masks the ROM uses via IN A,(C): high byte = column mask,
# 0x00 scans all columns at once, 0xFF^ (1<<n) scans column n.  [C, ROM
# disassembly KEYCHK2]
KEYBOARD_COLUMN_MASKS = (0x00, 0x7F, 0xBF, 0xDF, 0xEF, 0xF7, 0xFB, 0xFD, 0xFE)


def is_keyboard_port(port: int) -> bool:
    return (port & 0xFF) == KEYBOARD_PORT and (port >> 8) in KEYBOARD_COLUMN_MASKS


def decode_port_in(bus, port: int) -> int:
    """IN A,(C) decode -> value in A."""
    port &= 0xFFFF
    if is_keyboard_port(port):
        return bus.keyboard.scan_value((port >> 8) & 0xFF)
    if port == CASSETTE_OUT_PORT:
        # Read = cassette input (EAR); the speaker shares the port for OUT.
        return bus.tape_level & 1
    if port == VSYNC_PORT:
        # Read = vertical sync (D0).
        return bus.vsync_level & 1
    if port == PRINTER_PORT:
        # Read = clear-to-send (D0).
        return getattr(bus, "printer_cts", 0xFF) & 1
    if (port & 0xF0) == MINI_EXPANDER_BASE and port > 0x00FF:
        # Mini Expander: AY-3-8910 register read / joystick read.
        return bus.ay.read_reg(port - MINI_EXPANDER_BASE) if bus.ay is not None else 0xFF
    return 0xFF                       # open bus


def decode_port_out(bus, port: int, value: int) -> None:
    """OUT (C),n decode."""
    port &= 0xFFFF
    value &= 0xFF
    if port == CASSETTE_OUT_PORT:
        # Cassette/speaker output (D0); fire the audio/cassette sinks.
        bus.speaker_level = value & 1
        if bus.cassette_sink is not None:
            bus.cassette_sink(bus, value & 1)
        if bus.audio_sink is not None:
            bus.audio_sink(bus, port, value)
        return
    if port == VSYNC_PORT:
        # CP/M memory mapper (D0, write); vsync is read-only here.
        return
    if port == PRINTER_PORT:
        bus.printer_sink = bus.printer_sink if bus.printer_sink is not None else (lambda b, v: None)
        if bus.printer_sink is not None:
            bus.printer_sink(bus, value)
        return
    if port == LOCK_OUT_PORT:
        # Software-lock XOR pattern (D0-D7, write-only).
        bus.software_lock = value
        return
    if (port & 0xF0) == MINI_EXPANDER_BASE and port > 0x00FF:
        if bus.ay is not None:
            bus.ay.write_reg(port - MINI_EXPANDER_BASE, value)
        return
    # no other port block is decoded


__all__ = [
    "CASSETTE_OUT_PORT", "VSYNC_PORT",
    "PRINTER_PORT", "KEYBOARD_PORT", "LOCK_OUT_PORT", "MINI_EXPANDER_BASE",
    "MINI_EXPANDER_SPAN", "AY_REG_BASE", "KEYBOARD_COLUMN_MASKS",
    "is_keyboard_port", "decode_port_in", "decode_port_out",
]
