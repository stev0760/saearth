"""Typing of untyped footprints, and what every building faces.

Most footprints carry no use (Overture's machine-made outlines never do), so a class is
inferred from what the build already knows, by general rules from the regional preset
(``saearth.generate.building_preset``). The owner's choice: an unknown building follows
the land use around it rather than being guessed from its size alone. First match wins,
and the rule is recorded on the building (``Building.class_reason``):

1. ``name``: the name holds a phrase of the preset's ``name`` list (whole words).
2. ``outbuilding``: a small footprint close to a house-sized one that is several times
   larger is a garage or a shed.
3. ``landuse:<kind>``: the smallest land-use area holding the centroid (campuses count
   as ``campus``) decides, by footprint area (the preset's ``landuse`` rows).
4. ``mainstreet``: outside any land-use area, a footprint fronting a main road with
   commercial neighbours is a main-street block.
5. ``neighbours:<kind>``: outside any land-use area, the land use most typed neighbours
   (mapped, or typed by 1 to 3) vote for, by area as in 3.
6. ``rest``: only when the preset has a ``landuse rest`` line (opt-in, docs/spikes/89):
   an untyped footprint no rule above typed (outside land use with no neighbour vote,
   or in an area kind with no row) takes that line's class by footprint area.
7. ``size``: nothing else applied; ``saearth.generate.buildings.rule_class`` falls back
   to the class by footprint area.

Mapped classes (``type_class``) are never changed; ``inferred_class`` is set only for
untyped footprints, so an edit in the override log can replace it later.

Also here: ``road_fronts`` (the nearest street to each building, the direction to it and
the setback) and ``attached_groups`` (rows of buildings that touch, by union-find).

Everything is deterministic: buildings are visited in ID order, ties broken by ID.
"""

from __future__ import annotations

import itertools
import math
import struct
import weakref
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate.building_preset import REST_KIND, BuildingPreset
from saearth.model.buildings import Building, Campus, points_in_rings, signed_area
from saearth.model.roadgraph import RoadGraph

F64 = NDArray[np.float64]

__all__ = [
    "FRONT_REACH_M",
    "HOUSE_CLASSES",
    "ClassResult",
    "Front",
    "LandUseArea",
    "attached_groups",
    "classify_buildings",
    "road_fronts",
]

HOUSE_CLASSES = frozenset({"house", "residential", "terrace", "farm"})
"""Classes an outbuilding can belong to."""
FRONT_REACH_M = 60.0
"""Own choice: streets further than this from the centroid are not a building's front."""
FRONT_SKIP = frozenset({"motorway", "motorway_link", "service", "track", "path", "footway"})
"""Own choice: these do not give a building its street front (service roads are
driveways and aisles; a house faces the street it is numbered on)."""
SPLIT_M = 25.0
"""Street segments are cut into pieces at most this long for the neighbour buckets."""
ATTACH_M = 0.7
"""Outlines whose points come this close belong to one row (the attached rule of
``saearth.generate.building_clean`` uses 0.6 m)."""


@dataclass(frozen=True)
class LandUseArea:
    id: str
    kind: str
    rings: tuple[F64, ...]
    """Even-odd rings (outer and inner together)."""


@dataclass(frozen=True)
class Front:
    """A building's street front."""

    direction: tuple[float, float]
    """Unit vector from the centroid towards the nearest street point."""
    setback_m: float
    """Distance from the outline to the street's edge (negative: on the carriageway)."""
    highway: str
    edge_id: str
    side: int
    """+1 or -1: which side of the street edge the building stands on."""


@dataclass(frozen=True, eq=False)
class ClassResult:
    buildings: tuple[Building, ...]
    by_reason: Mapping[str, int]
    """``reason -> count`` over untyped footprints."""
    by_class: Mapping[str, int]
    """Inferred class -> count."""


def _ring_area(rings: Sequence[F64]) -> float:
    return abs(sum(signed_area(r) for r in rings))


def _seg_dist(p: F64, a: F64, b: F64) -> F64:
    """Distance from points ``p`` (n, 2) to segments a-b (m, 2) -> (n, m)."""
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    rel = p[:, None, :] - a[None, :, :]
    t = np.clip((rel * d[None]).sum(axis=2) / l2[None], 0.0, 1.0)
    out: F64 = np.hypot(*(rel - t[..., None] * d[None]).transpose(2, 0, 1))
    return out


def _ring_gap(a: F64, b: F64) -> float:
    """Smallest distance between two closed rings (vertices to edges, both ways)."""
    ea, eb = np.roll(a, -1, axis=0), np.roll(b, -1, axis=0)
    return float(min(_seg_dist(a, b, eb).min(), _seg_dist(b, a, ea).min()))


class _Grid:
    """Bucket of building indices by centroid, for neighbour searches."""

    def __init__(self, centroids: F64, cell: float) -> None:
        self.cell = cell
        self.c = centroids
        self.cells: dict[tuple[int, int], list[int]] = {}
        for i, (x, y) in enumerate(centroids):
            self.cells.setdefault((math.floor(x / cell), math.floor(y / cell)), []).append(i)

    def near(self, x: float, y: float, radius: float) -> list[int]:
        r = math.ceil(radius / self.cell)
        cx, cy = math.floor(x / self.cell), math.floor(y / self.cell)
        out: list[int] = []
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                for i in self.cells.get((cx + dx, cy + dy), ()):
                    if math.hypot(self.c[i, 0] - x, self.c[i, 1] - y) <= radius:
                        out.append(i)
        return sorted(out)


def attached_groups(buildings: Sequence[Building]) -> dict[str, str]:
    """Building ID -> group ID (the smallest member ID) for buildings marked attached
    whose outlines come within ``ATTACH_M`` of each other; unattached buildings are their
    own group."""
    ids = sorted(b.id for b in buildings)
    by_id = {b.id: b for b in buildings}
    att = [i for i in ids if by_id[i].attached]
    parent = {i: i for i in att}

    def find(i: str) -> str:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    cell = 5.0
    cells: dict[tuple[int, int], list[tuple[str, float, float]]] = {}
    for i in att:
        for px, py in by_id[i].outer:
            cells.setdefault((math.floor(px / cell), math.floor(py / cell)), []).append(
                (i, float(px), float(py))
            )
    for key in sorted(cells):
        pts = cells[key]
        near: list[tuple[str, float, float]] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                near += cells.get((key[0] + dx, key[1] + dy), [])
        for i, px, py in pts:
            for j, qx, qy in near:
                if i != j and abs(px - qx) < ATTACH_M and abs(py - qy) < ATTACH_M:
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[max(ri, rj)] = min(ri, rj)
    out = {i: i for i in ids}
    for i in att:
        out[i] = find(i)
    return out


class _FrontIndex:
    """The street segments ``road_fronts`` searches, and its answers by building (a
    pure function of the building's centroid and outline, the roads and the reach),
    kept for the life of one road graph: the buildings stage asks for the same fronts
    of the same footprints many times (the facades, the door finders of the services,
    garages and businesses)."""

    def __init__(self, roads: RoadGraph | None) -> None:
        a_list: list[F64] = []
        b_list: list[F64] = []
        owner: list[int] = []
        self.edges = [
            e
            for e in (roads.edges if roads is not None else ())
            if e.for_vehicles and not e.bridge and not e.tunnel and e.highway not in FRONT_SKIP
        ]
        for k, e in enumerate(self.edges):
            pts = np.asarray(e.points, dtype=np.float64)
            for p0, p1 in itertools.pairwise(pts):
                # Long segments are cut into pieces of at most SPLIT_M for the buckets.
                m = max(1, math.ceil(float(np.hypot(*(p1 - p0))) / SPLIT_M))
                f = np.linspace(0.0, 1.0, m + 1)[:, None]
                seg = p0 + f * (p1 - p0)
                a_list.append(seg[:-1])
                b_list.append(seg[1:])
                owner += [k] * m
        self.empty = not owner
        self.grid: dict[tuple[int, int], list[int]] = {}
        self.cell = 50.0
        self.answers: dict[tuple[bytes, str, tuple[int, ...], bytes], Front | None] = {}
        if self.empty:
            return
        self.a = np.concatenate(a_list)
        self.b = np.concatenate(b_list)
        self.own = np.asarray(owner)
        mid = (self.a + self.b) / 2
        for i, (x, y) in enumerate(mid):
            self.grid.setdefault((math.floor(x / self.cell), math.floor(y / self.cell)), []).append(
                i
            )

    def front(self, bld: Building, reach_m: float) -> Front | None:
        ring = bld.outer
        cx, cy = bld.centroid
        # Exact values, the sign of a zero included.
        key = (struct.pack("<3d", reach_m, cx, cy), ring.dtype.str, ring.shape, ring.tobytes())
        if key in self.answers:
            return self.answers[key]
        out = self._front(cx, cy, ring, reach_m)
        self.answers[key] = out
        return out

    def _front(self, cx: float, cy: float, ring: F64, reach_m: float) -> Front | None:
        a, b, cell = self.a, self.b, self.cell
        r = math.ceil((reach_m + SPLIT_M / 2) / cell)
        gx, gy = math.floor(cx / cell), math.floor(cy / cell)
        cand: list[int] = []
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                cand += self.grid.get((gx + dx, gy + dy), [])
        if not cand:
            return None
        idx = np.array(sorted(cand))
        sa, sb = a[idx], b[idx]
        d = sb - sa
        l2 = np.maximum((d * d).sum(axis=1), 1e-12)
        t = np.clip(((np.array([cx, cy]) - sa) * d).sum(axis=1) / l2, 0.0, 1.0)
        p = sa + t[:, None] * d
        dist = np.hypot(p[:, 0] - cx, p[:, 1] - cy)
        k = int(np.argmin(dist))
        if dist[k] > reach_m:
            return None
        edge = self.edges[int(self.own[idx[k]])]
        q = p[k]
        to = q - np.array([cx, cy])
        n = float(np.hypot(*to))
        direction = (float(to[0] / n), float(to[1] / n)) if n > 1e-6 else (0.0, 1.0)
        inside = bool(points_in_rings(np.array([q[0]]), np.array([q[1]]), [ring])[0])
        gap = 0.0 if inside else float(_seg_dist(q[None, :], ring, np.roll(ring, -1, axis=0)).min())
        cross = d[k, 0] * (cy - sa[k, 1]) - d[k, 1] * (cx - sa[k, 0])
        return Front(
            direction,
            gap - edge.width_m / 2.0,
            edge.highway,
            edge.id,
            1 if cross >= 0 else -1,
        )


_FRONT_INDEX: dict[int, tuple[weakref.ref[RoadGraph], _FrontIndex]] = {}
"""``_FrontIndex`` by road graph (by identity, while the graph lives)."""


def _front_index(roads: RoadGraph | None) -> _FrontIndex:
    if roads is None:
        return _FrontIndex(None)
    have = _FRONT_INDEX.get(id(roads))
    if have is not None and have[0]() is roads:
        return have[1]
    index = _FrontIndex(roads)
    key = id(roads)
    _FRONT_INDEX[key] = (weakref.ref(roads), index)
    weakref.finalize(roads, _FRONT_INDEX.pop, key, None)
    return index


def road_fronts(
    buildings: Sequence[Building], roads: RoadGraph | None, *, reach_m: float = FRONT_REACH_M
) -> dict[str, Front]:
    """The nearest street (vehicle edge on the ground, not a motorway, driveway or
    track) within ``reach_m`` of each building's centroid: direction, setback from the
    outline to the street's edge, class and side. Buildings with no street in reach are
    left out. Each building's answer depends only on its own centroid and outline (and
    the roads), so answers are kept per road graph and given again for the same
    footprint (``_FrontIndex``)."""
    index = _front_index(roads)
    out: dict[str, Front] = {}
    if index.empty:
        return out
    for bld in sorted(buildings, key=lambda x: x.id):
        front = index.front(bld, reach_m)
        if front is not None:
            out[bld.id] = front
    return out


def _areas_of(cents: F64, areas: Sequence[tuple[float, LandUseArea]]) -> list[LandUseArea | None]:
    """For every centroid, the first area of ``areas`` (smallest first) holding it."""
    out: list[LandUseArea | None] = [None] * cents.shape[0]
    free = np.ones(cents.shape[0], dtype=bool)
    for _, area in areas:
        pts = np.vstack(area.rings)
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        cand = np.nonzero(free & (cents >= lo).all(axis=1) & (cents <= hi).all(axis=1))[0]
        if cand.size == 0:
            continue
        inside = points_in_rings(cents[cand, 0], cents[cand, 1], list(area.rings))
        for i in cand[inside]:
            out[int(i)] = area
            free[i] = False
    return out


def classify_buildings(
    buildings: Sequence[Building],
    preset: BuildingPreset,
    *,
    areas: Sequence[LandUseArea] = (),
    campuses: Sequence[Campus] = (),
    fronts: Mapping[str, Front] | None = None,
) -> ClassResult:
    """Set ``inferred_class`` and ``class_reason`` on every untyped footprint (see the
    module docstring for the rules, in order). ``fronts`` from ``road_fronts`` (needed
    by the main-street rule; without it the rule is skipped)."""
    blds = sorted(buildings, key=lambda b: b.id)
    n = len(blds)
    cents = np.array([b.centroid for b in blds], dtype=np.float64).reshape(-1, 2)
    grid = _Grid(cents, 50.0)
    # Land-use areas, smallest first (the most specific area wins), campuses included.
    sized = sorted(
        [(_ring_area(a.rings), a) for a in areas]
        + [(_ring_area(c.rings), LandUseArea(c.id, "campus", tuple(c.rings))) for c in campuses],
        key=lambda t: (t[0], t[1].id),
    )
    known = [b.type_class != "unknown" for b in blds]
    cls: list[str | None] = [None] * n
    reason: list[str | None] = [None] * n
    in_area = _areas_of(cents, sized)
    for i, b in enumerate(blds):
        if known[i]:
            in_area[i] = None
            continue
        named = preset.name_class(b.name)
        if named is not None:
            cls[i], reason[i] = named, "name"
    # Outbuildings: small footprints beside a house several times larger.
    ob = preset.outbuilding
    for i, b in enumerate(blds):
        if known[i] or cls[i] is not None or b.area_m2 >= ob.max_area_m2:
            continue
        best: tuple[float, str] | None = None
        for j in grid.near(*b.centroid, ob.near_m + 40.0):
            other = blds[j]
            if j == i or other.area_m2 < ob.ratio * b.area_m2:
                continue
            other_cls = other.type_class if known[j] else None
            if other_cls is not None and other_cls not in HOUSE_CLASSES:
                continue
            if other_cls is None and other.area_m2 >= 400.0:
                continue
            gap = _ring_gap(b.outer, other.outer)
            if gap <= ob.near_m and (best is None or (gap, other.id) < best):
                best = (gap, other.id)
        if best is not None:
            cls[i] = "garage" if b.area_m2 >= ob.garage_min_m2 else "shed"
            reason[i] = "outbuilding"
    # Land-use areas.
    for i, b in enumerate(blds):
        if known[i] or cls[i] is not None or in_area[i] is None:
            continue
        area = in_area[i]
        assert area is not None
        by_area = preset.class_by_area(area.kind, b.area_m2)
        if by_area is not None:
            cls[i], reason[i] = by_area, f"landuse:{area.kind}"

    def kind_of(j: int) -> str | None:
        c = blds[j].type_class if known[j] else cls[j]
        if c is None:
            return None
        if not known[j] and reason[j] == "outbuilding":
            return None
        return preset.groups.get(c)

    # Main street: outside land-use areas, fronting a main road among commercial uses.
    ms = preset.mainstreet
    if fronts is not None:
        for i, b in enumerate(blds):
            if known[i] or cls[i] is not None or in_area[i] is not None:
                continue
            f = fronts.get(b.id)
            if f is None or f.highway not in ms.roads or f.setback_m > ms.within_m:
                continue
            if b.area_m2 < ms.min_area_m2:
                continue
            near = [
                j
                for j in grid.near(*b.centroid, ms.radius_m)
                if j != i and kind_of(j) == "commercial"
            ]
            if len(near) >= ms.near:
                cls[i], reason[i] = ms.cls, "mainstreet"
    # Neighbours: the land use most typed neighbours vote for.
    nb = preset.neighbours
    votes_at: list[str | None] = [None] * n
    for i, b in enumerate(blds):
        if known[i] or cls[i] is not None or in_area[i] is not None:
            continue
        count: dict[str, int] = {}
        for j in grid.near(*b.centroid, nb.radius_m):
            if j == i:
                continue
            k = kind_of(j)
            if k is not None:
                count[k] = count.get(k, 0) + 1
        total = sum(count.values())
        if total < nb.min_votes:
            continue
        kind, top = max(sorted(count.items()), key=lambda t: t[1])
        if top / total >= nb.share and kind in preset.landuse:
            votes_at[i] = kind
    for i, b in enumerate(blds):
        vote = votes_at[i]
        if vote is not None:
            by_area = preset.class_by_area(vote, b.area_m2)
            if by_area is not None:
                cls[i], reason[i] = by_area, f"neighbours:{vote}"
    # The rest: the preset's own rows (``landuse rest``) for what no rule typed; a preset
    # without that line leaves them to the class by footprint area (``size``).
    for i, b in enumerate(blds):
        if known[i] or cls[i] is not None:
            continue
        by_area = preset.class_by_area(REST_KIND, b.area_m2)
        if by_area is not None:
            cls[i], reason[i] = by_area, "rest"
    out: list[Building] = []
    by_reason: dict[str, int] = {}
    by_class: dict[str, int] = {}
    for i, b in enumerate(blds):
        if known[i]:
            out.append(b)
            continue
        why = reason[i] or "size"
        by_reason[why] = by_reason.get(why, 0) + 1
        if cls[i] is not None:
            by_class[cls[i] or ""] = by_class.get(cls[i] or "", 0) + 1
        out.append(replace(b, inferred_class=cls[i], class_reason=why))
    order = {b.id: k for k, b in enumerate(buildings)}
    out.sort(key=lambda b: order[b.id])
    return ClassResult(tuple(out), dict(sorted(by_reason.items())), dict(sorted(by_class.items())))
