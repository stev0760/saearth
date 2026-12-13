"""Ways out of the water: the trap check and the beach rule (docs/spikes/34).

The stock game has no ladders a player can use from the water. A swimmer gets out where
the ground at the water's edge is low enough to grab or wade onto and gentle enough to
walk up; a quay wall, a steep cut bank or a structure face along the shore is a trap.

**The check** (``trap_report``) works on the water lattice (2 m cells, as the water
rectangles): every cell under a water rectangle whose ground lies more than
``WADE_M`` below the level is swimming water; every other cell next to it is shore. A
shore cell is an **exit** when it is dry (outside every water plane), its ground stands at most
``CLIMB_M`` above the water, its slope is at most ``WALK_DEG`` and no wall (a steep
collision face of a structure, ``wall_segments``) stands between it and the water
higher than ``CLIMB_M`` above the level; shallows that only lead to the foot of a bank
do not count. The distance from every swimming cell to the nearest exit is measured
through the water, swum or waded (4-neighbour steps on the lattice); shore further than
``SWIM_REACH_M`` from any exit is **trapped**, and so is every body with no exit.

**The beach rule** (``plan_beaches``) cuts a graded beach into the bank where a trapped
stretch of shore is: the terrain nodes of a strip ``BEACH_WIDTH_M`` wide across the
shore are pulled onto a straight ramp of ``BEACH_GRADE`` that runs from ``BEACH_DEPTH_M``
under the water up through the bank until it meets the ground. Bank nodes are only
lowered and never below the level plus ``DRY_M`` (no new water: the water rectangles
stay valid, ``saearth.generate.water.cover_water``), bed nodes are only raised and stay
``BEACH_DEPTH_M`` under the level at least one node out. Nodes under roads, rail beds or
other protected ground are never touched. Sites are chosen in a fixed order (the most
trapped water first) until no water is trapped or no site is left; what is left is
listed for the "needs a look" list.

Thresholds are read from the game's code as documentation (gta-reversed,
``CTaskSimpleClimb``: the climb probe reaches about 2.5 m above a swimmer's origin, which
sits under the water surface; peds slide on slopes the surface table marks steep) and
chosen on the safe side. **Read, not yet confirmed in game.**

Deterministic: fixed lattice, sorted inputs, no randomness.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "BEACH_GRADE",
    "CLIMB_M",
    "SWIM_REACH_M",
    "WALK_DEG",
    "Beach",
    "BeachPlan",
    "TrapReport",
    "WaterField",
    "apply_beaches",
    "plan_beaches",
    "trap_report",
    "wall_segments",
    "water_field",
]

F64 = NDArray[np.float64]
B = NDArray[np.bool_]
Ground = Callable[[F64, F64], F64]

LATTICE_M = 2.0
"""Water lattice cell (the water rectangles' own grid)."""
WADE_M = 0.9
"""Water shallower than this is waded, not swum (own choice: a ped's waist)."""
CLIMB_M = 1.0
"""Highest ground above the water a swimmer climbs onto (read: the climb probe reaches
higher, but the swim exit grabs an edge only near the surface; the safe side)."""
WALK_DEG = 35.0
"""Steepest ground a player walks up out of the water (own choice, the safe side of the
slopes where peds start to slide)."""
SWIM_REACH_M = 50.0
"""The furthest a swimmer may have to swim to an exit (own choice)."""
WALL_SLOPE_NZ = 0.5
"""A collision face with a normal z under this is a wall (60 degrees)."""
BEACH_GRADE = 0.4
"""Rise per metre of a cut beach (1:2.5, 22 degrees: well under ``WALK_DEG``)."""
BEACH_WIDTH_M = 25.0
"""Width of a cut beach across the shore (two terrain cells at 12.5 m)."""
BEACH_DEPTH_M = 1.5
"""Depth under the level where a beach starts on the bed."""
DRY_M = 0.15
"""A lowered bank node stays this far above the water."""
MAX_CUT_M = 15.0
"""A beach that would lower any node by more than this is not cut (a cliff or a high
quay: a stair is the answer there, listed instead)."""


@dataclass(frozen=True, eq=False)
class WaterField:
    """Water levels on the lattice: ``level[row, col]`` (game Z, NaN where there is no
    water) at cell centres ``(x0 + (col + 0.5) * m, y0 + (row + 0.5) * m)``."""

    x0: float
    y0: float
    m: float
    level: F64

    def centres(self, rows: NDArray[np.int64], cols: NDArray[np.int64]) -> tuple[F64, F64]:
        xs = np.asarray(self.x0 + (cols + 0.5) * self.m, dtype=np.float64)
        ys = np.asarray(self.y0 + (rows + 0.5) * self.m, dtype=np.float64)
        return xs, ys


def water_field(
    rects: Iterable[tuple[float, float, float, float, float]],
    extent: tuple[float, float],
    m: float = LATTICE_M,
    margin_m: float = 16.0,
) -> WaterField:
    """The lattice over the water rectangles ``(x0, y0, x1, y1, level)`` (game Z) plus a
    margin, clipped to the extent. Overlapping rectangles keep the higher level."""
    rs = sorted(rects)
    lo, hi = extent
    if not rs:
        return WaterField(lo, lo, m, np.full((0, 0), np.nan))
    x0 = max(lo, math.floor((min(r[0] for r in rs) - margin_m) / m) * m)
    y0 = max(lo, math.floor((min(r[1] for r in rs) - margin_m) / m) * m)
    x1 = min(hi, math.ceil((max(r[2] for r in rs) + margin_m) / m) * m)
    y1 = min(hi, math.ceil((max(r[3] for r in rs) + margin_m) / m) * m)
    cols = max(round((x1 - x0) / m), 1)
    rows = max(round((y1 - y0) / m), 1)
    level = np.full((rows, cols), np.nan)
    for rx0, ry0, rx1, ry1, z in rs:
        c0 = max(math.floor((rx0 - x0) / m + 1e-9), 0)
        c1 = min(math.ceil((rx1 - x0) / m - 1e-9), cols)
        r0 = max(math.floor((ry0 - y0) / m + 1e-9), 0)
        r1 = min(math.ceil((ry1 - y0) / m - 1e-9), rows)
        if c1 <= c0 or r1 <= r0:
            continue
        block = level[r0:r1, c0:c1]
        level[r0:r1, c0:c1] = np.where(np.isnan(block), z, np.maximum(block, z))
    return WaterField(x0, y0, m, level)


def wall_segments(
    meshes: Iterable[tuple[F64, NDArray[np.int64]]], max_nz: float = WALL_SLOPE_NZ
) -> F64:
    """Walls of collision meshes ``(positions (n, 3) game Z, triangles (k, 3))`` as rows
    ``(x0, y0, x1, y1, top_z)``: for every face steeper than ``max_nz`` its longest edge in
    plan, with the face's highest point."""
    out: list[F64] = []
    for pos, tri in meshes:
        if len(tri) == 0:
            continue
        p = np.asarray(pos, dtype=np.float64)[np.asarray(tri)]
        n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        length = np.linalg.norm(n, axis=1)
        ok = length > 1e-9
        nz = np.abs(n[:, 2]) / np.where(ok, length, 1.0)
        steep = ok & (nz < max_nz)
        if not steep.any():
            continue
        q = p[steep]
        edges = [(0, 1), (1, 2), (2, 0)]
        lens = np.stack([np.hypot(*(q[:, b, :2] - q[:, a, :2]).T) for a, b in edges], axis=1)
        pick = np.argmax(lens, axis=1)
        a_idx = np.array([edges[k][0] for k in pick])
        b_idx = np.array([edges[k][1] for k in pick])
        rows = np.arange(q.shape[0])
        out.append(
            np.column_stack(
                [
                    q[rows, a_idx, 0],
                    q[rows, a_idx, 1],
                    q[rows, b_idx, 0],
                    q[rows, b_idx, 1],
                    q[:, :, 2].max(axis=1),
                ]
            )
        )
    return np.concatenate(out) if out else np.zeros((0, 5))


def _wall_tops(field_: WaterField, walls: F64) -> F64:
    """Highest wall top per lattice cell (-inf where none).

    Every wall is sampled every half cell along its line and a third of a cell either
    side; the samples of all walls are made at once (``_wall_samples``) with the same
    numbers a wall at a time gives (``_wall_tops_each``), and a maximum does not depend
    on order."""
    rows, cols = field_.level.shape
    tops = np.full((rows, cols), -np.inf)
    if walls.shape[0] == 0 or rows == 0:
        return tops
    if not (isinstance(walls, np.ndarray) and walls.dtype == np.float64 and walls.ndim == 2):
        return _wall_tops_each(field_, walls)
    m = field_.m
    count = walls.shape[0]
    ns = np.empty(count, dtype=np.int64)
    nxs = np.empty(count, dtype=np.float64)
    nys = np.empty(count, dtype=np.float64)
    # Per wall, as the one-at-a-time loop: Python's hypot and ceil on the same values.
    for i, (x0, y0, x1, y1, _top) in enumerate(walls):
        length = math.hypot(x1 - x0, y1 - y0)
        ns[i] = max(math.ceil(length / (m / 2)), 1)
        nx, ny = ((y1 - y0) / length, -(x1 - x0) / length) if length > 1e-9 else (0.0, 0.0)
        nxs[i] = nx
        nys[i] = ny
    x0s, y0s, x1s, y1s, top_s = (walls[:, k] for k in range(5))
    counts = ns + 1
    a = 0
    while a < count:
        # About a million samples a pass.
        b = a + max(int(np.searchsorted(np.cumsum(counts[a:]), 1 << 20, side="right")), 1)
        w, k = _wall_samples(counts[a:b])
        w += a
        n = ns[w]
        # ``np.linspace(0, 1, n + 1)``: k * (1 / n), the last exactly 1.
        t = k * (1.0 / n)
        t[k == n] = 1.0
        x0, y0 = x0s[w], y0s[w]
        dx, dy = x1s[w] - x0, y1s[w] - y0
        for off in (-0.3 * m, 0.0, 0.3 * m):
            c = np.floor((x0 + dx * t + nxs[w] * off - field_.x0) / m).astype(np.int64)
            r = np.floor((y0 + dy * t + nys[w] * off - field_.y0) / m).astype(np.int64)
            ok = (c >= 0) & (c < cols) & (r >= 0) & (r < rows)
            if ok.any():
                np.maximum.at(tops, (r[ok], c[ok]), top_s[w][ok])
        a = b
    return tops


def _wall_samples(counts: NDArray[np.int64]) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """(wall, k) for k = 0 .. counts[wall] - 1 of every wall, in order."""
    w = np.repeat(np.arange(counts.size, dtype=np.int64), counts)
    first = np.cumsum(counts) - counts
    return w, np.arange(w.size, dtype=np.int64) - first[w]


def _wall_tops_each(field_: WaterField, walls: F64) -> F64:
    """``_wall_tops`` a wall at a time (the reference rule)."""
    rows, cols = field_.level.shape
    tops = np.full((rows, cols), -np.inf)
    m = field_.m
    for x0, y0, x1, y1, top in walls:
        length = math.hypot(x1 - x0, y1 - y0)
        n = max(math.ceil(length / (m / 2)), 1)
        t = np.linspace(0.0, 1.0, n + 1)
        # The cells either side of the line too (a wall on a cell edge stands in both).
        nx, ny = ((y1 - y0) / length, -(x1 - x0) / length) if length > 1e-9 else (0.0, 0.0)
        for off in (-0.3 * m, 0.0, 0.3 * m):
            c = np.floor((x0 + (x1 - x0) * t + nx * off - field_.x0) / m).astype(np.int64)
            r = np.floor((y0 + (y1 - y0) * t + ny * off - field_.y0) / m).astype(np.int64)
            ok = (c >= 0) & (c < cols) & (r >= 0) & (r < rows)
            if ok.any():
                np.maximum.at(tops, (r[ok], c[ok]), top)
    return tops


@dataclass(frozen=True)
class TrapGroup:
    """A connected stretch of trapped water."""

    body: int
    """Index of the connected water body (lattice order)."""
    cells: int
    shore_m: float
    x: float
    y: float
    """The trapped cell furthest from any exit (or the body's first cell)."""
    distance_m: float
    """Swim distance from there to the nearest exit (inf: the body has no exit)."""


@dataclass(frozen=True, eq=False)
class TrapReport:
    swim_cells: int
    shore_m: float
    """Shoreline of swimming water (cell edges between swimming water and the rest)."""
    exit_shore_m: float
    """Edges from the water (swum or waded) onto dry ground a player gets out on."""
    trapped_cells: int
    """Shore cells (swimming water beside a bank) further than the reach from a way out."""
    trapped_shore_m: float
    far_cells: int
    """Swimming cells further than the reach from a way out (open water included)."""
    bodies: int
    bodies_without_exit: int
    groups: tuple[TrapGroup, ...]
    distance: F64 = field(repr=False)
    """Swim distance to the nearest exit per lattice cell (inf: none; NaN: not swimming)."""
    exits: B = field(repr=False)
    swim: B = field(repr=False)

    @property
    def shore(self) -> B:
        out = np.zeros_like(self.swim)
        for dr, dc in _STEPS:
            out |= self.swim & ~_shift(self.swim, dr, dc, True)
        return out

    @property
    def worst(self) -> TrapGroup | None:
        return max(self.groups, key=lambda g: (g.distance_m, g.cells), default=None)

    def summary(self) -> str:
        return (
            f"water exits: {self.shore_m:.0f} m of swimming shore, {self.exit_shore_m:.0f} m "
            f"of water's edge a player gets out on; {self.trapped_shore_m:.0f} m of shore "
            f"more than {SWIM_REACH_M:.0f} m of swimming from a way out in {len(self.groups)} "
            "stretches; "
            f"{self.bodies_without_exit} of {self.bodies} water bodies with no way out"
        )


_STEPS = ((0, 1), (0, -1), (1, 0), (-1, 0))


def _shift(a: NDArray[Any], dr: int, dc: int, fill: object) -> NDArray[Any]:
    """``out[r, c] = a[r + dr, c + dc]`` (fill outside)."""
    out = np.full_like(a, fill)
    rows, cols = a.shape
    rs = slice(max(dr, 0), rows + min(dr, 0))
    rd = slice(max(-dr, 0), rows + min(-dr, 0))
    cs = slice(max(dc, 0), cols + min(dc, 0))
    cd = slice(max(-dc, 0), cols + min(-dc, 0))
    out[rd, cd] = a[rs, cs]
    return out


_STEPS8 = (*_STEPS, (1, 1), (1, -1), (-1, 1), (-1, -1))


def _label(mask: B, diagonal: bool = False) -> tuple[NDArray[np.int64], int]:
    """4- (or 8-) connected components (row-major first-seen order), -1 outside.

    Worked on runs of cells along each row, joined to the runs they touch in the row
    above (union-find), so an estuary of millions of cells is labelled in well under a
    second (docs/spikes/81). The numbering is that of a flood fill started at each
    unlabelled cell in row-major order: a component's number is the order of its first
    run."""
    rows, cols = mask.shape
    lab = np.full(mask.shape, -1, dtype=np.int64)
    if rows == 0 or cols == 0 or not mask.any():
        return lab, 0
    pad = np.zeros((rows, cols + 2), dtype=np.int8)
    pad[:, 1:-1] = mask
    step = np.diff(pad, axis=1)
    run_row, run_start = np.nonzero(step == 1)
    _, run_end = np.nonzero(step == -1)  # exclusive; same row-major order as the starts
    first = np.searchsorted(run_row, np.arange(rows + 1))
    parent = list(range(run_row.size))

    def find(k: int) -> int:
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    ext = 1 if diagonal else 0
    for r in range(1, rows):
        a0, a1, b0, b1 = int(first[r - 1]), int(first[r]), int(first[r]), int(first[r + 1])
        if a0 == a1 or b0 == b1:
            continue
        prev_start, prev_end = run_start[a0:a1], run_end[a0:a1]
        lo = np.searchsorted(prev_end, run_start[b0:b1] - ext, side="right")
        hi = np.searchsorted(prev_start, run_end[b0:b1] + ext, side="left")
        for j in range(b1 - b0):
            for i in range(int(lo[j]), int(hi[j])):
                ra, rb = find(a0 + i), find(b0 + j)
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
    number: dict[int, int] = {}
    for k in range(run_row.size):
        root = find(k)
        if root not in number:
            number[root] = len(number)
        lab[run_row[k], run_start[k] : run_end[k]] = number[root]
    return lab, len(number)


def _distances(sources: B, through: B, m: float) -> NDArray[np.float64]:
    """Breadth-first distance (4-neighbour steps of ``m``) from the source cells through
    the cells of ``through``, inf where none reaches. One frontier per step, on flat
    indices: the same distances as a queue, without a Python step per cell."""
    rows, cols = through.shape
    dist = np.full(rows * cols, np.inf)
    ok = through.ravel()
    front = np.flatnonzero(sources)
    dist[front] = 0.0
    steps = 0
    while front.size:
        steps += 1
        col = front % cols
        nbr = np.concatenate(
            (
                front[col < cols - 1] + 1,
                front[col > 0] - 1,
                front[front < (rows - 1) * cols] + cols,
                front[front >= cols] - cols,
            )
        )
        nbr = nbr[ok[nbr] & np.isinf(dist[nbr])]
        front = np.unique(nbr)
        dist[front] = steps * m
    return dist.reshape(rows, cols)


def trap_report(
    field_: WaterField,
    ground: Ground,
    walls: F64 | None = None,
    *,
    climb_m: float = CLIMB_M,
    walk_deg: float = WALK_DEG,
    reach_m: float = SWIM_REACH_M,
    wade_m: float = WADE_M,
    edge: tuple[float, float] | None = None,
) -> TrapReport:
    """Swim distances to the nearest way out over the whole water field."""
    level = field_.level
    rows, cols = level.shape
    if rows == 0:
        return _empty_report()
    rr_, cc_ = _near_cells(field_)
    g = np.full((rows, cols), np.inf)
    slope = np.full((rows, cols), 90.0)
    g[rr_, cc_], slope[rr_, cc_] = _ground_at(field_, ground, rr_, cc_)
    # No walls: every top is -inf (``_wall_tops``), passed as None.
    tops = None if walls is None or len(walls) == 0 else _wall_tops(field_, walls)
    return _trap_core(
        field_,
        g,
        slope,
        tops,
        climb_m=climb_m,
        walk_deg=walk_deg,
        reach_m=reach_m,
        wade_m=wade_m,
        edge=edge,
    )


def _empty_report() -> TrapReport:
    empty = np.zeros((0, 0))
    no = empty.astype(bool)
    return TrapReport(0, 0.0, 0.0, 0, 0.0, 0, 0, 0, (), empty, no, no)


def _near_cells(field_: WaterField) -> tuple[NDArray[np.intp], NDArray[np.intp]]:
    """The cells the ground is sampled at: the water and one cell round it (row-major)."""
    wet = np.isfinite(field_.level)
    near = wet.copy()
    for dr, dc in _STEPS:
        near |= _shift(wet, dr, dc, False)
    rr, cc = np.nonzero(near)
    return rr, cc


def _ground_at(
    field_: WaterField, ground: Ground, rr: NDArray[np.intp], cc: NDArray[np.intp]
) -> tuple[F64, F64]:
    """(ground, slope in degrees) at the centres of the cells ``(rr, cc)``. Cell by cell:
    each value is a function of its own cell's samples only, whatever other cells are
    asked for with it."""
    m = field_.m
    x, y = field_.centres(rr, cc)
    g = np.asarray(ground(x, y), dtype=np.float64)
    # Slope from differences half a cell either side (the drawn triangles' own slope).
    gx = np.asarray(ground(x + m / 2, y), dtype=np.float64) - np.asarray(
        ground(x - m / 2, y), dtype=np.float64
    )
    gy = np.asarray(ground(x, y + m / 2), dtype=np.float64) - np.asarray(
        ground(x, y - m / 2), dtype=np.float64
    )
    slope = np.degrees(np.arctan(np.hypot(gx / m, gy / m)))
    return g, slope


def _trap_core(
    field_: WaterField,
    g: F64,
    slope: F64,
    tops: F64 | None,
    *,
    climb_m: float,
    walk_deg: float,
    reach_m: float,
    wade_m: float,
    edge: tuple[float, float] | None,
) -> TrapReport:
    """The check from the sampled ground on: ``g`` and ``slope`` per lattice cell (inf
    and 90 where not sampled), ``tops`` the highest wall top per cell (None: no walls).
    The compiled module does this when it is installed (``_water_native``); this is the
    reference it is held to."""
    from saearth.generate import _water_native

    return _trap_core_on(
        _water_native.native(),
        field_,
        g,
        slope,
        tops,
        edge,
        climb_m=climb_m,
        walk_deg=walk_deg,
        reach_m=reach_m,
        wade_m=wade_m,
    )


def _trap_core_on(
    module: Any,
    field_: WaterField,
    g: F64,
    slope: F64,
    tops: F64 | None,
    edge: tuple[float, float] | None,
    *,
    climb_m: float = CLIMB_M,
    walk_deg: float = WALK_DEG,
    reach_m: float = SWIM_REACH_M,
    wade_m: float = WADE_M,
) -> TrapReport:
    """``_trap_core`` by the compiled module ``module`` (None: the numpy reference)."""
    rows_cols = _edge_rows_cols(field_, edge)
    return _trap_core_edges(
        module,
        field_,
        g,
        slope,
        tops,
        rows_cols,
        climb_m=climb_m,
        walk_deg=walk_deg,
        reach_m=reach_m,
        wade_m=wade_m,
    )


def _edge_rows_cols(field_: WaterField, edge: tuple[float, float] | None) -> tuple[B, B] | None:
    """(rows, columns) of the lattice at the map's edge, None without an edge."""
    if edge is None:
        return None
    # A cell is at the edge when its column's or its row's centre is (the larger of
    # |x| and |y| is over the line exactly when either is): one test per column and
    # per row, the same centres as cell by cell.
    half, band = edge
    rows, cols = field_.level.shape
    ex, ey = field_.centres(np.arange(rows), np.arange(cols))  # (per column, per row)
    return np.abs(ey) > half - band, np.abs(ex) > half - band


def _trap_core_edges(
    module: Any,
    field_: WaterField,
    g: F64,
    slope: F64,
    tops: F64 | None,
    at_edge: tuple[B, B] | None,
    *,
    climb_m: float = CLIMB_M,
    walk_deg: float = WALK_DEG,
    reach_m: float = SWIM_REACH_M,
    wade_m: float = WADE_M,
) -> TrapReport:
    """``_trap_core_on`` with the edge given as its (rows, columns)."""
    from saearth.generate import _water_native

    at_edge_rows, at_edge_cols = (None, None) if at_edge is None else at_edge
    if module is not None:
        return _water_native.trap_core(
            module,
            field_,
            g,
            slope,
            tops,
            climb_m=climb_m,
            walk_deg=walk_deg,
            reach_m=reach_m,
            wade_m=wade_m,
            at_edge_rows=at_edge_rows,
            at_edge_cols=at_edge_cols,
        )
    return _trap_core_py(
        field_,
        g,
        slope,
        tops,
        climb_m=climb_m,
        walk_deg=walk_deg,
        reach_m=reach_m,
        wade_m=wade_m,
        at_edge_rows=at_edge_rows,
        at_edge_cols=at_edge_cols,
    )


def _trap_core_py(
    field_: WaterField,
    g: F64,
    slope: F64,
    tops: F64 | None,
    *,
    climb_m: float,
    walk_deg: float,
    reach_m: float,
    wade_m: float,
    at_edge_rows: B | None,
    at_edge_cols: B | None,
) -> TrapReport:
    """``_trap_core`` in numpy (the reference)."""
    level = field_.level
    rows, cols = level.shape
    m = field_.m
    if tops is None:
        tops = np.full((rows, cols), -np.inf)
    wet = np.isfinite(level)
    # Under a plane but above its level is dry ground (the plane spills under the bank).
    wet = wet & (g < np.where(wet, level, -np.inf))
    swim = wet & (g < np.where(wet, level, -np.inf) - wade_m)
    walkable = slope <= walk_deg
    # A way out is a step from the water (swimming or wading) onto dry ground that is
    # low enough to climb onto, gentle enough to walk up and not behind a wall.
    lv = np.where(wet, level, 0.0)
    exits = np.zeros((rows, cols), dtype=bool)
    shore_edges = 0
    exit_edges = 0
    for dr, dc in _STEPS:
        n_wet = _shift(wet, dr, dc, True)  # outside the lattice: not land
        n_swim = _shift(swim, dr, dc, True)
        n_g = _shift(g, dr, dc, np.inf)
        n_walk = _shift(walkable, dr, dc, False)
        n_top = _shift(tops, dr, dc, -np.inf)
        ok = (
            wet
            & ~n_wet
            & (n_g <= lv + climb_m)
            & n_walk
            & (np.maximum(tops, n_top) <= lv + climb_m)
        )
        swim_edge = swim & ~n_swim
        shore_edges += int(swim_edge.sum())
        exit_edges += int(ok.sum())
        exits |= ok
    at_edge = None
    if at_edge_rows is not None and at_edge_cols is not None:
        # The map's edge is no bank: no way out past it, no trapped shore along it (the
        # edge guards and the plugin's rule look after the water there).
        at_edge = at_edge_rows[:, None] | at_edge_cols[None, :]
        exits &= ~at_edge
    # Multi-source breadth-first distance from the exits through the water (swum or
    # waded).
    dist = _distances(exits, wet, m)
    dist = np.where(swim, dist, np.nan)
    # Shore: swimming cells beside anything else inside the lattice (the core edge and
    # the lattice's own border are not shore). Trapped: shore further than the reach
    # from a way out, measured through the water. Open water far from both banks of a
    # wide river is not a trap: a swimmer crosses it to a bank.
    shore_cell = np.zeros((rows, cols), dtype=np.int64)
    for dr, dc in _STEPS:
        shore_cell += (swim & ~_shift(swim, dr, dc, True)).astype(np.int64)
    shore = shore_cell > 0
    if at_edge is not None:
        shore &= ~at_edge
        shore_cell = np.where(at_edge, 0, shore_cell)
    trapped = shore & ~(dist <= reach_m)
    bodies, n_bodies = _label(swim)
    # Bodies with a finite distance somewhere (one pass over the cells, not one per body).
    reached = np.zeros(n_bodies, dtype=bool)
    reached[bodies[(bodies >= 0) & np.isfinite(dist)]] = True
    no_exit = int(n_bodies - int(reached.sum()))
    groups_lab, n_groups = _label(trapped, diagonal=True)
    group_rows = [
        (int(bodies.ravel()[first]), first, cells, int(shore_sum), deepest)
        for first, cells, shore_sum, deepest in _group_rows(groups_lab, n_groups, dist, shore_cell)
    ]
    far = swim & ~(dist <= reach_m)
    return _assemble(
        field_,
        dist=dist,
        exits=exits,
        swim=swim,
        counts=(
            int(swim.sum()),
            shore_edges,
            exit_edges,
            int(trapped.sum()),
            int(shore_cell[trapped].sum()),
            int(far.sum()),
            n_bodies,
            no_exit,
        ),
        group_rows=group_rows,
    )


def _assemble(
    field_: WaterField,
    *,
    dist: F64,
    exits: B,
    swim: B,
    counts: tuple[int, int, int, int, int, int, int, int],
    group_rows: Sequence[tuple[int, int, int, int, int]],
) -> TrapReport:
    """The report from the core's results: ``counts`` (swimming cells, shore edges, exit
    edges, trapped cells, trapped shore edges, far cells, bodies, bodies without a way
    out) and per trapped group (body, first cell, cells, shore edges, deepest cell; cells
    as flat indices)."""
    m = field_.m
    cols = field_.level.shape[1]
    swim_cells, shore_edges, exit_edges, trapped_cells, trapped_shore, far_cells, n, no = counts
    groups: list[TrapGroup] = []
    for body, _first, cells, shore_sum, deepest in group_rows:
        rr, cc = divmod(deepest, cols)
        gx, gy = field_.centres(np.array([rr]), np.array([cc]))
        groups.append(
            TrapGroup(
                body=body,
                cells=cells,
                shore_m=float(shore_sum * m),
                x=float(gx[0]),
                y=float(gy[0]),
                distance_m=float(dist[rr, cc]),
            )
        )
    return TrapReport(
        swim_cells=swim_cells,
        shore_m=shore_edges * m,
        exit_shore_m=exit_edges * m,
        trapped_cells=trapped_cells,
        trapped_shore_m=float(trapped_shore * m),
        far_cells=far_cells,
        bodies=n,
        bodies_without_exit=no,
        groups=tuple(groups),
        distance=dist,
        exits=exits,
        swim=swim,
    )


def _group_rows(
    lab: NDArray[np.int64], n: int, dist: F64, shore_cell: NDArray[np.int64]
) -> list[tuple[int, int, np.int64, int]]:
    """Per label 0 .. n - 1 of ``lab`` (-1: none): (its first cell in row-major order as a
    flat index, its cell count, the sum of ``shore_cell`` over it, the flat index of its
    cell of greatest distance, the first such in row-major order, NaN as -1 and inf as
    1e12). One sort of the labelled cells, not a pass over the lattice per label."""
    if n == 0:
        return []
    flat = np.flatnonzero(lab.ravel() >= 0)
    labs = lab.ravel()[flat]
    vals = np.nan_to_num(dist, nan=-1.0, posinf=1e12).ravel()[flat]
    cells = np.bincount(labs, minlength=n)
    shore = np.zeros(n, dtype=np.int64)
    np.add.at(shore, labs, shore_cell.ravel()[flat].astype(np.int64))
    uniq, at = np.unique(labs, return_index=True)
    first = np.full(n, -1, dtype=np.int64)
    first[uniq] = flat[at]
    # Greatest value first, then the lowest flat index: ``argmax``'s first maximum.
    order = np.lexsort((flat, -vals, labs))
    heads = np.flatnonzero(np.r_[True, labs[order][1:] != labs[order][:-1]])
    far = np.full(n, -1, dtype=np.int64)
    far[labs[order][heads]] = flat[order][heads]
    return [(int(first[k]), int(cells[k]), shore[k], int(far[k])) for k in range(n)]


# --------------------------------------------------------------------------------------
# Beaches
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Beach:
    x: float
    y: float
    """Where the beach meets the water (local metres)."""
    dx: float
    dy: float
    """Unit direction from the water up the beach."""
    level: float
    """Water level (the heights' frame)."""
    nodes: int
    max_cut_m: float
    max_fill_m: float


@dataclass(frozen=True, eq=False)
class BeachPlan:
    beaches: tuple[Beach, ...]
    heights: NDArray[np.float32]
    """The terrain grid with the beaches cut."""
    left: tuple[tuple[float, float, str], ...] = ()
    """Trapped stretches no beach could serve: (x, y, why)."""

    def summary(self) -> str:
        return (
            f"{len(self.beaches)} beaches cut "
            f"({sum(b.nodes for b in self.beaches)} terrain nodes, cut up to "
            f"{max((b.max_cut_m for b in self.beaches), default=0.0):.1f} m, filled up to "
            f"{max((b.max_fill_m for b in self.beaches), default=0.0):.1f} m); "
            f"{len(self.left)} trapped stretches left"
        )


def _beach_nodes(
    heights: F64,
    spacing: float,
    origin: tuple[float, float],
    x: float,
    y: float,
    dx: float,
    dy: float,
    level: float,
    protect: B,
) -> tuple[dict[tuple[int, int], float], float, float] | None:
    """Node targets of a beach at (x, y) running up (dx, dy); None if a protected node
    would change or the cut is too deep."""
    rows, cols = heights.shape
    reach = (BEACH_DEPTH_M + MAX_CUT_M) / BEACH_GRADE + 2 * spacing
    half = BEACH_WIDTH_M / 2
    span = math.ceil((reach + half) / spacing) + 1
    c0 = round((x - origin[0]) / spacing)
    r0 = round((y - origin[1]) / spacing)
    targets: dict[tuple[int, int], float] = {}
    max_cut = 0.0
    max_fill = 0.0
    for r in range(max(r0 - span, 0), min(r0 + span + 1, rows)):
        for c in range(max(c0 - span, 0), min(c0 + span + 1, cols)):
            px = origin[0] + c * spacing - x
            py = origin[1] + r * spacing - y
            t = px * dx + py * dy  # along the beach, up from the water's edge
            s = -px * dy + py * dx  # across
            if abs(s) > half or t < -spacing * 1.5 or t > reach:
                continue
            target = level + BEACH_GRADE * t
            h = float(heights[r, c])
            if t >= 0:
                new = min(h, max(target, level + DRY_M))
                if new < h - 1e-6 and h - new > MAX_CUT_M:
                    return None
            else:
                new = max(h, min(target, level - BEACH_DEPTH_M * 0.2))
            if abs(new - h) < 1e-6:
                continue
            if protect[r, c]:
                continue  # roads and rail beds stay: the beach meets them as it can
            targets[(r, c)] = new
            max_cut = max(max_cut, h - new)
            max_fill = max(max_fill, new - h)
    return targets, max_cut, max_fill


def plan_beaches(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    field_: WaterField,
    report: TrapReport,
    protect: B,
    *,
    ground_of: Callable[[NDArray[np.floating]], Ground],
    walls: F64 | None = None,
    max_beaches: int = 200,
    edge: tuple[float, float] | None = None,
    max_trials: int | None = None,
    local_ground: bool = False,
) -> BeachPlan:
    """Cut beaches until no water is trapped (or no site is left). ``ground_of(h)`` gives
    the ground function of a height grid (the check runs again after every beach).
    ``max_trials``: at most this many sites tried in all (each try runs the whole check
    again); the stretches left then are listed as such. None: no limit.

    ``local_ground``: the caller vouches that ``ground_of(h)`` is evaluated point by
    point and its value at a point depends only on the nodes of ``h`` (on the grid of
    ``spacing`` and ``origin``) within one ``spacing`` of the point along each axis, the
    point first clamped into the grid (the terrain mesh, ``terrain_height``). Then a
    trial samples the ground again only near the nodes it changes and reuses the rest,
    and counts its trapped cells only where they can change (``_LocalCheck``): the
    same numbers as the whole check."""
    h = np.asarray(heights, dtype=np.float64).copy()
    beaches: list[Beach] = []
    left: list[tuple[float, float, str]] = []
    tried: set[tuple[int, int]] = set()
    current = report
    rows, cols = field_.level.shape
    m = field_.m
    trials = 0
    # The walls do not change with the ground: their tops once for every trial.
    tops = None if walls is None or len(walls) == 0 or rows == 0 else _wall_tops(field_, walls)
    local = _LocalCheck(field_, ground_of(h), tops, edge) if local_ground and rows else None
    while current.groups and len(beaches) < max_beaches:
        if max_trials is not None and trials >= max_trials:
            break
        # The worst stretch first; within it, candidate shore cells nearest its far point.
        group = max(current.groups, key=lambda g: (g.distance_m, g.cells, -g.x, -g.y))
        trapped = current.shore & ~(current.distance <= SWIM_REACH_M)
        cand = []
        for dr, dc in _STEPS:
            side_cells = trapped & ~_shift(current.swim, dr, dc, True)
            for r, c in zip(*np.nonzero(side_cells), strict=True):
                cx, cy = field_.centres(np.array([r]), np.array([c]))
                d2 = (cx[0] - group.x) ** 2 + (cy[0] - group.y) ** 2
                cand.append((d2, int(r), int(c), dc, dr))
        cand.sort()
        done = False
        for _, r, c, dc, dr in cand[:400]:
            if (r, c) in tried:
                continue
            tried.add((r, c))
            if not (0 <= r < rows and 0 <= c < cols):
                continue
            cx, cy = field_.centres(np.array([r]), np.array([c]))
            lv = float(field_.level[r, c])
            # The beach runs up the shore normal: the direction to the shore neighbour
            # averaged with the local dry side, snapped to the lattice step.
            bx, by = float(cx[0]) + dc * m / 2, float(cy[0]) + dr * m / 2
            got = _beach_nodes(h, spacing, origin, bx, by, float(dc), float(dr), lv, protect)
            if got is None or not got[0]:
                continue
            targets, cut, fill = got
            if max_trials is not None and trials >= max_trials:
                break
            trials += 1
            trial = h.copy()
            for (rr, cc), v in targets.items():
                trial[rr, cc] = v
            if local is None:
                after = trap_report(field_, ground_of(trial), walls, edge=edge)
                accept = after.trapped_cells < current.trapped_cells
            else:
                box = _ground_box(field_, targets, spacing, origin, h.shape)
                accept = local.try_change(ground_of(trial), box) < current.trapped_cells
                if accept:
                    after = local.accept()
                else:
                    local.undo()
            if not accept:
                continue
            h = trial
            beaches.append(Beach(bx, by, float(dc), float(dr), lv, len(targets), cut, fill))
            current = after
            done = True
            break
        if not done:
            left.append((group.x, group.y, "no shore site takes a beach (protected or too high)"))
            # Stop working on this stretch: mark its cells as served for the loop.
            current = _without(current, group)
    left.extend(
        (g.x, g.y, "beach budget reached") for g in current.groups if len(beaches) >= max_beaches
    )
    if max_trials is not None and trials >= max_trials:
        served = {(x, y) for x, y, _ in left}
        left.extend(
            (g.x, g.y, "trial budget reached") for g in current.groups if (g.x, g.y) not in served
        )
    return BeachPlan(tuple(beaches), h.astype(np.float32), tuple(sorted(left)))


def _ground_box(
    field_: WaterField,
    targets: Iterable[tuple[int, int]],
    spacing: float,
    origin: tuple[float, float],
    shape: tuple[int, int],
) -> tuple[int, int, int, int]:
    """The lattice box ``(r0, r1, c0, c1)`` (half open) holding every cell whose ground
    samples can change when the grid nodes ``targets`` (row, col) change, for a ground
    of the kind ``plan_beaches`` takes with ``local_ground``: a point's value depends
    only on the nodes within one ``spacing`` of it along each axis, the point clamped
    into the grid first.

    A cell samples the ground over its own square (its centre and half a cell either
    side). A cell can change only if that square, clamped into the grid, comes within
    one spacing of a changed node; every such cell lies in the box, which is the box of
    the changed nodes grown by a spacing and three lattice cells, run to the lattice's
    border on a side where a changed node is within a spacing of the grid's border (a
    point past the border is clamped onto it). More cells than needed are fine:
    sampled again, a cell gives the value it had."""
    rows, cols = field_.level.shape
    m = field_.m
    keys = np.asarray(sorted(targets), dtype=np.int64).reshape(-1, 2)
    grid_rows, grid_cols = shape
    if keys.shape[0] == 0:
        return 0, 0, 0, 0
    r_lo, c_lo = (int(v) for v in keys.min(axis=0))
    r_hi, c_hi = (int(v) for v in keys.max(axis=0))
    grow = spacing + 2 * m

    def span(
        lo_node: int, hi_node: int, o: float, l0: float, n_nodes: int, n_cells: int
    ) -> tuple[int, int]:
        lo = o + lo_node * spacing - grow
        hi = o + hi_node * spacing + grow
        a = max(math.floor((lo - l0) / m) - 1, 0)
        b = min(math.ceil((hi - l0) / m) + 1, n_cells)
        if lo_node <= 1:
            a = 0
        if hi_node >= n_nodes - 2:
            b = n_cells
        return min(a, n_cells), max(b, min(a, n_cells))

    c0, c1 = span(c_lo, c_hi, origin[0], field_.x0, grid_cols, cols)
    r0, r1 = span(r_lo, r_hi, origin[1], field_.y0, grid_rows, rows)
    return r0, r1, c0, c1


def _reach_steps(reach_m: float, m: float) -> int:
    """The most lattice steps whose distance (``steps * m``, as the check computes it)
    is within ``reach_m``."""
    k = max(math.floor(reach_m / m), 0)
    while (k + 1) * m <= reach_m:
        k += 1
    while k > 0 and k * m > reach_m:
        k -= 1
    return k


def _trapped_mask(report: TrapReport, at_edge: B | None, reach_m: float) -> B:
    """The check's trapped cells from its report: swimming cells beside anything else
    inside the lattice, not at the edge, further than the reach from a way out."""
    swim = report.swim
    shore = np.zeros_like(swim)
    for dr, dc in _STEPS:
        shore |= swim & ~_shift(swim, dr, dc, True)
    if at_edge is not None:
        shore &= ~at_edge
    out: B = shore & ~(report.distance <= reach_m)
    return out


class _LocalCheck:
    """The trap check of ``plan_beaches`` with ``local_ground``: the ground sampled once
    and resampled per trial only in the box a trial can change (``_ground_box``), and a
    trial's trapped cells counted only where they can change.

    Why the count is the whole check's: let D be the box of resampled cells and K the
    most steps within the swim reach (``_reach_steps``). A cell's wet, swimming and
    walkable flags are its own ground's, so only cells in D change them; a way out is a
    cell's flags and its four neighbours', so ways out change only within one step of
    D. A cell is trapped by its own and its neighbours' swimming flags, the edge, and
    whether a way out lies within K steps through the water; so a cell further than K
    + 1 steps from D keeps its state. The count is taken over A, D grown by K + 3 cells
    on every side, from the check run on W, A grown by K + 4 (clipped to the lattice):
    for a cell of A everything it depends on lies within K + 2 of it and so inside W,
    where the window's own border is the lattice's or lies beyond what the cell can
    reach (the check on a window misses ways out only on its outermost ring, and adds
    none). Outside A the state is the last accepted one. Accepted trials run the whole
    check, whose count must equal the local one."""

    def __init__(
        self,
        field_: WaterField,
        ground: Ground,
        tops: F64 | None,
        edge: tuple[float, float] | None,
    ) -> None:
        from saearth.generate import _water_native

        rows, cols = field_.level.shape
        self.field = field_
        self.tops = tops
        self.edge = _edge_rows_cols(field_, edge)
        self.at_edge = None if self.edge is None else self.edge[0][:, None] | self.edge[1][None, :]
        rr, cc = _near_cells(field_)
        self.g = np.full((rows, cols), np.inf)
        self.slope = np.full((rows, cols), 90.0)
        self.g[rr, cc], self.slope[rr, cc] = _ground_at(field_, ground, rr, cc)
        self.near = np.zeros((rows, cols), dtype=bool)
        self.near[rr, cc] = True
        self.margin = _reach_steps(SWIM_REACH_M, field_.m) + 3
        self.module = _water_native.native()
        report = self._check(self.field, self.g, self.slope, self.tops, self.edge)
        self.trapped = _trapped_mask(report, self.at_edge, SWIM_REACH_M)
        self.count = report.trapped_cells
        self.pending: tuple[NDArray[np.intp], NDArray[np.intp], F64, F64, int] | None = None

    def _check(
        self,
        field_: WaterField,
        g: F64,
        slope: F64,
        tops: F64 | None,
        edge: tuple[B, B] | None,
    ) -> TrapReport:
        return _trap_core_edges(self.module, field_, g, slope, tops, edge)

    def try_change(self, ground: Ground, box: tuple[int, int, int, int]) -> int:
        """Resample the box with the trial's ground; the whole check's trapped count."""
        rows, cols = self.field.level.shape
        r0, r1, c0, c1 = box
        rr, cc = np.nonzero(self.near[r0:r1, c0:c1])
        rr, cc = rr + r0, cc + c0
        kept = (self.g[rr, cc], self.slope[rr, cc])
        self.g[rr, cc], self.slope[rr, cc] = _ground_at(self.field, ground, rr, cc)
        k = self.margin
        a = (max(r0 - k, 0), min(r1 + k, rows), max(c0 - k, 0), min(c1 + k, cols))
        w = (
            max(a[0] - k - 1, 0),
            min(a[1] + k + 1, rows),
            max(a[2] - k - 1, 0),
            min(a[3] + k + 1, cols),
        )
        ws = (slice(w[0], w[1]), slice(w[2], w[3]))
        sub = WaterField(
            self.field.x0 + w[2] * self.field.m,
            self.field.y0 + w[0] * self.field.m,
            self.field.m,
            self.field.level[ws],
        )
        edge = None if self.edge is None else (self.edge[0][ws[0]], self.edge[1][ws[1]])
        report = self._check(
            sub,
            self.g[ws],
            self.slope[ws],
            None if self.tops is None else self.tops[ws],
            edge,
        )
        at_edge = None if self.at_edge is None else self.at_edge[ws]
        local = _trapped_mask(report, at_edge, SWIM_REACH_M)
        inner = (slice(a[0] - w[0], a[1] - w[0]), slice(a[2] - w[2], a[3] - w[2]))
        before = int(self.trapped[a[0] : a[1], a[2] : a[3]].sum())
        count = self.count - before + int(local[inner].sum())
        self.pending = (rr, cc, kept[0], kept[1], count)
        return count

    def undo(self) -> None:
        """Put back the samples of the last trial."""
        assert self.pending is not None
        rr, cc, g, slope, _ = self.pending
        self.g[rr, cc], self.slope[rr, cc] = g, slope
        self.pending = None

    def accept(self) -> TrapReport:
        """Keep the last trial: the whole check on it."""
        assert self.pending is not None
        count = self.pending[4]
        self.pending = None
        report = self._check(self.field, self.g, self.slope, self.tops, self.edge)
        if report.trapped_cells != count:
            raise RuntimeError(
                f"the local trap count {count} is not the whole check's {report.trapped_cells}"
            )
        self.trapped = _trapped_mask(report, self.at_edge, SWIM_REACH_M)
        self.count = report.trapped_cells
        return report


def _without(report: TrapReport, group: TrapGroup) -> TrapReport:
    rest = tuple(g for g in report.groups if g is not group)
    return TrapReport(
        report.swim_cells,
        report.shore_m,
        report.exit_shore_m,
        report.trapped_cells - group.cells,
        report.trapped_shore_m - group.shore_m,
        report.far_cells,
        report.bodies,
        report.bodies_without_exit,
        rest,
        report.distance,
        report.exits,
        report.swim,
    )


def apply_beaches(heights: NDArray[np.floating], plan: BeachPlan) -> NDArray[np.float32]:
    """The grid with the plan's beaches (the plan carries the final grid)."""
    if plan.heights.shape != np.asarray(heights).shape:
        raise ValueError("beach plan is for another grid")
    return plan.heights


def protected_nodes(
    shape: tuple[int, int],
    spacing: float,
    origin: tuple[float, float],
    lines: Sequence[tuple[F64, float]],
    base: B | None = None,
) -> B:
    """Grid nodes within ``half width + one cell`` of any line ``(points (n, 2), width)``
    (rail beds, embankments), or-ed with ``base`` (road nodes)."""
    rows, cols = shape
    out = np.zeros(shape, dtype=bool) if base is None else np.asarray(base, dtype=bool).copy()
    for pts, width in lines:
        p = np.asarray(pts, dtype=np.float64)
        if p.shape[0] < 2:
            continue
        reach = width / 2 + spacing
        lo = p.min(axis=0) - reach
        hi = p.max(axis=0) + reach
        c0 = max(math.floor((lo[0] - origin[0]) / spacing), 0)
        c1 = min(math.ceil((hi[0] - origin[0]) / spacing), cols - 1)
        r0 = max(math.floor((lo[1] - origin[1]) / spacing), 0)
        r1 = min(math.ceil((hi[1] - origin[1]) / spacing), rows - 1)
        if c1 < c0 or r1 < r0:
            continue
        if np.isfinite(p).all():
            _protect_by_segment(out, p, reach, spacing, origin, (r0, r1, c0, c1))
            continue
        rr, cc = np.mgrid[r0 : r1 + 1, c0 : c1 + 1]
        nx = origin[0] + cc.ravel() * spacing
        ny = origin[1] + rr.ravel() * spacing
        best = np.full(nx.shape, np.inf)
        for a, b in itertools.pairwise(p):
            d = b - a
            L2 = float(d @ d)
            t = (
                np.zeros_like(nx)
                if L2 < 1e-12
                else np.clip(((nx - a[0]) * d[0] + (ny - a[1]) * d[1]) / L2, 0, 1)
            )
            best = np.minimum(best, np.hypot(nx - a[0] - t * d[0], ny - a[1] - t * d[1]))
        out[rr.ravel()[best <= reach], cc.ravel()[best <= reach]] = True
    return out


def _protect_by_segment(
    out: B,
    p: F64,
    reach: float,
    spacing: float,
    origin: tuple[float, float],
    window: tuple[int, int, int, int],
) -> None:
    """Mark the nodes of ``window`` (r0, r1, c0, c1) within ``reach`` of the polyline
    ``p`` (finite), segment by segment over the nodes near each segment only.

    The same nodes as the nearest distance over every segment and every node of the
    window: a node is marked when some segment is within ``reach`` of it, and a node
    further than ``reach + margin`` from a segment's box (``margin`` far above the
    rounding of the measured distance) cannot be within ``reach`` of that segment. Each
    distance is the very expression of the full window's, on the same node
    coordinates."""
    r0, r1, c0, c1 = window
    grow = reach + 1e-6 * (1.0 + float(np.abs(p).max()) + abs(reach))
    for a, b in itertools.pairwise(p):
        d = b - a
        L2 = float(d @ d)
        sc0 = max(math.floor((min(a[0], b[0]) - grow - origin[0]) / spacing) - 1, c0)
        sc1 = min(math.ceil((max(a[0], b[0]) + grow - origin[0]) / spacing) + 1, c1)
        sr0 = max(math.floor((min(a[1], b[1]) - grow - origin[1]) / spacing) - 1, r0)
        sr1 = min(math.ceil((max(a[1], b[1]) + grow - origin[1]) / spacing) + 1, r1)
        if sc1 < sc0 or sr1 < sr0:
            continue
        rr, cc = np.mgrid[sr0 : sr1 + 1, sc0 : sc1 + 1]
        nx = origin[0] + cc.ravel() * spacing
        ny = origin[1] + rr.ravel() * spacing
        t = (
            np.zeros_like(nx)
            if L2 < 1e-12
            else np.clip(((nx - a[0]) * d[0] + (ny - a[1]) * d[1]) / L2, 0, 1)
        )
        near = np.hypot(nx - a[0] - t * d[0], ny - a[1] - t * d[1]) <= reach
        out[rr.ravel()[near], cc.ravel()[near]] = True
