"""Where lines cross in plan without meeting: one detector for every stage that cares.

Two road edges that cross on the map without a shared node are either at different
heights (one on a bridge, the other under it) or a data error (a missing junction
node, a missing bridge tag). Lines that are not roads (railways, waterways) can pass
under a road bridge too. ``find_crossings`` lists every such crossing once; the bridge
rule (``roads.ground_shallow_bridges``), the grade separation planner
(``gradesep``), the drape (``_roaddrape``) and the findings (``analysis``) all use it.

Which party is above comes from the tags only (``vertical_rank``): twice the
``layer`` plus one for a bridge, minus one for a tunnel. A waterway without a bridge
tag ranks one below its layer (water runs in its bed). Equal ranks mean the data does
not say which is above: for two roads that is an at-grade crossing without a junction
node, listed by the findings, never turned into a junction silently.

Everything here is deterministic: crossings come out sorted, and the plan geometry is
pure float arithmetic on the input coordinates.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph, parse_layer

Point = tuple[float, float]
LineKind = Literal["rail", "water"]
PartyKind = Literal["road", "path", "rail", "water"]

GRID_M = 100.0
"""Cell size of the spatial index used to find candidate pairs."""

_NOT_TUNNEL = frozenset({"no", "building_passage"})


@dataclass(frozen=True)
class UnderLine:
    """A line that is not a road but can pass under a bridge: a railway or a waterway."""

    id: str
    kind: LineKind
    points: tuple[Point, ...]
    bridge: bool = False
    tunnel: bool = False
    layer: int = 0
    subtype: str = ""
    """The ``railway`` or ``waterway`` value (``rail``, ``abandoned``, ``drain``, ...)."""
    name: str | None = None


@dataclass(frozen=True)
class Crossing:
    """Edge ``a`` crosses ``b`` (another edge, or an ``UnderLine``) at (x, y).

    ``s_a`` and ``s_b`` are the arc lengths from the start of each to the crossing;
    ``angle_deg`` is the angle between them (0 to 90)."""

    a: str
    b: str
    b_is_edge: bool
    x: float
    y: float
    s_a: float
    s_b: float
    angle_deg: float


def edge_rank(edge: RoadEdge) -> int:
    """Vertical rank from the map data: 2 * layer, +1 on a bridge, -1 in a tunnel.
    A bridge the engine built as road (``mapped_bridge``) or a tunnel it built as a
    cutting (``mapped_tunnel``) keeps the rank its tags give it; a deck the engine
    invented (``invented_bridge``) does not raise the rank."""
    bridge = (edge.bridge and not edge.invented_bridge) or edge.mapped_bridge
    tunnel = edge.tunnel or edge.mapped_tunnel
    return 2 * edge.layer + (1 if bridge else 0) - (1 if tunnel else 0)


def line_rank(line: UnderLine) -> int:
    """Rank of a line: as ``edge_rank``; a waterway not on a bridge sits one lower."""
    if line.bridge:
        return 2 * line.layer + 1
    if line.tunnel or line.kind == "water":
        return 2 * line.layer - 1
    return 2 * line.layer


GONE_RAILWAYS = frozenset({"abandoned", "dismantled", "razed"})
"""``railway=*`` values of lines whose track is gone (often a path or farm track on the
old bed now): never a party beneath a road, so no deck or headroom is built for them
(docs/spikes/46). Disused lines keep their track and stay."""


def lines_from_raw(
    ways: Iterable[tuple[str, Sequence[str], Mapping[str, str]]],
    nodes: Mapping[str, tuple[float, float]],
    frame: LocalFrame,
) -> tuple[UnderLine, ...]:
    """Railways and waterways from raw ways ``(feature id, node refs, tags)``, projected
    to local metres. Tag values are data (rule 10)."""
    out: list[UnderLine] = []
    for fid, refs, tags in sorted(ways, key=lambda w: w[0]):
        pts = [frame.to_local(*nodes[r]) for r in refs if r in nodes]
        pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]
        if len(pts) < 2:
            continue
        rail = tags.get("railway")
        if rail in GONE_RAILWAYS:
            continue  # no track left: nothing passes beneath a road there
        kind: LineKind = "rail" if rail else "water"
        out.append(
            UnderLine(
                id=fid,
                kind=kind,
                points=tuple(pts),
                bridge=tags.get("bridge", "no") != "no",
                tunnel=tags.get("tunnel", "no") not in _NOT_TUNNEL,
                layer=parse_layer(tags.get("layer")),
                subtype=rail or tags.get("waterway", ""),
                name=tags.get("name"),
            )
        )
    return tuple(out)


def _bbox(points: Sequence[Point]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _cells(points: Sequence[Point], cell: float) -> Iterable[tuple[int, int]]:
    x0, y0, x1, y1 = _bbox(points)
    for cx in range(math.floor(x0 / cell), math.floor(x1 / cell) + 1):
        for cy in range(math.floor(y0 / cell), math.floor(y1 / cell) + 1):
            yield cx, cy


def _stations(points: Sequence[Point]) -> list[float]:
    out = [0.0]
    for a, b in itertools.pairwise(points):
        out.append(out[-1] + math.dist(a, b))
    return out


_ARRAY_TEST_SEGMENTS = 64
"""From this many points in ``q`` the box test over arrays pays."""


def polyline_crossings(
    p: Sequence[Point], q: Sequence[Point]
) -> list[tuple[float, float, float, float, float]]:
    """Every point where polyline ``p`` crosses or touches ``q``:
    (x, y, station on p, station on q, angle in degrees 0..90). Collinear overlaps are
    ignored. A point found twice (at a shared vertex) is reported once.

    The segment pairs whose boxes do not meet are passed over by one array test; the
    rest are measured in the order and with the arithmetic of the loop over every pair
    (``_polyline_crossings_py``), so the points and their order are the same."""
    if len(p) < 2 or len(q) < 2:
        return []
    if len(q) < _ARRAY_TEST_SEGMENTS:
        return _polyline_crossings_py(p, q)  # few pairs: the plain loop is quicker
    pa = np.asarray(p, dtype=np.float64)
    qa = np.asarray(q, dtype=np.float64)
    if (
        pa.ndim != 2
        or qa.ndim != 2
        or pa.shape[1] < 2
        or qa.shape[1] < 2
        or not np.isfinite(pa[:, :2]).all()
        or not np.isfinite(qa[:, :2]).all()
    ):
        return _polyline_crossings_py(p, q)
    q_lo_x = np.minimum(qa[:-1, 0], qa[1:, 0])
    q_hi_x = np.maximum(qa[:-1, 0], qa[1:, 0])
    q_lo_y = np.minimum(qa[:-1, 1], qa[1:, 1])
    q_hi_y = np.maximum(qa[:-1, 1], qa[1:, 1])
    # The stations are measured at the first crossing found (most pairs of lines have
    # none): the same sums whenever they are made.
    sp: list[float] = []
    sq: list[float] = []
    out: list[tuple[float, float, float, float, float]] = []
    eps = 1e-9
    for i, (a0, a1) in enumerate(itertools.pairwise(p)):
        rx, ry = a1[0] - a0[0], a1[1] - a0[1]
        ax0, ax1 = min(a0[0], a1[0]), max(a0[0], a1[0])
        ay0, ay1 = min(a0[1], a1[1]), max(a0[1], a1[1])
        meet = ~((q_hi_x < ax0) | (q_lo_x > ax1) | (q_hi_y < ay0) | (q_lo_y > ay1))
        for j in np.flatnonzero(meet).tolist():
            b0, b1 = q[j], q[j + 1]
            sx, sy = b1[0] - b0[0], b1[1] - b0[1]
            den = rx * sy - ry * sx
            if abs(den) < 1e-12:
                continue
            qx, qy = b0[0] - a0[0], b0[1] - a0[1]
            t = (qx * sy - qy * sx) / den
            u = (qx * ry - qy * rx) / den
            if not (-eps <= t <= 1 + eps and -eps <= u <= 1 + eps):
                continue
            t = min(max(t, 0.0), 1.0)
            u = min(max(u, 0.0), 1.0)
            la, lb = math.hypot(rx, ry), math.hypot(sx, sy)
            cos = abs(rx * sx + ry * sy) / (la * lb) if la > 0 and lb > 0 else 1.0
            angle = math.degrees(math.acos(min(1.0, cos)))
            x, y = a0[0] + t * rx, a0[1] + t * ry
            if not sp:
                sp, sq = _stations(p), _stations(q)
            hit = (x, y, sp[i] + t * la, sq[j] + u * lb, angle)
            if any(math.hypot(x - o[0], y - o[1]) < 1e-6 for o in out):
                continue
            out.append(hit)
    return out


def _polyline_crossings_py(
    p: Sequence[Point], q: Sequence[Point]
) -> list[tuple[float, float, float, float, float]]:
    """``polyline_crossings`` over every pair of segments: the reference."""
    sp, sq = _stations(p), _stations(q)
    out: list[tuple[float, float, float, float, float]] = []
    eps = 1e-9
    for i, (a0, a1) in enumerate(itertools.pairwise(p)):
        rx, ry = a1[0] - a0[0], a1[1] - a0[1]
        ax0, ax1 = min(a0[0], a1[0]), max(a0[0], a1[0])
        ay0, ay1 = min(a0[1], a1[1]), max(a0[1], a1[1])
        for j, (b0, b1) in enumerate(itertools.pairwise(q)):
            if max(b0[0], b1[0]) < ax0 or min(b0[0], b1[0]) > ax1:
                continue
            if max(b0[1], b1[1]) < ay0 or min(b0[1], b1[1]) > ay1:
                continue
            sx, sy = b1[0] - b0[0], b1[1] - b0[1]
            den = rx * sy - ry * sx
            if abs(den) < 1e-12:
                continue
            qx, qy = b0[0] - a0[0], b0[1] - a0[1]
            t = (qx * sy - qy * sx) / den
            u = (qx * ry - qy * rx) / den
            if not (-eps <= t <= 1 + eps and -eps <= u <= 1 + eps):
                continue
            t = min(max(t, 0.0), 1.0)
            u = min(max(u, 0.0), 1.0)
            la, lb = math.hypot(rx, ry), math.hypot(sx, sy)
            cos = abs(rx * sx + ry * sy) / (la * lb) if la > 0 and lb > 0 else 1.0
            angle = math.degrees(math.acos(min(1.0, cos)))
            x, y = a0[0] + t * rx, a0[1] + t * ry
            hit = (x, y, sp[i] + t * la, sq[j] + u * lb, angle)
            if any(math.hypot(x - o[0], y - o[1]) < 1e-6 for o in out):
                continue
            out.append(hit)
    return out


def find_crossings(
    graph: RoadGraph,
    lines: Sequence[UnderLine] = (),
    *,
    edges: Iterable[str] | None = None,
    edge_pairs: bool = True,
) -> tuple[Crossing, ...]:
    """Every crossing in plan between two edges of ``graph`` that share no node, and
    between an edge and a line. ``edges`` limits the ``a`` side to those edge ids
    (both sides of an edge pair still come from the whole graph). Each edge pair is
    listed once, with ``a`` the smaller id; sorted by (a, b, s_a). ``edge_pairs=False``:
    the crossings with the lines alone (those of the full answer, in its order)."""
    keep = None if edges is None else set(edges)
    index: dict[tuple[int, int], list[int]] = {}
    all_edges = graph.edges
    pair_edges = all_edges if edge_pairs else ()
    for k, e in enumerate(pair_edges):
        for c in _cells(e.points, GRID_M):
            index.setdefault(c, []).append(k)
    out: list[Crossing] = []
    seen: set[tuple[int, int]] = set()
    for k, e in enumerate(pair_edges):
        cand: set[int] = set()
        for c in _cells(e.points, GRID_M):
            cand.update(index.get(c, ()))
        for m in sorted(cand):
            if m <= k:
                continue
            o = all_edges[m]
            if keep is not None and e.id not in keep and o.id not in keep:
                continue
            if {e.start, e.end} & {o.start, o.end}:
                continue
            if (k, m) in seen:
                continue
            seen.add((k, m))
            for x, y, sa, sb, ang in polyline_crossings(e.points, o.points):
                out.append(Crossing(e.id, o.id, True, x, y, sa, sb, ang))
    line_index: dict[tuple[int, int], list[int]] = {}
    for k, line in enumerate(lines):
        for c in _cells(line.points, GRID_M):
            line_index.setdefault(c, []).append(k)
    for e in all_edges:
        if keep is not None and e.id not in keep:
            continue
        cand = set()
        for c in _cells(e.points, GRID_M):
            cand.update(line_index.get(c, ()))
        for m in sorted(cand):
            line = lines[m]
            for x, y, sa, sb, ang in polyline_crossings(e.points, line.points):
                out.append(Crossing(e.id, line.id, False, x, y, sa, sb, ang))
    out.sort(key=lambda c: (c.a, c.b, c.s_a))
    return tuple(out)


def point_at(points: Sequence[Point], station: float) -> Point:
    """The point at arc length ``station`` along a polyline (clamped)."""
    acc = 0.0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        if acc + seg >= station and seg > 0:
            t = (station - acc) / seg
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        acc += seg
    return points[-1]


def split_polyline(points: Sequence[Point], stations: Sequence[float]) -> list[tuple[Point, ...]]:
    """The polyline cut at increasing ``stations`` (strictly inside it) into
    ``len(stations) + 1`` pieces; neighbouring pieces share their cut point."""
    pieces: list[tuple[Point, ...]] = []
    cur: list[Point] = [points[0]]
    acc = 0.0
    cuts = list(stations)
    ci = 0
    for a, b in itertools.pairwise(points):
        seg = math.dist(a, b)
        while ci < len(cuts) and cuts[ci] <= acc + seg and seg > 0:
            t = (cuts[ci] - acc) / seg
            p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            if p != cur[-1]:
                cur.append(p)
            pieces.append(tuple(cur))
            cur = [p]
            ci += 1
        if b != cur[-1]:
            cur.append(b)
        acc += seg
    pieces.append(tuple(cur))
    return pieces
