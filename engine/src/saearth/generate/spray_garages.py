"""A stock garage building (the Pay 'n' Spray) standing in at a garage pick.

The stock game builds a Pay 'n' Spray from a few models (a shed, its inner shell and a
garage door that the game opens and closes) placed around a garage box (IPL ``grge``).
The build reads that set from the user's own install (the stock garage line and the
stock placements of the named models, ``StockGarageSet.from_placements``) and this
module places a copy of it at each pick, by this rule:

- The set's own frame: origin in the middle of the box side that holds the door, at
  the box floor; ``y`` points into the garage, ``x`` along the door side.
- At a pick the door finder (``saearth.generate.restarts.DoorFinder``) gives the street
  front of the picked footprint (on the build's own footprints and roads). The set
  goes with its door side on that front wall, facing the street, centred on the door,
  else shifted along the facade by up to ``MAX_SHIFT_M`` in ``SHIFT_STEP_M`` steps.
- The set **replaces** the picked footprint (its extrusion is left out) only when that
  footprint is at most ``REPLACE_MAX_FACTOR`` times the set's own: a stock body shop
  does not stand in for a supermarket (docs/spikes/50: a 21,653 m2 strip of shops
  disappeared behind the 164 m2 set, its name boards left floating). A larger
  footprint keeps its building and the pick is unplaced (the forecourt box, below).
  The name boards of a replaced footprint's business hang on the set's own walls
  (``saearth.generate.model_walls``, docs/spikes/102).
- It must keep
  ``CLEAR_M`` from every other footprint, ``KERB_M`` from every carriageway, stay in
  the core, and leave an approach as wide as its box clear of other footprints from
  the street to the door. The first position that passes wins.
- Floor: the ground at the door. The ground under the set and under the first
  ``APPROACH_LEVEL_M`` in front of its door is levelled to it by whole terrain cells
  (``level_pads``), since every terrain triangle there must lie at the floor for a car
  to drive in: levelling only the grid nodes inside the outline left Lock Haven's
  Flemington garage 0.96 m above the ground at its door, with nodes 12.5 m apart and a
  lower node beside the door untouched (docs/spikes/79). Where the ground under all
  that rises more than ``standin_pad.PAD_RELIEF_MAX_M`` the set is not used
  (``too_steep``); a step still left at the door (a node kept by a carriageway) is
  measured (``door_steps``) and listed in the findings.
- A pick with no footprint but a street in front (the door finder placed a door there)
  takes the set on open ground, facing the street, under the same clearances.
- A pick that cannot take the set (no street front, no clear position) is returned as
  unplaced with the reason; the caller falls back to the forecourt box
  (``saearth.generate.shop_doors.plan_garages``) and lists it in the findings.

Pure geometry, deterministic (picks in order, shifts in a fixed order).
"""

from __future__ import annotations

import dataclasses
import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import ground_extremes
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.building_class import Front
from saearth.generate.poi_doors import DOOR_OUT_M, buildings_index
from saearth.generate.poi_selection import Pick
from saearth.generate.restarts import DoorFinder
from saearth.generate.shop_doors import GarageRule
from saearth.generate.standin_pad import PAD_RELIEF_MAX_M, pad_nodes
from saearth.model.buildings import Building, point_in_ring
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "APPROACH_LEVEL_M",
    "CLEAR_M",
    "DOOR_STEP_MAX_M",
    "KERB_M",
    "MAX_SHIFT_M",
    "REPLACE_MAX_FACTOR",
    "SHIFT_STEP_M",
    "SetModel",
    "SprayPads",
    "SprayPlacement",
    "StockGarageSet",
    "door_steps",
    "level_pads",
    "pad_rings",
    "place_garage_sets",
    "too_steep",
]

F64 = NDArray[np.float64]
Ground = Callable[[float, float], float]

CLEAR_M = 0.5
"""Own choice: gap kept to every other footprint."""
KERB_M = 1.0
"""Own choice: gap kept to every carriageway edge."""
MAX_SHIFT_M = 6.0
SHIFT_STEP_M = 2.0
"""Own choice: how far the set may slide along the facade to find room."""
MIN_APPROACH_M = 3.0
"""Own choice: at least this much open ground between the street and the door."""
APPROACH_LEVEL_M = 3.0
"""Own choice: how far in front of the door, across the approach's width, the ground is
levelled to the garage floor (with every terrain cell that touches it)."""
DOOR_STEP_MAX_M = 0.25
"""Own choice: a larger height difference between the floor and the ground in the
first ``DOOR_STEP_DEPTH_M`` in front of the door is listed as a finding; a car drives
over a kerb about this high."""
DOOR_STEP_DEPTH_M = 2.0
"""How far out from the door the step is measured."""
REPLACE_MAX_FACTOR = 4.0
"""Own choice: the largest footprint the set replaces, as a multiple of the set's own
footprint. The picked body shops of five test maps measured 0.7 to 3.8 times it; the
next ones up were 7 to 132 times (a school annex, warehouses, a supermarket). The stock
exteriors of the business services use the same factor
(``saearth.generate.business.place_exteriors``, docs/spikes/102)."""


@dataclass(frozen=True)
class SetModel:
    name: str
    x: float
    y: float
    z: float
    """In the set's frame (metres; z above the box floor)."""
    heading_deg: float
    """Rotation about Z relative to the set's frame (counter-clockwise)."""


@dataclass(frozen=True)
class StockGarageSet:
    """A stock garage in its own frame (see the module docstring)."""

    models: tuple[SetModel, ...]
    box: tuple[tuple[float, float], tuple[float, float], tuple[float, float]]
    """The ``grge`` corners (x1, y1), (front_x, front_y), (x2, y2) in the set frame."""
    box_height: float
    footprint: tuple[float, float, float, float]
    """(xmin, xmax, ymin, ymax) of all the models' collision boxes in the set frame."""
    door_width: float
    """Length of the box side that holds the door."""
    stop: tuple[float, float, float] | None = None
    """Where a car stops inside the box, in the set frame (z above the box floor):
    the stock stop point of the stock garage, when the stock script has one in its box
    (the mod garages, ``saearth.scm.modshops``)."""
    top: float | None = None
    """The highest point of the models' collision boxes above the box floor (where a
    sign on the set's roof stands, ``garage_signs.set_front``); None when unknown."""
    textures: tuple[str, ...] = ()
    """The textures the set's models draw (lower case, from the user's own files): a
    set that draws its kind's sign itself takes no second one."""
    roof_front: tuple[float, float] | None = None
    """(frame y, height above the box floor) of the front edge of the set's roof over
    its door, measured on the models' own triangles (``roof_front_edge``); None when
    not measured (a sign then stands on ``top`` at the frontmost ``footprint``)."""

    @classmethod
    def from_placements(
        cls,
        box: Sequence[float],
        placements: Sequence[tuple[str, float, float, float, float]],
        bboxes: Mapping[str, Sequence[float]],
        door: str,
        stops: Sequence[tuple[float, float, float]] = (),
    ) -> StockGarageSet:
        """``box``: the stock grge numbers (x1, y1, z1, front_x, front_y, x2, y2, z2);
        ``placements``: (model, x, y, z, heading degrees) in world coordinates;
        ``bboxes``: model -> (xmin, ymin, zmin, xmax, ymax, zmax) of its collision;
        ``door``: the name of the door model (which box side it is on decides the
        frame); ``stops``: stock stop points (world coordinates), the first one inside
        the box (within 1 m of its floor) becomes ``stop``."""
        x1, y1, z1, fx, fy, x2, y2, z2 = (float(v) for v in box)
        p1 = np.array([x1, y1])
        a = np.array([fx, fy]) - p1
        b = np.array([x2, y2]) - p1
        corners = [p1, p1 + a, p1 + a + b, p1 + b]
        sides = [(corners[k], corners[(k + 1) % 4]) for k in range(4)]
        doors = [p for p in placements if p[0].lower() == door.lower()]
        if not doors:
            raise ValueError(f"the door model {door} is not among the placements")
        dpt = np.array(doors[0][1:3])

        def dist(s: tuple[F64, F64]) -> float:
            p, q = s
            t = float(np.clip(np.dot(dpt - p, q - p) / max(np.dot(q - p, q - p), 1e-9), 0, 1))
            return float(np.hypot(*(p + t * (q - p) - dpt)))

        side = min(sides, key=dist)
        origin = (side[0] + side[1]) / 2
        centre = p1 + (a + b) / 2
        along = side[1] - side[0]
        width = float(np.hypot(*along))
        xs = along / width
        ys = np.array([-xs[1], xs[0]])
        if np.dot(centre - origin, ys) < 0:
            ys = -ys
            xs = -xs
        frame_deg = math.degrees(math.atan2(ys[1], ys[0])) - 90.0

        def local(p: F64) -> tuple[float, float]:
            d = p - origin
            return round(float(d @ xs), 4), round(float(d @ ys), 4)

        models = []
        xmin = ymin = math.inf
        xmax = ymax = -math.inf
        top = -math.inf
        for name, x, y, z, heading in placements:
            lx, ly = local(np.array([x, y]))
            lh = (heading - frame_deg) % 360.0
            models.append(SetModel(name, lx, ly, round(z - z1, 4), round(lh, 3)))
            bb = bboxes.get(name) or bboxes.get(name.lower())
            if bb is None:
                continue
            top = max(top, z - z1 + float(bb[5]))
            c, s_ = math.cos(math.radians(lh)), math.sin(math.radians(lh))
            for bx in (bb[0], bb[3]):
                for by in (bb[1], bb[4]):
                    px, py = lx + c * bx - s_ * by, ly + s_ * bx + c * by
                    xmin, xmax = min(xmin, px), max(xmax, px)
                    ymin, ymax = min(ymin, py), max(ymax, py)
        box_local = (local(p1), local(p1 + a), local(p1 + b))
        stop = None
        for sx, sy, sz in stops:
            d = np.array([sx, sy]) - p1
            ta = float(d @ a) / max(float(a @ a), 1e-9)
            tb = float(d @ b) / max(float(b @ b), 1e-9)
            if 0.0 <= ta <= 1.0 and 0.0 <= tb <= 1.0 and -1.0 <= sz - z1 <= 1.0:
                lx, ly = local(np.array([sx, sy]))
                stop = (lx, ly, round(sz - z1, 4))
                break
        return cls(
            tuple(models),
            box_local,
            round(z2 - z1, 4),
            (round(xmin, 3), round(xmax, 3), round(ymin, 3), round(ymax, 3)),
            round(width, 3),
            stop,
            round(top, 4) if math.isfinite(top) else None,
        )

    def renamed(self, swap: Sequence[tuple[str, str]]) -> StockGarageSet:
        """The set with each model named first in a pair drawn as the second, in the
        same place (``GarageRule.swap``)."""
        names = {a.lower(): b for a, b in swap}
        return dataclasses.replace(
            self,
            models=tuple(
                dataclasses.replace(m, name=names.get(m.name.lower(), m.name)) for m in self.models
            ),
        )


def roof_front_edge(
    points: NDArray[np.float64], door_half: float, tol: float = 0.05
) -> tuple[float, float] | None:
    """(y, z) of the front edge of a set's roof over its door, from the vertices of its
    models other than the door (set frame: x along the door side, y into the garage, z
    above the box floor): of the vertices within ``door_half`` of the door's middle,
    the highest ones, and of those the frontmost. None without such vertices."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 3)
    pts = pts[np.abs(pts[:, 0]) <= door_half + tol]
    if not len(pts):
        return None
    z = float(pts[:, 2].max())
    y = float(pts[pts[:, 2] >= z - tol, 1].min())
    return round(y, 4), round(z, 4)


@dataclass(frozen=True)
class SprayPlacement:
    pick_id: str
    service: str
    building: str | None
    """The footprint the set replaces."""
    x: float
    y: float
    """The set's origin (middle of the door side, on the front wall)."""
    heading_deg: float
    """Rotation of the set frame: the direction into the garage is this heading + 180,
    the door faces this heading (game convention, 0 north, counter-clockwise)."""
    floor_z: float
    shift_m: float
    footprint: tuple[tuple[float, float], ...]
    """The set's outline in world coordinates (four corners)."""
    approach: tuple[tuple[float, float], tuple[float, float]]
    """From the street end of the approach to the back of the set (centre line)."""
    approach_width: float
    stock: StockGarageSet | None = None
    """The set placed here, when the build places more than one kind of set (one per
    garage line with ``stock=``); None: the build's one set."""
    rule: GarageRule | None = None
    """The garage line of the pick (its type, icon and kind)."""

    def to_world(self, lx: float, ly: float) -> tuple[float, float]:
        h = math.radians(self.heading_deg)
        # Set frame: y into the garage = opposite the facing direction.
        ux, uy = -math.sin(h), math.cos(h)  # facing (out of the door)
        xs = (-uy, ux)
        ys = (-ux, -uy)
        return (self.x + xs[0] * lx + ys[0] * ly, self.y + xs[1] * lx + ys[1] * ly)

    def model_heading(self, local_heading: float) -> float:
        """World heading of a model with ``local_heading`` in the set frame."""
        # The set frame's y axis points at heading + 180; a frame with y north has
        # heading 0, so the frame is turned by heading + 180.
        return (local_heading + self.heading_deg + 180.0) % 360.0


def _rect(
    ox: float, oy: float, ux: float, uy: float, x0: float, x1: float, y0: float, y1: float
) -> F64:
    """Corners of the frame rectangle [x0, x1] x [y0, y1]; frame y = -u (into the
    building), x = y turned clockwise by 90 degrees (as in the stock set's frame)."""
    xs = np.array([-uy, ux])
    ys = np.array([-ux, -uy])
    o = np.array([ox, oy])
    return np.array([o + xs * x + ys * y for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])


def _segments_cross(p: F64, q: F64, r: F64, s: F64) -> bool:
    def orient(a: F64, b: F64, c: F64) -> float:
        return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

    d1, d2 = orient(r, s, p), orient(r, s, q)
    d3, d4 = orient(p, q, r), orient(p, q, s)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def _overlaps(poly: F64, ring: F64, gap: float) -> bool:
    """Does the convex ``poly`` (grown by ``gap``) meet the ring?"""
    centre = poly.mean(axis=0)
    grown = centre + (poly - centre) * (1.0 + gap / max(float(np.hypot(*(poly[0] - centre))), 1e-6))
    for p in ring:
        if _inside_convex(grown, p):
            return True
    for p in grown:
        if point_in_ring(float(p[0]), float(p[1]), ring):
            return True
    n, m = len(grown), len(ring)
    for i in range(n):
        for j in range(m):
            if _segments_cross(grown[i], grown[(i + 1) % n], ring[j], ring[(j + 1) % m]):
                return True
    return False


def _inside_convex(poly: F64, p: F64) -> bool:
    sign = 0.0
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        c = (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])
        if c != 0:
            if sign == 0:
                sign = c
            elif (c > 0) != (sign > 0):
                return False
    return True


def _road_clear(poly: F64, edges: Sequence[RoadEdge], kerb: float) -> bool:
    """Every carriageway edge keeps ``kerb`` metres from the polygon (sampled)."""
    pts = [poly]
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        k = max(math.ceil(float(np.hypot(*(b - a)))), 1)
        pts.append(a + np.linspace(0, 1, k + 1)[:, None] * (b - a))
    sample = np.concatenate(pts)
    for e in edges:
        line = np.asarray(e.points, dtype=np.float64)
        for p0, p1 in itertools.pairwise(line):
            d = p1 - p0
            l2 = max(float(d @ d), 1e-12)
            t = np.clip(((sample - p0) @ d) / l2, 0.0, 1.0)
            near = p0 + t[:, None] * d
            dist = np.hypot(*(sample - near).T)
            if float(dist.min()) < e.width_m / 2.0 + kerb:
                return False
        for p in line:
            if _inside_convex(poly, p):
                return False
    return True


def place_garage_sets(
    picks: Sequence[Pick],
    stock: StockGarageSet,
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    ground: Ground,
    *,
    services: Sequence[str] = ("pay_n_spray",),
    extent: tuple[float, float] = (-3000.0, 3000.0),
    fronts: Mapping[str, Front] | None = None,
    sets: Mapping[str, tuple[StockGarageSet, GarageRule]] | None = None,
) -> tuple[tuple[SprayPlacement, ...], tuple[tuple[str, str], ...]]:
    """(placements, unplaced (pick id, reason)) for the picks of ``services``.
    ``sets``: pick ID -> (set, garage line) for picks that take another set than
    ``stock`` (the mod garages' kinds); every set placed keeps clear of the others.
    ``fronts``: the build's decided fronts (``restarts.DoorFinder``): the set's door is
    on the front the business's facade and boards would be on. A door on such a front
    with no carriageway straight out of it (a car park side) has no approach to drive:
    the set is not placed there, and the pick takes a bay."""
    finder = DoorFinder(buildings, roads, fronts)
    grid = buildings_index(buildings)
    lanes = [e for e in (roads.edges if roads is not None else ()) if e.for_vehicles]
    by_id = {b.id: b for b in buildings}
    out: list[SprayPlacement] = []
    unplaced: list[tuple[str, str]] = []
    taken: list[F64] = []
    for p in picks:
        if p.service not in services:
            continue
        own, rule = (sets or {}).get(p.id, (None, None))
        st = own if own is not None else stock
        xmin, xmax, ymin, ymax = st.footprint
        half_w = max(abs(xmin), abs(xmax))
        set_area = (xmax - xmin) * (ymax - ymin)
        found, _ = finder.find(p)
        if found is None:
            unplaced.append((p.id, "no street front at the pick"))
            continue
        target = by_id.get(found.building) if found.building is not None else None
        if target is not None and target.area_m2 > REPLACE_MAX_FACTOR * set_area:
            unplaced.append(
                (
                    p.id,
                    f"its building ({target.area_m2:.0f} m2) is {target.area_m2 / set_area:.0f} "
                    f"times the stock garage; the building stays",
                )
            )
            continue
        # A pick with no footprint (the door finder placed a door facing the street):
        # the set stands on open ground there, under the same clearances, and replaces
        # nothing (docs/spikes/22-junction-mouths.md).
        door = found.door
        if not door.edge_id:
            unplaced.append((p.id, "no street straight out of its front"))
            continue
        h = math.radians(door.heading_deg)
        ux, uy = -math.sin(h), math.cos(h)
        wall = (door.x - ux * DOOR_OUT_M, door.y - uy * DOOR_OUT_M)
        edge = finder.streets.by_id.get(door.edge_id)
        half_road = edge.width_m / 2.0 if edge is not None else 0.0
        approach_len = door.distance_m - half_road + DOOR_OUT_M
        if approach_len < MIN_APPROACH_M:
            unplaced.append((p.id, f"{approach_len:.1f} m between the street and the front"))
            continue
        shifts = [0.0]
        k = SHIFT_STEP_M
        while k <= MAX_SHIFT_M + 1e-9:
            shifts += [k, -k]
            k += SHIFT_STEP_M
        reason = "no position clear of the neighbours and the roads"
        chosen = None
        for s in shifts:
            ox, oy = wall[0] + uy * s, wall[1] - ux * s
            poly = _rect(ox, oy, ux, uy, xmin, xmax, ymin, ymax)
            if not (np.all(poly >= extent[0]) and np.all(poly <= extent[1])):
                reason = "the set would leave the map"
                continue
            approach = _rect(ox, oy, ux, uy, -half_w, half_w, -approach_len, 0.0)
            near_ids: set[int] = set()
            for q in np.vstack([poly, approach]):
                gx, gy = math.floor(q[0] / 50.0), math.floor(q[1] / 50.0)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        near_ids.update(grid.get((gx + dx, gy + dy), []))
            blocked = False
            for i in sorted(near_ids):
                b = buildings[i]
                if b.id == found.building:
                    continue
                ring = np.asarray(b.outer, dtype=np.float64)
                if _overlaps(poly, ring, CLEAR_M) or _overlaps(approach, ring, 0.0):
                    blocked = True
                    break
            if blocked:
                reason = "a neighbouring building is in the way"
                continue
            if any(_overlaps(poly, t, CLEAR_M) for t in taken):
                reason = "another garage is in the way"
                continue
            if not _road_clear(poly, lanes, KERB_M):
                reason = "a carriageway is in the way"
                continue
            chosen = (s, ox, oy, poly)
            break
        if chosen is None:
            unplaced.append((p.id, reason))
            continue
        s, ox, oy, poly = chosen
        taken.append(poly)
        street_end = (ox + ux * approach_len, oy + uy * approach_len)
        back = (ox - ux * ymax, oy - uy * ymax)
        out.append(
            SprayPlacement(
                p.id,
                p.service,
                found.building,
                round(ox, 3),
                round(oy, 3),
                door.heading_deg,
                round(float(ground(ox, oy)), 3),
                s,
                tuple((round(float(x), 3), round(float(y), 3)) for x, y in poly),
                (
                    (round(street_end[0], 3), round(street_end[1], 3)),
                    (round(back[0], 3), round(back[1], 3)),
                ),
                round(2 * half_w, 3),
                own,
                rule,
            )
        )
    return tuple(out), tuple(unplaced)


def _out(g: SprayPlacement) -> F64:
    """Unit vector out of the door, towards the street."""
    h = math.radians(g.heading_deg)
    return np.array([-math.sin(h), math.cos(h)])


def pad_rings(g: SprayPlacement) -> tuple[F64, F64]:
    """The ground a set needs level: its outline, and the strip in front of its door
    (``APPROACH_LEVEL_M`` deep, as wide as its approach); counter-clockwise rings."""
    foot = np.asarray(g.footprint, dtype=np.float64)
    u = _out(g)
    p = np.array([u[1], -u[0]])
    o = np.array([g.x, g.y])
    hw = g.approach_width / 2.0
    strip = np.array(
        [
            o - p * hw,
            o - p * hw + u * APPROACH_LEVEL_M,
            o + p * hw + u * APPROACH_LEVEL_M,
            o + p * hw,
        ]
    )
    rings = []
    for ring in (foot, strip):
        x, y = ring[:, 0], ring[:, 1]
        area2 = float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
        rings.append(ring if area2 > 0 else ring[::-1].copy())
    return rings[0], rings[1]


def too_steep(
    heights: NDArray[np.floating],
    spec: GridSpec,
    placed: Sequence[SprayPlacement],
    limit_m: float = PAD_RELIEF_MAX_M,
) -> tuple[tuple[SprayPlacement, ...], tuple[tuple[str, str], ...]]:
    """(placements that stay, (pick ID, reason) of those whose ground under the set and
    in front of its door rises more than ``limit_m``), as for the stock stand-ins
    (docs/spikes/54): levelling more would cut or fill too much."""
    keep: list[SprayPlacement] = []
    out: list[tuple[str, str]] = []
    for g in placed:
        lows, highs = zip(
            *(ground_extremes((ring,), heights, spec) for ring in pad_rings(g)), strict=True
        )
        rise = max(highs) - min(lows)
        if rise > limit_m:
            out.append(
                (
                    g.pick_id,
                    f"the ground under it and its door rises {rise:.1f} m (limit {limit_m:g} m)",
                )
            )
        else:
            keep.append(g)
    return tuple(keep), tuple(out)


@dataclass(frozen=True)
class SprayPads:
    changed: int
    """Grid nodes moved."""
    nodes: frozenset[tuple[int, int]]
    """(row, col) of every node set to a floor: later grading leaves them."""
    kept: int
    """Pad nodes left alone (near a carriageway)."""


def level_pads(
    heights: NDArray[np.floating],
    spec: GridSpec,
    placed: Sequence[SprayPlacement],
    keep: Callable[[F64], NDArray[np.bool_]] | None = None,
) -> SprayPads:
    """Set every grid node of every terrain cell under each set and under the strip in
    front of its door (``pad_rings``) to the set's floor, in place; ``keep(points)``
    marks nodes that must not move (near a carriageway). Sets in the given order."""
    changed = 0
    kept = 0
    done: set[tuple[int, int]] = set()
    for g in placed:
        nodes = sorted({n for ring in pad_rings(g) for n in pad_nodes(ring, spec)})
        if not nodes:
            continue
        pts = np.array([[spec.x0 + c * spec.spacing, spec.y0 + r * spec.spacing] for r, c in nodes])
        frozen = keep(pts) if keep is not None else np.zeros(len(nodes), dtype=bool)
        for (r, c), fz in zip(nodes, frozen, strict=True):
            if fz:
                kept += 1
                continue
            done.add((r, c))
            if abs(float(heights[r, c]) - g.floor_z) > 1e-6:
                heights[r, c] = g.floor_z
                changed += 1
    return SprayPads(changed, frozenset(done), kept)


def door_steps(
    heights: NDArray[np.floating],
    spec: GridSpec,
    placed: Sequence[SprayPlacement],
    limit_m: float = DOOR_STEP_MAX_M,
) -> tuple[tuple[SprayPlacement, float], ...]:
    """(set, step) of each set whose floor and the drawn ground differ by more than
    ``limit_m`` anywhere across its door, in the first ``DOOR_STEP_DEPTH_M`` out: a car
    cannot drive in there."""
    out = []
    for g in placed:
        u = _out(g)
        p = np.array([u[1], -u[0]])
        o = np.array([g.x, g.y])
        hw = g.approach_width / 2.0 * 0.8
        pts = np.array(
            [
                o + p * a + u * d
                for a in np.linspace(-hw, hw, 5)
                for d in np.linspace(0.0, DOOR_STEP_DEPTH_M, 5)
            ]
        )
        z = sample_triangles(heights, spec, pts[:, 0], pts[:, 1])
        step = float(np.max(np.abs(z - g.floor_z)))
        if step > limit_m:
            out.append((g, round(step, 2)))
    return tuple(out)
