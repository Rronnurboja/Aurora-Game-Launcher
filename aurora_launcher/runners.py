"""Runner discovery, version catalog and installation of Wine/Proton builds."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import platform
import shutil
import tarfile
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

import gi
import requests

gi.require_version("GLib", "2.0")
gi.require_version("Gio", "2.0")
from gi.repository import GLib, GObject  # noqa: E402

from .config import SettingsStore  # noqa: E402
from .models import Game  # noqa: E402
from .utils import which  # noqa: E402

GITHUB_API = "https://api.github.com/repos"
USER_AGENT = "AuroraLauncher/0.1"


@dataclass
class RunnerDefinition:
    id: str
    name: str
    kind: str  # wine | proton
    repo: str
    asset_patterns: tuple[str, ...]
    description: str
    homepage: str


DEFINITIONS: dict[str, RunnerDefinition] = {
    "proton-ge": RunnerDefinition(
        id="proton-ge",
        name="Proton GE",
        kind="proton",
        repo="GloriousEggroll/proton-ge-custom",
        asset_patterns=("*x86_64.tar.gz", "*aarch64.tar.gz", "*arm64.tar.gz"),
        description="Community Proton build with extra media and game fixes.",
        homepage="https://github.com/GloriousEggroll/proton-ge-custom",
    ),
    "wine-ge": RunnerDefinition(
        id="wine-ge",
        name="Wine GE",
        kind="wine",
        repo="GloriousEggroll/wine-ge-custom",
        asset_patterns=("*x86_64.tar.xz",),
        description="Self-contained Wine build with gaming patches, no system Wine needed.",
        homepage="https://github.com/GloriousEggroll/wine-ge-custom",
    ),
    "proton-cachyos": RunnerDefinition(
        id="proton-cachyos",
        name="Proton CachyOS",
        kind="proton",
        repo="CachyOS/proton-cachyos",
        asset_patterns=("*x86_64.tar.xz", "*arm64.tar.xz"),
        description="Optimized Proton build from the CachyOS project.",
        homepage="https://github.com/CachyOS/proton-cachyos",
    ),
}


@dataclass
class RunnerEntry:
    id: str
    name: str
    kind: str
    path: str
    source: str  # system | steam | installed | custom
    version: str = ""

    @property
    def display_name(self) -> str:
        return f"{self.name} {self.version}".strip() if self.version else self.name


def arch_tokens() -> tuple[str, ...]:
    machine = platform.machine().lower()
    if machine in ("x86_64", "amd64"):
        return ("x86_64", "amd64")
    if machine in ("aarch64", "arm64"):
        return ("aarch64", "arm64")
    return (machine,)


def find_proton_installs(store: SettingsStore) -> list[tuple[str, str]]:
    """Find Proton installations bundled with Steam or UMU."""
    roots = [
        Path(store.settings.steam_path).expanduser() / "steamapps" / "common",
        Path.home() / ".steam" / "steam" / "steamapps" / "common",
        Path.home() / ".local" / "share" / "Steam" / "steamapps" / "common",
        Path.home() / "Games" / "umu",
    ]
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for root in roots:
        if not root.is_dir():
            continue
        for entry in sorted(root.iterdir()):
            if not entry.name.lower().startswith(("proton", "umu-proton")):
                continue
            script = entry / "proton"
            if script.is_file() and os.access(script, os.X_OK):
                key = str(script)
                if key not in seen:
                    seen.add(key)
                    found.append((entry.name, key))
    return found


def installed_manifests(store: SettingsStore) -> list[dict]:
    root = Path(store.settings.runner_dir).expanduser()
    manifests: list[dict] = []
    for path in sorted(root.glob("*/*/manifest.json")):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(manifest, dict) and manifest.get("path") and Path(manifest["path"]).exists():
            manifests.append(manifest)
    return manifests


def discover_runners(store: SettingsStore) -> list[RunnerEntry]:
    entries: list[RunnerEntry] = []
    wine = store.settings.wine_path or which("wine")
    if wine and Path(wine).expanduser().exists():
        entries.append(RunnerEntry("wine-system", "Wine (system)", "wine", str(Path(wine).expanduser()), "system"))
    for name, path in find_proton_installs(store):
        entries.append(RunnerEntry(f"steam:{name}", name.replace("Proton ", "Proton "), "proton", path, "steam"))
    for manifest in installed_manifests(store):
        entries.append(
            RunnerEntry(
                manifest.get("id", "installed"),
                manifest.get("name", "Installed runner"),
                manifest.get("kind", "proton"),
                manifest["path"],
                "installed",
                manifest.get("version", ""),
            )
        )
    umu = which("umu-run")
    if umu and Path(umu).exists():
        entries.append(RunnerEntry("umu-run", "UMU Launcher", "proton", umu, "system"))
    for kind, configured, name in (
        ("wine", store.settings.wine_path, "Custom Wine"),
        ("proton", store.settings.proton_path, "Custom Proton"),
    ):
        if configured and Path(configured).expanduser().exists():
            path = str(Path(configured).expanduser())
            if not any(entry.path == path for entry in entries):
                entries.append(RunnerEntry(f"custom:{kind}", name, kind, path, "custom"))
    return entries


def runner_choices(store: SettingsStore) -> list[tuple[str, str, str, str]]:
    """Choices for the game form: (kind, runner_id, path, label)."""
    choices = [
        ("native", "", "", "Native Linux"),
        ("custom", "", "", "Custom command"),
    ]
    seen_paths: set[str] = set()
    seen_ids: set[str] = set()
    for entry in discover_runners(store):
        suffix = " (Steam)" if entry.source == "steam" else ""
        choice_id = f"{entry.id}@{entry.version}" if entry.version else entry.id
        dedupe_key = entry.path or choice_id
        if dedupe_key in seen_paths or choice_id in seen_ids:
            continue
        seen_paths.add(dedupe_key)
        seen_ids.add(choice_id)
        choices.append((entry.kind, choice_id, entry.path, entry.display_name + suffix))

    # Expose installable catalog builds so users can select them before/after
    # installing (they appear in Runners page for download).
    installed_ids = {item.get("id") for item in installed_manifests(store)}
    for definition in DEFINITIONS.values():
        if definition.id in installed_ids:
            continue
        # Avoid duplicates if already present from discovery.
        if any(choice[1].split("@", 1)[0] == definition.id for choice in choices):
            continue
        choices.append(
            (
                definition.kind,
                definition.id,
                "",
                f"{definition.name} (install in Runners)",
            )
        )

    kinds = {choice[0] for choice in choices}
    if "wine" not in kinds:
        choices.append(("wine", "wine-system", "", "Wine (system, not found)"))
    if "proton" not in kinds:
        choices.append(("proton", "", "", "Proton (not found)"))
    return choices


def resolve_runner_path(game: Game, store: SettingsStore) -> str:
    if game.runner not in ("wine", "proton"):
        return ""
    if game.runner_path and Path(game.runner_path).expanduser().exists():
        return str(Path(game.runner_path).expanduser())
    if game.runner_id:
        wanted = game.runner_id.split("@", 1)[0]
        for entry in discover_runners(store):
            if entry.id == game.runner_id and entry.kind == game.runner:
                return entry.path
        for entry in discover_runners(store):
            if entry.id == wanted and entry.kind == game.runner:
                return entry.path
    if game.runner == "wine":
        configured = store.settings.wine_path or which("wine")
        return str(Path(configured).expanduser()) if configured else ""
    configured = store.settings.proton_path
    if configured and Path(configured).expanduser().exists():
        return str(Path(configured).expanduser())
    protons = [entry for entry in discover_runners(store) if entry.kind == "proton"]
    return protons[0].path if protons else ""


def select_asset(definition: RunnerDefinition, assets: list[dict]) -> dict | None:
    tokens = arch_tokens()
    candidates = [
        asset
        for asset in assets
        if any(fnmatch.fnmatch(asset["name"], pattern) for pattern in definition.asset_patterns)
        and any(token in asset["name"] for token in tokens)
        and asset["name"].endswith((".tar.gz", ".tar.xz", ".tar.zst"))
    ]
    return candidates[0] if candidates else None


def latest_release(definition: RunnerDefinition) -> dict:
    response = requests.get(
        f"{GITHUB_API}/{definition.repo}/releases/latest",
        timeout=20,
        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
    )
    response.raise_for_status()
    data = response.json()
    return {
        "tag": data.get("tag_name", ""),
        "assets": data.get("assets", []),
        "published": data.get("published_at", ""),
    }


def verify_checksum(archive: Path, url: str, asset_name: str) -> None:
    text = requests.get(url, timeout=20, headers={"User-Agent": USER_AGENT}).text.strip()
    expected = ""
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 1:
            expected = parts[0]
            break
        if len(parts) >= 2 and parts[1].lstrip("*") == asset_name:
            expected = parts[0]
            break
    if not expected:
        raise RuntimeError("Checksum file did not contain this asset.")
    digest = hashlib.sha512()
    with archive.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest().lower() != expected.lower():
        raise RuntimeError("Downloaded file failed its SHA512 checksum.")


def extract_archive(archive: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:*") as tar:
        try:
            tar.extractall(destination, filter="data")
        except TypeError:  # Python < 3.12
            root = destination.resolve()
            for member in tar.getmembers():
                target = (destination / member.name).resolve()
                if not target.is_relative_to(root):
                    raise RuntimeError(f"Unsafe path in archive: {member.name}")
            tar.extractall(destination)


def find_executable(root: Path, kind: str) -> Path:
    """Find the launchable binary inside an extracted runner archive."""
    if kind == "proton":
        # Standalone Proton builds ship a `proton` script at the root. This is
        # the supported entry point (and also what Steam/UMU use).
        candidates = [
            path
            for path in root.rglob("proton")
            if path.is_file() and path.name == "proton"
        ]
        if not candidates:
            raise RuntimeError("No Proton launcher script was found in the downloaded archive.")
    else:
        # Wine builds may ship `wine`, `wine64`, or a `bin/wine` layout.
        candidates = [
            path
            for name in ("wine", "wine64")
            for path in root.rglob(name)
            if path.is_file() and "bin" in path.parts
        ]
        if not candidates:
            candidates = [
                path
                for name in ("wine", "wine64")
                for path in root.rglob(name)
                if path.is_file()
            ]
        if not candidates:
            raise RuntimeError("No Wine executable was found in the downloaded archive.")

    candidates.sort(key=lambda path: (len(path.relative_to(root).parts), str(path)))
    chosen = candidates[0]
    chosen.chmod(chosen.stat().st_mode | 0o111)
    return chosen


class RunnerInstaller(GObject.Object):
    __gsignals__ = {
        "install-progress": (GObject.SignalFlags.RUN_FIRST, None, (str, float, str)),
        "install-finished": (GObject.SignalFlags.RUN_FIRST, None, (str, bool, str)),
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
    }

    definitions = DEFINITIONS

    def __init__(self, store: SettingsStore) -> None:
        super().__init__()
        self.store = store
        self._busy: set[str] = set()

    def installed(self) -> list[dict]:
        return installed_manifests(self.store)

    def is_busy(self, definition_id: str) -> bool:
        return definition_id in self._busy

    def install(self, definition_id: str) -> bool:
        definition = DEFINITIONS.get(definition_id)
        if not definition or definition_id in self._busy:
            return False
        self._busy.add(definition_id)
        threading.Thread(
            target=self._install_thread, args=(definition,), name=f"aurora-install-{definition_id}", daemon=True
        ).start()
        return True

    def uninstall(self, definition_id: str, version: str) -> bool:
        target = Path(self.store.settings.runner_dir).expanduser() / definition_id / version
        if not target.is_dir():
            return False
        shutil.rmtree(target, ignore_errors=True)
        GLib.idle_add(self.emit, "changed")
        return True

    def _notify(self, signal: str, *args) -> None:
        GLib.idle_add(self.emit, signal, *args)

    def _install_thread(self, definition: RunnerDefinition) -> None:
        archive: Path | None = None
        try:
            self._notify("install-progress", definition.id, 0.02, "Looking up the latest release…")
            release = latest_release(definition)
            asset = select_asset(definition, release["assets"])
            if not asset:
                raise RuntimeError("No build for this architecture was found in the latest release.")
            asset_name = asset["name"]
            checksum_asset = next(
                (item for item in release["assets"] if item["name"].endswith(".sha512sum") and item["name"].split(".sha512sum")[0] == asset_name),
                None,
            )
            base = Path(self.store.settings.runner_dir).expanduser()
            download_dir = base / ".downloads"
            download_dir.mkdir(parents=True, exist_ok=True)
            archive = download_dir / asset_name
            asset_url = asset["browser_download_url"]

            self._notify("install-progress", definition.id, 0.05, f"Downloading {asset_name}…")
            response = requests.get(asset_url, stream=True, timeout=60, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
            total = int(response.headers.get("Content-Length", 0))
            done = 0
            with archive.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if not chunk:
                        continue
                    output.write(chunk)
                    done += len(chunk)
                    fraction = 0.05 + 0.75 * (done / total) if total else 0.4
                    self._notify("install-progress", definition.id, min(0.8, fraction), f"Downloading {done // (1024 * 1024)} MiB…")
            response.close()

            if checksum_asset:
                self._notify("install-progress", definition.id, 0.82, "Verifying checksum…")
                verify_checksum(archive, checksum_asset["browser_download_url"], asset_name)

            version = release["tag"]
            destination = base / definition.id / version
            staging = destination.with_name(destination.name + ".staging")
            if staging.exists():
                shutil.rmtree(staging, ignore_errors=True)
            if destination.exists():
                shutil.rmtree(destination, ignore_errors=True)
            self._notify("install-progress", definition.id, 0.86, "Extracting…")
            extract_archive(archive, staging)
            executable = find_executable(staging, definition.kind)
            relative_exe = executable.relative_to(staging)
            final_executable = destination / relative_exe
            manifest = {
                "id": definition.id,
                "name": definition.name,
                "kind": definition.kind,
                "version": version,
                "path": str(final_executable),
                "relative_path": str(relative_exe),
                "homepage": definition.homepage,
                "installed_at": __import__("time").time(),
            }
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            staging.replace(destination)
            # Ensure executable bit survives extraction/move.
            if final_executable.is_file():
                final_executable.chmod(final_executable.stat().st_mode | 0o111)
            archive.unlink(missing_ok=True)
            archive = None
            self._notify("install-progress", definition.id, 1.0, "Installed")
            self._notify("install-finished", definition.id, True, f"Installed {definition.name} {version}")
            self._notify("changed")
        except Exception as error:
            if archive:
                archive.unlink(missing_ok=True)
            self._notify("install-finished", definition.id, False, str(error))
        finally:
            self._busy.discard(definition.id)
