"""tkinter frontend for the Mattel Aquarius (design-spec §8, primary).

A thin view over aquarius/frontend_model.py: every behaviour lives in
the model and is acceptance-tested headless; this module only draws
and forwards events.  tkinter is imported lazily inside main() so the
module stays importable (and lintable) on hosts without Tk.

Run:  python -m aquarius.frontend_tk [rom_dir]

ROM images are user-supplied (see docs/aquarius/media.md); the model
verifies their md5 against docs/aquarius/manifest.md5 on load. Without
ROMs the no-ROM shell starts instead.

[C 2026-12-20] usability pass: Help menu (getting started, keys,
about), keyboard shortcuts shown in the menus, Edit > Paste text /
Copy screen text, View > Zoom, Machine > Start BASIC, a permanent
machine summary in the status bar, a PAUSED overlay, file-type filters
and plain-language errors in the file dialogs, and held keys tracked
per physical key (overlapping key presses used to leave keys stuck).
Checked under Xvfb with Tk 8.6 (docs/aquarius/testing.md).
"""

import argparse
import base64
import pathlib
import sys
import time

from .frontend_model import (RAM_PACK_CHOICES, ROM_VARIANTS, AquariusApp,
                             RomError, detect_rom_variant)
from .machine import FRAME_HZ

SCALE = 3                     # default screen pixel size (View > Zoom)
SCALE_CHOICES = (1, 2, 3, 4)
TICK_MS = max(1, round(1000 / FRAME_HZ))   # ~17 ms at 59.66 Hz
FAST_TURBO = 5                # speed used by the fast-forward toggle
MONITOR_EVERY = 6             # monitor window refresh, in frames

CART_TYPES = [("Cartridge images", "*.bin *.rom *.BIN *.ROM"),
              ("All files", "*")]
TAPE_TYPES = [("Aquarius tapes", "*.caq *.CAQ"), ("All files", "*")]
SNAP_TYPES = [("Aquarius snapshots", "*.json"), ("All files", "*")]
PNG_TYPES = [("PNG images", "*.png")]
TEXT_TYPES = [("BASIC listings and text", "*.bas *.BAS *.txt *.TXT"),
              ("All files", "*")]

GETTING_STARTED = """\
Welcome to the Mattel Aquarius emulator.

Starting BASIC
  With the built-in ROM the machine starts at the monitor prompt (>).
  Press F2 (Machine > Start BASIC), or type CALL A000 and press Return.
  With your own Aquarius ROM, press Return at the title screen.

Typing
  Just type: your keyboard is the Aquarius keyboard. Return enters a
  line and Backspace deletes. Hold Ctrl with a letter for the Aquarius
  CTRL key (on the real ROM, Ctrl+C stops a running program).

Typing in a program
  Copy a BASIC listing from anywhere and choose Edit > Paste text
  ({paste}), or Edit > Type in file... to type in a .bas file. The
  emulator types it for you, key by key. Esc stops it.

Tapes
  File > Insert tape (.CAQ), then type CLOAD and press Return.
  To save, type CSAVE "NAME", then use File > Save recorded tape.

Your own ROMs and cartridges
  File > Load ROM folder... takes a folder holding your own aq.u2 and
  aq2.u5 dumps (they are checked before use). File > Insert cartridge
  takes a .bin cartridge image; the machine restarts with it.

Getting it back
  Machine > Reset restarts the machine. Changing the RAM pack, the
  Mini Expander, the ROM or the cartridge also restarts it, so save a
  snapshot first (File > Save snapshot) if you want to keep your work.
"""

ABOUT = """\
Mattel Aquarius emulator

A from-scratch emulator of the Mattel Aquarius home computer (1983).
The built-in ROM is the project's own clean-room replacement ROM with
Synth BASIC; it contains no Mattel code.

Mattel ROMs, cartridges and tapes are not included: use your own."""


def _ppm_bytes(pixels: bytes, w: int, h: int) -> bytes:
    """RGB buffer -> binary PPM (what Tk 8.6 PhotoImage(data=...) eats)."""
    return f"P6\n{w} {h}\n255\n".encode() + pixels


class AquariusWindow:
    """Main window: screen canvas, menus, status bar, Monitor window."""

    def __init__(self, app: AquariusApp, builtin_rom_dir=None,
                 on_close=None, scale: int = SCALE) -> None:
        # [C 2026-12-15] packaging: the desktop app (aquarius/app.py)
        # passes the decoded built-in ROM folder (adds Use built-in ROM)
        # and a close hook that saves its settings.
        # [C 2026-12-20] on_close(app, scale): the window zoom is saved too.
        import tkinter as tk
        from tkinter import filedialog, messagebox
        self._tk, self._fd, self._mb = tk, filedialog, messagebox
        self.app = app
        self._builtin_rom_dir = builtin_rom_dir
        self._on_close = on_close
        self.scale = scale if scale in SCALE_CHOICES else SCALE
        self.tk = tk.Tk()
        self.tk.title("Mattel Aquarius")
        self.tk.resizable(False, False)
        self.tk.protocol("WM_DELETE_WINDOW", self._quit)
        self._aqua = self.tk.tk.call("tk", "windowingsystem") == "aqua"
        if self._aqua:
            # Cmd+Q and the application menu's Quit go through _quit too,
            # so settings are saved.
            self.tk.createcommand("tk::mac::Quit", self._quit)
            self.tk.createcommand("tk::mac::ShowHelp", self._show_help)
        self._monitor = None
        self._mon_text = None
        self._audio_sink = None
        self._held = {}               # host keycode -> Aquarius char
        self._last_dir = {}           # dialog kind -> last folder used
        self._last_summary = None
        self._frame_count = 0
        self._init_audio()
        self._build_screen()
        self._build_status()
        self._build_menu()
        self._bind_keys()
        self._next_frame = None
        self._last_px = None
        self._base_img = None
        self._screen_img = None
        self._image_item = None
        self.tk.after(TICK_MS, self._tick)

    def _init_audio(self) -> None:
        """Attach host audio when pygame.mixer is available; stay silent otherwise."""
        from .sound import make_audio_sink
        sink = make_audio_sink()
        if sink.available:
            self._audio_sink = sink
            self.app.enable_audio()

    # ---- shortcuts -------------------------------------------------------------
    def _accel(self, key: str) -> tuple:
        """(shortcut as shown to people, menu accelerator, Tk event pattern).

        Plain keys (F-keys) are the same everywhere.  'Mod+X' is Cmd+X on
        macOS and Ctrl+Shift+X elsewhere: plain Ctrl+letter belongs to
        the Aquarius CTRL key.
        """
        if not key.startswith("Mod+"):
            shown = "Esc" if key == "Escape" else key
            return shown, shown, f"<{key}>"
        k = key[4:]
        if self._aqua:
            # Tk on macOS draws "Command-X" as the menu's own Cmd glyph
            return f"Cmd+{k}", f"Command-{k}", f"<Command-{k.lower()}>"
        return (f"Ctrl+Shift+{k}", f"Ctrl+Shift+{k}",
                f"<Control-Shift-{k.upper()}>")

    def _add(self, menu, label, command, key=None, **kw):
        """Add a menu command, showing (and binding) its shortcut."""
        if key:
            _, text, pattern = self._accel(key)
            kw["accelerator"] = text

            def fire(ev, command=command):
                command()
                return "break"
            self.tk.bind(pattern, fire)
        menu.add_command(label=label, command=command, **kw)

    # ---- screen ------------------------------------------------------------
    def _screen_size(self) -> tuple:
        from .video import TEXT_COLS, TEXT_ROWS
        return TEXT_COLS * 8, TEXT_ROWS * 8

    def _build_screen(self) -> None:
        w, h = self._screen_size()
        self.canvas = self._tk.Canvas(self.tk, width=w * self.scale,
                                     height=h * self.scale,
                                     bg="black", highlightthickness=0)
        self.canvas.pack()
        self._pause_box = self.canvas.create_rectangle(
            0, 0, 0, 0, fill="#202020", outline="#e0e0e0", state="hidden")
        self._pause_text = self.canvas.create_text(
            0, 0, text="PAUSED\nPress F10 to continue", fill="white",
            justify="center", font=("TkDefaultFont", 14, "bold"),
            state="hidden")
        self._place_overlay()

    def _place_overlay(self) -> None:
        w, h = self._screen_size()
        cx, cy = w * self.scale // 2, h * self.scale // 2
        self.canvas.coords(self._pause_text, cx, cy)
        self.canvas.coords(self._pause_box, cx - 120, cy - 30,
                           cx + 120, cy + 30)

    def set_scale(self, scale: int) -> None:
        """Zoom the screen to `scale` screen pixels per Aquarius pixel."""
        if scale not in SCALE_CHOICES:
            return
        self.scale = scale
        self._scale_var.set(scale)
        w, h = self._screen_size()
        self.canvas.config(width=w * scale, height=h * scale)
        if self._image_item is not None:
            self.canvas.delete(self._image_item)
        self._base_img = self._screen_img = self._image_item = None
        self._last_px = None
        self._place_overlay()
        self._draw()

    def _draw(self) -> None:
        px = self.app.frame_pixels_colour()
        # [C 2026-12-15] most frames leave the screen unchanged; skip them.
        if px == self._last_px:
            return
        self._last_px = px
        w, h = self._screen_size()
        tk = self._tk
        if self._base_img is None:
            # [C 2026-12-15] two long-lived images (native + zoomed) and
            # one canvas item, refreshed in place: creating new
            # PhotoImages each frame cost ~14 ms vs ~3.5 ms (Xvfb).
            self._base_img = tk.PhotoImage(width=w, height=h)
            self._screen_img = (tk.PhotoImage(width=w * self.scale,
                                              height=h * self.scale)
                                if self.scale != 1 else self._base_img)
            self._image_item = self.canvas.create_image(
                0, 0, anchor="nw", image=self._screen_img)
            self.canvas.tag_lower(self._image_item)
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
        if self.scale != 1:
            self._screen_img.tk.call(self._screen_img, "copy",
                                     self._base_img, "-zoom",
                                     self.scale, self.scale)

    # ---- menu -----------------------------------------------------------------
    def _build_menu(self) -> None:
        tk = self._tk
        m = tk.Menu(self.tk)
        self.tk.config(menu=m)

        fm = tk.Menu(m, tearoff=0)
        m.add_cascade(label="File", menu=fm, underline=0)
        self._add(fm, "Insert tape (.CAQ)...", self._insert_tape, "Mod+O")
        self._add(fm, "Save recorded tape (.CAQ)...", self._save_tape)
        fm.add_separator()
        self._add(fm, "Insert cartridge...", self._mount_cart)
        self._add(fm, "Remove cartridge", self._eject_cart)
        fm.add_separator()
        self._add(fm, "Save snapshot...", self._save_snap, "Mod+S")
        self._add(fm, "Load snapshot...", self._load_snap, "Mod+L")
        self._add(fm, "Save screenshot (PNG)...", self._screenshot, "F12")
        fm.add_separator()
        self._add(fm, "Load ROM folder...", self._load_roms)
        if self._builtin_rom_dir is not None:
            self._add(fm, "Use built-in ROM", self._use_builtin_rom)
        else:
            # [C 2026-11-29] Stage 9: the clean-room synthetic ROM from
            # the decoded ROM directory (developer entry point only; the
            # desktop app has the built-in ROM instead).
            self._add(fm, "Use synthetic ROM", self._use_synth_rom)
        fm.add_separator()
        self._add(fm, "Quit", self._quit, None if self._aqua else "Mod+Q")

        em = tk.Menu(m, tearoff=0)
        m.add_cascade(label="Edit", menu=em, underline=0)
        self._add(em, "Paste text", self._paste, "Mod+V")
        self._add(em, "Type in file...", self._type_file)
        self._add(em, "Stop typing", self._stop_typing, "Escape")
        em.add_separator()
        self._add(em, "Copy screen text", self._copy_screen, "Mod+C")

        mm = tk.Menu(m, tearoff=0)
        m.add_cascade(label="Machine", menu=mm, underline=0)
        self._add(mm, "Start BASIC", self._start_basic, "F2")
        self._add(mm, "Reset", self._reset, "F5")
        self._pause_var = tk.BooleanVar(value=self.app.paused)
        mm.add_checkbutton(label="Pause", variable=self._pause_var,
                           accelerator="F10",
                           command=lambda: self._set_paused(
                               self._pause_var.get()))
        self._turbo_var = tk.IntVar(value=self.app.turbo)
        sm = tk.Menu(mm, tearoff=0)
        for mult in (1, 2, 5, 10, 50):
            sm.add_radiobutton(label="Normal (x1)" if mult == 1
                               else f"x{mult}",
                               variable=self._turbo_var, value=mult,
                               command=lambda v=mult: self._set_turbo(v))
        sm.add_separator()
        sm.add_command(label="Toggle fast (x1 / x5)", accelerator="F9",
                       command=self._toggle_fast)
        mm.add_cascade(label="Speed", menu=sm)
        mm.add_separator()
        rm = tk.Menu(mm, tearoff=0)
        self._ram_var = tk.IntVar(value=self.app.ram_pack_kb)
        for kb in RAM_PACK_CHOICES:
            rm.add_radiobutton(label=f"{kb} KB RAM pack" if kb else
                               "None (stock 4 KB)",
                               variable=self._ram_var, value=kb,
                               command=lambda kb=kb: self._set_ram(kb))
        mm.add_cascade(label="Memory", menu=rm)
        self._mini_var = tk.BooleanVar(value=self.app.mini_expander)
        mm.add_checkbutton(label="Mini Expander (sound + hand controllers)",
                           variable=self._mini_var,
                           command=self._set_mini)
        mm.add_separator()
        mm.add_command(label="Monitor (debugger) window",
                       command=self._monitor_window)

        vm = tk.Menu(m, tearoff=0)
        m.add_cascade(label="View", menu=vm, underline=0)
        self._scale_var = tk.IntVar(value=self.scale)
        for s in SCALE_CHOICES:
            vm.add_radiobutton(label=f"Zoom {s}x", variable=self._scale_var,
                               value=s, command=lambda s=s: self.set_scale(s))

        hm = tk.Menu(m, tearoff=0, name="help")
        m.add_cascade(label="Help", menu=hm, underline=0)
        self._add(hm, "Getting started", self._show_help, "F1")
        self._add(hm, "Keyboard shortcuts", self._show_keys)
        hm.add_separator()
        self._add(hm, "About", self._show_about)

    def _build_status(self) -> None:
        tk = self._tk
        bar = tk.Frame(self.tk, bd=1, relief="sunken")
        bar.pack(fill="x", side="bottom")
        self._summary = tk.Label(bar, anchor="e", text="")
        self._summary.pack(side="right", padx=4)
        self._status = tk.Label(bar, anchor="w", text="Ready")
        self._status.pack(side="left", fill="x", expand=True, padx=4)

    def _bind_keys(self) -> None:
        # Text keys go through the ROM-derived host map; RETURN/BackSpace
        # map to their Aquarius keys; Ctrl+letter holds the Aquarius CTRL
        # key.  [C 2026-12-20] keys go through the model's key queue
        # (AquariusApp.key_down/key_up), which holds each key long enough
        # for the ROM and queues keys typed while another is going in;
        # the old single "pending release" slot lost fast keystrokes and
        # could leave keys stuck down.
        def on_key(ev):
            ch = ev.char
            if len(ch) != 1:
                return
            ctrl = False
            if 1 <= ord(ch) <= 26 and ch not in "\r\b\t":
                ch, ctrl = chr(ord(ch) + 96), True
            if self.app.key_down(ch, ctrl):
                self._held[ev.keycode] = ch

        def on_release(ev):
            ch = self._held.pop(ev.keycode, None)
            if ch is not None:
                self.app.key_up(ch)

        self.tk.bind("<KeyPress>", on_key)
        self.tk.bind("<KeyRelease>", on_release)
        self.tk.bind("<FocusOut>", lambda ev: self._release_all())
        self.tk.bind("<F10>", lambda ev: (self._toggle_pause(), "break")[1])
        self.tk.bind("<F9>", lambda ev: (self._toggle_fast(), "break")[1])

    def _release_all(self) -> None:
        """Let go of every key (window lost focus: no stuck keys)."""
        self._held.clear()
        self.app.release_keys()

    # ---- messages -----------------------------------------------------------------
    def set_status(self, text: str) -> None:
        self._status.config(text=text)

    def _error(self, title: str, text: str) -> None:
        self._mb.showerror(title, text, parent=self.tk)

    def _text_window(self, title: str, text: str) -> None:
        tk = self._tk
        win = tk.Toplevel(self.tk)
        win.title(title)
        win.transient(self.tk)
        body = tk.Text(win, wrap="word", width=72,
                       height=min(32, text.count("\n") + 2),
                       padx=12, pady=10, relief="flat",
                       background=self.tk.cget("background"))
        body.insert("1.0", text)
        body.config(state="disabled")
        body.pack(fill="both", expand=True)
        close = tk.Button(win, text="Close", width=10, command=win.destroy)
        close.pack(pady=(0, 10))
        close.focus_set()
        win.bind("<Escape>", lambda ev: win.destroy())
        win.bind("<Return>", lambda ev: win.destroy())

    def _show_help(self):
        self._text_window("Getting started", GETTING_STARTED.format(
            paste=self._accel("Mod+V")[0]))

    def _show_keys(self):
        rows = [
            ("Getting started", "F1"),
            ("Start BASIC", "F2"),
            ("Reset", "F5"),
            ("Fast (x1 / x5)", "F9"),
            ("Pause / continue", "F10"),
            ("Save screenshot", "F12"),
            ("Paste text", self._accel("Mod+V")[0]),
            ("Copy screen text", self._accel("Mod+C")[0]),
            ("Stop typing", "Esc"),
            ("Insert tape", self._accel("Mod+O")[0]),
            ("Save snapshot", self._accel("Mod+S")[0]),
            ("Load snapshot", self._accel("Mod+L")[0]),
            ("Aquarius CTRL key", "Ctrl + letter"),
        ]
        text = "\n".join(f"  {a:<24}{b}" for a, b in rows)
        self._text_window("Keyboard shortcuts",
                          "Emulator shortcuts\n\n" + text + "\n\n"
                          "Everything else you type goes to the Aquarius.")

    def _show_about(self):
        self._mb.showinfo("About", ABOUT, parent=self.tk)

    # ---- dialogs ------------------------------------------------------------------
    def _ask_open(self, kind, title, filetypes):
        p = self._fd.askopenfilename(parent=self.tk, title=title,
                                     filetypes=filetypes,
                                     initialdir=self._last_dir.get(kind))
        if p:
            self._last_dir[kind] = str(pathlib.Path(p).parent)
        return p

    def _ask_save(self, kind, title, filetypes, ext, name):
        p = self._fd.asksaveasfilename(parent=self.tk, title=title,
                                       filetypes=filetypes,
                                       defaultextension=ext,
                                       initialfile=name,
                                       initialdir=self._last_dir.get(kind))
        if p:
            self._last_dir[kind] = str(pathlib.Path(p).parent)
        return p

    # ---- commands -----------------------------------------------------------------
    def _load_roms(self):
        # Stage 8: ROMs can be loaded (and verified) at runtime; this is
        # the documented way out of the no-ROM shell.
        d = self._fd.askdirectory(parent=self.tk,
                                  title="Choose the folder with your ROM files")
        if d:
            try:
                # [C 2026-12-15] pick the variant the folder holds, so
                # loading real ROMs works while synth24 is running
                variant = detect_rom_variant(d, self.app.rom_variant)
                self.app.reconfigure_roms(d, rom_variant=variant)
                self._sync_menus()
                self.set_status(f"{self.app.rom_name()} checked and loaded")
            except (RomError, FileNotFoundError) as e:
                self._error("Couldn't use that ROM folder",
                            "The folder needs your own Aquarius ROM dumps "
                            "(aq.u2 and aq2.u5), and they must match the "
                            "known-good checksums.\n\nDetails: " + str(e))

    def _use_synth_rom(self):
        # [C 2026-11-29] Stage 9: switch the running app to the synthetic
        # ROM variant (synth.u2 + synth2.u5) from the ROM directory.
        d = self.app.rom_dir if getattr(self.app, "rom_dir", None) else None
        if d is None:
            d = self._fd.askdirectory(parent=self.tk,
                                      title="Folder with decoded ROMs")
        if d:
            try:
                self.app.reconfigure_roms(d, rom_variant="synth")
                self._sync_menus()
                self.set_status("Synthetic ROM loaded")
            except (RomError, FileNotFoundError) as e:
                self._error("Synthetic ROM not available", str(e))

    def _use_builtin_rom(self):
        try:
            self.app.reconfigure_roms(self._builtin_rom_dir,
                                      rom_variant="synth24")
            self._sync_menus()
            self.set_status("Built-in ROM: press F2 (or type CALL A000) "
                            "for BASIC")
        except (RomError, FileNotFoundError) as e:
            self._error("Built-in ROM not available", str(e))

    def _quit(self):
        if self._on_close is not None:
            self._on_close(self.app, self.scale)
        self.tk.destroy()

    def _mount_cart(self):
        p = self._ask_open("cart", "Insert cartridge", CART_TYPES)
        if not p:
            return
        try:
            data = pathlib.Path(p).read_bytes()
        except OSError as e:
            self._error("Couldn't read the cartridge", str(e))
            return
        if not data or len(data) > 16384:
            self._error("Not a cartridge image",
                        f"{pathlib.Path(p).name} is {len(data)} bytes; an "
                        "Aquarius cartridge image is 1 to 16 KB.")
            return
        self.app.mount_cart(data)
        self.set_status(f"Cartridge inserted: {pathlib.Path(p).name} "
                        "(machine restarted)")

    def _eject_cart(self):
        if self.app.cart is None:
            self.set_status("No cartridge to remove")
            return
        self.app.mount_cart(None)
        self.set_status("Cartridge removed (machine restarted)")

    def _insert_tape(self):
        p = self._ask_open("tape", "Insert tape", TAPE_TYPES)
        if p:
            try:
                name = self.app.insert_caq(pathlib.Path(p).read_bytes())
                self.set_status(f"Tape {name.strip() or pathlib.Path(p).name}"
                                " inserted: type CLOAD and press Return")
            except (ValueError, OSError) as e:
                self._error("Not an Aquarius tape",
                            f"{pathlib.Path(p).name} could not be read as a "
                            f".CAQ tape.\n\nDetails: {e}")

    def _save_tape(self):
        try:
            data = self.app.record_caq()
        except ValueError:
            self._error("Nothing recorded yet",
                        'Nothing has been saved to tape yet. Type CSAVE '
                        '"NAME" and press Return, wait for the prompt, then '
                        "use this command to keep the recording.")
            return
        p = self._ask_save("tape", "Save recorded tape", TAPE_TYPES, ".caq",
                           "recording.caq")
        if p:
            pathlib.Path(p).write_bytes(data)
            self.set_status(f"Tape saved: {pathlib.Path(p).name}")

    def _screenshot(self):
        p = self._ask_save("shot", "Save screenshot", PNG_TYPES, ".png",
                           time.strftime("aquarius-%Y%m%d-%H%M%S.png"))
        if p:
            self.app.screenshot(p)
            self.set_status(f"Screenshot saved: {pathlib.Path(p).name}")

    def _save_snap(self):
        p = self._ask_save("snap", "Save snapshot", SNAP_TYPES, ".json",
                           "aquarius-snapshot.json")
        if p:
            self.app.save_snapshot(p)
            self.set_status(f"Snapshot saved: {pathlib.Path(p).name}")

    def _load_snap(self):
        p = self._ask_open("snap", "Load snapshot", SNAP_TYPES)
        if p:
            try:
                self.app.load_snapshot(p)
                self.set_status(f"Snapshot loaded: {pathlib.Path(p).name}")
            except (OSError, ValueError, KeyError, TypeError) as e:
                self._error("Couldn't load the snapshot",
                            "The file is not a snapshot of this machine "
                            "set-up. Snapshots load into the same memory "
                            "and Mini Expander settings they were saved "
                            f"with.\n\nDetails: {e}")

    def _paste(self):
        try:
            text = self.tk.clipboard_get()
        except self._tk.TclError:
            self.set_status("The clipboard has no text to paste")
            return
        self._type(text, "clipboard")

    def _type_file(self):
        p = self._ask_open("text", "Type in a BASIC listing", TEXT_TYPES)
        if p:
            try:
                text = pathlib.Path(p).read_text(errors="replace")
            except OSError as e:
                self._error("Couldn't read the file", str(e))
                return
            self._type(text, pathlib.Path(p).name)

    def _type(self, text, source):
        if self.app.paused:
            self._set_paused(False)
        queued, skipped = self.app.type_text(text)
        msg = f"Typing {queued} characters from the {source}" \
            if source == "clipboard" else f"Typing in {source}"
        if skipped:
            msg += f" ({skipped} with no Aquarius key left out)"
        self.set_status(msg + "... Esc stops")

    def _stop_typing(self):
        if self.app.typing:
            self.app.cancel_typing()
            self.set_status("Typing stopped")

    def _copy_screen(self):
        self.tk.clipboard_clear()
        self.tk.clipboard_append(self.app.screen_as_text())
        self.set_status("Screen text copied to the clipboard")

    def _start_basic(self):
        if self.app.start_basic():
            if self.app.paused:
                self._set_paused(False)
            self.set_status("Starting BASIC...")
        else:
            self.set_status("Start BASIC is for the built-in ROM; with an "
                            "Aquarius ROM, press Return at the title screen")

    def _set_ram(self, kb):
        self.app.reconfigure(ram_pack_kb=kb)
        self.set_status("Machine restarted with "
                        + (f"a {kb} KB RAM pack" if kb else "no RAM pack"))

    def _set_mini(self):
        on = self._mini_var.get()
        self.app.reconfigure(mini_expander=on)
        self.set_status("Machine restarted "
                        + ("with" if on else "without") + " the Mini Expander")

    def _sync_menus(self):
        self._ram_var.set(self.app.ram_pack_kb)
        self._mini_var.set(self.app.mini_expander)
        self._pause_var.set(self.app.paused)
        self._turbo_var.set(self.app.turbo)

    def _reset(self):
        self._held.clear()
        self.app.reset()
        self.set_status("Machine reset")

    def _set_paused(self, paused: bool):
        self.app.paused = paused
        self._pause_var.set(paused)
        state = "normal" if paused else "hidden"
        self.canvas.itemconfigure(self._pause_box, state=state)
        self.canvas.itemconfigure(self._pause_text, state=state)
        self.set_status("Paused (F10 to continue)" if paused else "Running")
        if self._audio_sink is not None and self.app.audio is not None:
            self.app.audio.drain()

    def _toggle_pause(self):
        self._set_paused(not self.app.paused)

    def _set_turbo(self, mult: int):
        self.app.turbo = mult
        self._turbo_var.set(mult)
        self.set_status("Normal speed" if mult == 1
                        else f"Speed x{mult} (F9 for normal)")

    def _toggle_fast(self):
        self._set_turbo(1 if self.app.turbo != 1 else FAST_TURBO)

    # ---- monitor --------------------------------------------------------------
    def _monitor_window(self):
        if self._monitor is None or not self._monitor.winfo_exists():
            self._monitor = self._tk.Toplevel(self.tk)
            self._monitor.title("Monitor")
            mono = "Menlo" if self._aqua else "TkFixedFont"
            self._mon_text = self._tk.Text(self._monitor, font=(mono, 10),
                                           width=72, height=28)
            self._mon_text.pack(fill="both", expand=True)
        else:
            self._monitor.lift()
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
        top = self._mon_text.yview()[0]
        self._mon_text.delete("1.0", "end")
        self._mon_text.insert("end", regs + code + "\n\nRAM $3000:\n" + dump)
        self._mon_text.yview_moveto(top)

    # ---- loop --------------------------------------------------------------------
    def _update_summary(self):
        s = self.app.summary()
        if s != self._last_summary:
            self._last_summary = s
            self._summary.config(text=s)
            title = "Mattel Aquarius"
            if self.app.paused:
                title += " (paused)"
            self.tk.title(title)
        if self.app.paused != self._pause_var.get():
            self._set_paused(self.app.paused)

    def _tick(self):
        # [C 2026-12-15] schedule against a deadline: the old fixed
        # after(TICK_MS) came *after* the frame's own work, so each
        # frame cost work + 17 ms and the machine ran well below 60 Hz.
        now = time.perf_counter()
        if self._next_frame is None or now - self._next_frame > 0.25:
            self._next_frame = now          # first frame, or resync after a stall
        self._next_frame += 1.0 / FRAME_HZ
        was_typing = self.app.typing
        self.app.tick(1)
        if was_typing and not self.app.typing:
            self.set_status("Finished typing")
        if self._audio_sink is not None and self.app.audio is not None:
            self._audio_sink.play(self.app.audio.drain())
        self._draw()
        self._frame_count += 1
        if self._monitor is not None and \
                self._frame_count % MONITOR_EVERY == 0:
            self._update_monitor()
        self._update_summary()
        delay = self._next_frame - time.perf_counter()
        self.tk.after(max(1, int(delay * 1000)), self._tick)

    def run(self) -> None:
        self.tk.focus_force()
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
    parser.add_argument("--scale", type=int, default=SCALE,
                        choices=SCALE_CHOICES, help="window zoom")
    args = parser.parse_args(argv)
    try:
        app = AquariusApp.from_directory(
            args.rom_dir, ram_pack_kb=args.ram_pack,
            mini_expander=args.mini_expander, rom_variant=args.rom_variant)
        note = f"{app.rom_name()} loaded from {args.rom_dir}"
    except (RomError, FileNotFoundError) as e:
        # [C] Stage 8 (design-spec §8 TBD #4): fall back to the
        # documented no-ROM shell instead of refusing to start; ROMs
        # can be loaded at runtime via File > Load ROM folder.
        print(f"note: {e}\nstarting in no-ROM shell mode", file=sys.stderr)
        app = AquariusApp(None, None, ram_pack_kb=args.ram_pack,
                         mini_expander=args.mini_expander, no_rom=True)
        note = "No ROM loaded: use File > Load ROM folder"
    win = AquariusWindow(app, scale=args.scale)
    win.set_status(note)
    win.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
