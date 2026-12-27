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
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate._roaddrape import (
    ABUTMENT_RAMP_M,
    DRAPE_HOLD_M,
    DRAPE_LIFT_M,
    DRAPE_RISE_M,
    LEVEL_RISE_M,
    abutment_points,
    crossing_weight,
    ramp_weight,
    settle,
)
from saearth.generate._roadgrade import (
    GRADE_SIGMA_M,
    PROFILE_STEP_M,
    SEPARATE_DZ_M,
    EdgeProfile,
    GradeResult,
    GridSpec,
    densify,
    grade,
    sample_bilinear,
    sample_triangles,
)
from saearth.generate._roadmesh import (
    DECK_DEPTH_M,
    MESH_GRADE_TOL,
    ROAD_LIFT_M,
    SKIRT_DEPTH_M,
    RoadMeshes,
    RoadTileMesh,
    Section,
    SurfacePieces,
    build,
    shared_surface_pieces,
    surface_pieces,
    surface_triangles,
)
from saearth.generate._roadsink import sink
from saearth.generate.crossings import UnderLine, edge_rank, find_crossings, line_rank
from saearth.generate.gradesep import Separation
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
    "ABUTMENT_RAMP_M",
    "DECK_DEPTH_M",
    "DECK_MIN_DROP_M",
    "DECK_MIN_LENGTH_M",
    "DRAPE_HOLD_M",
    "DRAPE_LIFT_M",
    "DRAPE_RISE_M",
    "GAME_CAR_HALF_WIDTH_M",
    "GAME_LANE_CLASSES",
    "GAME_LANE_SPACING_M",
    "GRADE_SIGMA_M",
    "ROAD_CLEARANCE_M",
    "ROAD_LIFT_M",
    "SEPARATE_DZ_M",
    "SKIRT_DEPTH_M",
    "CleanResult",
    "CleanupStep",
    "EdgeProfile",
    "GradeResult",
    "RoadMeshes",
    "RoadTileMesh",
    "SurfacePieces",
    "build_road_meshes",
    "clean_graph",
    "drop_plazas",
    "edge_counts",
    "game_lane_reach_m",
    "game_min_width_m",
    "grade_terrain",
    "ground_shallow_bridges",
    "keep_largest_component",
    "merge_close_junctions",
    "settle_ground_under_roads",
    "settled_surface_pieces",
    "split_carriageways",
    "surface_clearance",
    "terrain_height",
    "trim_dead_ends",
    "widen_for_game_lanes",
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
        if e.true_width_m > limit:
            drop[e.id] = f"mapped width {e.true_width_m:.1f} m > {limit:.1f} m for {e.highway}"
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
# Game-scale widths (after clean-up)
# --------------------------------------------------------------------------------------

GAME_LANE_SPACING_M = 5.4
"""Distance between lane centres in the stock game, read from the 1.0 US executable:
``CCarPathLink::OneWayLaneOffset`` (0x44DB00) returns a lane offset in lane units
(``0.5 - n / 2`` for a link with lanes one way only, ``0.5 + width / 86.4`` with lanes
both ways, width in 1/8 m) and its callers add the lane index and multiply by the float
at 0x858C50, which is 5.4. So a 1 + 1 link has its lane centres 2.7 m either side of
the path line, a one-way single lane runs on the line and a one-way pair of lanes at
2.7 m either side. Not stored in the path files."""
GAME_CAR_HALF_WIDTH_M = 1.4
"""Own choice: half the width of a stock family car (about 2.1 m) plus 0.35 m, the
room a car on its lane centre needs either side to keep its wheels on the tarmac."""
GAME_LANE_CLASSES = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
        "residential",
        "living_street",
    }
)
"""Classes that carry traffic paths (the spike's routed classes); service roads and
tracks keep their mapped width."""


def game_lane_reach_m(
    edge: RoadEdge,
    *,
    lane_spacing_m: float = GAME_LANE_SPACING_M,
    max_lanes_per_direction: int = 2,
    max_lanes_two_way: int = 1,
) -> float:
    """How far from the path line the outermost lane centre of ``edge`` lies in game,
    for the lanes the path compiler writes (its default clamps: at most 2 per
    direction, 1 + 1 on a two-way link) and no median."""
    fwd = max(edge.lanes_forward, 0)
    bwd = 0 if edge.oneway else max(edge.lanes_backward, 0)
    cap = max_lanes_per_direction
    if fwd and bwd:
        cap = min(cap, max_lanes_two_way)
    fwd, bwd = min(fwd, cap), min(bwd, cap)
    if fwd and bwd:
        # Lane k (0-based) on either side sits at (0.5 + k) lane spacings.
        return (max(fwd, bwd) - 0.5) * lane_spacing_m
    n = max(fwd, bwd, 1)
    return (n - 1) / 2.0 * lane_spacing_m


def game_min_width_m(
    edge: RoadEdge,
    *,
    lane_spacing_m: float = GAME_LANE_SPACING_M,
    car_half_width_m: float = GAME_CAR_HALF_WIDTH_M,
) -> float:
    """The narrowest carriageway that keeps game traffic on ``edge`` on the tarmac:
    8.2 m for 1 + 1 and one-way two-lane roads, 2.8 m for a one-way single lane."""
    reach = game_lane_reach_m(edge, lane_spacing_m=lane_spacing_m)
    return 2.0 * (reach + car_half_width_m)


def widen_for_game_lanes(
    graph: RoadGraph,
    *,
    classes: frozenset[str] = GAME_LANE_CLASSES,
    lane_spacing_m: float = GAME_LANE_SPACING_M,
    car_half_width_m: float = GAME_CAR_HALF_WIDTH_M,
) -> tuple[RoadGraph, CleanupStep]:
    """Draw routed vehicle roads at least as wide as the game's lanes need
    (``game_min_width_m``). A stopgap: the stock game spaces lanes 5.4 m apart, wider
    than small-town streets; a per-map lane spacing set from the runtime plugin is the
    planned fix. Run it after ``clean_graph`` (junction merging measures with the
    mapped widths). The mapped width stays in ``RoadEdge.mapped_width_m``; ``width_m``
    becomes the drawn width that meshes, grading, prop keep-out and building checks
    all use."""
    out: list[RoadEdge] = []
    changed: list[tuple[str, str]] = []
    for e in graph.edges:
        if not e.for_vehicles or e.highway not in classes:
            out.append(e)
            continue
        need = game_min_width_m(e, lane_spacing_m=lane_spacing_m, car_half_width_m=car_half_width_m)
        if e.width_m >= need - 1e-9:
            out.append(e)
            continue
        out.append(replace(e, width_m=need, mapped_width_m=e.true_width_m))
        changed.append((e.id, f"width {e.width_m:.1f} -> {need:.1f} m for the game's lanes"))
    return graph.with_edges(out), CleanupStep("widen_for_game_lanes", changed=tuple(changed))


# --------------------------------------------------------------------------------------
# Bridges with nothing under them
# --------------------------------------------------------------------------------------

DECK_MIN_DROP_M = 1.5
"""Own choice: a bridge keeps a deck only if the ground under it falls at least this far
below the straight line between the ground at its two ends somewhere along it."""
DECK_MIN_LENGTH_M = 8.0
"""Own choice: shorter bridges (culverts, crossings a few metres long) are built as
road."""


def _bridge_chains(graph: RoadGraph) -> list[list[RoadEdge]]:
    """Vehicle bridge edges grouped into chains joined at nodes only bridges reach."""
    bridges = [e for e in graph.edges if e.for_vehicles and e.bridge and not e.tunnel]
    other: set[str] = set()
    for e in graph.edges:
        if e.for_vehicles and not (e.bridge and not e.tunnel):
            other.update((e.start, e.end))
    parent: dict[str, str] = {e.id: e.id for e in bridges}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    at: dict[str, list[str]] = {}
    for e in bridges:
        for n in (e.start, e.end):
            if n not in other:
                at.setdefault(n, []).append(e.id)
    for ids in at.values():
        for i in ids[1:]:
            ra, rb = find(ids[0]), find(i)
            if ra != rb:
                parent[max(ra, rb)] = min(ra, rb)
    groups: dict[str, list[RoadEdge]] = {}
    for e in bridges:
        groups.setdefault(find(e.id), []).append(e)
    return [groups[k] for k in sorted(groups)]


def _crosses(chain_pts: list[NDArray[np.float64]], lines: list[NDArray[np.float64]]) -> bool:
    """Whether any segment of the chain polylines crosses or touches any segment of
    ``lines`` (2-D)."""
    a = np.concatenate([np.stack([q[:-1], q[1:]], 1) for q in chain_pts if q.shape[0] >= 2])
    lo = a.min(axis=(0, 1))
    hi = a.max(axis=(0, 1))
    for line in lines:
        if line.shape[0] < 2:
            continue
        if (line.max(0) < lo).any() or (line.min(0) > hi).any():
            continue
        b = np.stack([line[:-1], line[1:]], 1)
        p, r = a[:, None, 0], a[:, None, 1] - a[:, None, 0]
        q, w = b[None, :, 0], b[None, :, 1] - b[None, :, 0]
        den = r[..., 0] * w[..., 1] - r[..., 1] * w[..., 0]
        qp = q - p
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qp[..., 0] * w[..., 1] - qp[..., 1] * w[..., 0]) / den
            u = (qp[..., 0] * r[..., 1] - qp[..., 1] * r[..., 0]) / den
        eps = 1e-9
        inside_t = (t >= -eps) & (t <= 1 + eps)
        hit = (np.abs(den) > 1e-12) & inside_t & (u >= -eps) & (u <= 1 + eps)
        if hit.any():
            return True
    return False


def ground_shallow_bridges(
    graph: RoadGraph,
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    min_drop_m: float = DECK_MIN_DROP_M,
    min_length_m: float = DECK_MIN_LENGTH_M,
    under: Sequence[NDArray[np.float64] | UnderLine] = (),
) -> tuple[RoadGraph, CleanupStep]:
    """Build bridge-tagged vehicle ways with nothing real under them as ordinary
    graded road: no deck, no abutment, no slab standing on flat ground.

    Bridges are judged per chain (bridge edges joined at nodes no other vehicle road
    reaches) on the ungraded ``heights``:

    - a chain always keeps its deck when something that needs headroom passes beneath
      it: a road or footpath of the graph, or a railway in ``under``, that crosses it
      without a shared node and ranks lower by its tags (``crossings.edge_rank``). An
      elevation model hardly dips under an overpass, so the drop is not asked for;
      ``gradesep`` then builds the headroom;
    - otherwise it keeps its deck when it is at least ``min_length_m`` long and either
      the ground somewhere along it lies at least ``min_drop_m`` below the straight
      line from the ground at one chain end to the other, or water crosses beneath
      (a waterway ``UnderLine``, or a bare polyline in ``under``: waterway centrelines
      and water outlines, as before);
    - a hand edit wins: ``RoadEdge.deck == "keep"`` keeps the chain, ``"ground"``
      grounds it.

    Grounded edges get ``bridge=False`` and ``mapped_bridge=True``."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(float(spacing), float(origin[0]), float(origin[1]), h.shape[0], h.shape[1])
    arrays = [np.asarray(q, dtype=np.float64) for q in under if not isinstance(q, UnderLine)]
    lines = [q for q in under if isinstance(q, UnderLine)]
    line_by_id = {q.id: q for q in lines}
    edges = {e.id: e for e in graph.edges}
    chains = _bridge_chains(graph)
    in_chain = {e.id for chain in chains for e in chain}
    crossings = find_crossings(graph, lines, edges=in_chain)
    flip: dict[str, str] = {}
    notes: list[str] = []
    for chain in chains:
        ids = {e.id for e in chain}
        count: dict[str, int] = {}
        for e in chain:
            for n in (e.start, e.end):
                count[n] = count.get(n, 0) + 1
        nodes = set(count)
        first = min(e.id for e in chain)
        clearance: list[str] = []
        water = False
        for c in crossings:
            if c.a in ids and c.b_is_edge and c.b not in ids:
                mine, other_id = edges[c.a], c.b
            elif c.b_is_edge and c.b in ids and c.a not in ids:
                mine, other_id = edges[c.b], c.a
            elif not c.b_is_edge and c.a in ids:
                line = line_by_id[c.b]
                if line_rank(line) < edge_rank(edges[c.a]):
                    if line.kind == "water":
                        water = True
                    else:
                        clearance.append(line.id)
                continue
            else:
                continue
            other = edges[other_id]
            if other.start in nodes or other.end in nodes:
                continue
            if edge_rank(other) < edge_rank(mine):
                clearance.append(other.id)
        decks = {e.deck for e in chain}
        if "keep" in decks:
            continue
        if "ground" in decks:
            why = f"bridge chain of {first}: built as road by a hand edit"
            for e in chain:
                flip[e.id] = why
            notes.append(why)
            continue
        if clearance:
            continue
        ends = sorted(n for n, c in count.items() if c == 1)
        length = math.fsum(e.length for e in chain)
        pts = np.concatenate([densify(e.points, PROFILE_STEP_M)[0] for e in chain])
        ground = sample_bilinear(h, spec, pts[:, 0], pts[:, 1])
        if len(ends) == 2:
            a, b = graph.node(ends[0]), graph.node(ends[1])
            za, zb = sample_bilinear(h, spec, np.array([a.x, b.x]), np.array([a.y, b.y]))
            ab = np.array([b.x - a.x, b.y - a.y])
            span = float(ab @ ab)
            if span > 0:
                t = np.clip(((pts - np.array([a.x, a.y])) @ ab) / span, 0.0, 1.0)
            else:
                t = np.zeros(pts.shape[0])
            drop = float(np.max(za + t * (zb - za) - ground))
        else:
            # A branching or looped chain: the whole relief along it.
            drop = float(np.max(ground) - np.min(ground))
        if length >= min_length_m and drop < min_drop_m:
            if not water and arrays:
                water = _crosses([np.asarray(e.points, dtype=np.float64) for e in chain], arrays)
            if water:
                continue
        if length < min_length_m or drop < min_drop_m:
            why = (
                f"bridge chain of {first}: {length:.1f} m long, ground "
                f"{drop:.2f} m below its end line; built as road"
            )
            for e in chain:
                flip[e.id] = why
            notes.append(why)
    out = [replace(e, bridge=False, mapped_bridge=True) if e.id in flip else e for e in graph.edges]
    step = CleanupStep(
        "ground_shallow_bridges", changed=tuple(sorted(flip.items())), notes=tuple(notes)
    )
    return graph.with_edges(out), step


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
    separate_dz_m: float | None = SEPARATE_DZ_M,
    separations: Sequence[Separation] = (),
    pins: Sequence[tuple[str, float, float, float, float]] = (),
) -> GradeResult:
    """A new height grid with a bed under every vehicle road, plus per-edge profiles.

    ``heights[row, col]`` is at ``(origin[0] + col * spacing, origin[1] + row * spacing)``
    (row south to north, col west to east, as ``saearth.generate.heightgrid``). Only
    vehicle edges of ``graph`` are used. The input array is not modified. See
    ``saearth.generate._roadgrade`` for the method. ``separate_dz_m`` is the close-roads
    rule (None blends every road reaching a grid node, the earlier behaviour).
    ``separations`` (from ``saearth.generate.gradesep.plan_grade_separations``) are
    solved in the profiles before the terrain is shaped: decks get their headroom over
    the roads, paths and railways beneath, on ramps and embankments
    (``GradeResult.separations`` holds the outcome per crossing). ``pins``
    ``(edge, x, y, z, flat_m)`` hold a road at a height where it crosses something at
    grade, such as a railway (``gradesep.apply_pins``), after the separations.

    With ``road_clearance_m`` the graded grid is then sunk wherever needed so the
    terrain mesh (each cell split along its south-west to north-east diagonal) lies at
    least that far below every triangle of the road surface that ``build_road_meshes``
    will draw with the same ``lift`` and ``decks`` (exact, see
    ``saearth.generate._roadsink``). Pair it with skirts in ``build_road_meshes`` so
    the lowered ground never shows as a gap under the road edges.
    """
    result = grade(
        heights,
        spacing,
        origin,
        graph,
        cover_cells=cover_cells,
        separate_dz_m=separate_dz_m,
        separations=separations,
        lower_lift=None if road_clearance_m is None else lift,
        pins=pins,
    )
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
    drape: bool = False,
    hold: float = DRAPE_HOLD_M,
    ramp_m: float = ABUTMENT_RAMP_M,
    section: Section = "level",
    junction_surface: bool = True,
    shared: SurfacePieces | None = None,
) -> RoadMeshes:
    """Road surface triangles per tile from the vehicle edges and their graded profiles.

    ``junction_surface``: near a junction every piece takes the through road's surface
    (``_roadjunction``, docs/spikes/22-junction-mouths.md); ``False`` only to compare.

    With ``drape`` and ``section="level"`` (the default) the surface keeps its smoothed
    profile, level across every cross-section; raised outer edges get a verge sloping
    to the ground and retaining faces only where a verge cannot reach it. Pair it with
    ``settle_ground_under_roads`` (same ``section``) on the final grid.
    ``section="follow"`` is the earlier rule described next.

    With ``drape`` the surface is clipped at the terrain grid and laid on the ground
    ``lift`` above it, held at most ``hold`` below the profile, eased to the deck height
    over ``ramp_m`` at bridge abutments, with skirts only where an edge stands above the
    ground (``skirts`` is then ignored); pair it with ``settle_ground_under_roads`` on the
    final grid. ``RoadMeshes.centre_z`` then holds the road heights for path nodes. See
    ``saearth.generate._roaddrape``. Without ``drape`` (the earlier method):

    ``lift`` defaults to the lift ``grade_terrain`` sank the ground for or
    ``settle_ground_under_roads`` settled it for (else ``DRAPE_LIFT_M`` when draping,
    ``ROAD_LIFT_M`` otherwise). With ``skirts`` every outer road edge gets a vertical skirt down to
    ``SKIRT_DEPTH_M`` below the lowest terrain along it, in the same tile meshes. With
    ``decks`` bridge edges become a plain slab in ``RoadMeshes.decks``; tunnels are
    always left out (listed in ``excluded``). Each tile converts to a ``TriMesh`` with
    ``TriMesh(**mesh.trimesh_fields(origin))``.

    ``shared``: the pieces ``settle_ground_under_roads`` was given
    (``settled_surface_pieces``), taken when they were made from the same graph,
    profiles, node heights and settings; else the pieces are made again.
    """
    if lift is None:
        default = DRAPE_LIFT_M if drape else ROAD_LIFT_M
        lift = grade_result.lift_m if grade_result.lift_m is not None else default
    return build(
        graph,
        grade_result,
        lift=lift,
        tile_m=tile_m,
        extent=extent,
        skirts=skirts,
        decks=decks,
        drape=drape,
        hold=hold,
        ramp_m=ramp_m,
        section=section,
        junction_surface=junction_surface,
        shared=shared,
    )


def settled_surface_pieces(
    graph: RoadGraph,
    grade_result: GradeResult,
    *,
    lift: float = DRAPE_LIFT_M,
    decks: bool = True,
    section: Section = "level",
) -> SurfacePieces:
    """The road surface pieces ``settle_ground_under_roads`` makes with the same
    arguments, kept for it and for ``build_road_meshes(..., drape=True)`` on the settled
    result (pass both ``shared=``): made once instead of twice."""
    return shared_surface_pieces(
        graph,
        grade_result,
        lift=lift,
        decks=decks,
        grade_tol=MESH_GRADE_TOL if section == "level" else None,
        junction_surface=section == "level",
    )


def settle_ground_under_roads(
    graph: RoadGraph,
    grade_result: GradeResult,
    *,
    lift: float = DRAPE_LIFT_M,
    rise: float | None = None,
    ramp_m: float = ABUTMENT_RAMP_M,
    decks: bool = True,
    section: Section = "level",
    shared: SurfacePieces | None = None,
) -> GradeResult:
    """The final grid (after water carving) sunk only where the ground stands more than
    ``rise`` above a road's smoothed profile (no rise at bridge abutments, easing in
    over ``ramp_m``) or above a bridge deck, exactly, using the least lowering at each
    point. Then ``build_road_meshes(graph, result, drape=True)`` lays the road on it.
    ``lift`` (stored as ``lift_m``) is the draped surface's height above the ground.
    ``rise`` defaults to ``LEVEL_RISE_M`` (0: the ground goes under the profile) for
    level sections and ``DRAPE_RISE_M`` for ``section="follow"``. ``shared``: the
    pieces of ``settled_surface_pieces`` with the same arguments (only read here)."""
    if rise is None:
        rise = LEVEL_RISE_M if section == "level" else DRAPE_RISE_M
    if grade_result.spacing <= 0:
        raise ValueError("settle_ground_under_roads needs the GradeResult of grade_terrain")
    piece_args: dict[str, Any] = dict(
        lift=lift,
        decks=decks,
        grade_tol=MESH_GRADE_TOL if section == "level" else None,
        junction_surface=section == "level",
    )
    if shared is not None and shared.fits(graph, grade_result, **piece_args):
        pieces = shared.pieces
    else:
        pieces, _ = surface_pieces(graph, grade_result, **piece_args)
    road = [p for p in pieces if not p.deck]
    deck = [p for p in pieces if p.deck]
    abut = abutment_points(graph, grade_result.profiles)
    road_tris = surface_triangles(road)
    deck_tris = surface_triangles(deck)
    road_r = (
        ramp_weight(road_tris[:, :, 0], road_tris[:, :, 1], abut, ramp_m)
        if road_tris.size
        else np.zeros((0, 3))
    )
    h = np.asarray(grade_result.heights, dtype=np.float64)
    spec = GridSpec(grade_result.spacing, *grade_result.origin, h.shape[0], h.shape[1])
    follows = bool(grade_result.crossings) or grade_result.flush is not None
    if section == "level" and follows and road_tris.size:
        # At level crossings the road follows the rail bed (``_roaddrape``): the ground
        # there may stand up to ``DRAPE_RISE_M`` over the profile, as for "follow". The
        # same holds for the aisles lying flush in a graded car park.
        if grade_result.crossings:
            w = crossing_weight(
                road_tris[:, :, 0], road_tris[:, :, 1], np.array(grade_result.crossings)
            )
        else:
            w = np.zeros(road_tris.shape[:2])
        if grade_result.flush is not None:
            at = 0
            for p in road:
                n = int(p.triangles.shape[0])
                f = (
                    grade_result.flush.weight(p.owner, p.positions[:, 0], p.positions[:, 1])
                    if n
                    else None
                )
                if f is not None:
                    w[at : at + n] = np.maximum(w[at : at + n], f[p.triangles])
                at += n
        road_r = road_r * (rise + (DRAPE_RISE_M - rise) * w)
        rise = 1.0
    sunk = settle(h, spec, road_tris, road_r, deck_tris, lift=lift, rise=rise)
    drop = h - sunk
    return replace(
        grade_result,
        heights=sunk.astype(np.float32),
        lift_m=float(lift),
        max_sink_m=max(grade_result.max_sink_m, float(drop.max()) if drop.size else 0.0),
        sunk_cells=int(np.count_nonzero(drop > 0)),
        max_cut_m=max(grade_result.max_cut_m, float(drop.max()) if drop.size else 0.0),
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
