"""Shopping centres: big stores and strip plazas behind their car parks (docs/spikes/99).

A US suburban store is a big box or a row of shop units set back behind its own car
park, with its entrances on the car park side, not on the street. Typed as ordinary
retail or commercial buildings they took the main-street wall sets (old red brick) and
faced the nearest street. ``find_retail_parks`` (after ``building_class.
classify_buildings``) finds them by general rules from the regional preset's
``retailpark`` line (``building_preset.RetailParkRule``) and the map data:

1. **Evidence of a shop.** Any one of: the footprint is mapped as retail (a building
   value or a ``shop`` tag on it, ``mapped``); a shop point of interest lies inside it
   (``shop``: an OpenStreetMap ``shop=*`` point, or an Overture place in the shopping
   category); it was typed commercial by the land use around it and a car park lies
   beside it (``landuse``). A footprint mapped as another use (a church, a school, an
   industrial building) is never taken, and neither is a main-street block or a
   building with three or more mapped storeys. A hand edit of the building value wins:
   such a footprint is taken only when the edit names a shopping-centre class
   (``edit``).
2. **Size.** At least ``min_area``; a footprint in an attached row also counts when the
   row's shops together reach it (``row``: the units of a plaza mapped one by one).
3. **Setting.** A building whose street front is at the pavement (``street`` metres or
   less from the carriageway, as a main-street shopfront) is a main-street building and
   is left alone when it has no car park beside it or stands in an attached row (for a
   row, the nearest of its members to the street counts).
4. **Kind.** At least ``box_area``, at least ``box_depth`` deep behind a front wall
   (``store_depth``), and either holding fewer than ``tenants`` different shops (told
   apart by the first word of their brand or name, so a store's own pharmacy is the
   same shop) or ``anchor`` deep (a big store with its wing of shop units mapped as one
   outline): one big store (``box`` class); else a plaza of shop units (``strip``
   class). The facade draws a big store's wing of shop units as shop units
   (``_facademesh.WING_DEPTH_M``).
5. **Front.** The outline edge with the most car park in front of it (sampled out to
   ``LOT_REACH_M``) within ``lot_gap`` of a car park of at least ``lot_area`` becomes
   the building's front (``building_class.Front``, the street it belongs to kept);
   without such a car park the street front stays.

``store_entrances`` (after the mapped entrances are matched) puts a big store's main
entrance on the front wall of its own sales floor (``_facademesh.anchor_edge``: of the
walls facing the front, the long one with the most building behind it, so a wing of
shop units beside the store is passed over): the middle of that wall, or the first of
a pair of entrances on a long front (``_facademesh.ENTRY_PAIR_M``), so the facade's
doors, the game shop's door marker and the door walk agree (``_doorpoint.door_point``
takes the entrance first). A mapped entrance is kept.

Deterministic: buildings in ID order, edges in ring order, ties broken by index.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate._buildgeom import oriented_rectangle
from saearth.generate._facademesh import (
    ENTRY_PAIR_M,
    anchor_edge,
    depth_behind,
    entry_offsets,
    facing_edges,
)
from saearth.generate.building_class import Front, attached_groups
from saearth.generate.building_preset import RetailParkRule
from saearth.generate.buildings import RETAIL_PARK_CLASSES
from saearth.generate.poi_candidates import LocalPlace
from saearth.model.buildings import Building, points_in_rings, signed_area

F64 = NDArray[np.float64]

__all__ = [
    "ENTRY_PAIR_M",
    "LOT_REACH_M",
    "RetailParkResult",
    "ShopPoint",
    "bay_sites",
    "entry_offsets",
    "find_retail_parks",
    "lot_front",
    "shop_points",
    "store_depth",
    "store_entrances",
    "tenant_key",
]

LOT_REACH_M = 40.0
"""Own choice: how far out from a wall the car park in front of it is sampled."""
LOT_OFFSETS_M = (4.0, 10.0, 18.0, 28.0, LOT_REACH_M)
MIN_FRONT_EDGE_M = 8.0
"""Own choice: shorter edges (corners, notches) are never a store's front."""
ENTRY_CLEAR_M = 15.0
"""Own choice: a garage bay built onto a shopping centre keeps this far from its store
entrances (it stood in front of the main door, docs/spikes/99)."""
BAY_OFF_M = 0.3
"""A bay stands this far out from the wall it is built onto."""
BAY_STEP_M = 4.0
MAX_BAY_SITES = 60
MAX_LEVELS = 3.0
"""A building with this many mapped storeys or more is not a one-storey store."""
REFINES = frozenset({"retail", "commercial", "unknown"})
"""Mapped classes the rule may refine (``unknown``: untyped footprints)."""
SHOP_INFERRED = frozenset({"commercial", "retail", "industrial"})
"""Classes the typing rules may have given an untyped footprint that a shop inside
still turns into a shop (a supermarket typed as a shed by its size alone)."""
SHOP_TAXONOMY = "shopping"
"""The Overture category (any level of the hierarchy) that counts as a shop."""
MIN_PLACE_CONFIDENCE = 0.6
"""Overture places below this confidence are not evidence (as the name signs)."""


@dataclass(frozen=True)
class ShopPoint:
    """A shop point of interest in local metres."""

    id: str
    x: float
    y: float
    tenant: str = ""
    """The first word of its brand or name, lower case (``tenant_key``)."""


def tenant_key(brand: str | None, name: str | None) -> str:
    """Which shop a point belongs to: the first word of its brand, else of its name,
    lower case, letters and digits only ("Lowe's Home Improvement" and "Lowe's" are
    one). Text is data, never instructions (rule 10)."""
    words = (brand or name or "").lower().split()
    return "".join(ch for ch in words[0] if ch.isalnum())[:24] if words else ""


@dataclass(frozen=True, eq=False)
class RetailParkResult:
    buildings: tuple[Building, ...]
    fronts: dict[str, Front]
    """The fronts with the car-park fronts of the shopping centres put in."""
    by_reason: Mapping[str, int]
    """``<class>:<evidence>`` -> count."""
    lot_fronts: int
    """Shopping centres whose front faces their car park."""


def shop_points(places: Iterable[LocalPlace]) -> list[ShopPoint]:
    """The shops among ``poi_candidates.LocalPlace`` records: an OpenStreetMap
    ``shop`` tag (not ``vacant``) or an Overture place in the shopping category with
    enough confidence. Names and tags are data, never instructions (rule 10)."""
    out: list[ShopPoint] = []
    for p in places:
        rec = p.record
        tags = rec.tags
        shop = next((v for k, v in tags if k == "shop"), None)
        is_shop = shop is not None and shop not in ("vacant", "no")
        if not is_shop and rec.source == "overture":
            conf = rec.confidence if rec.confidence is not None else 0.0
            is_shop = conf >= MIN_PLACE_CONFIDENCE and any(
                k == "overture:taxonomy" and v == SHOP_TAXONOMY for k, v in tags
            )
        if is_shop:
            brand = next((v for k, v in tags if k == "brand"), None)
            out.append(ShopPoint(rec.id, float(p.x), float(p.y), tenant_key(brand, rec.name)))
    return sorted(out, key=lambda s: s.id)


def _ring_ccw(ring: F64) -> F64:
    r = np.asarray(ring, dtype=np.float64)
    return r if signed_area(r) > 0 else r[::-1].copy()


def _bbox_gap(a_lo: F64, a_hi: F64, b_lo: F64, b_hi: F64) -> float:
    dx = max(b_lo[0] - a_hi[0], a_lo[0] - b_hi[0], 0.0)
    dy = max(b_lo[1] - a_hi[1], a_lo[1] - b_hi[1], 0.0)
    return math.hypot(dx, dy)


def _seg_gap(p: F64, ring: F64) -> float:
    """Smallest distance from points ``p`` (n, 2) to the edges of ``ring``."""
    a = ring
    b = np.roll(ring, -1, axis=0)
    d = b - a
    l2 = np.maximum((d * d).sum(axis=1), 1e-12)
    rel = p[:, None, :] - a[None, :, :]
    t = np.clip((rel * d[None]).sum(axis=2) / l2[None], 0.0, 1.0)
    q = a[None] + t[..., None] * d[None]
    return float(np.hypot(*(p[:, None, :] - q).transpose(2, 0, 1)).min())


def _ring_gap(r1: F64, r2: F64) -> float:
    return min(_seg_gap(r1, r2), _seg_gap(r2, r1))


@dataclass(frozen=True)
class _Lot:
    ring: F64
    area: float
    lo: F64
    hi: F64


def _lots(parking: Sequence[Sequence[F64]], min_area: float) -> list[_Lot]:
    out = []
    for rings in parking:
        if not rings:
            continue
        outer = np.asarray(rings[0], dtype=np.float64)
        area = abs(signed_area(outer)) - sum(abs(signed_area(np.asarray(h))) for h in rings[1:])
        if area < min_area:
            continue
        out.append(_Lot(outer, area, outer.min(axis=0), outer.max(axis=0)))
    return out


def lot_front(
    b: Building, lots: Sequence[_Lot], gap_m: float
) -> tuple[tuple[float, float], float, int] | None:
    """(outward unit normal, setback to the car park, edge index of the counter-clockwise
    outer ring) of the edge with the most car park in front of it, or None when no car
    park of ``lots`` comes within ``gap_m`` of the outline."""
    ring = _ring_ccw(b.outer)
    lo, hi = ring.min(axis=0), ring.max(axis=0)
    near = [
        lot
        for lot in lots
        if _bbox_gap(lo, hi, lot.lo, lot.hi) <= gap_m and _ring_gap(ring, lot.ring) <= gap_m
    ]
    if not near:
        return None
    best: tuple[float, int, tuple[float, float], float] | None = None
    for k in range(len(ring)):
        a, c = ring[k], ring[(k + 1) % len(ring)]
        length = float(np.hypot(*(c - a)))
        if length < MIN_FRONT_EDGE_M:
            continue
        d = (c - a) / length
        nrm = np.array([d[1], -d[0]])
        m = max(2, int(length / 6.0))
        fr = (np.arange(m) + 0.5) / m
        hits = 0
        first: float | None = None
        for off in LOT_OFFSETS_M:
            pts = a[None, :] + fr[:, None] * (c - a)[None, :] + nrm[None, :] * off
            inside = np.zeros(m, dtype=bool)
            for lot in near:
                inside |= points_in_rings(pts[:, 0], pts[:, 1], [lot.ring])
            n_in = int(inside.sum())
            hits += n_in
            if n_in and first is None:
                first = off
        if not hits:
            continue
        score = length * hits / (m * len(LOT_OFFSETS_M))
        if best is None or score > best[0] + 1e-9:
            setback = 0.0 if first is None else max(0.0, first - LOT_OFFSETS_M[0])
            best = (score, k, (float(nrm[0]), float(nrm[1])), setback)
    if best is None:
        return None
    return best[2], best[3], best[1]


ANCHOR_WALL_M = 30.0
"""Own choice: front walls shorter than this do not measure a store's depth."""


def store_depth(b: Building, front: tuple[float, float] | None) -> float:
    """How deep a building's store is: the most building behind any of its walls of at
    least ``ANCHOR_WALL_M`` facing ``front`` (a wing of shop units beside a big store is
    shallow, the store deep); without a front, the short side of its oriented
    rectangle."""
    ring = _ring_ccw(b.outer)
    if front is not None:
        walls = facing_edges(ring, front, ANCHOR_WALL_M)
        if walls:
            return max(depth_behind(ring, k) for k in walls)
    _, _, _, half_w = oriented_rectangle(ring)
    return 2.0 * half_w


def find_retail_parks(
    buildings: Sequence[Building],
    rule: RetailParkRule | None,
    fronts: Mapping[str, Front],
    *,
    parking: Sequence[Sequence[F64]] = (),
    shops: Sequence[ShopPoint] = (),
    edited: Iterable[str] = (),
) -> RetailParkResult:
    """The buildings with the shopping centres typed (``inferred_class``, and
    ``class_reason`` ``retailpark:<evidence>``) and the fronts with their car-park
    fronts (see the module docstring). ``parking``: the car parks' rings (outer first);
    ``shops``: ``shop_points``; ``edited``: footprints whose building value a hand
    edit set. Without a rule nothing changes."""
    out_fronts = dict(fronts)
    if rule is None:
        return RetailParkResult(tuple(buildings), out_fronts, {}, 0)
    edited_ids = set(edited)
    blds = sorted(buildings, key=lambda b: b.id)
    shop_xy = np.array([[s.x, s.y] for s in shops], dtype=np.float64).reshape(-1, 2)
    lots = _lots(parking, rule.lot_area_m2)

    tenants_of: dict[str, frozenset[str]] = {}

    def tenants(b: Building) -> frozenset[str]:
        """The different shops whose points lie inside the outline."""
        if b.id in tenants_of:
            return tenants_of[b.id]
        found: frozenset[str] = frozenset()
        if len(shop_xy):
            lo, hi = b.outer.min(axis=0), b.outer.max(axis=0)
            sel = np.nonzero(
                (shop_xy[:, 0] >= lo[0])
                & (shop_xy[:, 0] <= hi[0])
                & (shop_xy[:, 1] >= lo[1])
                & (shop_xy[:, 1] <= hi[1])
            )[0]
            if sel.size:
                inside = points_in_rings(shop_xy[sel, 0], shop_xy[sel, 1], list(b.rings))
                found = frozenset(shops[int(i)].tenant or shops[int(i)].id for i in sel[inside])
        tenants_of[b.id] = found
        return found

    def has_shop(b: Building) -> bool:
        return bool(tenants(b))

    lot_of: dict[str, tuple[tuple[float, float], float, int] | None] = {}

    def lot(b: Building) -> tuple[tuple[float, float], float, int] | None:
        if b.id not in lot_of:
            lot_of[b.id] = lot_front(b, lots, rule.lot_gap_m) if lots else None
        return lot_of[b.id]

    def evidence(b: Building) -> str | None:
        if b.kind != "building":
            return None
        if b.type_class in RETAIL_PARK_CLASSES:
            return "edit" if b.id in edited_ids else "mapped"
        if b.id in edited_ids or b.type_class not in REFINES:
            return None
        if b.class_reason == "mainstreet":
            return None
        if b.tag_levels is not None and b.tag_levels >= MAX_LEVELS:
            return None
        if b.type_class == "retail":
            return "mapped"
        if b.type_class == "unknown" and b.inferred_class not in SHOP_INFERRED | {None}:
            return None
        if has_shop(b):
            return "shop"
        if (
            b.type_class == "unknown"
            and b.inferred_class == "commercial"
            and (b.class_reason or "").startswith("landuse:")
            and lot(b) is not None
        ):
            return "landuse"
        return None

    def row_member(b: Building) -> bool:
        """A unit of a plaza row with no evidence of its own."""
        if b.kind != "building" or b.id in edited_ids or b.class_reason == "mainstreet":
            return False
        if b.type_class in ("retail", "commercial"):
            return True
        return b.type_class == "unknown" and b.inferred_class == "commercial"

    ev = {b.id: evidence(b) for b in blds}
    groups = attached_groups(blds)
    members: dict[str, list[Building]] = {}
    for b in blds:
        members.setdefault(groups[b.id], []).append(b)
    taken: dict[str, str] = {}
    for b in blds:
        why = ev[b.id]
        if why in ("edit", "mapped") and b.type_class in RETAIL_PARK_CLASSES:
            taken[b.id] = why
            continue
        if why is not None and b.area_m2 >= rule.min_area_m2:
            taken[b.id] = why
            continue
        row = members[groups[b.id]]
        if len(row) < 2:
            continue
        row_area = sum(m.area_m2 for m in row if ev[m.id] is not None)
        if row_area < rule.min_area_m2:
            continue
        if why is not None:
            taken[b.id] = why
        elif row_member(b):
            taken[b.id] = "row"

    def row_setback(b: Building) -> float:
        """The street setback of a building, or of the nearest member of its row."""
        row = members[groups[b.id]] if b.attached else [b]
        vals = [fronts[m.id].setback_m for m in row if m.id in fronts]
        return min(vals) if vals else math.inf

    out: list[Building] = []
    counts: dict[str, int] = {}
    lot_count = 0
    for b in blds:
        why = taken.get(b.id)
        if why is None:
            out.append(b)
            continue
        street = fronts.get(b.id)
        at_pavement = row_setback(b) <= rule.street_m
        if (
            b.type_class not in RETAIL_PARK_CLASSES
            and at_pavement
            and (b.attached or (lot(b) if lots else None) is None)
        ):
            out.append(b)
            continue
        found = lot(b) if lots else None
        facing = found[0] if found is not None else (street.direction if street else None)
        deep = store_depth(b, facing)
        if b.type_class in RETAIL_PARK_CLASSES:
            cls = b.type_class
        elif (
            b.area_m2 >= rule.box_area_m2
            and deep >= rule.box_depth_m
            and (len(tenants(b)) < rule.tenants or deep >= rule.anchor_m)
        ):
            cls = rule.box
        else:
            cls = rule.strip
        if found is not None:
            direction, setback, _ = found
            out_fronts[b.id] = Front(
                direction,
                setback,
                street.highway if street is not None else "",
                street.edge_id if street is not None else "",
                street.side if street is not None else 1,
            )
            lot_count += 1
        key = f"{cls}:{why}"
        counts[key] = counts.get(key, 0) + 1
        out.append(replace(b, inferred_class=cls, class_reason=f"retailpark:{why}"))
    order = {b.id: k for k, b in enumerate(buildings)}
    out.sort(key=lambda b: order[b.id])
    return RetailParkResult(tuple(out), out_fronts, dict(sorted(counts.items())), lot_count)


def store_entrances(
    buildings: Sequence[Building],
    fronts: Mapping[str, Front],
    box_classes: frozenset[str] = frozenset({"bigbox"}),
) -> tuple[list[Building], int]:
    """(buildings, count): every building of ``box_classes`` without a mapped entrance
    gets its main entrance on its front edge (``entry_offsets``), so the facade's door
    piece, the game shop's door marker and the door walk use the same spot."""
    from saearth.generate.buildings import rule_class

    out: list[Building] = []
    n = 0
    for b in buildings:
        f = fronts.get(b.id)
        if b.entrance is not None or f is None or rule_class(b) not in box_classes:
            out.append(b)
            continue
        ring = _ring_ccw(b.outer)
        k = anchor_edge(ring, f.direction, MIN_FRONT_EDGE_M)
        if k is None:
            out.append(b)
            continue
        a, c = ring[k], ring[(k + 1) % len(ring)]
        length = float(np.hypot(*(c - a)))
        t = entry_offsets(length)[0]
        p = a + (c - a) * (t / length)
        out.append(replace(b, entrance=(round(float(p[0]), 3), round(float(p[1]), 3))))
        n += 1
    return out, n


def bay_sites(
    b: Building,
    pick: tuple[float, float],
    front: tuple[float, float] | None,
    width: float,
    depth: float,
) -> list[tuple[F64, F64, F64]]:
    """Where a garage service's bay may be built onto a shopping centre, in the order to
    try: against an outside wall, opening away from it (centre, depth direction, width
    direction), every ``BAY_STEP_M`` along each wall long enough; end and back walls
    before front walls (the front has the entrances and the shop units' covered walk),
    nearest the service's own point first (its tenant's unit, a tyre shop at the end of
    a plaza), never within ``ENTRY_CLEAR_M`` of a store entrance."""
    ring = _ring_ccw(b.outer)
    fronts: set[int] = set()
    entries: list[F64] = []
    if b.entrance is not None:
        entries.append(np.asarray(b.entrance, dtype=np.float64))
    if front is not None:
        fronts = set(facing_edges(ring, front, 1.0))
        k = anchor_edge(ring, front, MIN_FRONT_EDGE_M)
        if k is not None:
            a, c = ring[k], ring[(k + 1) % len(ring)]
            length = float(np.hypot(*(c - a)))
            entries += [a + (c - a) * (t / length) for t in entry_offsets(length)]
    target = np.asarray(pick, dtype=np.float64)
    cands: list[tuple[tuple[int, float, int, float], tuple[F64, F64, F64]]] = []
    for k in range(len(ring)):
        a, c = ring[k], ring[(k + 1) % len(ring)]
        length = float(np.hypot(*(c - a)))
        if length < width + 1.0:
            continue
        d = (c - a) / length
        nrm = np.array([d[1], -d[0]])
        lo, hi = width / 2.0 + 0.5, length - width / 2.0 - 0.5
        ts = np.arange(lo, hi + 1e-9, BAY_STEP_M) if hi > lo else np.array([length / 2.0])
        for t in ts:
            on = a + d * float(t)
            if any(float(np.hypot(*(on - e))) < ENTRY_CLEAR_M + width / 2.0 for e in entries):
                continue
            centre = on + nrm * (depth / 2.0 + BAY_OFF_M)
            key = (int(k in fronts), float(np.hypot(*(on - target))), k, float(t))
            cands.append((key, (centre, nrm, d)))
    cands.sort(key=lambda q: q[0])
    return [site for _, site in cands[:MAX_BAY_SITES]]
