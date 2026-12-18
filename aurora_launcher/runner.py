"""Runner detection and game launch management."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib, GObject  # noqa: E402

from .config import SettingsStore, data_home  # noqa: E402
from .library import LibraryManager  # noqa: E402
from .models import Game  # noqa: E402
from .runners import discover_runners, find_proton_installs, resolve_runner_path  # noqa: E402
from .utils import which  # noqa: E402


@dataclass
class RunnerInfo:
    wine: str | None
    proton: list[tuple[str, str]]  # (label, proton script path)
    gamemode: str | None
    mangohud: str | None

    @property
    def summary(self) -> str:
        parts = []
        parts.append("Wine: " + (Path(self.wine).name if self.wine else "not found"))
        parts.append(f"Proton: {len(self.proton)} found")
        parts.append("Gamemode: " + ("yes" if self.gamemode else "no"))
        parts.append("MangoHud: " + ("yes" if self.mangohud else "no"))
        return " · ".join(parts)


def detect_runners(settings: SettingsStore) -> RunnerInfo:
    configured_wine = settings.settings.wine_path
    wine = (
        configured_wine
        if configured_wine and Path(configured_wine).expanduser().is_file()
        else which("wine")
    )
    return RunnerInfo(
        wine=wine,
        proton=find_proton_installs(settings),
        gamemode=which("gamemoderun"),
        mangohud=which("mangohud"),
    )


@dataclass
class _RunningGame:
    process: subprocess.Popen
    started: float
    log_path: Path
    log_file: object


class LaunchEngine(GObject.Object):
    __gsignals__ = {
        "game-launched": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "game-exited": (GObject.SignalFlags.RUN_FIRST, None, (str, int)),
        "running-changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    def __init__(self, library: LibraryManager, store: SettingsStore) -> None:
        super().__init__()
        self.library = library
        self.store = store
        self._running: dict[str, _RunningGame] = {}
        self._poll_source: int | None = None

    # -- command building -------------------------------------------------
    def build_command(self, game: Game) -> tuple[list[str], dict[str, str], str | None]:
        settings = self.store.settings
        env = os.environ.copy()
        env.update({str(k): str(v) for k, v in game.env.items()})
        env["AURORA_GAME_ID"] = game.id
        env["AURORA_GAME_TITLE"] = game.title

        if game.runner == "custom":
            command = game.command.strip() or game.executable.strip()
            if not command:
                raise ValueError("No command was configured for this game.")
            argv = shlex.split(command)
            cwd = game.working_dir or None
        else:
            executable = Path(game.executable).expanduser()
            if not game.executable or not executable.exists():
                raise ValueError(f"Executable not found: {game.executable or '(unset)'}")
            args = shlex.split(game.args) if game.args else []
            cwd = game.working_dir if game.working_dir and Path(game.working_dir).is_dir() else str(executable.parent)

            if game.runner == "native":
                argv = [str(executable), *args]
            elif game.runner == "wine":
                wine = resolve_runner_path(game, self.store)
                if not wine:
                    raise ValueError("Wine was not found. Install or set a build in Runners → Settings.")
                prefix = Path(game.prefix or settings.prefix_path).expanduser()
                prefix.parent.mkdir(parents=True, exist_ok=True)
                env["WINEPREFIX"] = str(prefix)
                argv = [wine, str(executable), *args]
            elif game.runner == "proton":
                proton = resolve_runner_path(game, self.store)
                if not proton:
                    raise ValueError("No Proton installation was found. Install a build in Runners → Settings.")
                prefix = Path(game.prefix or (Path(settings.prefix_path).parent / "aurora-proton")).expanduser()
                prefix.mkdir(parents=True, exist_ok=True)
                env["STEAM_COMPAT_DATA_PATH"] = str(prefix)
                env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(Path(settings.steam_path).expanduser())
                env.setdefault("PROTON_LOG", "0")
                # Proton builds (GE/CachyOS/Steam) ship a `proton` script that
                # expects `run <exe>`. UMU is a plain launcher (or a symlink to
                # one) and takes the executable directly.
                proton_name = Path(proton).name.lower()
                if proton_name == "proton":
                    argv = [proton, "run", str(executable), *args]
                else:
                    argv = [proton, str(executable), *args]
            else:
                raise ValueError(f"Unsupported runner: {game.runner}")

        if settings.use_gamemode and which("gamemoderun"):
            argv = ["gamemoderun", *argv]
        if settings.use_mangohud and which("mangohud"):
            argv = ["mangohud", *argv]
        return argv, env, cwd

    # -- lifecycle --------------------------------------------------------
    def is_running(self, game_id: str) -> bool:
        return game_id in self._running

    @property
    def running_ids(self) -> list[str]:
        return list(self._running)

    def log_path(self, game_id: str) -> Path | None:
        entry = self._running.get(game_id)
        return entry.log_path if entry else None

    def open_log(self, game_id: str) -> None:
        path = self.log_path(game_id)
        if path:
            Gio.AppInfo.launch_default_for_uri(path.as_uri(), None)

    def launch(self, game: Game) -> None:
        if game.id in self._running:
            return
        argv, env, cwd = self.build_command(game)
        log_dir = data_home() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / f"{game.id}-{int(time.time())}.log"
        log_file = log_path.open("w", encoding="utf-8", errors="replace")
        log_file.write(f"$ {' '.join(shlex.quote(part) for part in argv)}\n\n")
        log_file.flush()
        launch_argv = argv
        launch_cwd = cwd
        launch_env = env
        # Flatpak: app can't directly execute host Wine/Proton/games; use host-spawn.
        if os.environ.get("FLATPAK_ID") and shutil.which("flatpak-spawn"):
            env_args = []
            for key, value in (env or os.environ).items():
                if key in {"PATH", "HOME", "USER", "PWD"}:
                    continue
                env_args.extend([f"--env={key}={value}"])
            launch_argv = [
                "flatpak-spawn",
                "--host",
                *( [f"--directory={cwd}"] if cwd else [] ),
                *env_args,
                *argv,
            ]
            launch_cwd = None
            launch_env = None

        process = subprocess.Popen(
            launch_argv,
            cwd=launch_cwd,
            env=launch_env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )
        self._running[game.id] = _RunningGame(process, time.time(), log_path, log_file)
        self.library.record_launch(game.id)
        self.emit("game-launched", game.id)
        self.emit("running-changed")
        if self._poll_source is None:
            self._poll_source = GLib.timeout_add_seconds(1, self._poll)

    def stop(self, game_id: str) -> bool:
        entry = self._running.get(game_id)
        if not entry:
            return False
        entry.process.terminate()
        return True

    def stop_all(self) -> None:
        for game_id in list(self._running):
            self.stop(game_id)

    def _poll(self) -> bool:
        for game_id, entry in list(self._running.items()):
            code = entry.process.poll()
            if code is None:
                continue
            duration = max(0, int(time.time() - entry.started))
            self.library.record_launch(game_id, duration)
            try:
                entry.log_file.write(f"\n[exited with code {code}]\n")
                entry.log_file.close()
            except OSError:
                pass
            del self._running[game_id]
            self.emit("game-exited", game_id, code)
            self.emit("running-changed")
        if self._running:
            return True
        self._poll_source = None
        return False
