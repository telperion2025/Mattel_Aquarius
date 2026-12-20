"""Desktop-app entry point for the Aquarius emulator (packaging, 1.1).

`python -m aquarius.frontend_tk` is the developer entry point: it reads
ROMs from a directory relative to the working directory and defaults to
the user-supplied S1 ROM.  This module is what the packaged app (and
`python -m aquarius.app`) runs instead:

  - It boots the project's own clean-room synth24 ROM out of the box,
    with a 16 KB RAM pack fitted, so a fresh install reaches the monitor
    prompt (CALL A000 for BASIC) with nothing to configure.  The ROM is
    the only binary the project distributes; it is shipped as
    synth/dist/*.b64 and decoded into the per-user data folder.
  - It never ships or looks for Mattel ROMs on its own.  A user who
    loads their own ROM directory (File > Load ROM folder) has that
    choice remembered in a per-user settings file, together with the
    RAM pack and Mini Expander settings.
  - `--self-test` boots the built-in ROM headless, enters BASIC and
    checks the screen, so CI can smoke-test a frozen build without a
    display.

[C 2026-12-15] original work.
"""

import argparse
import base64
import hashlib
import json
import os
import pathlib
import sys

APP_NAME = "Aquarius"
SETTINGS_FILE = "settings.json"
BUILTIN_DIR = "builtin-rom"
BUILTIN_VARIANT = "synth24"
DEFAULT_RAM_PACK_KB = 16
DEFAULT_SCALE = 3
SCALE_CHOICES = (1, 2, 3, 4)

# The clean-room images decoded into the built-in ROM folder.
_BUILTIN_FILES = ("synth24.u2", "synth2.u5", "synth.u2")


def resource_root() -> pathlib.Path:
    """Where bundled read-only files live (repo root, or the frozen bundle)."""
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return pathlib.Path(frozen)
    return pathlib.Path(__file__).resolve().parent.parent


def data_dir() -> pathlib.Path:
    """Per-user folder for settings and the decoded built-in ROM.

    AQUARIUS_DATA_DIR overrides it (tests, portable installs).
    """
    override = os.environ.get("AQUARIUS_DATA_DIR")
    if override:
        return pathlib.Path(override)
    home = pathlib.Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / APP_NAME
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA")
        return (pathlib.Path(base) if base else home) / APP_NAME
    base = os.environ.get("XDG_DATA_HOME")
    return (pathlib.Path(base) if base else home / ".local" / "share") \
        / APP_NAME.lower()


# ---- built-in ROM -------------------------------------------------------
def builtin_rom_dir(root: pathlib.Path = None,
                    data: pathlib.Path = None) -> pathlib.Path:
    """Decode the shipped synth/dist/*.b64 images into the data folder.

    Files are rewritten only when missing or different, so an app update
    that ships a new ROM replaces the old decoded copy.  Returns the
    folder; the caller verifies the images against the manifest.
    """
    root = resource_root() if root is None else pathlib.Path(root)
    data = data_dir() if data is None else pathlib.Path(data)
    out = data / BUILTIN_DIR
    out.mkdir(parents=True, exist_ok=True)
    for name in _BUILTIN_FILES:
        src = root / "synth" / "dist" / (name + ".b64")
        if not src.exists():
            continue
        raw = base64.b64decode(src.read_bytes())
        dst = out / name
        if (not dst.exists() or hashlib.md5(dst.read_bytes()).digest()
                != hashlib.md5(raw).digest()):
            dst.write_bytes(raw)
    return out


# ---- settings -----------------------------------------------------------
def load_settings(data: pathlib.Path = None) -> dict:
    """The saved settings, or defaults; a damaged file is ignored."""
    from .frontend_model import RAM_PACK_CHOICES, ROM_VARIANTS
    settings = {"rom_dir": None, "rom_variant": BUILTIN_VARIANT,
                "ram_pack_kb": DEFAULT_RAM_PACK_KB, "mini_expander": False,
                "scale": DEFAULT_SCALE}
    data = data_dir() if data is None else pathlib.Path(data)
    try:
        saved = json.loads((data / SETTINGS_FILE).read_text())
    except (OSError, ValueError):
        return settings
    if not isinstance(saved, dict):
        return settings
    if isinstance(saved.get("rom_dir"), str) or saved.get("rom_dir") is None:
        settings["rom_dir"] = saved.get("rom_dir")
    if saved.get("rom_variant") in ROM_VARIANTS:
        settings["rom_variant"] = saved["rom_variant"]
    if saved.get("ram_pack_kb") in RAM_PACK_CHOICES:
        settings["ram_pack_kb"] = saved["ram_pack_kb"]
    if isinstance(saved.get("mini_expander"), bool):
        settings["mini_expander"] = saved["mini_expander"]
    if saved.get("scale") in SCALE_CHOICES:
        settings["scale"] = saved["scale"]
    return settings


def settings_from_app(app, builtin: pathlib.Path,
                      scale: int = DEFAULT_SCALE) -> dict:
    """What to remember from a running app (the built-in ROM is implicit).

    `scale` is the window zoom, which lives in the window, not the app.
    """
    rom_dir = None
    if not app.no_rom and app.rom_dir is not None:
        d = pathlib.Path(app.rom_dir).resolve()
        if d != pathlib.Path(builtin).resolve():
            rom_dir = str(d)
    variant = app.rom_variant if rom_dir else BUILTIN_VARIANT
    return {"rom_dir": rom_dir, "rom_variant": variant,
            "ram_pack_kb": app.ram_pack_kb,
            "mini_expander": bool(app.mini_expander),
            "scale": scale if scale in SCALE_CHOICES else DEFAULT_SCALE}


def save_settings(settings: dict, data: pathlib.Path = None) -> None:
    data = data_dir() if data is None else pathlib.Path(data)
    data.mkdir(parents=True, exist_ok=True)
    tmp = data / (SETTINGS_FILE + ".tmp")
    tmp.write_text(json.dumps(settings, indent=2) + "\n")
    tmp.replace(data / SETTINGS_FILE)


# ---- start-up -----------------------------------------------------------
def build_app(settings: dict, builtin: pathlib.Path):
    """The app to start with, plus a note for the status bar.

    Order: the user's remembered ROM folder; else the built-in synth24;
    else (only if the bundle is damaged) the no-ROM shell.
    """
    from .frontend_model import AquariusApp, RomError
    common = {"ram_pack_kb": settings["ram_pack_kb"],
              "mini_expander": settings["mini_expander"]}
    if settings.get("rom_dir"):
        try:
            app = AquariusApp.from_directory(
                settings["rom_dir"], rom_variant=settings["rom_variant"],
                **common)
            return app, f"ROMs loaded from {settings['rom_dir']}"
        except (RomError, OSError, ValueError) as e:
            note = f"Saved ROM folder unusable ({e}); using built-in ROM"
    else:
        note = "Built-in ROM: press F2 (or type CALL A000) for BASIC"
    try:
        return AquariusApp.from_directory(
            builtin, rom_variant=BUILTIN_VARIANT, **common), note
    except (RomError, OSError, ValueError) as e:
        app = AquariusApp(None, None, no_rom=True, **common)
        return app, f"Built-in ROM unavailable ({e}); no-ROM shell"


def _type(machine, text: str, press: int = 8000, release: int = 3500):
    kb = machine.bus.keyboard
    for ch in text:
        kb.press(ch)
        for _ in range(press):
            machine.step()
        kb.release(ch)
        for _ in range(release):
            machine.step()


def self_test(builtin: pathlib.Path, out=sys.stdout) -> int:
    """Headless smoke test of the built-in ROM: monitor, BASIC, PRINT."""
    from .frontend_model import AquariusApp
    app = AquariusApp.from_directory(builtin, rom_variant=BUILTIN_VARIANT,
                                     ram_pack_kb=DEFAULT_RAM_PACK_KB)
    m = app.machine
    m.run(30)
    _type(m, "CALL A000\r")
    m.run(80)
    _type(m, "PRINT 6*7\r")
    m.run(30)
    text = m.bus.screen_text().decode("latin1")
    rows = [text[i:i + 40].rstrip() for i in range(0, len(text), 40)]
    ok = ("AQUARIUS SYNTH ROM" in text
          and any(r.strip() == "42" for r in rows))
    for r in rows:
        if r:
            print(r, file=out)
    print("self-test: " + ("PASS" if ok else "FAIL"), file=out)
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    # pygame (optional audio) prints a banner on import; not in an app
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    parser = argparse.ArgumentParser(
        prog="aquarius", description="Mattel Aquarius emulator")
    parser.add_argument("--self-test", action="store_true",
                        help="boot the built-in ROM headless and exit")
    parser.add_argument("--reset-settings", action="store_true",
                        help="forget the saved ROM folder and settings")
    args = parser.parse_args(argv)

    builtin = builtin_rom_dir()
    if args.self_test:
        return self_test(builtin)
    if args.reset_settings:
        try:
            (data_dir() / SETTINGS_FILE).unlink()
        except FileNotFoundError:
            pass
    settings = load_settings()
    app, note = build_app(settings, builtin)

    from .frontend_tk import AquariusWindow

    def on_close(a, scale=DEFAULT_SCALE):
        try:
            save_settings(settings_from_app(a, builtin, scale))
        except OSError as e:
            print(f"warning: settings not saved: {e}", file=sys.stderr)

    win = AquariusWindow(app, builtin_rom_dir=builtin, on_close=on_close,
                         scale=settings["scale"])
    win.set_status(note)
    win.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
