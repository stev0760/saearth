"""Which core the surface lookups and the water cover use: the switch point.

The compiled module ``saearth_native`` (Rust, ``engine/native/src/terrain.rs`` and
``cover.rs``) is used when it is installed, its ``TERRAIN_API_VERSION`` is the one
expected here and it gives the Python reference's results on fixed cases; otherwise
the numpy reference: ``roadride.SurfaceSampler.top``'s own body, ``water._cell_min_rows``
and ``water._greedy``. Both give the same numbers to the bit (the gate is
``tests/test_native_terrain.py``), so the choice changes speed, never output. A native
function also declines input it is not sure of (a coordinate that is not finite, a
grid of another shape), and the reference takes that call.

``SAEARTH_NATIVE=0`` in the environment forces the Python path; it is read at each call.
"""

from __future__ import annotations

import importlib
import logging
import os
import weakref
from types import ModuleType
from typing import TYPE_CHECKING, Any, Protocol, cast

import numpy as np
from numpy.typing import NDArray

if TYPE_CHECKING:
    from saearth.generate._roadgrade import GridSpec
    from saearth.generate.roadride import SurfaceSampler
    from saearth.generate.water import Lattice

TERRAIN_API_VERSION = 1

_log = logging.getLogger(__name__)

F64 = NDArray[np.float64]
B = NDArray[np.bool_]
Box = tuple[int, int, int, int]


class NativeTerrain(Protocol):
    TERRAIN_API_VERSION: int

    def SurfaceIndex(
        self, tris: Any, keys: Any, owner: Any, bin_m: float, x0: float, y0: float, cols: int
    ) -> Any: ...

    def cell_min_rows(
        self,
        h: Any,
        grid_rows: int,
        grid_cols: int,
        x0: float,
        y0: float,
        spacing: float,
        lat_lo: float,
        lat_m: float,
        r0: int,
        c0: int,
        rows: int,
        cols: int,
    ) -> bytearray | None: ...

    def SegmentGridIndex(  # the class's name in the module
        self,
        segments: Any,
        cell_keys: Any,
        cell_counts: Any,
        cell_members: Any,
        cell_m: float,
        reach: float,
    ) -> Any: ...

    def mesh_surface_z(
        self, positions: Any, triangles: Any, xs: Any, ys: Any, take_max: bool
    ) -> bytearray | None: ...

    def line_cells(
        self,
        points: Any,
        radius: Any,
        reach: Any,
        x0: float,
        y0: float,
        spacing: float,
        rows: int,
        cols: int,
    ) -> bytearray | None: ...

    def greedy_cover(
        self,
        rows: int,
        cols: int,
        todo: Any,
        free: Any,
        reject_small: bool,
        min_cells: float,
        min_side: int,
    ) -> list[Box] | None: ...


def _load() -> NativeTerrain | None:
    try:
        module: ModuleType = importlib.import_module("saearth_native")
    except ImportError:
        return None
    if getattr(module, "TERRAIN_API_VERSION", None) != TERRAIN_API_VERSION:
        return None  # built from other sources: its results are not vouched for
    checked = cast(NativeTerrain, module)
    if not _self_check(checked):
        _log.warning(
            "The compiled surface and water-cover functions (saearth_native) give other "
            "results than the Python reference, so they look stale or damaged; using "
            "the Python functions. Rebuild them with: python tools/dev.py native"
        )
        return None
    return checked


def _same(a: Any, b: Any) -> bool:
    a, b = np.asarray(a), np.asarray(b)
    return bool(a.dtype == b.dtype and a.shape == b.shape and a.tobytes() == b.tobytes())


def check_cases() -> dict[str, Any]:
    """Small fixed inputs that reach every branch: a sloped grid with a ridge, points on
    lattice and grid lines, a surface with stacked, flat and vertical-ish triangles,
    caps above and below, windows to cover with small pieces."""
    rng = np.random.default_rng(2026)
    rows, cols = 9, 11
    h = rng.normal(100.0, 3.0, size=(rows, cols))
    h[4, :] += 6.0
    h[2, 3] = -0.0
    tris = rng.uniform(-10.0, 30.0, size=(40, 3, 3))
    tris[5] = [[0.0, 0.0, 1.0], [4.0, 0.0, 1.0], [0.0, 4.0, 1.0]]
    tris[6] = [[0.0, 0.0, 3.0], [4.0, 0.0, 3.0], [0.0, 4.0, 3.0]]
    tris[7] = [[1.0, 1.0, 0.0], [2.0, 2.0, 0.0], [3.0, 3.0, 0.0]]  # no area
    px = np.concatenate([rng.uniform(-12.0, 32.0, 300), [0.0, 4.0, 1.0, 2.0, 40.0]])
    py = np.concatenate([rng.uniform(-12.0, 32.0, 300), [0.0, 0.0, 1.0, 2.0, -3.0]])
    todo = rng.random((23, 29)) < 0.35
    todo[3:12, 4:20] = True
    free = todo | (rng.random((23, 29)) < 0.4)
    return {"h": h, "tris": tris, "px": px, "py": py, "todo": todo, "free": free}


def _self_check(module: NativeTerrain) -> bool:
    """True when ``module`` gives the Python reference's results on ``check_cases``.
    Run once, when the module is first chosen."""
    from saearth.generate import roadride, water
    from saearth.generate._roadgrade import GridSpec

    try:
        case = check_cases()
        sampler = roadride.surface_sampler([case["tris"]], bin_m=4.0)
        index = _new_index(module, sampler)
        if index is None:
            return False
        for below in (None, np.full(case["px"].size, 12.0), np.array([5.0])):
            want = roadride._top_py(sampler, case["px"], case["py"], below)
            got = _top_native(index, case["px"], case["py"], below)
            if got is None or not _same(want, got):
                return False
        spec = GridSpec(12.5, -40.0, -30.0, *case["h"].shape)
        lat = water.Lattice(-50.0, 50.0)
        for r0, c0, rows, cols in ((0, 0, 7, 9), (3, 5, 20, 31), (10, 0, 40, 50)):
            want = water._cell_min_rows_py(case["h"], spec, lat, r0, c0, rows, cols)
            got = cell_min_rows(module, case["h"], spec, lat, r0, c0, rows, cols)
            if got is None or not _same(want, got):
                return False
        from saearth.ring import far

        positions = case["tris"].reshape(-1, 3) * 10.0
        triangles = np.arange(positions.shape[0], dtype=np.int64).reshape(-1, 3)
        for take in ("max", "min"):
            want = far._surface_z_py(
                positions, triangles, case["px"] * 10, case["py"] * 10, take=take
            )
            raw = module.mesh_surface_z(
                positions, triangles, case["px"] * 10, case["py"] * 10, take == "max"
            )
            if raw is None or not _same(want, np.frombuffer(raw, dtype=np.float64)):
                return False
        from saearth.generate import surfaces

        lines = [(case["tris"][k, :, :2] * 5.0, 1.0 + (k % 4) * 1.5) for k in range(12)]
        for spacing in (2.5, 12.5):
            cells = surfaces._line_cells_py(lines, (-60.0, -45.0), spacing, (40, 50))
            got_cells = line_cells_with(
                module, surfaces._line_points(lines, spacing), (-60.0, -45.0), spacing, (40, 50)
            )
            if got_cells is None or not _same(cells, got_cells):
                return False
        from saearth.generate._propspace import CELL_M, SegmentIndex

        segs = [
            (
                float(t[0, 0]) * 6.0,
                float(t[0, 1]) * 6.0,
                float(t[1, 0]) * 6.0,
                float(t[1, 1]) * 6.0,
                1.5,
                k,
            )
            for k, t in enumerate(case["tris"])
        ]
        seg_index = SegmentIndex(segs, reach=30.0)
        seg_grid = _new_segment_grid(module, seg_index, CELL_M)
        for margin in (0.4, 3.0, -0.5):
            want_hits = seg_index.clearance(case["px"] * 6.0, case["py"] * 6.0) < margin
            raw_hits = seg_grid.hits(case["px"] * 6.0, case["py"] * 6.0, margin)
            if raw_hits is None or not _same(want_hits, np.frombuffer(raw_hits, dtype=np.bool_)):
                return False
        for reject in (False, True):
            want_boxes = water._greedy_py(case["todo"].copy(), case["free"].copy(), reject, 6.5, 2)
            got_boxes = greedy(module, case["todo"].copy(), case["free"].copy(), reject, 6.5, 2)
            if got_boxes != want_boxes:
                return False
        return True
    except Exception:  # a broken build may fail in any way
        return False


_UNLOADED = object()
_NATIVE: Any = _UNLOADED
"""The checked module, chosen at the first call (not at import: the check runs the
reference, whose modules import this one)."""


def installed_native() -> NativeTerrain | None:
    """The native module when it is installed and current, whatever SAEARTH_NATIVE says."""
    global _NATIVE
    if _NATIVE is _UNLOADED:
        _NATIVE = None  # while the check runs, the reference answers
        _NATIVE = _load()
    return cast("NativeTerrain | None", _NATIVE)


def native() -> NativeTerrain | None:
    """The native module the callers should use now, or None for the Python reference."""
    if os.environ.get("SAEARTH_NATIVE", "").strip() == "0":
        return None
    return installed_native()


# --- SurfaceSampler.top ---------------------------------------------------------------

_INDEX: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()
"""The native copy of each sampler's bins, made at its first lookup (a sampler's arrays
are never changed after ``surface_sampler`` makes them). False: the native module does
not take this sampler."""


def _new_index(module: NativeTerrain, s: SurfaceSampler) -> Any:
    tris, keys, owner = s.tris, s.keys, s.owner
    if not (
        isinstance(tris, np.ndarray)
        and isinstance(keys, np.ndarray)
        and isinstance(owner, np.ndarray)
        and tris.dtype == np.float64
        and tris.ndim == 3
        and tris.shape[1:] == (3, 3)
        and keys.dtype == np.int64
        and owner.dtype == np.int64
        and keys.ndim == 1
        and keys.shape == owner.shape
    ):
        return None
    return module.SurfaceIndex(
        np.ascontiguousarray(tris),
        np.ascontiguousarray(keys),
        np.ascontiguousarray(owner),
        float(s.bin_m),
        float(s.x0),
        float(s.y0),
        int(s.cols),
    )


def _top_native(index: Any, x: F64, y: F64, below: Any) -> F64 | None:
    cap = None
    if below is not None:
        cap = np.ascontiguousarray(np.asarray(below, dtype=np.float64).ravel())
        if cap.size not in (1, x.size):
            return None  # the reference raises
    raw = index.top(np.ascontiguousarray(x), np.ascontiguousarray(y), cap)
    if raw is None:
        return None
    return np.frombuffer(raw, dtype=np.float64)


def surface_top(s: SurfaceSampler, x: F64, y: F64, below: Any) -> F64 | None:
    """``SurfaceSampler.top`` for float64 points (raveled, of one size, not empty) on a
    sampler with triangles, or None when the reference should answer."""
    module = native()
    if module is None or x.size != y.size:
        return None
    index = _INDEX.get(s)
    if index is None:
        index = _new_index(module, s)
        _INDEX[s] = False if index is None else index
    if index is False:
        return None
    return _top_native(index, x, y, below)


# --- the water cover ------------------------------------------------------------------


def cell_min_rows(
    module: NativeTerrain,
    h: F64,
    spec: GridSpec,
    lat: Lattice,
    r0: int,
    c0: int,
    rows: int,
    cols: int,
) -> F64 | None:
    """``water._cell_min_rows`` by the compiled module, or None when it declines."""
    heights = np.asarray(h)
    if heights.ndim != 2 or heights.shape != (spec.rows, spec.cols):
        return None
    raw = module.cell_min_rows(
        np.ascontiguousarray(heights, dtype=np.float64),
        int(spec.rows),
        int(spec.cols),
        float(spec.x0),
        float(spec.y0),
        float(spec.spacing),
        float(lat.lo),
        float(lat.m),
        int(r0),
        int(c0),
        int(rows),
        int(cols),
    )
    if raw is None:
        return None
    return np.frombuffer(raw, dtype=np.float64).reshape(rows, cols)


def greedy(
    module: NativeTerrain, todo: B, free: B, reject_small: bool, min_cells: float, min_side: int
) -> list[Box] | None:
    """``water._greedy`` by the compiled module (``todo`` and ``free`` end as the
    reference leaves them), or None when it declines."""
    rows, cols = todo.shape
    boxes = module.greedy_cover(
        int(rows),
        int(cols),
        np.ascontiguousarray(todo, dtype=np.uint8),
        np.ascontiguousarray(free, dtype=np.uint8),
        bool(reject_small),
        float(min_cells),
        int(min_side),
    )
    if boxes is None:
        return None
    out = [(int(a0), int(a1), int(b0), int(b1)) for a0, a1, b0, b1 in boxes]
    todo[...] = False
    for a0, a1, b0, b1 in out:
        free[a0:a1, b0:b1] = False
    return out


# --- ring.far.surface_z ---------------------------------------------------------------


def mesh_surface_z(positions: Any, triangles: Any, xs: Any, ys: Any, take_max: bool) -> F64 | None:
    """``ring.far.surface_z`` by the compiled module, or None when it is not installed
    or declines the input (the reference then answers)."""
    module = native()
    if module is None:
        return None
    p = np.asarray(positions)
    t = np.asarray(triangles)
    x = np.asarray(xs, dtype=np.float64).ravel()
    y = np.asarray(ys, dtype=np.float64).ravel()
    if p.ndim != 2 or p.shape[1:] != (3,) or t.ndim != 2 or t.shape[1:] != (3,):
        return None
    if x.size != y.size or not np.issubdtype(t.dtype, np.integer):
        return None
    if not (np.issubdtype(p.dtype, np.floating) or np.issubdtype(p.dtype, np.integer)):
        return None
    tri = t.astype(np.int64)
    if tri.size and int(tri.max()) > np.iinfo(np.int64).max // 4:
        return None
    raw = module.mesh_surface_z(
        np.ascontiguousarray(p, dtype=np.float64),
        np.ascontiguousarray(tri),
        np.ascontiguousarray(x),
        np.ascontiguousarray(y),
        bool(take_max),
    )
    if raw is None:
        return None
    return np.frombuffer(raw, dtype=np.float64)


# --- surfaces.line_cells --------------------------------------------------------------


def line_cells(
    lines: tuple[F64, F64, NDArray[np.int64]] | None,
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
) -> B | None:
    """``surfaces.line_cells`` from the densified points of every line (with each
    point's radius and reach), by the compiled module; None when it is not installed or
    declines (the reference then answers)."""
    module = native()
    if module is None:
        return None
    return line_cells_with(module, lines, origin, spacing, shape)


def line_cells_with(
    module: NativeTerrain,
    lines: tuple[F64, F64, NDArray[np.int64]] | None,
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
) -> B | None:
    """``line_cells`` by the given module."""
    rows, cols = int(shape[0]), int(shape[1])
    if lines is None:
        return np.zeros((rows, cols), dtype=bool)
    points, radius, reach = lines
    raw = module.line_cells(
        np.ascontiguousarray(points, dtype=np.float64),
        np.ascontiguousarray(radius, dtype=np.float64),
        np.ascontiguousarray(reach, dtype=np.int64),
        float(origin[0]),
        float(origin[1]),
        float(spacing),
        rows,
        cols,
    )
    if raw is None:
        return None
    return np.frombuffer(raw, dtype=np.bool_).reshape(rows, cols)


# --- _propspace.SegmentIndex: hits -----------------------------------------------------

_SEGMENTS: weakref.WeakKeyDictionary[Any, Any] = weakref.WeakKeyDictionary()
"""The native copy of each segment index, made at its first test (an index's segments
and cells are never changed after it is made). False: the module does not take it."""


def _new_segment_grid(module: NativeTerrain, index: Any, cell_m: float) -> Any:
    data = np.asarray(index.data)
    if data.dtype != np.float64 or data.ndim != 2 or data.shape[1] < 5:
        return None
    if not np.isfinite(data[:, :5]).all():
        return None
    keys: list[int] = []
    counts: list[int] = []
    members: list[NDArray[np.int64]] = []
    for (r, c), idx in index._arrays.items():
        keys += [int(r), int(c)]
        counts.append(int(idx.size))
        members.append(np.asarray(idx, dtype=np.int64))
    return module.SegmentGridIndex(
        np.ascontiguousarray(data[:, :5]),
        np.asarray(keys, dtype=np.int64),
        np.asarray(counts, dtype=np.int64),
        np.concatenate(members) if members else np.zeros(0, dtype=np.int64),
        float(cell_m),
        float(index.reach),
    )


def segment_hits(index: Any, x: Any, y: Any, margin: float, cell_m: float) -> B | None:
    """``index.clearance(x, y) < margin`` for 1-D float64 points, by the compiled module;
    None when it is not installed or does not take the input."""
    module = native()
    if module is None:
        return None
    if not (
        isinstance(x, np.ndarray)
        and isinstance(y, np.ndarray)
        and x.dtype == np.float64
        and y.dtype == np.float64
        and x.ndim == 1
        and x.shape == y.shape
        and x.size
    ):
        return None
    grid = _SEGMENTS.get(index)
    if grid is None:
        grid = _new_segment_grid(module, index, cell_m)
        _SEGMENTS[index] = False if grid is None else grid
    if grid is False:
        return None
    raw = grid.hits(np.ascontiguousarray(x), np.ascontiguousarray(y), float(margin))
    if raw is None:
        return None
    return np.frombuffer(raw, dtype=np.bool_)
