"""Mapped garages for safe houses: which mapped garage footprint belongs to a house, and
whether the stock hide-out box fits inside it (docs/spikes/46).

The rule, from tags and geometry only:

- a candidate is a mapped footprint (not machine-derived) tagged ``building=garage``,
  ``garages`` or ``carport`` (``GARAGE_TAGS``) whose centre is within ``REACH_M`` of the
  house's centre and not nearer to the outline of another dwelling
  (``DWELLING_CLASSES``) than to this house's: the garage of the house next door is not
  this house's (measured to the outlines, so a big house next door does not lose its
  garage to a small one whose centre happens to be nearer);
- its inside (the footprint's smallest enclosing rectangle less ``WALL_M`` each side)
  must take the stock box (width x depth, ``HouseRules.garage_width`` / ``garage_depth``)
  with its open side on a long enough side; a row of garages (``building=garages``)
  gives one bay, at the end nearest the house;
- the open side is the side of the rectangle that faces the nearest vehicle road, and a
  car must reach it: the road is within ``ACCESS_M`` of the middle of that side and the
  straight way to it crosses no other building.

Each house gets a ``GarageSupport`` fact (supported or not, the footprint's stable id,
the box, a plain reason when not), which the build writes into ``safehouses.json`` so
the app can let the user choose. Using the footprint as a drive-in building needs the
buildings stage to build it with an open front (not done yet: see docs/spikes/46); until
then the build keeps the pad beside the door as the garage.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np

from saearth.model.buildings import Building, point_in_ring

GARAGE_TAGS = frozenset({"garage", "garages", "carport"})
DWELLING_CLASSES = frozenset({"house", "terrace", "apartments", "farm"})
REACH_M = 35.0
"""Own choice: a house's own garage stands within this of the house (centre to centre)."""
WALL_M = 0.2
"""Wall thickness inside the footprint."""
ACCESS_M = 40.0
"""Own choice: the longest way from the garage's open side to a vehicle road."""
STEP_M = 1.0
NEARER_OTHER = "the garage building is nearer another house"
NONE_NEAR = "no garage or outbuilding beside the house"


OUTBUILDING_CLASSES = frozenset({"garage", "shed"})
OUTBUILDING_M2 = (36.0, 90.0)
"""Own choice: a detached outbuilding (class inferred by size and position) of this
floor area is a garage candidate: the stock box needs 5.4 x 6.9 m with its walls, and a
building over 90 m2 is more likely a barn or workshop than a house's garage."""


def is_outbuilding(b: Building) -> bool:
    """A small building beside a house, its class inferred by rule (by size and
    position); one sharing a wall with its house (an attached garage) counts too."""
    return (
        b.inferred_class in OUTBUILDING_CLASSES
        and OUTBUILDING_M2[0] <= b.area_m2 <= OUTBUILDING_M2[1]
    )


def _dwelling(b: Building) -> bool:
    return b.type_class in DWELLING_CLASSES or b.inferred_class in DWELLING_CLASSES


def is_mapped_garage(b: Building) -> bool:
    """Tagged as a garage in the map data: the raw ``building`` value, or the class the
    data gives (``type_class`` ``garage``; a class inferred by rule does not count)."""
    return b.building_tag in GARAGE_TAGS or b.type_class == "garage"


@dataclass(frozen=True)
class GarageSupport:
    supported: bool
    footprint: str | None
    """Stable id of the mapped garage footprint (None when none was found)."""
    reason: str | None
    """Why not, in plain words (None when supported)."""
    box: tuple[tuple[float, float], ...] = ()
    """The stock box's four ground corners inside the footprint: open side first
    (left, right as seen from outside), then the back (right, left)."""
    inside_m: tuple[float, float] | None = None
    """The footprint's inside (along the open side, deep)."""
    kind: str = "none"
    """``tagged`` (a mapped garage), ``outbuilding`` (a small detached building beside
    the house, by size), ``pad`` (a marked pad, set by the house planner) or ``none``."""
    shell: tuple[tuple[float, float], ...] = ()
    """The garage building's walls: the footprint's enclosing rectangle, open side first
    (left, right as seen from outside), then the back (right, left)."""

    def to_json(self) -> dict[str, Any]:
        return {
            "supported": self.supported,
            "kind": self.kind,
            "footprint": self.footprint,
            "reason": self.reason,
            "box": [list(p) for p in self.box],
            "inside_m": None if self.inside_m is None else list(self.inside_m),
        }


def _rect(ring: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Smallest enclosing rectangle by edge directions: centre, unit axis u (along the
    longer side), length along u, length along v."""
    best: tuple[float, np.ndarray, np.ndarray, float, float] | None = None
    pts = np.asarray(ring, dtype=np.float64)
    for a, b in zip(pts, np.roll(pts, -1, axis=0), strict=True):
        d = b - a
        n = math.hypot(*d)
        if n < 1e-6:
            continue
        u = d / n
        v = np.array([-u[1], u[0]])
        pu, pv = pts @ u, pts @ v
        lu, lv = float(pu.max() - pu.min()), float(pv.max() - pv.min())
        area = lu * lv
        centre = u * (pu.max() + pu.min()) / 2 + v * (pv.max() + pv.min()) / 2
        if best is None or area < best[0] - 1e-9:
            if lv > lu:
                u, v, lu, lv = v, -u, lv, lu
            best = (area, centre, u, lu, lv)
    if best is None:
        raise ValueError("degenerate footprint")
    return best[1], best[2], best[3], best[4]


def find_garage(
    house: Building,
    buildings: Sequence[Building],
    *,
    width: float,
    depth: float,
    road_near: Any,
    building_at: Any,
    taken: frozenset[str] = frozenset(),
) -> GarageSupport:
    """The garage support fact of one house: a tagged garage first, else a small
    detached outbuilding (``is_outbuilding``). ``road_near(x, y, reach)`` gives the
    nearest vehicle road as ``(edge, px, py, dist)`` or None; ``building_at(x, y)`` the
    id of a building at a point or None; ``taken``: footprints other houses use."""
    hx, hy = house.centroid
    dwellings = [
        o
        for o in buildings
        if o.id != house.id
        and _dwelling(o)
        and abs(o.centroid[0] - hx) < 2 * REACH_M
        and abs(o.centroid[1] - hy) < 2 * REACH_M
    ]
    last: GarageSupport | None = None
    for kind, test in (("tagged", _tagged), ("outbuilding", is_outbuilding)):
        cands = []
        for b in buildings:
            if b.id == house.id or b.id in taken or not test(b):
                continue
            d = math.hypot(b.centroid[0] - hx, b.centroid[1] - hy)
            if d <= REACH_M:
                cands.append((d, b.id, b))
        for _, _, g in sorted(cands, key=lambda t: (t[0], t[1])):
            gx, gy = g.centroid
            mine = outline_distance(house, gx, gy)
            if any(outline_distance(o, gx, gy) < mine for o in dwellings):
                last = last or GarageSupport(False, g.id, NEARER_OTHER)
                continue
            fact = _fit(g, house, width, depth, road_near, building_at)
            if fact.supported:
                return replace(fact, kind=kind)
            if last is None or last.reason == NEARER_OTHER:
                last = fact
    return last or GarageSupport(False, None, NONE_NEAR)


def outline_distance(b: Building, x: float, y: float) -> float:
    """Distance from a point to the building's outer outline (0 inside it)."""
    pts = np.asarray(b.outer, dtype=np.float64)
    a = pts
    d = np.roll(pts, -1, axis=0) - a
    t = ((x - a[:, 0]) * d[:, 0] + (y - a[:, 1]) * d[:, 1]) / np.maximum((d * d).sum(1), 1e-12)
    t = np.clip(t, 0.0, 1.0)
    dist = float(np.min(np.hypot(a[:, 0] + t * d[:, 0] - x, a[:, 1] + t * d[:, 1] - y)))
    return 0.0 if point_in_ring(x, y, pts) else dist


BOX_M = (5.0, 6.5)
"""The stock hide-out box (width, depth) the scan tests a house's own garage with; the
same numbers as the ``garage`` line of ``data/services/safe-houses.txt``."""


def has_own_garage(
    house: Building,
    buildings: Sequence[Building],
    grid: dict[tuple[int, int], list[int]],
    streets: Any,
) -> bool:
    """Whether the house has a garage of its own that takes the stock box (a tagged
    garage or an outbuilding beside it, ``find_garage``): for the service scan, which
    puts such houses first. ``grid``: ``poi_doors.buildings_index`` of ``buildings``;
    ``streets``: a ``poi_doors.StreetIndex``."""
    from saearth.generate.poi_doors import building_at

    hx, hy = house.centroid
    cell = 50.0
    reach = math.ceil(2 * REACH_M / cell) + 1
    gx, gy = math.floor(hx / cell), math.floor(hy / cell)
    idx: set[int] = set()
    for dx in range(-reach, reach + 1):
        for dy in range(-reach, reach + 1):
            idx.update(grid.get((gx + dx, gy + dy), ()))
    near = [buildings[i] for i in sorted(idx)]

    def at(x: float, y: float) -> str | None:
        hit = building_at(x, y, buildings, grid, 0.0)
        return None if hit is None else buildings[hit[0]].id

    fact = find_garage(
        house, near, width=BOX_M[0], depth=BOX_M[1], road_near=streets.nearest, building_at=at
    )
    return fact.supported


def _tagged(b: Building) -> bool:
    return not b.machine and is_mapped_garage(b)


def _fit(
    g: Building, house: Building, width: float, depth: float, road_near: Any, building_at: Any
) -> GarageSupport:
    centre, u, lu, lv = _rect(g.outer)
    v = np.array([-u[1], u[0]])
    iu, iv = lu - 2 * WALL_M, lv - 2 * WALL_M
    inside = (round(iu, 2), round(iv, 2))
    # The four sides: (outward normal, inside length along the side, inside depth
    # behind it, distance of the side from the centre).
    sides = [(v, iu, iv, lv / 2), (-v, iu, iv, lv / 2), (u, iv, iu, lu / 2), (-u, iv, iu, lu / 2)]
    best = None
    for normal, along, deep, half in sides:
        if along < width or deep < depth:
            continue
        mid = centre + normal * half
        near = road_near(float(mid[0]), float(mid[1]), ACCESS_M)
        if near is None:
            continue
        _, px, py, dist = near
        if (np.array([px, py]) - mid) @ normal <= 0:
            continue  # the road is behind this side
        blocked = False
        steps = max(1, int(dist / STEP_M))
        for k in range(1, steps):
            q = mid + (np.array([px, py]) - mid) * (k / steps)
            hit = building_at(float(q[0]), float(q[1]))
            if hit is not None and hit != g.id:
                blocked = True
                break
        if blocked:
            continue
        if best is None or dist < best[0]:
            best = (dist, normal, along, deep, mid)
    if best is None:
        fits = any(a >= width and dd >= depth for _, a, dd, _ in sides)
        why = (
            "no car access to its open side"
            if fits
            else (
                f"footprint too small ({inside[0]:.1f} x {inside[1]:.1f} m inside, the box "
                f"needs {width:.1f} x {depth:.1f} m)"
            )
        )
        return GarageSupport(False, g.id, why, inside_m=inside)
    _, normal, along, _, mid = best
    side = np.array([-normal[1], normal[0]])  # along the open side
    inward = -normal
    face = mid + inward * WALL_M
    # One bay: at the end of the open side nearest the house.
    hx, hy = house.centroid
    to_house = (np.array([hx, hy]) - face) @ side
    end = 1.0 if to_house >= 0 else -1.0
    a = face + side * end * (along / 2)  # the inside corner at that end
    b = a - side * end * width
    # Left and right as seen from outside, facing the garage (looking along inward).
    cross = inward[0] * (b - a)[1] - inward[1] * (b - a)[0]
    left, right = (a, b) if cross < 0 else (b, a)
    back_r, back_l = right + inward * depth, left + inward * depth
    box = tuple(
        (round(float(p[0]), 3), round(float(p[1]), 3)) for p in (left, right, back_r, back_l)
    )
    # The walls: the enclosing rectangle, open side first, in the same handedness.
    along_v = abs(float(normal @ v)) > 0.5  # the open side runs along u
    span = (lu if along_v else lv) / 2  # half the open side
    far = lv if along_v else lu  # depth of the building
    o_l, o_r = mid - side * span, mid + side * span
    if np.linalg.norm(o_l - left) > np.linalg.norm(o_r - left):
        o_l, o_r = o_r, o_l
    shell = tuple(
        (round(float(p[0]), 3), round(float(p[1]), 3))
        for p in (o_l, o_r, o_r + inward * far, o_l + inward * far)
    )
    return GarageSupport(True, g.id, None, box, inside, shell=shell)
