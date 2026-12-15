"""Where the lived-in kit may stand: a small keep-out interface and the layers it is
built from (docs/spikes/33-lived-in-kit.md).

A ``KeepLayer`` answers one question for many points: is the point inside the layer
grown by a margin? ``KitSpace`` holds the layers the kit keeps out of, each with the
reason it reports:

- ``carriageway``: every vehicle edge of the road graph (driveways and service roads
  included), at its drawn half width (bridges wider, as the props stage does);
- ``walk``: the walking line of every walk on the ground (footways, paths, pads,
  ``Streetscape.walk_lines``) and the pedestrian edges of the graph;
- ``sidewalk``: the kerbed sidewalks along the streets (``Streetscape.sidewalk_lines``,
  which ``walk_lines`` leaves out; a pole stood in the middle of one in game,
  docs/spikes/38);
- ``stair``: stairs, landings, door walks, forecourt pads and driveways, pumps, spray
  garage aprons, rail beds, airfield strips (the keep-out edges other stages hand to the
  props stage);
- ``building``: inside a footprint or within the margin of a wall;
- ``water``: the water bodies' cells, dilated;
- ``sight``: a disc round every junction, only for objects taller than the sight height;
- ``object``: placed objects (stock trees and furniture, stand trunks, parked vehicles,
  earlier kit objects), as discs.

Further layers (for example new keep-outs another stage adds later) plug in as any
object with a ``name`` and a ``hits`` method (``KeepLayer``), through ``extra``.

The generator tests an object by sample points over its turned footprint
(``footprint_points``), so a dumpster may stand 0.6 m off a wall although it is 2.2 m
long. ``measure`` re-tests placed objects with an independent brute-force geometry
check at zero margin (the build's offline measure: target zero overlaps).
"""

from __future__ import annotations

import functools
import math
import weakref
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import numpy as np
from numpy.typing import NDArray

from saearth.generate._propfeatures import points_inside
from saearth.generate._propspace import BuildingIndex, SegmentIndex, WaterMask
from saearth.generate.water import WaterBuild
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "REASONS",
    "DiscLayer",
    "KeepLayer",
    "KitMargins",
    "KitSpace",
    "LineLayer",
    "SurfaceLayer",
    "footprint_points",
    "junction_discs",
    "measure",
]

F64 = NDArray[np.float64]
BRIDGE_EXTRA_M = 4.0
"""As the props stage: a bridge deck is kept clear wider than its carriageway."""
REASONS = (
    "outside",
    "carriageway",
    "walk",
    "sidewalk",
    "stair",
    "building",
    "water",
    "sight",
    "object",
)


class KeepLayer(Protocol):
    name: str

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        """True where (x, y) is inside the layer grown by ``margin`` metres."""
        ...


class CellLayer:
    """Cells of the terrain grid kept clear (the creeks' and channels' beds and banks,
    ``water.WaterCover.bed_cells``): a point is in it when its cell, or a cell within
    ``margin`` of it, is."""

    def __init__(
        self, name: str, cells: NDArray[np.bool_], origin: tuple[float, float], spacing: float
    ) -> None:
        self.name = name
        self.cells = np.asarray(cells, dtype=bool)
        self.origin = origin
        self.spacing = spacing

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        rows, cols = self.cells.shape
        out = np.zeros(np.shape(x), dtype=bool)
        for dx, dy in ((0.0, 0.0), (margin, 0.0), (-margin, 0.0), (0.0, margin), (0.0, -margin)):
            c = np.floor((np.asarray(x) + dx - self.origin[0]) / self.spacing).astype(np.int64)
            r = np.floor((np.asarray(y) + dy - self.origin[1]) / self.spacing).astype(np.int64)
            ok = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
            out[ok] |= self.cells[r[ok], c[ok]]
        return out


class _Tops(Protocol):
    def top(self, x: F64, y: F64) -> F64: ...


class SurfaceLayer:
    """A drawn surface kept clear (the drawn road surface, which at a junction reaches
    further than the widths of its streets, docs/spikes/112). ``surface``: a sampler of
    its triangles (``roadride.SurfaceSampler``: the height at a point, not a number off
    it). A point is in the layer when it, or a point ``margin`` to either side of it, is
    on the surface."""

    def __init__(self, name: str, surface: _Tops) -> None:
        self.name = name
        self.surface = surface

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        xs = np.asarray(x, dtype=np.float64)
        ys = np.asarray(y, dtype=np.float64)
        out: NDArray[np.bool_] = np.isfinite(self.surface.top(xs, ys))
        if margin > 0.0:
            for dx, dy in ((margin, 0.0), (-margin, 0.0), (0.0, margin), (0.0, -margin)):
                out |= np.isfinite(self.surface.top(xs + dx, ys + dy))
        return out


class LineLayer:
    """Polylines with a half width each."""

    def __init__(self, name: str, lines: Iterable[tuple[F64, float]], reach: float = 30.0) -> None:
        self.name = name
        # Rows (ax, ay, bx, by, half, line) of every segment, line by line in order.
        # The points of every line of two or more points, joined; the segments are then
        # cut from them at once (the same values as line by line).
        parts: list[F64] = []
        halves: list[float] = []
        owners: list[float] = []
        for n, (pts, half) in enumerate(lines):
            p = np.asarray(pts, dtype=np.float64).reshape(-1, np.asarray(pts).shape[-1])[:, :2]
            if len(p) < 2:
                continue
            parts.append(p)
            halves.append(float(half))
            owners.append(float(n))
        if parts:
            allp = np.concatenate(parts)
            counts = np.array([len(p) - 1 for p in parts], dtype=np.int64)
            starts = np.cumsum([0] + [len(p) for p in parts[:-1]], dtype=np.int64)
            first = np.repeat(starts, counts) + (
                np.arange(int(counts.sum()), dtype=np.int64)
                - np.repeat(np.cumsum(counts) - counts, counts)
            )
            segs = np.column_stack(
                [
                    allp[first],
                    allp[first + 1],
                    np.repeat(np.array(halves, dtype=np.float64), counts),
                    np.repeat(np.array(owners, dtype=np.float64), counts),
                ]
            )
        else:
            segs = np.zeros((0, 6), dtype=np.float64)
        self.index = SegmentIndex(segs, reach=reach)
        self.segments = self.index.data

    def clearance(self, x: F64, y: F64) -> F64:
        out: F64 = self.index.clearance(x, y)
        return out

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        return self.index.hits(x, y, margin)


_DISC_CELLS: weakref.WeakKeyDictionary[DiscLayer, dict[tuple[int, int], tuple[int, Any]]] = (
    weakref.WeakKeyDictionary()
)
"""Per disc layer: its cells' discs as arrays (``DiscLayer._cell_arrays``), kept beside
the layer so a stored stage state stays as it was."""


class DiscLayer:
    """Discs (x, y, radius); grows as objects are added."""

    CELL = 20.0

    def __init__(self, name: str, discs: Iterable[tuple[float, float, float]] = ()) -> None:
        self.name = name
        self.cells: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        self.max_r = 0.0
        self.count = 0
        for d in discs:
            self.add(*d)

    def add(self, x: float, y: float, r: float) -> None:
        key = (math.floor(x / self.CELL), math.floor(y / self.CELL))
        self.cells.setdefault(key, []).append((float(x), float(y), float(r)))
        self.max_r = max(self.max_r, float(r))
        self.count += 1

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        """Per point: some disc of the cells within ``k`` of the point's cell has
        ``hypot(px - x, py - y) < r + margin``. The points are taken by cell; a cell's
        points against the discs of its neighbour cells, where the pairs whose larger leg
        already exceeds ``r + margin`` (with a rounding margin: hypot is at least either
        leg) are passed over and the rest are measured with ``math.hypot`` as before.
        Same answer as ``_hits_loop``."""
        x = np.atleast_1d(np.asarray(x, dtype=np.float64))
        y = np.atleast_1d(np.asarray(y, dtype=np.float64))
        out = np.zeros(x.shape, dtype=bool)
        reach = self.max_r + margin
        k = max(1, math.ceil(reach / self.CELL))
        if x.size == 0:
            return out
        if not self.cells or x.ndim != 1 or x.shape != y.shape:
            return self._hits_loop(x, y, margin)
        # The cell of each point as the loop takes it (math.floor raises on NaN as there).
        pcx = [math.floor(v / self.CELL) for v in x.tolist()]
        pcy = [math.floor(v / self.CELL) for v in y.tolist()]
        if (2 * k + 1) ** 2 > 1024:
            return self._hits_loop(x, y, margin)
        groups: dict[tuple[int, int], list[int]] = {}
        for i, key in enumerate(zip(pcx, pcy, strict=True)):
            groups.setdefault(key, []).append(i)
        xl, yl = x.tolist(), y.tolist()
        for (cx, cy), members in groups.items():
            # The discs of the cells within k of the group's cell, as the loop visits.
            blocks = [
                b
                for b in (
                    self._cell_arrays((cx + dc, cy + dr))
                    for dc in range(-k, k + 1)
                    for dr in range(-k, k + 1)
                )
                if b is not None
            ]
            if not blocks:
                continue
            dxs = np.concatenate([b[0] for b in blocks])
            dys = np.concatenate([b[1] for b in blocks])
            drs = np.concatenate([b[2] for b in blocks])
            lim = drs + margin
            bound = np.where(lim > 0, lim * (1.0 + 1e-9), lim)
            sel = np.array(members, dtype=np.int64)
            ax = np.abs(x[sel][:, None] - dxs[None, :])
            ay = np.abs(y[sel][:, None] - dys[None, :])
            rows, cols = np.nonzero(~(np.maximum(ax, ay) > bound[None, :]))
            dxl, dyl, drl = dxs.tolist(), dys.tolist(), drs.tolist()
            for r, j in zip(rows.tolist(), cols.tolist(), strict=True):
                i = members[r]
                if out[i]:
                    continue
                if math.hypot(xl[i] - dxl[j], yl[i] - dyl[j]) < drl[j] + margin:
                    out[i] = True
        return out

    def _cell_arrays(self, key: tuple[int, int]) -> tuple[F64, F64, F64] | None:
        """A cell's discs as arrays (x, y, r), kept beside the layer and made again when
        discs were added to the cell."""
        discs = self.cells.get(key)
        if not discs:
            return None
        cache = _DISC_CELLS.setdefault(self, {})
        got = cache.get(key)
        if got is None or got[0] != len(discs):
            arr = np.array(discs, dtype=np.float64).reshape(-1, 3)
            got = (len(discs), (arr[:, 0], arr[:, 1], arr[:, 2]))
            cache[key] = got
        return got[1]

    def _hits_loop(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        """``hits`` point by point and disc by disc (the reference)."""
        x = np.atleast_1d(np.asarray(x, dtype=np.float64))
        y = np.atleast_1d(np.asarray(y, dtype=np.float64))
        out = np.zeros(x.shape, dtype=bool)
        reach = self.max_r + margin
        k = max(1, math.ceil(reach / self.CELL))
        for i in range(x.size):
            cx, cy = math.floor(x[i] / self.CELL), math.floor(y[i] / self.CELL)
            hit = False
            for dc in range(-k, k + 1):
                for dr in range(-k, k + 1):
                    for dx, dy, dr_ in self.cells.get((cx + dc, cy + dr), ()):
                        if math.hypot(x[i] - dx, y[i] - dy) < dr_ + margin:
                            hit = True
                            break
                    if hit:
                        break
                if hit:
                    break
            out[i] = hit
        return out


@dataclass(frozen=True)
class KitMargins:
    road: float = 0.4
    walk: float = 0.3
    stair: float = 0.5
    building: float = 0.5
    water: float = 2.0
    object: float = 0.4
    sight: float = 10.0
    sight_height: float = 0.8


def junction_discs(graph: RoadGraph | None, sight: float) -> list[tuple[float, float, float]]:
    """(x, y, radius) at every node where three or more vehicle edges meet: the widest
    incident half width plus ``sight``."""
    if graph is None:
        return []
    count: dict[str, int] = {}
    half: dict[str, float] = {}
    where: dict[str, tuple[float, float]] = {}
    for e in sorted(graph.edges, key=lambda q: q.id):
        if not e.for_vehicles or e.tunnel:
            continue
        for node, pt in ((e.start, e.points[0]), (e.end, e.points[-1])):
            count[node] = count.get(node, 0) + 1
            half[node] = max(half.get(node, 0.0), e.width_m / 2)
            where[node] = (float(pt[0]), float(pt[1]))
    return [(where[n][0], where[n][1], half[n] + sight) for n in sorted(count) if count[n] >= 3]


def footprint_points(
    x: float, y: float, heading: float, box: tuple[float, float, float, float], step: float = 1.0
) -> F64:
    """Sample points over a model's plan box (x0, y0, x1, y1, model space) turned by
    ``heading`` degrees and moved to (x, y): corners, edge points every ``step`` metres
    and the centre line, (n, 2)."""
    nums = (*box, step)
    if all(type(v) is float for v in nums):
        # Made once per box, keyed by the exact bits (0.0 and -0.0 are two keys).
        p = _box_pattern(tuple(v.hex() for v in nums))
    else:  # other number types keep their own arithmetic
        p = _make_box_pattern(*nums)
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    out = np.column_stack([x + p[:, 0] * c - p[:, 1] * s, y + p[:, 0] * s + p[:, 1] * c])
    return out


@functools.lru_cache(maxsize=4096)
def _box_pattern(key: tuple[str, ...]) -> F64:
    """The unturned sample points of a plan box (``footprint_points``; ``key``: x0, y0,
    x1, y1 and the step as ``float.hex``), made once per box: a model's box is the same
    for every item of it. Read only."""
    p = _make_box_pattern(*(float.fromhex(v) for v in key))
    p.flags.writeable = False
    return p


def _make_box_pattern(x0: Any, y0: Any, x1: Any, y1: Any, step: Any) -> F64:
    nx = max(1, math.ceil((x1 - x0) / step))
    ny = max(1, math.ceil((y1 - y0) / step))
    us = np.linspace(x0, x1, nx + 1)
    vs = np.linspace(y0, y1, ny + 1)
    pts = [(u, v) for u in us for v in (y0, y1)] + [(u, v) for v in vs for u in (x0, x1)]
    pts += [(u, (y0 + y1) / 2) for u in us] + [((x0 + x1) / 2, v) for v in vs]
    p: F64 = np.unique(np.round(np.array(pts, dtype=np.float64), 4), axis=0)
    return p


@dataclass
class KitSpace:
    extent: tuple[float, float]
    margins: KitMargins
    carriageway: LineLayer
    walk: LineLayer
    stair: LineLayer
    buildings: BuildingIndex
    water: WaterMask
    sight: DiscLayer
    objects: DiscLayer
    extra: tuple[KeepLayer, ...] = ()
    rejected: dict[str, int] = field(default_factory=dict)
    sidewalk: LineLayer | None = None
    """The kerbed sidewalks (kept free like walks, with the walk margin)."""

    @classmethod
    def build(
        cls,
        *,
        graph: RoadGraph | None,
        buildings: Sequence[Building],
        water: WaterBuild | None,
        extent: tuple[float, float],
        margins: KitMargins = KitMargins(),
        keep_edges: Sequence[RoadEdge] = (),
        walk_lines: Sequence[tuple[F64, float]] = (),
        objects: Iterable[tuple[float, float, float]] = (),
        extra: Sequence[KeepLayer] = (),
        sidewalk_lines: Sequence[tuple[F64, float]] = (),
    ) -> KitSpace:
        roads: list[tuple[F64, float]] = []
        walks: list[tuple[F64, float]] = list(walk_lines)
        for e in sorted(graph.edges, key=lambda q: q.id) if graph is not None else ():
            if e.tunnel:
                continue
            pts = np.asarray(e.points, dtype=np.float64)
            if e.for_vehicles:
                roads.append((pts, e.width_m / 2 + (BRIDGE_EXTRA_M if e.bridge else 0.0)))
            elif e.mode == "pedestrian":
                walks.append((pts, e.width_m / 2))
        stairs = [
            (np.asarray(e.points, dtype=np.float64), e.width_m / 2)
            for e in sorted(keep_edges, key=lambda q: q.id)
            if len(e.points) >= 2
        ]
        rings = [b.rings for b in sorted(buildings, key=lambda b: b.id)]
        return cls(
            extent,
            margins,
            LineLayer("carriageway", roads),
            LineLayer("walk", walks),
            LineLayer("stair", stairs),
            BuildingIndex(rings),
            WaterMask(water, margins.water),
            DiscLayer("sight", junction_discs(graph, margins.sight)),
            DiscLayer("object", objects),
            tuple(extra),
            sidewalk=LineLayer("sidewalk", sidewalk_lines) if sidewalk_lines else None,
        )

    def check(self, pts: F64, tall: bool) -> str | None:
        """The first keep-out the sample points hit, or None when all are free."""
        x, y = pts[:, 0], pts[:, 1]
        lo, hi = self.extent
        m = self.margins
        if bool(((x < lo + 1) | (x > hi - 1) | (y < lo + 1) | (y > hi - 1)).any()):
            return "outside"
        if bool(self.carriageway.hits(x, y, m.road).any()):
            return "carriageway"
        if bool(self.walk.hits(x, y, m.walk).any()):
            return "walk"
        if self.sidewalk is not None and bool(self.sidewalk.hits(x, y, m.walk).any()):
            return "sidewalk"
        if bool(self.stair.hits(x, y, m.stair).any()):
            return "stair"
        if bool(self.buildings.blocked(x, y, m.building).any()):
            return "building"
        if bool(self.water.wet(x, y).any()):
            return "water"
        if tall and bool(self.sight.hits(x, y, 0.0).any()):
            return "sight"
        for layer in self.extra:
            if bool(layer.hits(x, y, 0.0).any()):
                return layer.name
        if bool(self.objects.hits(x, y, m.object).any()):
            return "object"
        return None

    def count(self, reason: str, n: int = 1) -> None:
        self.rejected[reason] = self.rejected.get(reason, 0) + n


# --------------------------------------------------------------------------------------
# The offline measure: an independent brute-force test at zero margin
# --------------------------------------------------------------------------------------


def _seg_clear(pts: F64, segs: F64) -> F64:
    """Per point: distance beyond the nearest segment edge (brute force over ``segs``,
    rows ax, ay, bx, by, half)."""
    if segs.shape[0] == 0 or pts.shape[0] == 0:
        return np.full(pts.shape[0], np.inf)
    out = np.full(pts.shape[0], np.inf)
    for start in range(0, segs.shape[0], 4096):
        s = segs[start : start + 4096]
        ax, ay, bx, by, half = (s[:, k][None, :] for k in range(5))
        px, py = pts[:, 0][:, None], pts[:, 1][:, None]
        dx, dy = bx - ax, by - ay
        dd = np.maximum(dx * dx + dy * dy, 1e-12)
        t = np.clip(((px - ax) * dx + (py - ay) * dy) / dd, 0.0, 1.0)
        d = np.hypot(px - (ax + t * dx), py - (ay + t * dy)) - half
        out = np.minimum(out, d.min(axis=1))
    return out


class SegmentGrid:
    """Segment rows (ax, ay, bx, by, half, ...) on a uniform grid by their boxes grown by
    the half width: ``near`` keeps the rows ``_near`` keeps, in the same order, testing
    only the rows registered in the cells the query box covers (a row whose box meets
    the query box shares a cell with it: floor is monotone) and the rows too long to
    register."""

    CELL = 32.0
    LONG_CELLS = 64
    """A row covering more cells than this is tested on every query instead."""

    def __init__(self, segs: F64) -> None:
        self.segs = segs
        self.lo_x = np.minimum(segs[:, 0], segs[:, 2]) - segs[:, 4]
        self.hi_x = np.maximum(segs[:, 0], segs[:, 2]) + segs[:, 4]
        self.lo_y = np.minimum(segs[:, 1], segs[:, 3]) - segs[:, 4]
        self.hi_y = np.maximum(segs[:, 1], segs[:, 3]) + segs[:, 4]
        bounds = (self.lo_x, self.hi_x, self.lo_y, self.hi_y)
        self.indexed = bool(segs.shape[0]) and all(
            bool(np.isfinite(v).all()) and bool((np.abs(v) < 1e12).all()) for v in bounds
        )
        self.long = np.zeros(0, dtype=np.int64)
        self.keys = np.zeros(0, dtype=np.int64)
        self.ids = np.zeros(0, dtype=np.int64)
        self.y0 = 0
        self.span = 1
        if not self.indexed:
            return
        cx0, cx1, cy0, cy1 = (np.floor(v / self.CELL).astype(np.int64) for v in bounds)
        nx, ny = cx1 - cx0 + 1, cy1 - cy0 + 1
        long_ = nx * ny > self.LONG_CELLS
        self.long = np.flatnonzero(long_)
        short = np.flatnonzero(~long_)
        per = (nx * ny)[short]
        owner = np.repeat(np.arange(short.size, dtype=np.int64), per)
        k = np.arange(owner.size, dtype=np.int64) - (np.cumsum(per) - per)[owner]
        seg = short[owner]
        gx = cx0[seg] + k % nx[seg]
        gy = cy0[seg] + k // nx[seg]
        if gy.size:
            self.y0 = int(gy.min()) - 1
            self.span = int(gy.max()) - self.y0 + 2
        key = gx * self.span + (gy - self.y0)
        order = np.lexsort((seg, key))
        self.keys = key[order]
        self.ids = seg[order]

    def near(self, pts: F64, reach: float) -> F64:
        """``_near(self.segs, pts, reach)``."""
        segs = self.segs
        if segs.shape[0] == 0:
            return segs
        x0, y0 = pts[:, 0].min() - reach, pts[:, 1].min() - reach
        x1, y1 = pts[:, 0].max() + reach, pts[:, 1].max() + reach
        box = (x0, y0, x1, y1)
        if not self.indexed or not all(math.isfinite(v) and abs(v) < 1e12 for v in box):
            return _near(segs, pts, reach)
        c = self.CELL
        qx0, qx1 = math.floor(x0 / c), math.floor(x1 / c)
        qy0, qy1 = math.floor(y0 / c), math.floor(y1 / c)
        if (qx1 - qx0 + 1) * (qy1 - qy0 + 1) > 4096:
            idx = np.arange(segs.shape[0])
        else:
            parts = [self.long]
            g0 = min(max(qy0 - self.y0, 0), self.span - 1)
            g1 = min(max(qy1 - self.y0, 0), self.span - 1)
            for gx in range(qx0, qx1 + 1):
                a = int(np.searchsorted(self.keys, gx * self.span + g0, side="left"))
                b = int(np.searchsorted(self.keys, gx * self.span + g1, side="right"))
                parts.append(self.ids[a:b])
            idx = np.unique(np.concatenate(parts))
        keep = (
            (self.hi_x[idx] >= x0)
            & (self.lo_x[idx] <= x1)
            & (self.hi_y[idx] >= y0)
            & (self.lo_y[idx] <= y1)
        )
        return segs[idx[keep]]


def _near(segs: F64, pts: F64, reach: float) -> F64:
    if segs.shape[0] == 0:
        return segs
    x0, y0 = pts[:, 0].min() - reach, pts[:, 1].min() - reach
    x1, y1 = pts[:, 0].max() + reach, pts[:, 1].max() + reach
    lo_x = np.minimum(segs[:, 0], segs[:, 2]) - segs[:, 4]
    hi_x = np.maximum(segs[:, 0], segs[:, 2]) + segs[:, 4]
    lo_y = np.minimum(segs[:, 1], segs[:, 3]) - segs[:, 4]
    hi_y = np.maximum(segs[:, 1], segs[:, 3]) + segs[:, 4]
    keep = (hi_x >= x0) & (lo_x <= x1) & (hi_y >= y0) & (lo_y <= y1)
    return segs[keep]


def measure(
    objects: Sequence[tuple[str, str, F64, bool]],
    space: KitSpace,
    buildings: Sequence[Building],
    water: WaterBuild | None = None,
) -> dict[str, dict[str, int]]:
    """Kit objects overlapping a keep-out at zero margin, by layer and kind: for each
    object (id, kind, footprint sample points, tall), its points against the raw layer
    geometry (segments by brute force, building rings by even-odd, the water cells, the
    junction discs for tall objects). Independent of the indexes the generator used."""
    out: dict[str, dict[str, int]] = {}
    seg = {
        "carriageway": SegmentGrid(space.carriageway.segments[:, :5]),
        "walk": SegmentGrid(space.walk.segments[:, :5]),
        "stair": SegmentGrid(space.stair.segments[:, :5]),
    }
    if space.sidewalk is not None:
        seg["sidewalk"] = SegmentGrid(space.sidewalk.segments[:, :5])
    rings_by = sorted(buildings, key=lambda b: b.id)
    boxes = np.array(
        [(*b.outer.min(axis=0), *b.outer.max(axis=0)) for b in rings_by],
        dtype=np.float64,
    ).reshape(-1, 4)
    wet = _raw_water(water)
    discs = np.array(
        [d for cell in space.sight.cells.values() for d in cell], dtype=np.float64
    ).reshape(-1, 3)
    for _oid, kind, pts, tall in objects:
        hit: list[str] = []
        for name, s in seg.items():
            near = s.near(pts, 1.0)
            if near.shape[0] and bool((_seg_clear(pts, near) < 0.0).any()):
                hit.append(name)
        x0, y0 = pts.min(axis=0)
        x1, y1 = pts.max(axis=0)
        sel = np.flatnonzero(
            (boxes[:, 2] >= x0) & (boxes[:, 0] <= x1) & (boxes[:, 3] >= y0) & (boxes[:, 1] <= y1)
        )
        for i in sel:
            if bool(points_inside(list(rings_by[i].rings), pts[:, 0], pts[:, 1]).any()):
                hit.append("building")
                break
        if wet is not None and bool(wet(pts).any()):
            hit.append("water")
        if tall and _sight_hit(pts, discs):
            hit.append("sight")
        for name in hit:
            row = out.setdefault(name, {})
            row[kind] = row.get(kind, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def _sight_hit(pts: F64, discs: F64) -> bool:
    """Whether a point lies inside a disc (x, y, r): ``hypot(px - x, py - y) < r`` for
    some pair. Discs whose centre is further than ``r`` plus a margin from the points'
    box in x or y cannot pass (hypot is at least either leg) and are not measured; the
    rest are measured as the pairwise test does."""
    if discs.shape[0] == 0 or pts.shape[0] == 0:
        return False
    px, py = pts[:, 0], pts[:, 1]
    x0, x1, y0, y1 = px.min(), px.max(), py.min(), py.max()
    scale = max(abs(float(x0)), abs(float(x1)), abs(float(y0)), abs(float(y1)))
    reach = discs[:, 2] + 1e-6 * (1.0 + scale + np.abs(discs[:, 2]))
    cand = discs[
        (discs[:, 0] >= x0 - reach)
        & (discs[:, 0] <= x1 + reach)
        & (discs[:, 1] >= y0 - reach)
        & (discs[:, 1] <= y1 + reach)
    ]
    if cand.shape[0] == 0:
        return False
    d = np.hypot(px[:, None] - cand[:, 0], py[:, None] - cand[:, 1])
    return bool((d < cand[:, 2]).any())


def _raw_water(water: WaterBuild | None):  # type: ignore[no-untyped-def]
    """A test for the water bodies' own cells, not dilated (None: no water)."""
    if water is None or not water.bodies:
        return None
    lat = water.lattice
    full = np.zeros((lat.n, lat.n), dtype=bool)
    for body in water.bodies:
        h, w = body.patch.mask.shape
        if h and w:
            full[body.patch.r0 : body.patch.r0 + h, body.patch.c0 : body.patch.c0 + w] |= (
                body.patch.mask
            )

    def wet(pts: F64) -> NDArray[np.bool_]:
        c = np.floor((pts[:, 0] - lat.lo) / lat.m).astype(np.int64)
        r = np.floor((pts[:, 1] - lat.lo) / lat.m).astype(np.int64)
        ok = (c >= 0) & (c < lat.n) & (r >= 0) & (r < lat.n)
        out = np.zeros(pts.shape[0], dtype=bool)
        out[ok] = full[r[ok], c[ok]]
        return out

    return wet


def summarise(rows: Mapping[str, Mapping[str, int]]) -> str:
    if not rows:
        return "0 overlaps"
    return "; ".join(
        f"{k}: " + ", ".join(f"{n} {c}" for n, c in v.items()) for k, v in rows.items()
    )
