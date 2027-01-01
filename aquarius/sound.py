# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Host audio for the Mattel Aquarius (1-bit speaker + AY-3-8910).

The audio path is deliberately split in two:

* The machine's bus exposes the raw 1-bit speaker level (`$FC`) and the
  Mini Expander AY-3-8910 (`bus.ay`).
* `AudioEngine` converts those into 16-bit mono samples at `RATE`, while
  clocking the PSG at CPU/2.  It can be attached to a machine
  (`machine.audio = AudioEngine(machine.bus)`); frontends drain the
  sample buffer and hand it to a host sink.
* `PygameAudio` is the optional host sink (pygame.mixer).  Everything
  falls back to `NullAudio` when no device is available, so headless
  tests and the tkinter frontend work without pygame.

Legacy helpers (`SpeakerTap`, `render_samples`, `RealtimeSpeaker`) remain
for callers that only want the 1-bit channel.
"""

import struct
from typing import List, Tuple

# Z80 clock from the machine's master crystal (7.15909 MHz / 2).
CLOCK_HZ = 3_579_545
RATE = 44_100                     # host playback rate
AMPLITUDE = 16_000                # legacy 1-bit half-swing
SPEAKER_AMPLITUDE = 8_000         # mixed speaker contribution
AY_AMPLITUDE = 6_000              # mixed AY contribution (sum of 3 channels)
CHUNK_SAMPLES = 2_048
QUEUE_TARGET = 4


class SpeakerTap:
    """bus.speaker_sink that records (tstates, level) edges.

    `bus.tstates` is updated by the machine after every instruction, so the
    timestamps are real emulated time.  A custom clock callback can be
    supplied for harnesses that do not maintain it.
    """

    def __init__(self, get_t=None) -> None:
        self.events: List[Tuple[int, int]] = []
        self._get_t = get_t

    def __call__(self, bus) -> None:
        t = self._get_t() if self._get_t is not None else bus.tstates
        self.events.append((t, bus.speaker_level))

    def drain(self) -> List[Tuple[int, int]]:
        ev, self.events = self.events, []
        return ev


def render_samples(events, start_level: int = 0, rate: int = RATE,
                   clock_hz: int = CLOCK_HZ) -> bytes:
    """Edges -> 16-bit mono square-wave samples.

    Each event timestamp starts a new level; the interval beginning at the
    first event is rendered.  There is no artificial skip of the first
    interval (the old implementation lost it).
    """
    if not events:
        return b""
    samples = bytearray()
    level = start_level
    prev_t = events[0][0]
    for t, lv in events:
        if t > prev_t:
            n = int(round((t - prev_t) * rate / clock_hz))
            if n > 0:
                value = AMPLITUDE if level else -AMPLITUDE
                samples.extend(struct.pack("<h", value) * n)
        prev_t, level = t, lv
    return bytes(samples)


class AudioEngine:
    """Mixer that turns machine state into 16-bit mono samples.

    Call `tick(cpu_tstates)` after each CPU instruction (or with a whole
    frame's worth of cycles).  The engine generates one sample every
    `clock_hz / rate` CPU cycles, and advances the AY by CPU/2 cycles per
    sample so tones, noise and envelopes stay close to real time.
    """

    def __init__(self, bus, rate: int = RATE, clock_hz: int = CLOCK_HZ,
                 max_seconds: float = 2.0) -> None:
        self.bus = bus
        self.rate = int(rate)
        self.clock_hz = int(clock_hz)
        self._cpu_acc = 0.0
        self._ay_acc = 0.0
        self._buffer = bytearray()
        self._max_bytes = max(2, int(max_seconds * self.rate) * 2)

    def tick(self, cpu_tstates: int) -> None:
        if cpu_tstates <= 0:
            return
        self._cpu_acc += cpu_tstates
        period = self.clock_hz / self.rate
        while self._cpu_acc >= period:
            self._cpu_acc -= period
            self._advance_ay()
            self._append_sample()
        if len(self._buffer) > self._max_bytes:
            del self._buffer[:len(self._buffer) - self._max_bytes]

    def _advance_ay(self) -> None:
        ay = self.bus.ay
        if ay is None:
            return
        self._ay_acc += (self.clock_hz / 2.0) / self.rate
        clocks = int(self._ay_acc)
        if clocks:
            self._ay_acc -= clocks
            ay.step(clocks)

    def _append_sample(self) -> None:
        value = SPEAKER_AMPLITUDE if self.bus.speaker_level else 0
        ay = self.bus.ay
        if ay is not None:
            value += int((sum(ay.levels()) / 45.0) * AY_AMPLITUDE)
        value = max(-32768, min(32767, value))
        self._buffer += struct.pack("<h", value)

    def drain(self) -> bytes:
        """Return all buffered samples and clear the buffer."""
        data = bytes(self._buffer)
        self._buffer.clear()
        return data

    def pending_samples(self) -> int:
        return len(self._buffer) // 2


class PygameAudio:
    """Host sink backed by pygame.mixer (optional import)."""

    available = True

    def __init__(self, rate: int = RATE) -> None:
        import pygame
        self._pygame = pygame
        if pygame.mixer.get_init() is None:
            pygame.mixer.init(frequency=rate, size=-16, channels=1,
                              buffer=512)
        self._channel = pygame.mixer.Channel(0)

    def play(self, pcm: bytes) -> None:
        if not pcm:
            return
        sound = self._pygame.mixer.Sound(buffer=pcm)
        if self._channel.get_busy():
            self._channel.queue(sound)
        else:
            self._channel.play(sound)


class NullAudio:
    """Silent sink used when no audio device/backend is available."""

    available = False

    def play(self, pcm: bytes) -> None:
        return


def make_audio_sink(rate: int = RATE):
    """Return a PygameAudio sink, or NullAudio if pygame is unavailable."""
    try:
        return PygameAudio(rate)
    except Exception:
        return NullAudio()


class RealtimeSpeaker:
    """Legacy 1-bit-only chunk pump (kept for API compatibility)."""

    def __init__(self) -> None:
        self.tap = SpeakerTap()
        self._queue: List[bytes] = []
        self._last_level = 0

    def attach(self, machine) -> None:
        machine.bus.speaker_sink = self.tap

    def pump(self) -> None:
        edges = self.tap.drain()
        if edges:
            chunk = render_samples(edges, self._last_level, RATE)
            self._last_level = edges[-1][1]
            if chunk:
                self._queue.append(chunk)
        while len(self._queue) > QUEUE_TARGET * 2:
            self._queue.pop(0)

    def drain(self) -> bytes:
        data = b"".join(self._queue)
        self._queue.clear()
        return data


__all__ = [
    "AudioEngine", "PygameAudio", "NullAudio", "make_audio_sink",
    "SpeakerTap", "render_samples", "RealtimeSpeaker",
    "CLOCK_HZ", "RATE", "AMPLITUDE", "SPEAKER_AMPLITUDE", "AY_AMPLITUDE",
]
