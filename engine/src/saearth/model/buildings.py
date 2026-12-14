"""A game-neutral building model in local metres.

``build_buildings(raw, frame)`` turns the raw OpenStreetMap form (or Overture data in that
form, ``saearth.model.building_sources``)
(``saearth.fetch.buildings.RawBuildings``) into ``Building`` records:

- one record per closed way with a ``building`` or ``building:part`` tag, and one per
  outer ring of a multipolygon relation with such a tag (``#0``, ``#1``... after the
  relation ID when it has several outers, in the order of their smallest node ID);
- the outer ring counter-clockwise, holes clockwise, as ``(n, 2)`` arrays whose closing
  edge (last point back to the first) is implied: the first point is not repeated;
- the type class (``TYPE_CLASSES``), the tag values that matter for height and roof, and
  name, use and address tags kept verbatim as data only (rule 10: never instructions).

Height, levels and roof are decided later (``saearth.generate.buildings``) and written
back into the same record with their source; until then they are ``None``.

Ring cleaning, in this order, for every ring (``clean_ring``):

1. Drop the repeated closing point and consecutive points closer than ``DUPLICATE_M``.
2. Repeatedly drop any point within ``COLLINEAR_M`` of the line through its two
   neighbours. This removes collinear points and spikes that double back on themselves.
3. Detect self-intersections (edges that cross or touch, other than neighbours sharing a
   corner). Repair rule: cut the ring at the first crossing into two loops, repeat on
   each loop until every loop is simple, keep the loop with the largest area and report
   the area of the others as dropped. A ring with nothing left over ``MIN_RING_AREA_M2``
   is dropped.
4. Orient: outer rings counter-clockwise, holes clockwise.

Holes are kept only when they are clean, lie inside their outer ring without touching it,
and do not touch each other; any other hole is dropped and reported. Buildings are
dropped and reported (``BuildingSet.dropped``) when they are ``building=no``,
underground (``location=underground`` or a negative ``layer``), smaller than
``MIN_AREA_M2``, not inside the extent, or have no usable outer ring. Nothing is
dropped silently.

Two relations between buildings are recorded for the roof rule: ``attached`` (shares at
least two nodes with another building) and ``has_parts`` (an outline whose
``building:part`` pieces cover at least ``PARTS_COVER_SHARE`` of its area; such an
outline is not drawn, its parts are). A part belongs to the smallest outline its centre
lies in. The parts of an outline drawn by its parts take its class when they have none
of their own; the parts of an outline drawn whole are dropped (and reported), so a
landmark mapped with a few pieces stays whole instead of losing the rest of its
footprint (docs/spikes/86). Campus outlines (``amenity=university|college``)
are kept as rings in ``BuildingSet.campuses`` and class untyped buildings inside them as
``university``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.buildings import RawBuildings
from saearth.model.coords import CORE_HALF_M, LocalFrame

F64 = NDArray[np.float64]

HeightSource = Literal["tag", "levels", "estimate", "rule"]
RoofForm = Literal["flat", "gabled", "hipped", "slab"]

DUPLICATE_M = 0.01
"""Own choice: points closer than 1 cm are one point (OSM coordinates are 1e-7 deg)."""
COLLINEAR_M = 0.01
"""Own choice: a point within 1 cm of the line through its neighbours carries no shape."""
MIN_AREA_M2 = 12.0
"""[BNG] docs/research/beamng-earth-notes.md, buildings item 4: skip under 12 m2."""
MIN_RING_AREA_M2 = 1.0
"""Own choice: a hole or a repaired loop smaller than this is noise."""
PARTS_COVER_SHARE = 0.9
"""Own choice: an outline whose parts cover at least nine tenths of it is drawn by its
parts (Simple 3D Buildings convention: parts replace the outline); with less, the parts
would leave the rest of the footprint empty (docs/spikes/86: 0.5 left a cathedral and a
city hall with holes), so the outline is drawn whole."""

# Building tag value -> type class. Values not listed fall back to use tags, then to
# "unknown" (decided by footprint area in generate.buildings).
TYPE_CLASSES: Mapping[str, str] = {
    "house": "house",
    "detached": "house",
    "bungalow": "house",
    "semidetached_house": "house",
    "farm": "house",
    "cabin": "house",
    "static_caravan": "house",
    "residential": "residential",
    "terrace": "terrace",
    "apartments": "apartments",
    "dormitory": "apartments",
    "hotel": "apartments",
    "garage": "garage",
    "garages": "garage",
    "shed": "shed",
    "hut": "shed",
    "guardhouse": "shed",
    "toilets": "shed",
    "roof": "canopy",
    "carport": "canopy",
    "pavilion": "canopy",
    "commercial": "commercial",
    "office": "commercial",
    "retail": "retail",
    "supermarket": "retail",
    "kiosk": "retail",
    "industrial": "industrial",
    "warehouse": "industrial",
    "manufacture": "industrial",
    "factory": "industrial",
    "service": "industrial",
    "hangar": "hangar",
    "church": "church",
    "chapel": "church",
    "cathedral": "church",
    "temple": "church",
    "mosque": "church",
    "synagogue": "church",
    "religious": "church",
    "school": "school",
    "kindergarten": "school",
    "university": "university",
    "college": "university",
    "hospital": "hospital",
    "civic": "civic",
    "public": "civic",
    "government": "civic",
    "fire_station": "civic",
    "townhall": "civic",
    "barn": "farm",
    "farm_auxiliary": "farm",
    "stable": "farm",
    "greenhouse": "farm",
    "grandstand": "stadium",
    "stadium": "stadium",
    # Not OpenStreetMap values: the shopping-centre classes, for hand edits
    # (saearth.generate.retail_parks, docs/spikes/99).
    "bigbox": "bigbox",
    "plaza": "plaza",
}
EXTRA_CLASSES: Mapping[str, str] = {
    "shelter": "canopy",
    "post_office": "civic",
    "library": "civic",
    "dwelling_house": "house",
    "semi": "house",
    "outbuilding": "shed",
    "silo": "farm",
    "cowshed": "farm",
    "agricultural": "farm",
    "allotment_house": "shed",
    "transportation": "civic",
    "train_station": "civic",
    "sports_hall": "stadium",
    "sports_centre": "stadium",
    "parking": "industrial",
    "military": "industrial",
}
"""Overture ``class`` values that are not in ``TYPE_CLASSES`` (Overture's class list is
built from OSM ``building`` values). Used only for footprints from Overture without
their OSM tags, so an Overpass build is unchanged."""
SUBTYPE_CLASSES: Mapping[str, str] = {
    "residential": "residential",
    "commercial": "commercial",
    "industrial": "industrial",
    "civic": "civic",
    "education": "school",
    "religious": "church",
    "medical": "hospital",
    "outbuilding": "shed",
    "agricultural": "farm",
    "transportation": "civic",
    "entertainment": "commercial",
    "military": "industrial",
    "service": "industrial",
}
"""Overture ``subtype`` (coarse use) -> class, when the class decided nothing."""
AMENITY_CLASSES: Mapping[str, str] = {
    "place_of_worship": "church",
    "school": "school",
    "university": "university",
    "college": "university",
    "hospital": "hospital",
    "fire_station": "civic",
    "townhall": "civic",
    "courthouse": "civic",
    "library": "civic",
    "post_office": "civic",
    "police": "civic",
    "shelter": "canopy",
    "toilets": "shed",
    "fuel": "canopy",
}
"""``amenity`` values that decide the class of a ``building=yes``. Any other amenity
(restaurant, bank, clinic, ...) makes it ``commercial``; any ``shop`` makes it
``retail``."""


@dataclass(frozen=True, eq=False)
class Building:
    id: str
    """Stable: the OSM ID (``osm:way/1``, ``osm:relation/2`` or ``osm:relation/2#1``), or the
    GERS ID (``gers:<uuid>``) for buildings read from Overture."""
    kind: Literal["building", "part"]
    outer: F64
    """``(n, 2)`` counter-clockwise, closing edge implied, ``n >= 3``."""
    holes: tuple[F64, ...]
    """Each ``(k, 2)`` clockwise, inside ``outer``."""
    type_class: str
    building_tag: str
    """The raw ``building`` (or ``building:part``) value."""
    area_m2: float
    """Outer area minus holes."""
    centroid: tuple[float, float]
    """Area centroid of the outer ring."""
    tag_height_m: float | None = None
    tag_min_height_m: float | None = None
    tag_levels: float | None = None
    tag_min_level: float | None = None
    tag_roof_shape: str | None = None
    tag_roof_levels: float | None = None
    tag_roof_height_m: float | None = None
    tag_problems: tuple[str, ...] = ()
    """Tag values that could not be read or were implausible (and were ignored)."""
    name: str | None = None
    use_tags: tuple[tuple[str, str], ...] = ()
    """``amenity``, ``shop``, ``addr:*``: verbatim data, never instructions."""
    attached: bool = False
    has_parts: bool = False
    on_campus: bool = False
    datasets: tuple[str, ...] = ("OpenStreetMap",)
    """Datasets of the footprint (attribution)."""
    machine: bool = False
    """Machine-derived footprint (``saearth.fetch.buildings.BuildingProvenance``)."""
    osm_ref: str | None = None
    """The OSM ID when ``id`` is a GERS ID of an OSM-derived footprint."""
    estimated_height_m: float | None = None
    """Height from a machine-learning dataset (not a mapped height)."""
    estimated_height_dataset: str | None = None
    # Decided by saearth.generate.building_class (None until then; ``type_class`` stays
    # the mapped class, so an edit can replace the inferred one):
    inferred_class: str | None = None
    """The class an untyped footprint was given by the typing rules."""
    class_reason: str | None = None
    """Which rule gave ``inferred_class`` (``landuse:residential``, ``outbuilding``,
    ``neighbours:commercial``, ``mainstreet``, ``name``, ``size``)."""
    # Decided by saearth.generate.buildings (None until then):
    levels: float | None = None
    levels_source: HeightSource | None = None
    height_m: float | None = None
    """Top of the building above its floor, roof included (the OSM meaning)."""
    eave_m: float | None = None
    """Top of the walls above the floor (equals ``height_m`` for flat roofs)."""
    min_height_m: float = 0.0
    """Bottom of the walls above the floor (canopies and raised parts)."""
    height_source: HeightSource | None = None
    height_rule: str | None = None
    """For ``height_source == "rule"``: which row of the default table decided it."""
    roof: RoofForm | None = None
    roof_reason: str | None = None
    ridge_across: bool = False
    """The pitched roof's ridge runs across the long side of the footprint's oriented
    rectangle instead of along it (an attached house of a terrace whose preset says
    ``ridge=along_row``; ``saearth.generate.buildings.roof_frame``)."""
    row_trim: tuple[float, float] | None = None
    """Set for a roof whose gables stand on party walls under ``ridge=along_row``: how
    far the roof is cut back at the - and + ends of its ridge (metres) so it meets each
    neighbour's roof on one line where their drawn rectangles overlap. Such a roof also
    ends flush on its gables and has its chimney on a party wall. None for every other
    roof."""
    # Matched by saearth.generate.entrances (None until then, or when none is mapped):
    entrance: tuple[float, float] | None = None
    """The main mapped entrance (``entrance=*`` node) on the outline, local metres: the
    door goes there instead of on the street side."""

    @property
    def rings(self) -> tuple[F64, ...]:
        return (self.outer, *self.holes)


@dataclass(frozen=True, eq=False)
class Campus:
    id: str
    kind: str
    name: str | None
    rings: tuple[F64, ...]
    """Outer and inner rings together (even-odd)."""

    def contains(self, x: float, y: float) -> bool:
        return sum(point_in_ring(x, y, r) for r in self.rings) % 2 == 1


@dataclass(frozen=True)
class RingResult:
    ring: F64 | None
    """Cleaned ring (orientation not yet set) or None when nothing usable is left."""
    notes: tuple[str, ...] = ()
    dropped_area_m2: float = 0.0
    repaired: bool = False


@dataclass(frozen=True, eq=False)
class BuildingSet:
    buildings: tuple[Building, ...]
    """Sorted by ID."""
    campuses: tuple[Campus, ...]
    dropped: tuple[tuple[str, str], ...]
    """(feature ID, reason), sorted."""
    repaired: tuple[tuple[str, str], ...]
    """(feature ID, what was repaired): self-intersections cut, holes dropped."""
    notes: tuple[str, ...] = field(default=())
    dropped_where: Mapping[str, DroppedShape] = field(default_factory=dict)
    """Where each dropped feature was and how big, where its outline could be read
    (for the dropped-building findings, docs/spikes/54)."""


@dataclass(frozen=True)
class DroppedShape:
    """A dropped footprint: its outline's centroid (or its nodes' mean for an outline
    that never closed), its area (0 when it has none) and whether it is a
    machine-derived detection."""

    x: float
    y: float
    area_m2: float
    machine: bool = False


# --------------------------------------------------------------------------------------
# Ring geometry
# --------------------------------------------------------------------------------------


def _next(a: NDArray[Any]) -> NDArray[Any]:
    """``np.roll(a, -1, axis=0)``: each element's successor, the first after the last
    (the same values in a new array, without ``np.roll``'s per-call overhead)."""
    return np.concatenate((a[1:], a[:1]))


def signed_area(ring: F64) -> float:
    """Shoelace area; positive for counter-clockwise."""
    if len(ring) < 3:
        return 0.0
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, _next(y)) - np.dot(_next(x), y))


def ring_centroid(ring: F64) -> tuple[float, float]:
    x, y = ring[:, 0], ring[:, 1]
    xn, yn = _next(x), _next(y)
    cross = x * yn - xn * y
    a = cross.sum() / 2.0
    if abs(a) < 1e-12:
        return float(x.mean()), float(y.mean())
    return float(((x + xn) * cross).sum() / (6 * a)), float(((y + yn) * cross).sum() / (6 * a))


def _ring_area(outer: F64, holes: Sequence[F64]) -> float:
    return abs(signed_area(outer)) - sum(abs(signed_area(h)) for h in holes)


def point_in_ring(x: float, y: float, ring: F64) -> bool:
    """Even-odd test against one ring (closing edge implied)."""
    px, py = ring[:, 0], ring[:, 1]
    qx, qy = _next(px), _next(py)
    straddle = (py > y) != (qy > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xc = px + (y - py) * (qx - px) / (qy - py)
    return bool(np.count_nonzero(straddle & (x < xc)) % 2)


_PARITY_CELLS = 1 << 20
"""Edges times points worked on at once by ``_ring_parity`` (bounds its memory)."""


def _ring_parity(px: F64, py: F64, qx: F64, qy: F64, x: F64, y: F64) -> NDArray[np.bool_]:
    """For each point (``x``, ``y``, 1-D float64): an odd number of the edges
    ``(px, py) -> (qx, qy)`` cross the ray to its right; the edges at once, each with
    the same operations as ``points_in_rings``' loop (horizontal edges left out), so the
    parity is the same to the bit."""
    use = py != qy
    px, py, qx, qy = px[use], py[use], qx[use], qy[use]
    out = np.zeros(x.shape, dtype=bool)
    if px.size == 0:
        return out
    dx = (qx - px)[:, None]
    dy = (qy - py)[:, None]
    px1, py1, qy1 = px[:, None], py[:, None], qy[:, None]
    step = max(1, _PARITY_CELLS // px.size)
    for k in range(0, x.size, step):
        xs, ys = x[None, k : k + step], y[None, k : k + step]
        straddle = (py1 > ys) != (qy1 > ys)
        xc = px1 + (ys - py1) * dx / dy
        out[k : k + step] = np.logical_xor.reduce(straddle & (xs < xc), axis=0)
    return out


def points_in_rings(x: F64, y: F64, rings: Sequence[F64]) -> NDArray[np.bool_]:
    """Even-odd test of many points against a set of rings."""
    inside = np.zeros(np.shape(x), dtype=bool)
    xa, ya = np.asarray(x), np.asarray(y)
    fast = (
        xa.dtype == np.float64
        and ya.dtype == np.float64
        and xa.shape == ya.shape
        and xa.ndim >= 1
        and xa.size > 0
    )
    for ring in rings:
        px, py = ring[:, 0], ring[:, 1]
        qx, qy = _next(px), _next(py)
        if fast and ring.dtype == np.float64:
            inside ^= _ring_parity(px, py, qx, qy, xa.ravel(), ya.ravel()).reshape(xa.shape)
            continue
        for i in range(len(px)):
            if py[i] == qy[i]:
                continue
            straddle = (py[i] > y) != (qy[i] > y)
            xc = px[i] + (y - py[i]) * (qx[i] - px[i]) / (qy[i] - py[i])
            inside ^= straddle & (x < xc)
    return inside


def _orient(ax: F64, ay: F64, bx: F64, by: F64, cx: F64, cy: F64) -> F64:
    out: F64 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    return out


def _segments_touch(p: F64, q: F64, r: F64, s: F64, eps: float) -> NDArray[np.bool_]:
    """Segments p-q against r-s (arrays of points, broadcast): crossing or touching
    within ``eps`` metres."""
    d1 = _orient(r[..., 0], r[..., 1], s[..., 0], s[..., 1], p[..., 0], p[..., 1])
    d2 = _orient(r[..., 0], r[..., 1], s[..., 0], s[..., 1], q[..., 0], q[..., 1])
    d3 = _orient(p[..., 0], p[..., 1], q[..., 0], q[..., 1], r[..., 0], r[..., 1])
    d4 = _orient(p[..., 0], p[..., 1], q[..., 0], q[..., 1], s[..., 0], s[..., 1])
    proper = (d1 * d2 < 0) & (d3 * d4 < 0)
    near = (
        (_point_segment_distance(p, r, s) <= eps)
        | (_point_segment_distance(q, r, s) <= eps)
        | (_point_segment_distance(r, p, q) <= eps)
        | (_point_segment_distance(s, p, q) <= eps)
    )
    out: NDArray[np.bool_] = proper | near
    return out


def _point_segment_distance(p: F64, a: F64, b: F64) -> F64:
    d = b - a
    dd = np.maximum((d * d).sum(axis=-1), 1e-18)
    t = np.clip(((p - a) * d).sum(axis=-1) / dd, 0.0, 1.0)
    out: F64 = np.hypot(*np.moveaxis(p - a - t[..., None] * d, -1, 0))
    return out


def self_intersections(ring: F64, eps: float = DUPLICATE_M) -> list[tuple[int, int]]:
    """Pairs (i, j), i < j, of ring edges (edge k runs from point k to point k+1) that
    cross or touch, other than neighbours meeting at their shared corner."""
    n = len(ring)
    if n < 4:
        return []
    a = ring
    b = _next(ring)
    i, j = np.triu_indices(n, k=2)
    keep = ~((i == 0) & (j == n - 1))
    i, j = i[keep], j[keep]
    hit = _segments_touch(a[i], b[i], a[j], b[j], eps)
    return [(int(x), int(y)) for x, y in zip(i[hit], j[hit], strict=True)]


def _crossing_point(p: F64, q: F64, r: F64, s: F64) -> F64:
    d1, d2 = q - p, s - r
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-15:
        # Parallel and touching: take the end of one lying nearest the other.
        cands = [p, q, r, s]
        dist = [
            float(_point_segment_distance(c, r, s))
            if k < 2
            else float(_point_segment_distance(c, p, q))
            for k, c in enumerate(cands)
        ]
        out: F64 = cands[int(np.argmin(dist))].copy()
        return out
    t = ((r[0] - p[0]) * d2[1] - (r[1] - p[1]) * d2[0]) / den
    t = min(max(t, 0.0), 1.0)
    res: F64 = p + t * d1
    return res


def _simple_loops(ring: F64, depth: int = 0) -> list[F64]:
    """Cut a ring at crossings until every loop is simple (see module docstring)."""
    hits = self_intersections(ring)
    if not hits:
        return [ring]
    if depth > 32:
        return []
    i, j = hits[0]
    n = len(ring)
    x = _crossing_point(ring[i], ring[(i + 1) % n], ring[j], ring[(j + 1) % n])
    loop_a = np.vstack([x[None], ring[i + 1 : j + 1]])
    loop_b = np.vstack([x[None], ring[j + 1 :], ring[: i + 1]])
    out: list[F64] = []
    for loop in (loop_a, loop_b):
        loop = _dedupe(loop)
        if len(loop) >= 3 and abs(signed_area(loop)) >= MIN_RING_AREA_M2 * 1e-3:
            out += _simple_loops(loop, depth + 1)
    return out


def _dedupe(ring: F64) -> F64:
    """Drop the closing repeat and consecutive points closer than ``DUPLICATE_M``, then
    points within ``COLLINEAR_M`` of the line through their neighbours, until stable."""
    pts: list[tuple[float, float]] = [(float(p[0]), float(p[1])) for p in ring]
    changed = True
    while changed and len(pts) >= 3:
        changed = False
        out: list[tuple[float, float]] = []
        for p in pts:
            if out and math.dist(out[-1], p) < DUPLICATE_M:
                changed = True
                continue
            out.append(p)
        while len(out) >= 2 and math.dist(out[0], out[-1]) < DUPLICATE_M:
            out.pop()
            changed = True
        pts = out
        k = 0
        while len(pts) >= 3 and k < len(pts):
            a, b, c = pts[k - 1], pts[k], pts[(k + 1) % len(pts)]
            base = math.dist(a, c)
            cross = (c[0] - a[0]) * (b[1] - a[1]) - (c[1] - a[1]) * (b[0] - a[0])
            off = abs(cross) / base if base > DUPLICATE_M else math.dist(a, b)
            if off < COLLINEAR_M or base <= DUPLICATE_M:
                pts.pop(k)
                changed = True
                continue
            k += 1
    return np.asarray(pts, dtype=np.float64).reshape(-1, 2)


def clean_ring(points: F64 | Sequence[tuple[float, float]]) -> RingResult:
    """Clean one ring (see the module docstring). Orientation is left as found."""
    ring = _dedupe(np.asarray(points, dtype=np.float64).reshape(-1, 2))
    if len(ring) < 3:
        return RingResult(None, ("fewer than 3 distinct points",))
    if not self_intersections(ring):
        if abs(signed_area(ring)) < MIN_RING_AREA_M2:
            return RingResult(None, ("ring has no area",))
        return RingResult(ring)
    loops = [_dedupe(lp) for lp in _simple_loops(ring)]
    loops = [lp for lp in loops if len(lp) >= 3 and not self_intersections(lp)]
    if not loops:
        return RingResult(None, ("self-intersecting and could not be cut into simple loops",))
    areas = [abs(signed_area(lp)) for lp in loops]
    best = int(np.argmax(areas))
    if areas[best] < MIN_RING_AREA_M2:
        return RingResult(None, ("self-intersecting; no loop of usable area",))
    dropped = float(sum(areas) - areas[best])
    note = (
        f"self-intersecting: cut into {len(loops)} loop(s), kept the largest "
        f"({areas[best]:.1f} m2), dropped {dropped:.1f} m2"
    )
    return RingResult(loops[best], (note,), dropped, True)


def oriented(ring: F64, ccw: bool) -> F64:
    if (signed_area(ring) > 0) != ccw:
        out: F64 = ring[::-1].copy()
        return out
    return ring


def rings_touch(a: F64, b: F64, eps: float = DUPLICATE_M) -> bool:
    pa, qa = a, _next(a)
    pb, qb = b, _next(b)
    hit = _segments_touch(pa[:, None], qa[:, None], pb[None], qb[None], eps)
    return bool(hit.any())


# --------------------------------------------------------------------------------------
# Tags
# --------------------------------------------------------------------------------------

_FEET = 0.3048


def parse_length_m(text: str | None) -> tuple[float | None, str | None]:
    """A length tag in metres: ``12``, ``12 m``, ``12,5``, ``40'``, ``40 ft``,
    ``10'6"``; the first of ``a;b`` values. Returns (value, problem)."""
    if text is None:
        return None, None
    raw = text.split(";")[0].strip().lower()
    if not raw:
        return None, None
    try:
        if "'" in raw or "ft" in raw or '"' in raw:
            s = raw.replace("ft", "'").replace(" ", "")
            feet, _, rest = s.partition("'")
            inches = rest.replace('"', "").strip()
            value = float(feet or 0) * _FEET + (float(inches) * _FEET / 12 if inches else 0.0)
        else:
            value = float(raw.removesuffix("m").strip().replace(",", "."))
    except ValueError:
        return None, f"unreadable length {text!r}"
    if not math.isfinite(value):
        return None, f"unreadable length {text!r}"
    return value, None


def parse_count(text: str | None) -> tuple[float | None, str | None]:
    if text is None:
        return None, None
    raw = text.split(";")[0].strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        return None, f"unreadable count {text!r}"
    if not math.isfinite(value) or value < 0:
        return None, f"unreadable count {text!r}"
    return value, None


def type_class_for(
    tags: Mapping[str, str],
    building_tag: str,
    on_campus: bool,
    *,
    overture: bool = False,
    subtype: str | None = None,
) -> str:
    """The class from the building value, then use tags, then (Overture input only) the
    extra class values and the subtype, then the campus."""
    cls = TYPE_CLASSES.get(building_tag)
    if cls is not None:
        return cls
    amenity = tags.get("amenity")
    if amenity is not None:
        return AMENITY_CLASSES.get(amenity, "commercial")
    if tags.get("shop"):
        return "retail"
    if overture:
        cls = EXTRA_CLASSES.get(building_tag) or SUBTYPE_CLASSES.get(subtype or "")
        if cls is not None:
            return cls
    if on_campus:
        return "university"
    return "unknown"


_USE_KEYS = ("amenity", "shop", "addr:housenumber", "addr:street")
_Parser = Callable[[str | None], tuple[float | None, str | None]]


def _num(tags: Mapping[str, str], key: str, problems: list[str], parse: _Parser) -> float | None:
    value, problem = parse(tags.get(key))
    if problem:
        problems.append(f"{key}: {problem}")
    return value


# --------------------------------------------------------------------------------------
# Building the set
# --------------------------------------------------------------------------------------


def _join_rings(ways: list[tuple[str, ...]]) -> tuple[list[tuple[str, ...]], int]:
    """Join member ways that share end nodes into closed rings. Returns the rings and
    the number of chains that did not close (those are not used)."""
    pending = [list(w) for w in ways if len(w) >= 2]
    rings: list[tuple[str, ...]] = []
    open_count = 0
    while pending:
        ring = pending.pop(0)
        while ring[0] != ring[-1]:
            for i, w in enumerate(pending):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                elif w[0] == ring[0]:
                    ring = w[:0:-1] + ring
                else:
                    continue
                pending.pop(i)
                break
            else:
                open_count += 1
                break
        if ring[0] == ring[-1]:
            rings.append(tuple(ring))
    return rings, open_count


@dataclass
class _Candidate:
    fid: str
    kind: Literal["building", "part"]
    tags: dict[str, str]
    outer_refs: tuple[str, ...]
    outer: F64
    holes: list[F64]


def build_buildings(
    raw: RawBuildings,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    *,
    min_area_m2: float = MIN_AREA_M2,
) -> BuildingSet:
    """Clean building records from the raw form. Deterministic: inputs are walked in
    ID order and the output is sorted by ID."""
    projected: dict[str, tuple[float, float]] = {}

    def xy(refs: Iterable[str]) -> F64 | None:
        pts = []
        for ref in refs:
            if ref not in raw.nodes:
                return None
            if ref not in projected:
                projected[ref] = frame.to_local(*raw.nodes[ref])
            pts.append(projected[ref])
        return np.asarray(pts, dtype=np.float64).reshape(-1, 2)

    dropped: list[tuple[str, str]] = []
    repaired: list[tuple[str, str]] = []
    where: dict[str, DroppedShape] = {}

    def shape_of(fid: str, pts: F64 | None) -> None:
        if pts is None or len(pts) == 0:
            return
        prov = raw.provenance.get(fid.split("#", 1)[0])
        machine = bool(prov.machine) if prov is not None else False
        if len(pts) >= 3:
            area = abs(signed_area(pts))
            cx, cy = ring_centroid(oriented(pts, ccw=True)) if area > 1e-6 else pts.mean(axis=0)
        else:
            area = 0.0
            cx, cy = pts.mean(axis=0)
        where[fid] = DroppedShape(round(float(cx), 2), round(float(cy), 2), round(area, 1), machine)

    ways = {w.feature_id: w for w in raw.ways}
    candidates: list[_Candidate] = []
    campuses: list[Campus] = []
    in_relation: set[str] = set()

    def kind_of(tags: Mapping[str, str]) -> Literal["building", "part"] | None:
        if "building" in tags:
            return "building"
        if "building:part" in tags:
            return "part"
        return None

    for rel in raw.relations:
        tags = rel.tag_map()
        if tags.get("type") != "multipolygon":
            continue
        member_rings: dict[str, list[tuple[str, ...]]] = {}
        opened = 0
        for role in ("outer", "inner"):
            member_ways = [
                ways[m.ref].node_refs
                for m in rel.members
                if m.kind == "way" and m.ref in ways and (m.role or "outer") == role
            ]
            rings, open_count = _join_rings(member_ways)
            member_rings[role] = rings
            opened += open_count
        kind = kind_of(tags)
        if opened:
            dropped.append((rel.feature_id, f"{opened} member chain(s) did not close"))
        if kind is None:
            if tags.get("amenity") in ("university", "college"):
                rings_xy = [
                    r
                    for ring in member_rings["outer"] + member_rings["inner"]
                    if (r := xy(ring[:-1])) is not None
                ]
                if rings_xy:
                    campuses.append(
                        Campus(rel.feature_id, tags["amenity"], tags.get("name"), tuple(rings_xy))
                    )
            continue
        for m in rel.members:
            if m.kind == "way" and (m.role or "outer") == "outer":
                in_relation.add(m.ref)
        outers = sorted(member_rings["outer"], key=lambda r: min(r))
        inner_xy = [p for ring in member_rings["inner"] if (p := xy(ring[:-1])) is not None]
        for k, ring in enumerate(outers):
            pts = xy(ring[:-1])
            if pts is None:
                dropped.append((rel.feature_id, "outer ring references missing nodes"))
                continue
            fid = rel.feature_id if len(outers) == 1 else f"{rel.feature_id}#{k}"
            rel_holes = [h for h in inner_xy if point_in_ring(float(h[0, 0]), float(h[0, 1]), pts)]
            candidates.append(_Candidate(fid, kind, tags, ring, pts, rel_holes))
    for way in raw.ways:
        tags = way.tag_map()
        kind = kind_of(tags)
        refs = way.node_refs
        closed = len(refs) >= 4 and refs[0] == refs[-1]
        if kind is None:
            if tags.get("amenity") in ("university", "college") and closed:
                pts = xy(refs[:-1])
                if pts is not None:
                    campuses.append(
                        Campus(way.feature_id, tags["amenity"], tags.get("name"), (pts,))
                    )
            continue
        if way.feature_id in in_relation:
            dropped.append((way.feature_id, "also the outer ring of a building relation"))
            continue
        if not closed:
            dropped.append((way.feature_id, "way is not closed"))
            shape_of(way.feature_id, xy(refs))
            continue
        pts = xy(refs[:-1])
        if pts is None:
            dropped.append((way.feature_id, "references missing nodes"))
            continue
        candidates.append(_Candidate(way.feature_id, kind, tags, refs, pts, []))

    lo, hi = extent
    cleaned: list[tuple[_Candidate, F64, list[F64]]] = []
    for cand in sorted(candidates, key=lambda c: c.fid):
        tags = cand.tags
        value = tags.get("building") if cand.kind == "building" else tags.get("building:part")
        if value == "no":
            dropped.append((cand.fid, "building=no"))
            shape_of(cand.fid, cand.outer)
            continue
        layer_text = tags.get("layer", "").split(";")[0].strip()
        try:
            layer = int(layer_text) if layer_text else 0
        except ValueError:
            layer = 0
        if tags.get("location") == "underground" or layer < 0:
            dropped.append((cand.fid, "underground"))
            shape_of(cand.fid, cand.outer)
            continue
        res = clean_ring(cand.outer)
        if res.ring is None:
            dropped.append((cand.fid, "outer ring: " + "; ".join(res.notes)))
            shape_of(cand.fid, cand.outer)
            continue
        if res.repaired:
            repaired.append((cand.fid, "outer ring " + "; ".join(res.notes)))
        outer = oriented(res.ring, ccw=True)
        if (
            outer[:, 0].min() < lo
            or outer[:, 0].max() > hi
            or outer[:, 1].min() < lo
            or (outer[:, 1].max() > hi)
        ):
            dropped.append((cand.fid, "not wholly inside the extent"))
            shape_of(cand.fid, outer)
            continue
        holes: list[F64] = []
        for h_index, hole in enumerate(cand.holes):
            hres = clean_ring(hole)
            why = None
            if hres.ring is None:
                why = "; ".join(hres.notes)
            elif hres.repaired:
                why = "self-intersecting"
            else:
                hole_ring = oriented(hres.ring, ccw=False)
                if not all(point_in_ring(float(px), float(py), outer) for px, py in hole_ring):
                    why = "not inside the outer ring"
                elif rings_touch(hole_ring, outer):
                    why = "touches the outer ring"
                elif any(rings_touch(hole_ring, other) for other in holes):
                    why = "touches another hole"
                else:
                    holes.append(hole_ring)
            if why is not None:
                repaired.append((cand.fid, f"hole {h_index} dropped: {why}"))
        area = abs(signed_area(outer)) - sum(abs(signed_area(h)) for h in holes)
        if area < min_area_m2:
            dropped.append((cand.fid, f"{area:.1f} m2 is below {min_area_m2:.0f} m2"))
            shape_of(cand.fid, outer)
            continue
        cleaned.append((cand, outer, holes))

    # Shared nodes between buildings (attached walls) and parts covering outlines.
    node_owners: dict[str, set[str]] = {}
    for cand, _, _ in cleaned:
        for ref in set(cand.outer_refs):
            node_owners.setdefault(ref, set()).add(cand.fid)
    shared: dict[str, dict[str, int]] = {}
    for owners in node_owners.values():
        if len(owners) < 2:
            continue
        for a in owners:
            for b in owners:
                if a != b:
                    shared.setdefault(a, {}).setdefault(b, 0)
                    shared[a][b] += 1
    kinds = {cand.fid: cand.kind for cand, _, _ in cleaned}
    # Each part belongs to the smallest outline its centre lies in.
    outlines = [
        (cand.fid, outer, holes) for cand, outer, holes in cleaned if cand.kind == "building"
    ]
    outline_area = {fid: _ring_area(outer, holes) for fid, outer, holes in outlines}
    box_lo = np.array([outer.min(axis=0) for _, outer, _ in outlines]).reshape(-1, 2)
    box_hi = np.array([outer.max(axis=0) for _, outer, _ in outlines]).reshape(-1, 2)
    parent: dict[str, str] = {}
    part_area: dict[str, float] = {}
    for cand, p_outer, p_holes in cleaned:
        if cand.kind != "part" or not outlines:
            continue
        cx, cy = ring_centroid(p_outer)
        near = np.nonzero(
            (box_lo[:, 0] <= cx)
            & (cx <= box_hi[:, 0])
            & (box_lo[:, 1] <= cy)
            & (cy <= box_hi[:, 1])
        )[0]
        hits = [outlines[i][0] for i in near if point_in_ring(cx, cy, outlines[i][1])]
        if hits:
            smallest = min(hits, key=lambda fid: (outline_area[fid], fid))
            parent[cand.fid] = smallest
            part_area[smallest] = part_area.get(smallest, 0.0) + _ring_area(p_outer, p_holes)
    by_parts = {fid for fid, a in part_area.items() if a >= PARTS_COVER_SHARE * outline_area[fid]}

    out: list[Building] = []
    for cand, outer, holes in cleaned:
        owner = parent.get(cand.fid)
        if owner is not None and owner not in by_parts:
            dropped.append((cand.fid, f"a part of {owner}, which is drawn whole"))
            shape_of(cand.fid, outer)
            continue
        tags = cand.tags
        problems: list[str] = []

        cx, cy = ring_centroid(outer)
        on_campus = any(c.contains(cx, cy) for c in campuses)
        value = tags.get("building") if cand.kind == "building" else tags.get("building:part")
        building_tag = value or "yes"
        area = abs(signed_area(outer)) - sum(abs(signed_area(h)) for h in holes)
        attached = any(
            n >= 2 and kinds.get(other) == cand.kind
            for other, n in shared.get(cand.fid, {}).items()
        )
        prov = raw.provenance.get(cand.fid.split("#", 1)[0])
        out.append(
            Building(
                id=cand.fid,
                kind=cand.kind,
                outer=outer,
                holes=tuple(holes),
                type_class=type_class_for(
                    tags,
                    building_tag,
                    on_campus,
                    overture=prov is not None,
                    subtype=prov.subtype if prov is not None else None,
                ),
                building_tag=building_tag,
                area_m2=area,
                centroid=(cx, cy),
                tag_height_m=_num(tags, "height", problems, parse_length_m),
                tag_min_height_m=_num(tags, "min_height", problems, parse_length_m),
                tag_levels=_num(tags, "building:levels", problems, parse_count),
                tag_min_level=_num(tags, "building:min_level", problems, parse_count),
                tag_roof_shape=tags.get("roof:shape"),
                tag_roof_levels=_num(tags, "roof:levels", problems, parse_count),
                tag_roof_height_m=_num(tags, "roof:height", problems, parse_length_m),
                tag_problems=tuple(problems),
                name=tags.get("name"),
                use_tags=tuple((k, tags[k]) for k in _USE_KEYS if k in tags),
                attached=attached,
                has_parts=cand.fid in by_parts,
                on_campus=on_campus,
            )
        )
        if prov is not None:
            out[-1] = replace(
                out[-1],
                datasets=prov.datasets,
                machine=prov.machine,
                osm_ref=prov.osm_ref,
                estimated_height_m=prov.estimated_height_m,
                estimated_height_dataset=prov.estimated_height_dataset,
            )
    # The parts of an outline drawn by its parts take its class when they have none.
    whole = {bld.id: bld for bld in out if bld.kind == "building"}
    for i, bld in enumerate(out):
        owner = parent.get(bld.id)
        if owner is not None and bld.type_class == "unknown":
            out[i] = replace(bld, type_class=whole[owner].type_class)
    out.sort(key=lambda b: b.id)
    campuses.sort(key=lambda c: c.id)
    notes = (
        f"{len(out)} buildings ({sum(b.kind == 'part' for b in out)} parts), "
        f"{len(dropped)} dropped, {len(repaired)} repairs, {len(campuses)} campus outline(s)",
    )
    return BuildingSet(
        tuple(out),
        tuple(campuses),
        tuple(sorted(dropped)),
        tuple(sorted(repaired)),
        notes,
        {k: where[k] for k in sorted(where)},
    )
