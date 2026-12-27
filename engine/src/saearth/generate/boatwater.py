"""Where a boat may float: one rule for every stage that puts a boat on the water.

A boat stands on built water only: the water plane the build draws, over ground the
build carved. The mapped outline is not enough: inside it the carve leaves road pads,
banks and shallows, and a boat put there stands on land or sits on the bed (the dinghy
of docs/spikes/102, report 194). The rule:

- the water is at least ``BOAT_MIN_DEPTH_M`` deep under the hull's centre and its four
  corners, and
- it has turning room in open water: the same depth at ``TURN_POINTS`` points on a
  circle of the hull's half length plus ``BOAT_TURN_M`` round the centre, so a boat is
  never boxed in between banks or in a slot of deep water its own size.

Depth is a function of points (x, y arrays in local metres) that returns the built
water's depth there: the drawn level less the final ground, zero or less on ground at
or above the level and where no water is drawn (``water.BuiltWater.depth`` in a build).
A hovercraft is a boat here: it is hidden on the water by the same test.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "BOAT_MIN_DEPTH_M",
    "BOAT_TURN_M",
    "REFERENCE_HULL_M",
    "TURN_POINTS",
    "DepthFn",
    "PlannedWater",
    "boat_spot",
    "channel_problem",
    "floats",
    "hull_points",
]

F64 = NDArray[np.float64]
DepthFn = Callable[[F64, F64], F64]

BOAT_MIN_DEPTH_M = 1.0
"""Own choice: the least built depth under every tested point of a boat (boats in SA
draw about a metre; the carve's beds are made for it, ``water.BED_DEPTH_M``)."""
BOAT_TURN_M = 3.0
"""Own choice: the turning circle is this much wider than the hull's half length."""
TURN_POINTS = 8


def hull_points(x: F64, y: F64, heading: F64, half_length: F64, half_width: F64) -> tuple[F64, F64]:
    """(n, 5 + ``TURN_POINTS``) arrays of x and y: each hull's centre, its four corners
    and the points of its turning circle. ``heading`` in degrees counter-clockwise from
    +X, as ``parking.VehicleGenerator.heading``."""
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    hl = np.broadcast_to(np.asarray(half_length, dtype=np.float64), x.shape)
    hw = np.broadcast_to(np.asarray(half_width, dtype=np.float64), x.shape)
    c = np.cos(np.radians(np.asarray(heading, dtype=np.float64)))
    s = np.sin(np.radians(np.asarray(heading, dtype=np.float64)))
    fx, fy = c * hl, s * hl
    sx, sy = -s * hw, c * hw
    xs = [x, x + fx + sx, x + fx - sx, x - fx + sx, x - fx - sx]
    ys = [y, y + fy + sy, y + fy - sy, y - fy + sy, y - fy - sy]
    radius = hl + BOAT_TURN_M
    for k in range(TURN_POINTS):
        a = 2.0 * np.pi * k / TURN_POINTS
        xs.append(x + radius * np.cos(a))
        ys.append(y + radius * np.sin(a))
    return np.stack(xs, axis=1), np.stack(ys, axis=1)


def floats(
    depth: DepthFn,
    x: F64,
    y: F64,
    heading: F64,
    half_length: F64,
    half_width: F64,
    *,
    min_depth: float = BOAT_MIN_DEPTH_M,
) -> NDArray[np.bool_]:
    """Per hull: whether the built water is at least ``min_depth`` deep under its
    centre, its corners and every point of its turning circle."""
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return np.zeros(x.shape, dtype=np.bool_)
    px, py = hull_points(x, y, heading, half_length, half_width)
    d = np.asarray(depth(px.ravel(), py.ravel()), dtype=np.float64).reshape(px.shape)
    ok: NDArray[np.bool_] = (d >= min_depth).all(axis=1)
    return ok


# ---- a boat put afloat for a mission (saearth.scm.storymissions) ----------------------

BOARD_STEP_M = 2.0
"""Own choice: the step of the search for a mission boat's spot."""
BOARD_REACH_M = 40.0
"""Own choice: how far a mission boat may move from the point its mission gives."""
CHANNEL_STEP_M = 5.0
"""Own choice: a course's straight runs between checkpoints are tested this often."""
LEVEL_TOLERANCE_M = 0.05
"""Own choice: checkpoints of one course stand on one water level (a step between two
levels is a weir or a dam a boat cannot pass)."""


def boat_spot(
    depth: DepthFn,
    x: float,
    y: float,
    heading: float,
    half_length: float,
    half_width: float,
    *,
    board_from: tuple[float, float] | None = None,
    ok: Callable[[float, float], bool] | None = None,
    reach_m: float = BOARD_REACH_M,
) -> tuple[float, float] | None:
    """Where a mission boat floats (``floats``, and ``ok`` there: clear of drawn
    solids such as a pier deck over the water): with ``board_from`` (the bank point the
    player comes from), the floating spot on the straight line from it towards (x, y)
    nearest to it, so the swim out is as short as it can be; else (x, y) itself, or the
    nearest floating spot on rings ``BOARD_STEP_M`` apart within ``reach_m``. None when
    no spot floats. ``heading`` as ``floats`` (counter-clockwise from +X)."""

    def good(px: float, py: float) -> bool:
        afloat = floats(
            depth,
            np.array([px]),
            np.array([py]),
            np.array([heading]),
            np.array([half_length]),
            np.array([half_width]),
        )
        return bool(afloat[0]) and (ok is None or ok(px, py))

    if board_from is not None:
        bx, by = float(board_from[0]), float(board_from[1])
        run = float(np.hypot(x - bx, y - by))
        steps = int(run // BOARD_STEP_M)
        for k in range(steps + 1):
            t = min(1.0, k * BOARD_STEP_M / run) if run > 0 else 1.0
            px, py = bx + (x - bx) * t, by + (y - by) * t
            if good(px, py):
                return round(px, 1), round(py, 1)
    if good(x, y):
        return round(x, 1), round(y, 1)
    rings = int(reach_m // BOARD_STEP_M)
    for k in range(1, rings + 1):
        r = k * BOARD_STEP_M
        n = max(8, int(2 * np.pi * r / BOARD_STEP_M))
        for j in range(n):
            a = 2.0 * np.pi * j / n
            px, py = x + r * float(np.cos(a)), y + r * float(np.sin(a))
            if good(px, py):
                return round(px, 1), round(py, 1)
    return None


COURSE_DEEP_M = 2.0
"""Own choice: a checkpoint shallower than this moves to deeper water nearby (the
build's bed ramps down from the bank, so the middle line of the mapped water can pass
over shallows at a bend)."""
COURSE_REACH_M = 30.0
COURSE_STEP_M = 3.0
"""How far, and in what steps, a checkpoint on the water may move to deeper water."""
MAX_COURSE_POINTS = 40
"""The most checkpoints a course has (``storymissions``)."""
MIN_GAP_M = 30.0
"""Own choice: two checkpoints of a course on the water stand at least this far apart
where the water allows (two a boat crosses in the same second read as one)."""


def _thin(
    depth: DepthFn,
    pts: list[tuple[float, float]],
    start: tuple[float, float] | None,
    min_depth: float,
) -> list[tuple[float, float]]:
    """Checkpoints closer than ``MIN_GAP_M`` to the next merged: the earlier one goes
    when the run past it stays deep enough (the last one always stays)."""
    out = list(pts)
    i = 0
    while i < len(out) - 1:
        if np.hypot(out[i + 1][0] - out[i][0], out[i + 1][1] - out[i][1]) >= MIN_GAP_M:
            i += 1
            continue
        prev = out[i - 1] if i > 0 else start
        if prev is None or _first_shallow(depth, prev, out[i + 1], min_depth) is None:
            del out[i]
            continue
        if i + 2 < len(out) and _first_shallow(depth, out[i], out[i + 2], min_depth) is None:
            del out[i + 1]
            continue
        i += 1
    return out


def _deepest(depth: DepthFn, x: float, y: float, reach: float) -> tuple[float, float, float]:
    """The deepest drawn point within ``reach`` of (x, y) on a grid ``COURSE_STEP_M``
    apart, the nearest among equals: (x, y, depth)."""
    k = int(reach // COURSE_STEP_M)
    off = np.arange(-k, k + 1) * COURSE_STEP_M
    gx, gy = np.meshgrid(off, off)
    keep = np.hypot(gx, gy) <= reach + 1e-9
    gx, gy = gx[keep], gy[keep]
    d = np.asarray(depth(x + gx, y + gy), dtype=np.float64)
    d = np.where(np.isfinite(d), d, -1e9)
    order = np.lexsort((np.hypot(gx, gy), -np.minimum(d, COURSE_DEEP_M + 1.0)))
    i = int(order[0])
    return float(x + gx[i]), float(y + gy[i]), float(d[i])


def _first_shallow(
    depth: DepthFn, a: tuple[float, float], b: tuple[float, float], min_depth: float
) -> tuple[float, float] | None:
    """The first point ``CHANNEL_STEP_M`` along the straight run from a to b where the
    drawn water is shallower than ``min_depth``, or None."""
    n = max(1, int(np.ceil(np.hypot(b[0] - a[0], b[1] - a[1]) / CHANNEL_STEP_M)))
    t = np.arange(n + 1) / n
    xs = a[0] + (b[0] - a[0]) * t
    ys = a[1] + (b[1] - a[1]) * t
    d = np.asarray(depth(xs, ys), dtype=np.float64)
    bad = np.nonzero(~(d >= min_depth))[0]
    return None if not bad.size else (float(xs[bad[0]]), float(ys[bad[0]]))


ROUTE_CELL_M = 4.0
"""Own choice: the grid a course's run round shallows is found on."""
ROUTE_MARGIN_M = (80.0, 250.0)
"""How far beside a straight run the way round may go (tried in turn)."""


def water_route(
    depth: DepthFn,
    a: tuple[float, float],
    b: tuple[float, float],
    *,
    min_depth: float = BOAT_MIN_DEPTH_M,
    margin: float = ROUTE_MARGIN_M[0],
) -> list[tuple[float, float]] | None:
    """The turning points of a way from a to b over drawn water at least ``min_depth``
    deep (a shortest path on a ``ROUTE_CELL_M`` grid within ``margin`` of the box of a
    and b, water under ``COURSE_DEEP_M`` costing three times as much), cut to as few
    points as keep every straight run between them that deep; [] when the straight run
    is deep already, None when there is no such way."""
    import heapq

    if _first_shallow(depth, a, b, min_depth) is None:
        return []
    c = ROUTE_CELL_M
    x0, y0 = min(a[0], b[0]) - margin, min(a[1], b[1]) - margin
    nx = int((max(a[0], b[0]) + margin - x0) // c) + 1
    ny = int((max(a[1], b[1]) + margin - y0) // c) + 1
    gx, gy = np.meshgrid(x0 + np.arange(nx) * c, y0 + np.arange(ny) * c)
    d = np.asarray(depth(gx.ravel(), gy.ravel()), dtype=np.float64).reshape(ny, nx)
    wet = d >= min_depth

    def cell(p: tuple[float, float]) -> tuple[int, int] | None:
        r0, c0 = round((p[1] - y0) / c), round((p[0] - x0) / c)
        best = None
        for dr in range(-3, 4):
            for dc in range(-3, 4):
                r, q = r0 + dr, c0 + dc
                if 0 <= r < ny and 0 <= q < nx and wet[r, q]:
                    k = (dr * dr + dc * dc, r, q)
                    best = k if best is None or k < best else best
        return None if best is None else (best[1], best[2])

    s0, s1 = cell(a), cell(b)
    if s0 is None or s1 is None:
        return None
    weight = np.where(d >= COURSE_DEEP_M, 1.0, 3.0)
    dist = {s0: 0.0}
    back: dict[tuple[int, int], tuple[int, int]] = {}
    heap = [(0.0, s0)]
    while heap:
        g, cur = heapq.heappop(heap)
        if cur == s1:
            break
        if g > dist[cur]:
            continue
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if not dr and not dc:
                    continue
                r, q = cur[0] + dr, cur[1] + dc
                if not (0 <= r < ny and 0 <= q < nx and wet[r, q]):
                    continue
                ng = g + (1.4142 if dr and dc else 1.0) * float(weight[r, q])
                if ng < dist.get((r, q), np.inf):
                    dist[(r, q)] = ng
                    back[(r, q)] = cur
                    heapq.heappush(heap, (ng, (r, q)))
    if s1 not in dist:
        return None
    cells = [s1]
    while cells[-1] != s0:
        cells.append(back[cells[-1]])
    path = [a] + [(float(x0 + q * c), float(y0 + r * c)) for r, q in reversed(cells)] + [b]
    out: list[tuple[float, float]] = []
    i = 0
    while i < len(path) - 1:
        j = len(path) - 1
        while j > i + 1 and _first_shallow(depth, path[i], path[j], min_depth) is not None:
            j -= 1
        if j < len(path) - 1:
            out.append((round(path[j][0], 1), round(path[j][1], 1)))
        i = j
    return out


def settle_course(
    depth: DepthFn,
    level: DepthFn,
    points: list[tuple[float, float]],
    *,
    start: tuple[float, float] | None = None,
    min_depth: float = BOAT_MIN_DEPTH_M,
) -> tuple[list[tuple[float, float]], str | None]:
    """A course's checkpoints fitted to the water a build draws: each one shallower
    than ``COURSE_DEEP_M`` moves to the deepest water within ``COURSE_REACH_M``; where
    the straight run between two of them (or from ``start``, where the boat waits)
    passes over water shallower than ``min_depth``, checkpoints are put in at the turns
    of a way round the shallows (``water_route``), up to ``MAX_COURSE_POINTS``.
    Returns the points and why a boat still cannot run them (``channel_problem``), or
    None."""
    pts = []
    for x, y in points:
        d = float(np.asarray(depth(np.array([x]), np.array([y])))[0])
        if not d >= COURSE_DEEP_M:
            x, y, _ = _deepest(depth, x, y, COURSE_REACH_M)
        pts.append((round(x, 1), round(y, 1)))
    lead = [start] if start is not None else []
    out: list[tuple[float, float]] = []
    prev = lead[0] if lead else None
    for p in pts:
        if prev is not None:
            way = None
            for margin in ROUTE_MARGIN_M:
                way = water_route(depth, prev, p, min_depth=min_depth, margin=margin)
                if way is not None:
                    break
            out.extend(way or [])
        out.append(p)
        prev = p
    out = _thin(depth, out, lead[0] if lead else None, min_depth)
    if len(out) > MAX_COURSE_POINTS:
        return out[:MAX_COURSE_POINTS], (
            f"the way round the shallows needs {len(out)} checkpoints (at most {MAX_COURSE_POINTS})"
        )
    return out, channel_problem(depth, level, lead + out, min_depth=min_depth)


def channel_problem(
    depth: DepthFn,
    level: DepthFn,
    points: list[tuple[float, float]],
    *,
    min_depth: float = BOAT_MIN_DEPTH_M,
) -> str | None:
    """Why a boat cannot run the straight lines between these points in order (a
    course's checkpoints), in plain words; None when it can: every point
    ``CHANNEL_STEP_M`` along them is at least ``min_depth`` deep under one water level
    (``level``: the drawn level at points, NaN where none)."""
    if len(points) < 2:
        return "a course on the water needs two or more checkpoints"
    xs: list[float] = []
    ys: list[float] = []
    for (ax, ay), (bx, by) in itertools.pairwise(points):
        n = max(1, int(np.ceil(np.hypot(bx - ax, by - ay) / CHANNEL_STEP_M)))
        t = np.arange(n) / n
        xs.extend((ax + (bx - ax) * t).tolist())
        ys.extend((ay + (by - ay) * t).tolist())
    xs.append(points[-1][0])
    ys.append(points[-1][1])
    px, py = np.asarray(xs), np.asarray(ys)
    d = np.asarray(depth(px, py), dtype=np.float64)
    shallow = np.nonzero(~(d >= min_depth))[0]
    if shallow.size:
        i = int(shallow[0])
        got = float(d[i])
        what = (
            "no water is drawn"
            if not np.isfinite(got)
            else f"the water is {max(got, 0.0):.1f} m deep"
        )
        return f"at ({px[i]:.0f}, {py[i]:.0f}) on the way {what} (a boat needs {min_depth:g} m)"
    lv = np.asarray(level(px, py), dtype=np.float64)
    if float(np.nanmax(lv) - np.nanmin(lv)) > LEVEL_TOLERANCE_M:
        return (
            f"the course crosses from water at {np.nanmin(lv):.1f} m to water at "
            f"{np.nanmax(lv):.1f} m (a weir or a dam between them)"
        )
    return None


# ---- the water a build will draw, before a build (saearth.generate.story_terrain) ----

REFERENCE_HULL_M = (4.0, 1.5)
"""(half length, half width) of the boat a stage before the build tests water with: about
a speedboat's (own choice; the stock speeder is about 8 by 3 m). The build reads each
boat's own size from the user's files (``clearglue.BOAT_SIZE`` is the same fallback)."""


class PlannedWater:
    """The water a build will draw, worked out before any build from the mapped water
    and the elevation by the build's own rules, so a stage that plans a boat (the story
    terrain finder) uses the test the build applies (``floats``, ``channel_problem``)
    on the depth the build will make:

    - the levels: ``water.estimate_levels`` (each river reach one flat plane; a step
      between reaches is a weir no course crosses);
    - the bed: ``water.carve_water``'s ramp from the bank (each kind's ``BED_DEPTH_M``
      over ``BED_RAMP_M``, smoothstep, small lakes as ponds), cut into the elevation
      grid only where it lies below the ground, and the bank lip beside it;
    - narrow channels and creeks (``water.CHANNEL_WIDTH_M``, ``creek_regions``) are no
      boat water: a creek is drawn as ground, a channel's bed is ``channelbank.DEPTH_M``
      at its deepest, no room for a boat to float and turn.

    What it cannot know (the build decides it later): roads graded over the bank, the
    stock limits dropping or merging reaches (``fit_water``: fewer, longer reaches, so
    more water stands on one level, never less), and beaches cut where a swimmer gets
    out. Depth and level are functions of points, as ``water.BuiltWater``'s."""

    def __init__(
        self,
        build: Any,
        heights: NDArray[np.floating],
        spacing: float,
        origin: tuple[float, float],
    ) -> None:
        from saearth.generate import water as gw
        from saearth.generate._roadgrade import GridSpec

        h = np.array(heights, dtype=np.float64)
        levels = gw.estimate_levels(build, h, spacing, origin)
        label, lvl = gw._region_lookup(levels)
        lat = build.lattice
        narrow = np.array(gw._narrow_regions(levels, lat), dtype=bool)
        self.lattice = lat
        self.lvl = lvl
        self.label = label
        # Boat water: the regions carved into the grid (not narrow channels, not creeks).
        boat = label.copy()
        if narrow.any():
            boat[np.isin(label, np.nonzero(narrow)[0])] = -1
        self.boat = boat
        self.spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), *h.shape)
        if not levels.regions:
            self.heights = h
            return
        areas = {b.id: b.area_m2 for b in build.bodies}
        depth_full = np.zeros(len(levels.regions))
        ramp_full = np.ones(len(levels.regions))
        for k, r in enumerate(levels.regions):
            kind = r.kind
            if kind in ("lake", "reservoir") and areas.get(r.body_id, 0.0) < gw.SMALL_LAKE_M2:
                kind = "pond"
            depth_full[k] = gw.BED_DEPTH_M[kind]
            ramp_full[k] = gw.BED_RAMP_M[kind]
        spec = self.spec
        gx, gy = np.meshgrid(
            spec.x0 + np.arange(spec.cols) * spec.spacing,
            spec.y0 + np.arange(spec.rows) * spec.spacing,
        )
        region = self._cells(label, gx, gy)
        inside = region >= 0
        carved = inside & ~narrow[np.maximum(region, 0)]
        sea_ids = [k for k, r in enumerate(levels.regions) if r.kind == "sea"]
        open_sea = np.isin(label, sea_ids) if sea_ids else None
        ids = np.nonzero(carved.ravel())[0]
        if ids.size:
            px, py = gx.ravel()[ids], gy.ravel()[ids]
            reg = region.ravel()[ids]
            dist = gw._bank_distance(label >= 0, lat, px, py, float(ramp_full.max()), open_sea)
            t = np.clip(dist / ramp_full[reg], 0.0, 1.0)
            bed = lvl[reg] - depth_full[reg] * t * t * (3 - 2 * t)
            flat = h.ravel()
            flat[ids] = np.minimum(flat[ids], bed)
            h = flat.reshape(h.shape)
            # The bank lip: land beside carved water up to LIP_RANGE_M under its level
            # stands LIP_M over it (``carve_water``).
            level_grid = np.where(carved, lvl[np.maximum(region, 0)], np.nan)
            pad = np.pad(level_grid, 1, constant_values=np.nan)
            rows, cols = spec.rows, spec.cols
            near = np.full(h.shape, np.nan)
            for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                near = np.fmin(near, pad[1 + dr : 1 + dr + rows, 1 + dc : 1 + dc + cols])
            bank = ~inside & np.isfinite(near) & (h >= near - gw.LIP_RANGE_M)
            h = np.where(bank, np.maximum(h, near + gw.LIP_M), h)
        self.heights = h

    def _cells(self, grid: NDArray[np.int32], x: Any, y: Any) -> NDArray[np.int32]:
        lat = self.lattice
        px = np.asarray(x, dtype=np.float64)
        py = np.asarray(y, dtype=np.float64)
        c = np.floor((px - lat.lo) / lat.m).astype(np.int64)
        r = np.floor((py - lat.lo) / lat.m).astype(np.int64)
        ok = (c >= 0) & (c < lat.n) & (r >= 0) & (r < lat.n)
        out = np.full(px.shape, -1, dtype=np.int32)
        out[ok] = grid[r[ok], c[ok]]
        return out

    def region(self, x: Any, y: Any) -> NDArray[np.int32]:
        """The boat-water region (one flat plane) at each point; -1 where none."""
        return self._cells(self.boat, x, y)

    def level(self, x: Any, y: Any) -> F64:
        """The planned level of boat water at each point; NaN where none."""
        k = self.region(x, y)
        if not self.lvl.size:
            return np.full(k.shape, np.nan)
        out: F64 = np.where(k >= 0, self.lvl[np.maximum(k, 0)], np.nan)
        return out

    def depth(self, x: Any, y: Any) -> F64:
        """The planned depth at each point (level less the planned ground); ``-inf``
        where no boat water is planned."""
        from saearth.generate._roadgrade import sample_triangles

        px = np.asarray(x, dtype=np.float64)
        py = np.asarray(y, dtype=np.float64)
        lv = self.level(px, py)
        ground = sample_triangles(self.heights, self.spec, px.ravel(), py.ravel()).reshape(px.shape)
        out: F64 = np.where(np.isfinite(lv), lv - ground, -np.inf)
        return out
