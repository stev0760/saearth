"""Turn compiled path tables (stock or ours) back into the compiler's input graph.

Used to validate the compiler against the stock files: decompile, compile, compare.
A path node becomes a graph node when its degree is not 2, when it carries traffic
lights, when the lane counts (or, for peds, the crossing flags) change across it, or
when its flags word or width differs from the run of nodes before it. All other
nodes become polyline points. Graph nodes and edges carry the raw flags and widths,
so a compile with ``resample=False`` reproduces them exactly.

Node ids are ``area << 16 | node``.
"""

from __future__ import annotations

from collections.abc import Mapping

from saearth.generate import _pathformat as fmt
from saearth.generate._pathformat import AreaFile
from saearth.generate.pathnodes import (
    Crossing,
    GraphNode,
    PathGraph,
    PedEdge,
    PedGraph,
    Point3,
    RoadGraph,
    VehicleEdge,
)

Key = tuple[int, int]
_LANE_WIDTH_M = 3.5


def node_id(key: Key) -> int:
    return key[0] << 16 | key[1]


def decompile(areas: Mapping[int, AreaFile]) -> PathGraph:
    nbrs: dict[Key, list[Key]] = {}
    lanes: dict[tuple[Key, Key], int] = {}  # (link end a, end b) -> lanes travelling toward b
    signals: set[Key] = set()
    lit: dict[tuple[Key, Key], int] = {}  # (far end, lit end) of a lit link -> phase
    crossing: dict[frozenset[Key], int] = {}
    for area_id in sorted(areas):
        area = areas[area_id]
        for nid in range(len(area.nodes)):
            me = (area_id, nid)
            found: list[Key] = []
            for j in area.link_range(nid):
                other = area.links[j]
                if other not in found:
                    found.append(other)
                if area.is_vehicle(nid):
                    narea, nnavi = fmt.unpack_navi_link(area.navi_links[j])
                    navi = areas[narea].navi[nnavi]
                    owner = (navi.area, navi.node)
                    if owner not in (me, other):  # two stock navi nodes serve two edges
                        owner = min(me, other)
                    far = other if owner == me else me
                    lanes[(far, owner)] = navi.left_lanes
                    lanes[(owner, far)] = navi.right_lanes
                    if navi.light_behaviour:
                        target = owner if navi.light_toward_owner else far
                        signals.add(target)
                        lit[(owner if target == far else far, target)] = navi.light_behaviour
                else:
                    pair = frozenset((me, other))
                    crossing[pair] = crossing.get(pair, 0) | area.junctions[j]
            nbrs[me] = sorted(found)

    def rec(k: Key) -> fmt.NodeRecord:
        return areas[k[0]].nodes[k[1]]

    def is_vehicle(k: Key) -> bool:
        return areas[k[0]].is_vehicle(k[1])

    def attr(k: Key) -> tuple[int, int]:
        r = rec(k)
        return r.flags & ~fmt.LINK_COUNT_MASK, r.width

    def through_ok(k: Key) -> bool:
        p, q = nbrs[k]
        if is_vehicle(k):
            return lanes[(p, k)] == lanes[(k, q)] and lanes[(k, p)] == lanes[(q, k)]
        return crossing[frozenset((p, k))] == crossing[frozenset((k, q))]

    graph_nodes = {k for k in nbrs if len(nbrs[k]) != 2 or k in signals or not through_ok(k)}
    visited: set[frozenset[Key]] = set()
    chains: list[list[Key]] = []

    def trace(start: Key) -> None:
        for first in nbrs[start]:
            if frozenset((start, first)) in visited:
                continue
            chain, prev, cur = [start], start, first
            visited.add(frozenset((start, first)))
            while cur not in graph_nodes:
                chain.append(cur)
                p, q = nbrs[cur]
                nxt = q if p == prev else p
                visited.add(frozenset((cur, nxt)))
                prev, cur = cur, nxt
            chain.append(cur)
            chains.append(chain)

    for k in sorted(graph_nodes):
        trace(k)
    for k in sorted(nbrs):  # pure cycles of degree-2 nodes
        if any(frozenset((k, n)) not in visited for n in nbrs[k]):
            graph_nodes.add(k)
            trace(k)

    # split chains where the interior flags or width change
    edges_chains: list[list[Key]] = []
    for chain in chains:
        seg = [chain[0]]
        seg_attr: tuple[int, int] | None = None
        for k in chain[1:-1]:
            if seg_attr is None or attr(k) == seg_attr:
                seg_attr = seg_attr or attr(k)
                seg.append(k)
                continue
            graph_nodes.add(k)
            seg.append(k)
            edges_chains.append(seg)
            seg, seg_attr = [k], None
        seg.append(chain[-1])
        edges_chains.append(seg)

    def point(k: Key) -> Point3:
        r = rec(k)
        return (r.x / 8, r.y / 8, r.z / 8)

    vnodes: dict[int, GraphNode] = {}
    pnodes: dict[int, GraphNode] = {}
    for k in sorted(graph_nodes):
        x, y, z = point(k)
        flags, width = attr(k)
        gn = GraphNode(x, y, z, raw_flags=flags, raw_width=width)
        (vnodes if is_vehicle(k) else pnodes)[node_id(k)] = gn

    vedges: list[VehicleEdge] = []
    pedges: list[PedEdge] = []
    for ch in edges_chains:
        a, b, interior = ch[0], ch[-1], ch[1:-1]
        src = interior[0] if interior else a
        flags, width = attr(src)
        raw = flags if interior else None
        traffic = (flags & fmt.TRAFFIC_MASK) >> fmt.TRAFFIC_SHIFT
        spawn = (flags & fmt.SPAWN_MASK) >> fmt.SPAWN_SHIFT
        pts = tuple(point(k) for k in interior)
        if is_vehicle(a):
            fwd, bwd = lanes[(a, ch[1])], lanes[(ch[1], a)]
            vedges.append(
                VehicleEdge(
                    a=node_id(a),
                    b=node_id(b),
                    points=pts,
                    lanes_forward=fwd,
                    lanes_backward=bwd,
                    width=(fwd + bwd) * _LANE_WIDTH_M + width / 8,
                    median=width / 8 if interior else 0.0,
                    traffic_level=traffic,
                    highway=bool(flags & fmt.FLAG_HIGHWAY),
                    spawn_probability=spawn,
                    boats=bool(flags & fmt.FLAG_BOATS),
                    roadblocks=bool(flags & fmt.FLAG_ROADBLOCKS),
                    raw_flags=raw,
                    light_a=(ch[1], a) in lit,
                    light_b=(ch[-2], b) in lit,
                    phase_a=lit.get((ch[1], a)),
                    phase_b=lit.get((ch[-2], b)),
                )
            )
        else:
            pedges.append(
                PedEdge(
                    a=node_id(a),
                    b=node_id(b),
                    points=pts,
                    width=width / 8,
                    traffic_level=traffic,
                    spawn_probability=spawn,
                    crossing=Crossing(crossing[frozenset((a, ch[1]))]),
                    raw_flags=raw,
                )
            )
    return PathGraph(RoadGraph(vnodes, vedges), PedGraph(pnodes, pedges))
