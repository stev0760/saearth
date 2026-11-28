"""Railways: a rail graph from the fetched lines, the route ambient trains run on, the
track file for it, level crossings with roads, and track bed centre lines.

What the game needs and why each rule is here is in ``docs/research/trains.md``. In
short (read in the 1.0 US executable and in reverse-engineered source):

- Random trains run only on track 0 (``tracks.dat``); trams on track 1 only in the San
  Francisco weather region; tracks 2 and 3 serve mission trains. So a map gets one
  train route, the best through line, in ``tracks.dat``; the other files get a tiny
  placeholder loop far outside the map.
- A track is always a loop: after the last node a train runs straight to node 0. A
  line that enters and leaves the map is written there-and-back: out along the line,
  back along the same nodes. Each end is carried on past the edge of the playable box
  along the mapped line (or straight on when the data stops), so the turn sits where
  no camera can be: the game deletes a random train once every carriage is more than
  220 m from the camera.
- Exactly six station flags (the game has six fixed station slots and fills the ones a
  file leaves empty with stock coordinates). Real stops get a flag on each leg; the
  rest sit at the ends of the run-outs.
- A player-driven train above top speed leaves the rails where two successive node
  steps turn by more than about 5.1 degrees (dot product under 0.996) outside a tunnel.
  Nodes are spaced so no step turns more than ``turn_target_deg``.
- Positions are stored to 1/8 m, distances are 2-D, the loop must stay under 21845 m
  and the file under 46384 bytes (``saearth.writers.tracks``).

The stage writes world-model layers only (rule 6): the track file content is returned
as ``TrackFile`` objects, which the writer step writes. Inputs are plain values: rail
ways (``rail_ways_from_raw``), a ground height function, optionally the road graph for
crossings, station points and hand edits keyed by way ID. Deterministic: ways and
edges are processed in ID order, every choice has a full tie-break, no randomness.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

from saearth.edits import Edit, replay
from saearth.generate.analysis import EditSpec, Finding, Fix, finding_id, make
from saearth.generate.crossings import UnderLine, find_crossings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph, parse_layer
from saearth.writers import tracks as trk

F64 = NDArray[np.float64]
HeightFn = Callable[[F64, F64], F64]
Point = tuple[float, float]
Point3 = tuple[float, float, float]
RailClass = Literal[
    "main", "branch", "line", "siding", "yard", "spur", "crossover", "tram", "disused", "inactive"
]

RAIL_LAYER = "railways"
"""Override-log layer for hand edits of railways, keyed by OSM way ID. Props read here:
``role``: ``"main"`` (put this way on the train route) or ``"none"`` (never)."""

TRAIN_RAILWAYS = frozenset({"rail", "narrow_gauge", "preserved", "light_rail"})
"""``railway=*`` values a train can run on."""
DISUSED_RAILWAYS = frozenset({"disused", "abandoned"})
"""``railway=*`` values drawn as an old line (owner, 2026-11-27): rusty rails in an
overgrown bed laid on the ground, no trains, no crossings, never on a train route.
``razed`` and ``dismantled`` (nothing left to see) stay undrawn."""
SERVICE_CLASSES: Mapping[str, RailClass] = {
    "siding": "siding",
    "yard": "yard",
    "spur": "spur",
    "crossover": "crossover",
}
CLASS_RANK: Mapping[str, int] = {
    "main": 0,
    "branch": 1,
    "line": 2,
    "siding": 3,
    "crossover": 4,
    "yard": 5,
    "spur": 6,
    "tram": 7,
    "disused": 8,
    "inactive": 9,
}
THROUGH_CLASSES = frozenset({"main", "branch", "line"})
"""Classes a train route may use. ``line`` is a running line with neither ``usage`` nor
``service`` (it joins main or branch pieces)."""
BED_WIDTH_M: Mapping[str, float] = {
    "main": 4.6,
    "branch": 4.6,
    "line": 4.6,
    "siding": 4.0,
    "crossover": 4.0,
    "yard": 4.0,
    "spur": 4.0,
    "tram": 3.0,
    "disused": 3.6,
}
"""Ballast top width per track: a standard-gauge sleeper is 2.6 m long with about 1 m
of shoulder each side on running lines (railway practice; the stock track models are
not measured here)."""

STOCK_TRACK_STATS: Mapping[str, float] = {
    "spacing_median_m": 14.85,
    "spacing_p95_m": 45.3,
    "grade_p95": 0.141,
    "grade_max": 0.25,
    "grade_max_50m": 0.246,
    "turn_p95_deg": 7.43,
    "turn_max_deg": 15.19,
    "radius_p5_m": 81.4,
    "radius_min_m": 17.9,
}
"""Measured on the stock ``tracks.dat`` (926 nodes): plan spacing, grade per segment
and over at least 50 m, turn per node and the circumradius through nodes i-2, i, i+2."""
DERAIL_DOT = 0.996
"""``CTrain::ProcessControl``: a player-driven train faster than 1.0 (50 m/s) leaves the
rails where two successive node steps have a dot product under this, outside tunnels."""
REMOVE_RADIUS_M = 220.0
"""``CTrain::DoTrainGenerationAndRemoval``: a random train is deleted once all its
carriages are this far (2-D) from the camera."""
STATION_SLOW_M = 500.0
"""Trains slow down within this distance before a station (FindMaximumSpeedToStopAtStations)."""


@dataclass(frozen=True)
class RailOptions:
    play_half_m: float = 3000.0
    """Half side of the playable box (the core, centred on 0, 0)."""
    coord_limit_m: float = 4090.0
    """Track nodes must stay inside +-4096 m (i16 in 1/8 m); a little margin."""
    run_out_m: float = 900.0
    """How far past the edge of the playable box each end of a there-and-back line runs.
    The removal radius (220 m) plus a long train (about 120 m) is the least that hides
    the turn from a camera at the edge; the turn's station flags slow trains for 500 m
    before it, so more is better, up to the coordinate limit."""
    min_run_out_m: float = 350.0
    """Below this the turn can be seen from inside the map: a finding."""
    dense_m: float = 2.0
    min_radius_m: float = 80.0
    """Curves tighter than this are smoothed (stock: 5th percentile 81 m)."""
    radius_chord_m: float = 10.0
    """Radius is measured through points this far (arc) either side."""
    max_shift_m: float = 4.0
    """Smoothing may move the route at most this far from the mapped line."""
    base_smooth_passes: int = 40
    """Taubin passes over the whole route (2 m points) that round the mapped polygon's
    corners before curves are checked."""
    max_grade: float = 0.04
    """Gradient clamp. Real main lines stay under about 2 %; stock tracks reach 25 %
    (95th percentile 14 %), and random trains do not care (they move on rails, not
    under physics), so 4 % is far inside what the game handles."""
    grade_window_m: float = 20.0
    profile_smooth_m: float = 60.0
    max_spacing_m: float = 15.0
    """Longest node step (stock median 14.85 m)."""
    min_spacing_m: float = 2.0
    turn_target_deg: float = 4.5
    """Most a node step may turn (derail threshold 5.13 degrees)."""
    bed_raise_m: float = 0.3
    """Ballast top above the graded ground."""
    rail_above_bed_m: float = 0.2
    """Rail top (where the game puts the wheels: node z) above the ballast top."""
    cut_cap_m: float = 25.0
    """Own choice: the most the train route's bed may be cut into the ground. A stretch
    that would need more is kept as a tunnel the map data does not have (not graded, not
    drawn; the train runs on inside the hill) and listed as a finding; the stock lines'
    deepest cuttings are well under this."""
    portal_cut_m: float = 8.0
    """Such an unmapped tunnel starts where the cutting is this deep (a portal headwall's
    height above the rails), not at ``cut_cap_m``."""
    tunnel_cover_m: float = 5.5
    """Ground above the rail top inside a tunnel under this shows the train through the
    hill (a freight car is about 4.5 m tall): a finding."""
    join_max_deg: float = 35.0
    """Two pieces of line continue each other through a junction only if they turn by
    less than this."""
    station_snap_m: float = 60.0
    file_margin_bytes: int = 400


@dataclass(frozen=True)
class RailWay:
    id: str
    refs: tuple[str, ...]
    points: tuple[Point, ...]
    railway: str
    usage: str | None = None
    service: str | None = None
    bridge: bool = False
    tunnel: bool = False
    layer: int = 0
    name: str | None = None


@dataclass(frozen=True)
class RailEdge:
    """A piece of a way between two graph vertices (way ends and shared nodes)."""

    id: str
    way: str
    a: str
    b: str
    points: tuple[Point, ...]
    cls: RailClass
    bridge: bool
    tunnel: bool
    layer: int
    name: str | None

    @property
    def length(self) -> float:
        return math.fsum(math.dist(p, q) for p, q in itertools.pairwise(self.points))


@dataclass(frozen=True)
class RailGraph:
    vertices: Mapping[str, Point]
    edges: tuple[RailEdge, ...]


@dataclass(frozen=True)
class Line:
    """A continuous line through the graph: edges joined at junctions where they
    continue each other within ``join_max_deg``."""

    id: str
    edges: tuple[tuple[str, bool], ...]
    """(edge ID, forward) in order."""
    points: tuple[Point, ...]
    length_m: float
    core_length_m: float
    closed: bool
    cls: RailClass


@dataclass(frozen=True)
class StationPoint:
    id: str
    x: float
    y: float
    kind: str
    """``station``, ``halt``, ``stop`` or ``platform``."""
    name: str | None = None


@dataclass(frozen=True)
class TrainRoute:
    id: str
    line: str
    mode: Literal["loop", "there_and_back"]
    nodes: tuple[trk.TrackNode, ...]
    centre: tuple[Point3, ...]
    """The smoothed one-way centre line at rail top (dense), from the start run-out end
    to the end one."""
    length_m: float
    """One way, run-outs included."""
    core_length_m: float
    loop_length_m: float
    enters: Point | None
    leaves: Point | None
    run_out_m: tuple[float, float]
    stations: tuple[str, ...]
    tunnel: tuple[bool, ...] = ()
    """Per ``centre`` point: inside a tunnel (mapped, or a cut deeper than
    ``RailOptions.cut_cap_m``). No bed is graded or drawn there; the track nodes run on
    through the hill (docs/spikes/54-five-map-faults.md)."""
    bridge: tuple[bool, ...] = ()
    """Per ``centre`` point: on a mapped bridge (not in a tunnel). Drawn as a deck on
    piers, the ground under it not filled."""


@dataclass(frozen=True)
class RailPortal:
    """Where a railway enters a tunnel: the ballast top at the bed's last point and the
    direction into the tunnel (unit, plan). Beds are not graded past it (beyond
    ``railbed.PORTAL_GRADE_M``) and a headwall closes the hillside there
    (``bridges.build_structures``)."""

    id: str
    x: float
    y: float
    z: float
    dx: float
    dy: float
    width_m: float
    """Bed width (the opening is a little wider)."""
    tunnel: str
    """The tunnel's way (or ``cut:<route id>`` for a cut kept as a tunnel)."""


@dataclass(frozen=True)
class BarrierPlacement:
    """A stock crossing model next to a level crossing, after the stock pattern."""

    model: Literal["traincross1", "traincross2"]
    x: float
    y: float
    z_above_road_m: float
    heading_deg: float
    """Rotation about +z, counter-clockwise, of the model's +y from world +y (the
    convention of ``writers.ipl.quaternion_from_heading``)."""
    light_box: tuple[float, float, float, float] | None
    """traincross1 only: (x0, y0, x1, y1), the box in which the game marks car path
    links while a train is near."""


@dataclass(frozen=True)
class LevelCrossing:
    id: str
    road_edge: str
    rail_edge: str
    rail_way: str
    x: float
    y: float
    angle_deg: float
    s_road: float
    """Arc length along the road edge to the crossing."""
    road_mode: str
    road_highway: str
    on_route: bool
    route_s: float | None
    rail_z: float | None
    road_name: str | None = None
    rail_name: str | None = None
    barriers: tuple[BarrierPlacement, ...] = ()
    road_edges: tuple[str, ...] = ()
    """Every road edge crossing here (the main one is ``road_edge``: vehicle first)."""
    rail_edges: tuple[str, ...] = ()
    tracks: int = 1
    """Rail ways crossed here (side-by-side tracks count once each)."""
    road_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class BedLine:
    id: str
    edges: tuple[str, ...]
    points: tuple[Point3, ...]
    """Ballast top centre line."""
    width_m: float
    cls: RailClass
    on_route: bool
    bridge: bool = False


@dataclass(frozen=True)
class RailPlan:
    graph: RailGraph
    lines: tuple[Line, ...]
    route: TrainRoute | None
    track_files: Mapping[str, trk.TrackFile]
    crossings: tuple[LevelCrossing, ...]
    separated: tuple[tuple[str, str, str], ...]
    """(road edge, rail edge, which is above: ``road`` or ``rail``)."""
    beds: tuple[BedLine, ...]
    findings: tuple[Finding, ...]
    stats: Mapping[str, Any] = field(default_factory=dict)
    portals: tuple[RailPortal, ...] = ()


# --------------------------------------------------------------------------------------
# Input
# --------------------------------------------------------------------------------------


def rail_ways_from_raw(
    ways: Iterable[tuple[str, Sequence[str], Mapping[str, str]]],
    nodes: Mapping[str, tuple[float, float]],
    frame: LocalFrame,
) -> tuple[RailWay, ...]:
    """Railway ways (``railway=*`` set) from raw ways ``(feature id, node refs, tags)``,
    projected to local metres; waterways are skipped. Tag values are data (rule 10)."""
    out: list[RailWay] = []
    for fid, refs, tags in sorted(ways, key=lambda w: w[0]):
        rail = tags.get("railway")
        if not rail:
            continue
        kept = [r for r in refs if r in nodes]
        pts: list[Point] = []
        rs: list[str] = []
        for r in kept:
            p = frame.to_local(*nodes[r])
            if pts and p == pts[-1]:
                continue
            pts.append(p)
            rs.append(r)
        if len(pts) < 2:
            continue
        out.append(
            RailWay(
                id=fid,
                refs=tuple(rs),
                points=tuple(pts),
                railway=rail,
                usage=tags.get("usage"),
                service=tags.get("service"),
                bridge=tags.get("bridge", "no") != "no",
                tunnel=tags.get("tunnel", "no") not in ("no", "building_passage"),
                layer=parse_layer(tags.get("layer")),
                name=tags.get("name"),
            )
        )
    return tuple(out)


def station_points(
    stations: Iterable[tuple[str, float, float, str, str | None]], frame: LocalFrame
) -> tuple[StationPoint, ...]:
    """Station points from raw ``(feature id, lat, lon, kind, name)`` (the station
    fetch, ``saearth.fetch.stations``), projected to local metres, sorted by ID. Names
    are data (rule 10)."""
    out = []
    for fid, lat, lon, kind, name in sorted(stations, key=lambda s: s[0]):
        x, y = frame.to_local(lat, lon)
        out.append(StationPoint(fid, x, y, kind, name))
    return tuple(out)


ROLE_VALUES = ("auto", "main", "none")


def rail_edits(
    ways: Sequence[RailWay], edits: Iterable[Edit]
) -> tuple[dict[str, dict[str, Any]], tuple[tuple[int, str, str], ...]]:
    """The ``railways`` layer of the override log as ``plan_rail``'s ``edits``: way ID
    -> props, over a base where every way has ``role="auto"``. Returns the mapping and
    the orphans (log seq, feature, why) for the findings list: an unknown way, an
    unknown key or a bad value is not applied. Values are data (rule 10)."""
    base = {RAIL_LAYER: {w.id: {"role": "auto"} for w in ways}}
    result = replay(base, [e for e in edits if e.layer == RAIL_LAYER])
    orphans = [(o.edit.seq, o.edit.feature, o.reason) for o in result.orphans]
    out: dict[str, dict[str, Any]] = {}
    for fid, props in sorted(result.features.get(RAIL_LAYER, {}).items()):
        bad = [k for k in props if k != "role"]
        role = props.get("role", "auto")
        if bad or role not in ROLE_VALUES:
            orphans.append((-1, fid, f"unknown key or value: {sorted(props.items())}"))
            continue
        if role != "auto":
            out[fid] = {"role": role}
    return out, tuple(orphans)


def classify(way: RailWay) -> RailClass:
    if way.railway == "tram":
        return "tram"
    if way.railway in DISUSED_RAILWAYS:
        return "disused"
    if way.railway not in TRAIN_RAILWAYS:
        return "inactive"
    if way.service:
        return SERVICE_CLASSES.get(way.service, "spur")
    if way.usage == "main":
        return "main"
    if way.usage == "branch":
        return "branch"
    if way.usage in ("industrial", "military", "test"):
        return "spur"
    return "line"


def build_rail_graph(
    ways: Sequence[RailWay], edits: Mapping[str, Mapping[str, Any]] | None = None
) -> RailGraph:
    """Split ways at shared nodes. Vertices are OSM node IDs. Inactive ways (razed,
    dismantled, platforms and the like) are left out; disused and abandoned lines are
    kept as class ``disused`` (drawn as an old line, never on a route).
    A way edited to ``role="main"`` counts as main line."""
    edits = edits or {}
    active = [w for w in sorted(ways, key=lambda w: w.id) if classify(w) != "inactive"]
    uses: dict[str, int] = {}
    for w in active:
        for r in set(w.refs):
            uses[r] = uses.get(r, 0) + 1
    vertices: dict[str, Point] = {}
    edges: list[RailEdge] = []
    for w in active:
        cls = classify(w)
        if edits.get(w.id, {}).get("role") == "main":
            cls = "main"
        cut = [0] + [i for i in range(1, len(w.refs) - 1) if uses[w.refs[i]] > 1]
        cut.append(len(w.refs) - 1)
        for k, (i, j) in enumerate(itertools.pairwise(cut)):
            a, b = w.refs[i], w.refs[j]
            vertices[a] = w.points[i]
            vertices[b] = w.points[j]
            edges.append(
                RailEdge(
                    id=f"{w.id}#{k}",
                    way=w.id,
                    a=a,
                    b=b,
                    points=w.points[i : j + 1],
                    cls=cls,
                    bridge=w.bridge,
                    tunnel=w.tunnel,
                    layer=w.layer,
                    name=w.name,
                )
            )
    return RailGraph(dict(sorted(vertices.items())), tuple(edges))


# --------------------------------------------------------------------------------------
# Lines through junctions
# --------------------------------------------------------------------------------------


def _end_dir(points: Sequence[Point], at_start: bool, reach: float = 30.0) -> Point:
    """Unit vector pointing away from the vertex along the edge, over ``reach`` m."""
    pts = list(points) if at_start else list(reversed(points))
    p0 = pts[0]
    acc = 0.0
    q = pts[-1]
    for a, b in itertools.pairwise(pts):
        acc += math.dist(a, b)
        if acc >= reach:
            q = b
            break
    dx, dy = q[0] - p0[0], q[1] - p0[1]
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _in_box(p: Point, half: float) -> bool:
    return abs(p[0]) <= half and abs(p[1]) <= half


def _length_in_box(points: Sequence[Point], half: float) -> float:
    total = 0.0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        if seg == 0:
            continue
        n = max(1, math.ceil(seg / 5.0))
        for k in range(n):
            t = (k + 0.5) / n
            if _in_box((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), half):
                total += seg / n
    return total


def build_lines(
    graph: RailGraph,
    options: RailOptions = RailOptions(),
    classes: frozenset[str] = THROUGH_CLASSES,
) -> tuple[Line, ...]:
    """Join edges of ``classes`` into continuous lines. At each vertex the incident
    edges are paired greedily by how little they turn (plus a penalty when the classes
    differ), within ``join_max_deg``; unpaired edges end a line there. Lines are sorted
    by core length, longest first."""
    edges = {e.id: e for e in graph.edges if e.cls in classes}
    inc: dict[str, list[tuple[str, bool]]] = {}
    for e in edges.values():
        inc.setdefault(e.a, []).append((e.id, True))
        inc.setdefault(e.b, []).append((e.id, False))
    partner: dict[tuple[str, bool], tuple[str, bool]] = {}
    for v in sorted(inc):
        ends = sorted(inc[v])
        cands: list[tuple[float, str, str, tuple[str, bool], tuple[str, bool]]] = []
        for x, y in itertools.combinations(ends, 2):
            if x[0] == y[0]:
                continue
            dx = _end_dir(edges[x[0]].points, x[1])
            dy = _end_dir(edges[y[0]].points, y[1])
            # Continuing means leaving along y the opposite way we arrived along x.
            cos = -(dx[0] * dy[0] + dx[1] * dy[1])
            turn = math.degrees(math.acos(max(-1.0, min(1.0, cos))))
            if turn > options.join_max_deg:
                continue
            ca, cb = edges[x[0]].cls, edges[y[0]].cls
            penalty = 0.0 if ca == cb else 5.0 * abs(CLASS_RANK[ca] - CLASS_RANK[cb])
            cands.append((turn + penalty, x[0], y[0], x, y))
        used: set[tuple[str, bool]] = set()
        for _, _, _, x, y in sorted(cands):
            if x in used or y in used:
                continue
            used.update((x, y))
            partner[x] = y
            partner[y] = x
    seen: set[str] = set()
    out: list[Line] = []

    def walk(start: str, forward: bool) -> list[tuple[str, bool]]:
        chain = [(start, forward)]
        cur, fwd = start, forward
        while True:
            # leaving end of (cur, fwd): its b end if forward else its a end
            end_key = (cur, not fwd)
            nxt = partner.get(end_key)
            if nxt is None or nxt[0] in seen or nxt[0] == start:
                break
            seen.add(nxt[0])
            cur, fwd = nxt[0], nxt[1]
            chain.append((cur, fwd))
        return chain

    for eid in sorted(edges):
        if eid in seen:
            continue
        seen.add(eid)
        ahead = walk(eid, True)
        behind = walk(eid, False)
        chain = [(i, not f) for i, f in reversed(behind[1:])] + ahead
        closed = False
        last_id, last_fwd = chain[-1]
        last_end = edges[last_id].b if last_fwd else edges[last_id].a
        first_id, first_fwd = chain[0]
        first_start = edges[first_id].a if first_fwd else edges[first_id].b
        if last_end == first_start:
            # A ring: one closed way, or the chain's two free ends paired at one vertex.
            closed = len(chain) == 1 or partner.get((last_id, not last_fwd)) == (
                first_id,
                first_fwd,
            )
        pts: list[Point] = []
        for i, f in chain:
            seq = edges[i].points if f else tuple(reversed(edges[i].points))
            pts.extend(seq if not pts else seq[1:])
        best = min(chain, key=lambda c: (CLASS_RANK[edges[c[0]].cls], c[0]))
        out.append(
            Line(
                id=f"rail-line:{min(i for i, _ in chain)}",
                edges=tuple(chain),
                points=tuple(pts),
                length_m=math.fsum(edges[i].length for i, _ in chain),
                core_length_m=_length_in_box(pts, options.play_half_m),
                closed=closed,
                cls=edges[best[0]].cls,
            )
        )
    out.sort(key=lambda ln: (-round(ln.core_length_m, 3), CLASS_RANK[ln.cls], ln.id))
    return tuple(out)


# --------------------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------------------


def _densify(points: Sequence[Point], step: float) -> F64:
    out: list[Point] = [points[0]]
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        n = max(1, math.ceil(seg / step))
        for k in range(1, n + 1):
            t = k / n
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])))
    return np.asarray(out, dtype=np.float64)


def _stations(p: F64) -> F64:
    d = np.hypot(np.diff(p[:, 0]), np.diff(p[:, 1]))
    return np.concatenate([[0.0], np.cumsum(d)])


def _resample(p: F64, step: float) -> F64:
    s = _stations(p)
    if s[-1] <= 0:
        return p.copy()
    n = max(2, math.ceil(s[-1] / step) + 1)
    t = np.linspace(0.0, s[-1], n)
    return np.column_stack([np.interp(t, s, p[:, 0]), np.interp(t, s, p[:, 1])])


def radius_profile(p: F64, chord_m: float, dense_m: float) -> F64:
    """Circumradius through the points ``chord_m`` before and after each point of an
    evenly spaced polyline (inf where straight; ends use what is there)."""
    k = max(1, round(chord_m / dense_m))
    n = len(p)
    i = np.arange(n)
    a = p[np.clip(i - k, 0, n - 1)]
    c = p[np.clip(i + k, 0, n - 1)]
    b = p
    ab = np.hypot(*(b - a).T)
    bc = np.hypot(*(c - b).T)
    ca = np.hypot(*(a - c).T)
    cross = np.abs(
        (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        r = ab * bc * ca / (2.0 * cross)
    r[~np.isfinite(r)] = np.inf
    r[(i - k < 0) | (i + k > n - 1)] = np.inf
    out: F64 = r.astype(np.float64)
    return out


def _smooth_xy(p: F64, opts: RailOptions) -> tuple[F64, int]:
    """Taubin smoothing where curves are tighter than ``min_radius_m``, the ends pinned,
    each point kept within ``max_shift_m`` of where it started. Returns the points and
    the number of passes."""
    orig = p.copy()
    q = p.copy()
    passes = 0

    def cap() -> None:
        shift = q - orig
        dist = np.hypot(shift[:, 0], shift[:, 1])
        over = dist > opts.max_shift_m
        if over.any():
            q[over] = orig[over] + shift[over] * (opts.max_shift_m / dist[over])[:, None]

    # Light smoothing everywhere first: mapped lines are polygons, and a corner of a few
    # degrees every 50 m reads as a kink under a train.
    for _ in range(opts.base_smooth_passes):
        for lam in (0.5, -0.53):
            lap = np.zeros_like(q)
            lap[1:-1] = 0.5 * (q[:-2] + q[2:]) - q[1:-1]
            q[1:-1] += lam * lap[1:-1]
    cap()
    win = max(2, round(opts.radius_chord_m * 2 / opts.dense_m))
    for passes in range(1, 401):  # noqa: B007
        r = radius_profile(q, opts.radius_chord_m, opts.dense_m)
        tight = r < opts.min_radius_m
        if not tight.any():
            break
        mask = np.convolve(tight.astype(np.float64), np.ones(2 * win + 1), mode="same") > 0
        mask[0] = mask[-1] = False
        # Plain Laplacian here: pulling a tight curve inward is the point.
        lap = np.zeros_like(q)
        lap[1:-1] = 0.5 * (q[:-2] + q[2:]) - q[1:-1]
        q[mask] += 0.5 * lap[mask]
        cap()
    return q, passes


def _grades(s: F64, z: F64, window: float) -> F64:
    """|dz/ds| over ``window`` m (forward), per point."""
    j = np.searchsorted(s, s + window)
    j = np.clip(j, 0, len(s) - 1)
    ds = s[j] - s
    with np.errstate(divide="ignore", invalid="ignore"):
        g = np.abs(z[j] - z) / ds
    g[ds < window * 0.5] = 0.0
    return np.nan_to_num(g)


def _clamp_grade(s: F64, z: F64, g: float) -> F64:
    """Limit the slope to ``g`` with as little change as possible: the profile is
    pulled between an upper envelope (lowered peaks) and a lower envelope (raised
    dips), alternating until both bounds hold."""
    out = z.copy()
    for _ in range(50):
        prev = out.copy()
        for i in range(1, len(out)):
            lim = g * (s[i] - s[i - 1])
            out[i] = min(max(out[i], out[i - 1] - lim), out[i - 1] + lim)
        for i in range(len(out) - 2, -1, -1):
            lim = g * (s[i + 1] - s[i])
            out[i] = min(max(out[i], out[i + 1] - lim), out[i + 1] + lim)
        if np.allclose(out, prev, atol=1e-6):
            break
    return out


def _moving_average(s: F64, z: F64, window: float) -> F64:
    if window <= 0 or len(z) < 3:
        return z.copy()
    c = np.concatenate([[0.0], np.cumsum(z)])
    lo = np.searchsorted(s, s - window / 2)
    hi = np.searchsorted(s, s + window / 2, side="right")
    out: F64 = (c[hi] - c[lo]) / np.maximum(hi - lo, 1)
    return out


def _turn_deg(a: Point3, b: Point3, c: Point3) -> float:
    v1 = np.subtract(b, a)
    v2 = np.subtract(c, b)
    n1, n2 = float(np.linalg.norm(v1)), float(np.linalg.norm(v2))
    if n1 == 0 or n2 == 0:
        return 0.0
    cos = float(np.dot(v1, v2)) / (n1 * n2)
    return math.degrees(math.acos(max(-1.0, min(1.0, cos))))


def _box_exit(p: F64, half: float) -> tuple[int | None, int | None]:
    inside = (np.abs(p[:, 0]) <= half) & (np.abs(p[:, 1]) <= half)
    idx = np.flatnonzero(inside)
    if len(idx) == 0:
        return None, None
    return int(idx[0]), int(idx[-1])


# --------------------------------------------------------------------------------------
# The train route
# --------------------------------------------------------------------------------------


@dataclass
class _RouteWork:
    xy: F64
    s: F64
    z: F64
    mapped: F64
    enters: Point | None
    leaves: Point | None
    run_out: tuple[float, float]
    min_radius_before: float
    min_radius_after: float
    max_shift: float
    grade_before: float
    grade_after: float
    clamped_m: float
    bridge_mask: NDArray[np.bool_]
    """On a bridge or in a tunnel (heights run straight across)."""
    tunnel_mask: NDArray[np.bool_]
    """In a tunnel (mapped, or a cut kept as one): the only place the game's derail rule
    does not apply, and where no bed is graded or drawn."""
    deep_mask: NDArray[np.bool_]
    """Kept as a tunnel because the cut would be deeper than ``cut_cap_m``."""
    ground: F64
    """The ground under each point (the plan's ground function)."""
    derail_free: NDArray[np.bool_]
    """In a mapped tunnel: where the derail rule is not checked."""
    on_bridge: NDArray[np.bool_]
    """On a mapped bridge (and not in a kept tunnel)."""


def _extend(p: F64, run: float, half: float, limit: float) -> tuple[F64, float]:
    """Carry the end of ``p`` (its last point) straight on along its last 30 m until it
    is ``run`` m past the box edge measured along the path, or reaches the limit."""
    end = p[-1]
    k = len(p) - 1
    while k > 0 and math.dist(p[k], end) < 30.0:
        k -= 1
    d = end - p[k]
    n = float(np.hypot(*d)) or 1.0
    d = d / n
    step = 2.0
    extra: list[F64] = []
    q = end.copy()
    outside = 0.0 if _in_box((float(q[0]), float(q[1])), half) else _outside_run(p, half)
    while outside < run:
        nq = q + d * step
        if max(abs(nq[0]), abs(nq[1])) > limit:
            break
        if not _in_box((float(nq[0]), float(nq[1])), half):
            outside += step
        q = nq
        extra.append(q.copy())
    if not extra:
        return p, outside
    return np.vstack([p, np.asarray(extra)]), outside


def _outside_run(p: F64, half: float) -> float:
    """Arc length at the end of ``p`` that lies outside the box."""
    total = 0.0
    for i in range(len(p) - 1, 0, -1):
        if _in_box((float(p[i][0]), float(p[i][1])), half):
            break
        total += float(np.hypot(*(p[i] - p[i - 1])))
    return total


def _trim_end(p: F64, run: float, half: float, limit: float) -> tuple[F64, float]:
    """Keep the path from its start to ``run`` m past its last exit from the box
    (or to where it reaches ``limit``); extend straight if the data stops earlier."""
    _first, last = _box_exit(p, half)
    if last is None:
        return p, 0.0
    acc = 0.0
    end = len(p) - 1
    for i in range(last + 1, len(p)):
        if max(abs(p[i][0]), abs(p[i][1])) > limit:
            end = i - 1
            break
        acc += float(np.hypot(*(p[i] - p[i - 1])))
        if acc >= run:
            end = i
            break
    q = p[: end + 1]
    if acc < run and max(abs(q[-1][0]), abs(q[-1][1])) < limit - 1.0:
        q, acc = _extend(q, run, half, limit)
    return q, acc


def _route_geometry(
    line: Line,
    graph: RailGraph,
    ground: HeightFn,
    deck_heights: Mapping[str, tuple[float, float]],
    opts: RailOptions,
    held: frozenset[str] = frozenset(),
) -> _RouteWork:
    """``held``: tunnel edges whose hill is kept (``held_tunnels``); other tunnels are
    open track for the bed."""
    edges = {e.id: e for e in graph.edges}
    dense = _densify(line.points, opts.dense_m)
    # Per dense point: is it on a bridge or in a tunnel, and which edge.
    seg_flags: list[tuple[bool, str]] = []
    for eid, _fwd in line.edges:
        e = edges[eid]
        n = len(_densify(e.points, opts.dense_m)) - 1
        seg_flags.extend([(e.bridge or e.tunnel, eid)] * n)
    half, limit = opts.play_half_m, opts.coord_limit_m
    if line.closed:
        p = dense
        run = (0.0, 0.0)
    else:
        p, r1 = _trim_end(dense, opts.run_out_m, half, limit)
        p2, r0 = _trim_end(p[::-1].copy(), opts.run_out_m, half, limit)
        p = p2[::-1].copy()
        run = (r0, r1)
    p = _resample(p, opts.dense_m)
    mapped = p.copy()
    r_before = radius_profile(p, opts.radius_chord_m, opts.dense_m)
    q, _ = _smooth_xy(p, opts)
    r_after = radius_profile(q, opts.radius_chord_m, opts.dense_m)
    s = _stations(q)
    # Bridge and tunnel spans: each resampled point takes the flag of the nearest
    # point of the mapped line (a monotone walk), then decks run end to end.
    flags = np.zeros(len(q), dtype=bool)
    tunnel = np.zeros(len(q), dtype=bool)
    mapped_tunnel = np.zeros(len(q), dtype=bool)
    mapped_bridge = np.zeros(len(q), dtype=bool)
    span_edge: list[str | None] = [None] * len(q)
    j = int(np.argmin(np.hypot(dense[:, 0] - mapped[0][0], dense[:, 1] - mapped[0][1])))
    for i in range(len(q)):
        best = j
        bd = float(np.hypot(*(dense[j] - mapped[i])))
        for k in range(j, min(len(dense), j + 40)):
            d = float(np.hypot(*(dense[k] - mapped[i])))
            if d < bd:
                best, bd = k, d
        j = best
        if bd < 3 * opts.dense_m and 0 < best <= len(seg_flags):
            flags[i], span_edge[i] = seg_flags[best - 1]
            tunnel[i] = seg_flags[best - 1][1] in held
            mapped_tunnel[i] = edges[seg_flags[best - 1][1]].tunnel
            mapped_bridge[i] = edges[seg_flags[best - 1][1]].bridge
    z_ground = ground(q[:, 0].copy(), q[:, 1].copy()).astype(np.float64)
    z = z_ground.copy()
    i = 0
    n = len(q)
    while i < n:
        if not flags[i]:
            i += 1
            continue
        k = i
        while k + 1 < n and flags[k + 1]:
            k += 1
        a, b = max(0, i - 1), min(n - 1, k + 1)
        za, zb = float(z_ground[a]), float(z_ground[b])
        span = span_edge[i]
        way = edges[span].way if span else None
        if way is not None and way in deck_heights:
            za, zb = deck_heights[way]
        elif tunnel[i] and (i == 0) != (k == n - 1):
            # A tunnel that runs on past the end of the route (out of the map) has no
            # far portal: the hill top there is not a height for the rails. Hold the
            # height of the portal it has.
            if i == 0:
                za = zb
            else:
                zb = za
        t = (s[a : b + 1] - s[a]) / max(s[b] - s[a], 1e-9)
        z[a : b + 1] = za + t * (zb - za)
        i = k + 1
    g_before = float(_grades(s, z, opts.grade_window_m).max()) if n > 1 else 0.0
    zs = _moving_average(s, z, opts.profile_smooth_m)
    zs[flags] = z[flags]
    zc = _clamp_grade(s, zs, opts.max_grade)
    clamped = float(np.sum(np.abs(zc - zs) > 0.05) * opts.dense_m)
    deep = _deep_cuts(z_ground - zc, flags, opts.cut_cap_m, opts.portal_cut_m)
    g_after = float(_grades(s, zc, opts.grade_window_m).max()) if n > 1 else 0.0
    shift = np.hypot(*(q - mapped).T)
    ends = _box_exit(q, half)
    enters = (
        None if ends[0] is None or ends[0] == 0 else (float(q[ends[0]][0]), float(q[ends[0]][1]))
    )
    leaves = (
        None
        if ends[1] is None or ends[1] == n - 1
        else (float(q[ends[1]][0]), float(q[ends[1]][1]))
    )
    finite_b = r_before[np.isfinite(r_before)]
    finite_a = r_after[np.isfinite(r_after)]
    return _RouteWork(
        xy=q,
        s=s,
        z=zc,
        mapped=mapped,
        enters=enters,
        leaves=leaves,
        run_out=run,
        min_radius_before=float(finite_b.min()) if len(finite_b) else math.inf,
        min_radius_after=float(finite_a.min()) if len(finite_a) else math.inf,
        max_shift=float(shift.max()) if len(shift) else 0.0,
        grade_before=g_before,
        grade_after=g_after,
        clamped_m=clamped,
        bridge_mask=flags,
        tunnel_mask=tunnel | deep,
        derail_free=mapped_tunnel,
        on_bridge=mapped_bridge & ~(tunnel | deep),
        deep_mask=deep,
        ground=z_ground,
    )


def _deep_cuts(
    cut: F64, structure: NDArray[np.bool_], cap: float, portal: float
) -> NDArray[np.bool_]:
    """Points of the route kept as a tunnel the data does not have: each run of points
    (off bridges and mapped tunnels) whose cut into the ground exceeds ``cap`` somewhere,
    widened out to where the cut is ``portal`` or less."""
    out = np.zeros(len(cut), dtype=bool)
    over = (cut > cap) & ~structure
    i, n = 0, len(cut)
    while i < n:
        if not over[i]:
            i += 1
            continue
        a = i
        while a > 0 and cut[a - 1] > portal and not structure[a - 1]:
            a -= 1
        b = i
        while b + 1 < n and (over[b + 1] or (cut[b + 1] > portal and not structure[b + 1])):
            b += 1
        out[a : b + 1] = True
        i = b + 1
    return out


def _runs(mask: Sequence[bool] | NDArray[np.bool_]) -> list[tuple[int, int]]:
    """(first, last) index of each run of True."""
    out: list[tuple[int, int]] = []
    i, n = 0, len(mask)
    while i < n:
        if not mask[i]:
            i += 1
            continue
        k = i
        while k + 1 < n and mask[k + 1]:
            k += 1
        out.append((i, k))
        i = k + 1
    return out


def _tunnel_findings(route: TrainRoute, work: _RouteWork, opts: RailOptions) -> list[Finding]:
    """A cut kept as a tunnel (medium: the data has no tunnel there), and a tunnel whose
    hill is too thin to hide the train (low), inside the playable box."""
    out: list[Finding] = []
    inside = np.array([_in_box((float(x), float(y)), opts.play_half_m) for x, y in work.xy])
    cut = work.ground - work.z
    for i, k in _runs(work.deep_mask & inside):
        j = i + int(np.argmax(cut[i : k + 1]))
        length = float(work.s[k] - work.s[i])
        out.append(
            make(
                "rail_cut_too_deep",
                "medium",
                (float(work.xy[j][0]), float(work.xy[j][1])),
                [route.id, f"cut:{round(float(work.s[i]))}"],
                f"The train route would need a cutting {float(cut[j]):.0f} m deep here "
                f"(limit {opts.cut_cap_m:.0f} m). It is not dug: {length:.0f} m of it is "
                "kept as a tunnel through the hill, with a portal at each end. If the line "
                "really runs in a tunnel, tag it so in the map data.",
                (),
                {"cut_m": round(float(cut[j]), 1), "length_m": round(length)},
            )
        )
    plain = work.tunnel_mask & ~work.deep_mask & inside
    lift = opts.bed_raise_m + opts.rail_above_bed_m
    for i, k in _runs(plain):
        cover = cut[i : k + 1] - lift
        # The ends of a tunnel are at the portals, where the cover is nil by definition.
        trim = max(1, round(15.0 / opts.dense_m))
        if k - i + 1 <= 2 * trim:
            continue
        inner = cover[trim:-trim]
        j = i + trim + int(np.argmin(inner))
        if float(inner.min()) >= opts.tunnel_cover_m:
            continue
        out.append(
            make(
                "rail_tunnel_shallow",
                "low",
                (float(work.xy[j][0]), float(work.xy[j][1])),
                [route.id, f"tunnel:{round(float(work.s[i]))}"],
                f"Inside a tunnel the ground stands only {float(inner.min()):.1f} m over the "
                f"rails (a train needs about {opts.tunnel_cover_m:.1f} m): a passing train "
                "shows through the ground here.",
                (),
                {"cover_m": round(float(inner.min()), 1)},
            )
        )
    return out


def _place_nodes(work: _RouteWork, opts: RailOptions) -> list[int]:
    """Indices into the dense route for track nodes: each step at most
    ``max_spacing_m``, short enough for the local radius to turn it at most
    ``turn_target_deg``, and never turning more than that from the step before (unless
    even the shortest step does: a kink the smoothing could not take out)."""
    r = radius_profile(work.xy, opts.radius_chord_m, opts.dense_m)
    s = work.s
    xy = work.xy
    target = math.radians(opts.turn_target_deg)
    cos_target = math.cos(target)
    idx = [0]
    i = 0
    n = len(s)

    def turn_ok(prev: int, cur: int, nxt: int) -> bool:
        a = xy[cur] - xy[prev]
        b = xy[nxt] - xy[cur]
        na, nb = float(np.hypot(*a)), float(np.hypot(*b))
        if na == 0 or nb == 0:
            return True
        return float(np.dot(a, b)) / (na * nb) >= cos_target

    while i < n - 1:
        j = i + 1
        while j < n - 1:
            local = float(r[i : j + 2].min())
            allowed = max(opts.min_spacing_m, min(opts.max_spacing_m, target * local))
            if s[j + 1] - s[i] > allowed:
                break
            if len(idx) > 1 and not turn_ok(idx[-2], i, j + 1):
                break
            j += 1
        idx.append(j)
        i = j
    return idx


def _route(
    line: Line,
    graph: RailGraph,
    ground: HeightFn,
    stations: Sequence[StationPoint],
    deck_heights: Mapping[str, tuple[float, float]],
    opts: RailOptions,
    held: frozenset[str] = frozenset(),
) -> tuple[TrainRoute, _RouteWork, dict[str, Any], list[Finding]]:
    work = _route_geometry(line, graph, ground, deck_heights, opts, held)
    lift = opts.bed_raise_m + opts.rail_above_bed_m
    findings: list[Finding] = []
    spacing = opts
    for _attempt in range(8):
        idx = _place_nodes(work, spacing)
        if line.closed and len(idx) > 3:
            # A ring's last point is its first: the game closes the loop itself.
            first, last = work.xy[idx[0]], work.xy[idx[-1]]
            if float(np.hypot(*(last - first))) < spacing.min_spacing_m:
                idx = idx[:-1]
        pts = [(float(work.xy[i][0]), float(work.xy[i][1]), float(work.z[i]) + lift) for i in idx]
        # Real stops: nearest node within the snap distance, inside the playable box.
        flagged_one_way: list[tuple[int, str]] = []
        for st in sorted(stations, key=lambda t: t.id):
            if st.kind not in ("station", "halt", "stop") or not _in_box(
                (st.x, st.y), opts.play_half_m
            ):
                continue
            d = [math.hypot(x - st.x, y - st.y) for x, y, _ in pts]
            k = int(np.argmin(d))
            if d[k] <= opts.station_snap_m and 0 < k < len(pts) - 1:
                flagged_one_way.append((k, st.id))
        flagged_one_way.sort()
        if line.closed:
            order = list(range(len(pts)))
        else:
            order = list(range(len(pts))) + list(range(len(pts) - 2, 0, -1))
        flags = [0] * len(order)
        used_stations: list[str] = []
        max_real = trk.MAX_STATIONS if line.closed else trk.MAX_STATIONS // 2
        real = flagged_one_way[:max_real]
        for k, sid in real:
            used_stations.append(sid)
            for pos, node_i in enumerate(order):
                if node_i == k:
                    flags[pos] = 1
        # Fill the rest at the ends of the run-outs (hidden), or spread on a loop.
        need = trk.MAX_STATIONS - sum(flags)
        if need > 0:
            if line.closed:
                cands = [p for p in range(len(order)) if not flags[p]]
                step = max(1, len(cands) // need)
                for p in cands[::step][:need]:
                    flags[p] = 1
            else:
                tip = len(pts) - 1
                tip_pos = order.index(tip)
                near_tip = sorted(
                    (p for p in range(len(order)) if not flags[p]),
                    key=lambda p: (min(abs(p - tip_pos), abs(p), len(order) - p), p),
                )
                for p in near_tip[:need]:
                    flags[p] = 1
        nodes = tuple(
            trk.node(pts[i][0], pts[i][1], pts[i][2], flags[pos]) for pos, i in enumerate(order)
        )
        tf = trk.TrackFile(nodes)
        size = len(trk.track_text(tf).encode("latin-1"))
        if size <= trk.BUFFER_BYTES - opts.file_margin_bytes:
            break
        spacing = RailOptions(**{**opts.__dict__, "max_spacing_m": spacing.max_spacing_m * 1.25})
    turns = [_turn_deg(pts[i - 1], pts[i], pts[i + 1]) for i in range(1, len(pts) - 1)]
    derail = [
        i
        for i, t in enumerate(turns, start=1)
        if math.cos(math.radians(t)) < DERAIL_DOT and not work.derail_free[idx[i]]
    ]
    centre = tuple(
        (float(x), float(y), float(z) + lift) for (x, y), z in zip(work.xy, work.z, strict=True)
    )
    core = _length_in_box([(float(x), float(y)) for x, y in work.xy], opts.play_half_m)
    route = TrainRoute(
        id=f"train-route:{line.id.split(':', 1)[1]}",
        line=line.id,
        mode="loop" if line.closed else "there_and_back",
        nodes=nodes,
        centre=centre,
        length_m=float(work.s[-1]),
        core_length_m=core,
        loop_length_m=trk.loop_length(nodes),
        enters=work.enters,
        leaves=work.leaves,
        run_out_m=work.run_out,
        stations=tuple(used_stations),
        tunnel=tuple(bool(t) for t in work.tunnel_mask),
        bridge=tuple(bool(b) for b in work.on_bridge),
    )
    spacings = [math.dist(pts[i][:2], pts[i + 1][:2]) for i in range(len(pts) - 1)]
    stats = {
        "nodes_one_way": len(pts),
        "nodes_in_file": len(nodes),
        "file_bytes": size,
        "spacing_median_m": float(np.median(spacings)) if spacings else 0.0,
        "spacing_min_m": min(spacings) if spacings else 0.0,
        "spacing_max_m": max(spacings) if spacings else 0.0,
        "turn_max_deg": max(turns) if turns else 0.0,
        "derail_risk_nodes": len(derail),
        "min_radius_before_m": work.min_radius_before,
        "min_radius_after_m": work.min_radius_after,
        "max_shift_m": work.max_shift,
        "grade_before": work.grade_before,
        "grade_after": work.grade_after,
        "grade_clamped_m": work.clamped_m,
        "run_out_m": work.run_out,
    }
    edge_ids = sorted({graph_edge for graph_edge, _ in line.edges})
    findings.extend(_tunnel_findings(route, work, opts))
    if work.min_radius_after < opts.min_radius_m:
        k = int(np.argmin(radius_profile(work.xy, opts.radius_chord_m, opts.dense_m)))
        findings.append(
            make(
                "rail_tight_curve",
                "low",
                (float(work.xy[k][0]), float(work.xy[k][1])),
                [route.id, "curve"],
                f"The train route has a curve of {work.min_radius_after:.0f} m radius after "
                f"smoothing (limit {opts.min_radius_m:.0f} m; smoothing may move the line at "
                f"most {opts.max_shift_m:.0f} m). Trains will look sharp through it.",
                (),
                {"radius_m": round(work.min_radius_after, 1)},
            )
        )
    if derail:
        k = idx[derail[0]]
        findings.append(
            make(
                "rail_derail_risk",
                "low",
                (float(work.xy[k][0]), float(work.xy[k][1])),
                [route.id, "derail"],
                f"{len(derail)} track nodes turn by more than 5.1 degrees; a player driving "
                "a train flat out leaves the rails there.",
                (),
                {"nodes": len(derail)},
            )
        )
    if work.grade_before > opts.max_grade + 1e-6:
        k = int(np.argmax(_grades(work.s, work.z, opts.grade_window_m)))
        findings.append(
            make(
                "rail_grade_clamped",
                "info",
                (float(work.xy[k][0]), float(work.xy[k][1])),
                [route.id, "grade"],
                f"The ground along the train route rises up to {100 * work.grade_before:.1f} % "
                f"over {opts.grade_window_m:.0f} m; the track was evened to at most "
                f"{100 * opts.max_grade:.0f} % over {work.clamped_m:.0f} m of its length, so "
                "it stands above or below the ground there.",
                (),
                {"grade_before": round(work.grade_before, 4), "clamped_m": round(work.clamped_m)},
            )
        )
    if not line.closed:
        for end_no, (run, at) in enumerate(
            ((work.run_out[0], work.enters), (work.run_out[1], work.leaves))
        ):
            if run < opts.min_run_out_m:
                p0 = work.xy[0] if end_no == 0 else work.xy[-1]
                findings.append(
                    make(
                        "rail_turn_in_view",
                        "medium",
                        (float(p0[0]), float(p0[1])),
                        [route.id, f"end{end_no}"],
                        f"The train route runs only {run:.0f} m past the edge of the map at "
                        "this end before trains turn back (they reverse on the spot); a "
                        "camera near the edge can see it. The line ends inside the map or "
                        "the coordinate limit is close.",
                        (
                            Fix(
                                "Take this line off the train route",
                                tuple(
                                    EditSpec("set", RAIL_LAYER, w, {"role": "none"})
                                    for w in sorted({e.split("#")[0] for e in edge_ids})
                                ),
                            ),
                        ),
                        {"run_out_m": round(run), "edge_point": list(at) if at else None},
                    )
                )
    return route, work, stats, findings


# --------------------------------------------------------------------------------------
# Crossings and beds
# --------------------------------------------------------------------------------------

BARRIER_BACK_M = 4.8
"""Stock: a crossing model stands a median 4.8 m from the track centre (2.9 to 12.5)
and 5.4 m from the road centre along the track (2.5 to 7.6), on 48 stock placements."""
BARRIER_SIDE_EXTRA_M = 1.4
"""Added to the road's half width for the distance along the track (stock roads are
about 8 m wide: 4 + 1.4 = 5.4 m)."""
ARM_BEHIND_M = 1.9
ARM_RIGHT_M = 0.5
"""Stock: traincross2 (the arm) stands 1.6 to 2.25 m behind its traincross1 (away from
the road) and 0.4 to 0.66 m to its right, with the same heading."""
LIGHT_BOX_HALF_M = 12.0
MERGE_M = 3.0
SITE_M = 15.0
Z_ABOVE_ROAD: Mapping[str, float] = {"traincross1": 2.58, "traincross2": 1.41}
"""Stock median of model z minus the mean z of the car path link through the crossing."""


def _barriers(
    x: float, y: float, rail_dir: Point, road_width: float, back: float = BARRIER_BACK_M
) -> tuple[BarrierPlacement, ...]:
    """Two pairs on diagonally opposite corners, as in stock. Each model's +y runs along
    the track toward the road (the arm lowers along +y, across the road) and the track
    lies on its right; the stock placements all have the crossing point ahead and to
    the right. With ``f`` along the track and ``r`` its right-hand normal, a pair
    stands at ``C - f * side - r * back``; the other pair is that turned 180 degrees
    about the crossing."""
    out: list[BarrierPlacement] = []
    side = road_width / 2 + BARRIER_SIDE_EXTRA_M
    for sign in (1.0, -1.0):
        fx, fy = sign * rail_dir[0], sign * rail_dir[1]
        rx, ry = fy, -fx
        px = x - fx * side - rx * back
        py = y - fy * side - ry * back
        heading = (math.degrees(math.atan2(fy, fx)) - 90.0) % 360.0
        out.append(
            BarrierPlacement(
                "traincross1",
                round(px, 3),
                round(py, 3),
                Z_ABOVE_ROAD["traincross1"],
                round(heading, 3),
                (
                    round(px - LIGHT_BOX_HALF_M, 3),
                    round(py - LIGHT_BOX_HALF_M, 3),
                    round(px + LIGHT_BOX_HALF_M, 3),
                    round(py + LIGHT_BOX_HALF_M, 3),
                ),
            )
        )
        out.append(
            BarrierPlacement(
                "traincross2",
                round(px - fx * ARM_BEHIND_M + rx * ARM_RIGHT_M, 3),
                round(py - fy * ARM_BEHIND_M + ry * ARM_RIGHT_M, 3),
                Z_ABOVE_ROAD["traincross2"],
                round(heading, 3),
                None,
            )
        )
    return tuple(out)


def _unit(p: Point, q: Point) -> Point:
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def _dir_at(points: Sequence[Point], s: float) -> Point:
    acc = 0.0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        if acc + seg >= s and seg > 0:
            return _unit(a, b)
        acc += seg
    return _unit(points[-2], points[-1])


def _route_station(route_xy: F64, s: F64, x: float, y: float) -> tuple[float, float]:
    d = np.hypot(route_xy[:, 0] - x, route_xy[:, 1] - y)
    k = int(np.argmin(d))
    return float(s[k]), float(d[k])


def find_level_crossings(
    graph: RailGraph,
    roads: RoadGraph,
    route_edges: frozenset[str],
    work: _RouteWork | None,
    lift: float,
    opts: RailOptions,
) -> tuple[list[LevelCrossing], list[tuple[str, str, str]]]:
    lines = [
        UnderLine(
            e.id,
            "rail",
            e.points,
            bridge=e.bridge,
            tunnel=e.tunnel,
            layer=e.layer,
            subtype=e.cls,
            name=e.name,
        )
        for e in graph.edges
        if e.cls != "disused"
    ]
    rail = {e.id: e for e in graph.edges if e.cls != "disused"}
    road = {e.id: e for e in roads.edges}
    hits: list[Any] = []
    separated: list[tuple[str, str, str]] = []
    for c in find_crossings(roads, lines):
        if c.b_is_edge or c.b not in rail:
            continue
        if not _in_box((c.x, c.y), opts.play_half_m):
            continue
        e, r = road[c.a], rail[c.b]
        road_up = e.bridge and not e.tunnel
        road_down = e.tunnel
        rail_up, rail_down = r.bridge, r.tunnel
        if road_up or road_down or rail_up or rail_down or e.layer != r.layer:
            above = (
                "road"
                if road_up or rail_down or (e.layer > r.layer and not (rail_up or road_down))
                else "rail"
            )
            separated.append((e.id, r.id, above))
            continue
        hits.append(c)
    # One site per physical crossing: hits on the same road edge within SITE_M (several
    # tracks side by side), and hits on any edges within MERGE_M (a road junction or a
    # rail vertex right at the crossing).
    parent = list(range(len(hits)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j in itertools.combinations(range(len(hits)), 2):
        d = math.hypot(hits[i].x - hits[j].x, hits[i].y - hits[j].y)
        if d < MERGE_M or (hits[i].a == hits[j].a and d < SITE_M):
            parent[root(j)] = root(i)
    groups: dict[int, list[Any]] = {}
    for i, c in enumerate(hits):
        groups.setdefault(root(i), []).append(c)
    level: list[LevelCrossing] = []
    for members in groups.values():
        members.sort(
            key=lambda c: (road[c.a].mode == "pedestrian", c.b not in route_edges, c.a, c.b)
        )
        c = members[0]
        e, r = road[c.a], rail[c.b]
        x = sum(m.x for m in members) / len(members)
        y = sum(m.y for m in members) / len(members)
        on_route = any(m.b in route_edges for m in members)
        route_s = rail_z = None
        if on_route and work is not None:
            route_s, _ = _route_station(work.xy, work.s, x, y)
            k = int(np.searchsorted(work.s, route_s))
            rail_z = float(work.z[min(k, len(work.z) - 1)]) + lift
        rail_dir = _dir_at(r.points, c.s_b)
        # Spread of the tracks across the crossing, measured across the track.
        nx, ny = -rail_dir[1], rail_dir[0]
        offs = [(m.x - x) * nx + (m.y - y) * ny for m in members]
        spread = max(offs) - min(offs)
        vehicle = [m for m in members if road[m.a].mode != "pedestrian"]
        barriers = (
            _barriers(x, y, rail_dir, road[vehicle[0].a].width_m, BARRIER_BACK_M + spread / 2)
            if vehicle
            else ()
        )
        road_edges = tuple(sorted({m.a for m in members}))
        rail_edges = tuple(sorted({m.b for m in members}))
        ways_ = tuple(sorted({rail[m.b].way for m in members}))
        names = tuple(sorted({n for n in (road[m.a].name for m in members) if n}))
        level.append(
            LevelCrossing(
                id=finding_id("level-crossing", road_edges + ways_),
                road_edge=e.id,
                rail_edge=r.id,
                rail_way=r.way,
                x=x,
                y=y,
                angle_deg=c.angle_deg,
                s_road=c.s_a,
                road_mode=e.mode,
                road_highway=e.highway,
                on_route=on_route,
                route_s=route_s,
                rail_z=rail_z,
                road_name=e.name,
                rail_name=r.name,
                barriers=barriers,
                road_edges=road_edges,
                rail_edges=rail_edges,
                tracks=_count_tracks(offs),
                road_names=names,
            )
        )
    level.sort(key=lambda k: (k.road_edge, k.id))
    separated.sort()
    return level, separated


def _count_tracks(offsets: Sequence[float], merge_m: float = 2.0) -> int:
    """Tracks side by side: crossing offsets across the track closer than ``merge_m``
    are one track (two ways meeting at a vertex)."""
    n = 0
    last = -math.inf
    for o in sorted(offsets):
        if o - last > merge_m:
            n += 1
        last = o
    return max(n, 1)


def _edge_profile(e: RailEdge, ground: HeightFn, opts: RailOptions) -> tuple[Point3, ...]:
    p = _densify(e.points, 5.0)
    z = ground(p[:, 0].copy(), p[:, 1].copy()).astype(np.float64)
    if e.bridge or e.tunnel:
        s = _stations(p)
        t = s / max(s[-1], 1e-9)
        z = z[0] + t * (z[-1] - z[0])
    return tuple(
        (float(x), float(y), float(h) + opts.bed_raise_m) for (x, y), h in zip(p, z, strict=True)
    )


FRAGMENT_MIN_M = 300.0
"""Own choice: a piece of track (its connected rails together) that does not join the
train route and is shorter than this is not drawn: in the map data it is a leftover
(a short active stretch of a line otherwise tagged disused or abandoned, a lone siding)
and in the game a few metres of rails in a field."""
PORTAL_MERGE_M = 3.0
"""Portals closer than this are one."""


def _components(graph: RailGraph) -> list[set[str]]:
    """Edge IDs of each connected piece of the graph (tunnels included), in a fixed
    order."""
    by_vertex: dict[str, list[str]] = {}
    for e in graph.edges:
        by_vertex.setdefault(e.a, []).append(e.id)
        by_vertex.setdefault(e.b, []).append(e.id)
    edges = {e.id: e for e in graph.edges}
    seen: set[str] = set()
    out: list[set[str]] = []
    for e in sorted(graph.edges, key=lambda e: e.id):
        if e.id in seen:
            continue
        comp: set[str] = set()
        stack = [e.id]
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            ce = edges[cur]
            stack.extend(x for x in by_vertex[ce.a] + by_vertex[ce.b] if x not in comp)
        seen |= comp
        out.append(comp)
    return out


def fragments(
    graph: RailGraph, route_edges: frozenset[str], opts: RailOptions = RailOptions()
) -> list[tuple[set[str], float]]:
    """Pieces of track not joined to the train route and shorter than
    ``FRAGMENT_MIN_M`` in all: (edge IDs, length inside the playable box)."""
    out: list[tuple[set[str], float]] = []
    edges = {e.id: e for e in graph.edges}
    old = [e for e in graph.edges if e.cls == "disused"]
    for comp in _components(graph):
        if comp & route_edges or any(edges[i].cls == "disused" for i in comp):
            continue
        ends = [p for i in comp for p in (edges[i].points[0], edges[i].points[-1])]
        if any(_point_polyline_distance(p, o.points) < BREAK_GAP_M for p in ends for o in old):
            # A live stretch inside an old line: drawn with it.
            continue
        length = math.fsum(_length_in_box(edges[i].points, opts.play_half_m) for i in comp)
        total = math.fsum(edges[i].length for i in comp)
        if length <= 0.0 or total >= FRAGMENT_MIN_M:
            continue
        out.append((comp, length))
    return out


def _plan_unit(dx: float, dy: float) -> tuple[float, float]:
    n = math.hypot(dx, dy) or 1.0
    return dx / n, dy / n


def build_beds(
    graph: RailGraph,
    route: TrainRoute | None,
    route_edges: frozenset[str],
    ground: HeightFn,
    opts: RailOptions,
    *,
    skip: frozenset[str] = frozenset(),
    held: frozenset[str] | None = None,
) -> tuple[tuple[BedLine, ...], tuple[RailPortal, ...]]:
    """One bed per graph edge not on the route (mapped line, ground heights) and the
    route's smoothed centre line at ballast top, with the portals where they enter a
    tunnel. A tunnel (mapped, or the route's cut kept as one) gets no bed: the hill stays
    over it (docs/spikes/54-five-map-faults.md). ``skip`` edges get no bed either
    (fragments)."""
    out: list[BedLine] = []
    portals: list[RailPortal] = []
    half = opts.play_half_m
    tunnel_edges = {e.id for e in graph.edges if e.tunnel} if held is None else set(held)
    if route is not None:
        drop = opts.rail_above_bed_m
        c = np.asarray(route.centre, dtype=np.float64)
        mask = (
            np.asarray(route.tunnel, dtype=bool)
            if len(route.tunnel) == len(c)
            else np.zeros(len(c), dtype=bool)
        )
        on_bridge = (
            np.asarray(route.bridge, dtype=bool) & ~mask
            if len(route.bridge) == len(c)
            else np.zeros(len(c), dtype=bool)
        )
        bed_edges = tuple(sorted(route_edges - tunnel_edges))
        # Bridges on the route: a deck from the ground before to the ground after.
        for k, (i, j) in enumerate(_runs(on_bridge)):
            a, b = max(0, i - 1), min(len(c) - 1, j + 1)
            out.append(
                BedLine(
                    id=f"rail-bed:{route.id}~b{k}",
                    edges=bed_edges,
                    points=tuple((float(x), float(y), float(z) - drop) for x, y, z in c[a : b + 1]),
                    width_m=BED_WIDTH_M["main"],
                    cls="main",
                    on_route=True,
                    bridge=True,
                )
            )
        for k, (i, j) in enumerate(_runs(~mask & ~on_bridge)):
            if j - i < 1:
                continue
            out.append(
                BedLine(
                    id=f"rail-bed:{route.id}" if k == 0 else f"rail-bed:{route.id}~{k}",
                    edges=bed_edges,
                    points=tuple((float(x), float(y), float(z) - drop) for x, y, z in c[i : j + 1]),
                    width_m=BED_WIDTH_M["main"],
                    cls="main",
                    on_route=True,
                )
            )
            for end, nxt in ((i, i - 1), (j, j + 1)):
                if not 0 <= nxt < len(c) or not mask[nxt]:
                    continue
                x, y, z = (float(v) for v in c[end])
                if not _in_box((x, y), half):
                    continue
                ux, uy = _plan_unit(float(c[nxt][0]) - x, float(c[nxt][1]) - y)
                portals.append(
                    RailPortal(
                        id=f"portal:{route.id}:{round(x)}:{round(y)}",
                        x=x,
                        y=y,
                        z=z - drop,
                        dx=ux,
                        dy=uy,
                        width_m=BED_WIDTH_M["main"],
                        tunnel=_tunnel_way_near(graph, x, y) or f"cut:{route.id}",
                    )
                )
    by_vertex: dict[str, list[RailEdge]] = {}
    for e in graph.edges:
        by_vertex.setdefault(e.a, []).append(e)
        by_vertex.setdefault(e.b, []).append(e)
    for e in graph.edges:
        if e.id in route_edges or e.id in tunnel_edges or e.id in skip:
            continue
        if e.cls == "disused" and (e.bridge or e.tunnel):
            # An old line's bridges and tunnels are not drawn (no deck, no portal).
            continue
        pts = _edge_profile(e, ground, opts)
        out.append(
            BedLine(
                id=f"rail-bed:{e.id}",
                edges=(e.id,),
                points=pts,
                width_m=BED_WIDTH_M.get(e.cls, 4.0),
                cls=e.cls,
                on_route=False,
                bridge=e.bridge,
            )
        )
        for vid, p3 in ((e.a, pts[0]), (e.b, pts[-1])):
            tun = [t for t in by_vertex.get(vid, []) if t.id in tunnel_edges and t.id != e.id]
            if not tun or e.cls == "disused" or not _in_box((p3[0], p3[1]), half):
                continue
            t = sorted(tun, key=lambda t: t.id)[0]
            q = t.points[1] if t.a == vid else t.points[-2]
            ux, uy = _plan_unit(q[0] - p3[0], q[1] - p3[1])
            portals.append(
                RailPortal(
                    id=f"portal:{e.id}:{vid}",
                    x=float(p3[0]),
                    y=float(p3[1]),
                    z=float(p3[2]),
                    dx=ux,
                    dy=uy,
                    width_m=BED_WIDTH_M.get(e.cls, 4.0),
                    tunnel=t.way,
                )
            )
    merged: list[RailPortal] = []
    # Route portals first (they sit on the drawn route), then by ID.
    for pt in sorted(portals, key=lambda q: (not q.id.startswith("portal:train-route"), q.id)):
        if any(math.hypot(pt.x - m.x, pt.y - m.y) < PORTAL_MERGE_M for m in merged):
            continue
        merged.append(pt)
    return tuple(out), tuple(sorted(merged, key=lambda q: q.id))


def held_tunnels(
    graph: RailGraph, ground: HeightFn, opts: RailOptions = RailOptions()
) -> frozenset[str]:
    """Tunnel edges whose hill is kept over them: somewhere along the edge the ground
    stands at least ``tunnel_cover_m`` over the straight line between the ground at its
    ends (a tunnel run of several edges is taken whole). A mapped tunnel with less cover
    anywhere (a covered way at ground level, a mapping slip) is open track for the bed."""
    tun = [e for e in graph.edges if e.tunnel]
    by_vertex: dict[str, list[RailEdge]] = {}
    for e in tun:
        by_vertex.setdefault(e.a, []).append(e)
        by_vertex.setdefault(e.b, []).append(e)
    seen: set[str] = set()
    out: set[str] = set()
    for e in sorted(tun, key=lambda e: e.id):
        if e.id in seen:
            continue
        run: list[RailEdge] = []
        stack = [e]
        while stack:
            cur = stack.pop()
            if cur.id in seen:
                continue
            seen.add(cur.id)
            run.append(cur)
            stack.extend(by_vertex[cur.a] + by_vertex[cur.b])
        best = -math.inf
        for r in run:
            pts = _densify(r.points, 5.0)
            z = ground(pts[:, 0].copy(), pts[:, 1].copy()).astype(np.float64)
            st = _stations(pts)
            t = st / max(float(st[-1]), 1e-9)
            line = z[0] + t * (z[-1] - z[0])
            best = max(best, float((z - line).max()))
        if best >= opts.tunnel_cover_m + opts.bed_raise_m + opts.rail_above_bed_m:
            out.update(r.id for r in run)
    return frozenset(out)


def _tunnel_way_near(graph: RailGraph, x: float, y: float, within: float = 30.0) -> str | None:
    best: tuple[float, str] | None = None
    for e in graph.edges:
        if not e.tunnel:
            continue
        d = _point_polyline_distance((x, y), e.points)
        if d <= within and (best is None or (d, e.way) < best):
            best = (d, e.way)
    return None if best is None else best[1]


# --------------------------------------------------------------------------------------
# The stage
# --------------------------------------------------------------------------------------


def plan_rail(
    ways: Sequence[RailWay],
    ground: HeightFn,
    *,
    roads: RoadGraph | None = None,
    stations: Sequence[StationPoint] = (),
    deck_heights: Mapping[str, tuple[float, float]] | None = None,
    edits: Mapping[str, Mapping[str, Any]] | None = None,
    options: RailOptions = RailOptions(),
) -> RailPlan:
    """Everything railways need from the map data.

    ``ground(x, y)`` gives the graded ground height for arrays of local x, y (it is
    sampled out to the coordinate limit for run-outs, so it should answer outside the
    core too). ``deck_heights`` maps a bridge way ID to (z at its first node, z at its
    last), else bridges and tunnels run straight between the ground at their ends.
    ``edits`` are override-log props per way (``RAIL_LAYER``)."""
    edits = edits or {}
    deck_heights = deck_heights or {}
    graph = build_rail_graph(ways, edits)
    excluded = {w for w, p in edits.items() if p.get("role") == "none"}
    lines_all = build_lines(graph, options)
    usable = [
        ln
        for ln in lines_all
        if ln.core_length_m > 0 and not ({e.split("#")[0] for e, _ in ln.edges} & excluded)
    ]
    findings: list[Finding] = []
    route = None
    work = None
    route_stats: dict[str, Any] = {}
    route_edges: frozenset[str] = frozenset()
    held = held_tunnels(graph, ground, options)
    if usable:
        route, work, route_stats, fs = _route(
            usable[0], graph, ground, stations, deck_heights, options, held
        )
        findings.extend(fs)
        route_edges = frozenset(e for e, _ in usable[0].edges)
        for ln in usable[1:]:
            if ln.core_length_m < 200.0:
                continue
            findings.append(
                make(
                    "rail_line_without_trains",
                    "info",
                    _middle_in_box(ln.points, options.play_half_m),
                    [ln.id],
                    f"A {ln.cls} line of {ln.core_length_m:.0f} m inside the map is drawn but "
                    "gets no trains: the game runs random trains on one track only.",
                    (
                        Fix(
                            "Run the trains on this line instead",
                            tuple(
                                EditSpec("set", RAIL_LAYER, w, {"role": "main"})
                                for w in sorted({e.split("#")[0] for e, _ in ln.edges})
                            ),
                        ),
                    ),
                    {"length_m": round(ln.core_length_m), "class": ln.cls},
                )
            )
    findings.extend(detect_breaks(graph, options))
    files: dict[str, trk.TrackFile] = {}
    corners = ((4000.0, 4000.0), (-4040.0, 4000.0), (4000.0, -4040.0), (-4040.0, -4040.0))
    for k, name in enumerate(trk.FILE_NAMES):
        if k == 0 and route is not None:
            files[name] = trk.TrackFile(route.nodes)
        else:
            files[name] = trk.placeholder_loop(corners[k])
    for name, tf in files.items():
        problems = trk.check_track(tf, track_id=trk.FILE_NAMES.index(name))
        if problems:
            findings.append(
                make(
                    "rail_track_file_invalid",
                    "high",
                    None,
                    [f"track-file:{name}"],
                    f"The generated {name} breaks a game limit: " + "; ".join(problems[:3]),
                    (),
                    {"problems": list(problems)},
                )
            )
    lift = options.bed_raise_m + options.rail_above_bed_m
    crossings: list[LevelCrossing] = []
    separated: list[tuple[str, str, str]] = []
    if roads is not None:
        crossings, separated = find_level_crossings(graph, roads, route_edges, work, lift, options)
    frags = fragments(graph, route_edges, options)
    skip = frozenset(i for comp, _ in frags for i in comp)
    by_id = {e.id: e for e in graph.edges}
    for comp, length in frags:
        frag_ways = sorted({by_id[i].way for i in comp})
        e0 = by_id[min(comp)]
        findings.append(
            make(
                "rail_fragment_not_drawn",
                "low",
                _middle_in_box(e0.points, options.play_half_m),
                frag_ways,
                f"A piece of track of {length:.0f} m that joins no train route (under "
                f"{FRAGMENT_MIN_M:.0f} m in all) is not drawn: in the map data the rest of "
                "the line is probably disused or abandoned, or a junction is missing.",
                (
                    Fix(
                        "Run the trains on this line instead",
                        tuple(EditSpec("set", RAIL_LAYER, w, {"role": "main"}) for w in frag_ways),
                    ),
                ),
                {"length_m": round(length)},
            )
        )
    beds, portals = build_beds(graph, route, route_edges, ground, options, skip=skip, held=held)
    stats: dict[str, Any] = {
        "ways": len(ways),
        "edges": len(graph.edges),
        "edges_by_class": _count(e.cls for e in graph.edges),
        "ways_by_class": _count(classify(w) for w in ways),
        "length_by_class_m": _sum_by((e.cls, e.length) for e in graph.edges),
        "core_length_by_class_m": _sum_by(
            (e.cls, _length_in_box(e.points, options.play_half_m)) for e in graph.edges
        ),
        "through_lines": len([ln for ln in lines_all if ln.core_length_m > 0]),
        "level_crossings": len(crossings),
        "level_crossings_on_route": sum(1 for c in crossings if c.on_route),
        "level_crossings_vehicle": sum(1 for c in crossings if c.road_mode != "pedestrian"),
        "level_crossings_vehicle_on_route": sum(
            1 for c in crossings if c.road_mode != "pedestrian" and c.on_route
        ),
        "separated_crossings": len(separated),
        "bridges": sorted({e.way for e in graph.edges if e.bridge}),
        "tunnels": sorted({e.way for e in graph.edges if e.tunnel}),
        "tunnels_held": sorted({e.way for e in graph.edges if e.id in held}),
        "portals": len(portals),
        "disused_beds": sum(1 for b in beds if b.cls == "disused"),
        "disused_length_m": round(
            math.fsum(
                _length_in_box(e.points, options.play_half_m)
                for e in graph.edges
                if e.cls == "disused" and not (e.bridge or e.tunnel)
            )
        ),
        "fragments_not_drawn": len(frags),
        **route_stats,
    }
    return RailPlan(
        graph=graph,
        lines=lines_all,
        route=route,
        track_files=files,
        crossings=tuple(crossings),
        separated=tuple(separated),
        beds=beds,
        findings=tuple(findings),
        stats=stats,
        portals=portals,
    )


BREAK_GAP_M = 10.0


def detect_breaks(graph: RailGraph, options: RailOptions = RailOptions()) -> list[Finding]:
    """Places where a running line cannot be made continuous: an end of a main, branch
    or untagged line inside the playable box. If another running line passes within
    ``BREAK_GAP_M`` without sharing a node, the data probably lacks a junction (medium);
    otherwise it is a dead end (low: buffer stops are real, but a train route cannot
    use it)."""
    through = [e for e in graph.edges if e.cls in THROUGH_CLASSES]
    degree: dict[str, int] = {}
    for e in graph.edges:
        if e.cls == "inactive":
            continue
        degree[e.a] = degree.get(e.a, 0) + 1
        degree[e.b] = degree.get(e.b, 0) + 1
    out: list[Finding] = []
    for e in through:
        for vid, p in ((e.a, e.points[0]), (e.b, e.points[-1])):
            if degree.get(vid, 0) != 1 or not _in_box(p, options.play_half_m):
                continue
            near: tuple[float, str] | None = None
            for o in through:
                if o.id == e.id or vid in (o.a, o.b):
                    continue
                d = _point_polyline_distance(p, o.points)
                if d < BREAK_GAP_M and (near is None or (d, o.id) < near):
                    near = (d, o.id)
            if near is not None:
                out.append(
                    make(
                        "rail_line_gap",
                        "medium",
                        p,
                        [e.way, near[1].split("#")[0]],
                        f"A running line ({e.cls}) ends {near[0]:.1f} m from another one "
                        "without a shared point; the map data probably lacks the junction, "
                        "so the two cannot be joined into one train route.",
                        (),
                        {"gap_m": round(near[0], 2)},
                    )
                )
            else:
                out.append(
                    make(
                        "rail_line_dead_end",
                        "low",
                        p,
                        [e.way, f"end:{vid}"],
                        f"A running line ({e.cls}) ends inside the map. Trains cannot run "
                        "through here; if it is the train route they turn back in view.",
                        (),
                        {},
                    )
                )
    return out


def _point_polyline_distance(p: Point, pts: Sequence[Point]) -> float:
    best = math.inf
    for a, b in itertools.pairwise(pts):
        dx, dy = b[0] - a[0], b[1] - a[1]
        den = dx * dx + dy * dy
        t = 0.0 if den == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / den))
        best = min(best, math.hypot(a[0] + t * dx - p[0], a[1] + t * dy - p[1]))
    return best


def _middle_in_box(points: Sequence[Point], half: float) -> Point:
    inside = [p for p in points if _in_box(p, half)]
    pts = inside or list(points)
    return pts[len(pts) // 2]


def _count(values: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in values:
        out[v] = out.get(v, 0) + 1
    return dict(sorted(out.items()))


def _sum_by(pairs: Iterable[tuple[str, float]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for k, v in pairs:
        out[k] = out.get(k, 0.0) + v
    return {k: round(v, 1) for k, v in sorted(out.items())}
