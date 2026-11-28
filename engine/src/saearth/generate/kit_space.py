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

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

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


class LineLayer:
    """Polylines with a half width each."""

    def __init__(self, name: str, lines: Iterable[tuple[F64, float]], reach: float = 30.0) -> None:
        self.name = name
        segs: list[tuple[float, float, float, float, float, int]] = []
        for n, (pts, half) in enumerate(lines):
            p = np.asarray(pts, dtype=np.float64).reshape(-1, np.asarray(pts).shape[-1])[:, :2]
            for (ax, ay), (bx, by) in itertools.pairwise(p):
                segs.append((float(ax), float(ay), float(bx), float(by), float(half), n))
        self.index = SegmentIndex(segs, reach=reach)
        self.segments = self.index.data

    def clearance(self, x: F64, y: F64) -> F64:
        out: F64 = self.index.clearance(x, y)
        return out

    def hits(self, x: F64, y: F64, margin: float) -> NDArray[np.bool_]:
        out: NDArray[np.bool_] = self.index.clearance(x, y) < margin
        return out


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
    x0, y0, x1, y1 = box
    nx = max(1, math.ceil((x1 - x0) / step))
    ny = max(1, math.ceil((y1 - y0) / step))
    us = np.linspace(x0, x1, nx + 1)
    vs = np.linspace(y0, y1, ny + 1)
    pts = [(u, v) for u in us for v in (y0, y1)] + [(u, v) for v in vs for u in (x0, x1)]
    pts += [(u, (y0 + y1) / 2) for u in us] + [((x0 + x1) / 2, v) for v in vs]
    p = np.unique(np.round(np.array(pts, dtype=np.float64), 4), axis=0)
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    out = np.column_stack([x + p[:, 0] * c - p[:, 1] * s, y + p[:, 0] * s + p[:, 1] * c])
    return out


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
        "carriageway": space.carriageway.segments[:, :5],
        "walk": space.walk.segments[:, :5],
        "stair": space.stair.segments[:, :5],
    }
    if space.sidewalk is not None:
        seg["sidewalk"] = space.sidewalk.segments[:, :5]
    rings_by = sorted(buildings, key=lambda b: b.id)
    boxes = np.array(
        [(*b.outer.min(axis=0), *b.outer.max(axis=0)) for b in rings_by],
        dtype=np.float64,
    ).reshape(-1, 4)
    wet = _raw_water(water)
    for _oid, kind, pts, tall in objects:
        hit: list[str] = []
        for name, s in seg.items():
            near = _near(s, pts, 1.0)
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
        if tall:
            for dx, dy, r in (d for cell in space.sight.cells.values() for d in cell):
                if bool((np.hypot(pts[:, 0] - dx, pts[:, 1] - dy) < r).any()):
                    hit.append("sight")
                    break
        for name in hit:
            row = out.setdefault(name, {})
            row[kind] = row.get(kind, 0) + 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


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
