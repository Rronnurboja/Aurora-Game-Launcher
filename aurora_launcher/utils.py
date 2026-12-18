"""Small helpers shared by the backend and the UI."""

from __future__ import annotations

import datetime as _dt
import re
import shutil
from pathlib import Path


def which(program: str) -> str | None:
    return shutil.which(program)


def human_size(num_bytes: float) -> str:
    value = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(value) < 1024.0:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} PiB"


def format_duration(seconds: int | float) -> str:
    minutes = int(seconds) // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours} h {minutes} min"
    days, hours = divmod(hours, 24)
    return f"{days} d {hours} h"


def relative_time(timestamp: float) -> str:
    if not timestamp:
        return "Never"
    delta = _dt.datetime.now().timestamp() - timestamp
    if delta < 60:
        return "Just now"
    if delta < 3600:
        minutes = int(delta // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    if delta < 86400:
        hours = int(delta // 3600)
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    if delta < 604800:
        days = int(delta // 86400)
        return f"{days} day{'s' if days != 1 else ''} ago"
    return _dt.datetime.fromtimestamp(timestamp).strftime("%d %b %Y")


def safe_filename(name: str, fallback: str = "download") -> str:
    name = Path(name).name
    name = re.sub(r"[^\w.\- ]+", "_", name, flags=re.UNICODE).strip(" .")
    return name or fallback


def first_existing(paths: list[str | Path]) -> str | None:
    for path in paths:
        if path and Path(path).expanduser().exists():
            return str(Path(path).expanduser())
    return None


def display_path(path: str, max_length: int = 48) -> str:
    if not path:
        return "Not set"
    pretty = str(Path(path).expanduser())
    home = str(Path.home())
    if pretty.startswith(home):
        pretty = "~" + pretty[len(home) :]
    if len(pretty) > max_length:
        pretty = "…" + pretty[-(max_length - 1) :]
    return pretty
