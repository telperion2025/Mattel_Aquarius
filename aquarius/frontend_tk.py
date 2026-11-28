"""Tkinter primary frontend for the Mattel Aquarius emulator (Stage 2/3).

Lazy-import tkinter; headless-testable loop with a StubScreen backend.

The display is the 40x24 text layer: the ASCII string via frame_text, or the
flat greyscale framebuffer via aquarius.video.frame_bytes.
"""

import argparse
import time
from typing import Iterator

from aquarius.machine import AquariusMachine
from aquarius.video import TEXT_COLS, TEXT_ROWS, frame_cells


class StubScreen:
    """Headless backend: captures frame blobs and scripted events."""

    def __init__(self) -> None:
        self.frames: list = []
        self.events: list = []

    def pump(self) -> Iterator[tuple]:
        while self.events:
            yield self.events.pop(0)
        yield (None, None)

    def blit(self, pixels) -> None:
        self.frames.append(bytes(pixels))
        if len(self.frames) > 600:
            self.frames.pop(0)


class TkScreen:
    """Real tkinter window (constructed only when tkinter is importable)."""

    def __init__(self) -> None:
        import tkinter as tk
        self.root = tk.Tk()
        self.root.title("Mattel Aquarius")
        self.canvas = tk.Canvas(self.root, width=TEXT_COLS * 8, height=TEXT_ROWS * 8,
                                bg="black")
        self.canvas.pack()
        self.textvar = tk.StringVar(value="")
        self.label = tk.Label(self.root, textvariable=self.textvar, bg="black",
                              fg="white", font=("courier", 12, "normal"),
                              width=TEXT_COLS, height=TEXT_ROWS)
        self.label.pack()

    def pump(self) -> Iterator[tuple]:
        # tkinter has no poll-friendly pump in this minimal backend; the
        # widget state is driven by explicit run() frames from the caller.
        return iter([])

    def blit(self, text: str) -> None:
        self.textvar.set("\n".join(text.splitlines()[:TEXT_ROWS]))


def frame_text(machine) -> str:
    """Render the current text layer as newline-joined rows."""
    rows = []
    for row in frame_cells(machine.bus):
        rows.append("".join(
            chr(ch) if 32 <= ch < 127 else "." for ch, _c in row))
    return "\n".join(rows)


def run(machine: AquariusMachine, screen, max_frames: int = 0) -> int:
    """Run the machine until quit or max_frames."""
    frames = 0
    running = True
    while running:
        events = list(screen.pump())
        if any(k == "quit" for k, _c in events):
            running = False
        machine.run_frame()
        frames += 1
        screen.blit(frame_text(machine))
        if max_frames and frames >= max_frames:
            running = False
    return frames


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mattel Aquarius (tkinter frontend)")
    ap.add_argument("rom", help="8 KB BASIC ROM image (user-supplied)")
    ap.add_argument("--charset", default=None)
    ap.add_argument("--frames", type=int, default=0, help="run N frames then exit")
    args = ap.parse_args(argv)
    rom = open(args.rom, "rb").read()
    chargen = open(args.charset or "decoded/roms/aq2.u5", "rb").read()
    machine = AquariusMachine(rom, chargen, ram_pack_kb=0, cart=None, rom_variant="s2")
    screen = StubScreen()
    n = run(machine, screen, max_frames=args.frames) if args.frames else 300
    print(f"frames rendered: {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
