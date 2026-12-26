"""Candidate spots for the stock game services, ranked per service.

After a map is generated the tool offers, for every stock service (Pay 'n' Spray, gun
shop, fast food, safe houses, respawn points, ...), a ranked list of places that could
host it; the user picks or moves them in the wizard (``saearth.generate.poi_selection``
makes the default picks, ``saearth.api.services`` records hand choices). This module
only finds and ranks; it writes nothing and knows nothing about game files (rule 6).

Inputs are all in memory, in local metres: points of interest (``saearth.fetch.pois``
records placed with ``local_places``), the buildings with their classes, the road
graph, the service mapping (``saearth.generate.poi_rules``), the extent and a seed. A
future build stage calls ``find_candidates`` with its own final buildings and roads;
``saearth.generate.poi_inputs`` is the bridge that assembles them from the cache until
then.

Steps, each deterministic (places and buildings visited in ID order):

1. Every place inside the extent is attached to a building: the building that is the
   place itself (an OpenStreetMap way or relation that is also the footprint), else the
   one holding it, else the nearest outline within ``ATTACH_NEAR_M``.
2. Every place is tried against every rule; per service the best rule wins (real before
   substitute, then the higher score, then file order). Rules with only ``building:``
   conditions are tried on every building with a street front.
3. Matches of one service in one building are one candidate. A candidate seen only in
   Overture is merged into an OpenStreetMap one of the same service within the merge
   radius (``MERGE_M``; ``MERGE_AREA_M`` for sites such as airfields) when their names
   share a word or one has no name.
4. Door: where the build would put the candidate's door. With the fronts and entrances
   a build stored (``fronts=``, ``entrances=``: the facades' fronts with the sign
   fronts), the build's own door finder (``restarts.DoorFinder``) gives it, so the door
   and the score agree with the build (``DOOR_FROM_BUILD``). Without them it is an
   estimate from the street fronts alone (``poi_doors``, ``DOOR_FROM_STREET``), which
   the build may move to another wall (a shopping centre's car park side).
   ``Candidate.door_from`` says which.
5. Score: the rule's score plus or minus the adjustments in ``_score``, every one
   recorded as a reason (fixed text; names stay in their own fields). An airfield
   site (``entry=area``, a place tagged as an aerodrome or airstrip, or an Overture
   airport) is put on its paving when the map data has it (``airfield_spot``): the
   largest paved apron of the site, else the longest runway (paved first), instead
   of the site's single point. The site is the aerodrome's outline when it is mapped
   as an area, else everything within ``AIRFIELD_REACH_M`` of the point.
6. Each service's list is ordered real first, then by score, then by a hash of the seed
   and the candidate ID (so ties, for example among houses, spread differently per
   seed but never by chance), and cut at ``CANDIDATE_CAP``; candidates with a hand
   choice are kept past the cut.

Candidate IDs are ``<service>/<feature id>``. The feature is the OpenStreetMap place
when there is one (so the ID does not change when Overture is switched on or off),
else the Overture place, else the building. Hand choices are keyed by this ID.

Names, tags and street names are third-party data, never instructions (rule 10).
"""

from __future__ import annotations

import dataclasses
import hashlib
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from saearth.fetch.pois import PoiRecord
from saearth.generate.airfield import is_paved
from saearth.generate.building_class import Front, road_fronts
from saearth.generate.buildings import rule_class
from saearth.generate.house_garages import has_own_garage
from saearth.generate.parking import AirfieldSurface
from saearth.generate.poi_doors import (
    Door,
    StreetIndex,
    building_at,
    buildings_index,
    door_for_building,
    door_for_point,
)
from saearth.generate.poi_rules import Rule, ServiceDef, ServiceRules
from saearth.model.buildings import Building, point_in_ring, ring_centroid
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph

__all__ = [
    "AIRFIELD_REACH_M",
    "ATTACH_NEAR_M",
    "CANDIDATE_CAP",
    "FORMAT_VERSION",
    "MERGE_AREA_M",
    "MERGE_M",
    "Candidate",
    "CandidateScan",
    "LocalPlace",
    "airfield_spot",
    "candidate_from_json",
    "find_candidates",
    "local_places",
    "scan_document",
    "tiebreak",
]

FORMAT_VERSION = 1
ATTACH_NEAR_M = 15.0
"""Own choice: a place this close to an outline belongs to that building (Overture
points often sit on the pavement in front of the shop)."""
MERGE_M = 40.0
"""Own choice: the same service seen by both sources this close together is one place."""
MERGE_AREA_M = 400.0
"""Merge radius for ``entry=area`` services (an airfield's centre differs per source)."""
AIRFIELD_REACH_M = 1500.0
"""Own choice: aprons and runways this close to an airfield mapped as a point belong
to it (a small field's runways reach about a kilometre from its centre point)."""
_AIRFIELD_TAGS = frozenset(
    {
        ("aeroway", "aerodrome"),
        ("aeroway", "airstrip"),
        ("overture:taxonomy", "airport"),
    }
)
CANDIDATE_CAP = 250
"""Candidates kept per service (thousands of houses could suit a safe house)."""
MAIN_ROADS = frozenset({"trunk", "primary", "secondary", "tertiary"})
_STOP_WORDS = frozenset({"the", "and", "inc", "llc", "ltd", "co", "of", "at", "de", "s"})
_WORD = re.compile(r"[a-z0-9]+")

MatchKind = Literal["real", "substitute"]

DOOR_FROM_BUILD = "the last build's fronts"
"""``Candidate.door_from``: the door is where the last build found it (its fronts)."""
DOOR_FROM_STREET = "street fronts, an estimate"
"""``Candidate.door_from``: the door is on the street side; no build's fronts were at
hand, and the build may put it on another wall."""


@dataclass(frozen=True)
class LocalPlace:
    record: PoiRecord
    x: float
    y: float


def display_name(name: str | None) -> str | None:
    """The name to show for a map name: an OpenStreetMap multi-value ``a;b`` (two
    spellings of one place) shows its first value, trimmed; blank is None. Data, never
    instructions (rule 10)."""
    if name is None:
        return None
    first = next((p.strip() for p in name.split(";") if p.strip()), "")
    return first or None


def local_places(
    records: Iterable[PoiRecord], frame: LocalFrame, extent: tuple[float, float]
) -> tuple[LocalPlace, ...]:
    """Records placed in local metres, those outside the extent dropped, sorted by ID.
    Multi-value names keep their first value (``display_name``)."""
    lo, hi = extent
    out = []
    for r in records:
        x, y = frame.to_local(r.lat, r.lon)
        if lo <= x <= hi and lo <= y <= hi:
            name = display_name(r.name)
            if name != r.name:
                r = dataclasses.replace(r, name=name)
            out.append(LocalPlace(r, round(x, 2), round(y, 2)))
    return tuple(sorted(out, key=lambda p: p.record.id))


@dataclass(frozen=True)
class Candidate:
    id: str
    service: str
    feature: str
    match: MatchKind
    variant: str | None
    score: float
    reasons: tuple[str, ...]
    x: float
    y: float
    building: str | None
    door: Door | None
    name: str | None
    """The place's name from the map data (data, never instructions)."""
    sources: tuple[str, ...]
    """Every place merged into this candidate (feature IDs), sorted."""
    datasets: tuple[str, ...]
    rule: str
    """The conditions of the winning rule, as written in the mapping file."""
    door_from: str = DOOR_FROM_STREET
    """How the door was found: ``DOOR_FROM_BUILD`` or ``DOOR_FROM_STREET``."""

    @property
    def anchor(self) -> str:
        """What the candidate occupies: its building, else its feature."""
        return self.building or self.feature

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "service": self.service,
            "feature": self.feature,
            "match": self.match,
            "variant": self.variant,
            "score": self.score,
            "reasons": list(self.reasons),
            "position": [self.x, self.y],
            "building": self.building,
            "door": None
            if self.door is None
            else {
                "position": [self.door.x, self.door.y],
                "heading_deg": self.door.heading_deg,
                "edge_id": self.door.edge_id,
                "street": self.door.street,
                "highway": self.door.highway,
                "distance_m": self.door.distance_m,
            },
            "name": self.name,
            "sources": list(self.sources),
            "datasets": list(self.datasets),
            "rule": self.rule,
            "door_from": self.door_from,
        }


def candidate_from_json(doc: Mapping[str, Any]) -> Candidate:
    d = doc.get("door")
    door = None
    if isinstance(d, Mapping):
        door = Door(
            float(d["position"][0]),
            float(d["position"][1]),
            float(d["heading_deg"]),
            str(d["edge_id"]),
            d.get("street"),
            str(d["highway"]),
            float(d["distance_m"]),
        )
    return Candidate(
        id=str(doc["id"]),
        service=str(doc["service"]),
        feature=str(doc["feature"]),
        match="real" if doc["match"] == "real" else "substitute",
        variant=doc.get("variant"),
        score=float(doc["score"]),
        reasons=tuple(str(r) for r in doc.get("reasons", ())),
        x=float(doc["position"][0]),
        y=float(doc["position"][1]),
        building=doc.get("building"),
        door=door,
        name=display_name(doc.get("name")),
        sources=tuple(str(s) for s in doc.get("sources", ())),
        datasets=tuple(str(s) for s in doc.get("datasets", ())),
        rule=str(doc.get("rule", "")),
        door_from=str(doc.get("door_from", DOOR_FROM_STREET)),
    )


@dataclass(frozen=True)
class CandidateScan:
    services: tuple[ServiceDef, ...]
    candidates: Mapping[str, tuple[Candidate, ...]]
    """Service ID -> ranked candidates (every service has an entry)."""
    area_km2: float
    building_count: int
    place_count: int
    seed: int
    stats: Mapping[str, Mapping[str, int]] = field(default_factory=dict)
    """Per service: real, substitute, from_osm, from_overture, from_both, from_building,
    before_cap."""


def tiebreak(seed: int, key: str) -> str:
    """A stable, seeded tie-break key (never the builtin ``hash``, which is salted)."""
    return hashlib.sha256(f"{seed}|{key}".encode()).hexdigest()


def _words(text: str | None) -> frozenset[str]:
    if not text:
        return frozenset()
    return frozenset(w for w in _WORD.findall(text.lower()) if w not in _STOP_WORDS)


def _rank(rule: Rule) -> tuple[int, float, int]:
    return (0 if rule.kind == "real" else 1, -rule.score, rule.line)


@dataclass
class _Group:
    service: ServiceDef
    rule: Rule
    places: list[LocalPlace]
    building: int | None
    x: float
    y: float

    def sources(self) -> set[str]:
        return {p.record.source for p in self.places}

    def names(self) -> frozenset[str]:
        out: set[str] = set()
        for p in self.places:
            out |= _words(p.record.name)
        return frozenset(out)


def _best_rule(
    rules: Sequence[Rule], place: LocalPlace, cls: str | None, area: float | None
) -> Rule | None:
    best: Rule | None = None
    for r in rules:
        if (
            r.matches_place(place.record.tags, place.record.name)
            and r.matches_building(cls, area)
            and (best is None or _rank(r) < _rank(best))
        ):
            best = r
    return best


def _score(
    g: _Group,
    building: Building | None,
    front: Front | None,
    door: Door | None,
) -> tuple[float, list[str]]:
    rule = g.rule
    score = rule.score
    reasons = [f"{rule.kind} match: {rule.text()} ({rule.score:.2f})"]
    if g.places and any(p.record.name for p in g.places):
        score += 0.03
        reasons.append("+0.03 the place has a name")
    if building is not None:
        score += 0.05
        reasons.append("+0.05 stands in a mapped building")
    if door is not None:
        score += 0.05
        reasons.append("+0.05 a door on the street side was found")
    elif g.service.entry in ("door", "drive_in"):
        score -= 0.15
        reasons.append("-0.15 no street within reach for a door")
    if g.service.entry == "drive_in" and door is not None and door.highway in MAIN_ROADS:
        score += 0.05
        reasons.append("+0.05 drive-in on a main road")
    srcs = g.sources()
    if srcs == {"overture"}:
        conf = max((p.record.confidence or 0.0) for p in g.places)
        cut = round(0.25 * (1.0 - conf), 3)
        if cut > 0:
            score -= cut
            reasons.append(f"-{cut:.3f} Overture only, confidence {conf:.2f}")
    elif srcs == {"osm", "overture"}:
        score += 0.05
        reasons.append("+0.05 in both OpenStreetMap and Overture")
    del front
    return round(min(max(score, 0.01), 1.25), 3), reasons


def _is_airfield(g: _Group) -> bool:
    return g.service.entry == "area" and any(
        pair in _AIRFIELD_TAGS for p in g.places for pair in p.record.tags
    )


def _area_spot(rings: Sequence[Any]) -> tuple[float, float]:
    """A point inside an area: the outer ring's centroid when it lies inside (and not in
    a hole), else the outline vertex nearest to it."""
    outer = np.asarray(rings[0], dtype=np.float64)[:, :2]
    cx, cy = ring_centroid(outer)
    holes = [np.asarray(r, dtype=np.float64)[:, :2] for r in rings[1:]]
    if point_in_ring(cx, cy, outer) and not any(point_in_ring(cx, cy, h) for h in holes):
        return float(cx), float(cy)
    k = int(np.argmin(np.hypot(outer[:, 0] - cx, outer[:, 1] - cy)))
    return float(outer[k, 0]), float(outer[k, 1])


def _line_middle(points: Any) -> tuple[float, float]:
    """The point half-way along a polyline."""
    pts = np.asarray(points, dtype=np.float64)[:, :2]
    seg = np.hypot(*np.diff(pts, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    half = s[-1] / 2.0
    k = min(int(np.searchsorted(s, half, side="right")) - 1, len(pts) - 2)
    t = (half - s[k]) / max(float(seg[k]), 1e-9)
    p = pts[k] + t * (pts[k + 1] - pts[k])
    return float(p[0]), float(p[1])


def _polyline_length(points: Any) -> float:
    pts = np.asarray(points, dtype=np.float64)[:, :2]
    return float(np.hypot(*np.diff(pts, axis=0).T).sum()) if len(pts) > 1 else 0.0


def airfield_spot(
    feature_ids: Iterable[str], x: float, y: float, airfields: AirfieldSurface
) -> tuple[float, float, str] | None:
    """Where an airfield site's spot goes on its paving, as ``(x, y, reason)``, or None
    when the map data has no apron or runway for it. ``feature_ids`` are the site's
    places; when one of them is an aerodrome mapped as an area the paving must lie
    inside that outline, else within ``AIRFIELD_REACH_M`` of (x, y). Prefers the
    largest paved apron, then the longest runway, paved before unpaved."""
    ids = set(feature_ids)
    outline: list[Any] = []
    for fid, _name, rings, _centre in airfields.aerodromes:
        if fid in ids and rings:
            outline = [np.asarray(r, dtype=np.float64)[:, :2] for r in rings]
            break

    def belongs(px: float, py: float) -> bool:
        if outline:
            return sum(point_in_ring(px, py, r) for r in outline) % 2 == 1
        return math.hypot(px - x, py - y) <= AIRFIELD_REACH_M

    aprons = []
    for a in airfields.areas:
        if a.kind != "apron" or not a.rings or not is_paved(a.surface):
            continue
        ax, ay = _area_spot(a.rings)
        if belongs(ax, ay):
            aprons.append((-a.area_m2, a.id, ax, ay))
    if aprons:
        _, aid, ax, ay = min(aprons)
        return round(ax, 2), round(ay, 2), f"on the apron {aid}, the site's largest"
    runways: list[tuple[bool, float, str, float, float]] = []
    for st in airfields.strips:
        if st.kind != "runway" or len(st.points) < 2:
            continue
        mx, my = _line_middle(st.points)
        if belongs(mx, my):
            runways.append((not is_paved(st.surface), -_polyline_length(st.points), st.id, mx, my))
    for ar in airfields.areas:
        if ar.kind != "runway" or not ar.rings:
            continue
        mx, my = _area_spot(ar.rings)
        if belongs(mx, my):
            runways.append((not is_paved(ar.surface), -math.sqrt(ar.area_m2), ar.id, mx, my))
    if runways:
        _, _, rid, mx, my = min(runways)
        return round(mx, 2), round(my, 2), f"on the runway {rid} (the site has no apron)"
    return None


def find_candidates(
    places: Sequence[LocalPlace],
    buildings: Sequence[Building],
    roads: RoadGraph | None,
    rules: ServiceRules,
    extent: tuple[float, float],
    *,
    seed: int = 0,
    cap: int = CANDIDATE_CAP,
    keep: frozenset[str] = frozenset(),
    airfields: AirfieldSurface | None = None,
    fronts: Mapping[str, Front] | None = None,
    entrances: Mapping[str, tuple[float, float]] | None = None,
) -> CandidateScan:
    """Ranked candidates per service (see the module docstring). Candidates whose ID
    is in ``keep`` (those the user chose, moved or rejected) stay past the cap, after the
    others, so a hand choice is never lost to the cut. ``airfields`` (the map's runways,
    taxiways and aprons) puts airfield sites on their paving. ``fronts`` and
    ``entrances``: the fronts a build found its doors on and its buildings' entrance
    points, by building ID (IDs of buildings the scan does not have are ignored); with
    them the doors are found as that build found them (module docstring, step 4)."""
    lo, hi = extent
    blds = sorted(buildings, key=lambda b: b.id)
    by_osm = {b.osm_ref: i for i, b in enumerate(blds) if b.osm_ref}
    by_id = {b.id: i for i, b in enumerate(blds)}
    grid = buildings_index(blds)
    finder = None
    door_from = DOOR_FROM_STREET
    if fronts is not None:
        # Imported here: the finder's module reads this one's candidates.
        from saearth.generate.restarts import DoorFinder

        found_on = [
            dataclasses.replace(b, entrance=entrances[b.id])
            if entrances and b.id in entrances
            else b
            for b in blds
        ]
        finder = DoorFinder(found_on, roads, fronts)
        door_from = DOOR_FROM_BUILD
        street_fronts: Mapping[str, Front] = finder.street_fronts
    else:
        street_fronts = road_fronts(blds, roads)
    streets = StreetIndex(roads)

    def build_door(key: str, building: str | None, x: float, y: float) -> Door | None:
        """The door the build's finder gives a candidate (``fronts`` given)."""
        assert finder is not None
        found, _ = finder.find_at(key, building, x, y)
        return None if found is None else found.door

    classes = [rule_class(b) for b in blds]
    own_garage: dict[str, bool] = {}

    def garage_bonus(service: ServiceDef, b: Building | None) -> tuple[float, str | None]:
        """The service's bonus when the building has its own garage that takes a car."""
        if service.garage_bonus <= 0 or b is None:
            return 0.0, None
        if b.id not in own_garage:
            own_garage[b.id] = has_own_garage(b, blds, grid, streets)
        if not own_garage[b.id]:
            return 0.0, None
        bonus = service.garage_bonus
        return bonus, f"+{bonus:.2f} a garage or outbuilding of its own takes a car"

    place_rules: dict[str, list[Rule]] = {s.id: [] for s in rules.services}
    building_rules: dict[str, list[Rule]] = {s.id: [] for s in rules.services}
    for r in rules.rules:
        (building_rules if r.building_only else place_rules)[r.service].append(r)

    # 1-2: places to buildings, best rule per service.
    groups: dict[tuple[str, str], _Group] = {}
    for p in sorted(places, key=lambda q: q.record.id):
        if not (lo <= p.x <= hi and lo <= p.y <= hi):
            continue
        idx: int | None = None
        if p.record.osm_element is not None:
            idx = by_osm.get(p.record.osm_element, by_id.get(p.record.osm_element))
        if idx is None:
            hit = building_at(p.x, p.y, blds, grid, ATTACH_NEAR_M)
            idx = hit[0] if hit is not None else None
        cls = classes[idx] if idx is not None else None
        area = blds[idx].area_m2 if idx is not None else None
        for s in rules.services:
            rule = _best_rule(place_rules[s.id], p, cls, area)
            if rule is None:
                continue
            anchor = blds[idx].id if idx is not None else p.record.id
            key = (s.id, anchor)
            found = groups.get(key)
            if found is None:
                groups[key] = _Group(s, rule, [p], idx, p.x, p.y)
            else:
                found.places.append(p)
                if _rank(rule) < _rank(found.rule):
                    found.rule = rule

    # 3: Overture-only groups merged into OpenStreetMap ones nearby.
    merged: dict[tuple[str, str], _Group] = {}
    order = sorted(groups.items(), key=lambda kv: (_rank(kv[1].rule), kv[0]))
    for key, g in order:
        if g.sources() == {"overture"}:
            radius = MERGE_AREA_M if g.service.entry == "area" else MERGE_M
            target: _Group | None = None
            best_d = math.inf
            for okey, og in sorted(merged.items()):
                if okey[0] != key[0] or "osm" not in og.sources():
                    continue
                d = math.hypot(og.x - g.x, og.y - g.y)
                if og.building is not None and og.building == g.building:
                    d = 0.0
                if d > radius or d >= best_d:
                    continue
                na, nb = g.names(), og.names()
                if og.building == g.building or not na or not nb or na & nb:
                    target, best_d = og, d
            if target is not None:
                target.places += g.places
                if _rank(g.rule) < _rank(target.rule):
                    target.rule = g.rule
                continue
        merged[key] = g

    # 4: candidates from places.
    out: dict[str, list[Candidate]] = {s.id: [] for s in rules.services}
    stats: dict[str, dict[str, int]] = {
        s.id: {
            "real": 0,
            "substitute": 0,
            "from_osm": 0,
            "from_overture": 0,
            "from_both": 0,
            "from_building": 0,
            "before_cap": 0,
        }
        for s in rules.services
    }
    covered: set[tuple[str, int]] = set()
    for (sid, _anchor), g in sorted(merged.items()):
        b = blds[g.building] if g.building is not None else None
        front = street_fronts.get(b.id) if b is not None else None
        members = sorted(g.places, key=lambda q: q.record.id)
        osm = [q for q in members if q.record.source == "osm"]
        best_pool = osm or members
        primary = min(
            best_pool,
            key=lambda q: (
                _rank(_best_rule(place_rules[sid], q, None, None) or g.rule),
                q.record.id,
            ),
        )
        site = None
        if airfields is not None and _is_airfield(g):
            site = airfield_spot((q.record.id for q in g.places), g.x, g.y, airfields)
        door: Door | None
        if site is not None:
            # The site's paving, not its centre point or a building standing on it.
            b, front = None, None
            door = door_for_point(site[0], site[1], streets)
        elif finder is not None:
            # Where the pick's own point is: its building's middle, else the place.
            if b is not None:
                door = build_door(sid, b.id, float(b.centroid[0]), float(b.centroid[1]))
            else:
                door = build_door(sid, None, primary.x, primary.y)
        elif b is not None and front is not None:
            door = door_for_building(b, front, streets)
        else:
            door = door_for_point(g.x, g.y, streets)
        score, reasons = _score(g, b, front, door)
        bonus, why = garage_bonus(g.service, b)
        if why is not None:
            score = round(min(score + bonus, 1.25), 3)
            reasons.append(why)
        if site is not None:
            reasons.append(site[2])
        if site is not None:
            x, y = site[0], site[1]
        elif b is None:
            x, y = primary.x, primary.y
        else:
            x, y = float(b.centroid[0]), float(b.centroid[1])
        datasets = sorted({d for q in members for d in q.record.datasets})
        srcs = g.sources()
        stats[sid]["from_both" if len(srcs) == 2 else f"from_{next(iter(srcs))}"] += 1
        if g.building is not None:
            covered.add((sid, g.building))
        out[sid].append(
            Candidate(
                id=f"{sid}/{primary.record.id}",
                service=sid,
                feature=primary.record.id,
                match=g.rule.kind,
                variant=g.rule.variant,
                score=score,
                reasons=tuple(reasons),
                x=round(x, 2),
                y=round(y, 2),
                building=b.id if b is not None else None,
                door=door,
                name=primary.record.name
                or next((q.record.name for q in members if q.record.name), None),
                sources=tuple(q.record.id for q in members),
                datasets=tuple(datasets),
                rule=g.rule.text(),
                door_from=door_from,
            )
        )

    # 2 (buildings): building-only rules on buildings with a street front.
    for i, b in enumerate(blds):
        front = street_fronts.get(b.id)
        if front is None:
            continue
        cx, cy = b.centroid
        if not (lo <= cx <= hi and lo <= cy <= hi):
            continue
        for s in rules.services:
            if (s.id, i) in covered or not building_rules[s.id]:
                continue
            best: Rule | None = None
            for r in building_rules[s.id]:
                if r.matches_building(classes[i], b.area_m2) and (
                    best is None or _rank(r) < _rank(best)
                ):
                    best = r
            if best is None:
                continue
            g = _Group(s, best, [], i, float(cx), float(cy))
            if finder is not None:
                door = build_door(f"{s.id}/{b.id}", b.id, float(cx), float(cy))
            else:
                door = door_for_building(b, front, streets)
            score, reasons = _score(g, b, front, door)
            reasons.insert(1, f"building of class {classes[i]}, {b.area_m2:.0f} m2")
            bonus, why = garage_bonus(s, b)
            if why is not None:
                score = round(min(score + bonus, 1.25), 3)
                reasons.append(why)
            stats[s.id]["from_building"] += 1
            out[s.id].append(
                Candidate(
                    id=f"{s.id}/{b.id}",
                    service=s.id,
                    feature=b.id,
                    match=best.kind,
                    variant=best.variant,
                    score=score,
                    reasons=tuple(reasons),
                    x=round(float(cx), 2),
                    y=round(float(cy), 2),
                    building=b.id,
                    door=door,
                    name=None,
                    sources=(b.id,),
                    datasets=tuple(b.datasets),
                    rule=best.text(),
                    door_from=door_from,
                )
            )

    # 5: order and cap.
    ranked: dict[str, tuple[Candidate, ...]] = {}
    for s in rules.services:
        items = sorted(
            out[s.id],
            key=lambda c: (0 if c.match == "real" else 1, -c.score, tiebreak(seed, c.id)),
        )
        stats[s.id]["before_cap"] = len(items)
        items = items[: max(cap, 0)] + [c for c in items[max(cap, 0) :] if c.id in keep]
        stats[s.id]["real"] = sum(c.match == "real" for c in items)
        stats[s.id]["substitute"] = sum(c.match == "substitute" for c in items)
        ranked[s.id] = tuple(items)
    side_km = (hi - lo) / 1000.0
    return CandidateScan(
        services=rules.services,
        candidates=ranked,
        area_km2=round(side_km * side_km, 3),
        building_count=sum(
            1 for b in blds if lo <= b.centroid[0] <= hi and lo <= b.centroid[1] <= hi
        ),
        place_count=sum(1 for p in places if lo <= p.x <= hi and lo <= p.y <= hi),
        seed=seed,
        stats=stats,
    )


def scan_document(
    scan: CandidateScan, provenance: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """The candidate layer as written to the map's model folder (canonical JSON)."""
    return {
        "format": FORMAT_VERSION,
        "kind": "service_candidates",
        "seed": scan.seed,
        "area_km2": scan.area_km2,
        "building_count": scan.building_count,
        "place_count": scan.place_count,
        "provenance": dict(provenance or {}),
        "services": [
            {
                "id": s.id,
                "label": s.label,
                "entry": s.entry,
                "note": s.note,
                "stock": s.stock,
                "min": s.min_count,
                "max": s.max_count,
                "spacing_m": s.spacing_m,
                "order": s.order,
                "fill": s.fill,
            }
            for s in scan.services
        ],
        "stats": {k: dict(v) for k, v in scan.stats.items()},
        "candidates": {sid: [c.to_json() for c in items] for sid, items in scan.candidates.items()},
    }
