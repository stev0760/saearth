"""One surface for each junction: the heights every road piece takes near a junction.
Used by ``_roadmesh.surface_pieces`` (docs/spikes/22-junction-mouths.md).

Each road piece is level across on its own profile (``_roaddrape``). Where a side road
meets a main road that climbs, the two level surfaces cannot agree: the side road's
ribbon end, its junction fill and, where a short edge caps its setback, the part of its
ribbon that lies over the main carriageway stand above or below the main road by its
grade times the side road's half width. That left lips of 0.2 to 0.5 m at junction
mouths, and grass verges that started from the higher surface stood over the lower one.

The rule: at a junction with a through road (two branches continuing each other within
``THROUGH_MAX_DEG``, the strongest such pair), the junction surface is the through
road's own surface: its profile height at the nearest point of its centreline, level
across it. Every road surface vertex on the junction fill (within the farthest ribbon
set-back plus ``CORE_MARGIN_M`` of the node) and on the through carriageway takes that
height; beyond the fill and the through road's kerb it eases back to its own height on a
smoothstep over ``BLEND_M``. A side road keeps its own climb away from the main road
(grading gives it a landing across the main carriageway); only what lies on the main
road is set to it. The through road keeps its heights
(its surface is the junction surface); the side roads tilt across to match the main
road's grade where they meet it.

The pieces that take part are those of the roads meeting there: ribbons of edges ending
at a node connected to the junction within its zone plus ``REACH_MARGIN_M``, and the
fills of those nodes. The new height is a function of position and own height, so two
of them that share a vertex keep sharing it; a road passing over or under without
meeting the junction keeps its own. Junctions with a bridge or tunnel among those pieces
and junctions with no through road keep their heights.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import BRANCH_M, EdgeProfile, outward
from saearth.model.roadgraph import RoadEdge, RoadGraph

F64 = NDArray[np.float64]

THROUGH_MAX_DEG = 45.0
"""Own choice: two branches continue each other through a junction when they turn by
less than this."""
CORE_MARGIN_M = 1.0
"""The core reaches this far beyond the farthest ribbon set-back at the junction."""
BLEND_M = 6.0
"""Own choice: beyond the junction fill and the through road's kerb the junction
surface eases back to each road's own height over this distance (a smoothstep). Short,
so it stays inside the junction area: grading gives a side street a landing at the
junction height across the main carriageway (``_roadgrade.correct_strokes``), so what is
left to ease out is the main road's grade across the side street, a few centimetres to a
few decimetres."""
CORE_CAP_M = 2.0
"""The core and its ease reach at most the widest road there plus this from the node
(the ride detector's junction area, ``roadride.JUNCTION_CLEAR_M``). Between roads leaving at an
acute angle the fill reaches further; there the two roads are aligned by grading
(``_roadgrade.align_overlaps``), and a surface tilted across a long fork would ride
worse than the overlap it removes."""
REACH_MARGIN_M = 50.0
"""Pieces take part in a junction's surface when their edge ends at a node connected to
the junction within its blend zone plus this (the farthest ribbon set-back, 40 m, plus
half a road), so every piece with a vertex in the zone is found and two pieces that
share a vertex never part. Roads that pass the junction without meeting it near there
(over or under it) keep their own heights. A junction with a bridge or tunnel edge
among those pieces keeps its heights (a deck keeps its own straight profile)."""


@dataclass(frozen=True, eq=False)
class _Zone:
    node: str
    x: float
    y: float
    core: float
    """Radius around the node of the full junction surface (the junction fill)."""
    half: float
    """Half width of the through road plus ``CORE_MARGIN_M``: the full junction surface
    reaches this far from its centreline."""
    blend: float
    radial: float
    """Length of the ease beyond the fill along the roads (``RADIAL_SHARE``)."""
    line: F64
    """(k, 3) the through road's centreline and profile heights near the junction."""
    owners: frozenset[str] = frozenset()
    """Pieces that take part: edge IDs (ribbons) and ``node:<id>`` (junction fills)."""

    def weight(self, x: F64, y: F64, lateral: F64) -> F64:
        """1 on the junction fill or the through carriageway near it, easing to 0 over
        ``blend`` beyond both."""
        d = np.hypot(x - self.x, y - self.y)
        t = np.clip((d - self.core) / self.radial, 0.0, 1.0)
        u = np.clip((lateral - self.half) / self.blend, 0.0, 1.0)
        out: F64 = (1.0 - t * t * (3.0 - 2.0 * t)) * (1.0 - u * u * (3.0 - 2.0 * u))
        return out

    def height(self, x: F64, y: F64) -> tuple[F64, F64]:
        """The through road's profile height at the nearest point of its centreline,
        and the distance to it."""
        a = self.line[:-1]
        b = self.line[1:]
        ab = b[:, :2] - a[:, :2]
        ll = np.maximum((ab**2).sum(axis=1), 1e-12)
        px = x[:, None] - a[None, :, 0]
        py = y[:, None] - a[None, :, 1]
        t = np.clip((px * ab[None, :, 0] + py * ab[None, :, 1]) / ll[None, :], 0.0, 1.0)
        qx = a[None, :, 0] + t * ab[None, :, 0]
        qy = a[None, :, 1] + t * ab[None, :, 1]
        dist = (x[:, None] - qx) ** 2 + (y[:, None] - qy) ** 2
        k = np.argmin(dist, axis=1)
        rows = np.arange(x.size)
        tk = t[rows, k]
        out: F64 = a[k, 2] + tk * (b[k, 2] - a[k, 2])
        lat: F64 = np.sqrt(dist[rows, k])
        return out, lat


@dataclass(frozen=True, eq=False)
class JunctionBlend:
    zones: tuple[_Zone, ...] = ()
    circles: F64 = field(default_factory=lambda: np.zeros((0, 3)))
    """(n, 3) x, y and outer radius of each zone."""
    by_owner: Mapping[str, tuple[int, ...]] = field(default_factory=dict)

    def _near(self, xy: F64) -> NDArray[np.int64]:
        c = self.circles
        lo, hi = xy.min(axis=0), xy.max(axis=0)
        return np.flatnonzero(
            (c[:, 0] + c[:, 2] >= lo[0])
            & (c[:, 0] - c[:, 2] <= hi[0])
            & (c[:, 1] + c[:, 2] >= lo[1])
            & (c[:, 1] - c[:, 2] <= hi[1])
        )

    def inside(self, xy: F64) -> NDArray[np.bool_]:
        """Points within some zone's blend radius (ribbons keep every station there)."""
        out = np.zeros(xy.shape[0], dtype=bool)
        if self.circles.shape[0] == 0 or xy.shape[0] == 0:
            return out
        for i in self._near(xy):
            x, y, r = self.circles[int(i)]
            out |= np.hypot(xy[:, 0] - x, xy[:, 1] - y) <= r
        return out

    def apply(self, owner: str, xy: F64, z: F64) -> F64:
        """Heights ``z`` (road height without lift) at points ``xy`` of a piece owned by
        ``owner`` (an edge ID or ``node:<id>``), with the junction surfaces it takes
        part in blended in."""
        idx = self.by_owner.get(owner, ())
        if z.size == 0 or not idx:
            return z
        x, y = xy[:, 0], xy[:, 1]
        num = np.zeros_like(z)
        den = np.zeros_like(z)
        for i in idx:
            zone = self.zones[i]
            near = np.hypot(x - zone.x, y - zone.y) < zone.core + zone.radial
            if not near.any():
                continue
            target = z.copy()
            lateral = np.full(z.shape, np.inf)
            target[near], lateral[near] = zone.height(x[near], y[near])
            w = np.where(near, zone.weight(x, y, lateral), 0.0)
            num += w * (target - z)
            den += w
        out: F64 = z + num / np.maximum(den, 1.0)
        return out


def _rank(edge: RoadEdge, rank_of: Mapping[str, int]) -> int:
    return rank_of.get(edge.highway.removesuffix("_link"), len(rank_of))


def build_blend(
    graph: RoadGraph,
    edges: Mapping[str, RoadEdge],
    profiles: Mapping[str, EdgeProfile],
    at_node: Mapping[str, Sequence[tuple[str, bool]]],
    setbacks: Mapping[tuple[str, bool], float],
    fills: frozenset[str],
    rank_order: Sequence[str],
) -> JunctionBlend:
    """The junction zones of the meshed edges. ``at_node``: node -> (edge, at start)
    ends; ``setbacks``: ribbon set-back per end; ``fills``: nodes that have a junction
    fill piece."""
    rank_of = {name: i for i, name in enumerate(rank_order)}
    pos = {n: (graph.node(n).x, graph.node(n).y) for n in at_node}

    limit = -math.cos(math.radians(THROUGH_MAX_DEG))
    zones: list[_Zone] = []
    for node in sorted(fills):
        ends = list(at_node[node])
        if any(profiles[eid].kind != "graded" for eid, _ in ends):
            continue
        dirs = {
            end: outward(profiles[end[0]].xy, profiles[end[0]].s, end[1], BRANCH_M) for end in ends
        }
        best: tuple[int, float, float, tuple[str, bool], tuple[str, bool]] | None = None
        for i, a in enumerate(ends):
            for b in ends[i + 1 :]:
                if a[0] == b[0] or float(np.dot(dirs[a], dirs[b])) > limit:
                    continue
                ea, eb = edges[a[0]], edges[b[0]]
                key = (
                    max(_rank(ea, rank_of), _rank(eb, rank_of)),
                    -min(ea.width_m, eb.width_m),
                    float(np.dot(dirs[a], dirs[b])),
                    a,
                    b,
                )
                if best is None or key < best:
                    best = key
        if best is None:
            continue
        widest = max(edges[eid].width_m for eid, _ in ends)
        if max(setbacks.get(end, 0.0) for end in ends) > widest + CORE_CAP_M:
            # An acute fork: the roads run side by side well beyond the junction area;
            # grading aligns them there (``align_overlaps``), a tilted surface would not.
            continue
        core = min(
            max(setbacks.get(end, 0.0) for end in ends) + CORE_MARGIN_M,
            widest + CORE_CAP_M - BLEND_M,
        )
        half = min(edges[best[3][0]].width_m, edges[best[4][0]].width_m) / 2.0 + CORE_MARGIN_M
        line = _through_line(profiles, best[3], best[4], core + BLEND_M + REACH_MARGIN_M)
        blend = BLEND_M
        radial = BLEND_M
        reach = core + radial
        x0, y0 = pos[node]
        # Nodes whose pieces can reach into the zone, connected through it.
        seen = {node}
        todo = [node]
        bad = False
        while todo:
            n = todo.pop()
            for eid, _at in at_node.get(n, ()):
                e = edges[eid]
                if profiles[eid].kind != "graded":
                    bad = True
                other = e.end if e.start == n else e.start
                if other in seen or other not in pos:
                    continue
                ox, oy = pos[other]
                if math.hypot(ox - x0, oy - y0) <= reach + REACH_MARGIN_M:
                    seen.add(other)
                    todo.append(other)
        if bad:
            continue
        owners = {f"node:{n}" for n in seen}
        for n in seen:
            owners |= {eid for eid, _ in at_node.get(n, ())}
        zones.append(_Zone(node, x0, y0, core, half, blend, radial, line, frozenset(owners)))
    circles = np.array([(z.x, z.y, z.core + z.radial) for z in zones], dtype=np.float64)
    by_owner: dict[str, list[int]] = {}
    for i, zone in enumerate(zones):
        for owner in sorted(zone.owners):
            by_owner.setdefault(owner, []).append(i)
    return JunctionBlend(
        tuple(zones), circles.reshape(-1, 3), {k: tuple(v) for k, v in by_owner.items()}
    )


def _through_line(
    profiles: Mapping[str, EdgeProfile], a: tuple[str, bool], b: tuple[str, bool], reach: float
) -> F64:
    """Centreline with heights of the through pair: branch ``a`` walked in to the node,
    then branch ``b`` out, each cut ``reach`` from the node."""

    def out_from_node(end: tuple[str, bool]) -> F64:
        p = profiles[end[0]]
        pts = np.column_stack([p.xy, p.z])
        s = p.s if end[1] else p.s[-1] - p.s
        if not end[1]:
            pts, s = pts[::-1], s[::-1]
        keep = s <= reach
        keep[: min(2, keep.size)] = True
        out: F64 = pts[keep]
        return out

    pa = out_from_node(a)[::-1]
    pb = out_from_node(b)
    return np.asarray(np.concatenate([pa, pb[1:]]), dtype=np.float64)
