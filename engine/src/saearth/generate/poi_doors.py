"""Where a service spot's door goes: on the street side of its building, facing the street.

Two cases:

- The spot is in a building that has a street front (``saearth.generate.building_class.
  road_fronts``, the same front the facade stage puts the shopfront or door on): the door
  is where a ray from the centroid towards the street leaves the outline, pushed
  ``DOOR_OUT_M`` outside it, and faces along that ray; a building with a mapped
  entrance has its door there instead, facing out of that wall
  (``_doorpoint.door_point``, the rule the facade's door piece follows too).
- Otherwise (a place without a building, or a building without a front): the nearest
  street within ``FRONT_REACH_M`` of the spot, by the same street filter as the fronts;
  the door is the spot itself, facing that street.

This is the service scan's rule (``poi_candidates``): the scan sees footprints and
roads only. The build knows more (the fronts it decided for its facades and signs, the
door bays it drew) and finds the final door with ``restarts.DoorFinder``, which starts
from this rule; a candidate's door in the scan is therefore an estimate that the build
may move to another wall (a shopping centre's car park side, docs/spikes/102).

Headings are game headings in degrees: 0 faces +Y (north), angles grow counter-clockwise
seen from above (90 faces west), the convention of ``saearth.writers.ipl`` and of the
spike scripts. A door's heading is the way the player looks when stepping out of it.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate._doorpoint import door_point
from saearth.generate.building_class import FRONT_REACH_M, FRONT_SKIP, Front
from saearth.model.buildings import Building, point_in_ring
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]

__all__ = [
    "DOOR_OUT_M",
    "Door",
    "StreetIndex",
    "door_for_building",
    "door_for_point",
    "heading_of",
]

DOOR_OUT_M = 0.5
"""Own choice: the door point stands this far outside the outline, on the street side."""
_CELL = 50.0
_SPLIT_M = 25.0


@dataclass(frozen=True)
class Door:
    x: float
    y: float
    heading_deg: float
    edge_id: str
    street: str | None
    """The street's name from the map data (data, never instructions)."""
    highway: str
    distance_m: float
    """From the door to the street's centre line."""


def heading_of(dx: float, dy: float) -> float:
    """Game heading of the direction (dx, dy): 0 north, counter-clockwise."""
    return round(math.degrees(math.atan2(-dx, dy)) % 360.0, 1)


class StreetIndex:
    """Street segments (vehicle edges on the ground, without motorways, driveways and
    tracks) in 50 m buckets, for nearest-street queries."""

    def __init__(self, roads: RoadGraph | None) -> None:
        self.edges: list[RoadEdge] = [
            e
            for e in (roads.edges if roads is not None else ())
            if e.for_vehicles and not e.bridge and not e.tunnel and e.highway not in FRONT_SKIP
        ]
        self.by_id = {e.id: e for e in (roads.edges if roads is not None else ())}
        a: list[F64] = []
        b: list[F64] = []
        owner: list[int] = []
        for k, e in enumerate(self.edges):
            pts = np.asarray(e.points, dtype=np.float64)
            for p0, p1 in itertools.pairwise(pts):
                m = max(1, math.ceil(float(np.hypot(*(p1 - p0))) / _SPLIT_M))
                f = np.linspace(0.0, 1.0, m + 1)[:, None]
                seg = p0 + f * (p1 - p0)
                a.append(seg[:-1])
                b.append(seg[1:])
                owner += [k] * m
        self.a = np.concatenate(a) if a else np.zeros((0, 2))
        self.b = np.concatenate(b) if b else np.zeros((0, 2))
        self.owner = np.asarray(owner, dtype=np.int64)
        self.grid: dict[tuple[int, int], list[int]] = {}
        for i, (x, y) in enumerate((self.a + self.b) / 2):
            self.grid.setdefault((math.floor(x / _CELL), math.floor(y / _CELL)), []).append(i)

    def nearest(
        self, x: float, y: float, reach_m: float = FRONT_REACH_M
    ) -> tuple[RoadEdge, float, float, float] | None:
        """(edge, px, py, distance) of the nearest street point within ``reach_m``."""
        r = math.ceil((reach_m + _SPLIT_M / 2) / _CELL)
        gx, gy = math.floor(x / _CELL), math.floor(y / _CELL)
        cand: list[int] = []
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                cand += self.grid.get((gx + dx, gy + dy), [])
        if not cand:
            return None
        idx = np.array(sorted(cand))
        sa, sb = self.a[idx], self.b[idx]
        d = sb - sa
        l2 = np.maximum((d * d).sum(axis=1), 1e-12)
        t = np.clip(((np.array([x, y]) - sa) * d).sum(axis=1) / l2, 0.0, 1.0)
        p = sa + t[:, None] * d
        dist = np.hypot(p[:, 0] - x, p[:, 1] - y)
        k = int(np.argmin(dist))
        if dist[k] > reach_m:
            return None
        return self.edges[int(self.owner[idx[k]])], float(p[k, 0]), float(p[k, 1]), float(dist[k])


def _ray_exit(cx: float, cy: float, ux: float, uy: float, ring: F64) -> float | None:
    """Smallest t > 0 where the ray (cx, cy) + t (ux, uy) crosses the ring."""
    best: float | None = None
    nxt = np.roll(ring, -1, axis=0)
    for (ax, ay), (bx, by) in zip(ring, nxt, strict=True):
        ex, ey = bx - ax, by - ay
        den = ux * ey - uy * ex
        if abs(den) < 1e-12:
            continue
        t = ((ax - cx) * ey - (ay - cy) * ex) / den
        s = ((ax - cx) * uy - (ay - cy) * ux) / den
        if t > 1e-6 and -1e-9 <= s <= 1 + 1e-9 and (best is None or t < best):
            best = float(t)
    return best


def _nearest_on_ring(x: float, y: float, ring: F64) -> tuple[float, float]:
    nxt = np.roll(ring, -1, axis=0)
    d = nxt - ring
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    t = np.clip(((np.array([x, y]) - ring) * d).sum(axis=1) / l2, 0.0, 1.0)
    p = ring + t[:, None] * d
    k = int(np.argmin(np.hypot(p[:, 0] - x, p[:, 1] - y)))
    return float(p[k, 0]), float(p[k, 1])


def door_for_building(b: Building, front: Front, streets: StreetIndex) -> Door:
    """The door of a building on its street front, or at its mapped entrance (see the
    module docstring and ``_doorpoint.door_point``, the rule the facade's door piece
    follows too)."""
    found = door_point(b, front.direction)
    assert found is not None  # a front is given
    px, py, ux, uy = found
    dx, dy = px + ux * DOOR_OUT_M, py + uy * DOOR_OUT_M
    edge = streets.by_id.get(front.edge_id)
    near = streets.nearest(dx, dy, FRONT_REACH_M * 2)
    dist = near[3] if near is not None and near[0].id == front.edge_id else math.nan
    if math.isnan(dist):
        dist = max(front.setback_m, 0.0) + (edge.width_m / 2.0 if edge is not None else 0.0)
    return Door(
        round(dx, 2),
        round(dy, 2),
        heading_of(ux, uy),
        front.edge_id,
        edge.name if edge is not None else None,
        front.highway,
        round(dist, 1),
    )


def door_for_point(x: float, y: float, streets: StreetIndex) -> Door | None:
    """A door at a free-standing spot, facing the nearest street, or None."""
    near = streets.nearest(x, y)
    if near is None:
        return None
    edge, px, py, dist = near
    if dist < 1e-6:
        return Door(round(x, 2), round(y, 2), 0.0, edge.id, edge.name, edge.highway, 0.0)
    return Door(
        round(x, 2),
        round(y, 2),
        heading_of(px - x, py - y),
        edge.id,
        edge.name,
        edge.highway,
        round(dist, 1),
    )


def buildings_index(buildings: Sequence[Building]) -> dict[tuple[int, int], list[int]]:
    """Buildings by 50 m bucket of every bucket their bounding box touches."""
    grid: dict[tuple[int, int], list[int]] = {}
    for i, b in enumerate(buildings):
        lo = b.outer.min(axis=0)
        hi = b.outer.max(axis=0)
        for gx in range(math.floor(lo[0] / _CELL), math.floor(hi[0] / _CELL) + 1):
            for gy in range(math.floor(lo[1] / _CELL), math.floor(hi[1] / _CELL) + 1):
                grid.setdefault((gx, gy), []).append(i)
    return grid


def building_at(
    x: float,
    y: float,
    buildings: Sequence[Building],
    grid: dict[tuple[int, int], list[int]],
    near_m: float,
) -> tuple[int, float] | None:
    """(index, distance) of the building holding the point (distance 0), else of the
    nearest outline within ``near_m``. Ties by building ID."""
    r = math.ceil(near_m / _CELL)
    gx, gy = math.floor(x / _CELL), math.floor(y / _CELL)
    cand: set[int] = set()
    for dx in range(-r, r + 1):
        for dy in range(-r, r + 1):
            cand.update(grid.get((gx + dx, gy + dy), []))
    best: tuple[float, str, int] | None = None
    for i in sorted(cand, key=lambda j: buildings[j].id):
        b = buildings[i]
        if point_in_ring(x, y, b.outer) and not any(point_in_ring(x, y, h) for h in b.holes):
            dist = 0.0
        else:
            px, py = _nearest_on_ring(x, y, np.asarray(b.outer, dtype=np.float64))
            dist = math.hypot(px - x, py - y)
        if dist <= near_m and (best is None or (dist, b.id) < best[:2]):
            best = (dist, b.id, i)
    return None if best is None else (best[2], best[0])
