"""Small, robust download queue with pause/resume/cancel support."""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

import gi
import requests

gi.require_version("GLib", "2.0")
gi.require_version("Gio", "2.0")
from gi.repository import GLib, GObject, Gio  # noqa: E402

from .config import SettingsStore  # noqa: E402
from .utils import human_size, safe_filename  # noqa: E402

ACTIVE = {"queued", "active", "paused"}


@dataclass
class DownloadTask:
    id: str
    url: str
    filename: str
    destination: Path
    state: str = "queued"  # queued | active | paused | done | error | canceled
    size: int = 0
    downloaded: int = 0
    speed: float = 0.0
    error: str = ""
    pause_event: threading.Event = field(default_factory=threading.Event)
    cancel_event: threading.Event = field(default_factory=threading.Event)

    @property
    def fraction(self) -> float:
        if self.state == "done":
            return 1.0
        if self.size <= 0:
            return 0.0
        return min(1.0, self.downloaded / self.size)

    @property
    def partial(self) -> Path:
        return self.destination.with_name(self.destination.name + ".part")


class DownloadManager(GObject.Object):
    __gsignals__ = {
        "changed": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "progress": (GObject.SignalFlags.RUN_FIRST, None, (str, float, str)),
        "finished": (GObject.SignalFlags.RUN_FIRST, None, (str, bool, str)),
    }

    def __init__(self, store: SettingsStore) -> None:
        super().__init__()
        self.store = store
        self.tasks: dict[str, DownloadTask] = {}
        self._pending: list[DownloadTask] = []
        self._condition = threading.Condition()
        self._workers: list[threading.Thread] = []
        self._stop = threading.Event()

    # -- signal helpers ---------------------------------------------------
    def _notify(self, signal: str, *args) -> None:
        # Keep GObject emissions on the main thread.
        GLib.idle_add(self.emit, signal, *args)

    def _changed(self) -> None:
        self._notify("changed")

    # -- public API -------------------------------------------------------
    def get_all(self) -> list[DownloadTask]:
        with self._condition:
            return list(self.tasks.values())

    def get(self, task_id: str) -> DownloadTask | None:
        return self.tasks.get(task_id)

    def add(self, url: str, filename: str = "") -> DownloadTask:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Please enter a valid http:// or https:// URL.")
        name = safe_filename(unquote(filename) or Path(parsed.path).name or "download")
        destination_dir = Path(self.store.settings.downloads_dir).expanduser()
        destination_dir.mkdir(parents=True, exist_ok=True)
        destination = destination_dir / name
        if destination.exists():
            destination = destination_dir / f"{destination.stem}-{uuid.uuid4().hex[:6]}{destination.suffix}"
        task = DownloadTask(id=uuid.uuid4().hex, url=url, filename=destination.name, destination=destination)
        with self._condition:
            self.tasks[task.id] = task
            self._pending.append(task)
            self._condition.notify()
        self._ensure_workers()
        self._changed()
        return task

    def pause(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if task and task.state in ("active", "queued"):
            task.pause_event.set()
            task.state = "paused"
            self._changed()

    def resume(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if task and task.state == "paused":
            task.pause_event.clear()
            task.state = "active"
            self._changed()

    def cancel(self, task_id: str) -> None:
        task = self.tasks.get(task_id)
        if not task or task.state not in ACTIVE:
            return
        task.cancel_event.set()
        task.pause_event.clear()
        task.state = "canceled"
        with self._condition:
            self._condition.notify_all()
        for path in (task.partial, task.destination):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        self._changed()
        self._notify("finished", task.id, False, "Canceled")

    def remove_finished(self) -> None:
        with self._condition:
            finished = [task_id for task_id, task in self.tasks.items() if task.state not in ACTIVE]
            for task_id in finished:
                self.tasks.pop(task_id, None)
        if finished:
            self._changed()

    def shutdown(self) -> None:
        self._stop.set()
        with self._condition:
            self._condition.notify_all()

    # -- worker -----------------------------------------------------------
    def _ensure_workers(self) -> None:
        wanted = max(1, min(8, int(self.store.settings.max_parallel_downloads)))
        with self._condition:
            while len(self._workers) < wanted:
                worker = threading.Thread(target=self._worker, name=f"aurora-download-{len(self._workers)}", daemon=True)
                self._workers.append(worker)
                worker.start()

    def _worker(self) -> None:
        while not self._stop.is_set():
            with self._condition:
                while not self._pending and not self._stop.is_set():
                    self._condition.wait(timeout=0.5)
                if self._stop.is_set():
                    return
                task = self._pending.pop(0)
                if task.cancel_event.is_set():
                    continue
                task.state = "active"
            self._changed()
            self._download(task)

    def _wait_if_paused(self, task: DownloadTask) -> None:
        while task.pause_event.is_set() and not task.cancel_event.is_set() and not self._stop.is_set():
            time.sleep(0.05)

    def _download(self, task: DownloadTask) -> None:
        headers = {"User-Agent": "AuroraLauncher/0.1"}
        partial = task.partial
        resume_from = partial.stat().st_size if partial.exists() else 0
        if resume_from:
            headers["Range"] = f"bytes={resume_from}-"
            task.downloaded = resume_from

        mode = "ab" if resume_from else "wb"
        last_emit = 0.0
        last_bytes = resume_from
        last_time = time.monotonic()
        try:
            response = requests.get(task.url, stream=True, timeout=30, headers=headers)
            if response.status_code == 416:
                response.close()
                resume_from = 0
                task.downloaded = 0
                mode = "wb"
                headers = {"User-Agent": "AuroraLauncher/0.1"}
                response = requests.get(task.url, stream=True, timeout=30, headers=headers)
            with response:
                response.raise_for_status()
                if response.status_code == 200 and resume_from:
                    mode = "wb"
                    task.downloaded = 0
                task.size = task.downloaded + int(response.headers.get("Content-Length", 0))
                with partial.open(mode) as output:
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        self._wait_if_paused(task)
                        if task.cancel_event.is_set() or self._stop.is_set():
                            return
                        if not chunk:
                            continue
                        output.write(chunk)
                        task.downloaded += len(chunk)
                        now = time.monotonic()
                        elapsed = now - last_time
                        if elapsed >= 0.4:
                            task.speed = max(0.0, (task.downloaded - last_bytes) / elapsed)
                            last_bytes, last_time = task.downloaded, now
                        if now - last_emit >= 0.15:
                            last_emit = now
                            self._notify("progress", task.id, task.fraction, human_size(task.speed) + "/s")

            partial.replace(task.destination)
            task.state = "done"
            task.speed = 0.0
            self._notify("progress", task.id, 1.0, "Complete")
            self._notify("finished", task.id, True, task.filename)
        except Exception as error:  # network errors, permissions, etc.
            task.state = "error"
            task.error = str(error)
            self._notify("finished", task.id, False, str(error))
        finally:
            self._changed()
            task.speed = 0.0
