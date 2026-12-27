"""Application metadata and persistent settings.

All paths are resolved lazily so tests can point the app at a temporary
XDG environment simply by setting environment variables before use.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_ID = "io.github.Rronnurboja.Aurora-Game-Launcher"
APP_NAME = "Aurora Game Launcher"
VERSION = "0.1.0"


def config_home() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "aurora"


def data_home() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "aurora"


def cache_home() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "aurora"


def steam_root() -> str:
    """Best-effort detection of the main Steam installation."""
    candidates = [
        Path.home() / ".steam" / "steam",
        Path.home() / ".local" / "share" / "Steam",
        Path.home() / ".steam" / "root",
    ]
    for candidate in candidates:
        if candidate.is_dir():
            return str(candidate)
    return str(Path.home() / ".steam" / "steam")


@dataclass
class Settings:
    theme: str = "system"  # system | light | dark
    library_path: str = field(default_factory=lambda: str(Path.home() / "Games"))
    downloads_dir: str = field(default_factory=lambda: str(Path.home() / "Downloads"))
    wine_path: str = ""  # empty means auto-detect
    proton_path: str = ""  # empty means auto-detect first available
    prefix_path: str = field(default_factory=lambda: str(Path.home() / ".wine"))
    steam_path: str = field(default_factory=steam_root)
    runner_dir: str = field(default_factory=lambda: str(data_home() / "runners"))
    auto_fetch_art: bool = True
    cover_source: str = "steam"  # steam | sgdb
    steamgriddb_key: str = ""
    use_gamemode: bool = True
    use_mangohud: bool = False
    max_parallel_downloads: int = 3
    show_hidden: bool = False

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in known})


class SettingsStore:
    """Reads and writes settings.json atomically enough for a desktop app."""

    def __init__(self) -> None:
        self.path = config_home() / "settings.json"
        self.settings = self.load()

    def load(self) -> Settings:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return Settings.from_dict(raw)
        except (OSError, ValueError):
            pass
        return Settings()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.settings.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def update(self, **changes) -> Settings:
        for key, value in changes.items():
            if not hasattr(self.settings, key):
                raise KeyError(f"Unknown setting: {key}")
            setattr(self.settings, key, value)
        self.save()
        return self.settings
