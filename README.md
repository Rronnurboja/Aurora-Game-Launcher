# Aurora Game Launcher

A native Linux game launcher built with **Python**, **GTK 4** and **libadwaita**.
Aurora keeps a local library of your games and launches them through native
binaries, Wine, Proton, or a custom command. It also includes a small but real
download queue.

## Features

- **Library** — searchable, filterable grid with generated cover art, favorites,
  playtime and "recently played" tracking.
- **Add / import games** — add a game manually or scan a folder for executables
  and `.exe` files. Games can be edited any number of times from their card or
  details page.
- **Runners** — native Linux, system Wine, Steam Proton and community builds
  (Proton GE, Wine GE, Proton CachyOS). Builds can be downloaded and installed
  from the **Runners** page; archives are SHA512-verified when the release ships
  a checksum. Each game picks its own runner, prefix, arguments and environment
  variables. GameMode and MangoHud can be layered on when installed.
- **Automatic artwork** — when a game is added or renamed, Aurora looks up a
  matching cover and wide wallpaper from Steam's public catalogue, or from
  SteamGridDB if you add a free API key. Art can also be fetched manually from
  the game's menu.
- **Details view** — metadata, launch settings, activity, wallpaper header, open
  game folder and launch logs for running games.
- **Downloads** — direct-URL downloads with a concurrency limit, pause/resume,
  cancel, progress and speed reporting.
- **Settings** — color scheme, paths, runner overrides, detection status and
  launcher options. Settings and the library live in standard XDG locations.

## Requirements

- Python 3.11+
- PyGObject with GTK 4 and libadwaita 1
- `Pillow` for artwork and `requests` for downloads
- Optional but supported: `wine`, a Proton install, `gamemoderun`, `mangohud`

On Arch/CachyOS:

```bash
sudo pacman -S python python-gobject gtk4 libadwaita python-pillow python-requests
```

On Debian/Ubuntu:

```bash
sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 \
                 python3-pil python3-requests
```

## Install (one command)

After this repo is on GitHub, users can install with:

```bash
curl -fsSL https://raw.githubusercontent.com/Rronnurboja/Aurora-Game-Launcher/main/install.sh | bash
```

Or download `install.sh` from the repo and run:

```bash
bash install.sh
```

This installs the app to `~/.local/share/aurora-game-launcher`, adds the `aurora-launcher` command (and `aurora` alias) to `~/.local/bin`, and installs desktop/icon files.

> Note: GTK4/libadwaita are system packages (they vary by distro), so the installer checks for them and prints the exact install command if anything is missing.

## Running from source

```bash
./run.sh
# or
python3 -m aurora_launcher.main --debug
```

Useful flags: `--version`, `--add-game`, `--debug`.
Shortcuts: `Ctrl+N` add a game, `Ctrl+F` search, `Ctrl+Q` quit.

## Where data is stored

| Content | Location |
| --- | --- |
| Settings | `~/.config/aurora/settings.json` |
| Library | `~/.config/aurora/games.json` |
| Icon | `~/.config/aurora/aurora-launcher.png` |
| Cover cache | `~/.cache/aurora/covers/` |
| Wallpaper cache | `~/.cache/aurora/wallpapers/` |
| Installed runners | `~/.local/share/aurora/runners/` |
| Launch logs | `~/.local/share/aurora/logs/` |
| Downloads | `~/Downloads` by default (configurable) |

`XDG_CONFIG_HOME`, `XDG_CACHE_HOME` and `XDG_DATA_HOME` are honored.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Project layout

```
aurora_launcher/
  config.py       settings and XDG paths
  models.py       Game model
  library.py      persistent library and folder import
  runner.py       launch lifecycle and command building
  runners.py      runner discovery, catalog and installer
  downloads.py    download queue
  artwork.py      covers, wallpapers and app icon
  app.py          Gtk.Application, actions, styling
  ui/             views, dialogs, cards, helpers
  resources/      CSS
data/             desktop entry and appdata
tests/            unit tests for the backend
```

## Notes

Aurora is a launcher for games you already own. It does not ship game content or
circumvent store DRM. Store account integrations are intentionally out of scope
for this first release; the library is fully local and portable as JSON.
Custom commands and launch arguments are parsed as an argument vector (shell
quoting works), not executed through a shell — use a `.sh` file if you need
shell operators such as `&&`.

Community runners are downloaded from the projects' own GitHub releases and
installed under `~/.local/share/aurora/runners`; no launcher account is needed.
Automatic artwork uses Steam's public store search (no key) or an optional
SteamGridDB API key, which is stored only in your local settings file.

Licensed under GPL-3.0-or-later.
