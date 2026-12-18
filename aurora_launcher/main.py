"""Command-line entry point for Aurora Game Launcher."""

from __future__ import annotations

import argparse
import sys

import gi

gi.require_version("GLib", "2.0")
from gi.repository import GLib  # noqa: E402

from .app import AuroraApplication  # noqa: E402
from .config import APP_NAME, VERSION  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="aurora-launcher", description=APP_NAME)
    parser.add_argument("--version", action="version", version=f"Aurora Game Launcher {VERSION}")
    parser.add_argument("--add-game", action="store_true", help="Open the add-game dialog on startup")
    parser.add_argument("--debug", action="store_true", help="Print extra diagnostics to stderr")
    args = parser.parse_args(argv)

    GLib.set_prgname("aurora-launcher")
    GLib.set_application_name(APP_NAME)
    if args.debug:
        print(f"Aurora Game Launcher {VERSION} (debug mode)", file=sys.stderr)

    app = AuroraApplication()
    app.open_add_on_start = args.add_game
    return app.run(sys.argv[:1])


if __name__ == "__main__":
    raise SystemExit(main())
