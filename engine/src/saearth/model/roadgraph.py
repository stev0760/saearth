"""A game-neutral road graph in local metres.

Nodes are points (id, x, y) in the recipe's local frame (``saearth.model.coords``).
Edges are polylines between two nodes with the attributes later stages need: road
class, lanes per direction, width, one-way, speed, bridge / tunnel / layer, name and
who may use it (vehicles, pedestrians or both).

The graph is built from a source-neutral raw form (``RawRoads``: ways as lists of
node references plus tags). ``saearth.fetch.roads`` produces it from OpenStreetMap;
another source (Overture, later) only has to produce the same raw form.

Text from the map (names, tag values) is data, never instructions (rule 10). It is
copied into fields verbatim and never interpreted beyond the fixed parsing below.

Edge IDs are stable: ``<feature id>#<segment index>``, e.g. ``osm:way/123#2`` for the
third piece of way 123 after splitting it at shared nodes. The segment index comes
from the split of the whole way, before clipping, so moving the extent does not
renumber segments. When one segment leaves the extent and re-enters it, the pieces
get a suffix ``.0``, ``.1``, ... Nodes keep their source IDs (``osm:node/42``); nodes
made by clipping are ``clip:<edge base id>@<station in mm>`` and carry
``boundary=True``. When junction merging (generate.roads) turns a long edge into a loop
it is split into ``<id>~a`` and ``<id>~b`` at a new node ``<id>~mid``.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Literal

from saearth.model.coords import CORE_HALF_M, LocalFrame

Mode = Literal["vehicle", "pedestrian", "both"]
WidthSource = Literal["tag", "lanes", "default"]
Point = tuple[float, float]


# --------------------------------------------------------------------------------------
# Per-class defaults
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ClassDefaults:
    """Defaults for one ``highway`` class.

    ``width_m`` is a two-way carriageway, ``oneway_width_m`` one carriageway of a
    one-way road (for example one half of a dual carriageway). ``lanes`` is the total
    for a two-way road, ``oneway_lanes`` the count on a one-way road. ``lane_width_m``
    turns a mapped lane count into a width. ``speed_kmh`` is used when ``maxspeed`` is
    missing or unreadable.
    """

    mode: Mode
    width_m: float
    oneway_width_m: float
    lanes: int
    oneway_lanes: int
    lane_width_m: float
    speed_kmh: float


# Sources (see docs/research/beamng-earth-notes.md section 3.1 and 3.2):
#   [S] BeamNG.Earth class widths STYLE (roads.py l.79): motorway 11, trunk 9, primary 8,
#       secondary 7.5, tertiary 6.5, residential 6, living_street 5, unclassified 5.5,
#       service 4, track 3.5, unknown 5, busway 7 m.
#   [O] BeamNG.Earth one-way carriageway widths ONEWAY_STYLE: primary / secondary 6.5,
#       tertiary 4.0, residential / service 3.5 m. Motorway: Overture already models a
#       motorway as two one-way carriageways, so STYLE 11 m is per carriageway.
#   [K] BeamNG.Earth slip roads LINK_M: one lane plus shoulders 8.3 m, two lanes 13.1 m.
#   [L] BeamNG.Earth lane widths LANE_W: motorway 4.0, trunk 3.8, primary and secondary
#       3.3, tertiary 3.1, else 3.0 m. Highways with no count default to two lanes per
#       carriageway (BeamNG PR_CHANGELOG).
#   [E] Own estimate, no source: one-way widths not in [O] (trunk = 2 lanes x [L],
#       other links one lane plus 1.2 m), all pedestrian widths, and every speed
#       (typical US posted limits: 65 mph motorway, 55 trunk, 45 primary, 35 secondary,
#       30 tertiary, 25 residential / unclassified, 15 service, 10 living street).
#       Speeds should become regional when a non-US recipe needs them.
CLASS_DEFAULTS: Mapping[str, ClassDefaults] = {
    #                      mode       width  1-way  lanes 1-way lane  speed
    "motorway": ClassDefaults("vehicle", 16.0, 11.0, 4, 2, 4.0, 105.0),  # [S][L] two-way 4x4.0
    "motorway_link": ClassDefaults("vehicle", 13.1, 8.3, 2, 1, 4.0, 65.0),  # [K]
    "trunk": ClassDefaults("vehicle", 9.0, 7.6, 2, 2, 3.8, 88.0),  # [S], 1-way [E]
    "trunk_link": ClassDefaults("vehicle", 13.1, 8.3, 2, 1, 3.8, 56.0),  # [K]
    "primary": ClassDefaults("vehicle", 8.0, 6.5, 2, 2, 3.3, 72.0),  # [S][O][L]
    "primary_link": ClassDefaults("vehicle", 8.0, 4.5, 2, 1, 3.3, 48.0),  # [S], 1-way [E]
    "secondary": ClassDefaults("vehicle", 7.5, 6.5, 2, 2, 3.3, 56.0),  # [S][O][L]
    "secondary_link": ClassDefaults("vehicle", 7.5, 4.5, 2, 1, 3.3, 48.0),  # [S], 1-way [E]
    "tertiary": ClassDefaults("vehicle", 6.5, 4.0, 2, 1, 3.1, 48.0),  # [S][O][L]
    "tertiary_link": ClassDefaults("vehicle", 6.5, 4.0, 2, 1, 3.1, 40.0),  # [S][O]
    "unclassified": ClassDefaults("vehicle", 5.5, 3.5, 2, 1, 3.0, 40.0),  # [S], 1-way [E]
    "residential": ClassDefaults("vehicle", 6.0, 3.5, 2, 1, 3.0, 40.0),  # [S][O][L]
    "living_street": ClassDefaults("both", 5.0, 3.5, 2, 1, 3.0, 16.0),  # [S], 1-way [E]
    "service": ClassDefaults("vehicle", 4.0, 3.5, 2, 1, 3.0, 24.0),  # [S][O]
    "track": ClassDefaults("vehicle", 3.5, 3.5, 2, 1, 3.0, 24.0),  # [S]
    "road": ClassDefaults("vehicle", 5.0, 3.5, 2, 1, 3.0, 40.0),  # [S] "unknown"
    "busway": ClassDefaults("vehicle", 7.0, 3.5, 2, 1, 3.3, 40.0),  # [S]
    # Pedestrian classes: widths and speeds [E]. BeamNG does not draw these as roads.
    "pedestrian": ClassDefaults("pedestrian", 5.0, 5.0, 0, 0, 0.0, 5.0),
    "footway": ClassDefaults("pedestrian", 2.0, 2.0, 0, 0, 0.0, 5.0),
    "path": ClassDefaults("pedestrian", 1.5, 1.5, 0, 0, 0.0, 5.0),
    "steps": ClassDefaults("pedestrian", 2.0, 2.0, 0, 0, 0.0, 3.0),
    "cycleway": ClassDefaults("pedestrian", 2.5, 2.5, 0, 0, 0.0, 5.0),
    "bridleway": ClassDefaults("pedestrian", 2.0, 2.0, 0, 0, 0.0, 5.0),
}
"""Every ``highway`` value the graph accepts. Anything else (``proposed``,
``construction``, ``platform``, ``bus_stop``, ``elevator``, ``corridor``, ``raceway``,
...) is skipped and listed in ``GraphBuild.skipped``."""

WIDTH_TAG_RANGE_M = (2.0, 40.0)
"""Mapped widths outside this range are ignored as bad data (BeamNG ``OSM_WIDTH_M``)."""

LANES_RANGE = (1, 12)
"""Mapped lane counts outside this range are ignored (BeamNG ``roadlanes.py``)."""

SPEED_RANGE_KMH = (5.0, 200.0)

_SIDEWALK_YES = frozenset({"both", "left", "right", "yes"})
_ONEWAY_YES = frozenset({"yes", "true", "1"})
_ONEWAY_REVERSE = frozenset({"-1", "reverse"})
_ONEWAY_NO = frozenset({"no", "false", "0", "reversible", "alternating"})
"""``reversible`` and ``alternating`` are treated as two-way: a road whose direction
changes by time is drivable both ways at some point."""
_IMPLIED_ONEWAY_CLASSES = frozenset({"motorway"})
"""OSM: ``highway=motorway`` implies ``oneway=yes``. ``motorway_link`` does not (the
wiki leaves it to the mapper), so links follow their own tag."""
_IMPLIED_ONEWAY_JUNCTIONS = frozenset({"roundabout", "circular"})
_NOT_TUNNEL = frozenset({"no", "building_passage"})
"""``tunnel=building_passage`` is a passage at ground level under a building, graded
like any road."""


# --------------------------------------------------------------------------------------
# Raw input (source-neutral)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RawWay:
    """One source line: a stable feature ID, node references in order, and tags."""

    feature_id: str
    node_refs: tuple[str, ...]
    tags: tuple[tuple[str, str], ...]

    def tag_map(self) -> dict[str, str]:
        return dict(self.tags)


@dataclass(frozen=True)
class RawRoads:
    """Ways and the WGS84 position (lat, lon) of every node they reference."""

    nodes: Mapping[str, tuple[float, float]]
    ways: tuple[RawWay, ...]


# --------------------------------------------------------------------------------------
# Graph
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoadNode:
    id: str
    x: float
    y: float
    boundary: bool = False
    """True for nodes made where an edge was cut at the extent."""


@dataclass(frozen=True)
class RoadEdge:
    """A polyline from ``start`` to ``end``. One-way edges point in the travel
    direction (``oneway=-1`` ways are reversed when the graph is built), so
    ``lanes_backward`` is 0 for them."""

    id: str
    start: str
    end: str
    points: tuple[Point, ...]
    highway: str
    mode: Mode
    lanes_forward: int
    lanes_backward: int
    width_m: float
    width_source: WidthSource
    oneway: bool
    speed_kmh: float
    bridge: bool = False
    tunnel: bool = False
    layer: int = 0
    name: str | None = None
    surface: str | None = None
    junction: str | None = None
    sidewalk: str | None = None
    subclass: str | None = None
    """``service=*`` on service roads (driveway, parking_aisle, ...) and ``footway=*``
    on footways (sidewalk, crossing, ...), kept for later stages to filter on."""
    source_id: str = ""
    segment: int = 0
    divided: bool = False
    """Recognised as one half of a dual carriageway (see generate.roads)."""
    mapped_width_m: float | None = None
    """The width from the map data (tag, lanes or class default) when ``width_m`` was
    changed to fit the game (``generate.roads.widen_for_game_lanes``); None when
    ``width_m`` is that width. ``width_m`` is what every later stage draws and keeps
    clear."""
    mapped_bridge: bool = False
    """Tagged as a bridge in the map data but built as a road on the ground
    (``generate.roads.ground_shallow_bridges``): ``bridge`` is then False."""
    mapped_tunnel: bool = False
    """Tagged as a tunnel in the map data but built as a road in a cutting under the
    road above it (``generate.gradesep``): ``tunnel`` is then False."""
    invented_bridge: bool = False
    """A deck the engine added where the map data has none (``generate.gradesep``):
    a road passes over another one here without a bridge tag, or a mapped deck was
    too short to span the road beneath. ``bridge`` is then True."""
    step_count: int | None = None
    """``step_count`` of ``highway=steps`` (None when not mapped or not a whole number)."""
    handrail: str | None = None
    """``handrail`` of steps (``yes``, ``no``, ``left``, ``right``, ``both``), from
    ``handrail``, ``handrail:left``, ``handrail:right`` or ``handrail:center``."""
    deck: str = "auto"
    """Hand override of the bridge rule (``generate.road_edits``): ``"keep"`` always
    builds this bridge as a deck, ``"ground"`` always as road, ``"auto"`` lets
    ``generate.roads.ground_shallow_bridges`` decide."""

    @property
    def true_width_m(self) -> float:
        """The mapped width, whatever the drawn width is."""
        return self.width_m if self.mapped_width_m is None else self.mapped_width_m

    @property
    def length(self) -> float:
        return polyline_length(self.points)

    @property
    def for_vehicles(self) -> bool:
        return self.mode != "pedestrian"

    @property
    def for_pedestrians(self) -> bool:
        return self.mode != "vehicle"

    def other(self, node_id: str) -> str:
        return self.end if node_id == self.start else self.start


@dataclass(frozen=True)
class RoadGraph:
    """Nodes and edges, each sorted by ID. Every edge endpoint is a node; nodes no
    edge uses are dropped on construction."""

    nodes: tuple[RoadNode, ...]
    edges: tuple[RoadEdge, ...]
    _node_index: dict[str, RoadNode] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        edges = tuple(sorted(self.edges, key=lambda e: e.id))
        ids = [e.id for e in edges]
        if len(set(ids)) != len(ids):
            raise ValueError("duplicate edge ids")
        used = {e.start for e in edges} | {e.end for e in edges}
        index = {n.id: n for n in self.nodes}
        missing = sorted(used - index.keys())
        if missing:
            raise ValueError(f"edges reference unknown nodes: {missing[:5]}")
        nodes = tuple(sorted((index[i] for i in used), key=lambda n: n.id))
        object.__setattr__(self, "edges", edges)
        object.__setattr__(self, "nodes", nodes)
        object.__setattr__(self, "_node_index", {n.id: n for n in nodes})

    def node(self, node_id: str) -> RoadNode:
        return self._node_index[node_id]

    def with_edges(
        self, edges: Iterable[RoadEdge], extra_nodes: Iterable[RoadNode] = ()
    ) -> RoadGraph:
        """A graph over ``edges``, reusing this graph's nodes plus ``extra_nodes``."""
        nodes = {n.id: n for n in self.nodes}
        nodes.update((n.id, n) for n in extra_nodes)
        return RoadGraph(tuple(nodes.values()), tuple(edges))

    def subgraph(self, keep: Callable[[RoadEdge], bool]) -> RoadGraph:
        return RoadGraph(self.nodes, tuple(e for e in self.edges if keep(e)))

    def vehicle(self) -> RoadGraph:
        """Edges vehicles may use (mode vehicle or both)."""
        return self.subgraph(lambda e: e.for_vehicles)

    def pedestrian(self) -> RoadGraph:
        """Edges pedestrians may use (mode pedestrian or both)."""
        return self.subgraph(lambda e: e.for_pedestrians)

    def incident(self) -> dict[str, list[RoadEdge]]:
        """Node ID -> incident edges (sorted by edge ID; a loop appears twice)."""
        out: dict[str, list[RoadEdge]] = {n.id: [] for n in self.nodes}
        for e in self.edges:
            out[e.start].append(e)
            out[e.end].append(e)
        return out


@dataclass(frozen=True)
class GraphBuild:
    graph: RoadGraph
    skipped: tuple[tuple[str, str], ...]
    """(feature id, reason) for every way that did not become an edge."""


# --------------------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------------------


def polyline_length(points: Iterable[Point]) -> float:
    pts = list(points)
    return math.fsum(math.dist(a, b) for a, b in itertools.pairwise(pts))


def _clip_polyline(
    points: list[Point], lo: float, hi: float
) -> list[tuple[list[Point], float, float]]:
    """Pieces of the polyline inside the closed square [lo, hi]^2.

    Returns (points, start station, end station) per piece, stations being arc length
    along the original polyline.
    """
    pieces: list[tuple[list[Point], float, float]] = []
    current: list[Point] = []
    cur_start = 0.0
    station = 0.0
    for (x0, y0), (x1, y1) in itertools.pairwise(points):
        seg_len = math.hypot(x1 - x0, y1 - y0)
        t0, t1 = _liang_barsky(x0, y0, x1, y1, lo, hi)
        if t0 is None or t1 is None:
            if current:
                pieces.append((current, cur_start, station))
                current = []
            station += seg_len
            continue
        dx, dy = x1 - x0, y1 - y0
        p_in = (
            (x0, y0) if t0 == 0.0 else (_clamp(x0 + t0 * dx, lo, hi), _clamp(y0 + t0 * dy, lo, hi))
        )
        p_out = (
            (x1, y1) if t1 == 1.0 else (_clamp(x0 + t1 * dx, lo, hi), _clamp(y0 + t1 * dy, lo, hi))
        )
        if not current:
            current = [p_in]
            cur_start = station + t0 * seg_len
        elif t0 > 0.0:
            pieces.append((current, cur_start, station))
            current = [p_in]
            cur_start = station + t0 * seg_len
        if p_out != current[-1]:
            current.append(p_out)
        if t1 < 1.0:
            pieces.append((current, cur_start, station + t1 * seg_len))
            current = []
        station += seg_len
    if current:
        pieces.append((current, cur_start, station))
    return [(p, a, b) for p, a, b in pieces if len(p) >= 2 and polyline_length(p) > 1e-6]


def _liang_barsky(
    x0: float, y0: float, x1: float, y1: float, lo: float, hi: float
) -> tuple[float | None, float | None]:
    t0, t1 = 0.0, 1.0
    dx, dy = x1 - x0, y1 - y0
    for p, q in ((-dx, x0 - lo), (dx, hi - x0), (-dy, y0 - lo), (dy, hi - y0)):
        if p == 0.0:
            if q < 0.0:
                return None, None
            continue
        r = q / p
        if p < 0.0:
            if r > t1:
                return None, None
            t0 = max(t0, r)
        else:
            if r < t0:
                return None, None
            t1 = min(t1, r)
    if t1 < t0:
        return None, None
    return t0, t1


def _clamp(v: float, lo: float, hi: float) -> float:
    return lo if v < lo else hi if v > hi else v


# --------------------------------------------------------------------------------------
# Tag parsing (fixed rules; tag text is never interpreted beyond this)
# --------------------------------------------------------------------------------------

_NUMBER = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s*(m|km/h|kmh|kph|mph|ft|')?\s*$")
_FEET_INCHES = re.compile(r"^\s*([0-9]+)\s*'\s*([0-9]+(?:\.[0-9]+)?)\s*\"\s*$")


def parse_width_m(value: str | None) -> float | None:
    """A mapped width in metres, or None when absent, unreadable or out of range."""
    if not value:
        return None
    fi = _FEET_INCHES.match(value)
    if fi:
        metres = int(fi.group(1)) * 0.3048 + float(fi.group(2)) * 0.0254
    else:
        m = _NUMBER.match(value)
        if not m:
            return None
        metres = float(m.group(1).replace(",", "."))
        if m.group(2) in ("ft", "'"):
            metres *= 0.3048
        elif m.group(2) not in (None, "m"):
            return None
    lo, hi = WIDTH_TAG_RANGE_M
    return metres if lo <= metres <= hi else None


def parse_lanes(value: str | None) -> int | None:
    """A mapped lane count; ``"2;3"`` reads as its first entry."""
    if not value:
        return None
    first = value.split(";")[0].strip()
    if not first.isdigit():
        return None
    n = int(first)
    lo, hi = LANES_RANGE
    return n if lo <= n <= hi else None


def parse_speed_kmh(value: str | None) -> float | None:
    """``maxspeed`` in km/h (``"25 mph"``, ``"50"``, ``"50 km/h"``), else None."""
    if not value:
        return None
    m = _NUMBER.match(value.split(";")[0])
    if not m:
        return None
    speed = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit == "mph":
        speed *= 1.609344
    elif unit not in (None, "km/h", "kmh", "kph"):
        return None
    lo, hi = SPEED_RANGE_KMH
    return speed if lo <= speed <= hi else None


def parse_layer(value: str | None) -> int:
    if not value:
        return 0
    text = value.split(";")[0].strip()
    try:
        layer = int(text)
    except ValueError:
        return 0
    return layer if -5 <= layer <= 5 else 0


@dataclass(frozen=True)
class _WayAttrs:
    highway: str
    mode: Mode
    lanes_forward: int
    lanes_backward: int
    width_m: float
    width_source: WidthSource
    oneway: bool
    reverse: bool
    speed_kmh: float
    bridge: bool
    tunnel: bool
    layer: int
    name: str | None
    surface: str | None
    junction: str | None
    sidewalk: str | None
    subclass: str | None
    step_count: int | None = None
    handrail: str | None = None


def _step_count(value: str | None) -> int | None:
    """A whole, plausible ``step_count`` (1 to 500), else None."""
    if value is None:
        return None
    try:
        n = int(value.strip())
    except ValueError:
        return None
    return n if 1 <= n <= 500 else None


def _handrail(tags: Mapping[str, str]) -> str | None:
    """``yes``/``no``/``left``/``right``/``both`` from the ``handrail`` keys of steps."""
    sides = [s for s in ("left", "right") if tags.get(f"handrail:{s}") == "yes"]
    if len(sides) == 2:
        return "both"
    if sides:
        return sides[0]
    if tags.get("handrail:center") == "yes":
        return "yes"
    value = tags.get("handrail")
    return value.strip().lower() if value else None


def way_attributes(tags: Mapping[str, str]) -> _WayAttrs:
    """Fill every edge attribute from tags plus the class defaults."""
    highway = tags["highway"]
    d = CLASS_DEFAULTS[highway]
    junction = tags.get("junction")
    sidewalk = tags.get("sidewalk")

    mode: Mode = d.mode
    if mode == "vehicle" and (
        sidewalk in _SIDEWALK_YES
        or any(tags.get(f"sidewalk:{side}") == "yes" for side in ("both", "left", "right"))
    ):
        mode = "both"

    reverse = False
    if mode == "pedestrian":
        oneway = False
    else:
        tag = tags.get("oneway")
        if tag in _ONEWAY_YES:
            oneway = True
        elif tag in _ONEWAY_REVERSE:
            oneway, reverse = True, True
        elif tag in _ONEWAY_NO:
            oneway = False
        else:
            oneway = highway in _IMPLIED_ONEWAY_CLASSES or junction in _IMPLIED_ONEWAY_JUNCTIONS

    total = parse_lanes(tags.get("lanes"))
    fwd_tag = parse_lanes(tags.get("lanes:forward"))
    bwd_tag = parse_lanes(tags.get("lanes:backward"))
    mapped_lanes = total is not None or fwd_tag is not None or bwd_tag is not None
    if mode == "pedestrian":
        fwd, bwd = 0, 0
    elif oneway:
        along = bwd_tag if reverse else fwd_tag
        fwd, bwd = (total or along or d.oneway_lanes), 0
    elif fwd_tag is not None and bwd_tag is not None:
        fwd, bwd = fwd_tag, bwd_tag
    elif total is not None:
        if fwd_tag is not None:
            fwd, bwd = fwd_tag, max(1, total - fwd_tag)
        elif bwd_tag is not None:
            fwd, bwd = max(1, total - bwd_tag), bwd_tag
        else:
            fwd, bwd = max(1, total - total // 2), max(1, total // 2)
    elif fwd_tag is not None or bwd_tag is not None:
        fwd, bwd = fwd_tag or 1, bwd_tag or 1
    else:
        fwd = bwd = max(1, d.lanes // 2)

    width_tag = parse_width_m(tags.get("width"))
    width_source: WidthSource
    if width_tag is not None:
        width, width_source = width_tag, "tag"
    elif mapped_lanes and mode != "pedestrian":
        if oneway:
            count = fwd
        elif total is not None:
            count = total
        else:
            count = fwd + bwd
        width, width_source = count * d.lane_width_m, "lanes"
    else:
        width = d.oneway_width_m if oneway else d.width_m
        width_source = "default"

    speed = parse_speed_kmh(tags.get("maxspeed"))
    subclass = tags.get("service") if highway == "service" else tags.get("footway")
    return _WayAttrs(
        highway=highway,
        mode=mode,
        lanes_forward=fwd,
        lanes_backward=bwd,
        width_m=width,
        width_source=width_source,
        oneway=oneway,
        reverse=reverse,
        speed_kmh=speed if speed is not None else d.speed_kmh,
        bridge=tags.get("bridge", "no") != "no",
        tunnel=tags.get("tunnel", "no") not in _NOT_TUNNEL,
        layer=parse_layer(tags.get("layer")),
        name=tags.get("name"),
        surface=tags.get("surface"),
        junction=junction,
        sidewalk=sidewalk,
        subclass=subclass,
        step_count=_step_count(tags.get("step_count")) if highway == "steps" else None,
        handrail=_handrail(tags) if highway == "steps" else None,
    )


# --------------------------------------------------------------------------------------
# Building
# --------------------------------------------------------------------------------------


def build_graph(
    raw: RawRoads,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
) -> GraphBuild:
    """Ways to edges: split at shared nodes, project, clip to the square extent.

    A way is split wherever one of its nodes is also used by another way (or twice by
    itself). A piece that starts and ends at the same node (a closed way) is split
    again at its middle vertex, so no edge is a loop.
    """
    lo, hi = extent
    if not hi > lo:
        raise ValueError(f"extent must have hi > lo: {extent}")
    skipped: list[tuple[str, str]] = []
    kept: list[tuple[RawWay, dict[str, str], list[str]]] = []
    for way in sorted(raw.ways, key=lambda w: w.feature_id):
        tags = way.tag_map()
        highway = tags.get("highway")
        if highway is None:
            skipped.append((way.feature_id, "no highway tag"))
            continue
        if highway not in CLASS_DEFAULTS:
            skipped.append((way.feature_id, f"highway={highway} is not a road class"))
            continue
        if tags.get("area") == "yes":
            skipped.append((way.feature_id, "area=yes (a polygon, not a line)"))
            continue
        refs: list[str] = []
        missing = 0
        for ref in way.node_refs:
            if ref not in raw.nodes:
                missing += 1
                continue
            if not refs or refs[-1] != ref:
                refs.append(ref)
        if len(refs) < 2:
            skipped.append((way.feature_id, "fewer than two usable nodes"))
            continue
        if missing:
            skipped.append((way.feature_id, f"{missing} node(s) missing from the data (way kept)"))
        kept.append((way, tags, refs))

    usage: dict[str, int] = {}
    for _, _, refs in kept:
        for ref in refs:
            usage[ref] = usage.get(ref, 0) + 1

    projected: dict[str, Point] = {}
    for ref in sorted(usage):
        lat, lon = raw.nodes[ref]
        projected[ref] = frame.to_local(lat, lon)

    nodes: dict[str, RoadNode] = {}
    edges: list[RoadEdge] = []
    for way, tags, refs in kept:
        attrs = way_attributes(tags)
        cuts = [0] + [i for i in range(1, len(refs) - 1) if usage[refs[i]] >= 2] + [len(refs) - 1]
        pieces: list[list[str]] = []
        for a, b in itertools.pairwise(cuts):
            run = refs[a : b + 1]
            if run[0] == run[-1]:
                mid = len(run) // 2
                if mid == 0 or mid == len(run) - 1:
                    continue
                pieces.extend([run[: mid + 1], run[mid:]])
            else:
                pieces.append(run)
        if not pieces:
            skipped.append((way.feature_id, "closed way too short to split"))
            continue
        for seg_index, run in enumerate(pieces):
            if attrs.reverse:
                run = run[::-1]
            pts = [projected[r] for r in run]
            base_id = f"{way.feature_id}#{seg_index}"
            total_len = polyline_length(pts)
            clipped = _clip_polyline(pts, lo, hi)
            for piece_index, (piece, s0, s1) in enumerate(clipped):
                edge_id = base_id if len(clipped) == 1 else f"{base_id}.{piece_index}"
                start = _end_node(nodes, run[0], piece[0], pts[0], base_id, s0, total_len)
                end = _end_node(nodes, run[-1], piece[-1], pts[-1], base_id, s1, total_len)
                if start == end:
                    continue
                edges.append(
                    RoadEdge(
                        id=edge_id,
                        start=start,
                        end=end,
                        points=tuple(piece),
                        highway=attrs.highway,
                        mode=attrs.mode,
                        lanes_forward=attrs.lanes_forward,
                        lanes_backward=attrs.lanes_backward,
                        width_m=attrs.width_m,
                        width_source=attrs.width_source,
                        oneway=attrs.oneway,
                        speed_kmh=attrs.speed_kmh,
                        bridge=attrs.bridge,
                        tunnel=attrs.tunnel,
                        layer=attrs.layer,
                        name=attrs.name,
                        surface=attrs.surface,
                        junction=attrs.junction,
                        sidewalk=attrs.sidewalk,
                        subclass=attrs.subclass,
                        step_count=attrs.step_count,
                        handrail=attrs.handrail,
                        source_id=way.feature_id,
                        segment=seg_index,
                    )
                )
            if not clipped:
                skipped.append((base_id, "outside the extent"))
    return GraphBuild(RoadGraph(tuple(nodes.values()), tuple(edges)), tuple(skipped))


def _end_node(
    nodes: dict[str, RoadNode],
    ref: str,
    point: Point,
    original: Point,
    base_id: str,
    station: float,
    total_len: float,
) -> str:
    """The node at a piece end: the source node when the piece reaches it, else a
    boundary node named by its station along the segment."""
    on_end = (station <= 1e-9 or station >= total_len - 1e-9) and point == original
    if on_end:
        if ref not in nodes:
            nodes[ref] = RoadNode(ref, point[0], point[1])
        return ref
    node_id = f"clip:{base_id}@{round(station * 1000)}"
    if node_id not in nodes:
        nodes[node_id] = RoadNode(node_id, point[0], point[1], boundary=True)
    return node_id


def reversed_edge(edge: RoadEdge, *, oneway: bool | None = None) -> RoadEdge:
    """The same edge pointing the other way (lanes swap)."""
    return replace(
        edge,
        start=edge.end,
        end=edge.start,
        points=edge.points[::-1],
        lanes_forward=edge.lanes_backward,
        lanes_backward=edge.lanes_forward,
        oneway=edge.oneway if oneway is None else oneway,
    )
