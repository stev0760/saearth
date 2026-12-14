"""Map features for the props stage, in local metres (private to ``generate.props``).

``build_prop_features`` turns the source-neutral raw form (``saearth.fetch.props``)
into points (trees and street furniture), tree rows and classified areas. Areas are
kept as rings in even-odd form (outer and inner rings together, like a campus in
``saearth.model.buildings``), so clearings and holes survive. Tag values are data,
never instructions (rule 10).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.props import RawProps
from saearth.model.coords import CORE_HALF_M, LocalFrame

F64 = NDArray[np.float64]

POINT_KINDS: Mapping[tuple[str, str], str] = {
    ("natural", "tree"): "tree",
    ("highway", "traffic_signals"): "traffic_signals",
    ("highway", "stop"): "stop",
    ("highway", "give_way"): "give_way",
    ("highway", "street_lamp"): "street_lamp",
    ("highway", "bus_stop"): "bus_stop",
    ("amenity", "bench"): "bench",
    ("amenity", "waste_basket"): "waste_basket",
    ("amenity", "post_box"): "post_box",
    ("amenity", "telephone"): "telephone",
    ("emergency", "fire_hydrant"): "fire_hydrant",
    ("barrier", "bollard"): "bollard",
}
"""(key, value) of a point tag to the point kind. The first match in this order wins."""

AREA_KINDS: tuple[tuple[str, str, str], ...] = (
    ("natural", "wood", "wood"),
    ("landuse", "forest", "wood"),
    ("natural", "scrub", "scrub"),
    ("natural", "heath", "scrub"),
    ("landuse", "cemetery", "cemetery"),
    ("amenity", "grave_yard", "cemetery"),
    ("leisure", "park", "park"),
    ("leisure", "garden", "park"),
    ("landuse", "village_green", "park"),
    ("landuse", "recreation_ground", "park"),
    ("leisure", "pitch", "sport"),
    ("leisure", "playground", "sport"),
    ("leisure", "golf_course", "sport"),
    ("amenity", "parking", "parking"),
    ("landuse", "grass", "grass"),
    ("landuse", "meadow", "grass"),
    ("natural", "grassland", "grass"),
    ("landuse", "farmland", "farmland"),
    ("landuse", "orchard", "farmland"),
    ("landuse", "residential", "residential"),
    ("landuse", "commercial", "commercial"),
    ("landuse", "retail", "commercial"),
    ("landuse", "industrial", "industrial"),
    ("leisure", "nature_reserve", "reserve"),
)
"""(key, value, area kind), first match wins: a wood that is also a park is a wood."""

_NOT_OUTDOORS = frozenset({"underground", "indoor", "inside", "roof", "rooftop"})
_MULTI_STOREY = frozenset({"multi-storey", "underground", "rooftop"})


@dataclass(frozen=True)
class PropPoint:
    id: str
    kind: str
    x: float
    y: float
    tags: tuple[tuple[str, str], ...]

    def tag(self, key: str) -> str | None:
        return dict(self.tags).get(key)


@dataclass(frozen=True, eq=False)
class TreeRow:
    id: str
    points: F64
    tags: tuple[tuple[str, str], ...]


@dataclass(frozen=True, eq=False)
class PropArea:
    id: str
    kind: str
    rings: tuple[F64, ...]
    """Closed rings (first point not repeated), outer and inner together (even-odd)."""
    tags: tuple[tuple[str, str], ...]

    def tag(self, key: str) -> str | None:
        return dict(self.tags).get(key)

    @property
    def area_m2(self) -> float:
        total = 0.0
        for ring in self.rings:
            x, y = ring[:, 0], ring[:, 1]
            total += 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
        return abs(total)

    def bbox(self) -> tuple[float, float, float, float]:
        allp = np.concatenate(self.rings)
        return (
            float(allp[:, 0].min()),
            float(allp[:, 1].min()),
            float(allp[:, 0].max()),
            float(allp[:, 1].max()),
        )


@dataclass(frozen=True, eq=False)
class PropFeatures:
    """Everything sorted by ID. ``dropped`` lists (feature id, reason)."""

    points: tuple[PropPoint, ...]
    rows: tuple[TreeRow, ...]
    areas: tuple[PropArea, ...]
    dropped: tuple[tuple[str, str], ...] = ()

    def areas_of(self, *kinds: str) -> tuple[PropArea, ...]:
        """Areas of these kinds, by ID (whatever order the caller built them in)."""
        return tuple(sorted((a for a in self.areas if a.kind in kinds), key=lambda a: a.id))

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for p in self.points:
            out[p.kind] = out.get(p.kind, 0) + 1
        if self.rows:
            out["tree_row"] = len(self.rows)
        for a in self.areas:
            key = f"area:{a.kind}"
            out[key] = out.get(key, 0) + 1
        return dict(sorted(out.items()))


def point_kind(tags: Mapping[str, str]) -> str | None:
    for (key, value), kind in POINT_KINDS.items():
        if tags.get(key) == value:
            return kind
    return None


def area_kind(tags: Mapping[str, str]) -> str | None:
    for key, value, kind in AREA_KINDS:
        if tags.get(key) == value:
            if kind == "parking" and tags.get("parking") in _MULTI_STOREY:
                return None
            return kind
    return None


def join_rings(ways: Sequence[tuple[str, ...]]) -> list[tuple[str, ...]]:
    """Closed rings (as node-ref tuples, closing ref repeated) from way pieces joined
    end to end. Pieces that do not close are dropped. Deterministic for a given order."""
    rings: list[tuple[str, ...]] = []
    open_: list[list[str]] = []
    for way in ways:
        if len(way) < 2:
            continue
        if way[0] == way[-1]:
            if len(way) >= 4:
                rings.append(tuple(way))
            continue
        open_.append(list(way))
    while open_:
        current = open_.pop(0)
        grown = True
        while grown and current[0] != current[-1]:
            grown = False
            for i, other in enumerate(open_):
                if other[0] == current[-1]:
                    current += other[1:]
                elif other[-1] == current[-1]:
                    current += other[-2::-1]
                elif other[-1] == current[0]:
                    current = other[:-1] + current
                elif other[0] == current[0]:
                    current = other[:0:-1] + current
                else:
                    continue
                open_.pop(i)
                grown = True
                break
        if current[0] == current[-1] and len(current) >= 4:
            rings.append(tuple(current))
    return rings


def build_prop_features(
    raw: RawProps,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
) -> PropFeatures:
    """Points inside the extent, tree rows and areas touching it, in local metres."""
    lo, hi = extent
    projected: dict[str, tuple[float, float]] = {}
    dropped: list[tuple[str, str]] = []

    def xy(ref: str) -> tuple[float, float] | None:
        if ref not in projected:
            if ref not in raw.nodes:
                return None
            projected[ref] = frame.to_local(*raw.nodes[ref])
        return projected[ref]

    def line(refs: Sequence[str]) -> F64 | None:
        pts = [xy(r) for r in refs]
        if any(p is None for p in pts):
            return None
        return np.array(pts, dtype=np.float64)

    def touches(pts: F64) -> bool:
        return bool(
            pts[:, 0].max() >= lo
            and pts[:, 0].min() <= hi
            and pts[:, 1].max() >= lo
            and pts[:, 1].min() <= hi
        )

    points: list[PropPoint] = []
    for node in raw.points:
        tags = node.tag_map()
        kind = point_kind(tags)
        if kind is None:
            continue
        if tags.get("location") in _NOT_OUTDOORS or tags.get("covered") == "yes":
            dropped.append((node.feature_id, "not outdoors at ground level"))
            continue
        x, y = frame.to_local(node.lat, node.lon)
        if not (lo <= x <= hi and lo <= y <= hi):
            continue
        points.append(PropPoint(node.feature_id, kind, x, y, node.tags))

    ways = {w.feature_id: w for w in raw.ways}
    rows: list[TreeRow] = []
    areas: list[PropArea] = []
    for way in raw.ways:
        tags = way.tag_map()
        if tags.get("natural") == "tree_row":
            pts = line(way.node_refs)
            if pts is None or len(pts) < 2:
                dropped.append((way.feature_id, "tree row with missing nodes"))
                continue
            if touches(pts):
                rows.append(TreeRow(way.feature_id, pts, way.tags))
            continue
        kind = area_kind(tags)
        if kind is None:
            continue
        if len(way.node_refs) < 4 or way.node_refs[0] != way.node_refs[-1]:
            dropped.append((way.feature_id, "area way is not closed"))
            continue
        pts = line(way.node_refs[:-1])
        if pts is None:
            dropped.append((way.feature_id, "area way with missing nodes"))
            continue
        if touches(pts):
            areas.append(PropArea(way.feature_id, kind, (pts,), way.tags))
    for rel in raw.relations:
        tags = rel.tag_map()
        kind = area_kind(tags)
        if kind is None or tags.get("type") != "multipolygon":
            continue
        pieces = [
            ways[m.ref].node_refs
            for m in rel.members
            if m.kind == "way" and m.ref in ways and m.role in ("outer", "inner", "")
        ]
        rings = []
        for ring in join_rings(pieces):
            pts = line(ring[:-1])
            if pts is not None and len(pts) >= 3:
                rings.append(pts)
        if not rings:
            dropped.append((rel.feature_id, "multipolygon with no closed ring"))
            continue
        if any(touches(r) for r in rings):
            areas.append(PropArea(rel.feature_id, kind, tuple(rings), rel.tags))
    points.sort(key=lambda p: p.id)
    rows.sort(key=lambda r: r.id)
    areas.sort(key=lambda a: a.id)
    return PropFeatures(tuple(points), tuple(rows), tuple(areas), tuple(sorted(dropped)))


def fill_even_odd(
    rings: Sequence[F64], x0: float, y0: float, step: float, shape: tuple[int, int]
) -> NDArray[np.bool_]:
    """Nodes (r, c) at (x0 + c * step, y0 + r * step) inside the rings (even-odd), by
    scanline: for every row, the crossings of all ring edges toggle the parity.

    All edges at once: every (edge, row) crossing gets the very expressions of the loop
    per edge (``_fill_even_odd_py``, the reference), and a node's parity is the count of
    crossings right of it, odd or even, which is what the toggles give in any order.
    Rings the arrays do not take (not float64, not finite) go to the reference."""
    rows, cols = shape
    usable = [r for r in rings if len(r) >= 3]
    if not all(
        isinstance(r, np.ndarray) and r.dtype == np.float64 and r.ndim == 2 for r in usable
    ) or not all(np.isfinite(r[:, :2]).all() for r in usable):
        return _fill_even_odd_py(rings, x0, y0, step, shape)
    out = np.zeros(shape, dtype=bool)
    if not usable or rows <= 0 or cols <= 0:
        return out
    ax = np.concatenate([r[:, 0] for r in usable])
    ay = np.concatenate([r[:, 1] for r in usable])
    bx = np.concatenate([np.roll(r[:, 0], -1) for r in usable])
    by = np.concatenate([np.roll(r[:, 1], -1) for r in usable])
    moving = ay != by
    ax, ay, bx, by = ax[moving], ay[moving], bx[moving], by[moving]
    ylo = np.where(ay < by, ay, by)
    yhi = np.where(ay < by, by, ay)
    r0 = np.maximum(np.ceil((ylo - y0) / step), 0)
    r1 = np.minimum(np.ceil((yhi - y0) / step) - 1, rows - 1)
    if not (np.isfinite(r0).all() and np.isfinite(r1).all()):
        return _fill_even_odd_py(rings, x0, y0, step, shape)
    lo = r0.astype(np.int64)
    hi = r1.astype(np.int64)
    counts = np.maximum(hi - lo + 1, 0)
    total = int(counts.sum())
    if total == 0:
        return out
    owner = np.repeat(np.arange(lo.size, dtype=np.int64), counts)
    starts = np.concatenate([[0], np.cumsum(counts)[:-1]])
    r = lo[owner] + (np.arange(total, dtype=np.int64) - np.repeat(starts, counts))
    ys = y0 + r * step
    xc = ax[owner] + (ys - ay[owner]) * (bx[owner] - ax[owner]) / (by[owner] - ay[owner])
    cut = np.clip(np.ceil((xc - x0) / step).astype(np.int64), 0, cols)
    # The parity of the crossings at each (row, cut), then of those right of node c
    # (cut > c): an exclusive-or running from the row's end. Only the rows crossed and
    # the columns left of the furthest cut can change.
    r_lo, r_hi = int(r.min()), int(r.max())
    width = int(cut.max())
    if width == 0:
        return out
    hits = np.zeros((r_hi - r_lo + 1, width + 1), dtype=np.uint8)
    np.bitwise_xor.at(hits, (r - r_lo, cut), 1)
    right = np.bitwise_xor.accumulate(hits[:, ::-1], axis=1)[:, ::-1]
    out[r_lo : r_hi + 1, :width] = right[:, 1:].astype(bool)
    return out


def _fill_even_odd_py(
    rings: Sequence[F64], x0: float, y0: float, step: float, shape: tuple[int, int]
) -> NDArray[np.bool_]:
    """``fill_even_odd`` edge by edge and row by row: the reference."""
    rows, cols = shape
    out = np.zeros(shape, dtype=bool)
    for ring in rings:
        if len(ring) < 3:
            continue
        ax, ay = ring[:, 0], ring[:, 1]
        bx, by = np.roll(ax, -1), np.roll(ay, -1)
        for i in range(len(ax)):
            ya, yb = ay[i], by[i]
            if ya == yb:
                continue
            ylo, yhi = (ya, yb) if ya < yb else (yb, ya)
            r0 = max(int(np.ceil((ylo - y0) / step)), 0)
            r1 = min(int(np.ceil((yhi - y0) / step)) - 1, rows - 1)
            if r1 < r0:
                continue
            ys = y0 + np.arange(r0, r1 + 1) * step
            xc = ax[i] + (ys - ya) * (bx[i] - ax[i]) / (yb - ya)
            # Toggle every node left of the crossing: nodes with x < xc.
            cut = np.clip(np.ceil((xc - x0) / step).astype(np.int64), 0, cols)
            for k, r in enumerate(range(r0, r1 + 1)):
                if cut[k] > 0:
                    out[r, : cut[k]] ^= True
    return out


def points_inside(rings: Sequence[F64], x: F64, y: F64) -> NDArray[np.bool_]:
    """Even-odd test of many points against rings, vectorised over the points. Many
    points against many edges go to ``points_inside_sorted`` (the same answer: the
    same crossings, counted by edge instead of by point); few points, or few points
    for each edge, go to ``_points_inside_pairs`` (the same toggles in one array); many
    points against a few edges to the loop, which is quicker there."""
    edges = sum(len(r) for r in rings)
    if isinstance(x, np.ndarray) and x.ndim == 1 and x.size * edges >= _SORTED_WORK:
        return points_inside_sorted(rings, x, y)
    if np.size(x) <= _PAIRS_POINTS or edges * _PAIRS_POINTS_PER_EDGE >= np.size(x):
        return _points_inside_pairs(rings, x, y)
    return _points_inside_loop(rings, x, y)


_PAIRS_POINTS = 512
_PAIRS_POINTS_PER_EDGE = 64
"""Up to this many points (or points per edge) the pairs test pays (measured: 1000
points against 4 edges are quicker in the loop, against 40 in the pairs)."""


def _points_inside_pairs(rings: Sequence[F64], x: F64, y: F64) -> NDArray[np.bool_]:
    """``_points_inside_loop`` for few points and edges: every (point, edge) pair in one
    array, each pair's toggle the loop's very test (``lo <= y < hi`` and ``x`` left of
    the crossing ``px + (y - py) * (qx - px) / (qy - py)``, horizontal edges never),
    the parity of the toggles the answer (an XOR of the same toggles). Falls back to
    the loop for input it does not take (as ``points_inside_sorted``)."""
    if not (
        isinstance(x, np.ndarray)
        and isinstance(y, np.ndarray)
        and x.dtype == np.float64
        and y.dtype == np.float64
        and x.ndim == 1
        and x.shape == y.shape
        and all(isinstance(r, np.ndarray) and r.dtype == np.float64 and r.ndim == 2 for r in rings)
    ):
        return _points_inside_loop(rings, x, y)
    usable = [r for r in rings if len(r)]
    if x.size == 0 or not usable:
        return np.zeros(x.shape, dtype=bool)
    if len(usable) == 1:
        r = usable[0]
        px, py = r[:, 0], r[:, 1]
        qx = np.concatenate([px[1:], px[:1]])  # np.roll(px, -1)
        qy = np.concatenate([py[1:], py[:1]])
    else:
        px = np.concatenate([r[:, 0] for r in usable])
        py = np.concatenate([r[:, 1] for r in usable])
        qx = np.concatenate([np.concatenate([r[1:, 0], r[:1, 0]]) for r in usable])
        qy = np.concatenate([np.concatenate([r[1:, 1], r[:1, 1]]) for r in usable])
    use = py != qy
    if not use.all():
        px, py, qx, qy = px[use], py[use], qx[use], qy[use]
    if px.size == 0:
        return np.zeros(x.shape, dtype=bool)
    lo, hi = np.minimum(py, qy), np.maximum(py, qy)
    yy = y[:, None]
    sel = (yy >= lo[None, :]) & (yy < hi[None, :])
    if not sel.any():
        return np.zeros(x.shape, dtype=bool)
    with np.errstate(all="ignore"):
        xc = px[None, :] + (yy - py[None, :]) * (qx - px)[None, :] / (qy - py)[None, :]
    toggles = sel & (x[:, None] < xc)
    out: NDArray[np.bool_] = (np.count_nonzero(toggles, axis=1) & 1).astype(bool)
    return out


_SORTED_WORK = 200_000
"""Points times edges from which the sorted test pays."""


def _points_inside_loop(rings: Sequence[F64], x: F64, y: F64) -> NDArray[np.bool_]:
    """``points_inside`` edge by edge over every point: the reference."""
    inside = np.zeros(np.shape(x), dtype=bool)
    for ring in rings:
        px, py = ring[:, 0], ring[:, 1]
        qx, qy = np.roll(px, -1), np.roll(py, -1)
        for i in range(len(px)):
            if py[i] == qy[i]:
                continue
            lo, hi = (py[i], qy[i]) if py[i] < qy[i] else (qy[i], py[i])
            sel = (y >= lo) & (y < hi)
            if not sel.any():
                continue
            xc = px[i] + (y[sel] - py[i]) * (qx[i] - px[i]) / (qy[i] - py[i])
            idx = np.nonzero(sel)[0]
            inside[idx[x[sel] < xc]] ^= True
    return inside


def points_inside_sorted(rings: Sequence[F64], x: F64, y: F64) -> NDArray[np.bool_]:
    """``points_inside`` for rings of many edges: the points sorted by y, so each edge
    finds the points of its rows by a binary search instead of a pass over all of them,
    and every (point, edge) pair it counts gets the very crossing expression of
    ``points_inside``; the parity of the count is the result (an XOR of the same toggles).
    Falls back to ``points_inside`` for input it does not take (non-float64 or
    non-finite values, points not one-dimensional)."""
    if not (
        isinstance(x, np.ndarray)
        and isinstance(y, np.ndarray)
        and x.dtype == np.float64
        and y.dtype == np.float64
        and x.ndim == 1
        and x.shape == y.shape
        and all(isinstance(r, np.ndarray) and r.dtype == np.float64 and r.ndim == 2 for r in rings)
    ):
        return _points_inside_loop(rings, x, y)
    usable = [r for r in rings if len(r)]
    if x.size == 0 or not usable:
        return _points_inside_loop(rings, x, y)
    px = np.concatenate([r[:, 0] for r in usable])
    py = np.concatenate([r[:, 1] for r in usable])
    qx = np.concatenate([np.roll(r[:, 0], -1) for r in usable])
    qy = np.concatenate([np.roll(r[:, 1], -1) for r in usable])
    if not all(np.isfinite(v).all() for v in (x, y, px, py)):
        return _points_inside_loop(rings, x, y)
    use = py != qy
    px, py, qx, qy = px[use], py[use], qx[use], qy[use]
    lo, hi = np.minimum(py, qy), np.maximum(py, qy)
    order = np.argsort(y, kind="stable")
    ys = y[order]
    # The points with lo <= y < hi, as positions in the sorted order.
    first = np.searchsorted(ys, lo, side="left")
    count = np.searchsorted(ys, hi, side="left") - first
    hits = np.zeros(x.size, dtype=np.int64)
    ends = np.cumsum(count)
    a = 0
    while a < count.size:
        # About four million pairs a pass.
        done = int(ends[a - 1]) if a else 0
        b = max(int(np.searchsorted(ends, done + (1 << 22), side="right")), a + 1)
        n = count[a:b]
        edge = np.repeat(np.arange(a, b, dtype=np.int64), n)
        if edge.size:
            pos = first[edge] + (np.arange(edge.size) - (np.cumsum(n) - n)[edge - a])
            p = order[pos]
            xc = px[edge] + (y[p] - py[edge]) * (qx[edge] - px[edge]) / (qy[edge] - py[edge])
            hits += np.bincount(p[x[p] < xc], minlength=x.size)
        a = b
    out: NDArray[np.bool_] = (hits & 1).astype(bool)
    return out


def distance_to_rings(rings: Sequence[F64], x: F64, y: F64) -> F64:
    """Distance from each point to the nearest ring edge.

    Many points against many edges go by tiles of nearby points
    (``_distance_by_tiles``), which measure only the edges that can be nearest; the
    distances are the same, bit for bit, as measuring every edge
    (``_distance_every_edge``)."""
    edges = sum(len(r) for r in rings)
    if edges * np.size(x) >= _TILE_WORK:
        got = _distance_by_tiles(rings, x, y)
        if got is not None:
            return got
    return _distance_every_edge(rings, x, y)


_TILE_WORK = 200_000
"""Points times edges from which the tiled distance pays (below it the plain loop is as
quick)."""
_TILE_POINTS = 64
"""About this many points to a tile."""


def _distance_by_tiles(rings: Sequence[F64], x: F64, y: F64) -> F64 | None:
    """``distance_to_rings`` by tiles of points (None: input it does not take, such as
    non-float64 or non-finite coordinates).

    Exact: for a tile (the box of its points) every edge has an upper bound on any of
    the tile's distances to it (its farther end's farthest box corner) and a lower bound
    (its box's distance to the tile's box). An edge whose lower bound exceeds the least
    upper bound by more than ``margin`` is further from every point of the tile than
    some other edge, by far more than the rounding of the measured distances (about
    1e-16 of the coordinates), so it is never the nearest and is not measured. The rest
    are measured with the very expressions of ``_distance_every_edge`` and the least
    taken; a minimum does not depend on order."""
    if not (isinstance(x, np.ndarray) and isinstance(y, np.ndarray)):
        return None
    if x.dtype != np.float64 or y.dtype != np.float64 or x.shape != y.shape:
        return None
    if not all(isinstance(r, np.ndarray) and r.dtype == np.float64 and r.ndim == 2 for r in rings):
        return None
    usable = [r for r in rings if len(r)]
    if not usable:
        return None
    ax = np.concatenate([r[:, 0] for r in usable])
    ay = np.concatenate([r[:, 1] for r in usable])
    bx = np.concatenate([np.roll(r[:, 0], -1) for r in usable])
    by = np.concatenate([np.roll(r[:, 1], -1) for r in usable])
    xf, yf = x.reshape(-1), y.reshape(-1)
    n = xf.size
    if n == 0:
        return None
    allv = np.concatenate([xf, yf, ax, ay])
    if not np.isfinite(allv).all():
        return None
    margin = 1e-6 * (1.0 + float(np.abs(allv).max()))
    ex0, ex1 = np.minimum(ax, bx), np.maximum(ax, bx)
    ey0, ey1 = np.minimum(ay, by), np.maximum(ay, by)
    # Per-edge terms as the plain loop computes them (one edge at a time, same values).
    dx, dy = bx - ax, by - ay
    dd = dx * dx + dy * dy
    flat = dd <= 0
    x0, y0 = float(xf.min()), float(yf.min())
    w = max(float(xf.max()) - x0, 1e-9)
    h = max(float(yf.max()) - y0, 1e-9)
    side = max(math.sqrt(w * h * _TILE_POINTS / n), 1e-3)
    ntx = int(w // side) + 1
    tx = np.minimum(((xf - x0) / side).astype(np.int64), ntx - 1)
    ty = ((yf - y0) / side).astype(np.int64)
    order = np.argsort(ty * ntx + tx, kind="stable")
    skey = (ty * ntx + tx)[order]
    cut = np.flatnonzero(np.diff(skey)) + 1
    best = np.empty(n)
    for s, e in zip(
        np.concatenate([[0], cut]).tolist(), np.concatenate([cut, [n]]).tolist(), strict=True
    ):
        idx = order[s:e]
        px, py = xf[idx], yf[idx]
        bx0, bx1 = float(px.min()), float(px.max())
        by0, by1 = float(py.min()), float(py.max())
        far_a = np.hypot(
            np.maximum(np.abs(bx0 - ax), np.abs(bx1 - ax)),
            np.maximum(np.abs(by0 - ay), np.abs(by1 - ay)),
        )
        far_b = np.hypot(
            np.maximum(np.abs(bx0 - bx), np.abs(bx1 - bx)),
            np.maximum(np.abs(by0 - by), np.abs(by1 - by)),
        )
        tau = float(np.maximum(far_a, far_b).min())
        gx = np.maximum(np.maximum(ex0 - bx1, bx0 - ex1), 0.0)
        gy = np.maximum(np.maximum(ey0 - by1, by0 - ey1), 0.0)
        k = np.flatnonzero(np.hypot(gx, gy) <= tau + margin)
        if k.size == 0:
            k = np.arange(ax.size)
        kax, kay, kdx, kdy, kdd = ax[k], ay[k], dx[k], dy[k], dd[k]
        X, Y = px[:, None], py[:, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.clip(((X - kax) * kdx + (Y - kay) * kdy) / kdd, 0.0, 1.0)
            d = np.hypot(X - (kax + t * kdx), Y - (kay + t * kdy))
        kflat = flat[k]
        if kflat.any():
            d[:, kflat] = np.hypot(X - kax[kflat], Y - kay[kflat])
        best[idx] = d.min(axis=1)
    return best.reshape(x.shape)


def _distance_every_edge(rings: Sequence[F64], x: F64, y: F64) -> F64:
    """``distance_to_rings`` edge by edge over every point (the reference rule)."""
    best = np.full(np.shape(x), np.inf)
    for ring in rings:
        ax, ay = ring[:, 0], ring[:, 1]
        bx, by = np.roll(ax, -1), np.roll(ay, -1)
        for i in range(len(ax)):
            dx, dy = bx[i] - ax[i], by[i] - ay[i]
            dd = dx * dx + dy * dy
            if dd <= 0:
                d = np.hypot(x - ax[i], y - ay[i])
            else:
                t = np.clip(((x - ax[i]) * dx + (y - ay[i]) * dy) / dd, 0.0, 1.0)
                d = np.hypot(x - (ax[i] + t * dx), y - (ay[i] + t * dy))
            np.minimum(best, d, out=best)
    return best
