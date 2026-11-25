"""Grade separation: a road that passes over another one really passes over it.

Two stages, both general rules on map data:

``plan_grade_separations(graph, lines)`` (after ``roads.ground_shallow_bridges``, before
grading) looks at every crossing in plan without a shared node (``crossings``) and
decides, from the tags alone (``crossings.edge_rank``), which party is above:

- the upper party must be a vehicle road; it carries a deck over the lower one. A
  mapped bridge that is too short to span the lower carriageway (plus
  ``DECK_MARGIN_M`` each side, measured along the upper road at the crossing angle) is
  lengthened into the approach when the approach is a single road; a road that is
  higher by its ``layer`` but has no bridge tag gets a deck invented over the lower
  party (``RoadEdge.invented_bridge``). The edges are split for that; new pieces are
  ``<edge id>~g<k>`` and new nodes ``<edge id>~n<k>``;
- the lower party is a vehicle road (headroom ``VEHICLE_HEADROOM_M``), a footpath or
  cycleway (``PATH_HEADROOM_M``) or a railway (``RAIL_HEADROOM_M``). Waterways need no
  headroom (the water stage carves their beds) and are only "something beneath" for
  the bridge rule;
- the method: ``cut`` (lower the lower road into a cutting) when the lower road is
  tagged as a tunnel (a short one, at most ``CUTTING_MAX_M``, is built as a cutting:
  ``RoadEdge.mapped_tunnel``) or lies on a negative layer under a road with no bridge
  tag; otherwise ``raise`` (lift the upper road on ramps and an embankment);
- equal ranks between two vehicle roads (no tag says which is above) are not touched:
  ``SeparationPlan.at_grade`` lists them for the findings. They are never merged into
  a junction silently.

``solve_separations`` runs inside grading (``_roadgrade.grade``), after the profiles
are smoothed and before the terrain is shaped. For each separation it measures the
headroom under the deck (deck top minus ``DECK_DEPTH_M`` minus the lower surface,
which the drape holds exactly on its profile there) and, where it is short, adds a
smooth bump to the mover's profile: full height within ``flat_m`` of the crossing
(the lower road's footprint) and easing to zero with a smoothstep over
``1.5 * bump / grade`` along the network (Dijkstra distance over every vehicle road,
so links joining the ramp follow it and junction heights stay shared). Bumps from
several separations combine by maximum (raise) and minimum (cut). The lower party can
be reached through an interchange and lifted with the upper road, so the solve
repeats until every separation has its headroom or ``MAX_PASSES`` is used up; after
``SWITCH_PASS`` passes a separation still short also moves the other party. Grading
then builds the embankments and cuttings around the new profiles.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from saearth.generate.crossings import (
    Crossing,
    PartyKind,
    UnderLine,
    edge_rank,
    find_crossings,
    line_rank,
    split_polyline,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

F64 = NDArray[np.float64]

VEHICLE_HEADROOM_M = 5.0
"""Own choice: free height under a deck over a road. Stock road vehicles are about 4 m
tall at most (trucks, the Packer); this is not measured, because the engine reads no
vehicle heights. US highway practice is 4.3 to 4.9 m (14 to 16 ft)."""
PATH_HEADROOM_M = 2.5
"""Own choice: over a footpath or cycleway (a person, a bike)."""
RAIL_HEADROOM_M = 5.6
"""Own choice: over a railway, from the ground under it (the ballast top once the
railway stage grades its bed in). The stock freight engine and box car are about 4.8 m
from the bottom of the wheels to the roof (DFF geometry, read from the user's files)
and the track nodes sit 0.1 m over the ballast (docs/spikes/17-railway.md), so 5.6 m
leaves about 0.7 m. Real US practice is about 7 m (23 ft); the lower value keeps the
ramps of a 6 km map short."""
DECK_MARGIN_M = 2.0
"""Own choice: a deck reaches this far past each edge of the lower carriageway."""
RAIL_WIDTH_M = 6.0
"""Own choice: the corridor a railway needs under a deck (one or two tracks)."""
MIN_SIN = 0.25
"""Crossings flatter than about 14 degrees are measured as if at 14 degrees."""
MAX_DECK_HALF_M = 60.0
"""A deck is never lengthened to more than this either side of a crossing."""
CUTTING_MAX_M = 120.0
"""Own choice: a tunnel up to this long under a road is built as a cutting (an
underpass); longer ones stay unsupported (not drawn)."""
MAX_BUMP_M = 12.0
"""The most any separation may raise or cut a road."""
MAX_PASSES = 8
SWITCH_PASS = 3
TOLERANCE_M = 0.05
MIN_PIECE_M = 2.0
"""A split point closer than this to an edge end snaps to the end node."""

RAMP_GRADE: Mapping[str, float] = {
    "motorway": 0.04,
    "trunk": 0.04,
    "motorway_link": 0.05,
    "trunk_link": 0.05,
    "primary": 0.05,
    "primary_link": 0.06,
    "secondary": 0.06,
    "secondary_link": 0.06,
    "tertiary": 0.06,
    "tertiary_link": 0.07,
}
"""Own choice, from common design limits (interstates about 4%, minor roads 6-8%):
the steepest ramp a separation may build, by the moving road's class."""
DEFAULT_RAMP_GRADE = 0.08

Method = Literal["raise", "cut"]


def ramp_grade(highway: str) -> float:
    return RAMP_GRADE.get(highway, DEFAULT_RAMP_GRADE)


@dataclass(frozen=True)
class Separation:
    """``upper`` (a vehicle edge with a deck over the crossing) passes over ``lower``
    (an edge id or an ``UnderLine`` id) at (x, y)."""

    upper: str
    lower: str
    lower_kind: PartyKind
    x: float
    y: float
    headroom_m: float
    method: Method
    flat_m: float
    """Half-length of the full-height stretch around the crossing."""
    angle_deg: float = 90.0


@dataclass(frozen=True)
class SeparationResult:
    separation: Separation
    deck_top: float
    lower_surface: float
    clearance_m: float
    raised_m: float
    """How far the upper road was lifted at the crossing."""
    cut_m: float
    """How far the lower road was lowered at the crossing (positive)."""
    met: bool


@dataclass(frozen=True)
class SeparationPlan:
    separations: tuple[Separation, ...] = ()
    at_grade: tuple[Crossing, ...] = ()
    """Two vehicle roads crossing at the same rank with no shared node."""
    ignored: tuple[tuple[Crossing, str], ...] = ()
    """Crossings that need nothing built, with the reason."""
    invented: tuple[tuple[str, str], ...] = ()
    """(new deck edge id, why) for decks the engine added or lengthened."""
    cuttings: tuple[str, ...] = ()
    """Tunnel edges built as cuttings."""
    short_decks: tuple[tuple[str, str, float], ...] = ()
    """(upper edge, lower party, metres missing) where a deck could not be lengthened
    enough to span the party beneath."""
    unsupported: tuple[tuple[str, str], ...] = ()
    """(edge id, why) for crossings the rule cannot build (a long tunnel, ...)."""
    renamed: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Original edge id -> the pieces it was split into."""


# --------------------------------------------------------------------------------------
# Planning
# --------------------------------------------------------------------------------------


def _vehicle_adj(graph: RoadGraph) -> dict[str, list[RoadEdge]]:
    adj: dict[str, list[RoadEdge]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        if e.for_vehicles:
            adj[e.start].append(e)
            adj[e.end].append(e)
    return adj


def _footprint_half(width: float, angle_deg: float) -> float:
    s = max(math.sin(math.radians(angle_deg)), MIN_SIN)
    return min((width / 2.0 + DECK_MARGIN_M) / s, MAX_DECK_HALF_M)


def plan_grade_separations(
    graph: RoadGraph,
    lines: Sequence[UnderLine] = (),
    *,
    cutting_max_m: float = CUTTING_MAX_M,
) -> tuple[RoadGraph, SeparationPlan]:
    """Decide every grade separation and add the decks it needs (see the module
    docstring). Returns the graph with split and re-flagged edges and the plan."""
    edges = {e.id: e for e in graph.edges}
    line_by_id = {ln.id: ln for ln in lines}
    adj = _vehicle_adj(graph)
    crossings = find_crossings(graph, lines)

    at_grade: list[Crossing] = []
    ignored: list[tuple[Crossing, str]] = []
    unsupported: list[tuple[str, str]] = []
    cut_edges: set[str] = set()
    # (upper id, lower id, kind, x, y, s_upper, angle, headroom, method, lower width)
    wanted: list[tuple[str, str, PartyKind, float, float, float, float, float, Method, float]] = []

    for c in crossings:
        ea = edges[c.a]
        if c.b_is_edge:
            eb = edges[c.b]
            ra, rb = edge_rank(ea), edge_rank(eb)
            if ra == rb:
                if ea.for_vehicles and eb.for_vehicles:
                    at_grade.append(c)
                else:
                    ignored.append((c, "a footpath crosses the road at the same level"))
                continue
            up, lo, s_up = (ea, eb, c.s_a) if ra > rb else (eb, ea, c.s_b)
            if not up.for_vehicles:
                ignored.append((c, "the upper party is a footbridge (not drawn)"))
                continue
            if up.tunnel:
                ignored.append((c, "the upper party is in a tunnel (not drawn)"))
                continue
            if lo.for_vehicles:
                kind: PartyKind = "road"
                headroom = VEHICLE_HEADROOM_M
            else:
                kind = "path"
                headroom = PATH_HEADROOM_M
            if lo.tunnel:
                if not lo.for_vehicles:
                    ignored.append((c, "a footpath tunnel under the road (not drawn)"))
                    continue
                if lo.length > cutting_max_m:
                    unsupported.append(
                        (
                            lo.id,
                            f"tunnel of {lo.length:.0f} m under {up.id}: too long for a cutting",
                        )
                    )
                    continue
                cut_edges.add(lo.id)
            if kind == "path" and not up.bridge:
                ignored.append((c, "a footpath under a road with no deck (not drawn)"))
                continue
            method: Method = "raise"
            if lo.tunnel or (lo.layer < 0 and not (up.bridge or up.mapped_bridge)):
                method = "cut" if lo.for_vehicles else "raise"
            wanted.append(
                (up.id, lo.id, kind, c.x, c.y, s_up, c.angle_deg, headroom, method, lo.width_m)
            )
        else:
            line = line_by_id[c.b]
            if line.kind == "water":
                ignored.append((c, "water beneath: no headroom needed"))
                continue
            if edge_rank(ea) <= line_rank(line):
                ignored.append((c, "a railway at the same level or above (not drawn)"))
                continue
            if not ea.for_vehicles or not ea.bridge:
                ignored.append((c, "a railway under a road with no deck (not drawn)"))
                continue
            if line.tunnel:
                ignored.append((c, "a railway tunnel (not drawn)"))
                continue
            wanted.append(
                (
                    ea.id,
                    line.id,
                    "rail",
                    c.x,
                    c.y,
                    c.s_a,
                    c.angle_deg,
                    RAIL_HEADROOM_M,
                    "raise",
                    RAIL_WIDTH_M,
                )
            )

    # Deck spans: stations on each edge that must be deck.
    spans: dict[str, list[tuple[float, float, str]]] = {}
    short: list[tuple[str, str, float]] = []
    for up_id, lo_id, _kind, _x, _y, s_up, angle, _h, _m, lo_w in wanted:
        up = edges[up_id]
        half = _footprint_half(lo_w, angle)
        length = up.length
        a, b = s_up - half, s_up + half
        why = f"deck over {lo_id}"
        if not up.bridge:
            spans.setdefault(up_id, []).append((max(a, 0.0), min(b, length), why))
        for over, node in ((-a, up.start), (b - length, up.end)):
            if over <= 1e-6:
                continue
            others = [o for o in adj.get(node, []) if o.id != up_id]
            if any(o.bridge for o in others):
                continue  # the deck continues into the next bridge edge
            if len(others) != 1 or others[0].tunnel:
                short.append((up_id, lo_id, round(over, 2)))
                continue
            nxt = others[0]
            reach = min(over, nxt.length)
            if nxt.start == node:
                spans.setdefault(nxt.id, []).append((0.0, reach, f"deck lengthened over {lo_id}"))
            else:
                spans.setdefault(nxt.id, []).append(
                    (nxt.length - reach, nxt.length, f"deck lengthened over {lo_id}")
                )
            if over - reach > 1e-6:
                short.append((up_id, lo_id, round(over - reach, 2)))

    out_edges: dict[str, RoadEdge] = dict(edges)
    new_nodes: list[RoadNode] = []
    invented: list[tuple[str, str]] = []
    renamed: dict[str, tuple[str, ...]] = {}
    for eid in sorted(spans):
        e = edges[eid]
        pieces, nodes, flags = _split_spans(e, spans[eid])
        if len(pieces) == 1:
            if flags[0] and not e.bridge:
                out_edges[eid] = replace(e, bridge=True, invented_bridge=True)
                invented.append((eid, "; ".join(sorted({w for _, _, w in spans[eid]}))))
            continue
        del out_edges[eid]
        new_nodes.extend(nodes)
        ids: list[str] = []
        for piece in pieces:
            out_edges[piece.id] = piece
            ids.append(piece.id)
            if piece.invented_bridge:
                invented.append((piece.id, "; ".join(sorted({w for _, _, w in spans[eid]}))))
        renamed[eid] = tuple(ids)

    for eid in sorted(cut_edges):
        e = out_edges[eid]
        out_edges[eid] = replace(e, tunnel=False, mapped_tunnel=True)

    new_graph = graph.with_edges(out_edges.values(), new_nodes)

    seps: list[Separation] = []
    for up_id, lo_id, kind, x, y, _s, angle, headroom, method, lo_w in wanted:
        up_final = _piece_at(renamed.get(up_id, (up_id,)), out_edges, x, y)
        lo_final = (
            _piece_at(renamed.get(lo_id, (lo_id,)), out_edges, x, y) if lo_id in edges else lo_id
        )
        flat = _footprint_half(lo_w, angle)
        seps.append(Separation(up_final, lo_final, kind, x, y, headroom, method, flat, angle))
    seps.sort(key=lambda s: (s.upper, s.lower, s.x, s.y))
    plan = SeparationPlan(
        separations=tuple(seps),
        at_grade=tuple(at_grade),
        ignored=tuple(ignored),
        invented=tuple(sorted(invented)),
        cuttings=tuple(sorted(cut_edges)),
        short_decks=tuple(sorted(short)),
        unsupported=tuple(sorted(unsupported)),
        renamed=dict(sorted(renamed.items())),
    )
    return new_graph, plan


def _split_spans(
    e: RoadEdge, spans: Sequence[tuple[float, float, str]]
) -> tuple[list[RoadEdge], list[RoadNode], list[bool]]:
    """``e`` cut so the merged ``spans`` become separate deck pieces."""
    length = e.length
    merged: list[list[float]] = []
    for a, b, _ in sorted(spans):
        a, b = max(0.0, a), min(length, b)
        if a < MIN_PIECE_M:
            a = 0.0
        if b > length - MIN_PIECE_M:
            b = length
        if b - a <= 1e-6:
            continue
        if merged and a <= merged[-1][1] + MIN_PIECE_M:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    cuts: list[float] = []
    deck_ranges: list[tuple[float, float]] = []
    for a, b in merged:
        deck_ranges.append((a, b))
        for s in (a, b):
            if MIN_PIECE_M <= s <= length - MIN_PIECE_M and s not in cuts:
                cuts.append(s)
    cuts.sort()
    if not cuts:
        whole = bool(deck_ranges) and deck_ranges[0][0] <= 0.0 and deck_ranges[-1][1] >= length
        return [e], [], [whole]
    parts = split_polyline(e.points, cuts)
    bounds = [0.0, *cuts, length]
    node_ids = [e.start] + [f"{e.id}~n{k}" for k in range(len(cuts))] + [e.end]
    nodes = [RoadNode(node_ids[k + 1], *parts[k][-1]) for k in range(len(cuts))]
    pieces: list[RoadEdge] = []
    flags: list[bool] = []
    for k, pts in enumerate(parts):
        mid = (bounds[k] + bounds[k + 1]) / 2.0
        deck = any(a <= mid <= b for a, b in deck_ranges)
        piece = replace(
            e,
            id=f"{e.id}~g{k}",
            start=node_ids[k],
            end=node_ids[k + 1],
            points=pts,
        )
        if deck and not e.bridge:
            piece = replace(piece, bridge=True, invented_bridge=True)
        pieces.append(piece)
        flags.append(deck)
    return pieces, nodes, flags


def _piece_at(ids: Sequence[str], edges: Mapping[str, RoadEdge], x: float, y: float) -> str:
    """The piece among ``ids`` that passes nearest to (x, y)."""
    best, best_d = ids[0], math.inf
    for i in ids:
        pts = edges[i].points
        for p, q in itertools.pairwise(pts):
            d = _seg_dist(x, y, p, q)
            if d < best_d - 1e-9:
                best, best_d = i, d
    return best


def _seg_dist(x: float, y: float, p: tuple[float, float], q: tuple[float, float]) -> float:
    dx, dy = q[0] - p[0], q[1] - p[1]
    dd = dx * dx + dy * dy
    t = 0.0 if dd == 0 else min(1.0, max(0.0, ((x - p[0]) * dx + (y - p[1]) * dy) / dd))
    return math.hypot(x - (p[0] + t * dx), y - (p[1] + t * dy))


# --------------------------------------------------------------------------------------
# Solving (called from _roadgrade.grade)
# --------------------------------------------------------------------------------------


@dataclass
class _Profile:
    xy: F64
    s: F64
    z: F64
    start: str
    end: str
    highway: str


def _station(prof: _Profile, x: float, y: float) -> float:
    """Arc length of the point of the profile polyline nearest to (x, y)."""
    p0, p1 = prof.xy[:-1], prof.xy[1:]
    d = p1 - p0
    dd = np.einsum("ij,ij->i", d, d)
    t = np.where(
        dd > 0,
        ((x - p0[:, 0]) * d[:, 0] + (y - p0[:, 1]) * d[:, 1]) / np.where(dd > 0, dd, 1.0),
        0.0,
    )
    t = np.clip(t, 0.0, 1.0)
    px = p0[:, 0] + t * d[:, 0]
    py = p0[:, 1] + t * d[:, 1]
    k = int(np.argmin(np.hypot(px - x, py - y)))
    return float(prof.s[k] + t[k] * (prof.s[k + 1] - prof.s[k]))


def _dijkstra(
    profiles: Mapping[str, _Profile],
    adj: Mapping[str, list[str]],
    edge_id: str,
    station: float,
    cutoff: float,
) -> dict[str, float]:
    prof = profiles[edge_id]
    length = float(prof.s[-1])
    dist: dict[str, float] = {}
    heap: list[tuple[float, str]] = [(station, prof.start), (length - station, prof.end)]
    heapq.heapify(heap)
    while heap:
        d, node = heapq.heappop(heap)
        if d > cutoff or node in dist:
            continue
        dist[node] = d
        for eid in adj.get(node, ()):
            p = profiles[eid]
            other = p.end if p.start == node else p.start
            nd = d + float(p.s[-1])
            if other not in dist and nd <= cutoff:
                heapq.heappush(heap, (nd, other))
    return dist


def _weight(d: F64, flat: float, ramp: float) -> F64:
    u = np.clip((d - flat) / max(ramp, 1e-6), 0.0, 1.0)
    out: F64 = 1.0 - u * u * (3.0 - 2.0 * u)
    return out


def apply_pins(
    graph: RoadGraph,
    profiles: Mapping[str, tuple[F64, F64, F64]],
    pins: Sequence[tuple[str, float, float, float, float]],
) -> dict[str, F64]:
    """New z arrays for ``profiles`` (edge id -> (xy, s, z)) holding each pin's road at
    its height: ``(edge, x, y, z, flat_m)`` sets the road through (x, y) to ``z`` for
    ``flat_m`` each way and ramps back to the profile at the class's ramp grade
    (``ramp_grade``), across junctions as the separation ramps do. Where pins overlap
    the nearer one wins. Used for level crossings: the road meets the rail top."""
    edges = {e.id: e for e in graph.edges}
    profs = {
        eid: _Profile(xy, s, z.copy(), edges[eid].start, edges[eid].end, edges[eid].highway)
        for eid, (xy, s, z) in profiles.items()
        if eid in edges
    }
    adj: dict[str, list[str]] = {}
    for eid in sorted(profs):
        p = profs[eid]
        adj.setdefault(p.start, []).append(eid)
        adj.setdefault(p.end, []).append(eid)
    base = {eid: p.z.copy() for eid, p in profs.items()}
    weight = {eid: np.zeros_like(z) for eid, z in base.items()}
    target = {eid: np.zeros_like(z) for eid, z in base.items()}
    for edge_id, x, y, z, flat in sorted(pins):
        if edge_id not in profs:
            continue
        prof = profs[edge_id]
        station = _station(prof, x, y)
        here = float(np.interp(station, prof.s, base[edge_id]))
        grade = ramp_grade(prof.highway)
        ramp = max(abs(z - here) / grade, 1.0)
        dist = _dijkstra(profs, adj, edge_id, station, flat + ramp)
        for eid, p in profs.items():
            du = dist.get(p.start, math.inf)
            dv = dist.get(p.end, math.inf)
            if eid != edge_id and min(du, dv) > flat + ramp:
                continue
            d = np.minimum(du + p.s, dv + (p.s[-1] - p.s))
            if eid == edge_id:
                d = np.minimum(d, np.abs(p.s - station))
            w = _weight(d, flat, ramp)
            better = w > weight[eid]
            weight[eid][better] = w[better]
            target[eid][better] = z
    return {eid: base[eid] + weight[eid] * (target[eid] - base[eid]) for eid in base}


def solve_separations(
    graph: RoadGraph,
    profiles: Mapping[str, tuple[F64, F64, F64]],
    separations: Sequence[Separation],
    ground: Callable[[float, float], float],
    *,
    lift: float,
    deck_depth: float,
) -> tuple[dict[str, F64], tuple[SeparationResult, ...]]:
    """New z arrays for ``profiles`` (edge id -> (xy, s, z), vehicle roads and decks)
    so every separation has its headroom where it can, and the result per separation.
    ``ground(x, y)`` gives the height under a lower party that has no profile (a
    footpath, a railway). ``lift`` is the drape's height of the lower road above its
    profile."""
    edges = {e.id: e for e in graph.edges}
    profs = {
        eid: _Profile(xy, s, z.copy(), edges[eid].start, edges[eid].end, edges[eid].highway)
        for eid, (xy, s, z) in profiles.items()
        if eid in edges
    }
    adj: dict[str, list[str]] = {}
    for eid in sorted(profs):
        p = profs[eid]
        adj.setdefault(p.start, []).append(eid)
        adj.setdefault(p.end, []).append(eid)
    base = {eid: p.z.copy() for eid, p in profs.items()}

    active = [s for s in separations if s.upper in profs]
    up_station = [_station(profs[s.upper], s.x, s.y) for s in active]
    lo_station = [
        _station(profs[s.lower], s.x, s.y) if s.lower in profs else math.nan for s in active
    ]
    lo_ground = [ground(s.x, s.y) if s.lower not in profs else math.nan for s in active]
    raise_amt = [0.0] * len(active)
    cut_amt = [0.0] * len(active)
    reach_cache: dict[tuple[str, float, float], dict[str, float]] = {}

    def heights() -> dict[str, F64]:
        up_off = {eid: np.zeros_like(z) for eid, z in base.items()}
        down_off = {eid: np.zeros_like(z) for eid, z in base.items()}
        for k, sep in enumerate(active):
            for amount, edge_id, station, target in (
                (raise_amt[k], sep.upper, up_station[k], up_off),
                (-cut_amt[k], sep.lower, lo_station[k], down_off),
            ):
                if amount == 0.0 or edge_id not in profs:
                    continue
                grade = ramp_grade(profs[edge_id].highway)
                ramp = max(1.5 * abs(amount) / grade, 1.0)
                cutoff = sep.flat_m + 1.5 * MAX_BUMP_M / grade
                key = (edge_id, round(station, 6), round(cutoff, 6))
                dist = reach_cache.get(key)
                if dist is None:
                    dist = _dijkstra(profs, adj, edge_id, station, cutoff)
                    reach_cache[key] = dist
                for eid, p in profs.items():
                    du = dist.get(p.start, math.inf)
                    dv = dist.get(p.end, math.inf)
                    if eid != edge_id and min(du, dv) > sep.flat_m + ramp:
                        continue
                    d = np.minimum(du + p.s, dv + (p.s[-1] - p.s))
                    if eid == edge_id:
                        d = np.minimum(d, np.abs(p.s - station))
                    w = _weight(d, sep.flat_m, ramp) * amount
                    if amount > 0:
                        np.maximum(target[eid], w, out=target[eid])
                    else:
                        np.minimum(target[eid], w, out=target[eid])
        return {eid: base[eid] + up_off[eid] + down_off[eid] for eid in base}

    def measure(z: Mapping[str, F64], k: int) -> tuple[float, float]:
        sep = active[k]
        top = float(np.interp(up_station[k], profs[sep.upper].s, z[sep.upper]))
        if sep.lower in profs:
            low = float(np.interp(lo_station[k], profs[sep.lower].s, z[sep.lower])) + lift
        else:
            low = lo_ground[k]
        return top, low

    z = heights()
    for npass in range(MAX_PASSES):
        short_any = False
        for k, sep in enumerate(active):
            top, low = measure(z, k)
            need = low + sep.headroom_m + deck_depth - top
            if need <= TOLERANCE_M:
                continue
            short_any = True
            can_cut = sep.lower in profs
            share_other = npass >= SWITCH_PASS
            if sep.method == "raise" or not can_cut:
                take = need / 2.0 if share_other and can_cut else need
                raise_amt[k] = min(MAX_BUMP_M, raise_amt[k] + take)
                if share_other and can_cut:
                    cut_amt[k] = min(MAX_BUMP_M, cut_amt[k] + need / 2.0)
            else:
                take = need / 2.0 if share_other else need
                cut_amt[k] = min(MAX_BUMP_M, cut_amt[k] + take)
                if share_other:
                    raise_amt[k] = min(MAX_BUMP_M, raise_amt[k] + need / 2.0)
        if not short_any:
            break
        z = heights()

    results: list[SeparationResult] = []
    for k, sep in enumerate(active):
        top, low = measure(z, k)
        clearance = top - deck_depth - low
        results.append(
            SeparationResult(
                separation=sep,
                deck_top=top,
                lower_surface=low,
                clearance_m=clearance,
                raised_m=raise_amt[k],
                cut_m=cut_amt[k],
                met=clearance >= sep.headroom_m - TOLERANCE_M,
            )
        )
    return z, tuple(results)
