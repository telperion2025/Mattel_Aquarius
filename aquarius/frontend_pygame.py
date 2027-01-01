# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Pygame frontend for the Mattel Aquarius emulator (secondary).

Lazy-import pygame; the same loop can run with a `StubDisplay` for headless
tests.  The primary frontend is tkinter; this one is used for the Dead
Silicon capture pass and for hosts that prefer a simple pygame window.
"""

import argparse

from aquarius.machine import AquariusMachine
from aquarius.sound import AudioEngine, make_audio_sink
from aquarius.video import TEXT_COLS, TEXT_ROWS, frame_buffer_colour

FRAME_W, FRAME_H = TEXT_COLS * 8, TEXT_ROWS * 8   # 320 x 192 (8 px / cell)


class PygameDisplay:
    """The real window (constructed only when pygame exists)."""

    def __init__(self, scale: int = 2) -> None:
        import pygame  # lazy: headless boxes never reach this line
        pygame.init()
        pygame.display.set_caption("Mattel Aquarius")
        self.scale = scale
        self.w, self.h = FRAME_W * scale, FRAME_H * scale
        self.screen = pygame.display.set_mode((self.w, self.h))
        self.clock = pygame.time.Clock()
        self.fps = 60                   # NTSC field rate

    def pump(self):
        """Yield ('down'|'up'|'quit', unicode) events."""
        import pygame
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                yield ("quit", "")
            elif ev.type == pygame.KEYDOWN:
                yield ("down", ev.unicode)
            elif ev.type == pygame.KEYUP:
                yield ("up", ev.unicode)

    def blit(self, pixels: bytes) -> None:
        """Blit a 320x192 RGB framebuffer."""
        import pygame
        surf = pygame.image.frombuffer(bytes(pixels), (FRAME_W, FRAME_H), "RGB")
        if self.scale != 1:
            surf = pygame.transform.scale(surf, (self.w, self.h))
        self.screen.blit(surf, (0, 0))
        pygame.display.flip()
        self.clock.tick(self.fps)


class StubDisplay:
    """Headless backend for tests: feeds scripted events, captures frames."""

    def __init__(self) -> None:
        self.events: list = []
        self.frames: list = []

    def pump(self):
        while self.events:
            yield self.events.pop(0)

    def blit(self, pixels: bytes) -> None:
        self.frames.append(pixels)
        if len(self.frames) > 300:
            self.frames.pop(0)


def frame_pixels(machine) -> bytes:
    """Flat RGB framebuffer via the Aquarius renderer."""
    return frame_buffer_colour(machine.bus)


def run(machine: AquariusMachine, display, max_frames: int = 0,
        audio=None) -> int:
    """Run until quit or `max_frames` frames (0 = unlimited)."""
    frames = 0
    running = True
    while running:
        for kind, _ch in display.pump():
            if kind == "quit":
                running = False
        machine.run_frame()
        frames += 1
        display.blit(frame_pixels(machine))
        if audio is not None and machine.audio is not None:
            audio.play(machine.audio.drain())
        if max_frames and frames >= max_frames:
            running = False
    return frames


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mattel Aquarius (pygame frontend)")
    ap.add_argument("rom", help="8 KB BASIC ROM image (user-supplied)")
    ap.add_argument("--charset", default="decoded/roms/aq2.u5",
                    help="2 KB charset ROM (default: decoded/roms/aq2.u5)")
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--frames", type=int, default=0,
                    help="run N frames then exit (0 = unlimited)")
    ap.add_argument("--rom-variant", choices=("s1", "s2"), default="s1")
    args = ap.parse_args(argv)

    rom = open(args.rom, "rb").read()
    chargen = open(args.charset, "rb").read()
    machine = AquariusMachine(rom, chargen, ram_pack_kb=0, cart=None,
                              rom_variant=args.rom_variant)
    audio = make_audio_sink()
    if audio.available:
        machine.audio = AudioEngine(machine.bus)
    else:
        audio = None
    backend = PygameDisplay(scale=args.scale)
    run(machine, backend, max_frames=args.frames, audio=audio)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
