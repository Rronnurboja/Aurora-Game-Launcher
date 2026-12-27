# Aurora Game Launcher

A native Linux game launcher built with **Python**, **GTK 4** and **libadwaita**.
Aurora keeps a local library of the games you own and launches them through native
binaries, Wine, Proton, or a custom command. It also includes a real download queue.
No store account or login is required.

## Features

- **Library** — searchable, filterable grid with generated cover art, favorites,
  playtime and “recently played” tracking.
- **Add / import games** — add a game manually or scan a folder for executables
  and `.exe` files. Games stay editable from their card or details page.
- **Runners** — native Linux, system Wine, Steam Proton and community builds
  (Proton GE, Wine GE, Proton CachyOS). Community builds can be downloaded and
  installed from the **Runners** page. Each game has its own runner, prefix,
  arguments and environment variables. GameMode and MangoHud can be layered on
  when installed.
- **Automatic artwork** — looks up matching covers and wallpapers from Steam’s
  public store search, or from SteamGridDB if you add a free API key. Art can
  also be fetched manually from the game menu.
- **Details view** — metadata, launch settings, activity, wallpaper header, open
  game folder and live launch logs.
- **Downloads** — direct-URL downloads with pause/resume, cancel, progress and
  speed reporting.
- **Settings** — color scheme, paths, runner overrides, detection status and
  launcher options. Settings and the library live in standard XDG locations.

## Screenshots

<img width="1920" height="1080" alt="Aurora pic 1" src="https://github.com/user-attachments/assets/8f0bb982-3c28-48e3-9445-03684e61fa10" />

<img width="1216" height="793" alt="Aurora pic 2" src="https://github.com/user-attachments/assets/292231eb-95d3-491c-bc2a-078f23efd92f" />

## Requirements

| Dependency | Why it is needed | Installed by `install.sh`? |
| --- | --- | --- |
| **Python 3.11+** | Runs Aurora | No — must be on your system |
| **PyGObject** (`gi`) | Python bindings for GTK/libadwaita | No — system package |
| **GTK 4** + typelibs (`Gtk-4.0`) | The user interface | No — system package |
| **libadwaita 1** + typelibs (`Adw-1`) | Widgets and theming | No — system package |
| **Pillow** | Generates covers, wallpapers and the app icon | Yes, via `pip --user` if missing |
| **requests** | Downloads and artwork lookups | Yes, via `pip --user` if missing |
| **git** | The installer downloads/updates the app with `git clone` | No — must be on your system |
| **curl** | Only needed for the one-line install command | No — must be on your system |

GTK4/libadwaita are system libraries and differ per distribution, so the
installer checks for them and prints the exact command below if they are missing.

### Install dependencies once

**Arch / CachyOS / Manjaro**

```bash
sudo pacman -S python python-gobject gtk4 libadwaita python-pillow python-requests git curl
```

**Debian 12+ / Ubuntu 24.04+**

```bash
sudo apt install python3 python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 \
                 python3-pil python3-requests git curl
```

**Fedora**

```bash
sudo dnf install python3 python3-gobject gtk4 libadwaita python3-pillow python3-requests git curl
```

Optional extras, only if you use them: `wine`, a Proton install, `gamemoderun`
and `mangohud`. Community runners are downloaded by Aurora itself.

## Install

After this repo is public, install with one command:

```bash
curl -fsSL https://raw.githubusercontent.com/Rronnurboja/Aurora-Game-Launcher/main/install.sh | bash
```

Or download `install.sh` from the repo and run one file:

```bash
bash install.sh
```

> If your GitHub repo is named something other than `AuroraLauncher` (for example
> `Aurora-Game-Launcher`), replace `AuroraLauncher` in the URL above with your
> actual repo name. The branch must be `main`.

The installer:

- downloads the app to `~/.local/share/aurora-game-launcher`
- adds **`aurora-launcher`** to `~/.local/bin`, plus an **`aurora`** alias
- installs the desktop entry, AppStream metadata and icons so Aurora appears in
  your application menu
- updates an existing install when you rerun it

Open the app with either command:

```bash
aurora
# or
aurora-launcher
```

If `~/.local/bin` is not in your `PATH`, the installer prints the line to add to
your shell profile:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

You can then also launch Aurora from your desktop’s application menu.

## Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+N` | Add a game |
| `Ctrl+F` | Search the library |
| `Ctrl+Q` | Quit |

Useful flags: `aurora --version`, `aurora --add-game`, `aurora --debug`.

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

## Project layout

```
aurora_launcher/   application source (ui/ and resources/ included)
data/              desktop entry, AppStream metadata and icons
install.sh         one-command installer
```

## Notes

Aurora is a launcher for games you already own. It does not ship game content or
circumvent store DRM. Store account integrations are intentionally out of scope;
the library is fully local and portable as JSON.

Custom commands and launch arguments are parsed as an argument vector (shell
quoting works), not executed through a shell — use a `.sh` file if you need
operators such as `&&`.

Community runners are downloaded from their projects’ own GitHub releases and
installed under `~/.local/share/aurora/runners`; no launcher account is needed.
Automatic artwork uses Steam’s public store search (no key) or an optional
SteamGridDB API key, which is stored only in your local settings file.

Licensed under GPL-3.0-or-later.
