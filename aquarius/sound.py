"""Host speaker audio for the Mattel Aquarius (Stage 3/4).

Base machine: single 1-bit output shared with cassette (port $FC)
[aquarius/ports.py CASSETTE_OUT_PORT] — modelled like the Ace: port-direction
clicks into a mixed audio stream, silent no-op fallback when no audio device.

Mini Expander: full AY-3-8910 emulation via `bus.ay` (aquarius/ay38910.py)
with 3 square voices, noise, envelope, 2 joystick ports on ports $F0-$F7
[aquarius/ports.py MINI_EXPANDER_BASE].

Stage 4 acceptance: 1-bit click tests; AY-3-8910 register acceptance; joysticks.
"""

import struct
from typing import Callable, List, Tuple

CLOCK_HZ = 3_500_000             # Z80A clock, NTSC machine [C, corrected
                                 # 2026-11-29 from an earlier 4 MHz assumption
                                 # -- see aquarius/machine.py CLOCK_HZ]
RATE = 44_100                     # host playback rate
AMPLITUDE = 16_000                # 16-bit half-swing
CHUNK_SAMPLES = 2_048
QUEUE_TARGET = 4


class SpeakerTap:
    """bus.speaker_sink that records (tstates, level) edges."""

    def __init__(self, get_t: Callable[[], int]) -> None:
        self.events: List[Tuple[int, int]] = []
        self._get_t = get_t

    def __call__(self, bus) -> None:
        self.events.append((self._get_t(), bus.speaker_level))

    def drain(self) -> List[Tuple[int, int]]:
        ev, self.events = self.events, []
        return ev


def render_samples(events, start_level: int = 0, rate: int = RATE) -> bytes:
    """Edges -> 16-bit mono square-wave samples."""
    samples = bytearray()
    level = start_level
    prev_t = None
    first = True
    for t, lv in events:
        if prev_t is None:
            prev_t, level = t, lv
            continue
        if lv == level:
            prev_t = t
            continue
        if not first:
            n = max(1, round((t - prev_t) * rate / CLOCK_HZ))
            v = AMPLITUDE if level else -AMPLITUDE
            samples.extend(struct.pack("<h", v) * n)
        first = False
        prev_t, level = t, lv
    return bytes(samples)


class RealtimeSpeaker:
    """Chunked playback via a host audio sink (silent no-op without one)."""

    def __init__(self) -> None:
        self.tap = SpeakerTap(lambda: 0)
        self._queue: List[bytes] = []
        self._last_level = 0

    def attach(self, machine) -> None:
        machine.bus.speaker_sink = self.tap

    def pump(self, get_t: Callable[[], int]) -> None:
        edges = self.tap.drain()
        if edges:
            chunk = render_samples(edges, self._last_level, RATE)
            self._last_level = edges[-1][1]
            if chunk:
                self._queue.append(chunk)
        while len(self._queue) > QUEUE_TARGET * 2:
            self._queue.pop(0)


__all__ = [
    "SpeakerTap", "render_samples", "RealtimeSpeaker", "CLOCK_HZ", "RATE",
]
