"""Photos and videos that the owner drops into the media folder."""

import re
import unicodedata
from difflib import get_close_matches

from . import config, db

IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
VIDEOS = {".mp4", ".webm"}
# Set explicitly, because Windows can report the wrong type and browsers then refuse the file.
TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp",
         ".avif": "image/avif", ".mp4": "video/mp4", ".webm": "video/webm"}


def _simple(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


def _files(kind, allowed):
    folder = config.MEDIA_DIR / kind
    if not folder.is_dir():
        return {}
    return {_simple(f.stem): f.name for f in sorted(folder.iterdir())
            if f.is_file() and f.suffix.lower() in allowed}


def manifest():
    """Web address of every usable file, by driver id, circuit id or slot."""
    drivers, found = {}, _files("drivers", IMAGES)
    if found:
        people = db.rows("SELECT driver_id, given_name, family_name FROM drivers")
        surnames = [_simple(p["family_name"]) for p in people]
        for p in people:
            last = _simple(p["family_name"])
            names = [p["driver_id"], _simple(f"{p['given_name']} {p['family_name']}")]
            if surnames.count(last) == 1:
                names.append(last)
            match = next((found[n] for n in names if n in found), None)
            if match:
                drivers[p["driver_id"]] = f"/media/drivers/{match}"
        # A small spelling mistake in a file name should not lose the picture.
        spare = {k: v for k, v in found.items() if f"/media/drivers/{v}" not in drivers.values()}
        waiting = {_simple(p["family_name"]): p["driver_id"] for p in people
                   if p["driver_id"] not in drivers and surnames.count(_simple(p["family_name"])) == 1}
        for name, file in spare.items():
            close = get_close_matches(name, waiting, 1, 0.85)
            if close:
                drivers[waiting.pop(close[0])] = f"/media/drivers/{file}"
    circuits = {k: f"/media/circuits/{v}" for k, v in _files("circuits", IMAGES | VIDEOS).items()}
    scenes = {k: f"/media/scenes/{v}" for k, v in _files("scenes", IMAGES | VIDEOS).items()}
    credits = config.MEDIA_DIR / "credits.txt"
    return {"drivers": drivers, "circuits": circuits, "scenes": scenes,
            "credits": credits.read_text(encoding="utf-8-sig", errors="replace")[:20000]
            if credits.is_file() else ""}


def find(kind, name):
    """Path of a listed file. Only names from the folder itself are accepted."""
    if kind not in ("drivers", "circuits", "scenes"):
        return None
    listed = _files(kind, IMAGES | VIDEOS).values()
    return config.MEDIA_DIR / kind / name if name in listed else None
