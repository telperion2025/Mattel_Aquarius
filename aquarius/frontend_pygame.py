"""Pygame frontend for the Mattel Aquarius emulator (secondary).

Lazy-import pygame; headless-testable loop with a StubDisplay backend.
Mirrors the Ace frontend structure (ace/frontend.py) adapted to the Aquarius
40x24 text layer.
"""

import argparse
import sys

from aquarius.machine import AquariusMachine
from aquarius.video import COLOUR_RGB, TEXT_COLS, TEXT_ROWS, frame_cells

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
        self.fps = 60                   # NTSC field rate [C, corrected
                                 # 2026-11-29 from a 50 fps PAL leftover]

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
        import pygame
        # 320x192 greyscale framebuffer -> colour surface
        surf = pygame.Surface((FRAME_W, FRAME_H))
        for i in range(len(pixels)):
            v = pixels[i]
            surf.set_at((i % FRAME_W, i // FRAME_W), (v, v, v))
        scaled = pygame.transform.scale(surf, (self.w, self.h))
        self.screen.blit(scaled, (0, 0))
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
    """Flat greyscale framebuffer via the Aquarius renderer."""
    from aquarius.video import frame_bytes
    return frame_bytes(machine.bus)


def run(machine: AquariusMachine, display, max_frames: int = 0) -> int:
    """Run the machine at FRAME_HZ until quit or max_frames."""
    frames = 0
    running = True
    while running:
        for kind, ch in display.pump():
            if kind == "quit":
                running = False
        machine.run_frame()
        frames += 1
        display.blit(frame_pixels(machine))
        if max_frames and frames >= max_frames:
            running = False
    return frames


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mattel Aquarius (pygame frontend)")
    ap.add_argument("rom", help="8 KB BASIC ROM image (user-supplied)")
    ap.add_argument("--charset", default=None)
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--frames", type=int, default=0, help="run N frames then exit (headless-ish)")
    args = ap.parse_args(argv)
    rom = open(args.rom, "rb").read()
    chargen = open(args.charset or "decoded/roms/aq2.u5", "rb").read()
    machine = AquariusMachine(rom, chargen, ram_pack_kb=0, cart=None, rom_variant="s2")
    backend = PygameDisplay(scale=args.scale)
    n = run(machine, backend, max_frames=args.frames) if args.frames else None
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
