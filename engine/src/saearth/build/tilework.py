"""The tiles stage of a map build: each tile's models made from its own inputs, on all
cores, merged in tile order.

A tile (``saearth.model.coords``, 250 m) is a function of a frozen per-map context
(``TileContext``, sent once to each worker process) and that tile's own inputs
(``TileInputs``: its entries of the per-tile layers, its forest trees and crowns).
``make_tile`` writes only the files named for the tile (``sae_tNNN*``, ``sae_sNNN*``,
``sae_fNNN*``, ``LODsaeNNN*``, ``LODsafNNN*``) and returns everything else it made
(``TileResult``: collision models, model records, notes, counts). ``TileTotals.fold``
takes the results strictly in tile order, so the merged collision, records and notes
are the same however the tiles were scheduled (rule 8; docs/decisions/0018).

``run_tiles`` runs the tiles in a process pool (spawned workers, on every OS), or in
this process with one worker (``SAEARTH_BUILD_WORKERS=1``: the reference and the way to
debug). The first failing tile in tile order fails the build, with the message the
serial loop gave.
"""

from __future__ import annotations

import dataclasses
import functools
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import Future, ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray
from rwfury import Col

from saearth import _platform
from saearth.build import colfit, workpool
from saearth.build import models as gmodels
from saearth.build import tilestore as gtilestore
from saearth.build.glue import (
    atlasglue,
    bizfronts,
    facades,
    forest,
    groundcover,
    lodtex,
    texturing,
)
from saearth.build.options import BuildOptions
from saearth.build.terrain import (
    BRIGHTNESS,
    SPACING,
    STEPS,
    STOCK_TXD,
    bounds_only,
    building_part,
    grid_mesh,
    merge_meshes,
    skirt_mesh,
)
from saearth.generate import _flatten as gflatten
from saearth.generate import canopy as gcanopy
from saearth.generate import nightlook, railbed
from saearth.generate import surfaces as gsurfaces
from saearth.model import coords
from saearth.writers.col import build_col_model
from saearth.writers.dff import write_dff
from saearth.writers.mesh import MeshArrays, TriMesh, join_arrays, weld
from saearth.writers.mesh import merge_meshes as merge_textured

F64 = NDArray[np.float64]

WORKERS_ENV = _platform.BUILD_WORKERS_ENV
"""The environment variable that sets the number of worker processes (1: no pool)."""

CONTEXT_FILE = "tiles-context.pickle"
"""The file (in the build's folder, beside the output) the workers read the context from."""

TILE_FIELDS: dict[str, tuple[str, ...]] = {
    "road_meshes": ("tiles", "decks"),
    "air_meshes": ("tiles",),
    "lots": ("tiles",),
    "bay_lines": ("tiles",),
    "bed_meshes": ("ballast", "track", "old_ballast", "old_track"),
    "structures": ("tiles", "collision"),
    "street_structures": ("tiles", "collision"),
    "building_meshes": ("tiles", "collision", "lod"),
    "channel_meshes": ("tiles",),
}
"""The per-tile layers and their fields keyed by tile index. A tile's inputs carry its
own entries of these fields; the rest of each layer (its look names, its looks) is in
the context as a shell with these fields empty."""

UNDER_ZERO_M = 1.0
"""How far under the game's Z 0 the collision box of a model that reaches under drawn
water is extended (``below_water_cover``)."""


def below_water_cover(
    positions: Any,
    origin: tuple[float, float, float],
    planes: Sequence[tuple[float, float, float, float, float]],
) -> tuple[tuple[float, float, float], ...]:
    """One more point for a model's collision bounds when it reaches under drawn water,
    else none.

    The game draws a model in its distance fade (the last stretch before its draw
    distance, where it is drawn half see-through) after the water, unless it flagged
    the model as underwater when it loaded the placement: its collision box reaching
    under world Z 0 (gta-reversed, read as documentation: ``CFileLoader``'s object
    instance load sets ``m_bUnderwater``; ``RenderScene`` draws the underwater fading
    list, then the water, then the other fading entities). Stock coast models reach
    under the sea at Z 0 and are flagged; a map's inland water stands well above Z 0,
    so its ground tiles were never flagged, and a tile fading in drew its carved river
    bed over the water: a dry river bed with streaks of water, seen at about 300 m in
    game (docs/spikes/108).

    ``positions``: the drawn vertices in the model's frame; ``origin``: its placement
    (map x, y, game Z); ``planes``: the water rectangles as (min x, min y, max x, max y,
    game Z). A model whose box overlaps a rectangle and whose lowest vertex is below its
    level gets a point ``UNDER_ZERO_M`` under game Z 0 (in the model's frame, over the
    middle of its box), so the game flags it and draws it before the water like a stock
    coast model; a stand-in with this model as its only child inherits the flag. The
    fading model still writes depth, so water behind its banks stays hidden. Any other
    model gets nothing and keeps its collision entry byte for byte."""
    if not planes:
        return ()
    pos = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    if pos.size == 0:
        return ()
    lo, hi = pos.min(axis=0), pos.max(axis=0)
    ox, oy, oz = (float(v) for v in origin)
    x0, y0, z0 = lo[0] + ox, lo[1] + oy, lo[2] + oz
    x1, y1 = hi[0] + ox, hi[1] + oy
    under = -oz - UNDER_ZERO_M
    if under >= lo[2]:
        return ()  # already reaches under Z 0: the game flags it as it is
    for px0, py0, px1, py1, level in planes:
        if px0 < x1 and px1 > x0 and py0 < y1 and py1 > y0 and z0 < level:
            return ((float((lo[0] + hi[0]) / 2), float((lo[1] + hi[1]) / 2), float(under)),)
    return ()


LARGEST_START: dict[str, tuple[Any, ...]] = {
    "model": (0, 0, -1),
    "collision": (0, 0, -1, 0),
    "stand-in": (0, 0, -1),
}
"""The largest-model entries before any tile (the build's report)."""


@dataclass(frozen=True)
class TileContext:
    """What every tile reads that is the same for the whole map: sent once to each
    worker. Layers with per-tile fields are shells (``TILE_FIELDS`` emptied)."""

    opts: BuildOptions
    models: Path
    """The folder the tile models are written into."""
    heights: F64
    colours: Any
    lod_full: Any
    lod_heights: F64
    datum: float
    core_origin: tuple[float, float]
    tex: Any
    """The ground texturing without its textures (``texturing.Texturing`` or None)."""
    shells: Mapping[str, Any]
    """Layer name (``TILE_FIELDS``) -> its shell, or None when the map has none."""
    stands: bool
    """The map has forest stands (each tile then gets its trees, maybe none)."""
    stand_kit: Any
    crown_prelit: Any
    crowns: bool
    """The map has long-range crowns (each tile then gets the ones in its square)."""
    surface_grid: Any
    plant_budget: Any
    looks: Any
    """The facades' looks (``facade_plan.looks``) or None."""
    atlas_plan: Any
    night_rules: nightlook.NightRules
    lod_img: bool
    """The stand-ins have their picture (``lodtex.picture``)."""
    lod_tiles: frozenset[int]
    water_planes: tuple[tuple[float, float, float, float, float], ...] = ()
    """The drawn water rectangles as (min x, min y, max x, max y, game Z): models that
    reach under one are flagged for the game (``below_water_cover``)."""


@dataclass(frozen=True)
class TileInputs:
    """One tile's own inputs."""

    index: int
    slices: Mapping[str, Mapping[str, Mapping[int, Any]] | None]
    """Layer name -> field -> {index: entry} (empty when the tile has none)."""
    biz_parts: Mapping[int, Any]
    sign_parts: Mapping[int, Any]
    stands: Any
    """The tile's trees (``Stands.select`` of them, maybe empty), or None."""
    crowns: Any
    """The long-range crowns in the tile's square (``CanopyPoints``), or None."""


@dataclass
class TileResult:
    """What one tile made besides its files, in the order the serial loop made it."""

    index: int
    col_models: list[Any] = field(default_factory=list)
    records: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    largest: dict[str, tuple[Any, ...]] = field(default_factory=dict)
    """Largest entries seen in this tile, by key in the order first seen."""
    zero_area_faces: int = 0
    night: dict[str, int] = field(default_factory=lambda: {"models": 0, "night": 0, "lights": 0})
    stand: dict[str, int] = field(default_factory=lambda: {"trees": 0, "boxes": 0, "tiles": 0})
    flat: dict[str, float] = field(
        default_factory=lambda: {"removed": 0, "before": 0, "after": 0, "seconds": 0.0}
    )


class CollisionReach(Exception):
    """A collision vertex outside the COL3 range (``colfit.check_part``): raised by a
    tile with the point, so the build can name the features there."""

    def __init__(self, name: str, point: tuple[float, float, float], origin: tuple[float, ...]):
        super().__init__(name, point, origin)
        self.name = name
        self.point = point
        self.origin = origin


@dataclass
class TileTotals:
    """The merge: the tiles' results folded strictly in tile order."""

    col_models: list[Any]
    records: list[dict[str, Any]]
    notes: list[str]
    largest: dict[str, tuple[Any, ...]]
    night: dict[str, int]
    stand: dict[str, int]
    flat: dict[str, float]
    zero_area_faces: int = 0
    next_index: int = 0

    def fold(self, result: TileResult) -> None:
        if result.index != self.next_index:
            raise RuntimeError(
                f"tile {result.index} merged out of order (expected tile {self.next_index})"
            )
        self.next_index += 1
        self.col_models.extend(result.col_models)
        self.records.extend(result.records)
        self.notes.extend(result.notes)
        for key, value in result.largest.items():
            # Same as the serial loop's setdefault and max (keys in first-seen order).
            start = self.largest.get(key, LARGEST_START.get(key, (0, 0, "")))
            self.largest[key] = max(start, value)
        self.zero_area_faces += result.zero_area_faces
        for key, count in result.night.items():
            self.night[key] += count
        for key, count in result.stand.items():
            self.stand[key] += count
        for key, amount in result.flat.items():
            self.flat[key] += amount


# --- the parent's side: context, inputs ---------------------------------------------


SHELL_KEEPS: dict[str, tuple[str, ...]] = {"building_meshes": ("look_names",)}
"""Layers whose shell keeps, besides the per-tile fields, only the fields a tile reads
(the others are emptied): a tile reads the building meshes' look names (``textured`` and
``facades.building_part``); their doors, colours, counts and notes it never reads, and
they change with any building edit, so in the shell they would change every tile's key
(``saearth.build.tilestore``)."""


def shell(layer: Any, name: str) -> Any:
    """``layer`` with its per-tile fields emptied (None stays None); for the layers of
    ``SHELL_KEEPS`` also every field a tile does not read."""
    if layer is None:
        return None
    emptied: dict[str, Any] = {f: {} for f in TILE_FIELDS[name]}
    keep = SHELL_KEEPS.get(name)
    if keep is not None:
        for f in dataclasses.fields(layer):
            if f.name in emptied or f.name in keep:
                continue
            value = getattr(layer, f.name)
            if isinstance(value, tuple):
                emptied[f.name] = ()
            elif isinstance(value, list):
                emptied[f.name] = []
            elif isinstance(value, Mapping):
                emptied[f.name] = {}
    return dataclasses.replace(layer, **emptied)


def tile_slice(layer: Any, name: str, index: int) -> dict[str, dict[int, Any]] | None:
    """The tile's own entries of a layer's per-tile fields."""
    if layer is None:
        return None
    out: dict[str, dict[int, Any]] = {}
    for f in TILE_FIELDS[name]:
        by_tile = getattr(layer, f)
        out[f] = {index: by_tile[index]} if index in by_tile else {}
    return out


def stands_by_tile(stands: Any, count: int) -> list[Any]:
    """Each tile's trees (``Stands.select``, in their order in ``stands``)."""
    tiles = np.asarray(stands.tile)
    order = np.argsort(tiles, kind="stable")
    keys = tiles[order]
    wanted = np.arange(count)
    first = np.searchsorted(keys, wanted, side="left")
    last = np.searchsorted(keys, wanted, side="right")
    return [stands.select(order[a:b]) for a, b in zip(first.tolist(), last.tolist(), strict=True)]


def crowns_by_tile(crowns: Any, count: int) -> list[Any]:
    """Each tile's long-range crowns (those in its square, as ``lod_canopy`` takes them)."""
    out = []
    for index in range(count):
        b = coords.tile_bounds(index)
        out.append(gcanopy.points_in_box(crowns, b.min_x, b.min_y, b.max_x, b.max_y))
    return out


def without_textures(tex: Any) -> Any:
    """The ground texturing as the tiles use it: its texture images and its note stay
    behind (the note ends with the seconds it took, which no tile reads and which would
    change the tiles' keys in the store from one build to the next)."""
    if tex is None:
        return None
    return dataclasses.replace(tex, textures=[], note="")


def features_near(buildings: Iterable[Any], x: float, y: float) -> list[str]:
    """Building footprints within 5 m of a point (to name them when a collision vertex
    is out of range)."""
    out = []
    for b in buildings:
        ring = np.asarray(b.outer, dtype=np.float64)
        if (ring[:, 0].min() - 5 <= x <= ring[:, 0].max() + 5) and (
            ring[:, 1].min() - 5 <= y <= ring[:, 1].max() + 5
        ):
            out.append(str(b.id) + (f" ({b.osm_ref})" if getattr(b, "osm_ref", None) else ""))
    return out


# --- running ------------------------------------------------------------------------


def worker_count(count: int) -> int:
    """Worker processes for ``count`` tiles (``workpool.worker_count``)."""
    return workpool.worker_count(count)


IN_PROCESS_MAX = 8
"""Tiles to make at most in this process instead of starting the pool: a rebuild that
takes all but a few tiles from the store does not pay for starting the workers."""
RESTORE_THREADS = 8
"""Threads that copy stored tiles into the output folder."""


@dataclass
class TileRun:
    """How the tiles of a build were come by."""

    made: int = 0
    reused: int = 0
    """Taken from the store (``saearth.build.tilestore``)."""
    audited: int = 0
    """Taken from the store and made again to compare (the reuse audit)."""
    keys: list[str] = field(default_factory=list)
    """Each tile's key in the store, in tile order (empty without a store)."""


@dataclass(frozen=True)
class TileJob:
    """One tile to make: its inputs, and with a store its key there and what to do."""

    inputs: TileInputs
    store: gtilestore.TileStore | None = None
    key: str = ""
    reuse: bool = False
    """The store has the tile: copy it from there (with the audit, make it again too)."""
    scratch: Path | None = None
    """Where the audit makes a stored tile again."""


def run_tiles(
    ctx: TileContext,
    inputs_of: Callable[[int], TileInputs],
    count: int,
    *,
    within: Callable[[int, int, str], None],
    features_at: Callable[[float, float], Iterable[str]],
    fold: Callable[[TileResult], None],
    workers: int,
    check_every: int,
    scratch: Path,
    make: Callable[[TileContext, TileInputs], TileResult] | None = None,
    store: gtilestore.TileStore | None = None,
) -> TileRun:
    """Make every tile and give the results to ``fold`` in tile order. ``within``
    reports progress (and may raise to stop the build) every ``check_every`` tiles, as
    the serial loop did; while a result is awaited the build's heartbeat runs the stop
    check. The first failing tile in tile order fails the call. With a pool the context
    goes to the workers through a file in ``scratch`` (removed after). ``make`` (a
    module-level function, so workers can import it) stands in for ``build_tile`` in
    tests. With a ``store`` a tile whose key is stored is copied from there (and, with
    the reuse audit, made again and compared); every tile made is stored."""
    make = build_tile if make is None else make
    run = TileRun()
    jobs: list[TileJob] = []
    for index in range(count):
        inputs = inputs_of(index)
        if store is None:
            jobs.append(TileJob(inputs))
            continue
        key = store.key(inputs)
        run.keys.append(key)
        jobs.append(TileJob(inputs, store, key, store.has(key), scratch))
    copied = [j for j in jobs if j.reuse and not j.store.audit]  # type: ignore[union-attr]
    work = [j for j in jobs if not (j.reuse and not j.store.audit)]  # type: ignore[union-attr]
    run.reused = sum(1 for j in jobs if j.reuse)
    run.audited = len(work) - sum(1 for j in work if not j.reuse)
    run.made = len(jobs) - run.reused
    restore = ThreadPoolExecutor(RESTORE_THREADS) if copied else None
    try:
        restored = {
            j.inputs.index: restore.submit(_restore, make, ctx, j)  # type: ignore[union-attr]
            for j in copied
        }
        if workers <= 1 or len(work) <= IN_PROCESS_MAX:
            for job in jobs:
                index = job.inputs.index
                if index % check_every == 0:
                    within(index, count, f"tile {index} of {count}")
                if index in restored:
                    fold(_wait(restored[index], index))
                else:
                    fold(_named(functools.partial(run_job, make, ctx, job), features_at))
            return run
        _pooled(ctx, jobs, restored, make, within, features_at, fold, workers, check_every, scratch)
        return run
    finally:
        if restore is not None:
            restore.shutdown(wait=True, cancel_futures=True)


def _pooled(
    ctx: TileContext,
    jobs: list[TileJob],
    restored: Mapping[int, Future[TileResult]],
    make: Callable[[TileContext, TileInputs], TileResult],
    within: Callable[[int, int, str], None],
    features_at: Callable[[float, float], Iterable[str]],
    fold: Callable[[TileResult], None],
    workers: int,
    check_every: int,
    scratch: Path,
) -> None:
    count = len(jobs)
    # The context goes by file, not by pipe (``workpool.write_context``).
    context_file = scratch / CONTEXT_FILE
    workpool.write_context(ctx, context_file)
    try:
        pool = ProcessPoolExecutor(
            max_workers=min(workers, max(1, count - len(restored))),
            mp_context=_platform.process_context(),
            initializer=_start_worker,
            initargs=(str(context_file),),
        )
        try:
            futures: dict[int, Future[TileResult]] = {
                job.inputs.index: pool.submit(_tile_in_worker, make, job)
                for job in jobs
                if job.inputs.index not in restored
            }
            for index in range(count):
                if index % check_every == 0:
                    within(index, count, f"tile {index} of {count}")
                future = restored.get(index) or futures[index]
                fold(_named(functools.partial(_wait, future, index), features_at))
        finally:
            # A failed or stopped build lets the running tiles finish (well under a
            # second each), so nothing writes into the output folder after this returns.
            pool.shutdown(wait=True, cancel_futures=True)
    finally:
        context_file.unlink(missing_ok=True)


def run_job(
    make: Callable[[TileContext, TileInputs], TileResult], ctx: TileContext, job: TileJob
) -> TileResult:
    """Make one tile (without a store, or not stored yet: and store it), or with the
    reuse audit make a stored one again, compare, and copy the stored one."""
    if job.store is None:
        return make(ctx, job.inputs)
    if job.reuse:
        assert job.scratch is not None
        files, result = gtilestore.audit_tile(
            make, ctx, job.inputs, job.store, job.key, job.scratch
        )
        gtilestore.write_files(ctx.models, files)
        return result  # type: ignore[no-any-return]
    result = make(ctx, job.inputs)
    files = gtilestore.read_files(ctx.models, gtilestore.tile_files(result))
    job.store.save(job.key, files, result)
    return result


def _restore(
    make: Callable[[TileContext, TileInputs], TileResult], ctx: TileContext, job: TileJob
) -> TileResult:
    """A stored tile copied into the output folder; one that cannot be read is made
    again (and stored)."""
    assert job.store is not None
    stored = job.store.load(job.key)
    if stored is None:
        return run_job(make, ctx, dataclasses.replace(job, reuse=False))
    files, result = stored
    gtilestore.write_files(ctx.models, files)
    return result  # type: ignore[no-any-return]


def _wait(future: Future[TileResult], index: int) -> TileResult:
    return workpool.wait(
        future,
        lambda exc: RuntimeError(
            f"a worker process of the tiles stage ended unexpectedly (at tile {index}; "
            "out of memory, or stopped from outside); the build stopped. "
            f"{WORKERS_ENV}=1 builds the tiles in one process."
        ),
    )


def _named(
    make: Callable[[], TileResult], features_at: Callable[[float, float], Iterable[str]]
) -> TileResult:
    """A tile's result; a collision vertex out of range fails with the serial loop's
    message, naming the features there."""
    try:
        return make()
    except CollisionReach as reach:
        colfit.check_part([reach.point], reach.origin, reach.name, features_at)
        raise  # check_part raises for the same point; this is not reached


_start_worker = workpool.start_worker


def _tile_in_worker(
    make: Callable[[TileContext, TileInputs], TileResult], job: TileJob
) -> TileResult:
    return run_job(make, workpool.context(), job)


def build_tile(ctx: TileContext, inputs: TileInputs) -> TileResult:
    """``make_tile`` of the tile the inputs are for."""
    return make_tile(inputs.index, ctx, inputs)


# --- one tile -----------------------------------------------------------------------


def make_tile(index: int, ctx: TileContext, inputs: TileInputs) -> TileResult:
    """Make and write tile ``index``'s models (ground, street, forest, with their
    stand-ins); return its collision models, records, notes and counts."""
    if inputs.index != index:
        raise ValueError(f"inputs of tile {inputs.index} given for tile {index}")
    result = TileResult(index)
    layers: dict[str, Any] = {}
    for name in TILE_FIELDS:
        base = ctx.shells.get(name)
        # The tile's own entries in the layer's shell: the layer as the tile sees it.
        layers[name] = (
            None if base is None else dataclasses.replace(base, **(inputs.slices[name] or {}))
        )
    has_buildings = layers["building_meshes"] is not None
    for whole in _tile_parts(index, ctx, inputs, layers, result):
        for part in gmodels.split_to_limit(whole):
            result.notes.extend(part.notes)
            result.records.append(_write_part(part, ctx, result, has_buildings))
    return result


def _night_extras(
    mesh: Any, kind: str, lights: bool, ctx: TileContext, result: TileResult
) -> tuple[Any, list[Any]]:
    """(night colours or None, effects) of a model by the rules of
    ``saearth.generate.nightlook``."""
    arr = gmodels.as_arrays(mesh)
    result.night["models"] += 1
    night = nightlook.night_colours(arr, ctx.night_rules, kind) if ctx.opts.night_colours else None
    effects = (
        nightlook.lights_for(arr, ctx.night_rules, kind) if (ctx.opts.lights and lights) else []
    )
    result.night["night"] += int(night is not None)
    result.night["lights"] += len(effects)
    return night, effects


def _flat_ground(arr: MeshArrays, opts: BuildOptions, result: TileResult) -> MeshArrays:
    """The ground model with the flat interior vertices of its ground and road surfaces
    removed (drawn only; ``generate._flatten``)."""
    if not opts.flatten:
        return arr
    t0 = time.time()
    names = [m.texture or "" for m in arr.materials]
    ok = np.array([n.startswith(("sae_g_", "sae_r_")) for n in names], dtype=bool)
    tri, mats, removed = gflatten.flatten(
        arr.positions,
        arr.triangles,
        arr.face_materials,
        arr.uvs,
        arr.colors,
        ok[arr.face_materials],
    )
    result.flat["removed"] += removed
    result.flat["before"] += arr.triangle_count
    result.flat["after"] += len(tri)
    result.flat["seconds"] += time.time() - t0
    if removed == 0:
        return arr
    return weld(
        MeshArrays(
            positions=arr.positions,
            triangles=tri,
            face_materials=mats,
            materials=arr.materials,
            uvs=arr.uvs,
            colors=arr.colors,
            normals=arr.normals,
        )
    )


def _lod_textured(mesh: TriMesh, ground_tris: int, index: int, has_lod_img: bool) -> MeshArrays:
    """The stand-in welded; with the stand-in picture its ground (grid, skirts, decks:
    the first ``ground_tris`` triangles) on the tile's square of it, the rest (building
    masses, crowns) in their own colours."""
    arr = gmodels.as_arrays(mesh)
    if not has_lod_img:
        return weld(arr)
    first = np.arange(arr.triangle_count) < ground_tris
    ground_part = gmodels.select_triangles(arr, first)
    rest = gmodels.select_triangles(arr, ~first)
    assert ground_part is not None
    textured = lodtex.textured_ground(
        TriMesh(
            positions=ground_part.positions,
            triangles=[tuple(t) for t in ground_part.triangles.tolist()],
        ),
        index,
    )
    if rest is not None:
        # Untextured pieces (crowns of street trees) join the building masses'
        # material on its plain point: one material less to draw (docs/spikes/28).
        rest = lodtex.plain_on_bays(rest)
    return weld(textured if rest is None else join_arrays([textured, rest]))


def _distances(opts: BuildOptions) -> dict[str, tuple[float, float]]:
    return {
        "ground": (opts.tile_distance, opts.lod_distance),
        "street": (opts.street_distance, 0.0),
        "forest": (opts.forest_distance, opts.forest_lod_distance),
    }


LOD_PREFIX = {"ground": "LODsae", "forest": "LODsaf"}


def _see_largest(result: TileResult, key: str, value: tuple[Any, ...]) -> None:
    start = result.largest.get(key, LARGEST_START.get(key, (0, 0, "")))
    result.largest[key] = max(start, value)


def _write_part(
    part: gmodels.ModelPart,
    ctx: TileContext,
    result: TileResult,
    has_buildings: bool,
) -> dict[str, Any]:
    """Write one model of a tile (drawn mesh, collision entry, stand-in and its bounds
    entry); the ids are given later (``saearth.build.ids``)."""
    opts = ctx.opts
    pname = part.name + part.part
    distances = _distances(opts)
    atlasglue.check_unatlased(part.mesh, ctx.atlas_plan, pname)
    night, effects = _night_extras(part.mesh, part.kind, part.kind == "ground", ctx, result)
    write_dff(
        part.mesh,
        ctx.models / f"{pname}.dff",
        model_name=pname,
        ambient=0.0,
        diffuse=0.0,
        night_colors=night,
        effects=effects,
    )
    cmesh = part.collision.to_trimesh()
    if cmesh is not None:
        bad = colfit.outside_point(cmesh.positions)
        if bad is not None:
            raise CollisionReach(pname, bad, tuple(part.origin))
    # The collision box covers everything the model draws (big buildings reach past
    # the tile; docs/spikes/22-junction-mouths.md), and reaches under game Z 0 when
    # the model reaches under drawn water (docs/spikes/108).
    cover = forest.bounds_corners(part.mesh)
    under = below_water_cover(part.mesh.positions, part.origin, ctx.water_planes)
    if under:
        cover = [*cover, *under]
    col_model = build_col_model(
        cmesh,
        model_name=pname,
        materials=[int(v) for v in part.collision.materials] if cmesh is not None else None,
        cover=cover,
        boxes=part.collision.boxes,
    )
    result.col_models.append(col_model)
    if cmesh is not None:
        # Zero-area faces are left out by the writer (each would be an invisible wall).
        result.zero_area_faces += cmesh.triangle_count - len(col_model.faces)
    lo_c, hi_c = col_model.bounds.min, col_model.bounds.max
    record: dict[str, Any] = {
        "name": pname,
        "kind": part.kind,
        "tile": part.tile,
        "origin": part.origin,
        "txd": part.txd,
        "distance": distances[part.kind][0],
        "lod": None,
        "vertices": part.mesh.vertex_count,
        "triangles": part.mesh.triangle_count,
        "cells": gmodels.cells_touched(
            (lo_c[0] + part.origin[0], lo_c[1] + part.origin[1]),
            (hi_c[0] + part.origin[0], hi_c[1] + part.origin[1]),
        ),
    }
    key = part.kind
    _see_largest(result, f"{key} model", (part.mesh.vertex_count, part.mesh.triangle_count, pname))
    if part.kind == "ground" and has_buildings:
        one = Col()
        one.models = [col_model]
        entry = (len(col_model.vertices), len(col_model.faces), part.tile, len(one.to_bytes()))
        _see_largest(result, "collision", entry)
        _see_largest(result, "model", (part.mesh.vertex_count, part.mesh.triangle_count, part.tile))
    if part.lod is not None:
        lod_name = f"{LOD_PREFIX[part.kind]}{part.tile:03d}{part.part}"
        reach = None
        if opts.lod_inset > 0:
            reach = max(
                coords.CORE_HALF_M - opts.lod_inset - max(abs(part.origin[0]), abs(part.origin[1])),
                1.0,
            )
        lod_night, _ = _night_extras(part.lod, "standin", False, ctx, result)
        write_dff(
            part.lod,
            ctx.models / f"{lod_name}.dff",
            model_name=lod_name,
            ambient=0.0,
            diffuse=0.0,
            max_bounding_radius=reach,
            night_colors=lod_night,
        )
        if opts.lod_col:
            result.col_models.append(
                bounds_only(lod_name, part.lod, part.origin, opts.lod_inset)  # type: ignore[arg-type]
            )
        record["lod"] = lod_name
        record["lod_txd"] = part.lod_txd
        record["lod_distance"] = distances[part.kind][1]
        record["lod_vertices"] = part.lod.vertex_count
        _see_largest(
            result, f"{key} stand-in", (part.lod.vertex_count, part.lod.triangle_count, lod_name)
        )
        if part.kind == "ground" and has_buildings:
            _see_largest(
                result, "stand-in", (part.lod.vertex_count, part.lod.triangle_count, part.tile)
            )
    return record


def _tile_parts(
    index: int,
    ctx: TileContext,
    inputs: TileInputs,
    layers: Mapping[str, Any],
    result: TileResult,
) -> Sequence[gmodels.ModelPart]:
    """The tile's whole models (ground, street, forest) before the vertex-limit split:
    the body of the serial tile loop, unchanged in what it computes."""
    opts = ctx.opts
    road_meshes = layers["road_meshes"]
    air_meshes = layers["air_meshes"]
    lots = layers["lots"]
    bed_meshes = layers["bed_meshes"]
    structures = layers["structures"]
    street_structures = layers["street_structures"]
    building_meshes = layers["building_meshes"]
    channel_meshes = layers.get("channel_meshes")
    biz_parts = inputs.biz_parts
    sign_parts = inputs.sign_parts
    stands = inputs.stands
    crowns = inputs.crowns
    stand_kit = ctx.stand_kit
    heights = ctx.heights
    colours = ctx.colours
    lod_full = ctx.lod_full
    lod_heights = ctx.lod_heights
    tex = ctx.tex
    datum = ctx.datum
    has_lod_img = ctx.lod_img
    tile_col, tile_row = coords.tile_col_row(index)
    bounds = coords.tile_bounds(index)
    row0 = tile_row * STEPS
    col0 = tile_col * STEPS
    patch = heights[row0 : row0 + STEPS + 1, col0 : col0 + STEPS + 1]
    origin = (
        (bounds.min_x + bounds.max_x) / 2,
        (bounds.min_y + bounds.max_y) / 2,
        float((patch.min() + patch.max()) / 2),
    )
    name = f"sae_t{index:03d}"
    mesh = grid_mesh(heights, colours, row0, col0, 1, origin)
    visual = None
    if tex is not None:
        visual = [
            texturing.ground_mesh(tex, heights, SPACING, ctx.core_origin, row0, col0, STEPS, origin)
        ]
    road_parts = []
    if road_meshes is not None:
        road_parts = [
            part[index] for part in (road_meshes.tiles, road_meshes.decks) if index in part
        ]
    if air_meshes is not None and index in air_meshes.tiles:
        # Paved airfield: drawn and collided like a road surface (grey: ROAD).
        road_parts.append(air_meshes.tiles[index])
    air_part = air_meshes.tiles.get(index) if air_meshes is not None else None
    for road_part in road_parts:
        if visual is not None:
            visual.append(
                texturing.road_mesh(
                    tex,
                    road_part,
                    (origin[0], origin[1], origin[2] + datum),
                    airfield=road_part is air_part,
                    deck=road_meshes is not None and road_part is road_meshes.decks.get(index),
                )
            )
        # Road surface (with skirts) and bridge decks join the tile's own model and
        # collision: no extra objects.
        fields = road_part.trimesh_fields((origin[0], origin[1], origin[2] + datum))
        road = TriMesh(
            positions=fields["positions"],
            triangles=fields["triangles"],
            colors=[
                (int(r * BRIGHTNESS), int(g * BRIGHTNESS), int(b * BRIGHTNESS), a)
                for r, g, b, a in fields["colors"]
            ],
        )
        mesh = merge_meshes([mesh, road])
    chan_part = None
    chan_col = None
    if channel_meshes is not None and index in channel_meshes.tiles:
        # The channels' finer ground (docs/spikes/110): drawn over the grid, which is
        # lowered under it, and collided on its coarser squares (``SUB_COL``).
        chan_part = channel_meshes.tiles[index]
        chan_col = channel_meshes.col_tiles[index]
        local = chan_col.positions - np.asarray(origin, dtype=np.float64)
        mesh = merge_meshes(
            [
                mesh,
                TriMesh(
                    positions=[tuple(p) for p in local.tolist()],
                    triangles=[tuple(t) for t in chan_col.triangles.tolist()],
                    colors=[(128, 128, 128, 255)] * len(local),
                ),
            ]
        )
        if visual is not None:
            visual.append(texturing.channel_mesh(tex, chan_part, origin))
    if visual is not None and lots is not None and index in lots.tiles:
        visual.append(texturing.area_mesh(tex, lots.tiles[index], origin, "paved"))
    bay_lines = layers.get("bay_lines")
    if visual is not None and bay_lines is not None and index in bay_lines.tiles:
        # Drawn only, over the paving: the graded ground under them is the collision.
        visual.append(texturing.area_mesh(tex, bay_lines.tiles[index], origin, "bay_line"))
    if visual is not None and bed_meshes is not None:
        # Drawn only: the graded ground under the bed is the collision.
        for bed_tiles, bed_look in (
            (bed_meshes.ballast, "ballast"),
            (bed_meshes.track, "track"),
        ):
            if index in bed_tiles:
                visual.append(texturing.area_mesh(tex, bed_tiles[index], origin, bed_look))
        for bed_tiles, bed_look in (
            (bed_meshes.old_ballast, railbed.OLD_BALLAST_LOOK),
            (bed_meshes.old_track, "track"),
        ):
            if index in bed_tiles:
                visual.append(
                    texturing.area_mesh(tex, bed_tiles[index], origin, bed_look, own_colours=True)
                )
    lod_mesh = grid_mesh(
        lod_heights,
        lod_full if tex is not None else colours,
        row0,
        col0,
        opts.lod_stride,
        origin,
    )
    if opts.skirts > 0:
        lod_mesh = merge_meshes(
            [
                lod_mesh,
                skirt_mesh(
                    lod_heights,
                    lod_full if tex is not None else colours,
                    row0,
                    col0,
                    opts.lod_stride,
                    origin,
                    opts.skirts,
                ),
            ]
        )
        if visual is not None:
            visual.append(skirt_mesh(heights, None, row0, col0, 1, origin, opts.skirts, tex))
    lod_ground_tris = lod_mesh.triangle_count
    if has_lod_img and road_meshes is not None and index in road_meshes.decks:
        # Bridge decks stand in the stand-in too (they draw as road in its picture).
        fields = road_meshes.decks[index].trimesh_fields((origin[0], origin[1], origin[2] + datum))
        lod_mesh = merge_meshes(
            [
                lod_mesh,
                TriMesh(
                    positions=fields["positions"],
                    triangles=fields["triangles"],
                    colors=[(128, 128, 128, 255)] * len(fields["positions"]),
                ),
            ]
        )
        lod_ground_tris = lod_mesh.triangle_count
    if has_lod_img and structures is not None and index in structures.tiles:
        # Piers, parapets and girders as they are built, on the stand-in's plain wall
        # point (docs/spikes/28).
        bridge_lod = texturing.stand_in_structures(
            structures,
            structures.tiles[index],
            (origin[0], origin[1], origin[2] + datum),
            BRIGHTNESS,
        )
        if bridge_lod is not None:
            lod_mesh = merge_meshes([lod_mesh, lodtex.stand_in_masses(bridge_lod, plain=True)])
    # Trees of the tile: a forest model of their own (docs/spikes/27).
    tile_trees = None
    if stands is not None:
        tile_trees = stand_kit.tile(stands, index, origin, 1 << 30)
        result.stand["trees"] += tile_trees.trees
        result.stand["boxes"] += len(tile_trees.boxes)
        result.stand["tiles"] += int(tile_trees.trees > 0)
    crown_mesh = None
    tile_points = crowns
    if (
        crowns is not None
        and opts.lod_look
        and tile_trees is not None
        and tile_trees.mesh is not None
    ):
        # The forest stand-in's crowns at the trees' own places (docs/spikes/27), lumpy
        # tree tops in the trees' own colour and light (docs/spikes/28).
        tile_points = forest.tile_crowns(stands, stand_kit, index)
        tile_colours = (
            forest.tile_crown_colours(stands, index, ctx.crown_prelit)
            if ctx.crown_prelit is not None and tile_points is not None
            else None
        )
    else:
        tile_colours = None
    if tile_points is not None:
        crown_mesh = groundcover.lod_canopy(
            tile_points,
            lod_heights,
            SPACING,
            opts.lod_stride,
            index,
            origin,
            BRIGHTNESS,
            shape="lumpy"
            if tile_colours is not None
            else ("round" if opts.round_crowns else "cone"),
            colour=forest.CROWN_COLOUR if stands is not None else None,
            crown_colors=tile_colours,
        )
        if crown_mesh is not None and (tile_trees is None or tile_trees.mesh is None):
            # No forest model here (stock trees only): the crowns stay in the tile's own
            # stand-in.
            lod_mesh = merge_meshes([lod_mesh, crown_mesh])
            crown_mesh = None
    col_mesh = mesh
    struct_mats: list[int] = []
    shift = (origin[0], origin[1], origin[2] + datum)
    if structures is not None:
        # Bridge and roadside structures: drawn and collided from separate meshes
        # (double-sided guardrails draw both faces, collide with one).
        if index in structures.tiles:
            part = texturing.structure_mesh(
                tex, structures, structures.tiles[index], shift, BRIGHTNESS
            )
            if visual is not None:
                visual.append(part)
            else:
                mesh = merge_meshes([mesh, part])
        if index in structures.collision:
            cpart = structures.collision[index]
            col_mesh = merge_meshes([col_mesh, texturing.structure_collision(cpart, shift)])
            struct_mats = [gsurfaces.sa_id(gsurfaces.Surface(int(v))) for v in cpart.surfaces]
    street_mesh = None
    street_col = gmodels.Collision.empty()
    if street_structures is not None:
        # Walks, steps, sidewalks and kerbs (docs/spikes/23-streetscape-ground.md): a
        # model of their own with their collision (docs/spikes/27).
        sst = street_structures
        if index in sst.tiles:
            street_mesh = texturing.structure_mesh(tex, sst, sst.tiles[index], shift, BRIGHTNESS)
        if index in sst.collision:
            cpart = sst.collision[index]
            street_col = gmodels.Collision.from_trimesh(
                texturing.structure_collision(cpart, shift),
                [gsurfaces.sa_id(gsurfaces.Surface(int(v))) for v in cpart.surfaces],
            )
        if street_mesh is None and street_col.face_count:
            # Collision with nothing drawn stays with the ground.
            col_mesh = merge_meshes([col_mesh, street_col.to_trimesh()])  # type: ignore[list-item]
            struct_mats = struct_mats + [int(v) for v in street_col.materials]
            street_col = gmodels.Collision.empty()
    if visual is not None:
        mesh = merge_textured(visual)
    col_materials = None
    surface_grid = ctx.surface_grid
    plant_budget = ctx.plant_budget
    if surface_grid is not None:
        col_materials = groundcover.col_materials(
            plant_budget if plant_budget is not None else surface_grid,
            row0,
            col0,
            STEPS,
            road_parts,
            road_meshes,
            index,
            slivers=plant_budget is not None,
        )
        if channel_meshes is not None:
            col_materials = groundcover.channel_materials(
                col_materials, channel_meshes, chan_col, row0, col0, STEPS
            )
        col_materials = col_materials + struct_mats
    if building_meshes is not None:
        # Buildings join the tile's ground model, collision and stand-in.
        if index in building_meshes.tiles:
            if building_meshes.textured:
                part = facades.building_part(
                    building_meshes.tiles[index],
                    shift,
                    building_meshes,
                    ctx.looks,
                )
                part = atlasglue.apply(part, ctx.atlas_plan)
            else:
                part = building_part(building_meshes.tiles[index], shift)
            mesh = merge_textured([mesh, part]) if tex is not None else merge_meshes([mesh, part])
        if tex is not None and index in biz_parts:
            # Business fronts: fascia boards and awnings (docs/spikes/26).
            mesh = merge_textured(
                [
                    mesh,
                    atlasglue.apply(bizfronts.faces_mesh(biz_parts[index], shift), ctx.atlas_plan),
                ]
            )
        if tex is not None and index in sign_parts:
            # Name signs: the tile's own atlas (a TXD whose parent is the map's).
            mesh = merge_textured([mesh, bizfronts.faces_mesh(sign_parts[index], shift)])
        if index in building_meshes.collision:
            col_mesh = merge_meshes(
                [col_mesh, building_part(building_meshes.collision[index], shift)]
            )
        if index in building_meshes.lod:
            lod_part = building_part(building_meshes.lod[index], shift)
            if has_lod_img:
                # Walls with a window per bay and storey (docs/spikes/28).
                lod_part = lodtex.stand_in_masses(lod_part)
            lod_mesh = merge_meshes([lod_mesh, lod_part])
    tile_txd = texturing.TXD_NAME if tex is not None else STOCK_TXD
    if tex is not None and index in sign_parts:
        tile_txd = f"saes{index}"
    want_lod = not (opts.no_lod or (opts.lod_count and index not in ctx.lod_tiles))
    x0, y0, x1, y1 = bounds.min_x, bounds.min_y, bounds.max_x, bounds.max_y
    ground_col = gmodels.Collision.from_trimesh(
        col_mesh, groundcover.pad_building(col_materials, col_mesh)
    )
    if channel_meshes is not None and col_materials is not None:
        ground_col = groundcover.without_covered(ground_col, channel_meshes, row0, col0, STEPS)
    planned = [
        gmodels.ModelPart(
            name=name,
            kind="ground",
            tile=index,
            origin=origin,
            mesh=_flat_ground(weld(mesh), opts, result),
            collision=ground_col,
            lod=(
                _lod_textured(lod_mesh, lod_ground_tris, index, has_lod_img) if want_lod else None
            ),
            bounds=(x0, y0, x1, y1),
            txd=tile_txd,
            lod_txd=lodtex.TXD_NAME if has_lod_img else STOCK_TXD,
        )
    ]
    if street_mesh is not None:
        planned.append(
            gmodels.ModelPart(
                name=f"sae_s{index:03d}",
                kind="street",
                tile=index,
                origin=origin,
                mesh=weld(street_mesh),
                collision=street_col,
                lod=None,
                bounds=(x0, y0, x1, y1),
                txd=texturing.TXD_NAME if tex is not None else STOCK_TXD,
            )
        )
    if tile_trees is not None and tile_trees.mesh is not None:
        planned.append(
            gmodels.ModelPart(
                name=f"sae_f{index:03d}",
                kind="forest",
                tile=index,
                origin=origin,
                mesh=weld(tile_trees.mesh),
                collision=gmodels.Collision(
                    np.zeros((0, 3)),
                    np.zeros((0, 3), dtype=np.int64),
                    np.zeros(0, dtype=np.int64),
                    tuple(tile_trees.boxes),
                ),
                lod=(
                    weld(lodtex.textured_crowns(crown_mesh) if has_lod_img else crown_mesh)
                    if (crown_mesh is not None and want_lod)
                    else None
                ),
                bounds=(x0, y0, x1, y1),
                txd=texturing.TXD_NAME,
                lod_txd=lodtex.TXD_NAME if has_lod_img else STOCK_TXD,
            )
        )
    return planned
