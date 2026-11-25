"""The map picture: a north-up PNG of a map's core drawn from its layers, for the app's
world map and for assistants that want to look at the map.

What is real and what is a bridge for now: the layers are assembled from the library's
cache by the temporary bridge ``saearth.generate.poi_inputs.load_map_layers``, because
map assembly still lives in the spike scripts; the picture is drawn by
``saearth.generate.radar.render_map``, the same code that draws the in-game radar. Roads
are drawn at their mapped widths, buildings in one colour.

The picture is a cache, not a world-model layer and never a game file: it lives in
``<map>/thumbs/worldmap/`` and is rebuilt when its key changes. The key is a hash of
the recipe's area, the generator and picture versions, the manifests of the cached
snapshots it reads (a new snapshot changes them) and the hand edits that change
geometry (service-spot choices and finding reviews do not), so a key is computed
without reading any map data. Building a picture renders every size in ``SIZES`` at
once (about 15 s for Lock Haven); later calls only read the file. Never fetches.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any, Literal

from saearth import GENERATOR_VERSION
from saearth.api.registry import NOT_FOUND, EngineContext, EngineError, engine_function
from saearth.edits import EditLog
from saearth.generate.poi_inputs import MAP_SOURCES, ScanInputError, load_map_layers
from saearth.generate.poi_selection import SERVICE_LAYER
from saearth.generate.radar import render_map
from saearth.generate.road_edits import FINDINGS_LAYER
from saearth.library import Library, MapEntry
from saearth.model.coords import LocalFrame
from saearth.writers.png import encode_png

PICTURE_VERSION = 1
"""Bump when the picture changes for the same inputs (style, layers, drawing)."""

SIZES = (512, 1024, 2048)
"""The picture's pyramid, in pixels per side."""
PictureSize = Literal[512, 1024, 2048]
DEFAULT_SIZE: PictureSize = 1024

FOLDER = "worldmap"
_NOT_GEOMETRY = frozenset({SERVICE_LAYER, FINDINGS_LAYER})
"""Edit layers that never change the picture."""

ORIENTATION = (
    "north-up: pixel (0, 0) is the north-west corner (x = west, y = north); pixel "
    "columns grow east and rows grow south; the image edges are the extent's edges"
)
FRAME = "local map metres from the map centre: x east, y north"


def extent_of(entry: MapEntry) -> tuple[float, float]:
    half = entry.recipe.core_km * 500.0
    return (-half, half)


def extent_doc(lo: float, hi: float, size: int) -> dict[str, Any]:
    """Where the picture sits in the world, so a client can place markers: map metre
    (x, y) is at pixel ((x - west) / metres_per_px, (north - y) / metres_per_px)."""
    return {
        "west": lo,
        "east": hi,
        "south": lo,
        "north": hi,
        "frame": FRAME,
        "orientation": ORIENTATION,
        "metres_per_px": (hi - lo) / size,
    }


def world_to_pixel(x: float, y: float, lo: float, hi: float, size: int) -> tuple[float, float]:
    """Map metres to picture pixels (fractional; 0 at the north-west corner)."""
    step = (hi - lo) / size
    return (x - lo) / step, (hi - y) / step


def pixel_to_world(px: float, py: float, lo: float, hi: float, size: int) -> tuple[float, float]:
    """The inverse of ``world_to_pixel``."""
    step = (hi - lo) / size
    return lo + px * step, hi - py * step


def picture_key(library: Library, entry: MapEntry) -> str:
    """The cache key of a map's picture (see the module docstring). Reads only the
    recipe, the override log and the cache manifests."""
    manifests: dict[str, str | None] = {}
    for sub in MAP_SOURCES:
        path = library.cache_dir / sub / "manifest.json"
        try:
            manifests[sub.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            manifests[sub.as_posix()] = None
    edits = [
        [e.op, e.layer, e.feature, dict(e.props)]
        for e in EditLog(entry.edits_path).effective()
        if e.layer not in _NOT_GEOMETRY
    ]
    doc = {
        "picture": PICTURE_VERSION,
        "generator": GENERATOR_VERSION,
        "center": list(entry.recipe.center),
        "core_km": entry.recipe.core_km,
        "manifests": manifests,
        "edits": edits,
    }
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def _folder(entry: MapEntry) -> Path:
    return entry.path / "thumbs" / FOLDER


def picture_path(entry: MapEntry, key: str, size: int) -> Path:
    return _folder(entry) / f"{key}-{size}.png"


def _meta_path(entry: MapEntry, key: str) -> Path:
    return _folder(entry) / f"{key}.json"


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f"{path.name}.", suffix=".part", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def build_pictures(library: Library, entry: MapEntry, key: str) -> list[str]:
    """Render every size of the picture for ``key`` and write them (atomically), then
    remove pictures of older keys. Returns the notes on left-out layers."""
    lo, hi = extent_of(entry)
    frame = LocalFrame(*entry.recipe.center)
    edits = [e for e in EditLog(entry.edits_path).effective() if e.layer not in _NOT_GEOMETRY]
    try:
        inputs = load_map_layers(library.cache_dir, frame, (lo, hi), edits)
    except ScanInputError as exc:
        raise EngineError(NOT_FOUND, f"map data for {entry.map_id!r} is missing: {exc}") from exc
    for size in SIZES:
        _write_atomic(picture_path(entry, key, size), encode_png(render_map(inputs.layers, size)))
    meta = {
        "key": key,
        "sizes": list(SIZES),
        "notes": list(inputs.notes),
        "provenance": inputs.provenance,
    }
    text = json.dumps(meta, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
    _write_atomic(_meta_path(entry, key), text.encode("utf-8"))
    for old in sorted(_folder(entry).iterdir()):
        if old.is_file() and not old.name.startswith(key) and old.suffix in (".png", ".json"):
            old.unlink(missing_ok=True)
    return list(inputs.notes)


@engine_function(idempotent=True)
def get_world_map(
    ctx: EngineContext,
    map_id: str,
    size: PictureSize = DEFAULT_SIZE,
    include_data: bool = False,
) -> dict[str, Any]:
    """The map picture of a map: a north-up PNG of its core (ground, water, car parks,
    roads, railways, buildings) at 512, 1024 or 2048 pixels per side, drawn from the
    map's cached data and kept on disk until the data or the hand edits change.
    Returns the file path and the world extent in map metres (x east, y north, from
    the map centre; pixel (0, 0) is the north-west corner), so markers from
    list_map_markers can be placed on it. include_data also returns the PNG as base64
    (for the app). Reads only cached data, never the network; the first call for a
    map can take several seconds."""
    library = ctx.library
    entry = library.open_map(map_id)
    key = picture_key(library, entry)
    path = picture_path(entry, key, size)
    cached = path.is_file() and _meta_path(entry, key).is_file()
    if cached:
        try:
            notes = list(json.loads(_meta_path(entry, key).read_text(encoding="utf-8"))["notes"])
        except (OSError, ValueError, KeyError, TypeError):
            cached = False
    if not cached:
        ctx.progress(0.05, "reading map data")
        notes = build_pictures(library, entry, key)
        ctx.progress(1.0, "done")
    lo, hi = extent_of(entry)
    out: dict[str, Any] = {
        "map_id": entry.map_id,
        "path": str(path),
        "format": "image/png",
        "size": size,
        "sizes": list(SIZES),
        "key": key,
        "cached": cached,
        "extent": extent_doc(lo, hi, size),
        "notes": notes,
    }
    if include_data:
        out["data_base64"] = base64.b64encode(path.read_bytes()).decode("ascii")
    return out
