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
once (about 15 s for Lock Haven), plus the ground alone (for under the shapes) and
the vector shapes cut into tiles (``get_map_shapes``, ``saearth.generate.mapshapes``);
later calls only read the files. Never fetches.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

from saearth import GENERATOR_VERSION
from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.edits import EditLog
from saearth.generate import mapshapes
from saearth.generate.pickup_selection import PICKUP_LAYER
from saearth.generate.poi_inputs import MAP_SOURCES, ScanInputError, load_map_layers
from saearth.generate.poi_selection import SERVICE_LAYER
from saearth.generate.radar import CLEAN, MapLayers, Rgb, render_map
from saearth.generate.road_edits import FINDINGS_LAYER
from saearth.library import Library, MapEntry
from saearth.model.coords import LocalFrame
from saearth.writers.png import encode_png

PICTURE_VERSION = 2
"""Bump when the picture changes for the same inputs (style, layers, drawing)."""

SIZES = (512, 1024, 2048)
"""The picture's pyramid, in pixels per side."""
PictureSize = Literal[512, 1024, 2048]
DEFAULT_SIZE: PictureSize = 1024
PictureKind = Literal["full", "ground"]
"""``full``: everything; ``ground``: the ground classes alone, to lie under the shapes."""

MAX_SHAPE_TILES = 9
"""Tiles one get_map_shapes call may return (3 x 3 tiles of 500 m): never the whole
map at full detail."""

FOLDER = "worldmap"
_NOT_GEOMETRY = frozenset({SERVICE_LAYER, PICKUP_LAYER, FINDINGS_LAYER})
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


def picture_path(entry: MapEntry, key: str, size: int, kind: str = "full") -> Path:
    name = f"{key}-{size}.png" if kind == "full" else f"{key}-{kind}-{size}.png"
    return _folder(entry) / name


def shapes_dir(entry: MapEntry, key: str) -> Path:
    return _folder(entry) / f"{key}-shapes"


def _hex(rgb: Rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def shape_style() -> dict[str, Any]:
    """The picture's colours, for drawing the shapes the same way."""
    return {
        "water": _hex(CLEAN.water),
        "paved": _hex(CLEAN.paved),
        "building": _hex(CLEAN.building),
        "building_edge": _hex(CLEAN.building_edge),
        "road": {k: _hex(v) for k, v in CLEAN.road.items()},
        "road_edge": _hex(CLEAN.road_edge),
        "rail": _hex(CLEAN.rail),
    }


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
        raise EngineError(
            NOT_FOUND,
            f"map data for {entry.map_id!r} is missing: {exc}",
            why="This map's data has not been downloaded yet, or only in part.",
            fix="In the library, select the map and choose Download data, then try again.",
            detail=str(exc),
        ) from exc
    ground = MapLayers(
        extent=(lo, hi),
        cell_classes=inputs.layers.cell_classes,
        cell_spacing=inputs.layers.cell_spacing,
    )
    for size in SIZES:
        _write_atomic(picture_path(entry, key, size), encode_png(render_map(inputs.layers, size)))
        _write_atomic(
            picture_path(entry, key, size, "ground"), encode_png(render_map(ground, size))
        )
    tiles = mapshapes.tile_shapes(inputs.layers, inputs.ids)
    folder = shapes_dir(entry, key)
    for (col, row), features in sorted(tiles.items()):
        doc = {"col": col, "row": row, "features": features}
        text = json.dumps(doc, separators=(",", ":"), ensure_ascii=False)
        _write_atomic(folder / f"{col}_{row}.json", text.encode("utf-8"))
    meta = {
        "key": key,
        "sizes": list(SIZES),
        "tile_m": mapshapes.TILE_M,
        "tiles": len(tiles),
        "notes": list(inputs.notes),
        "provenance": inputs.provenance,
    }
    text = json.dumps(meta, sort_keys=True, indent=1, ensure_ascii=False) + "\n"
    _write_atomic(_meta_path(entry, key), text.encode("utf-8"))
    for old in sorted(_folder(entry).iterdir()):
        if old.name.startswith(key):
            continue
        if old.is_file() and old.suffix in (".png", ".json"):
            old.unlink(missing_ok=True)
        elif old.is_dir() and old.name.endswith("-shapes"):
            shutil.rmtree(old, ignore_errors=True)
    return list(inputs.notes)


def _notes_if_cached(entry: MapEntry, key: str, needed: Path) -> list[str] | None:
    """The notes of a complete cached build for ``key`` that has ``needed``, else None."""
    meta = _meta_path(entry, key)
    if not (needed.exists() and meta.is_file() and shapes_dir(entry, key).is_dir()):
        return None
    try:
        return list(json.loads(meta.read_text(encoding="utf-8"))["notes"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


@engine_function(idempotent=True)
def get_world_map(
    ctx: EngineContext,
    map_id: str,
    size: PictureSize = DEFAULT_SIZE,
    include_data: bool = False,
    kind: PictureKind = "full",
) -> dict[str, Any]:
    """The map picture of a map: a north-up PNG of its core (ground, water, car parks,
    roads, railways, buildings) at 512, 1024 or 2048 pixels per side, drawn from the
    map's cached data and kept on disk until the data or the hand edits change.
    Returns the file path and the world extent in map metres (x east, y north, from
    the map centre; pixel (0, 0) is the north-west corner), so markers from
    list_map_markers can be placed on it. include_data also returns the PNG as base64
    (for the app). kind "ground" draws the ground alone (for under get_map_shapes).
    Reads only cached data, never the network; the first call for a map can take
    several seconds."""
    library = ctx.library
    entry = library.open_map(map_id)
    key = picture_key(library, entry)
    path = picture_path(entry, key, size, kind)
    found = _notes_if_cached(entry, key, path)
    cached = found is not None
    if found is None:
        ctx.progress(0.05, "reading map data")
        notes = build_pictures(library, entry, key)
        ctx.progress(1.0, "done")
    else:
        notes = found
    lo, hi = extent_of(entry)
    out: dict[str, Any] = {
        "map_id": entry.map_id,
        "path": str(path),
        "format": "image/png",
        "kind": kind,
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


@engine_function(idempotent=True)
def get_map_shapes(
    ctx: EngineContext,
    map_id: str,
    west: float,
    south: float,
    east: float,
    north: float,
) -> dict[str, Any]:
    """The map as vector shapes for a part of it, to draw it sharp when zoomed in:
    building outlines, roads (centre lines with their width and class), railways,
    waterways, water and paved areas, each with its stable feature id. The map is cut
    into square tiles of 500 m; the call returns every tile that overlaps the box
    west..east, south..north (map metres, x east, y north from the centre), at most 9
    tiles, so ask for a smaller box when zoomed out. Areas are clipped to their tile;
    lines reach a little past it so strokes join; a building is in one tile only.
    Built with the map picture from cached data, never the network."""
    library = ctx.library
    entry = library.open_map(map_id)
    lo, hi = extent_of(entry)
    if not (west < east and south < north):
        raise EngineError(INVALID_INPUT, "the box needs west < east and south < north")
    box = (max(west, lo), max(south, lo), min(east, hi), min(north, hi))
    if box[0] >= box[2] or box[1] >= box[3]:
        raise EngineError(INVALID_INPUT, f"the box lies outside the map ({lo:g}..{hi:g})")
    wanted = mapshapes.tiles_for(box, (lo, hi))
    if len(wanted) > MAX_SHAPE_TILES:
        raise EngineError(
            INVALID_INPUT,
            f"the box covers {len(wanted)} tiles of {mapshapes.TILE_M:g} m; "
            f"ask for at most {MAX_SHAPE_TILES} at a time",
        )
    key = picture_key(library, entry)
    folder = shapes_dir(entry, key)
    found = _notes_if_cached(entry, key, folder)
    cached = found is not None
    if found is None:
        ctx.progress(0.05, "reading map data")
        build_pictures(library, entry, key)
        ctx.progress(1.0, "done")
    tiles = []
    for col, row in wanted:
        path = folder / f"{col}_{row}.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise EngineError(NOT_FOUND, f"shape tile {col}_{row} cannot be read: {exc}") from exc
        w, s, e, n = mapshapes.tile_rect(col, row, (lo, hi))
        tiles.append(
            {
                "col": col,
                "row": row,
                "bounds": {"west": w, "south": s, "east": e, "north": n},
                "features": doc.get("features", []),
            }
        )
    return {
        "map_id": entry.map_id,
        "key": key,
        "cached": cached,
        "tile_m": mapshapes.TILE_M,
        "grid": mapshapes.tile_grid((lo, hi)),
        "extent": {"west": lo, "east": hi, "south": lo, "north": hi},
        "style": shape_style(),
        "tiles": tiles,
    }
