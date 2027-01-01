# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Aquarius .CAQ tape-image container.

[C] 2026-11-29: format pinned empirically against a real preserved dump
(TOSEC "Millypede (1983)(Add On Electronics)"), which is exactly the
byte stream the ROM's own CSAVE writes (Stage 3 codec, verified):

    [ 12 x $FF + $00 ]  sync before the name (SAVESYNC)
    [ 6-byte name ]      padded with $00 (NAME_LEN)
    [ 12 x $FF + $00 ]  sync before the data
    [ data bytes ]       ends at END_ZEROS consecutive $00
    [ trailing $00s ]

i.e. the CAQ is the logical tape stream WITHOUT the $00 gap leader and
the 1-second recording pause that the waveform carries.  The payload
is the tokenized BASIC / binary block the ROM's ST_CLOAD loop reads
(pointer/line-number chain, terminated by the run of $00s).

This module converts between CAQ bytes and the cassette codec's
pulse-level API (`file_block` / `parse_file_block`), so a CAQ loads
through the machine exactly like a physical tape: the ROM's own
CLOAD does the reading.
"""

from .cassette import END_ZEROS, NAME_LEN, SYNC_FF, file_block

CAQ_SYNC = bytes([0xFF] * SYNC_FF) + b"\x00"     # 12 x $FF + $00


def parse_caq(data: bytes):
    """(name, payload) from CAQ bytes; ValueError if the layout is wrong."""
    data = bytes(data)
    n = len(CAQ_SYNC)
    if len(data) < 2 * n + NAME_LEN or data[:n] != CAQ_SYNC:
        raise ValueError("not a CAQ image: missing first sync block")
    off = n
    name = bytes(data[off:off + NAME_LEN])
    off += NAME_LEN
    if data[off:off + n] != CAQ_SYNC:
        raise ValueError("not a CAQ image: missing sync after name")
    off += n
    payload = bytes(data[off:])
    # the data block ends at END_ZEROS consecutive $00 (ROM load loop)
    run = 0
    cut = len(payload)
    for i, b in enumerate(payload):
        run = run + 1 if b == 0 else 0
        if run >= END_ZEROS:
            cut = i + 1 - END_ZEROS        # exclusive of the terminator run
            break
    return name.rstrip(b"\x00"), payload[:cut]


def build_caq(name: bytes, payload: bytes) -> bytes:
    """CAQ bytes from a program name and its data block."""
    name = bytes(name)[:NAME_LEN]
    name = name + b"\x00" * (NAME_LEN - len(name))
    payload = bytes(payload)
    tail = b"\x00" * END_ZEROS if not payload.endswith(b"\x00" * END_ZEROS) \
        else b""
    return CAQ_SYNC + name + CAQ_SYNC + payload + tail


def caq_pulses(caq: bytes, gap: bool = False):
    """Waveform to feed the virtual deck for a CAQ (full leader etc.).

    The CAQ carries name + payload; the physical tape adds the $00 gap
    and pause before it, which `file_block` synthesises.
    """
    name, payload = parse_caq(caq)
    return file_block(name, payload, gap=gap)


def caq_from_recording(pulses) -> bytes:
    """CAQ bytes from a CSAVE waveform the deck recorded."""
    from .cassette import parse_file_block
    name, payload = parse_file_block(pulses)
    return build_caq(name, payload)


__all__ = [
    "parse_caq", "build_caq", "caq_pulses", "caq_from_recording",
    "CAQ_SYNC", "NAME_LEN", "END_ZEROS",
]
