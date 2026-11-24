"""Roads stage: graph clean-up, terrain grading and road surface geometry.

Clean-up rules are separate functions, each returning the new graph and a
``CleanupStep`` that lists everything it removed or changed, so nothing disappears
silently. ``clean_graph`` runs them in order. Rules that are about traffic act on the
vehicle network only: "dropping an edge from the vehicle network" deletes a
vehicle-only edge and turns a shared (``both``) edge into a pedestrian edge, which is
recorded as a demotion.

Sources cited per rule:
- [BNG] docs/research/beamng-earth-notes.md (BeamNG.Earth), section and constant named.
- [BIS] docs/research/brick-island-notes.md (Brick Island Stories), section named.

Grading (``grade_terrain``) is implemented in ``_roadgrade``, sinking the ground under
the road surface in ``_roadsink`` and geometry (``build_road_meshes``) in ``_roadmesh``;
see their docstrings for the method.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roadgrade import (
    GRADE_SIGMA_M,
    EdgeProfile,
    GradeResult,
    GridSpec,
    grade,
    sample_bilinear,
    sample_triangles,
)
from saearth.generate._roadmesh import (
    DECK_DEPTH_M,
    ROAD_LIFT_M,
    SKIRT_DEPTH_M,
    RoadMeshes,
    RoadTileMesh,
    build,
    surface_pieces,
    surface_triangles,
)
from saearth.generate._roadsink import sink
from saearth.model.coords import CORE_HALF_M, TILE_M
from saearth.model.roadgraph import (
    CLASS_DEFAULTS,
    RoadEdge,
    RoadGraph,
    RoadNode,
    polyline_length,
    reversed_edge,
)

__all__ = [
    "DECK_DEPTH_M",
    "GRADE_SIGMA_M",
    "ROAD_CLEARANCE_M",
    "ROAD_LIFT_M",
    "SKIRT_DEPTH_M",
    "CleanResult",
    "CleanupStep",
    "EdgeProfile",
    "GradeResult",
    "RoadMeshes",
    "RoadTileMesh",
    "build_road_meshes",
    "clean_graph",
    "drop_plazas",
    "edge_counts",
    "grade_terrain",
    "keep_largest_component",
    "merge_close_junctions",
    "split_carriageways",
    "surface_clearance",
    "terrain_height",
    "trim_dead_ends",
]

MERGE_M = 3.0
"""[BNG 3.3] ``MERGE_M``: junction nodes this close are one junction. [BIS 3.3] also
merged nodes closer than 3 m."""
CONNECTOR_WIDTHS = 1.0
"""[BNG 3.3] ``CONNECTOR_WIDTHS``: a connector no longer than this times the wider
road's width joins two nodes into one junction."""
MAX_JUNCTION_SPAN_M = 30.0
"""Own guard: a merged junction never spans more than this, so chains of connectors
cannot collapse a whole cluster of streets."""
PLAZA_MIN_M = 9.0
"""[BIS 3.4] dropped car links wider than 9 m (forecourts, car parks). Used here only as
a floor: see ``drop_plazas``."""
PLAZA_CLASS_FACTOR = 2.0
"""Own choice: a mapped width more than twice the class default is a plaza."""
SPLIT_ROAD_MAX_M = 40.0
"""[BIS 3.4] two short chains (under 40 m) between the same two junctions are a road
split round an obstacle and become one-way each, keeping to the driving side."""
DIVIDED_PAIR_M = 40.0
"""Own choice: opposite one-way halves of a dual carriageway lie within this distance."""
DEAD_END_MIN_M = 30.0
"""Own choice. [BIS 3.4] cut every dead end back to the nearest junction (traffic turned
round on the spot); here only stubs shorter than this are cut, longer cul-de-sacs are
real streets. [BNG 3.6] used 15 m as its short-approach limit."""


@dataclass(frozen=True)
class CleanupStep:
    rule: str
    removed: tuple[tuple[str, str], ...] = ()
    """(edge id, reason): edges deleted from the graph."""
    demoted: tuple[tuple[str, str], ...] = ()
    """(edge id, reason): shared edges now pedestrian only."""
    merged: tuple[tuple[str, str], ...] = ()
    """(node id, merged into node id)."""
    changed: tuple[tuple[str, str], ...] = ()
    """(edge id, what changed)."""
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class CleanResult:
    graph: RoadGraph
    steps: tuple[CleanupStep, ...]


def edge_counts(graph: RoadGraph) -> tuple[int, int]:
    """(vehicle edges, pedestrian edges); a shared edge counts in both."""
    vehicle = sum(1 for e in graph.edges if e.for_vehicles)
    pedestrian = sum(1 for e in graph.edges if e.for_pedestrians)
    return vehicle, pedestrian


def _vehicle_degree(graph: RoadGraph) -> dict[str, int]:
    deg = {n.id: 0 for n in graph.nodes}
    for e in graph.edges:
        if e.for_vehicles:
            deg[e.start] += 1
            deg[e.end] += 1
    return deg


def _vehicle_adjacency(graph: RoadGraph) -> dict[str, list[RoadEdge]]:
    adj: dict[str, list[RoadEdge]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        if e.for_vehicles:
            adj[e.start].append(e)
            adj[e.end].append(e)
    return adj


def _drop_from_vehicles(
    graph: RoadGraph, drop: dict[str, str]
) -> tuple[RoadGraph, list[tuple[str, str]], list[tuple[str, str]]]:
    """Remove the vehicle use of edges in ``drop`` (edge id -> reason)."""
    removed: list[tuple[str, str]] = []
    demoted: list[tuple[str, str]] = []
    out: list[RoadEdge] = []
    for e in graph.edges:
        reason = drop.get(e.id)
        if reason is None:
            out.append(e)
        elif e.mode == "both":
            demoted.append((e.id, reason))
            out.append(replace(e, mode="pedestrian", oneway=False))
        else:
            removed.append((e.id, reason))
    return graph.with_edges(out), removed, demoted


# --------------------------------------------------------------------------------------
# Rule 1: merge junction nodes
# --------------------------------------------------------------------------------------


def merge_close_junctions(
    graph: RoadGraph,
    *,
    merge_m: float = MERGE_M,
    connector_widths: float = CONNECTOR_WIDTHS,
    max_span_m: float = MAX_JUNCTION_SPAN_M,
) -> tuple[RoadGraph, CleanupStep]:
    """Merge vehicle junctions (3+ vehicle edges) closer than ``merge_m`` or joined by a
    connector no longer than ``connector_widths`` times the widest other road there.
    [BNG 3.3, Fells Point offset junctions; BIS 3.3 nodes closer than 3 m merge]

    Guards: only at-grade nodes on a shared layer merge (never across a bridge or a
    tunnel, never with a road passing above or below), connectors are at-grade and not
    part of a roundabout, boundary nodes never move, and a merged junction spans at most
    ``max_span_m``. Parallel edges are never de-duplicated, so the halves of a dual
    carriageway stay two separate one-way edges. The merged node takes the smallest
    member ID and the members' mean position; edge ends are moved onto it, connectors
    inside it are removed.
    """
    adj = _vehicle_adjacency(graph)
    layers: dict[str, frozenset[int]] = {}
    for node_id, es in adj.items():
        layers[node_id] = frozenset(e.layer for e in es if not (e.bridge or e.tunnel))
    junction = {
        n.id for n in graph.nodes if len(adj[n.id]) >= 3 and not n.boundary and layers[n.id]
    }

    candidates: list[tuple[float, str, str, str]] = []
    cell: dict[tuple[int, int], list[RoadNode]] = {}
    for n in graph.nodes:
        if n.id in junction:
            cell.setdefault((math.floor(n.x / merge_m), math.floor(n.y / merge_m)), []).append(n)
    for (cx, cy), bucket in sorted(cell.items()):
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for a in bucket:
                    for b in cell.get((cx + dx, cy + dy), []):
                        if a.id < b.id and layers[a.id] & layers[b.id]:
                            d = math.hypot(a.x - b.x, a.y - b.y)
                            if d <= merge_m:
                                candidates.append((d, a.id, b.id, "within merge distance"))
    for e in graph.edges:
        if not e.for_vehicles or e.bridge or e.tunnel or e.junction in ("roundabout", "circular"):
            continue
        if e.start not in junction or e.end not in junction:
            continue
        if e.layer not in layers[e.start] or e.layer not in layers[e.end]:
            continue
        others = [o.width_m for o in adj[e.start] + adj[e.end] if o.id != e.id]
        if others and e.length <= connector_widths * max(others):
            lo_id, hi_id = sorted((e.start, e.end))
            candidates.append((e.length, lo_id, hi_id, f"connector {e.id}"))
    candidates = sorted(set(candidates))

    parent: dict[str, str] = {}
    groups_by_root: dict[str, list[str]] = {}

    def find(x: str) -> str:
        while parent.get(x, x) != x:
            x = parent[x]
        return x

    for _, id_a, id_b, _ in candidates:
        ra, rb = find(id_a), find(id_b)
        if ra == rb:
            continue
        group = sorted(groups_by_root.get(ra, [ra]) + groups_by_root.get(rb, [rb]))
        xs = [graph.node(i).x for i in group]
        ys = [graph.node(i).y for i in group]
        if math.hypot(max(xs) - min(xs), max(ys) - min(ys)) > max_span_m:
            continue
        root, other = (ra, rb) if ra < rb else (rb, ra)
        parent[other] = root
        groups_by_root[root] = group
        groups_by_root.pop(other, None)

    target: dict[str, RoadNode] = {}
    merged: list[tuple[str, str]] = []
    for _root, group in sorted(groups_by_root.items()):
        new_id = group[0]
        x = math.fsum(graph.node(i).x for i in group) / len(group)
        y = math.fsum(graph.node(i).y for i in group) / len(group)
        node = RoadNode(new_id, x, y)
        for i in group:
            target[i] = node
            if i != new_id:
                merged.append((i, new_id))

    removed: list[tuple[str, str]] = []
    changed: list[tuple[str, str]] = []
    out: list[RoadEdge] = []
    extra: list[RoadNode] = list({n.id: n for n in target.values()}.values())
    for e in graph.edges:
        ns, ne = target.get(e.start), target.get(e.end)
        if ns is None and ne is None:
            out.append(e)
            continue
        start = ns.id if ns else e.start
        end = ne.id if ne else e.end
        if start == end:
            if e.length <= max_span_m * 2:
                removed.append((e.id, f"inside merged junction {start}"))
                continue
            # A long loop back into the same junction: split it so no edge is a loop.
            halves = _split_loop(e, ns, ne)
            extra.append(halves[2])
            out.extend(halves[:2])
            changed.append((e.id, f"loop into merged junction {start} split in two"))
            continue
        pts = list(e.points)
        if ns:
            pts[0] = (ns.x, ns.y)
        if ne:
            pts[-1] = (ne.x, ne.y)
        out.append(replace(e, start=start, end=end, points=tuple(pts)))
        changed.append((e.id, "end moved onto merged junction"))
    notes = tuple(f"{len(g)} nodes -> {g[0]}" for _, g in sorted(groups_by_root.items()))
    step = CleanupStep(
        "merge_close_junctions",
        removed=tuple(removed),
        merged=tuple(merged),
        changed=tuple(changed),
        notes=notes,
    )
    return graph.with_edges(out, extra), step


def _split_loop(
    e: RoadEdge, ns: RoadNode | None, ne: RoadNode | None
) -> tuple[RoadEdge, RoadEdge, RoadNode]:
    pts = list(e.points)
    if ns:
        pts[0] = (ns.x, ns.y)
    if ne:
        pts[-1] = (ne.x, ne.y)
    half = polyline_length(pts) / 2.0
    acc = 0.0
    for i in range(len(pts) - 1):
        seg = math.dist(pts[i], pts[i + 1])
        if acc + seg >= half:
            t = (half - acc) / seg if seg > 0 else 0.0
            mid = (
                pts[i][0] + t * (pts[i + 1][0] - pts[i][0]),
                pts[i][1] + t * (pts[i + 1][1] - pts[i][1]),
            )
            node = RoadNode(f"{e.id}~mid", mid[0], mid[1])
            a = replace(e, id=f"{e.id}~a", end=node.id, points=(*pts[: i + 1], mid))
            a = replace(a, start=ns.id if ns else e.start)
            b = replace(e, id=f"{e.id}~b", start=node.id, points=(mid, *pts[i + 1 :]))
            b = replace(b, end=ne.id if ne else e.end)
            return a, b, node
        acc += seg
    raise ValueError(f"cannot split edge {e.id}")


# --------------------------------------------------------------------------------------
# Rule 2: plazas
# --------------------------------------------------------------------------------------


def drop_plazas(
    graph: RoadGraph,
    *,
    min_width_m: float = PLAZA_MIN_M,
    class_factor: float = PLAZA_CLASS_FACTOR,
) -> tuple[RoadGraph, CleanupStep]:
    """Drop vehicle edges whose mapped width says "plaza", not road. [BIS 3.4: links
    wider than 9 m are forecourts, car parks, start areas; traffic circled there]

    The 9 m threshold alone would delete every motorway (11 m per carriageway [BNG 3.1])
    and urban trunk, so the limit is per class: ``max(min_width_m, class_factor x the
    class default width)``. Only widths from a ``width`` tag are judged; widths filled
    from defaults or lane counts are plausible by construction.
    """
    drop: dict[str, str] = {}
    for e in graph.edges:
        if not e.for_vehicles or e.width_source != "tag":
            continue
        limit = max(min_width_m, class_factor * CLASS_DEFAULTS[e.highway].width_m)
        if e.width_m > limit:
            drop[e.id] = f"mapped width {e.width_m:.1f} m > {limit:.1f} m for {e.highway}"
    out, removed, demoted = _drop_from_vehicles(graph, drop)
    return out, CleanupStep("drop_plazas", removed=tuple(removed), demoted=tuple(demoted))


# --------------------------------------------------------------------------------------
# Rule 3: dual carriageways and split roads
# --------------------------------------------------------------------------------------


def _chains(graph: RoadGraph) -> list[tuple[str, str, list[tuple[RoadEdge, bool]]]]:
    """Maximal vehicle paths through degree-2 vehicle nodes: (from, to, [(edge, forward)])."""
    adj = _vehicle_adjacency(graph)
    boundary = {n.id for n in graph.nodes if n.boundary}

    def through(node_id: str) -> bool:
        return len(adj[node_id]) == 2 and node_id not in boundary

    seen: set[str] = set()
    chains: list[tuple[str, str, list[tuple[RoadEdge, bool]]]] = []
    for e in graph.edges:
        if not e.for_vehicles or e.id in seen:
            continue
        # Walk back to a chain end first.
        cur, node = e, e.start
        while through(node):
            nxt = next(o for o in adj[node] if o.id != cur.id) if len(adj[node]) == 2 else None
            if nxt is None or nxt.id == e.id:
                break
            cur, node = nxt, nxt.other(node)
        start = node
        path: list[tuple[RoadEdge, bool]] = []
        edge, at = cur, node
        while True:
            seen.add(edge.id)
            forward = edge.start == at
            path.append((edge, forward))
            at = edge.other(at)
            if not through(at):
                break
            nxt = next(o for o in adj[at] if o.id != edge.id)
            if nxt.id in seen:
                break
            edge = nxt
        chains.append((start, at, path))
    return chains


def split_carriageways(
    graph: RoadGraph,
    *,
    split_max_m: float = SPLIT_ROAD_MAX_M,
    pair_m: float = DIVIDED_PAIR_M,
    right_hand: bool = True,
) -> tuple[RoadGraph, CleanupStep]:
    """Dual carriageways stay two one-way edges; short split roads become one-way.

    - OSM maps a dual carriageway as two one-way ways; each keeps the one-way width
      [BNG 3.2: drawing each half at full width doubled the road]. Opposite one-way
      halves (same class and name, within ``pair_m``, heading opposite ways) are marked
      ``divided``. No rule here or elsewhere makes a one-way edge two-way.
    - Two two-way chains under ``split_max_m`` joining the same two nodes are a road
      split round an obstacle: each becomes one-way, keeping to the driving side
      (right-hand traffic by default). [BIS 3.4, 3.6: two-way traffic on both halves met
      head on and locked up]
    """
    edges = {e.id: e for e in graph.edges}
    changed: list[tuple[str, str]] = []

    groups: dict[tuple[str, str], list[list[tuple[RoadEdge, bool]]]] = {}
    for a, b, path in _chains(graph):
        if a == b:
            continue
        if any(e.oneway for e, _ in path):
            continue
        if math.fsum(e.length for e, _ in path) >= split_max_m:
            continue
        key = (a, b) if a < b else (b, a)
        oriented = path if a == key[0] else [(e, not f) for e, f in reversed(path)]
        groups.setdefault(key, []).append(oriented)
    for (u, v), paths in sorted(groups.items()):
        if len(paths) != 2:
            continue
        pu, pv = graph.node(u), graph.node(v)
        dx, dy = pv.x - pu.x, pv.y - pu.y

        def side(
            path: list[tuple[RoadEdge, bool]], pu: RoadNode = pu, dx: float = dx, dy: float = dy
        ) -> float:
            pts = [p for e, _ in path for p in e.points]
            mx = math.fsum(p[0] for p in pts) / len(pts)
            my = math.fsum(p[1] for p in pts) / len(pts)
            return dx * (my - pu.y) - dy * (mx - pu.x)

        ordered = sorted(paths, key=side)  # most to the right of u->v first
        for k, path in enumerate(ordered):
            # Right-hand traffic: the right-hand chain carries u->v, the other v->u.
            u_to_v = (k == 0) == right_hand
            for e, forward in path:
                along = forward == u_to_v
                new = replace(e, oneway=True) if along else reversed_edge(e, oneway=True)
                new = replace(new, lanes_forward=max(1, new.lanes_forward), lanes_backward=0)
                edges[e.id] = new
                changed.append((e.id, f"split road between {u} and {v}: one-way"))

    # Mark opposite one-way halves.
    oneway = sorted((e for e in edges.values() if e.for_vehicles and e.oneway), key=lambda e: e.id)
    cell: dict[tuple[int, int], list[tuple[RoadEdge, float, float, float, float]]] = {}
    info = []
    for e in oneway:
        (x0, y0), (x1, y1) = e.points[0], e.points[-1]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-6:
            continue
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        item = (e, mx, my, (x1 - x0) / length, (y1 - y0) / length)
        info.append(item)
        cell.setdefault((math.floor(mx / pair_m), math.floor(my / pair_m)), []).append(item)
    divided: set[str] = set()
    for e, mx, my, ux, uy in info:
        cx, cy = math.floor(mx / pair_m), math.floor(my / pair_m)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for o, ox, oy, vx, vy in cell.get((cx + dx, cy + dy), []):
                    if o.id == e.id or o.highway.removesuffix("_link") != e.highway.removesuffix(
                        "_link"
                    ):
                        continue
                    if o.name != e.name or ux * vx + uy * vy > -0.8:
                        continue
                    if math.hypot(ox - mx, oy - my) <= pair_m:
                        divided.add(e.id)
    for eid in sorted(divided):
        if not edges[eid].divided:
            edges[eid] = replace(edges[eid], divided=True)
            changed.append((eid, "marked as half of a dual carriageway"))
    out = graph.with_edges(edges.values())
    return out, CleanupStep("split_carriageways", changed=tuple(changed))


# --------------------------------------------------------------------------------------
# Rule 4: dead-end stubs
# --------------------------------------------------------------------------------------


def trim_dead_ends(
    graph: RoadGraph,
    *,
    min_length_m: float = DEAD_END_MIN_M,
    keep_boundary: bool = True,
) -> tuple[RoadGraph, CleanupStep]:
    """Cut vehicle dead-end stubs shorter than ``min_length_m``, repeatedly.

    A stub is the whole chain from a dead end (one vehicle edge) back through
    degree-2 vehicle nodes to the next junction. Degree counts only vehicle edges: a
    street ending at a footway is a vehicle dead end. Removing stubs can leave a new
    dead end (a fork of two short stubs), so it repeats until nothing changes. With
    ``keep_boundary`` roads that run off the extent are not dead ends.
    [BIS 3.4: dead ends repeatedly cut back to the nearest junction]
    """
    removed_all: list[tuple[str, str]] = []
    demoted_all: list[tuple[str, str]] = []
    passes = 0
    while True:
        passes += 1
        adj = _vehicle_adjacency(graph)
        boundary = {n.id for n in graph.nodes if n.boundary}
        drop: dict[str, str] = {}
        for node_id in sorted(adj):
            if len(adj[node_id]) != 1 or (keep_boundary and node_id in boundary):
                continue
            chain: list[RoadEdge] = []
            edge, at = adj[node_id][0], node_id
            while True:
                chain.append(edge)
                at = edge.other(at)
                if len(adj[at]) != 2 or at in boundary:
                    break
                nxt = next(o for o in adj[at] if o.id != edge.id)
                if any(c.id == nxt.id for c in chain):
                    break
                edge = nxt
            length = math.fsum(c.length for c in chain)
            if length < min_length_m:
                for c in chain:
                    drop.setdefault(
                        c.id, f"dead-end stub of {length:.1f} m from {node_id} (pass {passes})"
                    )
        if not drop:
            break
        graph, removed, demoted = _drop_from_vehicles(graph, drop)
        removed_all += removed
        demoted_all += demoted
    return graph, CleanupStep(
        "trim_dead_ends",
        removed=tuple(removed_all),
        demoted=tuple(demoted_all),
        notes=(f"{passes} pass(es)",),
    )


# --------------------------------------------------------------------------------------
# Rule 5: largest component
# --------------------------------------------------------------------------------------


def keep_largest_component(graph: RoadGraph) -> tuple[RoadGraph, CleanupStep]:
    """Keep the largest connected part of the vehicle network (by total length; ties
    by edge count, then the smallest edge ID) and drop the rest from it, listing each
    dropped component. Connectivity ignores direction. [BIS 3.4: keep only the largest
    connected component]
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        root = x
        while parent.get(root, root) != root:
            root = parent[root]
        while parent.get(x, x) != root:
            parent[x], x = root, parent[x]
        return root

    vehicle = [e for e in graph.edges if e.for_vehicles]
    for e in vehicle:
        ra, rb = find(e.start), find(e.end)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    comps: dict[str, list[RoadEdge]] = {}
    for e in vehicle:
        comps.setdefault(find(e.start), []).append(e)
    if len(comps) <= 1:
        return graph, CleanupStep("keep_largest_component", notes=(f"{len(comps)} component(s)",))
    ranked = sorted(
        comps.values(),
        key=lambda es: (-math.fsum(e.length for e in es), -len(es), min(e.id for e in es)),
    )
    drop: dict[str, str] = {}
    notes = [
        f"kept: {len(ranked[0])} edges, {math.fsum(e.length for e in ranked[0]):.0f} m",
    ]
    for es in ranked[1:]:
        first = min(e.id for e in es)
        length = math.fsum(e.length for e in es)
        notes.append(f"dropped: {len(es)} edges, {length:.0f} m, first edge {first}")
        for e in es:
            drop[e.id] = f"not connected to the main network (component of {first})"
    out, removed, demoted = _drop_from_vehicles(graph, drop)
    return out, CleanupStep(
        "keep_largest_component",
        removed=tuple(removed),
        demoted=tuple(demoted),
        notes=tuple(notes),
    )


def clean_graph(graph: RoadGraph, *, right_hand: bool = True) -> CleanResult:
    """Run every rule in order: merge junctions, drop plazas, split carriageways, trim
    dead ends, keep the largest component."""
    steps: list[CleanupStep] = []
    g, step = merge_close_junctions(graph)
    steps.append(step)
    g, step = drop_plazas(g)
    steps.append(step)
    g, step = split_carriageways(g, right_hand=right_hand)
    steps.append(step)
    g, step = trim_dead_ends(g)
    steps.append(step)
    g, step = keep_largest_component(g)
    steps.append(step)
    return CleanResult(g, tuple(steps))


# --------------------------------------------------------------------------------------
# Grading and geometry
# --------------------------------------------------------------------------------------


ROAD_CLEARANCE_M = 0.05
"""Recommended ``road_clearance_m``: the terrain mesh at least 5 cm under the road."""


def grade_terrain(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    graph: RoadGraph,
    *,
    cover_cells: bool = True,
    road_clearance_m: float | None = None,
    lift: float = ROAD_LIFT_M,
    decks: bool = True,
) -> GradeResult:
    """A new height grid with a bed under every vehicle road, plus per-edge profiles.

    ``heights[row, col]`` is at ``(origin[0] + col * spacing, origin[1] + row * spacing)``
    (row south to north, col west to east, as ``saearth.generate.heightgrid``). Only
    vehicle edges of ``graph`` are used. The input array is not modified. See
    ``saearth.generate._roadgrade`` for the method.

    With ``road_clearance_m`` the graded grid is then sunk wherever needed so the
    terrain mesh (each cell split along its south-west to north-east diagonal) lies at
    least that far below every triangle of the road surface that ``build_road_meshes``
    will draw with the same ``lift`` and ``decks`` (exact, see
    ``saearth.generate._roadsink``). Pair it with skirts in ``build_road_meshes`` so
    the lowered ground never shows as a gap under the road edges.
    """
    result = grade(heights, spacing, origin, graph, cover_cells=cover_cells)
    if road_clearance_m is None:
        return result
    if road_clearance_m < 0:
        raise ValueError(f"road_clearance_m must be >= 0: {road_clearance_m}")
    pieces, _ = surface_pieces(graph, result, lift=lift, decks=decks)
    h = np.asarray(result.heights, dtype=np.float64)
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h.shape[0], h.shape[1])
    sunk = sink(h, spec, surface_triangles(pieces), road_clearance_m)
    drop = h - sunk
    base = np.asarray(heights, dtype=np.float64)
    diff = sunk - base
    return replace(
        result,
        heights=sunk.astype(np.float32),
        clearance_m=float(road_clearance_m),
        lift_m=float(lift),
        max_sink_m=float(drop.max()) if drop.size else 0.0,
        sunk_cells=int(np.count_nonzero(drop)),
        max_raise_m=float(max(diff.max(), 0.0)),
        max_cut_m=float(max(-diff.min(), 0.0)),
        changed_cells=int(np.count_nonzero(diff)),
    )


def build_road_meshes(
    graph: RoadGraph,
    grade_result: GradeResult,
    *,
    lift: float | None = None,
    tile_m: float = TILE_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    skirts: bool = True,
    decks: bool = True,
) -> RoadMeshes:
    """Road surface triangles per tile from the vehicle edges and their graded profiles.

    ``lift`` defaults to the lift ``grade_terrain`` sank the ground for (else
    ``ROAD_LIFT_M``). With ``skirts`` every outer road edge gets a vertical skirt down to
    ``SKIRT_DEPTH_M`` below the lowest terrain along it, in the same tile meshes. With
    ``decks`` bridge edges become a plain slab in ``RoadMeshes.decks``; tunnels are
    always left out (listed in ``excluded``). Each tile converts to a ``TriMesh`` with
    ``TriMesh(**mesh.trimesh_fields(origin))``.
    """
    if lift is None:
        lift = grade_result.lift_m if grade_result.lift_m is not None else ROAD_LIFT_M
    return build(
        graph, grade_result, lift=lift, tile_m=tile_m, extent=extent, skirts=skirts, decks=decks
    )


def surface_clearance(
    grade_result: GradeResult,
    meshes: RoadMeshes,
    *,
    density: int = 4,
    decks: bool = False,
) -> NDArray[np.float64]:
    """Road surface height minus terrain-mesh height at every road vertex and at a
    barycentric lattice of points inside every road triangle (``density`` steps per
    side). Vertical skirt triangles are left out. Negative means the road is buried."""
    h = np.asarray(grade_result.heights, dtype=np.float64)
    spec = GridSpec(grade_result.spacing, *grade_result.origin, h.shape[0], h.shape[1])
    lattice = (
        np.array(
            [(i, j, density - i - j) for i in range(density + 1) for j in range(density + 1 - i)],
            dtype=np.float64,
        )
        / density
    )
    parts = list(meshes.tiles.values()) + (list(meshes.decks.values()) if decks else [])
    out: list[NDArray[np.float64]] = []
    for tile in parts:
        tri = tile.positions[tile.triangles]
        a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        tri = tri[area > 1e-9]
        pts = np.einsum("kv,tvd->tkd", lattice, tri).reshape(-1, 3)
        x1 = spec.x0 + (spec.cols - 1) * spec.spacing
        y1 = spec.y0 + (spec.rows - 1) * spec.spacing
        inside = (
            (pts[:, 0] >= spec.x0) & (pts[:, 0] <= x1) & (pts[:, 1] >= spec.y0) & (pts[:, 1] <= y1)
        )
        pts = pts[inside]
        out.append(pts[:, 2] - sample_triangles(h, spec, pts[:, 0], pts[:, 1]))
    return np.concatenate(out) if out else np.zeros(0)


def terrain_height(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    x: Iterable[float] | NDArray[np.float64],
    y: Iterable[float] | NDArray[np.float64],
    *,
    triangles: bool = True,
) -> NDArray[np.float64]:
    """Height of the grid at points: as the terrain mesh draws it (each cell split along
    its south-west to north-east diagonal), or bilinear with ``triangles=False``."""
    h = np.asarray(heights)
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h.shape[0], h.shape[1])
    xs = np.asarray(list(x) if not isinstance(x, np.ndarray) else x, dtype=np.float64)
    ys = np.asarray(list(y) if not isinstance(y, np.ndarray) else y, dtype=np.float64)
    if triangles:
        return sample_triangles(h, spec, xs, ys)
    return sample_bilinear(h, spec, xs, ys)
