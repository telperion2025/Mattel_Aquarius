# Packaging the desktop app

The packaged app is a PyInstaller build of `aquarius/app.py`, the
desktop entry point.  It differs from the developer entry point
(`python -m aquarius.frontend_tk`) in three ways:

- It boots the project's own clean-room **synth24** ROM with a 16 KB
  RAM pack, so a fresh install reaches the monitor prompt with nothing
  to configure.  Type `CALL A000` for BASIC.
- Mattel ROMs, cartridges and tapes are **never bundled**.  Use
  File > Load ROM directory to point it at your own `aq.u2` + `aq2.u5`
  (or `aq_s2.u2`); the folder's variant is detected automatically and
  File > Use built-in ROM switches back.
- Your ROM folder, RAM pack and Mini Expander choices are remembered
  between runs in a per-user folder:
  - macOS: `~/Library/Application Support/Aquarius/`
  - Linux: `$XDG_DATA_HOME/aquarius/` (usually `~/.local/share/aquarius/`)

  `AQUARIUS_DATA_DIR` overrides it; `--reset-settings` forgets the
  saved settings.

## Running it from a checkout

```sh
python3 -m aquarius.app               # the app, as packaged
python3 -m aquarius.app --self-test   # headless boot + BASIC check
```

## Building

```sh
python3 -m pip install -r packaging/requirements.txt
pyinstaller --noconfirm packaging/aquarius.spec
```

Output: `dist/Aquarius.app` on macOS, `dist/Aquarius/Aquarius` on
Linux.  The build needs a Python with tkinter (python.org builds on
macOS; on Linux, a Python linked against Tk 8.6).  pygame is bundled
for audio when installed; without it the app runs silently.

Check a build without a display:

```sh
dist/Aquarius/Aquarius --self-test                         # Linux
dist/Aquarius.app/Contents/MacOS/Aquarius --self-test      # macOS
```

## Releases

`.github/workflows/package.yml` builds Linux x86_64 and macOS arm64
(Apple silicon) on every `v*` tag, self-tests each build, and attaches
`Aquarius-linux-x86_64.tar.gz` and `Aquarius-macos-arm64.zip` to a
**draft** release for review.  It can also be run by hand from the
Actions tab (artifacts only, no release).

## Licence

The bundled synthetic ROM is MIT-licensed (`synth/LICENCE`, shipped
inside the app).  Mattel ROMs are never bundled.

## Known limitations

- The macOS app is not signed or notarized.  The first launch needs
  right-click > Open (or System Settings > Privacy & Security > Open
  Anyway).  Signing needs an Apple Developer ID.
- No Intel macOS build and no Windows build (not house targets).
- No app icon yet.
- Programs that redraw the whole screen every frame run at about 90%
  of full speed under a software X server; text and BASIC run at 100%.
