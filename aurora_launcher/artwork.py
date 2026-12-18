"""Cover art handling: cached placeholders, local files and remote downloads."""

from __future__ import annotations

import difflib
import hashlib
import io
import math
import re
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image, ImageDraw, ImageFont

from .models import Game
from .utils import safe_filename

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
)


def _font(size: int) -> ImageFont.ImageFont:
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            return ImageFont.truetype(candidate, size=size)
    return ImageFont.load_default(size=size)


def _hue_from(text: str) -> float:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return (digest[0] * 360 / 256) % 360


def _hsv_to_rgb(h: float, s: float, v: float) -> tuple[int, int, int]:
    h = h % 360
    c = v * s
    x = c * (1 - abs((h / 60) % 2 - 1))
    m = v - c
    if h < 60:
        rgb = (c, x, 0)
    elif h < 120:
        rgb = (x, c, 0)
    elif h < 180:
        rgb = (0, c, x)
    elif h < 240:
        rgb = (0, x, c)
    elif h < 300:
        rgb = (x, 0, c)
    else:
        rgb = (c, 0, x)
    return tuple(int((channel + m) * 255) for channel in rgb)  # type: ignore[return-value]


def placeholder_cover(game: Game, cache_dir: Path, width: int = 320, height: int = 440) -> Path:
    """Generate and cache a tasteful gradient cover for games without artwork."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    seed = f"{game.id}:{game.title}"
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12]
    target = cache_dir / f"placeholder-{digest}.png"
    if target.is_file():
        return target

    hue = _hue_from(seed)
    top = _hsv_to_rgb(hue, 0.55, 0.42)
    bottom = _hsv_to_rgb(hue + 42, 0.62, 0.13)
    image = Image.new("RGB", (width, height))
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(a + (b - a) * t) for a, b in zip(top, bottom))
        draw.line((0, y, width, y), fill=color)

    # Abstract concentric arcs give each placeholder some personality.
    for radius in range(90, 460, 46):
        alpha_color = _hsv_to_rgb(hue + radius / 6, 0.45, 0.55)
        box = (width // 2 - radius, height // 3 - radius, width // 2 + radius, height // 3 + radius)
        draw.arc(box, 200, 340, fill=alpha_color, width=3)

    initial = (game.title or "?").strip()[0].upper()
    font = _font(150)
    draw.text((width // 2, height // 2 - 10), initial, font=font, fill=(255, 255, 255), anchor="mm")

    title = game.title or "Unknown game"
    label_font = _font(20)
    words = title.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textlength(candidate, font=label_font) > width - 36 and current:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    lines = lines[:3]
    line_height = 26
    y_start = height - 30 - (len(lines) - 1) * line_height
    for index, line in enumerate(lines):
        draw.text(
            (width // 2, y_start + index * line_height),
            line,
            font=label_font,
            fill=(245, 245, 245),
            anchor="mm",
        )

    image.save(target, "PNG", optimize=True)
    return target


def cover_path(game: Game, cache_dir: Path) -> Path | None:
    if game.cover:
        candidate = Path(game.cover).expanduser()
        if candidate.is_file():
            return candidate
    return placeholder_cover(game, cache_dir)


def load_pixbuf(path: Path | str, width: int, height: int, crop: bool = True):
    """Load a cover into a pixbuf sized for a game card, without distortion."""
    from gi.repository import GdkPixbuf

    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(str(path))
    except (OSError, ValueError, TypeError):
        return None

    ratio = width / height
    src_w, src_h = pixbuf.get_width(), pixbuf.get_height()
    src_ratio = src_w / src_h
    if crop:
        if src_ratio > ratio:
            new_w = int(src_h * ratio)
            offset = (src_w - new_w) // 2
            pixbuf = pixbuf.new_subpixbuf(offset, 0, new_w, src_h)
        else:
            new_h = int(src_w / ratio)
            offset = (src_h - new_h) // 2
            pixbuf = pixbuf.new_subpixbuf(0, offset, src_w, new_h)
        return pixbuf.scale_simple(width, height, GdkPixbuf.InterpType.BILINEAR)
    new_w = min(width, int(src_w * min(width / src_w, height / src_h)))
    new_h = int(src_h * new_w / src_w)
    return pixbuf.scale_simple(new_w, new_h, GdkPixbuf.InterpType.BILINEAR)


def app_icon(cache_dir: Path, size: int = 256) -> Path:
    """Generate the app icon into the config directory (no SVG loader needed)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    from .config import APP_ID
    target = cache_dir / f"{APP_ID}.png"
    if target.is_file():
        return target
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    radius = int(size * 0.22)
    # Background gradient.
    for y in range(size):
        t = y / (size - 1)
        color = (
            int(20 + t * 18),
            int(34 + t * 28),
            int(72 + t * 36),
            255,
        )
        draw.line((0, y, size, y), fill=color)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    image.putalpha(mask)
    draw = ImageDraw.Draw(image)

    # Soft glow.
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((size * 0.22, size * 0.18, size * 0.78, size * 0.74), fill=(120, 210, 255, 55))
    image.alpha_composite(glow)

    # Play/A mark.
    pad = size * 0.28
    triangle = [(pad, size * 0.28), (size * 0.74, size * 0.5), (pad, size * 0.72)]
    draw.polygon(triangle, fill=(246, 250, 255, 245))
    # Accent bar.
    bar_h = size * 0.075
    draw.rounded_rectangle(
        (size * 0.28, size * 0.72, size * 0.76, size * 0.72 + bar_h),
        radius=int(bar_h / 2),
        fill=(126, 232, 184, 240),
    )
    # Subtle outline.
    draw.rounded_rectangle(
        (size * 0.03, size * 0.03, size * 0.97, size * 0.97),
        radius=int(radius * 0.9),
        outline=(255, 255, 255, 40),
        width=max(2, size // 64),
    )
    image.save(target, "PNG")
    return target


def fetch_cover(url: str, cache_dir: Path, game_id: str) -> Path:
    """Download a cover image into the cache; raises on failure."""

    cache_dir.mkdir(parents=True, exist_ok=True)
    response = requests.get(url, timeout=20, headers={"User-Agent": "AuroraLauncher/0.1"})
    response.raise_for_status()
    content_type = response.headers.get("Content-Type", "")
    extension = ".png" if "png" in content_type else ".jpg"
    target = cache_dir / f"cover-{safe_filename(game_id, 'game')}{extension}"
    target.write_bytes(response.content)
    return target


# -- automatic artwork ----------------------------------------------------
#
# Steam's public store search needs no API key and serves portrait covers and
# wide hero art from its CDN. SteamGridDB is optional and gives higher-quality,
# community-curated assets when the user supplies an API key.

USER_AGENT = "AuroraLauncher/0.1"


def _normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.casefold()).strip()


def _match_score(title: str, candidate: str) -> float:
    left, right = _normalize(title), _normalize(candidate)
    if not left or not right:
        return 0.0
    if left == right:
        return 1.0
    left_tokens = set(left.split())
    right_tokens = set(right.split())
    overlap = len(left_tokens & right_tokens) / max(1, len(left_tokens | right_tokens))
    if left in right or right in left:
        return max(0.86, overlap)
    sequence = difflib.SequenceMatcher(None, left, right).ratio()
    return max(sequence, overlap)


def _save_artwork(url: str, target: Path) -> Path:
    """Download and validate an image, writing it to ``target``."""

    response = requests.get(url, timeout=20, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    image = Image.open(io.BytesIO(response.content))
    image.verify()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(response.content)
    return target


def _try_image(urls: list[str], target: Path) -> Path:
    errors: list[str] = []
    for url in urls:
        if not url:
            continue
        try:
            return _save_artwork(url, target)
        except Exception as error:  # try the next source/variant
            errors.append(str(error))
    raise RuntimeError(errors[-1] if errors else "No image URLs were available")


def _steam_match(title: str) -> dict | None:
    response = requests.get(
        "https://store.steampowered.com/api/storesearch/",
        params={"term": title, "l": "en", "cc": "US"},
        timeout=15,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    items = response.json().get("items", [])
    if not isinstance(items, list):
        return None
    scored = [
        (_match_score(title, str(item.get("name", ""))), item)
        for item in items
        if isinstance(item, dict) and item.get("id")
    ]
    if not scored:
        return None
    score, best = max(scored, key=lambda pair: pair[0])
    if score < 0.62:
        return None
    app_id = str(best["id"])
    cover_urls = [
        f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/library_600x900_2x.jpg",
        f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/library_600x900.jpg",
        f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/header.jpg",
    ]
    wallpaper_urls = [
        f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/library_hero.jpg",
        f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/library_hero_2x.jpg",
        f"https://cdn.akamai.steamstatic.com/steam/apps/{app_id}/header.jpg",
    ]
    # appdetails often has richer screenshots/backgrounds than the static CDN.
    try:
        details = requests.get(
            "https://store.steampowered.com/api/appdetails",
            params={"appids": app_id, "l": "en"},
            timeout=15,
            headers={"User-Agent": USER_AGENT},
        )
        details.raise_for_status()
        payload = details.json().get(app_id, {})
        data = payload.get("data", {}) if isinstance(payload, dict) else {}
        if isinstance(data, dict):
            for key in ("background_raw", "background", "header_image"):
                url = data.get(key)
                if isinstance(url, str) and url:
                    wallpaper_urls.insert(0, url)
            screenshots = data.get("screenshots") or []
            if isinstance(screenshots, list):
                for shot in screenshots[:4]:
                    if isinstance(shot, dict):
                        for key in ("path_full", "path_thumbnail"):
                            url = shot.get(key)
                            if isinstance(url, str) and url:
                                wallpaper_urls.append(url)
            capsule = data.get("capsule_imagev5") or data.get("capsule_image")
            if isinstance(capsule, str) and capsule:
                cover_urls.append(capsule)
    except Exception:
        pass
    return {
        "id": app_id,
        "name": str(best.get("name", "")),
        "source": "steam",
        "score": score,
        "cover_urls": cover_urls,
        "wallpaper_urls": wallpaper_urls,
    }


def _gog_match(title: str) -> dict | None:
    response = requests.get(
        "https://catalog.gog.com/v1/catalog",
        params={
            "query": title,
            "limit": 8,
            "order": "desc:score",
            "productType": "in:game,pack,dlc,extras",
        },
        timeout=15,
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    products = response.json().get("products", [])
    if not isinstance(products, list):
        return None
    scored = [
        (_match_score(title, str(item.get("title", ""))), item)
        for item in products
        if isinstance(item, dict) and item.get("title")
    ]
    if not scored:
        return None
    score, best = max(scored, key=lambda pair: pair[0])
    if score < 0.62:
        return None

    vertical = best.get("coverVertical") or best.get("boxArt") or ""
    horizontal = best.get("coverHorizontal") or ""
    screenshots = best.get("screenshots") or []
    wallpaper_urls: list[str] = []
    for shot in screenshots[:4]:
        if isinstance(shot, str) and shot:
            wallpaper_urls.append(shot.replace("{formatter}", "1600"))
            wallpaper_urls.append(shot.replace("{formatter}", "product_card_v2_mobile_slider_639"))
            wallpaper_urls.append(shot.replace("_{formatter}", ""))
    if horizontal:
        wallpaper_urls.append(horizontal)
    cover_urls = [url for url in (vertical, horizontal) if isinstance(url, str) and url]
    if not cover_urls and not wallpaper_urls:
        return None
    return {
        "id": str(best.get("id", "")),
        "name": str(best.get("title", "")),
        "source": "gog",
        "score": score,
        "cover_urls": cover_urls,
        "wallpaper_urls": wallpaper_urls,
    }

def _sgdb_match(title: str, api_key: str) -> dict | None:
    headers = {"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT}
    response = requests.get(
        f"https://www.steamgriddb.com/api/v2/search/autocomplete/{quote(title)}",
        headers=headers,
        timeout=15,
    )
    response.raise_for_status()
    results = response.json().get("data", [])
    if not isinstance(results, list) or not results:
        return None
    scored = [
        (_match_score(title, str(item.get("name", ""))), item)
        for item in results
        if isinstance(item, dict) and item.get("id")
    ]
    if not scored:
        return None
    score, best = max(scored, key=lambda pair: pair[0])
    if score < 0.62:
        return None
    return {
        "id": str(best["id"]),
        "name": str(best.get("name", "")),
        "source": "sgdb",
        "cover_urls": [],
        "wallpaper_urls": [],
    }


def _sgdb_images(kind: str, game_id: str, api_key: str) -> list[str]:
    endpoint = "grids" if kind == "cover" else "heroes"
    url = f"https://www.steamgriddb.com/api/v2/{endpoint}/{quote(game_id)}"
    params = {"dimensions": "600x900", "mimes": "image/png,image/jpeg"} if endpoint == "grids" else {"mimes": "image/png,image/jpeg"}
    response = requests.get(
        url,
        params=params,
        headers={"Authorization": f"Bearer {api_key}", "User-Agent": USER_AGENT},
        timeout=15,
    )
    response.raise_for_status()
    data = response.json().get("data", [])
    urls: list[str] = []
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("url"):
                urls.append(str(item["url"]))
    return urls[:5]


def _collect_match(title: str, source: str, api_key: str) -> dict | None:
    if source == "sgdb" and api_key:
        return _sgdb_match(title, api_key)
    if source == "gog":
        return _gog_match(title)
    return _steam_match(title)


def fetch_artwork_for_game(game: Game, settings, cache_dir: Path) -> tuple[dict[str, str], str]:
    """Look up missing cover/wallpaper art.

    Returns ``(updates, message)`` where updates maps Game fields to new paths.
    This function is safe to call from a worker thread; it does not touch GTK.
    """
    updates: dict[str, str] = {}
    need_cover = not game.cover or not Path(game.cover).expanduser().is_file()
    need_wallpaper = not game.wallpaper or not Path(game.wallpaper).expanduser().is_file()
    if not need_cover and not need_wallpaper:
        return updates, "Artwork is already set for this game"
    if not game.title.strip():
        return updates, "Add a title before fetching artwork"

    key = getattr(settings, "steamgriddb_key", "")
    preferred = getattr(settings, "cover_source", "steam")
    # Try the preferred source first, then fall back to others. GOG helps when
    # Steam misses (indie titles / non-Steam releases) and vice versa.
    sources = [preferred, "steam", "gog"]
    if key:
        sources.append("sgdb")
    tried: list[str] = []
    deduped: list[str] = []
    for source in sources:
        if source not in tried:
            tried.append(source)
            deduped.append(source)

    matches: list[dict] = []
    for source in deduped:
        try:
            match = _collect_match(game.title, source, key)
        except Exception:
            match = None
        if match:
            matches.append(match)
    if not matches:
        return updates, f"No artwork match found for “{game.title}”"

    name = safe_filename(game.id, "game")
    cover_dir = Path(cache_dir)
    wallpaper_dir = cover_dir.parent / "wallpapers"
    used_sources: list[str] = []
    cover_error: str | None = None
    wallpaper_error: str | None = None

    if need_cover:
        for match in matches:
            urls = list(match.get("cover_urls") or [])
            if match["source"] == "sgdb":
                try:
                    urls = _sgdb_images("cover", match["id"], key)
                except Exception as error:
                    cover_error = str(error)
                    continue
            try:
                updates["cover"] = str(_try_image(urls, cover_dir / f"cover-{name}.jpg"))
                used_sources.append(match["source"])
                break
            except Exception as error:
                cover_error = str(error)

    if need_wallpaper:
        for match in matches:
            urls = list(match.get("wallpaper_urls") or [])
            if match["source"] == "sgdb":
                try:
                    urls = _sgdb_images("wallpaper", match["id"], key)
                except Exception as error:
                    wallpaper_error = str(error)
                    continue
            try:
                updates["wallpaper"] = str(_try_image(urls, wallpaper_dir / f"wallpaper-{name}.jpg"))
                used_sources.append(match["source"])
                break
            except Exception as error:
                wallpaper_error = str(error)

    if not updates:
        error = cover_error or wallpaper_error or "No artwork was available"
        return {}, f"Could not download artwork: {error}"

    labels = {"steam": "Steam", "gog": "GOG", "sgdb": "SteamGridDB"}
    source_label = ", ".join(dict.fromkeys(labels.get(source, source) for source in used_sources))
    found = ", ".join(field for field in updates)
    note = f"Found {source_label} artwork ({found}) for {game.title}"
    missing = [field for field, needed in (("cover", need_cover), ("wallpaper", need_wallpaper)) if needed and field not in updates]
    if missing:
        note += f"; {', '.join(missing)} not found"
    return updates, note
