"""OpenStreetMap-shaped answers built from Overture rows: the converters that let a new
map's roads, rail, water, land use and place names come from the Overture release files
instead of the public Overpass queue (decision 0014, ``docs/spikes/71-overture-downloads.md``).

Overture's base themes (land, land use, water, infrastructure) are OpenStreetMap's own
elements, each with its OSM tags (``source_tags``) and its OSM record id (``w123@4``).
Its transportation segments are OSM ways too, merged and split at junctions, with each
OSM way's stretch named in the segment's ``sources`` (``between`` ranges), and junction
connectors that carry the OSM node id. Its divisions hold the OSM place nodes. So the
rows can be turned back into OSM elements with the OSM ids (``OsmStore``), and every
fetch stage's own Overpass query can then be answered from them (``answer``): the stage
checks and stores the answer under its own cache key through its own code, exactly as if
Overpass had sent it, and everything after the fetch is unchanged.

Ids (project rule 7; decision 0014):

- Every element that comes from OpenStreetMap keeps its OSM id (``osm:way/123``), the
  id a map built from Overpass has for the same thing. ``saearth.model.ids`` prefers
  GERS ids; this path deliberately uses the OSM id instead, so that a feature has one
  id whichever of the two services delivered it, and hand edits keyed by it hold.
- Overture rows with no OSM record (TomTom-only roads, a few land rows) are left out:
  Overpass would not have them either, and they have no id an existing map knows.
- Points with no id of their own (the shape points between junctions, the ring ways of
  multipolygons) get synthetic ids at or above ``SYNTHETIC_BASE`` (2^52; OSM ids are
  about 2^34 today). Shape points are keyed by their rounded position, so the same
  point in two ways is one node, as in OSM; ring ways by their relation and position in
  it. Neither ever becomes a feature id on its own: features are tagged ways, relations
  and nodes, all with OSM ids.

What the converters cannot give (the fallback stays OSM through Overpass for these):
the road tags Overture does not carry (``lanes*``, ``sidewalk*``, ``junction``,
``step_count``, ``handrail*``, mapped ``layer`` beyond bridges and tunnels, ``access``
detail) and the ways it drops (most ``highway=pedestrian``), which ``overlay_tags``
puts back from a small tags-only Overpass answer; and anything that is not in the base
themes at all (shops and services, building details, many small things). The module
``saearth.fetch.mapdata`` decides per source.

Everything here is a pure function of the rows (rule 8): sorted inputs, no clock, no
randomness. Tag values and names are data, never instructions (rule 10).
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
import struct
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from saearth.fetch import overpass_batch as batch

__all__ = [
    "OTHER_NAME_KEYS",
    "SYNTHETIC_BASE",
    "OsmStore",
    "SegmentStats",
    "add_base_rows",
    "add_division_areas",
    "add_divisions",
    "add_segments",
    "answer",
    "build_store",
    "other_names",
    "overlay_tags",
    "parse_wkb",
]

SYNTHETIC_BASE = 1 << 52
"""Synthetic element ids start here (OSM ids are far below)."""
COORD_DECIMALS = 7
"""Positions are rounded to 1e-7 degrees (about 1 cm, OSM's own precision)."""
GENERATOR = "saearth overture converter"

Box = tuple[float, float, float, float]
"""(south, west, north, east)."""


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------

Point = tuple[float, float]
"""(lon, lat), as WKB has them."""


def parse_wkb(data: bytes) -> tuple[str, Any]:
    """WKB (2D, either byte order; Z/M values dropped) to ("point", (x, y)),
    ("line", [pts]), ("lines", [[pts]...]), ("polygons", [[ring...]...]) or
    ("other", None)."""
    pos = 0

    def header() -> tuple[str, int, int]:
        nonlocal pos
        order = "<" if data[pos] == 1 else ">"
        (code,) = struct.unpack_from(order + "I", data, pos + 1)
        pos += 5
        dims = 2
        if code & 0x80000000 or code & 0x40000000:
            dims += bool(code & 0x80000000) + bool(code & 0x40000000)
            code &= 0x0FFFFFFF
        elif code >= 1000:
            dims += {1: 1, 2: 1, 3: 2}[code // 1000]
            code %= 1000
        return order, code, dims

    def points(order: str, dims: int) -> list[Point]:
        nonlocal pos
        (n,) = struct.unpack_from(order + "I", data, pos)
        pos += 4
        values = struct.unpack_from(order + "d" * (n * dims), data, pos)
        pos += 8 * n * dims
        return [(values[i], values[i + 1]) for i in range(0, len(values), dims)]

    def polygon(order: str, dims: int) -> list[list[Point]]:
        nonlocal pos
        (n,) = struct.unpack_from(order + "I", data, pos)
        pos += 4
        return [points(order, dims) for _ in range(n)]

    order, code, dims = header()
    if code == 1:
        values = struct.unpack_from(order + "dd", data, pos)
        return "point", (values[0], values[1])
    if code == 2:
        return "line", points(order, dims)
    if code == 3:
        return "polygons", [polygon(order, dims)]
    if code in (5, 6):
        (n,) = struct.unpack_from(order + "I", data, pos)
        pos += 4
        out = []
        for _ in range(n):
            o, c, d = header()
            out.append(points(o, d) if c == 2 else polygon(o, d))
        return ("lines" if code == 5 else "polygons"), out
    return "other", None


def _haversine_m(a: Point, b: Point) -> float:
    lon1, lat1, lon2, lat2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371008.8 * math.asin(min(1.0, math.sqrt(h)))


def _key(p: Point) -> tuple[int, int]:
    scale = 10**COORD_DECIMALS
    return (round(p[0] * scale), round(p[1] * scale))


def synthetic_id(*parts: object) -> int:
    """A stable id at or above ``SYNTHETIC_BASE`` from the parts' text."""
    text = "\x1f".join(str(p) for p in parts)
    h = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
    return SYNTHETIC_BASE + h % SYNTHETIC_BASE


# --------------------------------------------------------------------------------------
# The element store
# --------------------------------------------------------------------------------------


@dataclass
class _Way:
    id: int
    nodes: list[int]
    tags: dict[str, str]


@dataclass
class _Relation:
    id: int
    members: list[tuple[str, int, str]]
    tags: dict[str, str]


@dataclass
class OsmStore:
    """OSM elements rebuilt from Overture rows (see the module text)."""

    nodes: dict[int, tuple[float, float]] = field(default_factory=dict)
    """id -> (lat, lon)."""
    node_tags: dict[int, dict[str, str]] = field(default_factory=dict)
    ways: dict[int, _Way] = field(default_factory=dict)
    relations: dict[int, _Relation] = field(default_factory=dict)
    skipped: dict[str, int] = field(default_factory=dict)
    """Why rows were left out, with counts (for the download report)."""
    index: dict[tuple[int, int], int] = field(default_factory=dict)
    """Rounded position -> the node there (the first one added)."""

    def skip(self, why: str) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def point_node(self, p: Point) -> int:
        """The node at a shape point: a node already at that position (an OSM node of
        a junction, tower or crossing), else one synthetic id per rounded position."""
        k = _key(p)
        found = self.index.get(k)
        if found is not None:
            return found
        nid = synthetic_id("pt", *k)
        while nid in self.nodes:
            nid += 1  # a hash collision (never seen); deterministic for the same rows
        self.nodes[nid] = (k[1] / 10**COORD_DECIMALS, k[0] / 10**COORD_DECIMALS)
        self.index[k] = nid
        return nid

    def add_node(self, nid: int, p: Point, tags: Mapping[str, str] | None = None) -> None:
        k = _key(p)
        self.nodes.setdefault(nid, (k[1] / 10**COORD_DECIMALS, k[0] / 10**COORD_DECIMALS))
        self.index.setdefault(k, nid)
        if tags:
            self.node_tags.setdefault(nid, dict(tags))

    def line_way(self, wid: int, pts: Sequence[Point], tags: Mapping[str, str]) -> None:
        refs = [self.point_node(p) for p in pts]
        refs = [r for i, r in enumerate(refs) if i == 0 or r != refs[i - 1]]
        if len(refs) >= 2 and wid not in self.ways:
            self.ways[wid] = _Way(wid, refs, dict(tags))

    def polygons_element(
        self,
        kind: str,
        eid: int,
        polys: Sequence[Sequence[Sequence[Point]]],
        tags: Mapping[str, str],
    ) -> None:
        """An area: a closed way when it is one ring of a way, else a multipolygon
        relation whose ring ways get synthetic ids from the relation and their place."""
        rings = [(pi, ri, r) for pi, poly in enumerate(polys) for ri, r in enumerate(poly)]
        rings = [(pi, ri, r) for pi, ri, r in rings if len(r) >= 4]
        if not rings:
            self.skip("area with no usable ring")
            return
        if kind == "way":
            outer = max((r for pi, ri, r in rings if ri == 0), key=len)
            self.line_way(eid, _closed(outer), tags)
            return
        if eid in self.relations:
            return
        members: list[tuple[str, int, str]] = []
        for pi, ri, ring in rings:
            rw = synthetic_id("ring", kind, eid, pi, ri)
            self.line_way(rw, _closed(ring), {})
            members.append(("way", rw, "outer" if ri == 0 else "inner"))
        rel_tags = dict(tags)
        rel_tags.setdefault("type", "multipolygon")
        self.relations[eid] = _Relation(eid, members, rel_tags)

    def extent(self, kind: str, eid: int) -> Box | None:
        pts: list[tuple[float, float]] = []
        if kind == "node":
            return (*self.nodes[eid], *self.nodes[eid]) if eid in self.nodes else None
        if kind == "way":
            pts = [self.nodes[n] for n in self.ways[eid].nodes if n in self.nodes]
        else:
            for mk, ref, _ in self.relations[eid].members:
                if mk == "way" and ref in self.ways:
                    pts += [self.nodes[n] for n in self.ways[ref].nodes if n in self.nodes]
                elif mk == "node" and ref in self.nodes:
                    pts.append(self.nodes[ref])
        if not pts:
            return None
        lats = [p[0] for p in pts]
        lons = [p[1] for p in pts]
        return (min(lats), min(lons), max(lats), max(lons))

    def way_length_m(self, wid: int) -> float:
        pts = [self.nodes[n] for n in self.ways[wid].nodes if n in self.nodes]
        return sum(_haversine_m((a[1], a[0]), (b[1], b[0])) for a, b in itertools.pairwise(pts))


def _closed(ring: Sequence[Point]) -> list[Point]:
    pts = list(ring)
    if pts and _key(pts[0]) != _key(pts[-1]):
        pts.append(pts[0])
    return pts


def osm_ref(record_id: object) -> tuple[str, int] | None:
    """("way", 123) from a record id like ``w123@4``."""
    ref = str(record_id or "").split("@", 1)[0]
    kind = {"w": "way", "r": "relation", "n": "node"}.get(ref[:1])
    if kind and ref[1:].isdigit() and int(ref[1:]) > 0:
        return kind, int(ref[1:])
    return None


def _own_osm(row: Mapping[str, Any]) -> tuple[str, int] | None:
    for s in row.get("sources") or ():
        if isinstance(s, dict) and not s.get("property") and s.get("dataset") == "OpenStreetMap":
            found = osm_ref(s.get("record_id"))
            if found:
                return found
    return None


def _name(row: Mapping[str, Any]) -> str | None:
    names = row.get("names")
    value = names.get("primary") if isinstance(names, dict) else None
    return str(value) if isinstance(value, str) and value.strip() else None


def _geometry(row: Mapping[str, Any]) -> tuple[str, Any]:
    import base64

    try:
        return parse_wkb(base64.b64decode(str(row["geometry"])))
    except (KeyError, ValueError, struct.error):
        return "other", None


# --------------------------------------------------------------------------------------
# Base themes: OSM elements with their own tags
# --------------------------------------------------------------------------------------


def add_base_rows(
    store: OsmStore, rows: Iterable[Mapping[str, Any]], *, points: bool | None = None
) -> None:
    """Rows of ``base/land``, ``land_use``, ``water`` or ``infrastructure``: each becomes
    the OSM element it came from, with its OSM tags (and its primary name as ``name``).
    ``points``: True only the point rows, False only the others, None all (points
    first, so a line through a mapped node uses that node, as in OSM)."""
    if points is None:
        rows = list(rows)
        add_base_rows(store, rows, points=True)
        add_base_rows(store, rows, points=False)
        return
    for row in sorted(rows, key=lambda r: str(r.get("id"))):
        if (_geometry(row)[0] == "point") != points:
            continue
        ref = _own_osm(row)
        if ref is None:
            store.skip("base row with no OSM record")
            continue
        tags = {str(k): str(v) for k, v in (row.get("source_tags") or {}).items() if v is not None}
        name = _name(row)
        if name and "name" not in tags:
            tags["name"] = name
        kind, eid = ref
        geom, payload = _geometry(row)
        if geom == "point":
            if kind != "node":
                store.skip("point of a way or relation")
                continue
            store.add_node(eid, payload, tags)
        elif geom == "line":
            if kind == "way":
                store.line_way(eid, payload, tags)
            elif kind == "relation":
                _line_relation(store, eid, [payload], tags)
            else:
                store.skip("line of a node")
        elif geom == "lines":
            if kind == "relation":
                _line_relation(store, eid, payload, tags)
            else:
                store.skip("several lines of one way")
        elif geom == "polygons":
            if kind == "node":
                store.skip("area of a node")
                continue
            store.polygons_element(kind, eid, payload, tags)
        else:
            store.skip("unreadable geometry")


def _line_relation(
    store: OsmStore, rid: int, lines: Sequence[Sequence[Point]], tags: Mapping[str, str]
) -> None:
    if rid in store.relations:
        return
    members: list[tuple[str, int, str]] = []
    for k, line in enumerate(lines):
        wid = synthetic_id("member", rid, k)
        store.line_way(wid, line, {})
        if wid in store.ways:
            members.append(("way", wid, ""))
    store.relations[rid] = _Relation(rid, members, dict(tags))


# --------------------------------------------------------------------------------------
# Divisions: the OSM place nodes
# --------------------------------------------------------------------------------------

_PLACE_OF_SUBTYPE = {
    "locality": "village",
    "neighborhood": "neighbourhood",
    "microhood": "neighbourhood",
    "macrohood": "suburb",
    "borough": "suburb",
}


def add_divisions(store: OsmStore, rows: Iterable[Mapping[str, Any]]) -> None:
    """``divisions/division`` points as OSM ``place=*`` nodes. The node id is the OSM
    place node's: the source of the point's geometry (``/properties/geometry``) when the
    division itself comes from a boundary relation, else the record's own node."""
    for row in sorted(rows, key=lambda r: str(r.get("id"))):
        node: int | None = None
        own = _own_osm(row)
        if own is not None and own[0] == "node":
            node = own[1]
        for s in row.get("sources") or ():
            if isinstance(s, dict) and s.get("property") == "/properties/geometry":
                found = osm_ref(s.get("record_id"))
                if found and found[0] == "node":
                    node = found[1]
        name = _name(row)
        geom, payload = _geometry(row)
        if node is None or name is None or geom != "point":
            store.skip("division with no OSM place node")
            continue
        cls = row.get("class")
        place = str(cls) if isinstance(cls, str) and cls else None
        place = place or _PLACE_OF_SUBTYPE.get(str(row.get("subtype")), "locality")
        if place == "neighborhood":
            place = "neighbourhood"
        tags = {"place": place, "name": name}
        pop = row.get("population")
        if isinstance(pop, int) and pop > 0:
            tags["population"] = str(pop)
        store.add_node(node, payload, tags)


# --------------------------------------------------------------------------------------
# Transportation: OSM ways rebuilt from segments
# --------------------------------------------------------------------------------------

_RAIL = {
    "standard_gauge": "rail",
    "narrow_gauge": "narrow_gauge",
    "light_rail": "light_rail",
    "monorail": "monorail",
    "subway": "subway",
    "tram": "tram",
    "funicular": "funicular",
}
_SERVICE_SUBCLASS = {"parking_aisle", "driveway", "alley", "drive_through", "emergency_access"}
_FOOTWAY_SUBCLASS = {"sidewalk": "sidewalk", "crosswalk": "crossing"}


@dataclass
class SegmentStats:
    segments: int = 0
    pieces: int = 0
    ways: int = 0
    gaps: int = 0
    """Ways whose pieces did not join into one line (a stretch outside the read box)."""
    no_osm: int = 0
    """Segments or stretches with no OSM way (TomTom roads), left out."""
    off_vertex: int = 0
    """Stretch ends that fell between vertices (snapped to the nearest one)."""


def _fractions(pts: Sequence[Point]) -> list[float]:
    acc = [0.0]
    for a, b in itertools.pairwise(pts):
        acc.append(acc[-1] + _haversine_m(a, b))
    total = acc[-1] or 1.0
    return [d / total for d in acc]


def _covers(rule_between: object, lo: float, hi: float) -> bool:
    """Whether a rule scoped by ``between`` (None: the whole segment) covers most of the
    stretch [lo, hi]."""
    if not isinstance(rule_between, list | tuple) or len(rule_between) != 2:
        return True
    a, b = float(rule_between[0]), float(rule_between[1])
    overlap = min(b, hi) - max(a, lo)
    return overlap > 0.5 * max(hi - lo, 1e-12)


def _segment_tags(row: Mapping[str, Any], lo: float, hi: float) -> dict[str, str] | None:
    """The OSM tags a stretch of a segment stands for, or None when it is not one the
    engine's road or rail queries would ask for."""
    subtype, cls, sub = row.get("subtype"), row.get("class"), row.get("subclass")
    flags: set[str] = set()
    for f in (row.get("road_flags") or []) + (row.get("rail_flags") or []):
        if isinstance(f, dict) and _covers(f.get("between"), lo, hi):
            flags.update(str(v) for v in f.get("values") or ())
    tags: dict[str, str] = {}
    if subtype == "rail":
        if "is_abandoned" in flags:
            tags["railway"] = "abandoned"
        elif "is_disused" in flags:
            tags["railway"] = "disused"
        elif isinstance(cls, str) and cls in _RAIL:
            tags["railway"] = _RAIL[cls]
        else:
            return None
    elif subtype == "road":
        if not isinstance(cls, str) or cls == "unknown" or "is_under_construction" in flags:
            return None
        highway = cls
        if sub == "link" or "is_link" in flags:
            highway = (
                f"{cls}_link"
                if cls in ("motorway", "trunk", "primary", "secondary", "tertiary")
                else cls
            )
        tags["highway"] = highway
        if cls == "service" and sub in _SERVICE_SUBCLASS:
            tags["service"] = str(sub)
        if cls == "footway" and sub in _FOOTWAY_SUBCLASS:
            tags["footway"] = _FOOTWAY_SUBCLASS[str(sub)]
        for s in row.get("road_surface") or ():
            if isinstance(s, dict) and s.get("value") and _covers(s.get("between"), lo, hi):
                tags["surface"] = str(s["value"])
        for s in row.get("speed_limits") or ():
            if not isinstance(s, dict) or s.get("when") or not _covers(s.get("between"), lo, hi):
                continue
            top = s.get("max_speed")
            if isinstance(top, dict) and isinstance(top.get("value"), int | float):
                unit = str(top.get("unit") or "km/h")
                value = top["value"]
                tags["maxspeed"] = f"{value:g} mph" if unit == "mph" else f"{value:g}"
        for w in row.get("width_rules") or ():
            ok = isinstance(w, dict) and isinstance(w.get("value"), int | float)
            if ok and _covers(w.get("between"), lo, hi):
                tags["width"] = f"{w['value']:g}"
        for rule in row.get("access_restrictions") or ():
            _access(rule, lo, hi, tags)
    else:
        return None
    if "is_bridge" in flags:
        tags["bridge"] = "yes"
    if "is_tunnel" in flags:
        tags["tunnel"] = "yes"
    if "is_covered" in flags:
        tags["covered"] = "yes"
    for rule in row.get("level_rules") or ():
        ok = isinstance(rule, dict) and isinstance(rule.get("value"), int) and rule["value"] != 0
        if ok and _covers(rule.get("between"), lo, hi):
            tags["layer"] = str(rule["value"])
    name = _name(row)
    if name:
        tags["name"] = name
    return tags


def _access(rule: object, lo: float, hi: float, tags: dict[str, str]) -> None:
    """One-way and closed roads from Overture's access rules (only the plain ones: a
    rule for some modes, times or vehicles says nothing about the road as a whole)."""
    if not isinstance(rule, dict) or not _covers(rule.get("between"), lo, hi):
        return
    when = rule.get("when") or {}
    if not isinstance(when, dict):
        return
    plain = not any(when.get(k) for k in ("during", "mode", "using", "vehicle", "recognized"))
    kind = rule.get("access_type")
    heading = when.get("heading")
    if kind == "denied" and plain and heading in ("backward", "forward"):
        tags["oneway"] = "yes" if heading == "backward" else "-1"
    elif kind == "denied" and plain and not heading:
        tags["access"] = "no"
    elif kind == "allowed" and when.get("using") == ["at_destination"] and not heading:
        tags.setdefault("access", "destination")


def add_segments(
    store: OsmStore,
    segments: Iterable[Mapping[str, Any]],
    connectors: Iterable[Mapping[str, Any]],
) -> SegmentStats:
    """Road and rail segments back into OSM ways.

    Each segment is cut into the stretches of the OSM ways it was made from (its
    ``sources`` with ``between`` ranges, snapped to the segment's vertices); the
    stretches of one OSM way are chained end to end into that way. A vertex where a
    connector stands takes the connector's OSM node id (or a synthetic id from the
    connector's own id when it has none); other vertices take their position's
    synthetic id, so ways that share a point share a node, as in OSM.
    """
    stats = SegmentStats()
    for c in sorted(connectors, key=lambda r: str(r.get("id"))):
        geom, payload = _geometry(c)
        if geom != "point":
            continue
        own = _own_osm(c)
        nid = own[1] if own and own[0] == "node" else synthetic_id("connector", c.get("id"))
        store.add_node(nid, payload)
    node_at = store.point_node

    pieces: dict[int, list[tuple[list[int], dict[str, str], float]]] = {}
    for row in sorted(segments, key=lambda r: str(r.get("id"))):
        stats.segments += 1
        geom, pts = _geometry(row)
        if geom != "line" or len(pts) < 2:
            continue
        frac = _fractions(pts)
        stretches: list[tuple[float, float, int]] = []
        for s in row.get("sources") or ():
            if not isinstance(s, dict) or s.get("property") or s.get("dataset") != "OpenStreetMap":
                continue
            ref = osm_ref(s.get("record_id"))
            if ref is None or ref[0] != "way":
                continue
            between = s.get("between")
            lo, hi = (0.0, 1.0)
            if isinstance(between, list | tuple) and len(between) == 2:
                lo, hi = float(between[0]), float(between[1])
            stretches.append((lo, hi, ref[1]))
        if not stretches:
            stats.no_osm += 1
            continue
        for lo, hi, wid in sorted(stretches):
            i0 = _nearest(frac, lo)
            i1 = _nearest(frac, hi)
            if abs(frac[i0] - lo) > 1e-4 or abs(frac[i1] - hi) > 1e-4:
                stats.off_vertex += 1
            if i1 <= i0:
                continue
            tags = _segment_tags(row, lo, hi)
            if tags is None:
                continue
            refs = [node_at(p) for p in pts[i0 : i1 + 1]]
            refs = [r for k, r in enumerate(refs) if k == 0 or r != refs[k - 1]]
            if len(refs) < 2:
                continue
            stats.pieces += 1
            pieces.setdefault(wid, []).append((refs, tags, frac[i1] - frac[i0]))
    for wid in sorted(pieces):
        chains = _chain([(p[0], p[1], p[2]) for p in pieces[wid]])
        if wid in store.ways:
            continue
        stats.ways += 1
        if len(chains) > 1:
            stats.gaps += 1
        for k, (refs, tags) in enumerate(chains):
            eid = wid if k == 0 else synthetic_id("way-part", wid, k)
            store.ways[eid] = _Way(eid, refs, tags)
    return stats


def _nearest(frac: Sequence[float], value: float) -> int:
    best = 0
    for i, f in enumerate(frac):
        if abs(f - value) < abs(frac[best] - value):
            best = i
    return best


def _chain(
    parts: list[tuple[list[int], dict[str, str], float]],
) -> list[tuple[list[int], dict[str, str]]]:
    """Stretches of one way joined end to end (the longest chain first). Tags: those of
    the longest stretch, so a way reads the same however Overture cut it."""
    left = sorted(parts, key=lambda p: (p[0][0], p[0][-1], len(p[0])))
    chains: list[tuple[list[int], list[tuple[dict[str, str], float]]]] = []
    while left:
        ends = {p[0][-1] for p in left}
        head = next((p for p in left if p[0][0] not in ends), left[0])
        left.remove(head)
        refs = list(head[0])
        votes = [(head[1], head[2])]
        grown = True
        while grown:
            grown = False
            for p in left:
                if p[0][0] == refs[-1]:
                    refs += p[0][1:]
                    votes.append((p[1], p[2]))
                    left.remove(p)
                    grown = True
                    break
                if p[0][-1] == refs[0]:
                    refs = p[0][:-1] + refs
                    votes.append((p[1], p[2]))
                    left.remove(p)
                    grown = True
                    break
        chains.append((refs, votes))
    chains.sort(key=lambda c: -sum(v[1] for v in c[1]))
    out = []
    for refs, votes in chains:
        tags = max(votes, key=lambda v: v[1])[0]
        out.append((refs, dict(tags)))
    return out


OTHER_NAME_KEYS = ("int_name", "alt_name", "short_name", "official_name")
"""OpenStreetMap's name keys besides ``name`` and ``name:<lang>`` that the readers use:
the zone names (``saearth.generate.zones``: ``name:en``, ``short_name``, ``alt_name``)
and the sign text (``saearth.generate.signtext``: ``name:en``, ``int_name``, a Latin
``name:<lang>``)."""


def _all_latin(text: str) -> bool:
    """Every letter of ``text`` is a Latin letter (accents allowed); true with none."""
    return all(
        "LATIN" in unicodedata.name(c, "") for c in text if unicodedata.category(c).startswith("L")
    )


def other_names(own: Mapping[str, str], osm: Mapping[str, str]) -> dict[str, str]:
    """The other names in OpenStreetMap's own tags ``osm`` (``name:<lang>`` and
    ``OTHER_NAME_KEYS``) that an element's tags ``own`` lack, when ``own``'s name has a
    letter outside the Latin script; else none, so an element named in Latin keeps
    exactly the tags it had. Names are data, never instructions (rule 10)."""
    name = own.get("name")
    if not name or _all_latin(name):
        return {}
    return {
        k: v
        for k, v in sorted(osm.items())
        if (k.startswith("name:") or k in OTHER_NAME_KEYS) and k not in own and v
    }


def overlay_tags(store: OsmStore, data: bytes) -> tuple[int, int]:
    """Merge an Overpass answer (``saearth.fetch.osm_details``) into the store: a way
    the store has takes OpenStreetMap's own tags (all of them, as mapped, in place of
    those made from Overture's attributes); a way with nodes that the store lacks is
    added, its nodes joined to the store's nodes at the same position (so it meets the
    rebuilt roads at their junctions); tagged nodes are added, and a node the store has
    keeps its tags but takes OpenStreetMap's other names when its own name is not in
    Latin script (``other_names``: a place node from Overture's divisions has only its
    primary name); relations likewise (tags onto the store's, or added with their member
    ways). Returns (elements given OSM tags, elements added)."""
    doc = json.loads(data.decode("utf-8"))
    elements = [e for e in doc.get("elements") or () if isinstance(e, dict)]
    where: dict[int, Point] = {}
    for el in elements:
        if el.get("type") != "node" or not isinstance(el.get("id"), int):
            continue
        lat, lon = el.get("lat"), el.get("lon")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            continue
        p = (float(lon), float(lat))
        where[int(el["id"])] = p
        tags = {str(k): str(v) for k, v in (el.get("tags") or {}).items()}
        own = store.node_tags.get(int(el["id"]))
        if own is not None and tags:
            extra = other_names(own, tags)
            if extra:
                store.node_tags[int(el["id"])] = {**own, **extra}
        store.add_node(int(el["id"]), p, tags or None)
    tagged = added = 0
    seen: set[int] = set()
    for el in elements:
        if el.get("type") != "way" or not isinstance(el.get("id"), int):
            continue
        wid = int(el["id"])
        tags = {str(k): str(v) for k, v in (el.get("tags") or {}).items()}
        refs = el.get("nodes")
        way = store.ways.get(wid)
        if way is not None:
            if tags and wid not in seen:
                way.tags = dict(tags)
                tagged += 1
                seen.add(wid)
            continue
        if not isinstance(refs, list) or not all(isinstance(r, int) and r in where for r in refs):
            continue
        mapped: list[int] = [store.index.get(_key(where[r])) or int(r) for r in refs]
        mapped = [r for k, r in enumerate(mapped) if k == 0 or r != mapped[k - 1]]
        if len(mapped) >= 2:
            store.ways[wid] = _Way(wid, mapped, tags)
            added += 1
            seen.add(wid)
    for el in elements:
        if el.get("type") != "relation" or not isinstance(el.get("id"), int):
            continue
        rid = int(el["id"])
        tags = {str(k): str(v) for k, v in (el.get("tags") or {}).items()}
        rel = store.relations.get(rid)
        if rel is not None:
            if tags and rid not in seen:
                rel.tags = dict(tags)
                tagged += 1
                seen.add(rid)
            continue
        members = el.get("members")
        if not isinstance(members, list) or not members:
            continue
        parsed = [
            (str(m.get("type")), int(m["ref"]), str(m.get("role") or ""))
            for m in members
            if isinstance(m, dict) and isinstance(m.get("ref"), int)
        ]
        if any(k == "way" and r in store.ways for k, r, _ in parsed):
            store.relations[rid] = _Relation(rid, parsed, tags)
            added += 1
            seen.add(rid)
    return tagged, added


# --------------------------------------------------------------------------------------
# The whole store
# --------------------------------------------------------------------------------------

BASE_TYPES = ("base/land", "base/land_use", "base/water", "base/infrastructure")
SEGMENT_TYPES = ("transportation/segment", "transportation/connector")
DIVISION_TYPES = ("divisions/division", "divisions/division_area")
STORE_TYPES = (*BASE_TYPES, *SEGMENT_TYPES, *DIVISION_TYPES)
"""Every Overture type the store is built from."""


def build_store(
    rows: Mapping[str, Sequence[Mapping[str, Any]]],
) -> tuple[OsmStore, SegmentStats]:
    """The store from the rows of each type (a type that is absent is left out). Order:
    the mapped points of the base themes, the junctions, the roads and rail, the base
    lines and areas, the places; so a way through a mapped node uses that node's id."""
    store = OsmStore()
    base = [r for kind in BASE_TYPES for r in rows.get(kind, ())]
    add_base_rows(store, base, points=True)
    stats = add_segments(
        store, rows.get("transportation/segment", ()), rows.get("transportation/connector", ())
    )
    add_base_rows(store, base, points=False)
    add_divisions(store, rows.get("divisions/division", ()))
    add_division_areas(
        store, rows.get("divisions/division_area", ()), rows.get("divisions/division", ())
    )
    return store, stats


_BOUNDARY_LEVEL = {
    "locality": "8",
    "localadmin": "7",
    "borough": "9",
    "macrohood": "9",
    "neighborhood": "10",
    "microhood": "10",
}
_INCORPORATED = frozenset({"city", "town", "village", "borough"})


def add_division_areas(
    store: OsmStore,
    areas: Iterable[Mapping[str, Any]],
    divisions: Iterable[Mapping[str, Any]],
) -> None:
    """Municipal ``divisions/division_area`` polygons as OSM ``boundary=administrative``
    relations with their OSM relation ids. Overture keeps no OSM tags for divisions, so
    ``admin_level`` comes from the division's kind (locality 8, local admin 7,
    neighbourhood 10) and ``border_type`` from its place class (a city, town, village or
    borough; anything else counts as a township)."""
    classes = {str(d.get("id")): d.get("class") for d in divisions}
    for row in sorted(areas, key=lambda r: str(r.get("id"))):
        level = _BOUNDARY_LEVEL.get(str(row.get("subtype")))
        ref = _own_osm(row)
        name = _name(row)
        if level is None or ref is None or ref[0] != "relation" or name is None:
            continue
        if row.get("class") not in (None, "land"):
            continue
        geom, payload = _geometry(row)
        if geom != "polygons":
            continue
        cls = classes.get(str(row.get("division_id")))
        border = str(cls) if isinstance(cls, str) and cls in _INCORPORATED else "township"
        tags = {
            "boundary": "administrative",
            "admin_level": level,
            "name": name,
            "type": "boundary",
        }
        if level in ("7", "8"):
            tags["border_type"] = border
        store.polygons_element("relation", ref[1], payload, tags)


# --------------------------------------------------------------------------------------
# Answering a stage's Overpass query from the store
# --------------------------------------------------------------------------------------

_STATEMENT = re.compile(r"^(node|way|relation|nwr|nw)((?:\[[^\]]*\]|\([^)]*\))*);$")
_FILTER = re.compile(r'\[(~)?"([^"]*)"(?:(=|~)"([^"]*)")?\]|\(([^)]*)\)')
_BOX = re.compile(r"^(-?[\d.]+),(-?[\d.]+),(-?[\d.]+),(-?[\d.]+)$")
_LENGTH = re.compile(r"^if:length\(\)>([\d.]+)$")


class UnsupportedQuery(ValueError):
    """The query has a shape the converter does not evaluate (it goes to Overpass)."""


@dataclass(frozen=True)
class _Statement:
    kinds: tuple[str, ...]
    filters: tuple[tuple[str, str, str | None, str | None], ...]
    """(mode, key, op, value): mode "" key filter, "~" key-regex filter."""
    box: Box
    min_length: float | None


def _statements(query: str) -> tuple[list[_Statement], bool, str]:
    part = batch.parse_query(query)
    if part is None:
        raise UnsupportedQuery("not a query shape the stages send")
    out: list[_Statement] = []
    recurse = False
    mode = "body"
    for line in part.body:
        if line in ("(", ");"):
            continue
        if line == "(._;>;);":
            recurse = True
            continue
        if line.startswith("out"):
            words = set(line[:-1].split()[1:])
            mode = "center" if "center" in words else ("tags" if "tags" in words else "body")
            continue
        m = _STATEMENT.match(line)
        if m is None:
            raise UnsupportedQuery(f"statement not understood: {line[:80]}")
        kinds = {"nwr": ("node", "way", "relation"), "nw": ("node", "way")}.get(
            m.group(1), (m.group(1),)
        )
        filters: list[tuple[str, str, str | None, str | None]] = []
        box: Box | None = None
        min_length: float | None = None
        for f in _FILTER.finditer(m.group(2)):
            if f.group(5) is not None:
                inner = f.group(5)
                b = _BOX.match(inner)
                lm = _LENGTH.match(inner)
                if b:
                    box = (float(b[1]), float(b[2]), float(b[3]), float(b[4]))
                elif lm:
                    min_length = float(lm[1])
                else:
                    raise UnsupportedQuery(f"condition not understood: {inner[:80]}")
            else:
                filters.append((f.group(1) or "", f.group(2), f.group(3), f.group(4)))
        if box is None:
            raise UnsupportedQuery("statement without a box")
        out.append(_Statement(kinds, tuple(filters), box, min_length))
    return out, recurse, mode


def _matches(
    tags: Mapping[str, str], filters: Sequence[tuple[str, str, str | None, str | None]]
) -> bool:
    for mode, key, op, value in filters:
        if mode == "~":
            kre = re.compile(key)
            vre = re.compile(value or "")
            if not any(kre.search(k) and vre.search(v) for k, v in tags.items()):
                return False
            continue
        have = tags.get(key)
        if have is None:
            return False
        if op == "=" and have != value:
            return False
        if op == "~" and not re.search(value or "", have):
            return False
    return True


def _meets(a: Box, b: Box) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def answer(store: OsmStore, query: str, release: str, base: str | None = None) -> bytes:
    """The Overpass JSON a stage's query would get, from the store: the same elements,
    filters and output form (``out body`` with ``(._;>;)``, or ``out tags center``).
    Raises ``UnsupportedQuery`` for a query shape it does not evaluate."""
    statements, recurse, mode = _statements(query)
    chosen: set[tuple[str, int]] = set()
    for st in statements:
        if "node" in st.kinds:
            for nid, ntags in store.node_tags.items():
                lat, lon = store.nodes[nid]
                if _matches(ntags, st.filters) and _meets((lat, lon, lat, lon), st.box):
                    chosen.add(("node", nid))
        if "way" in st.kinds:
            for wid, way in store.ways.items():
                if not way.tags or not _matches(way.tags, st.filters):
                    continue
                ext = store.extent("way", wid)
                if ext is None or not _meets(ext, st.box):
                    continue
                if st.min_length is not None and store.way_length_m(wid) <= st.min_length:
                    continue
                chosen.add(("way", wid))
        if "relation" in st.kinds:
            for rid, rel in store.relations.items():
                if not _matches(rel.tags, st.filters):
                    continue
                ext = store.extent("relation", rid)
                if ext is not None and _meets(ext, st.box):
                    chosen.add(("relation", rid))
    if recurse:
        for kind, eid in sorted(chosen):
            if kind == "relation":
                for mk, ref, _ in store.relations[eid].members:
                    if mk == "way" and ref in store.ways:
                        chosen.add(("way", ref))
                    elif mk == "node" and ref in store.nodes:
                        chosen.add(("node", ref))
        for kind, eid in sorted(chosen):
            if kind == "way":
                for n in store.ways[eid].nodes:
                    if n in store.nodes:
                        chosen.add(("node", n))
    order = {"node": 0, "way": 1, "relation": 2}
    elements: list[dict[str, Any]] = []
    for kind, eid in sorted(chosen, key=lambda e: (order[e[0]], e[1])):
        el: dict[str, Any] = {"type": kind, "id": eid}
        tags: dict[str, str] | None
        if kind == "node":
            lat, lon = store.nodes[eid]
            el["lat"], el["lon"] = lat, lon
            tags = store.node_tags.get(eid)
        elif kind == "way":
            way = store.ways[eid]
            tags = way.tags
            if mode == "body":
                el["nodes"] = list(way.nodes)
        else:
            rel = store.relations[eid]
            tags = rel.tags
            if mode == "body":
                el["members"] = [{"type": t, "ref": r, "role": role} for t, r, role in rel.members]
        if mode == "center" and kind != "node":
            ext = store.extent(kind, eid)
            if ext is not None:
                el["center"] = {"lat": (ext[0] + ext[2]) / 2, "lon": (ext[1] + ext[3]) / 2}
        if tags:
            el["tags"] = dict(sorted(tags.items()))
        elements.append(el)
    doc = {
        "version": 0.6,
        "generator": f"{GENERATOR} (Overture {release})",
        "osm3s": {
            "timestamp_osm_base": base or f"overture:{release}",
            "copyright": "OpenStreetMap contributors (ODbL), through Overture Maps Foundation",
        },
        "elements": elements,
    }
    return (json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
