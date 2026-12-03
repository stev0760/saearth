"""Path compiler: a game-neutral road and footpath graph to the 64 ``nodes*.dat`` files.

San Andreas ships no path compiler; traffic and pedestrians follow precompiled tables,
one file per 750 m cell (``saearth.model.coords``). This module builds those tables
from a plain graph in local metres:

- edges are resampled into path nodes (Douglas-Peucker plus a maximum spacing);
- nodes are split by cell, numbered (vehicle nodes first, then ped nodes) and linked,
  with cross-cell links naming the other cell's area and node id;
- one navi node per vehicle link carries direction, lane counts, width and traffic
  lights; it is owned by the lower (area, node) end and stored in the cell of its
  midpoint;
- link lengths, flood-fill ids (connected components) and node flags are derived;
- per-file limits are checked; offending cells are thinned or the compile refuses.

The rules come from measuring all 64 stock files; see
docs/research/path-nodes-format.md. Output is deterministic: every collection is
sorted or built in input order, and no floating point result depends on hash order.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum, IntEnum
from pathlib import Path

from saearth.generate import _pathformat as fmt
from saearth.generate import signals
from saearth.generate._pathformat import AreaFile, NaviRecord, NodeRecord
from saearth.model.coords import (
    PATH_CELL_COUNT,
    clamp_to_core,
    in_core_box,
    path_cell_index,
)

Point3 = tuple[float, float, float]

# Largest per-file counts in the 64 stock files (soft ceilings, reported not enforced).
STOCK_PEAK_NODES = 2889
STOCK_PEAK_NAVI = 985
STOCK_PEAK_LINKS = 6328
MAX_LINK_SPACING = 250.0  # link lengths are one byte of whole metres
MAX_THIN_FACTOR = 64.0


class TrafficLevel(IntEnum):
    """Node flags bits 4-5. Stock: 72% FULL, 3% HIGH, 19% MEDIUM, 6% LOW."""

    FULL = 0
    HIGH = 1
    MEDIUM = 2
    LOW = 3


class RoadClass(Enum):
    """Coarse road class; picks default traffic level, highway bit and spacing."""

    HIGHWAY = "highway"
    MAJOR = "major"
    MINOR = "minor"
    LOCAL = "local"
    SERVICE = "service"
    TRACK = "track"


_CLASS_TRAFFIC = {
    RoadClass.HIGHWAY: TrafficLevel.FULL,
    RoadClass.MAJOR: TrafficLevel.FULL,
    RoadClass.MINOR: TrafficLevel.FULL,
    RoadClass.LOCAL: TrafficLevel.FULL,
    RoadClass.SERVICE: TrafficLevel.MEDIUM,
    RoadClass.TRACK: TrafficLevel.LOW,
}


class Crossing(Enum):
    """Intersection flag of a ped link: crosses a road, optionally at a ped light."""

    NONE = 0
    ROAD = fmt.JUNCTION_ROAD_CROSS
    SIGNALISED = fmt.JUNCTION_ROAD_CROSS | fmt.JUNCTION_PED_LIGHT


@dataclass(frozen=True)
class GraphNode:
    """A graph vertex in local metres (x east, y north, z up).

    ``traffic_signals`` puts lights on every vehicle link that carries traffic into
    this node (unless the edge says otherwise with ``light_a``/``light_b``); ``parking``
    marks a vehicle dead end as a parking spot (stock sets it on dead ends only).
    ``raw_flags`` and ``raw_width`` replace the derived flags word (without the link
    count) and width byte; the decompiler uses them to reproduce stock nodes exactly.
    """

    x: float
    y: float
    z: float
    traffic_signals: bool = False
    parking: bool = False
    raw_flags: int | None = None
    raw_width: int | None = None


@dataclass(frozen=True)
class VehicleEdge:
    """A road between graph nodes ``a`` and ``b``.

    ``points`` are the interior polyline vertices from a to b. ``lanes_forward``
    counts lanes travelling a to b, ``lanes_backward`` b to a; 0 in one of them makes
    the road one way. ``width`` is the paved width (used only to detect ped
    crossings); ``median`` is written to the path width fields (stock: 0 on 94% of
    vehicle nodes). ``bridge`` has no bit in the file and is input-only.
    ``light_a``/``light_b`` put a traffic light on the edge's link entering a or b
    (None: from the graph node's ``traffic_signals``). ``phase_a``/``phase_b`` name
    the light's phase (``signals.PHASE_NORTH_SOUTH`` or ``PHASE_WEST_EAST``); None
    lets the compiler assign phases per junction (``signals.assign_phases`` on the
    final links' directions). A light model's phase is fixed by its heading, so a
    caller that places light models should pass the phase it gave them.
    """

    a: int
    b: int
    points: tuple[Point3, ...] = ()
    lanes_forward: int = 1
    lanes_backward: int = 1
    width: float = 7.0
    median: float = 0.0
    road_class: RoadClass = RoadClass.LOCAL
    traffic_level: int | None = None
    highway: bool | None = None
    spawn_probability: int = 15
    bridge: bool = False
    boats: bool = False
    roadblocks: bool = False
    raw_flags: int | None = None
    light_a: bool | None = None
    light_b: bool | None = None
    phase_a: int | None = None
    phase_b: int | None = None


@dataclass(frozen=True)
class PedEdge:
    """A footpath between graph nodes ``a`` and ``b``. ``crossing`` None = detect."""

    a: int
    b: int
    points: tuple[Point3, ...] = ()
    width: float = 2.0
    traffic_level: int = TrafficLevel.FULL
    spawn_probability: int = 15
    crossing: Crossing | None = None
    raw_flags: int | None = None


@dataclass(frozen=True)
class RoadGraph:
    nodes: Mapping[int, GraphNode] = field(default_factory=dict)
    edges: Sequence[VehicleEdge] = ()


@dataclass(frozen=True)
class PedGraph:
    nodes: Mapping[int, GraphNode] = field(default_factory=dict)
    edges: Sequence[PedEdge] = ()


@dataclass(frozen=True)
class PathGraph:
    vehicle: RoadGraph = field(default_factory=RoadGraph)
    ped: PedGraph = field(default_factory=PedGraph)


@dataclass(frozen=True)
class CompileOptions:
    """Spacing in metres. Defaults sit near the stock 90th to 99th percentile link
    lengths (vehicle 26.6 / 59.7 m, ped 16.6 / 28.1 m) to save navi nodes."""

    resample: bool = True
    vehicle_spacing: float = 40.0
    highway_spacing: float = 60.0
    ped_spacing: float = 25.0
    vehicle_tolerance: float = 1.0
    ped_tolerance: float = 0.5
    min_spacing: float = 1.0
    max_lanes_per_direction: int = 2  # stock never exceeds 2
    max_lanes_two_way: int = 1  # stock two-way links are 1 + 1 (two links are 2 + 1)
    crossing_z_tolerance: float = 2.5
    thin: bool = True
    thin_step: float = 1.5
    prune_components: bool = True
    signal_link: float = 16.0
    """With resampling: length of the last link into a lit end. Cars stop for a light
    in the 12 m before its navi node, the link midpoint (gta-reversed,
    ``CTrafficLights::ShouldCarStopForLight``); stock lit links have a median length
    of 16.8 m and their navi nodes a median of 8 m from the junction."""


@dataclass(frozen=True)
class LimitProblem:
    cell: int
    limit: str
    value: int
    maximum: int

    def __str__(self) -> str:
        where = f"nodes{self.cell}.dat" if self.cell >= 0 else "all files"
        return f"{where}: {self.limit} is {self.value}, the maximum is {self.maximum}"


class PathLimitError(ValueError):
    """The graph cannot be written without exceeding a file limit. ``why``: a plain
    sentence put before the files' details."""

    def __init__(self, problems: Sequence[LimitProblem], why: str = ""):
        self.problems = list(problems)
        details = "; ".join(str(p) for p in self.problems)
        super().__init__(f"{why}. {details}" if why else details)


@dataclass(frozen=True)
class CellStats:
    cell: int
    vehicle_nodes: int
    ped_nodes: int
    navi: int
    links: int


@dataclass
class CompileReport:
    cells: list[CellStats] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    thinned_edges: int = 0
    clamped_lanes: int = 0


@dataclass
class CompiledPaths:
    areas: list[AreaFile]
    report: CompileReport

    def file_bytes(self) -> dict[str, bytes]:
        """``nodes<N>.dat`` name to file contents, for all 64 cells."""
        return {f"nodes{a.area}.dat": fmt.write_area(a) for a in self.areas}


HALF_LANE_M = 2.7
"""Half a lane of the game's traffic, measured in game (docs/spikes/82): on a two-way
link with one lane each way cars drive a median 2.64 m right of the path line; on a
one-way link with one lane they drive on it (-0.10 m); a two-lane one-way link spreads
its cars about 2.7 m either side."""
LEFT_END_M = 10.0
"""How far from a dead end a left-hand chain reaches its lane (``left_hand_traffic``);
there the two directions meet at the node, so cars turn round."""
JUNCTION_BACK_M = 4.0
"""How far from a junction's node each approach's own entry and exit nodes stand
(``left_hand_traffic``); a straight crossing is a link twice as long."""


def _unit(dx: float, dy: float) -> tuple[float, float]:
    length = math.hypot(dx, dy)
    return (dx / length, dy / length) if length > 1e-9 else (1.0, 0.0)


def _length(pts: Sequence[Point3]) -> float:
    return sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in itertools.pairwise(pts))


def _offset_chain(
    pts: Sequence[Point3], left_m: float, start: float | None, end: float | None
) -> tuple[Point3, ...]:
    """The interior points of a chain that follows the polyline ``pts`` ``left_m`` to
    the left of its direction. ``start``/``end``: how far along the polyline from that
    end the chain's own end node stands (already in its lane); None: the end is the
    shared node itself and the chain reaches its lane ``LEFT_END_M`` from it."""
    p: list[Point3] = [(float(q[0]), float(q[1]), float(q[2])) for q in pts]
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in itertools.pairwise(p)]
    total = sum(seg)
    ramp = min(LEFT_END_M, total / 3.0)
    lo = ramp if start is None else start
    hi = total - (ramp if end is None else end)

    def at(s: float) -> tuple[Point3, tuple[float, float]]:
        run = 0.0
        for (a, b), length in zip(itertools.pairwise(p), seg, strict=True):
            if run + length >= s and length > 0:
                t = (s - run) / length
                d = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
                q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)
                return q, d
            run += length
        a, b = p[-2], p[-1]
        return b, _unit(b[0] - a[0], b[1] - a[1])

    stations: list[float] = [lo] if start is None else []
    run = 0.0
    for length in seg[:-1]:
        run += length
        if lo < run < hi:
            stations.append(run)
    if end is None:
        stations.append(hi)
    out: list[Point3] = []
    for s in stations:
        q, d = at(s)
        # The left of travel (x east, y north): (-dy, dx).
        out.append((q[0] - d[1] * left_m, q[1] + d[0] * left_m, q[2]))
    return tuple(out)


_MERGE_SAME = (
    "lanes_forward",
    "lanes_backward",
    "median",
    "road_class",
    "traffic_level",
    "highway",
    "spawn_probability",
    "bridge",
    "boats",
    "roadblocks",
    "raw_flags",
)
"""What two edges must share to be joined into one at a pass-through node."""


def _reverse_edge(e: VehicleEdge) -> VehicleEdge:
    return replace(
        e,
        a=e.b,
        b=e.a,
        points=tuple(reversed(e.points)),
        lanes_forward=e.lanes_backward,
        lanes_backward=e.lanes_forward,
        light_a=e.light_b,
        light_b=e.light_a,
        phase_a=e.phase_b,
        phase_b=e.phase_a,
    )


def merge_pass_through(graph: PathGraph) -> tuple[PathGraph, int]:
    """Join the two vehicle edges at every plain pass-through node into one edge (task
    BL-9, docs/spikes/82). Mapped streets end and begin wherever a tag changes, and the
    compiler keeps every graph node as a path node, so a street of many short pieces
    costs a link (a navi node) per piece. A node is plain when exactly two different
    edges meet there, it has no light, parking or raw flags, neither edge has a light
    into it, and the two agree on lanes, class, traffic, bridge and the other flags
    (``_MERGE_SAME``); the wider of their widths is kept. The node stays in the graph,
    unused (the compiler leaves it out). Returns the graph and the number of nodes
    joined through."""
    nodes = graph.vehicle.nodes
    edges: dict[int, VehicleEdge] = dict(enumerate(graph.vehicle.edges))
    touching: dict[int, set[int]] = {}
    for i, e in edges.items():
        touching.setdefault(e.a, set()).add(i)
        touching.setdefault(e.b, set()).add(i)
    merged = 0
    for n in sorted(touching):
        here = touching[n]
        if len(here) != 2:
            continue
        i, k = sorted(here)
        first, second = edges[i], edges[k]
        g = nodes[n]
        if (
            first.a == first.b
            or second.a == second.b
            or g.traffic_signals
            or g.parking
            or g.raw_flags is not None
            or g.raw_width is not None
        ):
            continue
        if first.b != n:
            first = _reverse_edge(first)
        if second.a != n:
            second = _reverse_edge(second)
        if first.a == second.b or first.light_b or second.light_a:
            continue  # a ring of two edges, or a light into the node
        if any(getattr(first, f) != getattr(second, f) for f in _MERGE_SAME):
            continue
        edges[i] = replace(
            first,
            b=second.b,
            points=(*first.points, (g.x, g.y, g.z), *second.points),
            width=max(first.width, second.width),
            light_b=second.light_b,
            phase_b=second.phase_b,
        )
        del edges[k]
        touching[second.b].discard(k)
        touching[second.b].add(i)
        del touching[n]
        merged += 1
    vehicle = RoadGraph(nodes, tuple(edges[i] for i in sorted(edges)))
    return replace(graph, vehicle=vehicle), merged


def _lit_into(e: VehicleEdge, n: int, nodes: Mapping[int, GraphNode]) -> bool:
    """Whether edge ``e`` has a light on its traffic into node ``n``."""
    light = e.light_a if e.a == n else e.light_b
    return nodes[n].traffic_signals if light is None else light


def left_hand_traffic(
    graph: PathGraph, *, merge: bool = True, shared_unlit: int = 0
) -> tuple[PathGraph, int]:
    """Traffic on the left (task BL-9, docs/spikes/82). The game always keeps a two-way
    link's own lanes right of its line, but drives a one-lane one-way link on its line.
    So every two-way road becomes two one-way chains, each ``HALF_LANE_M`` to the left
    of its own direction (lanes clamped as the compiler clamps a two-way link):

    - where exactly two such roads meet end to end, each direction passes through a
      node of its own in its lane;
    - at a junction each such road gets its own entry and exit nodes
      ``JUNCTION_BACK_M`` out along it, and unlit turn links join every entry to every
      other road's exit, so opposing traffic crosses the junction in its own lane; the
      junction's node stays for the roads that are not split (one-way roads), joined
      to the entries and exits as their directions need;
    - at a dead end both directions meet at the node, so cars turn round.

    Lights and their phases go with the direction they control. One-way roads (dual
    carriageways among them, already mapped on their own side) stay as they are.

    ``merge`` first joins edges through plain pass-through nodes
    (``merge_pass_through``): a split road costs two links per piece, so a dense town
    of short pieces runs out of navi nodes (Cork). ``shared_unlit``: unlit junctions of
    at most this many split roads keep one shared node, which both directions ramp
    into as at a dead end, instead of entries, exits and turn links (0: none).
    Returns the graph and the number of roads split."""
    if merge:
        graph, _ = merge_pass_through(graph)
    nodes: dict[int, GraphNode] = dict(graph.vehicle.nodes)
    lanes_cap = CompileOptions().max_lanes_two_way
    edges = list(graph.vehicle.edges)

    def polyline(e: VehicleEdge) -> list[Point3]:
        a, b = nodes[e.a], nodes[e.b]
        return [(a.x, a.y, a.z), *e.points, (b.x, b.y, b.z)]

    split_ids = {
        i
        for i, e in enumerate(edges)
        if e.lanes_forward > 0
        and e.lanes_backward > 0
        and e.a != e.b
        and _length(polyline(e)) >= 3.0
    }
    touching: dict[int, list[int]] = {}
    for i, e in enumerate(edges):
        touching.setdefault(e.a, []).append(i)
        touching.setdefault(e.b, []).append(i)

    def leaving(i: int, n: int) -> tuple[float, float]:
        """Unit direction away from node ``n`` along edge ``i``."""
        pts = polyline(edges[i])
        if edges[i].a == n:
            return _unit(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
        return _unit(pts[-2][0] - pts[-1][0], pts[-2][1] - pts[-1][1])

    next_id = max(nodes, default=0) + 1

    def add_node(n: int, dx: float, dy: float, lit: bool) -> int:
        nonlocal next_id
        g = nodes[n]
        nodes[next_id] = replace(
            g, x=g.x + dx, y=g.y + dy, traffic_signals=lit and g.traffic_signals
        )
        next_id += 1
        return next_id - 1

    # Per (node, edge, arriving): (own node, its distance along the edge from the node).
    own: dict[tuple[int, int, bool], tuple[int, float]] = {}
    links: list[VehicleEdge] = []
    for n in sorted(touching):
        here = touching[n]
        mine = [i for i in here if i in split_ids]
        if not mine or len(here) == 1:
            continue  # nothing split here, or a dead end (both directions meet at n)
        w = HALF_LANE_M
        if len(here) == 2 and len(mine) == 2 and here[0] != here[1]:
            # Two split roads end to end: one node per direction, in its lane.
            for e_in, e_out in ((here[0], here[1]), (here[1], here[0])):
                din, dout = leaving(e_in, n), leaving(e_out, n)
                # The mean of left(-din) = (din_y, -din_x) and left(dout) = (-dout_y, dout_x).
                lx, ly = (din[1] - dout[1]) / 2.0, (-din[0] + dout[0]) / 2.0
                node = add_node(n, lx * w, ly * w, lit=True)
                own[(n, e_in, True)] = (node, 0.0)
                own[(n, e_out, False)] = (node, 0.0)
            continue
        if len(mine) <= shared_unlit and not any(_lit_into(edges[i], n, nodes) for i in here):
            continue  # an unlit junction kept shared: both directions ramp into n
        # A junction: an entry and an exit node per split road, joined by turn links.
        for i in mine:
            d = leaving(i, n)
            back = min(JUNCTION_BACK_M, _length(polyline(edges[i])) / 4.0)
            bx, by = d[0] * back, d[1] * back
            entry = add_node(n, bx + d[1] * w, by - d[0] * w, lit=True)  # left of -d
            exit_ = add_node(n, bx - d[1] * w, by + d[0] * w, lit=False)  # left of d
            own[(n, i, True)] = (entry, back)
            own[(n, i, False)] = (exit_, back)
        others = [k for k in here if k not in split_ids]
        into_n = any(
            (edges[k].b == n and edges[k].lanes_forward > 0)
            or (edges[k].a == n and edges[k].lanes_backward > 0)
            for k in others
        )
        out_of_n = any(
            (edges[k].a == n and edges[k].lanes_forward > 0)
            or (edges[k].b == n and edges[k].lanes_backward > 0)
            for k in others
        )

        def turn(src: int, a: int, b: int) -> VehicleEdge:
            return replace(
                edges[src],
                a=a,
                b=b,
                points=(),
                lanes_forward=1,
                lanes_backward=0,
                median=0.0,
                spawn_probability=0,
                bridge=False,
                boats=False,
                roadblocks=False,
                raw_flags=None,
                light_a=False,
                light_b=False,
                phase_a=None,
                phase_b=None,
            )

        for i in mine:
            for k in mine:
                if k != i:
                    links.append(turn(i, own[(n, i, True)][0], own[(n, k, False)][0]))
            if out_of_n:
                links.append(turn(i, own[(n, i, True)][0], n))
            if into_n:
                links.append(turn(i, n, own[(n, i, False)][0]))

    out_edges: list[VehicleEdge] = []
    for i, e in enumerate(edges):
        if i not in split_ids:
            out_edges.append(e)
            continue
        pts = polyline(e)
        for a, b, lanes, chain_pts, light, phase in (
            (e.a, e.b, e.lanes_forward, pts, e.light_b, e.phase_b),
            (e.b, e.a, e.lanes_backward, pts[::-1], e.light_a, e.phase_a),
        ):
            lanes = min(lanes, lanes_cap)
            start, end = own.get((a, i, False)), own.get((b, i, True))
            out_edges.append(
                replace(
                    e,
                    a=a if start is None else start[0],
                    b=b if end is None else end[0],
                    points=_offset_chain(
                        chain_pts,
                        HALF_LANE_M * lanes,
                        None if start is None else start[1],
                        None if end is None else end[1],
                    ),
                    lanes_forward=lanes,
                    lanes_backward=0,
                    light_a=False,
                    light_b=light,
                    phase_a=None,
                    phase_b=phase,
                )
            )
    out_edges.extend(links)
    return replace(graph, vehicle=RoadGraph(nodes, tuple(out_edges))), len(split_ids)


def write_path_files(compiled: CompiledPaths, folder: Path) -> list[Path]:
    """Write the 64 files into ``folder`` (which must exist) and return their paths."""
    out = []
    for name, data in sorted(compiled.file_bytes().items()):
        path = folder / name
        path.write_bytes(data)
        out.append(path)
    return out


def compile_paths(graph: PathGraph, options: CompileOptions | None = None) -> CompiledPaths:
    """Compile a graph into the tables of all 64 path files.

    Raises ``PathLimitError`` when a cell still exceeds a hard limit after thinning
    (or at once when ``options.thin`` is off), and ``ValueError`` on bad input.
    """
    opts = options or CompileOptions()
    graph, snapped = _snap_to_box(graph)
    _validate(graph)
    factors: dict[tuple[int, int], float] = {}
    while True:
        report = CompileReport()
        build = _Builder(graph, opts, factors, report)
        areas, problems = build.run()
        if not problems:
            report.thinned_edges = len(factors)
            if snapped:
                report.notes.append(
                    f"{snapped} path points up to {BOX_SNAP_M:g} m past the box edge moved onto it"
                )
            return CompiledPaths(areas, report)
        thinnable = [p for p in problems if p.limit in _THINNABLE and p.cell >= 0]
        if not (opts.thin and opts.resample) or len(thinnable) != len(problems):
            raise PathLimitError(problems)
        grew = False
        for p in thinnable:
            for key in build.edges_in_cell(p.cell, vehicle_only=p.limit == "navi nodes"):
                f = factors.get(key, 1.0)
                if f < MAX_THIN_FACTOR:
                    factors[key] = f * opts.thin_step
                    grew = True
        if not grew:
            raise PathLimitError(problems)


_THINNABLE = {"navi nodes", "nodes", "links"}


# --- input checks --------------------------------------------------------------

BOX_SNAP_M = 5.0
"""Graph nodes and edge points at most this far past the core box edge are moved onto
the edge (a clipped road's end can land a little outside after resampling); a node
must exist for its links, so it is clamped rather than dropped. Farther out is bad
input and still raises."""


def _snap(x: float, y: float) -> tuple[float, float] | None:
    """The clamped point for one just past the edge, else None (inside, or too far)."""
    if in_core_box(x, y):
        return None
    cx, cy = clamp_to_core(x, y)
    if math.hypot(x - cx, y - cy) > BOX_SNAP_M:
        return None
    return cx, cy


def _snap_to_box(graph: PathGraph) -> tuple[PathGraph, int]:
    """``graph`` with points just past the box edge clamped onto it (see
    ``BOX_SNAP_M``), and how many were moved. The same graph object when none was."""
    moved = 0

    def nodes_of(nodes: Mapping[int, GraphNode]) -> dict[int, GraphNode]:
        nonlocal moved
        out: dict[int, GraphNode] = {}
        for nid, n in nodes.items():
            to = _snap(n.x, n.y)
            if to is not None:
                moved += 1
                n = replace(n, x=to[0], y=to[1])
            out[nid] = n
        return out

    def points_of(points: tuple[Point3, ...]) -> tuple[Point3, ...]:
        nonlocal moved
        out: list[Point3] = []
        for p in points:
            to = _snap(p[0], p[1])
            if to is not None:
                moved += 1
                p = (to[0], to[1], p[2])
            out.append(p)
        return tuple(out)

    vnodes = nodes_of(graph.vehicle.nodes)
    pnodes = nodes_of(graph.ped.nodes)
    vedges = [replace(e, points=points_of(e.points)) for e in graph.vehicle.edges]
    pedges = [replace(e, points=points_of(e.points)) for e in graph.ped.edges]
    if not moved:
        return graph, 0
    return (
        PathGraph(RoadGraph(vnodes, vedges), PedGraph(pnodes, pedges)),
        moved,
    )


def _validate(graph: PathGraph) -> None:
    for kind, nodes in (("vehicle", graph.vehicle.nodes), ("ped", graph.ped.nodes)):
        for nid, n in nodes.items():
            if not in_core_box(n.x, n.y):
                raise ValueError(f"{kind} node {nid} at ({n.x}, {n.y}) is outside the core box")
    both: tuple[tuple[str, Sequence[VehicleEdge | PedEdge], Mapping[int, GraphNode]], ...] = (
        ("vehicle", graph.vehicle.edges, graph.vehicle.nodes),
        ("ped", graph.ped.edges, graph.ped.nodes),
    )
    for kind, edges, nodes in both:
        for i, e in enumerate(edges):
            if e.a not in nodes or e.b not in nodes:
                raise ValueError(f"{kind} edge {i} names a node that does not exist")
            for p in e.points:
                if not in_core_box(p[0], p[1]):
                    raise ValueError(f"{kind} edge {i} has a point outside the core box")
            if not 0 <= e.spawn_probability <= 15:
                raise ValueError(f"{kind} edge {i}: spawn probability must be 0..15")
    for i, ve in enumerate(graph.vehicle.edges):
        if ve.lanes_forward < 0 or ve.lanes_backward < 0:
            raise ValueError(f"vehicle edge {i}: negative lane count")
        if ve.traffic_level is not None and not 0 <= ve.traffic_level <= 3:
            raise ValueError(f"vehicle edge {i}: traffic level must be 0..3")
    for i, pe in enumerate(graph.ped.edges):
        if not 0 <= pe.traffic_level <= 3:
            raise ValueError(f"ped edge {i}: traffic level must be 0..3")


# --- geometry -----------------------------------------------------------------


def _quantise(v: float) -> int:
    return math.floor(v * fmt.POSITION_SCALE + 0.5)


def _dist(p: Point3, q: Point3) -> float:
    return math.dist(p, q)


def _seg_dist(p: Point3, a: Point3, b: Point3) -> float:
    ab = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
    ap = (p[0] - a[0], p[1] - a[1], p[2] - a[2])
    den = ab[0] ** 2 + ab[1] ** 2 + ab[2] ** 2
    t = (
        0.0
        if den == 0
        else max(0.0, min(1.0, sum(x * y for x, y in zip(ap, ab, strict=True)) / den))
    )
    return _dist(p, (a[0] + t * ab[0], a[1] + t * ab[1], a[2] + t * ab[2]))


def _douglas_peucker(pts: Sequence[Point3], tol: float) -> list[int]:
    keep = {0, len(pts) - 1}
    stack = [(0, len(pts) - 1)]
    while stack:
        lo, hi = stack.pop()
        best, far = -1.0, -1
        for i in range(lo + 1, hi):
            d = _seg_dist(pts[i], pts[lo], pts[hi])
            if d > best:
                best, far = d, i
        if far >= 0 and best > tol:
            keep.add(far)
            stack.append((lo, far))
            stack.append((far, hi))
    return sorted(keep)


def resample_polyline(
    pts: Sequence[Point3], spacing: float, tolerance: float | None, min_spacing: float
) -> list[Point3]:
    """Path node positions along a polyline, endpoints included.

    With a tolerance, vertices are thinned by Douglas-Peucker and vertices closer than
    ``min_spacing`` to a kept neighbour are dropped; without one every vertex is kept.
    Segments longer than ``spacing`` are then split evenly.
    """
    if tolerance is None:
        kept = list(pts)
    else:
        idx = _douglas_peucker(pts, tolerance)
        kept = [pts[0]]
        for i in idx[1:-1]:
            if _dist(pts[i], kept[-1]) >= min_spacing and _dist(pts[i], pts[-1]) >= min_spacing:
                kept.append(pts[i])
        kept.append(pts[-1])
    out = [kept[0]]
    for p, q in itertools.pairwise(kept):
        n = max(1, math.ceil(_dist(p, q) / spacing - 1e-9))
        for k in range(1, n):
            t = k / n
            out.append(
                (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), p[2] + t * (q[2] - p[2]))
            )
        out.append(q)
    return out


def _stop_node(pts: list[Point3], link: float, min_spacing: float) -> list[Point3]:
    """``pts`` with the points in the last ``link`` metres (path length) replaced by
    one point at that distance from the end, so the final link is about ``link`` long
    (an existing point within ``min_spacing`` of that spot is used instead). Unchanged
    when the polyline is too short for a stop node."""
    run = 0.0
    for k in range(len(pts) - 1, 0, -1):
        p, q = pts[k - 1], pts[k]
        seg = _dist(p, q)
        if run + seg >= link:
            if run + seg - link < min_spacing:
                return [*pts[:k], pts[-1]]
            t = (link - run) / seg
            stop = (q[0] + t * (p[0] - q[0]), q[1] + t * (p[1] - q[1]), q[2] + t * (p[2] - q[2]))
            return [*pts[:k], stop, pts[-1]]
        run += seg
    return list(pts)


def _cross2(o: tuple[int, int], a: tuple[int, int], b: tuple[int, int]) -> int:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _segments_cross(
    p: tuple[int, int], q: tuple[int, int], r: tuple[int, int], s: tuple[int, int]
) -> float | None:
    """Parameter t along p-q where it properly crosses r-s, or None."""
    d1, d2 = _cross2(r, s, p), _cross2(r, s, q)
    d3, d4 = _cross2(p, q, r), _cross2(p, q, s)
    if d1 * d2 < 0 and d3 * d4 < 0:
        return d1 / (d1 - d2)
    return None


# --- the builder ----------------------------------------------------------------


@dataclass
class _PNode:
    vehicle: bool
    pos: tuple[int, int, int]  # raw 1/8 m
    seq: int
    flags: int = 0  # without link count
    width: int = 0
    edges: set[int] = field(default_factory=set)  # input edge indices touching it
    cell: int = 0
    nid: int = 0


@dataclass
class _VLink:
    lanes: dict[int, int]  # pnode index -> lanes travelling toward it
    edge: int
    lights: dict[int, int | None] = field(default_factory=dict)  # lit end -> phase


@dataclass
class _GraphNodeAcc:
    traffic: list[int] = field(default_factory=list)
    highway: list[bool] = field(default_factory=list)
    spawn: list[int] = field(default_factory=list)
    extra: int = 0
    widths: list[int] = field(default_factory=list)


class _Builder:
    def __init__(
        self,
        graph: PathGraph,
        opts: CompileOptions,
        factors: Mapping[tuple[int, int], float],
        report: CompileReport,
    ):
        self.g = graph
        self.o = opts
        self.f = factors
        self.r = report
        self.nodes: list[_PNode] = []
        self.vlinks: dict[tuple[int, int], _VLink] = {}
        self.plinks: dict[tuple[int, int], Crossing | None] = {}
        self.vbridge: set[tuple[int, int]] = set()
        self.graph_index: dict[tuple[int, int], int] = {}
        self.graph_acc: dict[int, _GraphNodeAcc] = {}

    # ---- path nodes and links

    def _graph_pnode(self, kind: int, nid: int, gn: GraphNode, edge_key: int) -> int:
        key = (kind, nid)
        idx = self.graph_index.get(key)
        if idx is None:
            idx = len(self.nodes)
            pos = (_quantise(gn.x), _quantise(gn.y), _quantise(gn.z))
            self.nodes.append(_PNode(kind == 0, pos, idx))
            self.graph_index[key] = idx
            self.graph_acc[idx] = _GraphNodeAcc()
        self.nodes[idx].edges.add(edge_key)
        return idx

    def _chain(self, kind: int, ei: int, a: int, b: int, pts: list[Point3]) -> list[int]:
        nodes = self.g.vehicle.nodes if kind == 0 else self.g.ped.nodes
        ia = self._graph_pnode(kind, a, nodes[a], ei)
        chain = [ia]
        for p in pts[1:-1]:
            pos = (_quantise(p[0]), _quantise(p[1]), _quantise(p[2]))
            if pos == self.nodes[chain[-1]].pos:
                continue
            idx = len(self.nodes)
            self.nodes.append(_PNode(kind == 0, pos, idx))
            self.nodes[idx].edges.add(ei)
            chain.append(idx)
        ib = self._graph_pnode(kind, b, nodes[b], ei)
        if len(chain) > 1 and self.nodes[chain[-1]].pos == self.nodes[ib].pos and chain[-1] != ia:
            # last interior point collapsed onto b: drop it
            dropped = chain.pop()
            self.nodes[dropped].edges.clear()
        chain.append(ib)
        return chain

    def _polyline(self, nodes: Mapping[int, GraphNode], e: VehicleEdge | PedEdge) -> list[Point3]:
        ga, gb = nodes[e.a], nodes[e.b]
        return [(ga.x, ga.y, ga.z), *e.points, (gb.x, gb.y, gb.z)]

    def _spacing(self, base: float, tol: float, key: tuple[int, int]) -> tuple[float, float | None]:
        if not self.o.resample:
            return MAX_LINK_SPACING, None
        f = self.f.get(key, 1.0)
        return min(base * f, MAX_LINK_SPACING), tol * f

    def _build_vehicle(self) -> None:
        o = self.o
        order = sorted(
            range(len(self.g.vehicle.edges)), key=lambda i: _vedge_key(self.g.vehicle.edges[i])
        )
        for ei in order:
            e = self.g.vehicle.edges[ei]
            highway = e.highway if e.highway is not None else e.road_class is RoadClass.HIGHWAY
            traffic = (
                e.traffic_level
                if e.traffic_level is not None
                else int(_CLASS_TRAFFIC[e.road_class])
            )
            fwd, bwd = e.lanes_forward, e.lanes_backward
            if fwd + bwd == 0:  # 12 stock navi nodes do this; the effect in game is unknown
                self.r.notes.append(f"vehicle edge {ei}: no lanes in either direction")
            cap = o.max_lanes_per_direction
            if fwd and bwd:
                cap = min(cap, o.max_lanes_two_way)
            if max(fwd, bwd) > cap:
                self.r.clamped_lanes += 1
                fwd, bwd = min(fwd, cap), min(bwd, cap)
            if max(fwd, bwd) > fmt.NAVI_LANE_MASK:
                raise ValueError(f"vehicle edge {ei}: more than 7 lanes in one direction")
            gnodes = self.g.vehicle.nodes
            light_a = gnodes[e.a].traffic_signals and bwd > 0 if e.light_a is None else e.light_a
            light_b = gnodes[e.b].traffic_signals and fwd > 0 if e.light_b is None else e.light_b
            # Spacing follows the class, not the bit: a trunk through a town keeps the
            # highway spacing, so taking its bit off adds no nodes (PT-2).
            wide = highway or e.road_class is RoadClass.HIGHWAY
            base = o.highway_spacing if wide else o.vehicle_spacing
            spacing, tol = self._spacing(base, o.vehicle_tolerance, (0, ei))
            pts = resample_polyline(
                self._polyline(self.g.vehicle.nodes, e), spacing, tol, o.min_spacing
            )
            if o.resample and o.signal_link > 0 and (light_a or light_b):
                link = o.signal_link
                if light_a and light_b:  # room for one link per light
                    link = min(link, sum(_dist(p, q) for p, q in itertools.pairwise(pts)) / 2)
                if light_b:
                    pts = _stop_node(pts, link, o.min_spacing)
                if light_a:
                    pts = _stop_node(pts[::-1], link, o.min_spacing)[::-1]
            chain = self._chain(0, ei, e.a, e.b, pts)
            width = _byte(round(e.median * fmt.POSITION_SCALE), f"vehicle edge {ei} median")
            if e.raw_flags is not None:
                flags = e.raw_flags & ~fmt.LINK_COUNT_MASK
            else:
                flags = _vehicle_flags(traffic, highway, e.spawn_probability, e.boats, e.roadblocks)
            for idx in chain[1:-1]:
                self.nodes[idx].flags = flags
                self.nodes[idx].width = width
            for end in (chain[0], chain[-1]):
                acc = self.graph_acc[end]
                acc.traffic.append(traffic)
                acc.highway.append(highway)
                acc.spawn.append(e.spawn_probability)
                acc.extra |= (fmt.FLAG_BOATS if e.boats else 0) | (
                    fmt.FLAG_ROADBLOCKS if e.roadblocks else 0
                )
                acc.widths.append(width)
            last = len(chain) - 2
            for t, (u, w) in enumerate(itertools.pairwise(chain)):
                if u == w:
                    continue
                key = (min(u, w), max(u, w))
                if key in self.vlinks:
                    self.r.notes.append(f"vehicle edge {ei}: duplicate link dropped")
                    continue
                lights: dict[int, int | None] = {}
                if t == 0 and light_a:
                    lights[u] = e.phase_a
                if t == last and light_b:
                    lights[w] = e.phase_b
                if len(lights) == 2:
                    self.r.notes.append(
                        f"vehicle edge {ei}: one link is lit at both ends; a navi node holds "
                        "one light, kept the one at b"
                    )
                    del lights[u]
                self.vlinks[key] = _VLink({w: fwd, u: bwd}, ei, lights)
                if e.bridge:
                    self.vbridge.add(key)

    def _build_ped(self) -> None:
        o = self.o
        order = sorted(range(len(self.g.ped.edges)), key=lambda i: _pedge_key(self.g.ped.edges[i]))
        for ei in order:
            e = self.g.ped.edges[ei]
            spacing, tol = self._spacing(o.ped_spacing, o.ped_tolerance, (1, ei))
            pts = resample_polyline(
                self._polyline(self.g.ped.nodes, e), spacing, tol, o.min_spacing
            )
            chain = self._chain(1, ei, e.a, e.b, pts)
            width = _byte(round(e.width * fmt.POSITION_SCALE), f"ped edge {ei} width")
            if e.raw_flags is not None:
                flags = e.raw_flags & ~fmt.LINK_COUNT_MASK
            else:
                flags = _ped_flags(e.traffic_level, e.spawn_probability)
            for idx in chain[1:-1]:
                self.nodes[idx].flags = flags
                self.nodes[idx].width = width
            for end in (chain[0], chain[-1]):
                acc = self.graph_acc[end]
                acc.traffic.append(e.traffic_level)
                acc.spawn.append(e.spawn_probability)
                acc.widths.append(width)
            for u, w in itertools.pairwise(chain):
                if u == w:
                    continue
                key = (min(u, w), max(u, w))
                if key in self.plinks:
                    self.r.notes.append(f"ped edge {ei}: duplicate link dropped")
                    continue
                self.plinks[key] = e.crossing

    def _finish_graph_nodes(self) -> None:
        for (kind, nid), idx in sorted(self.graph_index.items()):
            gn = (self.g.vehicle.nodes if kind == 0 else self.g.ped.nodes)[nid]
            acc = self.graph_acc[idx]
            n = self.nodes[idx]
            if gn.raw_flags is not None:
                n.flags = gn.raw_flags & ~fmt.LINK_COUNT_MASK
            elif kind == 0:
                n.flags = (
                    _vehicle_flags(min(acc.traffic), any(acc.highway), max(acc.spawn), False, False)
                    | acc.extra
                )
                if gn.parking:
                    n.flags |= fmt.FLAG_PARKING
            else:
                n.flags = _ped_flags(min(acc.traffic), max(acc.spawn))
            if gn.raw_width is not None:
                n.width = _byte(gn.raw_width, f"node {nid} raw width")
            else:
                n.width = min(acc.widths) if kind == 0 else max(acc.widths)

    # ---- components, cells, ids

    def _components(self, links: Sequence[tuple[int, int]]) -> dict[int, int]:
        parent: dict[int, int] = {}

        def find(x: int) -> int:
            root = x
            while parent.get(root, root) != root:
                root = parent[root]
            while parent.get(x, x) != root:
                parent[x], x = root, parent[x]
            return root

        for u, w in links:
            ru, rw = find(u), find(w)
            if ru != rw:
                parent[max(ru, rw)] = min(ru, rw)
        return {i: find(i) for u_w in links for i in u_w}

    def _prune(self) -> list[LimitProblem]:
        problems = []
        for vehicle, links in ((True, self.vlinks), (False, self.plinks)):
            comp = self._components(sorted(links))
            sizes: dict[int, int] = {}
            for root in comp.values():
                sizes[root] = sizes.get(root, 0) + 1
            if len(sizes) <= fmt.MAX_FLOOD_FILL:
                continue
            kind = "vehicle" if vehicle else "ped"
            if not self.o.prune_components:
                problems.append(
                    LimitProblem(-1, f"{kind} components", len(sizes), fmt.MAX_FLOOD_FILL)
                )
                continue
            ranked = sorted(sizes, key=lambda r: (-sizes[r], r))
            drop = set(ranked[fmt.MAX_FLOOD_FILL :])
            dropped_nodes = sum(sizes[r] for r in drop)
            self.r.notes.append(
                f"{kind} graph has {len(sizes)} components, the flood-fill byte holds "
                f"{fmt.MAX_FLOOD_FILL}: dropped the {len(drop)} smallest ({dropped_nodes} nodes)"
            )
            for key in [k for k in links if comp[k[0]] in drop]:
                del links[key]
        return problems

    def _assign_phases(self) -> None:
        """Phases for lights the input left open, per lit end, so crossing roads
        alternate; explicit phases are kept."""
        by_end: dict[int, list[tuple[tuple[int, int], int]]] = {}
        for key in sorted(self.vlinks):
            for end in sorted(self.vlinks[key].lights):
                other = key[0] if end == key[1] else key[1]
                by_end.setdefault(end, []).append((key, other))
        for end, items in sorted(by_end.items()):
            pe = self.nodes[end].pos
            dirs = [
                (float(pe[0] - self.nodes[o].pos[0]), float(pe[1] - self.nodes[o].pos[1]))
                for _, o in items
            ]
            for (key, _), phase in zip(items, signals.assign_phases(dirs), strict=True):
                lights = self.vlinks[key].lights
                if lights[end] is None:
                    lights[end] = phase
                elif lights[end] not in (signals.PHASE_NORTH_SOUTH, signals.PHASE_WEST_EAST):
                    raise ValueError(f"vehicle edge {self.vlinks[key].edge}: bad light phase")

    def run(self) -> tuple[list[AreaFile], list[LimitProblem]]:
        self._build_vehicle()
        self._assign_phases()
        self._build_ped()
        self._finish_graph_nodes()
        problems = self._prune()
        if problems:
            return [], problems
        used = sorted({i for k in (*self.vlinks, *self.plinks) for i in k})
        used_set = set(used)
        unused = sum(1 for i in self.graph_index.values() if i not in used_set)
        if unused:
            self.r.notes.append(f"{unused} graph nodes have no links and were left out")
        per_cell: list[list[int]] = [[] for _ in range(PATH_CELL_COUNT)]
        for i in used:
            n = self.nodes[i]
            n.cell = path_cell_index(n.pos[0] / 8, n.pos[1] / 8)
            per_cell[n.cell].append(i)
        for members in per_cell:
            members.sort(key=lambda i: (not self.nodes[i].vehicle, self.nodes[i].seq))
            for nid, i in enumerate(members):
                self.nodes[i].nid = nid
        self.used = used
        self.per_cell = per_cell
        return self._tables(per_cell)

    def edges_in_cell(self, cell: int, vehicle_only: bool) -> list[tuple[int, int]]:
        out: set[tuple[int, int]] = set()
        for i in self.per_cell[cell]:
            n = self.nodes[i]
            if vehicle_only and not n.vehicle:
                continue
            out.update((0 if n.vehicle else 1, e) for e in n.edges)
        return sorted(out)

    # ---- tables

    def _key(self, i: int) -> tuple[int, int]:
        n = self.nodes[i]
        return n.cell, n.nid

    def _tables(self, per_cell: list[list[int]]) -> tuple[list[AreaFile], list[LimitProblem]]:
        problems: list[LimitProblem] = []
        nbrs: dict[int, list[int]] = {i: [] for i in self.used}
        for u, w in (*self.vlinks, *self.plinks):
            nbrs[u].append(w)
            nbrs[w].append(u)
        for i in nbrs:
            nbrs[i].sort(key=self._key)
            if len(nbrs[i]) > fmt.MAX_LINKS_PER_NODE:
                problems.append(
                    LimitProblem(
                        self.nodes[i].cell,
                        f"links at node {self.nodes[i].nid}",
                        len(nbrs[i]),
                        fmt.MAX_LINKS_PER_NODE,
                    )
                )
        flood = self._flood_fill(nbrs)
        if max(flood.values(), default=0) > fmt.MAX_FLOOD_FILL:
            problems.append(LimitProblem(-1, "flood-fill components", max(flood.values()), 255))

        # navi nodes: one per vehicle link, in the cell of its midpoint
        navi_cells: list[list[tuple[tuple[int, int, int], NaviRecord, tuple[int, int]]]] = [
            [] for _ in range(PATH_CELL_COUNT)
        ]
        for key, vl in self.vlinks.items():
            u, w = key
            owner, other = (u, w) if self._key(u) < self._key(w) else (w, u)
            rec, cell = self._navi(owner, other, vl)
            slot = nbrs[owner].index(other)
            navi_cells[cell].append(((*self._key(owner), slot), rec, key))
        navi_id: dict[tuple[int, int], tuple[int, int]] = {}
        for cell, items in enumerate(navi_cells):
            items.sort(key=lambda t: t[0])
            for q, (_, _, key) in enumerate(items):
                navi_id[key] = (cell, q)
            if len(items) > fmt.MAX_NAVI_PER_AREA:
                problems.append(LimitProblem(cell, "navi nodes", len(items), fmt.MAX_NAVI_PER_AREA))
        if problems:
            return [], problems
        junction = self._junctions(nbrs, navi_cells, navi_id)

        areas = []
        for cell, members in enumerate(per_cell):
            area = AreaFile(
                area=cell, vehicle_count=sum(1 for i in members if self.nodes[i].vehicle)
            )
            for i in members:
                n = self.nodes[i]
                base = len(area.links)
                for w in nbrs[i]:
                    area.links.append(self._key(w))
                    key = (min(i, w), max(i, w))
                    if n.vehicle:
                        area.navi_links.append(fmt.pack_navi_link(*navi_id[key]))
                    else:
                        area.navi_links.append(0)
                    length = max(
                        1, math.floor(_dist(n.pos, self.nodes[w].pos) / fmt.POSITION_SCALE)
                    )
                    if length > fmt.MAX_LINK_LENGTH:
                        problems.append(LimitProblem(cell, "link length (m)", length, 255))
                    area.lengths.append(min(length, fmt.MAX_LINK_LENGTH))
                    area.junctions.append(junction.get(key, 0))
                area.nodes.append(
                    NodeRecord(
                        x=n.pos[0],
                        y=n.pos[1],
                        z=n.pos[2],
                        link_base=base,
                        area=cell,
                        node=n.nid,
                        width=n.width,
                        flood_fill=min(flood[i], 255),
                        flags=n.flags | min(len(nbrs[i]), fmt.MAX_LINKS_PER_NODE),
                    )
                )
            area.navi = [rec for _, rec, _ in navi_cells[cell]]
            for limit, value in (("nodes", len(area.nodes)), ("links", len(area.links))):
                if value > fmt.MAX_U16:
                    problems.append(LimitProblem(cell, limit, value, fmt.MAX_U16))
            self.r.cells.append(
                CellStats(cell, area.vehicle_count, area.ped_count, len(area.navi), len(area.links))
            )
            for limit, value, peak in (
                ("nodes", len(area.nodes), STOCK_PEAK_NODES),
                ("navi nodes", len(area.navi), STOCK_PEAK_NAVI),
                ("links", len(area.links), STOCK_PEAK_LINKS),
            ):
                if value > peak:
                    self.r.notes.append(
                        f"nodes{cell}.dat: {limit} {value} is above the stock peak {peak}"
                    )
            areas.append(area)
        return areas, problems

    def _flood_fill(self, nbrs: Mapping[int, list[int]]) -> dict[int, int]:
        """Components numbered 1.. per kind in order of their first (area, node)."""
        flood: dict[int, int] = {}
        counters = {True: 0, False: 0}
        for i in sorted(nbrs, key=self._key):
            if i in flood:
                continue
            kind = self.nodes[i].vehicle
            counters[kind] += 1
            stack = [i]
            flood[i] = counters[kind]
            while stack:
                x = stack.pop()
                for y in nbrs[x]:
                    if y not in flood:
                        flood[y] = counters[kind]
                        stack.append(y)
        return flood

    def _navi(self, owner: int, other: int, vl: _VLink) -> tuple[NaviRecord, int]:
        po, pt = self.nodes[owner], self.nodes[other]
        mx = (po.pos[0] + pt.pos[0]) // 2
        my = (po.pos[1] + pt.pos[1]) // 2
        cell = path_cell_index(mx / 8, my / 8)
        vx, vy = po.pos[0] - pt.pos[0], po.pos[1] - pt.pos[1]
        length = math.hypot(vx, vy)
        dx = int(vx * fmt.DIRECTION_SCALE / length) if length else 0
        dy = int(vy * fmt.DIRECTION_SCALE / length) if length else 0
        flags = min(po.width, pt.width)
        flags |= vl.lanes[owner] << fmt.NAVI_LEFT_SHIFT  # travelling toward the owner
        flags |= vl.lanes[other] << fmt.NAVI_RIGHT_SHIFT
        for end, phase in vl.lights.items():
            flags |= (phase or 0) << fmt.NAVI_LIGHT_SHIFT
            if end == owner:  # the light stops traffic arriving at the owner
                flags |= fmt.NAVI_LIGHT_DIRECTION
        return NaviRecord(mx, my, po.cell, po.nid, dx, dy, flags), cell

    def _junctions(
        self,
        nbrs: Mapping[int, list[int]],
        navi_cells: Sequence[Sequence[tuple[tuple[int, int, int], NaviRecord, tuple[int, int]]]],
        navi_id: Mapping[tuple[int, int], tuple[int, int]],
    ) -> dict[tuple[int, int], int]:
        out: dict[tuple[int, int], int] = {}
        auto = [k for k, c in self.plinks.items() if c is None]
        for k, c in self.plinks.items():
            if c is not None and c is not Crossing.NONE:
                out[k] = c.value
        if not auto:
            return out
        grid: dict[tuple[int, int], list[tuple[int, int]]] = {}
        cell_m = 50 * fmt.POSITION_SCALE
        for key in sorted(self.vlinks):
            if key in self.vbridge:
                continue  # peds do not cross a bridge deck at grade
            a, b = self.nodes[key[0]].pos, self.nodes[key[1]].pos
            for gx in range(min(a[0], b[0]) // cell_m, max(a[0], b[0]) // cell_m + 1):
                for gy in range(min(a[1], b[1]) // cell_m, max(a[1], b[1]) // cell_m + 1):
                    grid.setdefault((gx, gy), []).append(key)
        ztol = self.o.crossing_z_tolerance * fmt.POSITION_SCALE
        for k in sorted(auto):
            p, q = self.nodes[k[0]].pos, self.nodes[k[1]].pos
            seen: set[tuple[int, int]] = set()
            value = 0
            for gx in range(min(p[0], q[0]) // cell_m, max(p[0], q[0]) // cell_m + 1):
                for gy in range(min(p[1], q[1]) // cell_m, max(p[1], q[1]) // cell_m + 1):
                    for vk in grid.get((gx, gy), ()):
                        if vk in seen:
                            continue
                        seen.add(vk)
                        r, s = self.nodes[vk[0]].pos, self.nodes[vk[1]].pos
                        t = _segments_cross(p[:2], q[:2], r[:2], s[:2])
                        if t is None:
                            continue
                        zp = p[2] + t * (q[2] - p[2])
                        u = _segments_cross(r[:2], s[:2], p[:2], q[:2])
                        zr = r[2] + (u or 0.0) * (s[2] - r[2])
                        if abs(zp - zr) > ztol:
                            continue
                        lit = bool(self.vlinks[vk].lights)
                        value |= Crossing.SIGNALISED.value if lit else Crossing.ROAD.value
            if value:
                out[k] = value
        return out


def _byte(value: int, what: str) -> int:
    if not 0 <= value <= 0xFF:
        raise ValueError(f"{what} does not fit one byte (0..255): {value}")
    return value


def _vehicle_flags(traffic: int, highway: bool, spawn: int, boats: bool, roadblocks: bool) -> int:
    flags = traffic << fmt.TRAFFIC_SHIFT | spawn << fmt.SPAWN_SHIFT
    flags |= fmt.FLAG_HIGHWAY if highway else fmt.FLAG_NOT_HIGHWAY
    if traffic >= 2:
        flags |= fmt.FLAG_BIT8
    if boats:
        flags |= fmt.FLAG_BOATS
    if roadblocks:
        flags |= fmt.FLAG_ROADBLOCKS
    return flags


def _ped_flags(traffic: int, spawn: int) -> int:
    flags = traffic << fmt.TRAFFIC_SHIFT | spawn << fmt.SPAWN_SHIFT
    if traffic >= 2:
        flags |= fmt.FLAG_BIT8
    return flags


def _vedge_key(e: VehicleEdge) -> tuple[object, ...]:
    return (
        e.a, e.b, e.points, e.lanes_forward, e.lanes_backward, e.median, e.road_class.value,
        _opt(e.traffic_level), repr(e.highway), e.spawn_probability, e.bridge, e.boats,
        e.roadblocks, _opt(e.raw_flags), repr(e.light_a), repr(e.light_b),
        _opt(e.phase_a), _opt(e.phase_b),
    )  # fmt: skip


def _pedge_key(e: PedEdge) -> tuple[object, ...]:
    crossing = None if e.crossing is None else e.crossing.value
    return (
        e.a, e.b, e.points, e.width, e.traffic_level, e.spawn_probability, _opt(crossing),
        _opt(e.raw_flags),
    )  # fmt: skip


def _opt(value: int | None) -> int:
    return -1 if value is None else value
