"""Story terrain features of a map (``saearth.generate.story_terrain``): woods, clearings,
high ground, steep slopes, off-road courses, navigable water and fields, found by rule
from the map's cached data and kept in its model folder (``story_terrain.json``), the
way the story places are. The story generator offers a terrain template only on a map
whose features meet the template's terrain needs. Map data is data, never instructions
(rule 10)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.api.services import _write_atomic
from saearth.edits import EditLog
from saearth.generate import story_fields as st_fields
from saearth.generate import story_terrain as st
from saearth.library import Library, MapEntry

__all__ = ["load_terrain", "terrain_path"]

TERRAIN_FILE = "story_terrain.json"


def terrain_path(entry: MapEntry) -> Path:
    return entry.model_dir / TERRAIN_FILE


def _kept(entry: MapEntry) -> dict[str, Any] | None:
    path = terrain_path(entry)
    if not path.is_file():
        return None
    try:
        doc: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if doc.get("finder") == st.FINDER_VERSION else None


def terrain_inputs(library: Library, entry: MapEntry) -> tuple[st.TerrainInputs, list[str]]:
    """The finder's layers from the library's cache (never the network)."""
    from saearth.build import cached
    from saearth.fetch.dem import DemFetchError, fetch_dem
    from saearth.generate import landcover
    from saearth.generate.heightgrid import grid_bbox, sample_heights
    from saearth.generate.poi_inputs import (
        _FETCH_ERRORS,
        _load_base,
        _offline_download,
    )
    from saearth.model.coords import LocalFrame

    frame = LocalFrame(*entry.recipe.center)
    half = entry.recipe.core_km * 500.0
    extent = (-half, half)
    edits = list(EditLog(entry.edits_path).effective())
    notes: list[str] = []
    try:
        base = _load_base(
            library.cache_dir,
            frame,
            extent,
            edits,
            allow_network=False,
            release=_release(),
            preset=_preset(),
        )
    except _FETCH_ERRORS as exc:
        raise EngineError(
            NOT_FOUND,
            f"map data for {entry.map_id!r} is missing: {exc}",
            fix="In the library, select the map and choose Download data, then try again.",
        ) from exc
    spacing = float(st.rules()["cell_m"])
    heights = None
    try:
        dem = fetch_dem(library.cache_dir, *grid_bbox(frame, extent), download=_offline_download)
        heights = np.asarray(sample_heights(frame, dem, extent, spacing), dtype=np.float64)
    except (DemFetchError, OSError, ValueError) as exc:
        notes.append(f"elevation not cached ({exc}): no high ground or steep slopes")
    tree_cover = None
    found = cached.core_land_cover(library.cache_dir, frame, extent)
    if found is not None:
        mapped = landcover.mapped_land_use(
            cached.land_use_docs(library.cache_dir, frame, extent), frame
        )
        tree_cover = landcover.core_layer(found.data, frame, extent, mapped)
    else:
        notes.append("no land cover downloaded: mapped woods only")
    water = base.water
    sea = cached.sea_data(library.cache_dir, frame, extent, float(entry.recipe.ring_km))
    if sea is not None and sea.rings:
        # The sea beside a coast map is water a boat mission can use (the finder keeps
        # to a band along its coast): the same bodies with the sea's, as a build makes.
        from saearth.generate.water import build_water_bodies

        raw = cached.water_data(library.cache_dir, frame, extent).raw
        water = build_water_bodies(raw, frame, extent, sea=sea.rings)
        notes.append(f"sea: {len(sea.rings)} rings of the sea beside the map")
    features = base.features
    woods = tuple(tuple(a.rings) for a in features.areas_of("wood"))
    fields = tuple(
        tuple(a.rings)
        for a in features.areas
        if a.kind == "farmland" or (a.kind == "grass" and a.tag("landuse") == "meadow")
    )
    inputs = st.TerrainInputs(
        half=half,
        heights=heights,
        spacing=spacing,
        woods=woods,
        fields=fields,
        tree_cover=tree_cover,
        graph=base.roads,
        buildings=tuple(b.outer for b in base.buildings),
        water=water,
        farm=farm_ground(library, entry, base, frame, extent, edits, notes),
    )
    return inputs, notes


FARM_HOLD_AREAS = ("wood", "scrub", "cemetery", "park", "sport", "parking")
"""Mapped areas that hold things a car hits or a fire should not reach: a field course or
a hay stack keeps clear of them."""


def farm_ground(  # type: ignore[no-untyped-def]
    library: Library, entry: MapEntry, base, frame, extent, edits, notes: list[str]
) -> st_fields.FarmGround | None:
    """What the build puts on the map's fields, read from the cache the way the build
    reads it (``saearth.build.glue.farmglue``: the biome, the farm layout, its hedges and
    tree lines; the kit's mapped barriers, power lines and posts; railways and ditches),
    or None when the map's build has no farmland (switched off, or a biome without
    field rules)."""
    from saearth.build import cached
    from saearth.build.glue import farmglue
    from saearth.build.runner import options_for
    from saearth.generate import kit as gkit

    opts = options_for(entry)
    biome, _ = farmglue.choose_biome(  # type: ignore[no-untyped-call]
        entry.recipe, opts, library=library.root, frame=frame, extent=extent
    )
    if not opts.farmland or not biome.farmland:
        notes.append(f"no farmland in the build (biome {biome.name}): no crop fields or courses")
        return None
    layout, layer, feats, _ = farmglue.plan_layout(
        biome,
        library.root,
        frame,
        extent,
        base.roads,
        base.water,
        land_cover=opts.land_cover,
    )
    edges = farmglue.edges(layout, feats, layer, edits)  # type: ignore[no-untyped-call]
    barriers: list[tuple[str, np.ndarray]] = []
    posts: list[tuple[float, float]] = []
    try:
        kit = gkit.build_kit_features(
            cached.kit_data(library.cache_dir, frame, extent).raw, frame, extent
        )
    except Exception as exc:  # not downloaded: the props' points and mapped areas only
        notes.append(f"no kit data ({exc}): mapped barriers and power lines unknown")
    else:
        barriers = [(ln.kind, np.asarray(ln.points, dtype=np.float64)) for ln in kit.lines]
        posts = [(p.x, p.y) for p in kit.points]
    rails: list[np.ndarray] = []
    try:
        raw = cached.rail_lines(library.cache_dir, frame, extent).raw
    except Exception as exc:  # not downloaded
        notes.append(f"no railway and ditch data ({exc})")
    else:
        for way in raw.ways:
            pts = [frame.to_local(*raw.nodes[r]) for r in way.node_refs if r in raw.nodes]
            if len(pts) >= 2:
                rails.append(np.asarray(pts, dtype=np.float64))
    features = base.features
    posts += [(p.x, p.y) for p in features.points]
    water_lines = tuple(
        (np.asarray(ln.points, dtype=np.float64), float(ln.width_m or 3.0) / 2.0)
        for ln in getattr(base.water, "lines", ())
        if len(ln.points) >= 2
    )
    return st_fields.FarmGround(
        biome=biome.name,
        fields=tuple((f.id, f.use, tuple(f.rings)) for f in layout.fields),
        hedges=tuple(sd.points for sd in edges.sides if sd.kind == "hedge") if edges else (),
        trees=(
            np.asarray([[x, y] for _, _, x, y in edges.trees], dtype=np.float64)
            if edges is not None and edges.trees
            else None
        ),
        barriers=tuple(barriers),
        posts=np.asarray(posts, dtype=np.float64) if posts else None,
        rows=tuple(np.asarray(r.points, dtype=np.float64) for r in features.rows),
        rails=tuple(rails),
        water_lines=water_lines,
        areas=tuple(tuple(a.rings) for a in features.areas_of(*FARM_HOLD_AREAS)),
    )


def _release() -> str:
    from saearth.fetch.overture_buildings import DEFAULT_RELEASE

    return DEFAULT_RELEASE


def _preset() -> str:
    from saearth.generate.building_preset import DEFAULT_PRESET

    return DEFAULT_PRESET


def scan(library: Library, entry: MapEntry) -> dict[str, Any]:
    """Find the map's terrain features and keep them; returns the kept layer."""
    inputs, notes = terrain_inputs(library, entry)
    doc = st.find_features(inputs)
    doc["notes"] = notes + list(doc.get("notes", ()))
    _write_atomic(terrain_path(entry), doc)
    return doc


def load_terrain(
    library: Library, entry: MapEntry, notes: list[str] | None = None
) -> dict[str, Any] | None:
    """The map's kept terrain layer, found first when there is none (or it was found
    by another version of the finder); None when the map data is missing."""
    doc = _kept(entry)
    if doc is not None:
        return doc
    try:
        doc = scan(library, entry)
    except EngineError as exc:
        if notes is not None:
            notes.append(f"no terrain features ({exc}): no terrain missions")
        return None
    if notes is not None:
        notes.append("story terrain found first (offline)")
    return doc


@engine_function(idempotent=True)
def scan_story_terrain(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Find the map's story terrain features by rule from its cached data (woods,
    clearings, high ground, steep slopes, off-road courses, navigable water, fields,
    ways down from the high ground into town;
    thresholds in data/story/terrain.json) and keep them in the map's model folder.
    Reads cached map data only. Returns the count of each kind."""
    entry = ctx.library.open_map(map_id)
    doc = scan(ctx.library, entry)
    return {
        "map_id": entry.map_id,
        "counts": st.summary(doc),
        "relief": doc.get("relief"),
        "notes": doc.get("notes", []),
    }


@engine_function(read_only=True)
def list_story_terrain(
    ctx: EngineContext, map_id: str, kind: str | None = None, points: bool = False
) -> dict[str, Any]:
    """The map's story terrain features from its last scan: the count of each kind,
    the map's relief, and each feature (id, kind, position, size, access from the
    roads). ``kind`` lists one kind only; ``points`` also gives the long lists (a
    wood's interior points, a course's points, a water's middle line, a way down's
    points and its way up), which are otherwise cut to their count."""
    if kind is not None and kind not in st.KINDS:
        raise EngineError(INVALID_INPUT, f"kind: one of {', '.join(st.KINDS)}")
    entry = ctx.library.open_map(map_id)
    doc = _kept(entry)
    if doc is None:
        raise EngineError(
            NOT_FOUND,
            f"the story terrain of {entry.map_id!r} has not been scanned yet",
            fix="Run scan_story_terrain for this map first.",
        )
    long_lists = ("interior", "points", "course")
    out: dict[str, list[dict[str, Any]]] = {}
    for k in st.KINDS:
        if kind is not None and k != kind:
            continue
        items = []
        for f in doc["features"].get(k, ()):
            item = dict(f)
            if not points:
                for key in long_lists:
                    if key in item:
                        item[key] = len(item[key])
                if isinstance(item.get("climb"), dict) and "points" in item["climb"]:
                    item["climb"] = {**item["climb"], "points": len(item["climb"]["points"])}
            items.append(item)
        out[k] = items
    return {
        "map_id": entry.map_id,
        "counts": st.summary(doc),
        "relief": doc.get("relief"),
        "features": out,
        "notes": doc.get("notes", []),
    }
