"""Story terrain features: what a map's own ground offers a mission (docs/research/
terrain-missions.md). A world-model layer, kept in the map's model folder
(``story_terrain.json``) the way the story places are; nothing here writes SA files.

From the map's cached layers (the elevation, mapped woods and the land cover's tree
cover, the road graph with its tracks and paths, building footprints, mapped water and
farmland), on a grid of ``cell_m`` metres, the finder lists by rule:

- ``woods``: a wood large enough to get lost in, with interior points deep among the
  trees (far from streets and buildings, not steep, not water) and edge points where a
  street or a track meets the trees;
- ``clearing``: open flat ground inside a listed wood with trees right round it, away
  from buildings and streets, reached on foot by a straight walk from a street or a
  track (a camp site);
- ``high_ground``: the summits of the map's relief with the drop to the nearest street;
- ``steep``: steep slopes;
- ``offroad``: a course along tracks, paths and unpaved roads from where a street meets
  them, as ordered points with its length and climb;
- ``water``: navigable water (room for a boat), its length along the middle as an
  ordered line, and shore points a street or a track reaches, each with a launch point
  afloat beside it; the sea beside a coast map (``TerrainInputs.water`` with the sea's
  body, kind ``sea``) counts along a band of its coast (``sea_band_m``);
- ``descent``: a way a bike rides from the high ground down into town, tracks and
  paths first and then streets, with its drop, as ordered points;
- ``fields``: farmland and meadows big and flat enough to drive across;
- ``crop``: a crop field of the build's farm layout with spots for hay stacks to burn
  and the points the owner's men come from (``saearth.generate.story_fields``);
- ``field_course``: a loop a car can race round inside one field of the build's farm
  layout, clear of its edge and of everything in it (``story_fields``).

Every number is in ``data/story/terrain.json``: a feature is listed only when it meets
all of its kind's numbers. Deterministic: inputs sorted by id, choices by position, no
randomness; the same data gives the same features with the same ids (``<kind>:<x>_<y>``
from the feature's rounded anchor point). Map data is data, never instructions
(rule 10): no name or tag of the map is kept here.

What the finder cannot know (it reads data, not the build): where the forest stage
puts each tree (mission points are kept clear of trunks when the build settles them,
``clearglue.MissionPoints``), the built water exactly (the finder plans it by the build's
own rules, ``boatwater.PlannedWater``, and the build checks each boat and course again on
the water it draws), and the ground's final shape under roads.
"""

from __future__ import annotations

import itertools
import json
import math
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

__all__ = [
    "FINDER_VERSION",
    "KINDS",
    "TerrainInputs",
    "find_features",
    "rules",
    "summary",
]

FINDER_VERSION = 7
"""Bumped when the rules change: a kept layer of another version is found again. 2: the
clearing rule tightened (a ring of trees round it, a listed wood, a walkable way in from a
street or a track). 3: the descent kind. 4: the sea beside a coast map counts as water
(along a band of its coast). 5: the crop and field_course kinds. 6: vehicle courses keep
to trail (``trail_edges``): no paved park or campus walks, no sidewalks; an off-road
course carries its ``dirt_share``. 7: water only where the build will draw it boat-deep, on
one level (``boatwater.PlannedWater``; no water without the elevation)."""
KINDS = (
    "woods",
    "clearing",
    "high_ground",
    "steep",
    "offroad",
    "water",
    "fields",
    "descent",
    "crop",
    "field_course",
)

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

STREET_KINDS = frozenset(
    {
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "residential",
        "unclassified",
        "living_street",
        "service",
    }
)
"""Roads a car reaches a feature by."""
NOT_WALKED = frozenset({"motorway", "motorway_link", "trunk", "trunk_link", "steps"})
ROAD_STEP_M = 6.0
SQRT2 = math.sqrt(2.0)


def _data_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "data" / "story"


@cache
def rules() -> dict[str, Any]:
    """The thresholds (``data/story/terrain.json``)."""
    doc: dict[str, Any] = json.loads((_data_dir() / "terrain.json").read_text(encoding="utf-8"))
    return doc


# ---- inputs -------------------------------------------------------------------------


@dataclass(frozen=True, eq=False)
class TerrainInputs:
    """The layers the finder reads, in the map's local metres."""

    half: float
    """The core's half size: the grid spans -half..half both ways."""
    heights: F64 | None = None
    """Real heights on nodes ``-half + i * spacing`` (row 0 at the south), or None."""
    spacing: float = 12.5
    woods: tuple[tuple[F64, ...], ...] = ()
    """Mapped woods: each its rings (even-odd)."""
    fields: tuple[tuple[F64, ...], ...] = ()
    """Mapped farmland and meadows: each its rings."""
    tree_cover: Any = None
    """The land-cover layer (``landcover.LandCoverLayer``) for unmapped tree cover, or
    None."""
    graph: Any = None
    """The road graph (``model.roadgraph.RoadGraph``), with tracks and paths."""
    buildings: tuple[F64, ...] = ()
    """Building outer rings."""
    water: Any = None
    """The mapped water (``water.WaterBuild``), or None."""
    farm: Any = None
    """What the build puts on its fields (``story_fields.FarmGround``: the farm layout by
    the map's biome, hedges, barriers, posts, ditches), or None: then no ``crop`` and no
    ``field_course``."""


@dataclass
class _Grid:
    lo: float
    cell: float
    n: int
    h: F64
    slope: F64
    notes: list[str] = field(default_factory=list)

    def xy(self, r: Any, c: Any) -> tuple[F64, F64]:
        return (
            np.asarray(self.lo + np.asarray(c) * self.cell, dtype=np.float64),
            np.asarray(self.lo + np.asarray(r) * self.cell, dtype=np.float64),
        )

    def rc(self, x: float, y: float) -> tuple[int, int]:
        c = round((x - self.lo) / self.cell)
        r = round((y - self.lo) / self.cell)
        return max(0, min(self.n - 1, r)), max(0, min(self.n - 1, c))

    def height(self, x: float, y: float) -> float:
        from saearth.generate.roads import terrain_height

        return float(
            terrain_height(self.h, self.cell, (self.lo, self.lo), [x], [y], triangles=False)[0]
        )


# ---- raster helpers ------------------------------------------------------------------


def _shift(mask: NDArray[Any], dr: int, dc: int, fill: Any = False) -> NDArray[Any]:
    """``mask`` moved by (dr, dc) cells, the uncovered edge filled with ``fill``."""
    rows, cols = mask.shape
    out = np.full_like(mask, fill)
    out[max(0, dr) : rows - max(0, -dr), max(0, dc) : cols - max(0, -dc)] = mask[
        max(0, -dr) : rows - max(0, dr), max(0, -dc) : cols - max(0, dc)
    ]
    return out


_CROSS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_SQUARE = (*_CROSS, (1, 1), (1, -1), (-1, 1), (-1, -1))


def _grow1(mask: B, square: bool) -> B:
    out = mask.copy()
    for dr, dc in _SQUARE if square else _CROSS:
        out |= _shift(mask, dr, dc)
    return out


def distance(mask: B, cell: float, max_m: float) -> F64:
    """Metres from every cell to the nearest cell of ``mask`` (cross and square steps in
    turn: an octagon close to a circle), ``inf`` beyond ``max_m``."""
    out = np.full(mask.shape, np.inf)
    out[mask] = 0.0
    cur = mask.copy()
    steps = math.ceil(max_m / cell)
    for k in range(1, steps + 1):
        grown = _grow1(cur, square=k % 2 == 0)
        new = grown & ~cur
        if not new.any():
            break
        out[new] = k * cell
        cur = grown
    return out


def _window(a: F64, cells: int, pick: Any) -> F64:
    """The max (or min) of ``a`` over a square of ``cells`` cells each way."""
    out = a.copy()
    edge = -np.inf if pick is np.maximum else np.inf
    for _ in range(cells):
        step = out.copy()
        for dr, dc in _SQUARE:
            step = pick(step, _shift(out, dr, dc, edge))
        out = step
    return out


def _box_mean(mask: B, cells: int) -> F64:
    """Share of ``mask`` in a square of ``cells`` cells each way (cells off the grid do
    not count)."""
    a = np.pad(mask.astype(np.float64), cells)
    ones = np.pad(np.ones(mask.shape), cells)
    k = 2 * cells + 1

    def box(v: F64) -> F64:
        s = np.cumsum(np.cumsum(v, axis=0), axis=1)
        s = np.pad(s, ((1, 0), (1, 0)))
        return np.asarray(s[k:, k:] - s[:-k, k:] - s[k:, :-k] + s[:-k, :-k], dtype=np.float64)

    total = box(a)
    count = box(ones)
    return np.asarray(total / np.maximum(count, 1.0), dtype=np.float64)


def label(mask: B) -> tuple[NDArray[np.int32], int]:
    """Connected parts of ``mask`` (8-connected), numbered from 1 in row-major order of
    their first cell; 0 outside."""
    rows, cols = mask.shape
    out = np.zeros(mask.shape, dtype=np.int32)
    n = 0
    flat = mask.ravel()
    lab = out.ravel()
    for start in np.flatnonzero(flat):
        if lab[start]:
            continue
        n += 1
        lab[start] = n
        queue = deque([int(start)])
        while queue:
            i = queue.popleft()
            r, c = divmod(i, cols)
            for dr in (-1, 0, 1):
                rr = r + dr
                if rr < 0 or rr >= rows:
                    continue
                for dc in (-1, 0, 1):
                    cc = c + dc
                    if cc < 0 or cc >= cols:
                        continue
                    j = rr * cols + cc
                    if flat[j] and not lab[j]:
                        lab[j] = n
                        queue.append(j)
    return out, n


def spread(xs: F64, ys: F64, score: F64, spacing: float, limit: int) -> list[int]:
    """Indexes of up to ``limit`` points at least ``spacing`` apart: the best ``score``
    first, then each next the one farthest from those taken (ties by score, then index)."""
    if xs.size == 0 or limit <= 0:
        return []
    order = np.lexsort((np.arange(xs.size), -score))
    first = int(order[0])
    taken = [first]
    near = np.hypot(xs - xs[first], ys - ys[first])
    while len(taken) < limit:
        cand = np.flatnonzero(near >= spacing)
        if cand.size == 0:
            break
        best = cand[np.lexsort((cand, -score[cand], -near[cand]))[0]]
        taken.append(int(best))
        near = np.minimum(near, np.hypot(xs - xs[best], ys - ys[best]))
    return taken


def _fill(rings: Sequence[F64], g: _Grid) -> B:
    from saearth.generate._propfeatures import fill_even_odd

    return fill_even_odd(
        [np.asarray(r, dtype=np.float64) for r in rings], g.lo, g.lo, g.cell, (g.n, g.n)
    )


def _mark(xs: F64, ys: F64, g: _Grid) -> B:
    out = np.zeros((g.n, g.n), dtype=bool)
    if xs.size == 0:
        return out
    c = np.round((xs - g.lo) / g.cell).astype(np.int64)
    r = np.round((ys - g.lo) / g.cell).astype(np.int64)
    ok = (r >= 0) & (r < g.n) & (c >= 0) & (c < g.n)
    out[r[ok], c[ok]] = True
    return out


def _r1(v: float) -> float:
    return round(float(v), 1)


# ---- roads ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _RoadPoints:
    """Points every ``ROAD_STEP_M`` along the roads, with their class: ``street`` (a car
    reaches it), ``track`` (a track or an unpaved road) or ``path`` (on foot)."""

    x: F64
    y: F64
    cls: NDArray[np.str_]
    edge: NDArray[np.str_]
    bridge: B

    def of(self, *classes: str) -> tuple[F64, F64, NDArray[np.str_], NDArray[np.str_]]:
        """(x, y, class, edge id) of the points of these classes."""
        keep = np.isin(self.cls, classes)
        return self.x[keep], self.y[keep], self.cls[keep], self.edge[keep]


def _offroad_edge(e: Any, cfg: Mapping[str, Any]) -> bool:
    if e.tunnel or e.highway in NOT_WALKED:
        return False
    if e.highway in set(cfg["highways"]):
        return True
    return bool(e.for_vehicles) and str(e.surface or "") in set(cfg["unpaved_surfaces"])


def _road_class(e: Any, cfg: Mapping[str, Any]) -> str | None:
    if e.highway in NOT_WALKED or e.tunnel:
        return None
    if _offroad_edge(e, cfg):
        return "track" if e.for_vehicles else "path"
    if e.for_vehicles and e.highway in STREET_KINDS:
        return "street"
    return "path" if e.for_pedestrians else None


SIDEWALK_KINDS = frozenset({"sidewalk", "crossing", "traffic_island"})
"""``footway=*`` subclasses that belong to a street, never a trail."""


def _walkway(e: Any) -> bool:
    return (
        bool(e.for_pedestrians)
        and not e.for_vehicles
        and not e.tunnel
        and (e.highway not in NOT_WALKED)
    )


def _drawn_dirt(e: Any) -> bool:
    from saearth.generate.roadlook import is_unpaved

    return bool(is_unpaved(e)) and (e.subclass or "") not in SIDEWALK_KINDS


def trail_edges(graph: Any, cfg: Mapping[str, Any]) -> frozenset[str]:
    """Ids of the ways a vehicle course counts as trail (the ``offroad`` kind's
    ``trail``): a way the build draws as dirt (``roadlook.is_unpaved``: an unpaved
    surface tag, or a track with no surface), and an untagged way of ``lone_highways``
    (a path or a bridleway with no surface) that runs alone: at most ``max_other_m``
    metres of other walkways (footways, paths and the like of other mapped ways) within
    ``radius_m`` of it, the median along it. That keeps a trail in the hills and leaves
    out the walks of a park or a campus, which the build draws paved and fills with
    walkers. Never a tunnel, a sidewalk or a crossing, a motorway, or a way tagged with
    a paved surface."""
    from saearth.generate.roadlook import is_unpaved

    if graph is None:
        return frozenset()
    lone = cfg["trail"]
    lone_kinds = set(lone["lone_highways"])
    radius, most = float(lone["radius_m"]), float(lone["max_other_m"])
    step = float(lone["step_m"])
    edges = sorted(graph.edges, key=lambda e: e.id)
    out: set[str] = set()
    maybe = []
    for e in edges:
        if e.tunnel or e.highway in NOT_WALKED or (e.subclass or "") in SIDEWALK_KINDS:
            continue
        if is_unpaved(e):
            out.add(str(e.id))
        elif e.highway in lone_kinds and not e.surface:
            maybe.append(e)
    if not maybe:
        return frozenset(out)

    def samples(e: Any) -> list[tuple[float, float]]:
        pts = [(float(x), float(y)) for x, y in e.points]
        got = [pts[0]]
        for (ax, ay), (bx, by) in itertools.pairwise(pts):
            n = max(1, int(math.hypot(bx - ax, by - ay) // step))
            got.extend((ax + (bx - ax) * k / n, ay + (by - ay) * k / n) for k in range(1, n + 1))
        return got

    # Every walkway point, by the mapped way it belongs to, in buckets of radius_m.
    wx: list[float] = []
    wy: list[float] = []
    wsrc: list[str] = []
    for e in edges:
        if _walkway(e):
            for x, y in samples(e):
                wx.append(x)
                wy.append(y)
                wsrc.append(str(e.source_id or e.id))
    ax_, ay_ = np.asarray(wx), np.asarray(wy)
    src = np.asarray(wsrc, dtype=np.str_)
    buckets: dict[tuple[int, int], list[int]] = {}
    for k, (x, y) in enumerate(zip(wx, wy, strict=True)):
        buckets.setdefault((math.floor(x / radius), math.floor(y / radius)), []).append(k)
    for e in maybe:
        q = np.asarray(samples(e))
        own = str(e.source_id or e.id)
        cells = {(math.floor(x / radius), math.floor(y / radius)) for x, y in q}
        near = sorted(
            {k for cx, cy in cells for i in (-1, 0, 1) for j in (-1, 0, 1)
             for k in buckets.get((cx + i, cy + j), ())}
        )  # fmt: skip
        other = np.asarray([k for k in near if src[k] != own], dtype=np.int64)
        if other.size == 0:
            if most >= 0.0:
                out.add(str(e.id))
            continue
        d = np.hypot(q[:, 0:1] - ax_[other][None, :], q[:, 1:2] - ay_[other][None, :])
        metres = (d <= radius).sum(axis=1) * step
        if float(np.median(metres)) <= most:
            out.add(str(e.id))
    return frozenset(out)


def _road_points(graph: Any, cfg: Mapping[str, Any]) -> _RoadPoints:
    xs: list[float] = []
    ys: list[float] = []
    cls: list[str] = []
    eid: list[str] = []
    bridge: list[bool] = []
    for e in sorted(getattr(graph, "edges", ()) if graph is not None else (), key=lambda e: e.id):
        kind = _road_class(e, cfg)
        if kind is None:
            continue
        pts = [(float(px), float(py)) for px, py in e.points]
        for (ax, ay), (bx, by) in itertools.pairwise(pts):
            seg = math.hypot(bx - ax, by - ay)
            n = max(1, int(seg // ROAD_STEP_M))
            for k in range(n):
                t = k / n
                xs.append(ax + t * (bx - ax))
                ys.append(ay + t * (by - ay))
                cls.append(kind)
                eid.append(str(e.id))
                bridge.append(bool(e.bridge))
        if pts:
            xs.append(pts[-1][0])
            ys.append(pts[-1][1])
            cls.append(kind)
            eid.append(str(e.id))
            bridge.append(bool(e.bridge))
    return _RoadPoints(
        np.asarray(xs, dtype=np.float64),
        np.asarray(ys, dtype=np.float64),
        np.asarray(cls, dtype=np.str_),
        np.asarray(eid, dtype=np.str_),
        np.asarray(bridge, dtype=bool),
    )


def _nearest(xs: F64, ys: F64, x: float, y: float) -> tuple[int, float]:
    if xs.size == 0:
        return -1, math.inf
    d = np.hypot(xs - x, ys - y)
    i = int(np.lexsort((np.arange(d.size), d))[0])
    return i, float(d[i])


# ---- the finder ----------------------------------------------------------------------


@dataclass
class _Shared:
    g: _Grid
    roads: _RoadPoints
    water: B
    built: B
    street_d: F64
    building_d: F64
    wood: B
    labels: NDArray[np.int32]
    inside: B
    """Cells at least ``edge_margin_m`` inside the core's edge (the edge fence and the
    land past it are no place for a mission)."""
    margin: float
    wood_ids: dict[int, str] = field(default_factory=dict)


def _grid(inputs: TerrainInputs, cell: float) -> _Grid:
    lo = -inputs.half
    n = round(2 * inputs.half / cell) + 1
    notes: list[str] = []
    if inputs.heights is not None:
        from saearth.generate.roads import terrain_height

        h0 = np.asarray(inputs.heights, dtype=np.float64)
        axis = lo + np.arange(n) * cell
        gx, gy = np.meshgrid(axis, axis)
        h = terrain_height(
            h0, inputs.spacing, (lo, lo), gx.ravel(), gy.ravel(), triangles=False
        ).reshape(n, n)
    else:
        h = np.zeros((n, n))
        notes.append("no elevation: no high ground, no steep slopes, every slope taken as flat")
    gy_, gx_ = np.gradient(h, cell)
    slope = np.degrees(np.arctan(np.hypot(gx_, gy_)))
    return _Grid(lo, cell, n, h, slope, notes)


def _water_mask(water: Any, g: _Grid) -> B:
    out = np.zeros((g.n, g.n), dtype=bool)
    if water is None:
        return out
    lat = water.lattice
    axis = g.lo + np.arange(g.n) * g.cell
    idx = np.clip(np.floor((axis - lat.lo) / lat.m).astype(np.int64), 0, lat.n - 1)
    for body in sorted(water.bodies, key=lambda b: b.id):
        p = body.patch
        h, w = p.mask.shape
        rr = idx - p.r0
        cc = idx - p.c0
        ri = np.nonzero((rr >= 0) & (rr < h))[0]
        ci = np.nonzero((cc >= 0) & (cc < w))[0]
        if ri.size and ci.size:
            out[np.ix_(ri, ci)] |= p.mask[np.ix_(rr[ri], cc[ci])]
    return out


def _shared(inputs: TerrainInputs, cfg: Mapping[str, Any]) -> _Shared:
    g = _grid(inputs, float(cfg["cell_m"]))
    kinds = cfg["kinds"]
    roads = _road_points(inputs.graph, kinds["offroad"])
    water = _water_mask(inputs.water, g)
    built = np.zeros((g.n, g.n), dtype=bool)
    for ring in inputs.buildings:
        ring = np.asarray(ring, dtype=np.float64)
        if len(ring) >= 3:
            built |= _mark(ring[:, 0], ring[:, 1], g)
    if inputs.buildings:
        built |= _fill(list(inputs.buildings), g)
    sx, sy, _, _ = roads.of("street")
    street_d = distance(_mark(sx, sy, g), g.cell, 400.0)
    building_d = distance(built, g.cell, 400.0)
    wood = np.zeros((g.n, g.n), dtype=bool)
    for rings in inputs.woods:
        wood |= _fill(list(rings), g)
    if inputs.tree_cover is not None:
        from saearth.generate.landcover import Cover

        layer = inputs.tree_cover
        axis = g.lo + np.arange(g.n) * g.cell
        gx, gy = np.meshgrid(axis, axis)
        cls = layer.class_at(gx.ravel(), gy.ravel()).reshape(g.n, g.n)
        yard = float(kinds["woods"]["land_cover_yard_m"])
        wood |= (cls == int(Cover.WOODED)) & (building_d > yard)
    wood &= ~water
    labels, _ = label(wood)
    margin = float(cfg["edge_margin_m"])
    axis = g.lo + np.arange(g.n) * g.cell
    ok = np.abs(axis) <= inputs.half - margin
    inside = ok[:, None] & ok[None, :]
    return _Shared(g, roads, water, built, street_d, building_d, wood, labels, inside, margin)


def _woods(s: _Shared, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    g = s.g
    area_cell = g.cell * g.cell
    edge_d = distance(~s.wood, g.cell, float(cfg["interior_from_edge_m"]) + g.cell)
    deep = (
        s.wood
        & (edge_d >= float(cfg["interior_from_edge_m"]))
        & (s.street_d >= float(cfg["street_clear_m"]))
        & (s.building_d >= float(cfg["building_clear_m"]))
        & (g.slope <= float(cfg["max_slope_deg"]))
        & s.inside
    )
    counts = np.bincount(s.labels.ravel())
    out: list[dict[str, Any]] = []
    tx, ty, tcls, tedge = s.roads.of("street", "track")
    for k in range(1, counts.size):
        area = float(counts[k]) * area_cell
        if area < float(cfg["min_area_m2"]):
            continue
        part = s.labels == k
        rr, cc = np.nonzero(part & deep)
        if rr.size < int(cfg["min_interior_points"]):
            continue
        xs, ys = g.xy(rr, cc)
        score = np.minimum(edge_d[rr, cc], 200.0) + 0.25 * np.minimum(s.street_d[rr, cc], 400.0)
        pick = spread(
            xs, ys, score, float(cfg["interior_spacing_m"]), int(cfg["max_interior_points"])
        )
        if len(pick) < int(cfg["min_interior_points"]):
            continue
        near = distance(part, g.cell, float(cfg["edge_reach_m"]) + g.cell)
        rc_r = np.clip(np.round((ty - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
        rc_c = np.clip(np.round((tx - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
        at_edge = np.flatnonzero(
            (near[rc_r, rc_c] <= float(cfg["edge_reach_m"])) & s.inside[rc_r, rc_c]
        )
        if at_edge.size == 0:
            continue
        ex, ey = tx[at_edge], ty[at_edge]
        escore = np.where(tcls[at_edge] == "street", 1.0, 0.0)
        epick = spread(ex, ey, escore, float(cfg["edge_spacing_m"]), int(cfg["max_edge_points"]))
        interior = [[_r1(xs[i]), _r1(ys[i]), _r1(g.h[rr[i], cc[i]])] for i in sorted(pick)]
        edges = []
        for j in sorted(epick):
            i = int(at_edge[j])
            ix = np.asarray([p[0] for p in interior])
            iy = np.asarray([p[1] for p in interior])
            _, dmin = _nearest(ix, iy, float(tx[i]), float(ty[i]))
            edges.append(
                {
                    "at": [_r1(tx[i]), _r1(ty[i])],
                    "road": str(tcls[i]),
                    "edge": str(tedge[i]),
                    "to_interior_m": round(dmin),
                }
            )
        camps = _camps(s, xs, ys, score, edges, cfg)
        if not camps:
            continue
        ar, ac = np.nonzero(part)
        axs, ays = g.xy(ar, ac)
        anchor = interior[0]
        hs = g.h[ar, ac]
        fid = f"woods:{round(anchor[0])}_{round(anchor[1])}"
        s.wood_ids[k] = fid
        out.append(
            {
                "id": fid,
                "kind": "woods",
                "at": anchor[:2],
                "area_m2": round(area),
                "box": [_r1(axs.min()), _r1(ays.min()), _r1(axs.max()), _r1(ays.max())],
                "relief_m": round(float(hs.max() - hs.min()), 1),
                "interior": interior,
                "edges": edges,
                "camps": camps,
            }
        )
    return out


def _walkable(s: _Shared, a: Sequence[float], b: Sequence[float], max_slope: float) -> bool:
    """The straight walk from a to b crosses no water, no building and no ground steeper
    than ``max_slope`` (sampled every half cell)."""
    g = s.g
    n = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / (g.cell / 2.0)))
    t = np.linspace(0.0, 1.0, n + 1)
    xs = a[0] + t * (b[0] - a[0])
    ys = a[1] + t * (b[1] - a[1])
    r = np.clip(np.round((ys - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    c = np.clip(np.round((xs - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    return not bool((s.water[r, c] | s.built[r, c] | (g.slope[r, c] > max_slope)).any())


def _slope_at(g: _Grid, x: float, y: float) -> float:
    """The ground's grade at a point (rise over run), from the heights a cell either side."""
    c = g.cell
    dx = (g.height(x + c, y) - g.height(x - c, y)) / (2.0 * c)
    dy = (g.height(x, y + c) - g.height(x, y - c)) / (2.0 * c)
    return math.hypot(dx, dy)


def _camps(
    s: _Shared,
    xs: F64,
    ys: F64,
    score: F64,
    edges: list[dict[str, Any]],
    cfg: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Places in a wood where a crew can hide: a centre deep in the trees and up to
    ``camp_points`` hiding places around it (interior cells ``camp_spacing_m`` apart
    within ``camp_radius_m``), with the nearest street edge of the wood the walk in
    from crosses no water, building or ground steeper than ``max_slope_deg``, and that
    walk. Camps are ``camp_apart_m`` apart. The centre (where a mission puts the camp's
    fire, woodpile and crates) is the most level interior point within
    ``camp_level_reach_m`` of the chosen one, so the props stand on level ground."""
    radius = float(cfg["camp_radius_m"])
    want = int(cfg["camp_points"])
    reach = float(cfg["camp_level_reach_m"])
    out: list[dict[str, Any]] = []
    for i in spread(xs, ys, score, float(cfg["camp_apart_m"]), int(cfg["max_camps"])):
        cx, cy = float(xs[i]), float(ys[i])
        if s.g.h is not None and reach > 0:
            around = np.flatnonzero(np.hypot(xs - cx, ys - cy) <= reach)
            cx, cy = min(
                ((float(xs[j]), float(ys[j])) for j in around),
                key=lambda q: (
                    round(_slope_at(s.g, q[0], q[1]), 3),
                    math.hypot(q[0] - cx, q[1] - cy),
                    q,
                ),
            )
        d = np.hypot(xs - cx, ys - cy)
        near = np.flatnonzero((d <= radius) & (d > 0))
        if near.size < int(cfg["camp_min_points"]):
            continue
        pick = spread(xs[near], ys[near], -d[near], float(cfg["camp_spacing_m"]), want)
        if len(pick) < int(cfg["camp_min_points"]):
            continue
        hide = [
            [_r1(xs[near[j]]), _r1(ys[near[j]])]
            for j in sorted(pick, key=lambda j: (float(d[near[j]]), int(near[j])))
        ]
        streets = sorted(
            (e for e in edges if e["road"] == "street"),
            key=lambda e: (math.hypot(e["at"][0] - cx, e["at"][1] - cy), e["at"]),
        )
        item: dict[str, Any] = {"at": [_r1(cx), _r1(cy)], "hide": hide}
        steep = float(cfg["max_slope_deg"])
        for e in streets:
            if _walkable(s, e["at"], (cx, cy), steep):
                item["street"] = e["at"]
                item["walk_m"] = round(math.hypot(e["at"][0] - cx, e["at"][1] - cy))
                break
        out.append(item)
    return sorted(out, key=lambda c: (c["at"][0], c["at"][1]))


def _clearings(s: _Shared, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    g = s.g
    radius = max(1, round(float(cfg["wooded_radius_m"]) / g.cell))
    share = _box_mean(s.wood, radius)
    open_ = (
        ~s.wood
        & ~s.water
        & ~s.built
        & (g.slope <= float(cfg["max_slope_deg"]))
        & (s.building_d >= float(cfg["building_clear_m"]))
        & (s.street_d >= float(cfg["street_clear_m"]))
    )
    cand = open_ & (share >= float(cfg["wooded_share"])) & s.inside
    labels, n = label(cand)
    inner = distance(~cand, g.cell, 60.0)
    ax, ay, acls, _ = s.roads.of(*cfg["access_roads"])
    area_cell = g.cell * g.cell
    ring_m = float(cfg["ring_m"])
    pad = math.ceil(ring_m / g.cell) + 1
    found: list[dict[str, Any]] = []
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    for k in range(1, n + 1):
        area = float(counts[k]) * area_cell
        if not float(cfg["min_area_m2"]) <= area <= float(cfg["max_area_m2"]):
            continue
        rr, cc = np.nonzero(labels == k)
        depth = inner[rr, cc]
        best = int(np.lexsort((cc, rr, -depth))[0])
        r0, c0 = int(rr[best]), int(cc[best])
        flat_r = float(depth[best])
        if flat_r < float(cfg["min_flat_radius_m"]):
            continue
        # Trees right round it: the ground within ring_m of the open patch is mostly
        # wood (a field edge, a gap along a road or a strip of open ground is not).
        r1, r2 = max(0, int(rr.min()) - pad), min(g.n, int(rr.max()) + pad + 1)
        c1, c2 = max(0, int(cc.min()) - pad), min(g.n, int(cc.max()) + pad + 1)
        ring_d = distance(labels[r1:r2, c1:c2] == k, g.cell, ring_m)
        ring = (ring_d > 0) & (ring_d <= ring_m)
        ring_share = float(s.wood[r1:r2, c1:c2][ring].mean()) if ring.any() else 0.0
        if ring_share < float(cfg["ring_wooded_share"]):
            continue
        wid = s.labels[r0, c0]
        if not wid:
            near = s.labels[
                max(0, r0 - radius) : r0 + radius + 1, max(0, c0 - radius) : c0 + radius + 1
            ]
            vals = near[near > 0]
            wid = int(np.bincount(vals).argmax()) if vals.size else 0
        woods_id = s.wood_ids.get(int(wid))
        if woods_id is None:
            continue
        x, y = (float(v) for v in g.xy(r0, c0))
        i, d = _nearest(ax, ay, x, y)
        if i < 0 or d > float(cfg["access_reach_m"]):
            continue
        if not _walkable(s, (ax[i], ay[i]), (x, y), float(cfg["access_max_slope_deg"])):
            continue
        # Places in the trees round it a person stands on (where men come out of the
        # woods): wooded, not steep, off streets and buildings, around_m from the centre.
        lo_m, hi_m = (float(v) for v in cfg["around_m"])
        reach = math.ceil(hi_m / g.cell)
        wr1, wr2 = max(0, r0 - reach), min(g.n, r0 + reach + 1)
        wc1, wc2 = max(0, c0 - reach), min(g.n, c0 + reach + 1)
        wr, wc = np.mgrid[wr1:wr2, wc1:wc2]
        dist = np.hypot(wr - r0, wc - c0) * g.cell
        stand = (
            s.wood[wr1:wr2, wc1:wc2]
            & ~s.water[wr1:wr2, wc1:wc2]
            & (g.slope[wr1:wr2, wc1:wc2] <= float(cfg["access_max_slope_deg"]))
            & (s.building_d[wr1:wr2, wc1:wc2] >= float(cfg["around_clear_m"]))
            & (s.street_d[wr1:wr2, wc1:wc2] >= float(cfg["around_clear_m"]))
            & s.inside[wr1:wr2, wc1:wc2]
            & (dist >= lo_m)
            & (dist <= hi_m)
        )
        sr, sc = wr[stand], wc[stand]
        sx, sy = g.xy(sr, sc)
        sd = dist[stand]
        keep = spread(
            sx, sy, -np.abs(sd - (lo_m + hi_m) / 2.0), float(cfg["around_spacing_m"]),
            int(cfg["around_points"]),
        )  # fmt: skip
        around = sorted(
            ([_r1(sx[j]), _r1(sy[j])] for j in keep),
            key=lambda p: (math.atan2(p[1] - y, p[0] - x), p),
        )
        found.append(
            {
                "id": f"clearing:{round(x)}_{round(y)}",
                "kind": "clearing",
                "at": [_r1(x), _r1(y)],
                "z": _r1(g.h[r0, c0]),
                "area_m2": round(area),
                "flat_radius_m": round(flat_r, 1),
                "wooded_share": round(float(share[r0, c0]), 2),
                "ring_wooded_share": round(ring_share, 2),
                "woods": woods_id,
                "access": {"at": [_r1(ax[i]), _r1(ay[i])], "road": str(acls[i]), "m": round(d)},
                "around": around,
            }
        )
    found.sort(key=lambda f: (f["access"]["m"], f["id"]))
    limit = int(cfg["max_features"])
    return sorted(found[:limit], key=lambda f: f["id"])


def _high_ground(s: _Shared, cfg: Mapping[str, Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    g = s.g
    h = g.h
    relief = {"min_m": _r1(h.min()), "max_m": _r1(h.max()), "relief_m": _r1(h.max() - h.min())}
    if h.max() - h.min() < float(cfg["min_relief_m"]):
        return [], relief
    pk = max(1, round(float(cfg["peak_radius_m"]) / g.cell))
    pr = max(1, round(float(cfg["prominence_radius_m"]) / g.cell))
    top = _window(h, pk, np.maximum)
    low = _window(h, pr, np.minimum)
    peak = (
        (h >= top)
        & (h - low >= float(cfg["min_prominence_m"]))
        & (g.slope <= float(cfg["max_slope_deg"]))
        & ~s.water
        & ~s.built
        & s.inside
        & (np.abs(g.xy(0, np.arange(g.n))[0])[None, :] <= -g.lo - float(cfg["peak_radius_m"]))
        & (np.abs(g.xy(np.arange(g.n), 0)[1])[:, None] <= -g.lo - float(cfg["peak_radius_m"]))
    )
    rr, cc = np.nonzero(peak)
    if rr.size == 0:
        return [], relief
    xs, ys = g.xy(rr, cc)
    pick = spread(xs, ys, h[rr, cc], float(cfg["spacing_m"]), int(cfg["max_features"]))
    sx, sy, _, _ = s.roads.of("street")
    tx, ty, tcls, _ = s.roads.of("track", "path")
    out: list[dict[str, Any]] = []
    for i in pick:
        x, y, z = float(xs[i]), float(ys[i]), float(h[rr[i], cc[i]])
        j, d = _nearest(sx, sy, x, y)
        item: dict[str, Any] = {
            "id": f"high_ground:{round(x)}_{round(y)}",
            "kind": "high_ground",
            "at": [_r1(x), _r1(y)],
            "z": _r1(z),
            "prominence_m": _r1(z - low[rr[i], cc[i]]),
            "wooded": bool(s.wood[rr[i], cc[i]]),
        }
        if j >= 0:
            rz = g.height(float(sx[j]), float(sy[j]))
            item["street"] = {"at": [_r1(sx[j]), _r1(sy[j])], "m": round(d), "drop_m": _r1(z - rz)}
        j, d = _nearest(tx, ty, x, y)
        if j >= 0:
            item["track"] = {"at": [_r1(tx[j]), _r1(ty[j])], "m": round(d), "road": str(tcls[j])}
        out.append(item)
    return sorted(out, key=lambda f: f["id"]), relief


def _steep(s: _Shared, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    g = s.g
    mask = (g.slope >= float(cfg["min_slope_deg"])) & ~s.water & ~s.built & s.inside
    labels, n = label(mask)
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    out: list[dict[str, Any]] = []
    for k in range(1, n + 1):
        area = float(counts[k]) * g.cell * g.cell
        if area < float(cfg["min_area_m2"]):
            continue
        rr, cc = np.nonzero(labels == k)
        sl = g.slope[rr, cc]
        best = int(np.lexsort((cc, rr, -sl))[0])
        x, y = (float(v) for v in g.xy(rr[best], cc[best]))
        hs = g.h[rr, cc]
        out.append(
            {
                "id": f"steep:{round(x)}_{round(y)}",
                "kind": "steep",
                "at": [_r1(x), _r1(y)],
                "area_m2": round(area),
                "max_slope_deg": _r1(sl.max()),
                "top": _r1(hs.max()),
                "bottom": _r1(hs.min()),
            }
        )
    out.sort(key=lambda f: (-f["area_m2"], f["id"]))
    return sorted(out[: int(cfg["max_features"])], key=lambda f: f["id"])


def _resample(path: Sequence[tuple[float, float]], step: float) -> list[tuple[float, float]]:
    out = [path[0]]
    left = step
    for (ax, ay), (bx, by) in itertools.pairwise(path):
        seg = math.hypot(bx - ax, by - ay)
        pos = 0.0
        while seg - pos >= left:
            pos += left
            t = pos / seg
            out.append((ax + t * (bx - ax), ay + t * (by - ay)))
            left = step
        left -= seg - pos
    if math.hypot(out[-1][0] - path[-1][0], out[-1][1] - path[-1][1]) > step / 3.0:
        out.append(path[-1])
    return out


def _offroad(inputs: TerrainInputs, s: _Shared, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    import heapq

    graph = inputs.graph
    if graph is None:
        return []
    g = s.g
    adj: dict[str, list[tuple[float, str, tuple[tuple[float, float], ...], str]]] = {}
    street_nodes: set[str] = set()
    trails = trail_edges(graph, cfg)
    dirt = {str(e.id) for e in graph.edges if _drawn_dirt(e)}
    for e in sorted(graph.edges, key=lambda e: e.id):
        if e.for_vehicles and e.highway in STREET_KINDS and str(e.id) not in trails:
            street_nodes.update((e.start, e.end))
            continue
        if str(e.id) not in trails:
            continue
        line = tuple((float(px), float(py)) for px, py in e.points)
        adj.setdefault(e.start, []).append((float(e.length), e.end, line, str(e.id)))
        adj.setdefault(e.end, []).append(
            (float(e.length), e.start, tuple(reversed(line)), str(e.id))
        )
    nodes = {n.id: (float(n.x), float(n.y)) for n in graph.nodes}
    starts = sorted(n for n in adj if n in street_nodes)
    lo, hi = float(cfg["min_length_m"]), float(cfg["max_length_m"])
    step = float(cfg["point_step_m"])
    near = float(cfg["building_near_m"])
    found: list[tuple[float, dict[str, Any], frozenset[str]]] = []
    for first in starts:
        dist = {first: 0.0}
        back: dict[str, tuple[str, tuple[tuple[float, float], ...], str]] = {}
        heap = [(0.0, first)]
        while heap:
            d, n = heapq.heappop(heap)
            if d > dist.get(n, math.inf) or d > hi * 1.5:
                continue
            for length, m, leg_pts, eid in sorted(adj.get(n, ()), key=lambda t: (t[1], t[3])):
                nd = d + length
                if nd < dist.get(m, math.inf):
                    dist[m] = nd
                    back[m] = (n, leg_pts, eid)
                    heapq.heappush(heap, (nd, m))
        ends = [n for n, d in dist.items() if d >= lo]
        if not ends:
            continue
        # Prefer an end where a street meets the course (a finish the player drives
        # away from), then the longest within the cap.
        end = min(ends, key=lambda n: (n not in street_nodes, -min(dist[n], hi), n))
        legs: list[tuple[tuple[float, float], ...]] = []
        edge_ids: list[str] = []
        n = end
        while n != first:
            prev, leg, eid = back[n]
            legs.append(leg)
            edge_ids.append(eid)
            n = prev
        path: list[tuple[float, float]] = []
        for leg in reversed(legs):
            path.extend(leg[1:] if path else leg)
        pts = _resample(path, step)
        # Cut at the cap.
        if (len(pts) - 1) * step > hi:
            pts = pts[: int(hi // step) + 1]
        xs = np.asarray([p[0] for p in pts])
        ys = np.asarray([p[1] for p in pts])
        length = float(np.hypot(np.diff(xs), np.diff(ys)).sum())
        if length < lo:
            continue
        r = np.clip(np.round((ys - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
        c = np.clip(np.round((xs - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
        if float((s.building_d[r, c] <= near).mean()) > float(cfg["max_built_share"]):
            continue
        if bool(s.water[r, c].any()) or not bool(s.inside[r, c].all()):
            continue
        zs = np.asarray([g.height(float(x), float(y)) for x, y in zip(xs, ys, strict=True)])
        dz = np.diff(zs)
        runs = np.maximum(np.hypot(np.diff(xs), np.diff(ys)), 1.0)
        grade = float(np.max(np.abs(dz) / runs)) if dz.size else 0.0
        if grade > float(cfg["max_grade"]):
            continue
        climb = float(dz[dz > 0].sum())
        if climb < float(cfg["min_climb_m"]):
            continue
        wooded = float(s.wood[r, c].mean())
        dirt_m = sum(_plen(leg) for leg, eid in zip(legs, edge_ids, strict=True) if eid in dirt)
        dirt_share = min(1.0, dirt_m / max(1.0, sum(_plen(leg) for leg in legs)))
        item = {
            "id": f"offroad:{round(xs[0])}_{round(ys[0])}",
            "kind": "offroad",
            "at": [_r1(xs[0]), _r1(ys[0])],
            "length_m": round(length),
            "climb_m": _r1(climb),
            "descent_m": _r1(-dz[dz < 0].sum()),
            "max_grade": round(grade, 2),
            "wooded_share": round(wooded, 2),
            "dirt_share": round(dirt_share, 2),
            "ends_at_street": end in street_nodes,
            "start_street": [_r1(nodes[first][0]), _r1(nodes[first][1])],
            "points": [[_r1(x), _r1(y), _r1(z)] for x, y, z in zip(xs, ys, zs, strict=True)],
        }
        # Courses drawn as dirt first: a trail that is not counts half its length.
        score = (
            length * (0.5 + 0.5 * dirt_share)
            + 10.0 * climb
            + (400.0 if end in street_nodes else 0.0)
        )
        found.append((score, item, frozenset(edge_ids)))
    # The best courses that share no stretch of track.
    found.sort(key=lambda t: (-t[0], t[1]["id"]))
    out: list[dict[str, Any]] = []
    used: set[str] = set()
    for _, item, ids in found:
        if len(ids & used) > len(ids) // 3:
            continue
        used |= ids
        out.append(item)
        if len(out) == int(cfg["max_features"]):
            break
    return sorted(out, key=lambda f: f["id"])


_Found = tuple[tuple[float, float, str], dict[str, Any], frozenset[tuple[str, ...]]]
"""(score, feature, the ways it uses) of a way down while the best are chosen."""


def _descent(
    inputs: TerrainInputs,
    s: _Shared,
    cfg: Mapping[str, Any],
    high: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Ways down from the high ground into town that a bike can ride: from a point of a
    way near a summit (a track, path or street, at most ``start_below_m`` under it, a
    car able to get within ``access_m`` of it) along tracks and paths first and
    then streets (each street metre costs ``street_cost`` track metres) to a street in
    town (``town_share`` of the ground within ``town_radius_m`` built on). Listed only
    when the way drops ``min_drop_m`` or more over ``min_length_m`` to ``max_length_m``,
    at least ``min_offroad_share`` of it off the streets, never climbing more than
    ``max_climb_m`` in one go or ``max_climb_share`` of the drop in all, no stretch
    steeper than ``max_grade``, no trail through water but on a bridge (a way runs through no
    building: tunnels and covered passages are not taken), every point inside the core.
    One a summit, the best (the most drop, then
    the most trail), at most ``max_features`` that share little of their ways."""
    import heapq

    graph = inputs.graph
    if graph is None or not high:
        return []
    g = s.g
    ocfg = rules()["kinds"]["offroad"]
    nodes = {n.id: (float(n.x), float(n.y)) for n in graph.nodes}
    adj: dict[str, list[tuple[float, float, str, tuple[tuple[float, float], ...], str, bool]]] = {}
    car: dict[str, set[str]] = {}
    street_nodes: set[str] = set()
    trails = trail_edges(graph, ocfg)

    def course_kind(e: Any) -> str | None:
        """``trail`` (``trail_edges``), ``street``, ``paved`` (a walkway that is no
        trail: a park's or a campus's walk, ridden only as a short way between the
        others, at ``walk_cost`` a metre, more than a street's, and not counted off the
        streets), or None: never ridden (a sidewalk, a crossing, a traffic island: each
        runs beside a street, which the run takes instead)."""
        if (e.subclass or "") in SIDEWALK_KINDS:
            return None
        kind = _road_class(e, ocfg)
        if kind is None:
            return None
        if str(e.id) in trails:
            return "trail"
        return "street" if kind == "street" else "paved"

    cost_of = {"trail": 1.0, "street": float(cfg["street_cost"]), "paved": float(cfg["walk_cost"])}

    for e in sorted(graph.edges, key=lambda e: e.id):
        kind = course_kind(e)
        if kind is None:
            continue
        line = tuple((float(px), float(py)) for px, py in e.points)
        length = float(e.length)
        cost = length * cost_of[kind]
        for a, b, pts in ((e.start, e.end, line), (e.end, e.start, tuple(reversed(line)))):
            adj.setdefault(a, []).append((cost, length, b, pts, kind, bool(e.bridge)))
        if kind == "street":
            street_nodes.update((e.start, e.end))
        if e.for_vehicles:
            car.setdefault(e.start, set()).add(e.end)
            car.setdefault(e.end, set()).add(e.start)
    # Nodes a car reaches: those joined to the streets by streets and tracks.
    reach = set(street_nodes)
    queue = deque(sorted(street_nodes))
    while queue:
        n = queue.popleft()
        for m in sorted(car.get(n, ())):
            if m not in reach:
                reach.add(m)
                queue.append(m)
    # Road points a car reaches (streets and tracks joined to the streets), for the
    # walk from where the car stops to the bike.
    edges = {str(e.id): e for e in graph.edges}
    rx, ry, rcls, redge = s.roads.of("street", "track", "path")
    is_car = np.asarray(
        [
            k != "path" and edges[str(eid)].for_vehicles and edges[str(eid)].start in reach
            for k, eid in zip(rcls, redge, strict=True)
        ],
        dtype=bool,
    )
    cx, cy = rx[is_car], ry[is_car]
    from saearth.generate.roads import terrain_height

    rz = np.asarray(terrain_height(g.h, g.cell, (g.lo, g.lo), rx, ry, triangles=False))
    cz = rz[is_car]
    rr = np.clip(np.round((ry - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    rc_ = np.clip(np.round((rx - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    town = _box_mean(s.built, max(1, round(float(cfg["town_radius_m"]) / g.cell)))
    step = float(cfg["point_step_m"])
    lo, hi = float(cfg["min_length_m"]), float(cfg["max_length_m"])
    edge_kind = {eid: course_kind(e) for eid, e in edges.items()}
    # Water a cell in from its banks (a way along a bank rounds onto it).
    wet = s.water & ~_grow1(~s.water, square=False)

    def rc(x: float, y: float) -> tuple[int, int]:
        return g.rc(x, y)

    found: list[_Found] = []
    for top in sorted(high, key=lambda f: str(f["id"])):
        tx, ty, tz = float(top["at"][0]), float(top["at"][1]), float(top["z"])
        # Where the bike can wait: a point of a way near the summit, not far under it,
        # the highest first, 100 m apart; the best few a car gets near and the best few
        # it does not (then the way up from the nearest street is ridden too).
        cand = np.flatnonzero(
            (np.hypot(rx - tx, ry - ty) <= float(cfg["start_reach_m"]))
            & (tz - rz <= float(cfg["start_below_m"]))
            & s.inside[rr, rc_]
        )
        cand = cand[np.lexsort((cand, -rz[cand]))]
        want = int(cfg["starts_per_summit"])
        picked: list[tuple[int, tuple[float, float] | None, int]] = []
        kinds_taken = {True: 0, False: 0}
        for i in cand:
            if all(kinds_taken[k] >= want for k in kinds_taken):
                break
            x, y, z = float(rx[i]), float(ry[i]), float(rz[i])
            if edge_kind[str(redge[i])] is None:
                continue  # a sidewalk: never ridden
            if any(math.hypot(x - rx[q[0]], y - ry[q[0]]) < 100.0 for q in picked):
                continue
            j, d = _nearest(cx, cy, x, y)
            near_car: tuple[float, float] | None = None
            if j >= 0 and d <= float(cfg["access_m"]):
                ax, ay = float(cx[j]), float(cy[j])
                if (
                    d <= g.cell or _walkable(s, (ax, ay), (x, y), float(cfg["access_slope_deg"]))
                ) and abs(float(cz[j]) - z) <= float(cfg["access_climb_m"]):
                    near_car = (ax, ay)
            if kinds_taken[near_car is not None] >= want:
                continue
            kinds_taken[near_car is not None] += 1
            picked.append((int(i), near_car, round(d) if near_car else -1))
        best: _Found | None = None
        for si, access, access_m in picked:
            # The start splits its way in two: a node of its own joined to both ends.
            e = edges[str(redge[si])]
            kind0 = edge_kind[str(e.id)] or "paved"
            first = "@start"
            x0, y0 = float(rx[si]), float(ry[si])
            way = [(float(px), float(py)) for px, py in e.points]
            k = min(
                range(len(way) - 1),
                key=lambda k: _seg_dist(x0, y0, way[k], way[k + 1]),
            )
            to_start = tuple([(x0, y0), *reversed(way[: k + 1])])
            to_end = tuple([(x0, y0), *way[k + 1 :]])
            adj[first] = [
                (_plen(p_) * cost_of[kind0],
                 _plen(p_), m_, p_, kind0, bool(e.bridge))
                for m_, p_ in ((e.start, to_start), (e.end, to_end))
            ]  # fmt: skip
            nodes[first] = (x0, y0)
            z0 = g.height(*nodes[first])
            climb = None
            up_ways: frozenset[frozenset[str]] = frozenset()
            if access is None:
                got = _climb_to(s, cfg, adj, nodes, reach, first)
                if got is None:
                    continue
                climb, up_ways = got
            # The run down keeps off the way it was ridden up where it can; where it
            # cannot, it may go back down part of it (``max_retrace_share``).
            before = best
            for again in (float(cfg["retrace_cost"]), 1.0) if up_ways else (1.0,):
                dist = {first: 0.0}
                run = {first: 0.0}
                back: dict[str, tuple[str, tuple[tuple[float, float], ...], str, bool]] = {}
                heap = [(0.0, first)]
                while heap:
                    d, n = heapq.heappop(heap)
                    if d > dist.get(n, math.inf) or run[n] > hi:
                        continue
                    for cost, length, m, pts, kind, bridge in sorted(
                        adj.get(n, ()), key=lambda t: (t[2], t[3])
                    ):
                        nd = d + cost * (again if frozenset((n, m)) in up_ways else 1.0)
                        if nd < dist.get(m, math.inf):
                            dist[m] = nd
                            run[m] = run[n] + length
                            back[m] = (n, pts, kind, bridge)
                            heapq.heappush(heap, (nd, m))
                ends = []
                for n in sorted(dist):
                    if n not in street_nodes or not lo <= run[n] <= hi:
                        continue
                    x, y = nodes[n]
                    r, c = rc(x, y)
                    if town[r, c] < float(cfg["town_share"]):
                        continue
                    drop = z0 - g.height(x, y)
                    if drop < float(cfg["min_drop_m"]):
                        continue
                    ends.append((-round(drop, 1), n))
                for _, end in sorted(ends)[: int(cfg["ends_tried"])]:
                    legs = []
                    n = end
                    while n != first:
                        prev, pts, kind, bridge = back[n]
                        legs.append((pts, kind, bridge, (prev, n)))
                        n = prev
                    legs.reverse()
                    path: list[tuple[float, float]] = []
                    marks: list[tuple[str, bool]] = []
                    for pts, kind, bridge, _ in legs:
                        take = pts[1:] if path else pts
                        path.extend(take)
                        marks.extend([(kind, bridge)] * len(take))
                    item = _descent_item(s, cfg, path, marks, step, top, wet)
                    if item is not None and climb is not None:
                        if _retraced(item["points"], climb["points"]) > float(
                            cfg["max_retrace_share"]
                        ):
                            continue
                        item["climb"] = climb
                    elif item is not None and access is not None:
                        item["access"] = {"at": [_r1(access[0]), _r1(access[1])], "m": access_m}
                    if item is None:
                        continue
                    score = (-float(item["drop_m"]), -float(item["offroad_m"]), str(item["id"]))
                    ids = frozenset(tuple(sorted(leg[3])) for leg in legs)
                    if best is None or score < best[0]:
                        best = (score, item, ids)
                    break
                if best is not before:
                    break
        adj.pop("@start", None)
        nodes.pop("@start", None)
        if best is not None:
            found.append(best)
    found.sort(key=lambda t: t[0])
    out: list[dict[str, Any]] = []
    used: set[tuple[str, ...]] = set()
    for _, item, ids in found:
        if len(ids & used) > len(ids) // 3:
            continue
        used |= ids
        out.append(item)
        if len(out) == int(cfg["max_features"]):
            break
    return sorted(out, key=lambda f: f["id"])


def _climb_to(
    s: _Shared,
    cfg: Mapping[str, Any],
    adj: Mapping[
        str, Sequence[tuple[float, float, str, tuple[tuple[float, float], ...], str, bool]]
    ],
    nodes: Mapping[str, tuple[float, float]],
    reach: set[str],
    first: str,
) -> tuple[dict[str, Any], frozenset[frozenset[str]]] | None:
    """The way up to a start no car gets near: the shortest way from it to a node a car
    reaches, ridden upward, and the ways it takes (node pairs); None when it is longer
    than ``climb_max_m``, steeper than ``climb_max_grade`` or crosses water but on a
    bridge. ``from`` is where it leaves the car's ways, ``points`` the way up every
    ``point_step_m`` (x, y, z)."""
    import heapq

    g = s.g
    limit = float(cfg["climb_max_m"])
    dist = {first: 0.0}
    back: dict[str, tuple[str, tuple[tuple[float, float], ...], bool]] = {}
    heap = [(0.0, first)]
    end = None
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist.get(n, math.inf):
            continue
        if n in reach:
            end = n
            break
        if d > limit:
            break
        for _, length, m, pts, _, bridge in sorted(adj.get(n, ()), key=lambda t: (t[2], t[3])):
            if d + length < dist.get(m, math.inf):
                dist[m] = d + length
                back[m] = (n, pts, bridge)
                heapq.heappush(heap, (d + length, m))
    if end is None or dist[end] > limit:
        return None
    path: list[tuple[float, float]] = []
    bridged: list[bool] = []
    ways: set[frozenset[str]] = set()
    n = end
    while n != first:
        prev, pts, bridge = back[n]
        ways.add(frozenset((prev, n)))
        # Upward: from the car's ways to the start.
        leg = list(reversed(pts))
        take = leg if not path else leg[1:]
        path.extend(take)
        bridged.extend([bridge] * len(take))
        n = prev
    if len(path) < 2:
        return None
    pts_ = _resample(path, float(cfg["point_step_m"]))
    pts_[-1] = path[-1]  # the way up ends at the top of the way down, exactly
    xs = np.asarray([p[0] for p in pts_])
    ys = np.asarray([p[1] for p in pts_])
    zs = np.asarray([g.height(float(x), float(y)) for x, y in pts_])
    runs = np.maximum(np.hypot(np.diff(xs), np.diff(ys)), 1.0)
    grade = float(np.max(np.abs(np.diff(zs)) / runs)) if zs.size > 1 else 0.0
    if grade > float(cfg["climb_max_grade"]):
        return None
    r = np.clip(np.round((ys - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    c = np.clip(np.round((xs - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    if not bool(s.inside[r, c].all()):
        return None
    if not any(bridged) and bool(s.water[r, c].any()):
        return None
    return {
        "from": [_r1(xs[0]), _r1(ys[0])],
        "length_m": round(float(runs.sum())),
        "gain_m": _r1(zs[-1] - zs[0]),
        "max_grade": round(grade, 2),
        "points": [[_r1(x), _r1(y), _r1(z)] for x, y, z in zip(xs, ys, zs, strict=True)],
    }, frozenset(ways)


RETRACE_NEAR_M = 15.0


def _retraced(down: Sequence[Sequence[float]], up: Sequence[Sequence[float]]) -> float:
    """Share of the way down's points within ``RETRACE_NEAR_M`` of the way up."""
    if not down or not up:
        return 0.0
    ux = np.asarray([float(q[0]) for q in up])
    uy = np.asarray([float(q[1]) for q in up])
    near = sum(
        1
        for q in down
        if float(np.min(np.hypot(ux - float(q[0]), uy - float(q[1])))) < RETRACE_NEAR_M
    )
    return near / len(down)


def _plen(pts: Sequence[tuple[float, float]]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in itertools.pairwise(pts))


def _seg_dist(x: float, y: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((x - a[0]) * dx + (y - a[1]) * dy) / max(dx * dx + dy * dy, 1e-9)
    t = max(0.0, min(1.0, t))
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


def _descent_item(
    s: _Shared,
    cfg: Mapping[str, Any],
    path: Sequence[tuple[float, float]],
    marks: Sequence[tuple[str, bool]],
    step: float,
    top: Mapping[str, Any],
    wet: B,
) -> dict[str, Any] | None:
    """One way down as a feature, or None when it breaks a rule of ``_descent``."""
    g = s.g
    if len(path) < 2:
        return None
    # The class of the way under each resampled point: that of the nearest vertex.
    pts = _resample(list(path), step)
    px = np.asarray([p[0] for p in path])
    py = np.asarray([p[1] for p in path])
    xs = np.asarray([p[0] for p in pts])
    ys = np.asarray([p[1] for p in pts])
    kinds = [marks[int(np.argmin(np.hypot(px - x, py - y)))] for x, y in pts]
    length = float(np.hypot(np.diff(xs), np.diff(ys)).sum())
    if not float(cfg["min_length_m"]) <= length <= float(cfg["max_length_m"]):
        return None
    r = np.clip(np.round((ys - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    c = np.clip(np.round((xs - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
    if not bool(s.inside[r, c].all()):
        return None
    # No ford: a trail point in water but on a bridge. A street over water is a bridge
    # whose ends the data did not mark (the build draws streets over water as bridges).
    on_bridge = np.asarray([b for _, b in kinds], dtype=bool)
    walked = np.asarray([k != "street" for k, _ in kinds], dtype=bool)
    if bool((wet[r, c] & ~on_bridge & walked).any()):
        return None
    # Off the streets: the trail only (a sidewalk or a park's walk is no trail).
    off = np.asarray([k == "trail" for k, _ in kinds], dtype=bool)
    zs = np.asarray([g.height(float(x), float(y)) for x, y in zip(xs, ys, strict=True)])
    dz = np.diff(zs)
    runs = np.maximum(np.hypot(np.diff(xs), np.diff(ys)), 1.0)
    if dz.size and float(np.max(np.abs(dz) / runs)) > float(cfg["max_grade"]):
        return None
    drop = float(zs[0] - zs[-1])
    climb = float(dz[dz > 0].sum())
    if drop < float(cfg["min_drop_m"]) or climb > float(cfg["max_climb_share"]) * drop:
        return None
    # The most height won back above the lowest point before it: no long climb.
    low, worst = float(zs[0]), 0.0
    for z in zs[1:]:
        low = min(low, float(z))
        worst = max(worst, float(z) - low)
    if worst > float(cfg["max_climb_m"]):
        return None
    seg_off = off[1:] & off[:-1]
    off_m = float(np.hypot(np.diff(xs), np.diff(ys))[seg_off].sum())
    if off_m < float(cfg["min_offroad_share"]) * length:
        return None
    down = -dz / runs
    return {
        "id": f"descent:{round(xs[0])}_{round(ys[0])}",
        "kind": "descent",
        "at": [_r1(xs[0]), _r1(ys[0])],
        "summit": str(top["id"]),
        "z": _r1(zs[0]),
        "end": [_r1(xs[-1]), _r1(ys[-1])],
        "end_z": _r1(zs[-1]),
        "drop_m": _r1(drop),
        "length_m": round(length),
        "offroad_m": round(off_m),
        "climb_m": _r1(climb),
        "longest_climb_m": _r1(worst),
        "max_grade": round(float(down.max()) if down.size else 0.0, 2),
        "points": [
            [_r1(x), _r1(y), _r1(z), "trail" if k == "trail" else "street"]
            for x, y, z, (k, _) in zip(xs, ys, zs, kinds, strict=True)
        ],
    }


def _water(inputs: TerrainInputs, s: _Shared, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    water = inputs.water
    if water is None:
        return []
    if inputs.heights is None:
        s.g.notes.append(
            "no boat water: without the elevation the depth a build draws cannot be known"
        )
        return []
    from saearth.generate import boatwater
    from saearth.generate.landcover import grow

    # The water the build will draw, by its own rules: a boat mission is planned only
    # where the build's test (``boatwater.floats``, one level per course) will pass.
    planned = boatwater.PlannedWater(
        water, inputs.heights, float(inputs.spacing), (-float(inputs.half), -float(inputs.half))
    )
    hull_l, hull_w = boatwater.REFERENCE_HULL_M
    lat = water.lattice
    m = float(lat.m)
    clear = max(1, math.ceil(float(cfg["nav_clear_m"]) / m))
    k = max(1, round(float(cfg["coarse_m"]) / m))
    coarse = k * m
    keep = np.isin(s.roads.cls, ("street", "track")) & ~s.roads.bridge
    tx, ty, tcls = s.roads.x[keep], s.roads.y[keep], s.roads.cls[keep]
    out: list[dict[str, Any]] = []
    for body in sorted(water.bodies, key=lambda b: b.id):
        p = body.patch
        sea = body.kind == "sea"
        mask = _sea_pad(p, lat.n, clear + k) if sea else np.pad(p.mask, clear + k)
        nav = ~grow(~mask, clear)
        bank = grow(mask, 0)
        h, w = nav.shape
        hh, ww = h // k, w // k
        if hh == 0 or ww == 0:
            continue
        r_off = p.r0 - (clear + k)
        c_off = p.c0 - (clear + k)
        # Boat-deep (the planned depth at least a boat's draught) and on one level.
        rr_all, cc_all = np.nonzero(nav)
        cx_all = lat.lo + (c_off + cc_all + 0.5) * m
        cy_all = lat.lo + (r_off + rr_all + 0.5) * m
        deep = planned.depth(cx_all, cy_all) >= boatwater.BOAT_MIN_DEPTH_M
        cell_region = np.full(nav.shape, -1, dtype=np.int32)
        cell_region[rr_all[deep], cc_all[deep]] = planned.region(cx_all[deep], cy_all[deep])
        nav &= cell_region >= 0
        reg_blocks = cell_region[: hh * k, : ww * k].reshape(hh, k, ww, k)
        block_region = reg_blocks[:, 0, :, 0]
        blocks = nav[: hh * k, : ww * k].reshape(hh, k, ww, k).all(axis=(1, 3))
        blocks &= (reg_blocks == block_region[:, None, :, None]).all(axis=(1, 3))
        if sea:
            # The sea is open water: a boat mission keeps to a band along the coast,
            # where there are landings and something to see, not across the open bay.
            wet = mask[: hh * k, : ww * k].reshape(hh, k, ww, k).any(axis=(1, 3))
            band = float(cfg["sea_band_m"])
            blocks &= distance(~wet, coarse, band + coarse) <= band
        # Connected parts of one level each: a course never crosses a weir.
        labels = np.zeros(blocks.shape, dtype=np.int64)
        n = 0
        for reg in sorted({int(v) for v in np.unique(block_region[blocks])}):
            lab_r, n_r = label(blocks & (block_region == reg))
            labels = np.where(lab_r > 0, lab_r + n, labels)
            n += n_r
        counts = np.bincount(labels.ravel(), minlength=n + 1)

        def to_xy(rb: Any, cb: Any, r_off: int = r_off, c_off: int = c_off) -> tuple[F64, F64]:
            x = lat.lo + (c_off + np.asarray(cb) * k + k / 2.0) * m
            y = lat.lo + (r_off + np.asarray(rb) * k + k / 2.0) * m
            return np.asarray(x, dtype=np.float64), np.asarray(y, dtype=np.float64)

        for q in range(1, n + 1):
            area = float(counts[q]) * coarse * coarse
            if area < float(cfg["min_area_m2"]):
                continue
            part = labels == q
            line = _long_line(part)
            lx, ly = to_xy([rc[0] for rc in line], [rc[1] for rc in line])
            length = float(np.hypot(np.diff(lx), np.diff(ly)).sum()) if lx.size > 1 else 0.0
            if length < float(cfg["min_length_m"]):
                continue
            course = _resample(
                list(zip(lx.tolist(), ly.tolist(), strict=True)), float(cfg["course_step_m"])
            )
            lim0 = -s.g.lo - s.margin
            course = [p for p in course if abs(p[0]) <= lim0 and abs(p[1]) <= lim0]
            length = sum(
                math.hypot(bx - ax_, by - ay_)
                for (ax_, ay_), (bx, by) in itertools.pairwise(course)
            )
            if len(course) < 2 or length < float(cfg["min_length_m"]):
                continue
            # Launch points: navigable cells far enough from the bank where the boat the
            # build will put there floats with room to turn (``boatwater.floats`` on the
            # planned depth), nearest to roads.
            from_bank = distance(~bank, m, float(cfg["launch_from_bank_m"]) + 2 * m)
            rr, cc = np.nonzero(part)
            px, py = to_xy(rr, cc)
            deep_ok = np.asarray(
                [
                    from_bank[min(h - 1, r * k + k // 2), min(w - 1, c * k + k // 2)]
                    >= float(cfg["launch_from_bank_m"])
                    for r, c in zip(rr, cc, strict=True)
                ],
                dtype=bool,
            )
            if px.size:
                zero = np.zeros(px.shape)
                deep_ok &= boatwater.floats(
                    planned.depth, px, py, zero, zero + hull_l, zero + hull_w
                )
            lim = -s.g.lo - s.margin
            deep_ok &= (np.abs(px) <= lim) & (np.abs(py) <= lim)
            px, py = px[deep_ok], py[deep_ok]
            if px.size == 0:
                continue
            shore = []
            reach = float(cfg["shore_reach_m"])
            cand_x, cand_y, cand_c, cand_d, cand_l = [], [], [], [], []
            for i in range(tx.size):
                # A road over the water (a causeway, a pier mapped as a road) is no
                # landing.
                mc = int((float(tx[i]) - lat.lo) // m) - c_off
                mr = int((float(ty[i]) - lat.lo) // m) - r_off
                if 0 <= mr < h and 0 <= mc < w and bool(mask[mr, mc]):
                    continue
                j, d = _nearest(px, py, float(tx[i]), float(ty[i]))
                # The launch stands farther out than the bank by the boat's turning room.
                out_m = float(cfg["launch_from_bank_m"]) + hull_l + boatwater.BOAT_TURN_M
                if j >= 0 and d <= reach + out_m + coarse:
                    cand_x.append(float(tx[i]))
                    cand_y.append(float(ty[i]))
                    cand_c.append(str(tcls[i]))
                    cand_d.append(d)
                    cand_l.append(j)
            if cand_x:
                cx, cy = np.asarray(cand_x), np.asarray(cand_y)
                score = -np.asarray(cand_d) + np.where(np.asarray(cand_c) == "street", 30.0, 0.0)
                for i in sorted(
                    spread(
                        cx, cy, score, float(cfg["shore_spacing_m"]), int(cfg["max_shore_points"])
                    )
                ):
                    j = cand_l[i]
                    shore.append(
                        {
                            "at": [_r1(cx[i]), _r1(cy[i])],
                            "road": cand_c[i],
                            "launch": [_r1(px[j]), _r1(py[j])],
                            "to_launch_m": round(cand_d[i]),
                        }
                    )
            if not shore:
                continue
            ax0, ay0 = course[len(course) // 2]
            out.append(
                {
                    "id": f"water:{round(ax0)}_{round(ay0)}",
                    "kind": "water",
                    "at": [_r1(ax0), _r1(ay0)],
                    "body": body.id,
                    "water_kind": body.kind,
                    "area_m2": round(area),
                    "length_m": round(length),
                    "width_m": round(area / max(length, 1.0)),
                    "level_m": _r1(float(planned.level(np.array([px[0]]), np.array([py[0]]))[0])),
                    "course": [[_r1(x), _r1(y)] for x, y in course],
                    "shore": shore,
                }
            )
    out.sort(key=lambda f: (-f["length_m"], f["id"]))
    return sorted(out[: int(cfg["max_features"])], key=lambda f: f["id"])


def _sea_pad(patch: Any, n: int, pad: int) -> B:
    """The sea's patch padded by ``pad`` cells: on a side where it meets the edge of the
    map's box the sea goes on past it (so that edge is no bank), elsewhere land."""
    h, w = patch.mask.shape
    out = np.pad(patch.mask, pad, mode="edge")
    if patch.r0 > 0:
        out[:pad, :] = False
    if patch.r0 + h < n:
        out[pad + h :, :] = False
    if patch.c0 > 0:
        out[:, :pad] = False
    if patch.c0 + w < n:
        out[:, pad + w :] = False
    return out


def _long_line(part: B) -> list[tuple[int, int]]:
    """The longest shortest path across a connected part (two sweeps of a breadth-first
    walk, 8-connected, diagonal steps cost sqrt 2), as cells in order."""
    import heapq

    cells = list(zip(*np.nonzero(part), strict=True))
    inside = set((int(r), int(c)) for r, c in cells)

    def sweep(
        start: tuple[int, int],
    ) -> tuple[tuple[int, int], dict[tuple[int, int], tuple[int, int]]]:
        dist = {start: 0.0}
        back: dict[tuple[int, int], tuple[int, int]] = {}
        heap = [(0.0, start)]
        while heap:
            d, cur = heapq.heappop(heap)
            if d > dist[cur]:
                continue
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    if not dr and not dc:
                        continue
                    nxt = (cur[0] + dr, cur[1] + dc)
                    if nxt not in inside:
                        continue
                    nd = d + (SQRT2 if dr and dc else 1.0)
                    if nd < dist.get(nxt, math.inf) - 1e-9:
                        dist[nxt] = nd
                        back[nxt] = cur
                        heapq.heappush(heap, (nd, nxt))
        far = max(dist, key=lambda c: (dist[c], c))
        return far, back

    first = (int(cells[0][0]), int(cells[0][1]))
    a, _ = sweep(first)
    b, back = sweep(a)
    line = [b]
    while line[-1] != a:
        line.append(back[line[-1]])
    return line


def _fields(inputs: TerrainInputs, s: _Shared, cfg: Mapping[str, Any]) -> list[dict[str, Any]]:
    g = s.g
    mask = np.zeros((g.n, g.n), dtype=bool)
    for rings in inputs.fields:
        mask |= _fill(list(rings), g)
    mask &= ~s.water & ~s.built & s.inside
    labels, n = label(mask)
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    inner = distance(~mask, g.cell, 200.0)
    ax, ay, acls, _ = s.roads.of("street", "track")
    out: list[dict[str, Any]] = []
    for k in range(1, n + 1):
        area = float(counts[k]) * g.cell * g.cell
        if area < float(cfg["min_area_m2"]):
            continue
        rr, cc = np.nonzero(labels == k)
        if float(g.slope[rr, cc].mean()) > float(cfg["max_mean_slope_deg"]):
            continue
        depth = inner[rr, cc]
        best = int(np.lexsort((cc, rr, -depth))[0])
        x, y = (float(v) for v in g.xy(rr[best], cc[best]))
        xs, ys = g.xy(rr, cc)
        # The nearest road point to any cell of the field.
        if ax.size == 0:
            continue
        near = distance(labels == k, g.cell, float(cfg["access_reach_m"]) + g.cell)
        r2 = np.clip(np.round((ay - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
        c2 = np.clip(np.round((ax - g.lo) / g.cell).astype(np.int64), 0, g.n - 1)
        dd = near[r2, c2]
        if not np.isfinite(dd).any() or float(dd.min()) > float(cfg["access_reach_m"]):
            continue
        j = int(np.lexsort((np.arange(dd.size), dd))[0])
        out.append(
            {
                "id": f"fields:{round(x)}_{round(y)}",
                "kind": "fields",
                "at": [_r1(x), _r1(y)],
                "area_m2": round(area),
                "span_m": round(float(math.hypot(xs.max() - xs.min(), ys.max() - ys.min()))),
                "mean_slope_deg": _r1(g.slope[rr, cc].mean()),
                "access": {"at": [_r1(ax[j]), _r1(ay[j])], "road": str(acls[j])},
            }
        )
    out.sort(key=lambda f: (-f["area_m2"], f["id"]))
    return sorted(out[: int(cfg["max_features"])], key=lambda f: f["id"])


def find_features(inputs: TerrainInputs, cfg: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The map's story terrain features: ``{"format", "finder", "relief", "features":
    {kind: [feature, ...]}, "counts", "notes"}`` (see the module docstring)."""
    cfg = cfg or rules()
    kinds = cfg["kinds"]
    s = _shared(inputs, cfg)
    woods = _woods(s, kinds["woods"])
    high, relief = _high_ground(s, kinds["high_ground"])
    features = {
        "woods": woods,
        "clearing": _clearings(s, kinds["clearing"]),
        "high_ground": high,
        "steep": _steep(s, kinds["steep"]) if inputs.heights is not None else [],
        "offroad": _offroad(inputs, s, kinds["offroad"]),
        "water": _water(inputs, s, kinds["water"]),
        "fields": _fields(inputs, s, kinds["fields"]),
        "descent": _descent(inputs, s, kinds["descent"], high),
        "crop": [],
        "field_course": [],
    }
    if inputs.farm is not None:
        from saearth.generate import story_fields

        if "crop" in kinds:
            features["crop"] = story_fields.find_crops(inputs, s, kinds["crop"])
        if "field_course" in kinds:
            features["field_course"] = story_fields.find_courses(inputs, s, kinds["field_course"])
    return {
        "format": 1,
        "kind": "story_terrain",
        "finder": FINDER_VERSION,
        "relief": relief,
        "counts": {k: len(v) for k, v in features.items()},
        "features": features,
        "notes": list(s.g.notes),
    }


def summary(doc: Mapping[str, Any]) -> dict[str, int]:
    """Counts per kind of a kept layer."""
    return {k: len(doc.get("features", {}).get(k, ())) for k in KINDS}


def count(doc: Mapping[str, Any] | None, kind: str) -> int:
    if not doc:
        return 0
    return len(doc.get("features", {}).get(kind, ()))


def satisfies(doc: Mapping[str, Any] | None, needs: Mapping[str, int] | Iterable[str]) -> bool:
    """Whether a map's terrain layer meets a template's terrain needs (``{kind: how
    many}``, or a list of kinds needing one each)."""
    want = dict(needs) if isinstance(needs, Mapping) else {k: 1 for k in needs}
    return all(count(doc, k) >= int(n) for k, n in want.items())
