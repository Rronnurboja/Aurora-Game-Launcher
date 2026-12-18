"""Persistent game library and import scanning."""

from __future__ import annotations

import json
import re
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
from gi.repository import GObject  # noqa: E402

from .config import SettingsStore, cache_home, config_home  # noqa: E402
from .models import Game  # noqa: E402


class LibraryManager(GObject.Object):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "game-added": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "game-removed": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "game-updated": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
    }

    def __init__(self, store: SettingsStore) -> None:
        super().__init__()
        self.store = store
        self.path = config_home() / "games.json"
        self.cover_dir = cache_home() / "covers"
        self._games: list[Game] = self._load()

    # -- persistence -----------------------------------------------------
    def _load(self) -> list[Game]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            entries = raw.get("games", []) if isinstance(raw, dict) else raw
            if isinstance(entries, list):
                return [Game.from_dict(item) for item in entries if isinstance(item, dict)]
        except (OSError, ValueError):
            pass
        return []

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"version": 1, "games": [game.to_dict() for game in self._games]}, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    # -- queries ----------------------------------------------------------
    @property
    def games(self) -> list[Game]:
        return list(self._games)

    def get(self, game_id: str) -> Game | None:
        return next((game for game in self._games if game.id == game_id), None)

    def query(
        self,
        text: str = "",
        category: str = "all",
        sort: str = "title",
    ) -> list[Game]:
        needle = text.strip().casefold()
        result = [
            game
            for game in self._games
            if (self.store.settings.show_hidden or not game.hidden)
            and (not needle or needle in " ".join((game.title, game.developer, game.genre)).casefold())
        ]
        if category == "favorites":
            result = [game for game in result if game.favorite]
        elif category == "windows":
            result = [game for game in result if game.runner in ("wine", "proton")]
        elif category == "linux":
            result = [game for game in result if game.runner == "native"]
        elif category == "recent":
            result = [game for game in result if game.last_played > 0]

        if sort == "recent":
            result.sort(key=lambda game: game.last_played, reverse=True)
        elif sort == "added":
            result.sort(key=lambda game: game.added, reverse=True)
        elif sort == "playtime":
            result.sort(key=lambda game: game.playtime, reverse=True)
        else:
            result.sort(key=lambda game: re.sub(r"^(the|a|an)\s+", "", game.title.casefold()))
        return result

    # -- mutations --------------------------------------------------------
    def add(self, game: Game) -> Game:
        self._games.append(game)
        self.save()
        self.emit("game-added", game.id)
        self.emit("changed")
        return game

    def update(self, game: Game) -> None:
        index = next((i for i, existing in enumerate(self._games) if existing.id == game.id), None)
        if index is None:
            self.add(game)
            return
        self._games[index] = game
        self.save()
        self.emit("game-updated", game.id)
        self.emit("changed")

    def remove(self, game_id: str) -> bool:
        game = self.get(game_id)
        if game is None:
            return False
        self._games.remove(game)
        self.save()
        self.emit("game-removed", game_id)
        self.emit("changed")
        return True

    def set_favorite(self, game_id: str, favorite: bool) -> None:
        game = self.get(game_id)
        if game:
            game.favorite = favorite
            self.update(game)

    def set_hidden(self, game_id: str, hidden: bool) -> None:
        game = self.get(game_id)
        if game:
            game.hidden = hidden
            self.update(game)

    def record_launch(self, game_id: str, seconds: int = 0) -> None:
        import time

        game = self.get(game_id)
        if not game:
            return
        game.last_played = time.time()
        game.playtime += max(0, int(seconds))
        self.update(game)

    # -- importing --------------------------------------------------------
    def import_directory(self, directory: str | Path, recursive: bool = True) -> list[Game]:
        """Find likely games in a folder and add them to the library.

        Only executable files and Windows executables are considered. Games
        already registered with the same executable are skipped.
        """
        root = Path(directory).expanduser()
        if not root.is_dir():
            return []
        depth = 4 if recursive else 1
        known = {str(Path(game.executable).expanduser()) for game in self._games if game.executable}
        candidates: list[Path] = []
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if len(path.relative_to(root).parts) > depth:
                continue
            suffix = path.suffix.lower()
            if suffix == ".exe":
                candidates.append(path)
            elif suffix in ("", ".sh", ".bin", ".x86_64", ".run"):
                if path.stat().st_mode & 0o111:
                    candidates.append(path)

        added: list[Game] = []
        for path in candidates:
            if str(path) in known:
                continue
            windows = path.suffix.lower() == ".exe"
            cover = next(
                (str(candidate) for candidate in (path.parent / "cover.jpg", path.parent / "cover.png") if candidate.is_file()),
                "",
            )
            game = Game(
                title=path.stem.replace("_", " ").replace("-", " ").strip().title(),
                executable=str(path),
                working_dir=str(path.parent),
                runner="wine" if windows else "native",
                prefix=self.store.settings.prefix_path,
                cover=cover,
                source="imported",
            )
            added.append(self.add(game))
            known.add(str(path))
        return added
