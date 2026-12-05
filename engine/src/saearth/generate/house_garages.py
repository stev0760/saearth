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
NO_DRIVEWAY = "no way for a driveway from the garage to its road"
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
    the house, by size), ``built_on`` (a garage built onto the side of the house),
    ``built_beside`` (a small garage built beside it), ``pad`` (a marked pad, set by
    the house planner) or ``none``."""
    shell: tuple[tuple[float, float], ...] = ()
    """The garage building's walls: the footprint's enclosing rectangle, open side first
    (left, right as seen from outside), then the back (right, left)."""
    driveway: tuple[tuple[float, float], ...] = ()
    """The garage's driveway: four corners from the open side to the road's edge (open
    side left, right, then road side right, left). Every real garage of a house has
    one, mapped or built (owner, 2026-12-02: without it a garage reads as forced);
    empty for a pad and for none."""

    def to_json(self) -> dict[str, Any]:
        return {
            "supported": self.supported,
            "kind": self.kind,
            "footprint": self.footprint,
            "reason": self.reason,
            "box": [list(p) for p in self.box],
            "inside_m": None if self.inside_m is None else list(self.inside_m),
            "driveway": [list(p) for p in self.driveway],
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
                # A garage a car cannot be driven to is no garage: it needs a driveway
                # to its road, which the build then draws.
                drive = mapped_driveway(fact, g.id, road_near, building_at)
                if drive is not None:
                    return replace(fact, kind=kind, driveway=drive)
                fact = GarageSupport(False, g.id, NO_DRIVEWAY, inside_m=fact.inside_m)
            if last is None or last.reason == NEARER_OTHER:
                last = fact
    return last or GarageSupport(False, None, NONE_NEAR)


DRIVEWAY_TURN_DEG = 60.0
"""Own choice: the most a mapped garage's driveway may turn away from straight out of
its door towards the nearest point of its road."""


def mapped_driveway(
    fact: GarageSupport, garage_id: str, road_near: Any, building_at: Any
) -> tuple[tuple[float, float], ...] | None:
    """The driveway of a mapped garage or outbuilding: a strip ``DRIVEWAY_W_M`` wide
    from its open side to the edge of its road, straight out of the door where that
    reaches the road, else towards the nearest point of the road when that is within
    ``DRIVEWAY_TURN_DEG`` of straight out. Its centre line and both edges must be free
    of every building but the garage itself, the house included (a built garage's
    driveway, ``_driveway``, tests its centre line only and may pass its own house's
    wall, which it adjoins). Four corners as ``GarageSupport.driveway``, or None."""
    left, right, _, back_l = (np.array(p, dtype=np.float64) for p in fact.shell)
    mid = (left + right) / 2
    inward = back_l - left
    out = -inward / max(float(np.linalg.norm(inward)), 1e-9)
    along = right - left
    along = along / max(float(np.linalg.norm(along)), 1e-9)
    w = DRIVEWAY_W_M / 2
    ways = [out]
    hit = road_near(float(mid[0]), float(mid[1]), ACCESS_M)
    if hit is not None:
        to_road = np.array([hit[1], hit[2]]) - mid
        far = float(np.linalg.norm(to_road))
        if far > 1e-6 and float(to_road @ out) / far >= math.cos(math.radians(DRIVEWAY_TURN_DEG)):
            ways.append(to_road / far)
    for way in ways:
        length = _clear_run(mid, way, along, w, garage_id, road_near, building_at)
        if length is None:
            continue
        a, b = mid - along * w, mid + along * w
        pts = (a, b, b + way * length, a + way * length)
        return tuple((round(float(p[0]), 3), round(float(p[1]), 3)) for p in pts)
    return None


def _clear_run(
    mid: Any, way: Any, along: Any, w: float, garage_id: str, road_near: Any, building_at: Any
) -> float | None:
    """How far a strip of half width ``w`` runs from ``mid`` along ``way`` before its
    centre reaches a carriageway's edge, or None when a building stands in it first or
    no road comes within ``DRIVEWAY_MAX_M``."""
    k = 0.5
    while k <= DRIVEWAY_MAX_M:
        for s in (-w, 0.0, w):
            q = mid + along * s + way * k
            hit = building_at(float(q[0]), float(q[1]))
            if hit is not None and hit != garage_id:
                return None
        q = mid + way * k
        near = road_near(float(q[0]), float(q[1]), 30.0)
        if near is not None and near[3] <= near[0].width_m / 2.0:
            return k if k >= 1.0 else None
        k += 0.5
    return None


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
    _, normal, along, deep, mid = best
    side = np.array([-normal[1], normal[0]])  # along the open side
    inward = -normal
    face = mid + inward * WALL_M
    # The box is the whole inside of the walls, as the stock game's are: a car
    # anywhere inside the garage is inside the box. (A box of the stock size at one
    # end left the rest of a larger garage outside it: a car parked there counted as
    # sticking out, and the door never closed; docs/spikes/77.)
    a = face + side * (along / 2)
    b = face - side * (along / 2)
    # Left and right as seen from outside, facing the garage (looking along inward).
    cross = inward[0] * (b - a)[1] - inward[1] * (b - a)[0]
    left, right = (a, b) if cross < 0 else (b, a)
    back_r, back_l = right + inward * deep, left + inward * deep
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


SPARE_CLASS = "shed"
"""What a spare garage is drawn as (``spare_garages``): a small building with no door
for a car."""
SPARE_REASON = "outbuilding of a safe house that has its own garage"


def spare_garages(
    house: Building, garage_id: str | None, buildings: Sequence[Building]
) -> list[str]:
    """The outbuildings beside a safe house that the typing rules guessed to be garages
    and that are not its garage (``garage_id``: the footprint the house drives into, a
    mapped one or one built for it): their ids, sorted. A house has one garage door,
    the one a car can use; a guessed garage beside it, too small for the stock box or
    with no way in, is drawn as a shed instead (owner, 2026-12-05: the starter house
    of a map got a garage built beside it "but there is already literally a smaller
    garage outbuilding next to it"). A garage the map data itself tags stays one.

    Belonging is as in ``find_garage``: the centre within ``REACH_M`` of the house's
    and not nearer to the outline of another dwelling than to this house's."""
    hx, hy = house.centroid
    dwellings = [
        o
        for o in buildings
        if o.id != house.id
        and _dwelling(o)
        and abs(o.centroid[0] - hx) < 2 * REACH_M
        and abs(o.centroid[1] - hy) < 2 * REACH_M
    ]
    out: list[str] = []
    for b in buildings:
        if b.id in (house.id, garage_id) or is_mapped_garage(b):
            continue
        if b.inferred_class != "garage":
            continue
        gx, gy = b.centroid
        if math.hypot(gx - hx, gy - hy) > REACH_M:
            continue
        mine = outline_distance(house, gx, gy)
        if any(outline_distance(o, gx, gy) < mine for o in dwellings):
            continue
        out.append(b.id)
    return sorted(out)


def as_spare(b: Building) -> Building:
    """``b`` drawn as a shed (``spare_garages``)."""
    return replace(b, inferred_class=SPARE_CLASS, class_reason=SPARE_REASON)


# --------------------------------------------------------------------------------------
# A garage built for a detached house that has none (docs/spikes/74)
# --------------------------------------------------------------------------------------

BUILT_KINDS = ("built_on", "built_beside")
REAL_KINDS = ("tagged", "outbuilding", *BUILT_KINDS)
BAY_KIND = "bay"
"""A garage service's drive-in bay built onto the side of its business."""
"""Garage kinds that are a closing building (a car inside is safe from the street)."""
BUILT_CLASSES = frozenset({"house", "detached", "farm"})
"""Own choice: the classes of house that get a garage built on or beside them: a
detached house, by rule (``generate.buildings.rule_class``). Row houses, apartments,
commercial buildings, hotels and motels never do (owner, 2026-11-29)."""
BUILT_AREA_M2 = (60.0, 450.0)
"""Own choice: the floor area of a house that gets a built garage."""
BUILT_MARGIN_M = 0.4
"""Free room inside the walls round the stock box (each side and the back)."""
BUILT_CLEAR_M = 1.0
"""Own choice: open ground kept round a built garage, from every other building."""
BUILT_BESIDE_GAP_M = 1.5
"""Own choice: the gap between the house and a garage built beside it."""
BUILT_SLOPE_M = 1.5
"""Own choice: the most the ground may fall across a built garage."""
DRIVEWAY_W_M = 3.2
DRIVEWAY_MAX_M = 40.0
"""A built garage needs a road this close to its open side, with no building between."""
ROW_GAP_M = 2.0
ROAD_CLEAR_M = 1.0
"""A built garage stays this far from the carriageway's edge (the kerb and a footway)."""
"""A house with another building within this of its walls is not detached."""


def built_id(house_id: str, kind: str) -> str:
    """Stable id of the garage built for a house or a business (not a map feature)."""
    if kind == BAY_KIND:
        return f"built-bay:{house_id}"
    return f"built-{'on' if kind == 'built_on' else 'beside'}:{house_id}"


def _cls(b: Building) -> str:
    from saearth.generate.buildings import rule_class

    return rule_class(b)


def built_garage(
    house: Building,
    near: Sequence[Building],
    *,
    width: float,
    depth: float,
    road_near: Any,
    building_at: Any,
    ground: Any = None,
    kinds: Sequence[str] = BUILT_KINDS,
    business: bool = False,
) -> tuple[GarageSupport, Building | None]:
    """A garage built for a detached house with none: onto the side of the house first
    (``built_on``), else a small one beside it (``built_beside``); open side to the road
    the house faces, with a driveway to it. ``near``: the buildings round the house;
    ``ground(x, y)``: the terrain (no slope test without it). Returns the fact and the
    garage as a building (to keep other things off its ground), or a fact saying why
    not and None."""
    if not business:
        cls = _cls(house)
        if cls not in BUILT_CLASSES or house.attached:
            return GarageSupport(False, None, f"not a detached house ({cls})"), None
        if not BUILT_AREA_M2[0] <= house.area_m2 <= BUILT_AREA_M2[1]:
            return GarageSupport(False, None, f"house of {house.area_m2:.0f} m2"), None
        others = [o for o in near if o.id != house.id]
        if any(_ring_gap(house, o) < ROW_GAP_M for o in others):
            return GarageSupport(False, None, "a house joined to its neighbours"), None
    centre, u, lu, lv = _rect(house.outer)
    v = np.array([-u[1], u[0]])
    hit = road_near(float(centre[0]), float(centre[1]), 60.0)
    if hit is None:
        return GarageSupport(False, None, "no road near the house"), None
    to_road = np.array([hit[1], hit[2]]) - centre
    # The side of the house that faces its road: the garage opens the same way.
    sides = [(v, lv / 2, u, lu / 2), (-v, lv / 2, u, lu / 2), (u, lu / 2, v, lv / 2)]
    sides.append((-u, lu / 2, v, lv / 2))
    n, half_n, t, half_t = max(sides, key=lambda q: float(q[0] @ to_road))
    gw = width + 2 * (WALL_M + BUILT_MARGIN_M)
    gd = depth + 2 * WALL_M + BUILT_MARGIN_M
    last = "no free ground beside the house facing its road"
    for kind in kinds:
        gap = 0.0 if kind == "built_on" else BUILT_BESIDE_GAP_M
        for s_ in (1.0, -1.0):
            gc = centre + n * (half_n - 0.5 - gd / 2) + t * s_ * (half_t + gap + gw / 2)
            corners = [
                gc + n * gd / 2 - t * gw / 2,
                gc + n * gd / 2 + t * gw / 2,
                gc - n * gd / 2 + t * gw / 2,
                gc - n * gd / 2 - t * gw / 2,
            ]
            why = _ground_free(corners, n, t, gw, gd, house.id, building_at, road_near, kind)
            if why:
                last = why
                continue
            if ground is not None:
                zs = [float(ground(float(c[0]), float(c[1]))) for c in corners]
                if max(zs) - min(zs) > BUILT_SLOPE_M:
                    last = f"the ground falls {max(zs) - min(zs):.1f} m across the garage"
                    continue
            ring = np.array([(float(c[0]), float(c[1])) for c in corners], dtype=np.float64)
            from saearth.model.buildings import ring_centroid, signed_area

            if signed_area(ring) < 0:
                ring = ring[::-1].copy()
            gb = Building(
                id=built_id(house.id, kind),
                kind="building",
                outer=ring,
                holes=(),
                type_class="garage",
                building_tag="garage",
                area_m2=abs(signed_area(ring)),
                centroid=ring_centroid(ring),
                attached=kind == "built_on",
            )
            fact = _fit(gb, house, width, depth, road_near, building_at)
            if not fact.supported:
                last = fact.reason or last
                continue
            drive = _driveway(fact, road_near, building_at, house.id)
            if drive is None:
                last = "no straight way from the garage to the road"
                continue
            return replace(fact, kind=BAY_KIND if business else kind, driveway=drive), gb
    return GarageSupport(False, None, last), None


def _ring_gap(a: Building, b: Building) -> float:
    """Smallest distance between two outlines (0 when they touch or overlap)."""
    if abs(a.centroid[0] - b.centroid[0]) > 80 or abs(a.centroid[1] - b.centroid[1]) > 80:
        return math.inf
    best = math.inf
    for x, y in np.asarray(b.outer):
        best = min(best, outline_distance(a, float(x), float(y)))
    for x, y in np.asarray(a.outer):
        best = min(best, outline_distance(b, float(x), float(y)))
    return best


def _ground_free(
    corners: Sequence[Any],
    n: Any,
    t: Any,
    gw: float,
    gd: float,
    house_id: str,
    building_at: Any,
    road_near: Any,
    kind: str,
) -> str:
    """Why the garage's ground (with ``BUILT_CLEAR_M`` round it) is not free, or ""."""
    c = (corners[0] + corners[2]) / 2
    step = 0.75
    k_t = math.ceil((gw / 2 + BUILT_CLEAR_M) / step)
    k_n = math.ceil((gd / 2 + BUILT_CLEAR_M) / step)
    for i in range(-k_t, k_t + 1):
        for j in range(-k_n, k_n + 1):
            q = c + t * (i * step) + n * (j * step)
            inside = abs(i * step) <= gw / 2 and abs(j * step) <= gd / 2
            hit = building_at(float(q[0]), float(q[1]))
            if hit is not None and not (hit == house_id and not inside):
                return "another building on the free ground beside the house"
            if inside:
                near = road_near(float(q[0]), float(q[1]), 30.0)
                if near is not None and near[3] < near[0].width_m / 2.0 + ROAD_CLEAR_M:
                    return "the garage would stand on the road"
    del kind
    return ""


def _driveway(
    fact: GarageSupport, road_near: Any, building_at: Any, house_id: str
) -> tuple[tuple[float, float], ...] | None:
    """The driveway from the garage's open side straight out to its road's edge."""
    left, right, _, back_l = (np.array(p) for p in fact.shell)
    mid = (left + right) / 2
    inward = back_l - left
    inward = inward / max(float(np.linalg.norm(inward)), 1e-9)
    out = -inward
    along = right - left
    along = along / max(float(np.linalg.norm(along)), 1e-9)
    # Walk out until the carriageway's edge.
    length = None
    k = 0.5
    while k <= DRIVEWAY_MAX_M:
        q = mid + out * k
        hit = building_at(float(q[0]), float(q[1]))
        if hit is not None and hit != house_id:
            return None
        near = road_near(float(q[0]), float(q[1]), 30.0)
        if near is not None and near[3] <= near[0].width_m / 2.0:
            length = k
            break
        k += 0.5
    if length is None or length < 1.0:
        return None
    w = DRIVEWAY_W_M / 2
    pts = (
        mid - along * w,
        mid + along * w,
        mid + along * w + out * length,
        mid - along * w + out * length,
    )
    return tuple((round(float(p[0]), 3), round(float(p[1]), 3)) for p in pts)
