"""tkinter frontend for the Mattel Aquarius (design-spec §8, primary).

A thin view over aquarius/frontend_model.py: every behaviour lives in
the model and is acceptance-tested headless; this module only draws
and forwards events.  tkinter is imported lazily inside main() so the
module stays importable (and lintable) on hosts without Tk.

Run:  python -m aquarius.frontend_tk [rom_dir]

ROM images are user-supplied (see docs/aquarius/media.md); the model
verifies their md5 against docs/aquarius/manifest.md5 on load. Without
ROMs the no-ROM shell starts instead.

[TBD] Visual pass on a display-bearing host: this environment has no
libtk, so the widget layer is verified only by the model-level tests.
"""

import argparse
import base64
import pathlib
import sys

from .frontend_model import (RAM_PACK_CHOICES, ROM_VARIANTS, AquariusApp,
                             RomError)
from .machine import FRAME_HZ

SCALE = 2                     # screen pixel size
TICK_MS = max(1, round(1000 / FRAME_HZ))   # ~17 ms at 59.66 Hz


def _ppm_b64(pixels: bytes, w: int, h: int) -> str:
    """RGB buffer -> base64 PPM (what Tk PhotoImage eats)."""
    header = f"P6\n{w} {h}\n255\n".encode()
    return base64.b64encode(header + pixels).decode()


class AquariusWindow:
    """Main window: screen canvas, menus, status bar, Monitor window."""

    def __init__(self, app: AquariusApp) -> None:
        import tkinter as tk
        from tkinter import filedialog, messagebox, simpledialog
        self._tk, self._fd, self._mb, self._sd = \
            tk, filedialog, messagebox, simpledialog
        self.app = app
        self.tk = tk.Tk()
        self.tk.title("Mattel Aquarius")
        self._monitor = None
        self._audio_sink = None
        self._init_audio()
        self._build_screen()
        self._build_menu()
        self._build_status()
        self._bind_keys()
        self.tk.after(TICK_MS, self._tick)

    def _init_audio(self) -> None:
        """Attach host audio when pygame.mixer is available; stay silent otherwise."""
        from .sound import make_audio_sink
        sink = make_audio_sink()
        if sink.available:
            self._audio_sink = sink
            self.app.enable_audio()

    # ---- screen ------------------------------------------------------------
    def _build_screen(self) -> None:
        from .video import TEXT_COLS, TEXT_ROWS
        w, h = TEXT_COLS * 8 * SCALE, TEXT_ROWS * 8 * SCALE
        self.canvas = self._tk.Canvas(self.tk, width=w, height=h,
                                     bg="black", highlightthickness=0)
        self.canvas.pack()

    def _draw(self) -> None:
        from .video import TEXT_COLS, TEXT_ROWS
        px = self.app.frame_pixels_colour()
        b64 = _ppm_b64(px, TEXT_COLS * 8, TEXT_ROWS * 8)
        base = self._tk.PhotoImage(data=b64)
        self._screen_img = base.zoom(SCALE) if SCALE != 1 else base
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw",
                                 image=self._screen_img)

    # ---- menu -----------------------------------------------------------------
    def _build_menu(self) -> None:
        tk = self._tk
        m = tk.Menu(self.tk)
        self.tk.config(menu=m)

        fm = tk.Menu(m, tearoff=0)
        m.add_cascade(label="File", menu=fm)
        fm.add_command(label="Load ROM directory...", command=self._load_roms)
        # [C 2026-11-29] Stage 9: switch to the project's own clean-room
        # synthetic ROM from the same decoded ROM directory.
        fm.add_command(label="Use synthetic ROM", command=self._use_synth_rom)
        fm.add_command(label="Mount cartridge...", command=self._mount_cart)
        fm.add_command(label="Insert tape (.CAQ)...", command=self._insert_tape)
        fm.add_command(label="Save recording as .CAQ", command=self._save_tape)
        fm.add_separator()
        fm.add_command(label="Screenshot (PNG)...", command=self._screenshot)
        fm.add_command(label="Save snapshot...", command=self._save_snap)
        fm.add_command(label="Load snapshot...", command=self._load_snap)
        fm.add_separator()
        fm.add_command(label="Quit", command=self.tk.destroy)

        mm = tk.Menu(m, tearoff=0)
        m.add_cascade(label="Machine", menu=mm)
        self._ram_var = tk.IntVar(value=self.app.ram_pack_kb)
        for kb in RAM_PACK_CHOICES:
            mm.add_radiobutton(label=f"{kb} KB RAM pack" if kb else
                               "stock 4 KB (no pack)",
                               variable=self._ram_var, value=kb,
                               command=lambda kb=kb:
                               self.app.reconfigure(ram_pack_kb=kb))
        self._mini_var = tk.BooleanVar(value=self.app.mini_expander)
        mm.add_checkbutton(label="Mini Expander (AY + hand pads)",
                           variable=self._mini_var,
                           command=lambda: self.app.reconfigure(
                               mini_expander=self._mini_var.get()))
        mm.add_separator()
        mm.add_command(label="Reset", command=self._reset)
        mm.add_checkbutton(label="Pause", command=self._toggle_pause)
        self._turbo_var = tk.IntVar(value=1)
        tm = tk.Menu(mm, tearoff=0)
        for mult in (1, 2, 5, 10, 50):
            tm.add_radiobutton(label=f"x{mult}", variable=self._turbo_var,
                               value=mult,
                               command=lambda v=mult:
                               setattr(self.app, "turbo", v))
        mm.add_cascade(label="Turbo", menu=tm)

        mm.add_command(label="Monitor window", command=self._monitor_window)

    def _build_status(self) -> None:
        self._status = self._tk.Label(self.tk, anchor="w",
                                      text="Aquarius ready")
        self._status.pack(fill="x")

    def _bind_keys(self) -> None:
        # Text keys go through the ROM-derived host map; RETURN/BackSpace
        # mapped to their Aquarius keys; F10 toggles pause.
        def on_key(ev):
            if ev.keysym == "F10":
                self._toggle_pause()
                return
            kb = self.app.machine.bus.keyboard
            ch = ev.char
            if ch:
                kb.press(ch)
                self.app.tk_pending_release = ch
        def on_release(ev):
            kb = self.app.machine.bus.keyboard
            ch = getattr(self.app, "tk_pending_release", None)
            if ch:
                kb.release(ch)
                self.app.tk_pending_release = None
        self.tk.bind("<KeyPress>", on_key)
        self.tk.bind("<KeyRelease>", on_release)

    # ---- commands -----------------------------------------------------------------
    def _load_roms(self):
        # Stage 8: ROMs can be loaded (and verified) at runtime; this is
        # the documented way out of the no-ROM shell.
        d = self._fd.askdirectory(title="Directory with decoded ROMs")
        if d:
            try:
                self.app.reconfigure_roms(d)
                self._status.config(text="ROMs verified and loaded")
            except (RomError, FileNotFoundError) as e:
                self._mb.showerror("ROM verification failed", str(e))

    def _use_synth_rom(self):
        # [C 2026-11-29] Stage 9: switch the running app to the synthetic
        # ROM variant (synth.u2 + synth2.u5) from the ROM directory.
        d = self.app.rom_dir if getattr(self.app, "rom_dir", None) else None
        if d is None:
            d = self._fd.askdirectory(title="Directory with decoded ROMs")
        if d:
            try:
                self.app.reconfigure_roms(d, rom_variant="synth")
                self._status.config(text="Synthetic ROM loaded (variant: synth)")
            except (RomError, FileNotFoundError) as e:
                self._mb.showerror("Synthetic ROM not available", str(e))

    def _mount_cart(self):
        p = self._fd.askopenfilename(title="Cartridge image (.bin)")
        if p:
            self.app.mount_cart(pathlib.Path(p).read_bytes())
            self._status.config(text=f"Cartridge mounted: {pathlib.Path(p).name}")

    def _insert_tape(self):
        p = self._fd.askopenfilename(title="Tape image (.caq)")
        if p:
            try:
                name = self.app.insert_caq(pathlib.Path(p).read_bytes())
                self._status.config(text=f"Tape mounted: {name} "
                                          "(auto-plays on CLOAD)")
            except ValueError as e:
                self._mb.showerror("Not a CAQ tape", str(e))

    def _save_tape(self):
        p = self._fd.asksaveasfilename(title="Save recording", defaultextension=".caq")
        if p:
            pathlib.Path(p).write_bytes(self.app.record_caq())
            self._status.config(text=f"Recording saved: {pathlib.Path(p).name}")

    def _screenshot(self):
        p = self._fd.asksaveasfilename(defaultextension=".png")
        if p:
            self.app.screenshot(p)

    def _save_snap(self):
        p = self._fd.asksaveasfilename(defaultextension=".json")
        if p:
            self.app.save_snapshot(p)

    def _load_snap(self):
        p = self._fd.askopenfilename(title="Snapshot")
        if p:
            self.app.load_snapshot(p)

    def _reset(self):
        self.app.reset()
        self._status.config(text="Machine reset")

    def _toggle_pause(self):
        self.app.paused = not self.app.paused
        self._status.config(text="paused" if self.app.paused else "running")

    # ---- monitor --------------------------------------------------------------
    def _monitor_window(self):
        if self._monitor is None or not self._monitor.winfo_exists():
            self._monitor = self._tk.Toplevel(self.tk)
            self._monitor.title("Monitor")
            self._mon_text = self._tk.Text(self._monitor, font=("Menlo", 10),
                                           width=72, height=28)
            self._mon_text.pack()
        self._update_monitor()

    def _update_monitor(self):
        if self._monitor is None or not self._monitor.winfo_exists():
            return
        from .disasm import disasm
        m = self.app.machine
        c = m.cpu
        pc = c.pc
        bus = m.bus
        window = bytes(bus.read(pc + k) for k in range(32))
        regs = (f"PC {pc:04X}  SP {c.sp:04X}  IX {c.ix:04X}  IY {c.iy:04X}\n"
                f"A {c.a:02X} F {c.f:02X} B {c.b:02X} C {c.c:02X} "
                f"D {c.d:02X} E {c.e:02X} H {c.h:02X} L {c.l:02X}  "
                f"frame {m.frames}\n\n")
        code = "\n".join(disasm(window, pc, 10))
        ram = bus.ram
        dump = "\n".join(
            f"{0x3000 + o:04X}  " + " ".join(f"{b:02X}" for b in ram[o:o + 16])
            for o in range(0, 0x1000, 16))
        self._mon_text.delete("1.0", "end")
        self._mon_text.insert("end", regs + code + "\n\nRAM $3000:\n" + dump)

    # ---- loop --------------------------------------------------------------------
    def _tick(self):
        self.app.tick(1)
        if self._audio_sink is not None and self.app.audio is not None:
            self._audio_sink.play(self.app.audio.drain())
        self._draw()
        if self._monitor is not None:
            self._update_monitor()
        self.tk.after(TICK_MS, self._tick)

    def run(self) -> None:
        self.tk.mainloop()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(description="Mattel Aquarius emulator")
    parser.add_argument("rom_dir", nargs="?", default="decoded/roms",
                        help="directory with the decoded ROM images")
    parser.add_argument("--ram-pack", type=int, default=0,
                        choices=RAM_PACK_CHOICES)
    parser.add_argument("--mini-expander", action="store_true")
    parser.add_argument("--rom-variant", choices=ROM_VARIANTS, default="s1")
    args = parser.parse_args(argv)
    try:
        app = AquariusApp.from_directory(
            args.rom_dir, ram_pack_kb=args.ram_pack,
            mini_expander=args.mini_expander, rom_variant=args.rom_variant)
    except (RomError, FileNotFoundError) as e:
        # [C] Stage 8 (design-spec §8 TBD #4): fall back to the
        # documented no-ROM shell instead of refusing to start; ROMs
        # can be loaded at runtime via File > Load ROM directory.
        print(f"note: {e}\nstarting in no-ROM shell mode", file=sys.stderr)
        app = AquariusApp(None, None, ram_pack_kb=args.ram_pack,
                         mini_expander=args.mini_expander, no_rom=True)
    AquariusWindow(app).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
