"""Data model for a game in the Aurora library."""

from __future__ import annotations

import shlex
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

RUNNERS = ("wine", "proton", "native", "custom")
RUNNER_LABELS = {
    "wine": "Wine",
    "proton": "Proton",
    "native": "Native Linux",
    "custom": "Custom command",
}


@dataclass
class Game:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    title: str = ""
    executable: str = ""
    working_dir: str = ""
    args: str = ""
    runner: str = "wine"
    runner_id: str = ""
    runner_path: str = ""
    prefix: str = ""
    command: str = ""
    cover: str = ""
    wallpaper: str = ""
    description: str = ""
    developer: str = ""
    genre: str = ""
    release_date: str = ""
    source: str = "local"
    favorite: bool = False
    hidden: bool = False
    env: dict[str, str] = field(default_factory=dict)
    last_played: float = 0.0
    playtime: int = 0  # seconds
    added: float = field(default_factory=time.time)

    @property
    def exists(self) -> bool:
        if self.runner == "custom":
            return bool(self.command.strip())
        return bool(self.executable) and Path(self.executable).expanduser().exists()

    @property
    def runner_label(self) -> str:
        known = {
            "proton-ge": "Proton GE",
            "wine-ge": "Wine GE",
            "proton-cachyos": "Proton CachyOS",
        }
        runner_id = self.runner_id.split("@", 1)[0]
        if runner_id in known:
            return known[runner_id]
        if runner_id.startswith("steam:"):
            return runner_id.split(":", 1)[1]
        return RUNNER_LABELS.get(self.runner, self.runner.title())

    @property
    def path(self) -> Path | None:
        if self.executable:
            return Path(self.executable).expanduser()
        return None

    def launch_argv(self) -> list[str]:
        """Preview the game arguments only (used by the details view)."""
        try:
            return shlex.split(self.args)
        except ValueError:
            return self.args.split()

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Game":
        known = {f.name for f in cls.__dataclass_fields__.values()}
        clean = {k: v for k, v in data.items() if k in known}
        if not clean.get("id"):
            clean["id"] = uuid.uuid4().hex
        if clean.get("runner") not in RUNNERS:
            clean["runner"] = "wine"
        if not isinstance(clean.get("env"), dict):
            clean["env"] = {}
        return cls(**clean)
