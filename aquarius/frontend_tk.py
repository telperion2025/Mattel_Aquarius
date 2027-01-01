# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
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
import time

from .frontend_model import (RAM_PACK_CHOICES, ROM_VARIANTS, AquariusApp,
                             RomError, detect_rom_variant)
from .machine import FRAME_HZ

SCALE = 2                     # screen pixel size
TICK_MS = max(1, round(1000 / FRAME_HZ))   # ~17 ms at 59.66 Hz


def _ppm_bytes(pixels: bytes, w: int, h: int) -> bytes:
    """RGB buffer -> binary PPM (what Tk 8.6 PhotoImage(data=...) eats)."""
    return f"P6\n{w} {h}\n255\n".encode() + pixels


class AquariusWindow:
    """Main window: screen canvas, menus, status bar, Monitor window."""

    def __init__(self, app: AquariusApp, builtin_rom_dir=None,
                 on_close=None) -> None:
        # [C 2026-12-15] packaging: the desktop app (aquarius/app.py)
        # passes the decoded built-in ROM folder (adds File > Use
        # built-in ROM) and a close hook that saves its settings.
        import tkinter as tk
        from tkinter import filedialog, messagebox, simpledialog
        self._tk, self._fd, self._mb, self._sd = \
            tk, filedialog, messagebox, simpledialog
        self.app = app
        self._builtin_rom_dir = builtin_rom_dir
        self._on_close = on_close
        self.tk = tk.Tk()
        self.tk.title("Mattel Aquarius")
        self.tk.protocol("WM_DELETE_WINDOW", self._quit)
        self._monitor = None
        self._audio_sink = None
        self._init_audio()
        self._build_screen()
        self._build_menu()
        self._build_status()
        self._bind_keys()
        self._next_frame = None
        self._last_px = None
        self._base_img = None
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
        # [C 2026-12-15] most frames leave the screen unchanged; skip them.
        if px == self._last_px:
            return
        self._last_px = px
        w, h = TEXT_COLS * 8, TEXT_ROWS * 8
        tk = self._tk
        if self._base_img is None:
            # [C 2026-12-15] two long-lived images (native + zoomed) and
            # one canvas item, refreshed in place: creating new
            # PhotoImages each frame cost ~14 ms vs ~3.5 ms (Xvfb).
            self._base_img = tk.PhotoImage(width=w, height=h)
            self._screen_img = (tk.PhotoImage(width=w * SCALE,
                                              height=h * SCALE)
                                if SCALE != 1 else self._base_img)
            self.canvas.create_image(0, 0, anchor="nw",
                                     image=self._screen_img)
        # [C 2026-12-15] found on the first display-bearing run (Tk
        # 8.6.14 under Xvfb): Tk's PPM reader rejects base64 *strings*
        # ("couldn't recognize image data") but accepts the raw binary
        # PPM.  Keep the PNG path as a fallback for Tk builds that do not.
        try:
            self._base_img.configure(data=_ppm_bytes(px, w, h))
        except tk.TclError:
            from .png import rgb_png
            self._base_img.configure(
                data=base64.b64encode(rgb_png(w, h, px)).decode())
        if SCALE != 1:
            self._screen_img.tk.call(self._screen_img, "copy",
                                     self._base_img, "-zoom", SCALE, SCALE)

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
        if self._builtin_rom_dir is not None:
            fm.add_command(label="Use built-in ROM (synth24)",
                           command=self._use_builtin_rom)
        fm.add_command(label="Mount cartridge...", command=self._mount_cart)
        fm.add_command(label="Insert tape (.CAQ)...", command=self._insert_tape)
        fm.add_command(label="Save recording as .CAQ", command=self._save_tape)
        fm.add_separator()
        fm.add_command(label="Screenshot (PNG)...", command=self._screenshot)
        fm.add_command(label="Save snapshot...", command=self._save_snap)
        fm.add_command(label="Load snapshot...", command=self._load_snap)
        fm.add_separator()
        fm.add_command(label="Quit", command=self._quit)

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
                # [C 2026-12-15] pick the variant the folder holds, so
                # loading real ROMs works while synth24 is running
                variant = detect_rom_variant(d, self.app.rom_variant)
                self.app.reconfigure_roms(d, rom_variant=variant)
                self._status.config(
                    text=f"ROMs verified and loaded (variant: {variant})")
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

    def _use_builtin_rom(self):
        try:
            self.app.reconfigure_roms(self._builtin_rom_dir,
                                      rom_variant="synth24")
            self._status.config(
                text="Built-in ROM: type CALL A000 for BASIC")
        except (RomError, FileNotFoundError) as e:
            self._mb.showerror("Built-in ROM not available", str(e))

    def set_status(self, text: str) -> None:
        self._status.config(text=text)

    def _quit(self):
        if self._on_close is not None:
            self._on_close(self.app)
        self.tk.destroy()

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
        # [C 2026-12-15] schedule against a deadline: the old fixed
        # after(TICK_MS) came *after* the frame's own work, so each
        # frame cost work + 17 ms and the machine ran well below 60 Hz.
        now = time.perf_counter()
        if self._next_frame is None or now - self._next_frame > 0.25:
            self._next_frame = now          # first frame, or resync after a stall
        self._next_frame += 1.0 / FRAME_HZ
        self.app.tick(1)
        if self._audio_sink is not None and self.app.audio is not None:
            self._audio_sink.play(self.app.audio.drain())
        self._draw()
        if self._monitor is not None:
            self._update_monitor()
        delay = self._next_frame - time.perf_counter()
        self.tk.after(max(1, int(delay * 1000)), self._tick)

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
