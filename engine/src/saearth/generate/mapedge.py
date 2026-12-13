"""The map's edge: guards on the ground and the boundary for the runtime plugin
(docs/spikes/34-map-edges-and-water-exits.md).

The playable core is the square ``|x|, |y| <= half`` (the game's own world box, 3000 m).
The game has no collision past it: the terrain tiles end at the edge, the scenic ring and
the far floor are drawn but carry bounds-only collision (spike 03), and anything that
crosses the edge falls to the invisible stock sea at game Z 0, tens of metres below our
ground (spike 13). The guards are layered so that each can fail without disaster:

1. **Roadblocks** where a road leaves the core: stock barrier pieces across the
   carriageway ``block_inset_m`` inside the edge, by road group (motorway and main
   roads: the immovable stock concrete closure; minor roads: a static metal barrier with
   warning boards and cones; service roads and tracks: a boom gate; paths: a gate in
   the fence). Traffic paths end ``vehicle_path_end_m`` inside the edge (``trim_paths``),
   so cars turn round before the block; one-way carriageways get a turn-round link.
   Rail lines that carry trains keep the line open (trains run past the edge and back,
   spike 17; warning boards beside the bed), dead lines get a barrier across the bed.
2. **A visible barrier between them**, chosen by the ground cover at the fence line: a
   wooden fence in woods and open land, a concrete wall by built-up ground, nothing
   where water or a real cliff (ground rising steeply outward) bounds the map, nothing
   at all on open sea. Drawn and collided (``kit_fences.fence_structures``).
3. **An invisible collision wall** ``wall_inset_m`` inside the edge, all the way round,
   two faces ``wall_thick_m`` apart, from below the ground (or the river bed) to
   ``wall_height_m`` above it. Through roads, rails and water too; open sea excepted.
4. **An apron** of collision past the edge (``apron_m``) at the edge's ground height, so
   whatever still gets past lands on something instead of dropping into the stock sea
   (read: the game files an entity in the edge sectors whatever its extent, and looks
   a position past the box up in the edge sector, gta-reversed ``CWorld::GetSector``;
   **untested in game**).
5. **The runtime plugin** puts the player back inside from anywhere outside the box
   plus a margin, or below the floor (``EdgeSettings`` in ``saearth-map.ini``).

Everything is plain data in the recipe frame (local metres; heights in the frame of
the ground function the caller passes). Deterministic: sorted inputs, fixed sampling.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.bridges import CollisionTile, Structures
from saearth.generate.kit import FenceRun
from saearth.generate.surfaces import Surface
from saearth.model.coords import CORE_HALF_M, tile_index
from saearth.model.roadgraph import RoadEdge, RoadGraph

__all__ = [
    "BLOCK_MODELS",
    "Block",
    "Crossing",
    "EdgePlan",
    "EdgeStyle",
    "Segment",
    "audit_walls",
    "edge_structures",
    "find_crossings",
    "keep_edges",
    "plan_edge",
    "trim_paths",
]

F64 = NDArray[np.float64]
Ground = Callable[[F64, F64], F64]

SIDES = ("south", "east", "north", "west")
"""South y = -half, east x = +half, north y = +half, west x = -half."""


@dataclass(frozen=True)
class EdgeStyle:
    """Distances in metres. Own choices unless noted (docs/spikes/34)."""

    wall_inset_m: float = 3.0
    """The invisible wall's inner face this far inside the edge."""
    wall_thick_m: float = 1.5
    """Its outer face this much further out (two faces: a fast vehicle that pokes
    through one meets the other)."""
    wall_height_m: float = 40.0
    """Above the highest ground along each piece: higher than a car leaves the ground
    off a stock ramp. Aircraft fly over it; the plugin turns them round."""
    wall_below_m: float = 6.0
    fence_inset_m: float = 8.0
    fence_height_m: float = 1.8
    wall_fence_height_m: float = 2.4
    block_inset_m: float = 30.0
    """Roadblocks stand this far inside the edge."""
    warn_ahead_m: float = 18.0
    """Warning boards this far before (inside) a minor road's barrier."""
    vehicle_path_end_m: float = 70.0
    """Traffic paths end this far inside the edge (40 m before the block)."""
    ped_path_end_m: float = 20.0
    apron_m: float = 60.0
    sample_m: float = 12.5
    """Perimeter sampling (the terrain grid)."""
    gap_extra_m: float = 1.5
    """Each side of a crossing's width left open in the fence."""
    cliff_deg: float = 40.0
    """Ground rising outward at least this steeply across the band between the fence
    line and the edge is a natural barrier (no fence; the wall stays)."""
    sea_level_m: float = 0.0
    """The stock ocean's level in the heights' frame (game Z 0; the caller passes it in
    the ground function's frame)."""
    sea_tolerance_m: float = 0.5
    safe_ahead_m: float = 30.0
    """Safe points stand this far inside the path end on each road leaving the core."""


DEFAULT_STYLE = EdgeStyle()

BLOCK_MODELS: Mapping[str, tuple[str, ...]] = {
    # group: (the barrier across the way, extras)
    "motorway": ("helix_barrier", "ws_roadwarning_02"),
    "main": ("helix_barrier", "ws_roadwarning_02"),
    "minor": ("Gdyn_barrier17", "ws_roadwarning_02", "trafficcone"),
    "service": ("bar_gatebar01", "bar_gatebox01"),
    "track": ("bar_gatebar01", "bar_gatebox01"),
    "path": ("bar_barriergate1",),
    "rail_dead": ("sub_roadbarrier",),
    "rail_route": ("ws_roadwarning_02",),
}
"""Stock models by guard group, all in IDE files a map keeps (``data/maps/generic``).
Read from the user's ``object.dat``: ``helix_barrier`` has an immovable mass;
``Gdyn_barrier17``, ``sub_roadbarrier``, ``bar_gatebar01``, ``bar_gatebox01`` and
``bar_barriergate1`` are not in it (static, solid); the warning boards and cones are
light dynamic objects (flavour only: the wall stands behind)."""

FENCE_LOOKS: Mapping[str, str] = {"edge_wood": "wall_barnwood", "edge_wall": "wall_concrete"}
"""Fence look role -> look name in ``data/textures/stock-looks.txt``."""

BUILT = frozenset(
    {Surface.PAVED, Surface.UNDER_ROAD, Surface.ROAD, Surface.BUILDING, Surface.STAIRS}
)
FOREST = frozenset({Surface.WOOD, Surface.WOOD_EDGE, Surface.SCRUB})


@dataclass(frozen=True)
class Crossing:
    """A way that leaves the core: where it meets the edge and the guard it gets."""

    kind: str
    """``road``, ``path``, ``rail`` or ``water``."""
    group: str
    """Guard group: motorway, main, minor, service, track, path, rail_route, rail_dead,
    water, sea."""
    feature: str
    side: str
    x: float
    y: float
    """Where it meets the edge."""
    dx: float
    dy: float
    """Unit direction into the core (for water: the side's inward normal)."""
    width_m: float
    name: str | None = None
    oneway: bool = False
    level: float | None = None
    """Water level (the ground function's frame)."""

    @property
    def guard(self) -> str:
        return {
            "motorway": "concrete closure",
            "main": "concrete closure",
            "minor": "barrier, boards, cones",
            "service": "boom gate",
            "track": "boom gate",
            "path": "gate in the fence",
            "rail_route": "boards; line stays open for trains",
            "rail_dead": "barrier across the bed",
            "water": "wall only",
            "sea": "none (stock ocean)",
        }.get(self.group, "wall only")


@dataclass(frozen=True)
class Segment:
    """One perimeter sample's piece of the fence line."""

    side: str
    s0: float
    s1: float
    """Distance along the side (anticlockwise round the core from the south-west
    corner), metres."""
    cover: str
    """forest, open, built, water, sea, cliff, gap."""
    guard: str
    """The visible barrier: fence look role, ``natural``, ``gap:<feature>``, ``none``,
    ``thicket`` (woods with the edge thicket, no fence)."""
    walled: bool


@dataclass(frozen=True)
class Block:
    """A stock object of a guard."""

    model: str
    x: float
    y: float
    heading_deg: float
    """The object's +x axis heading (degrees anticlockwise from east)."""
    feature: str
    role: str


@dataclass(frozen=True, eq=False)
class EdgePlan:
    style: EdgeStyle
    half: float
    crossings: tuple[Crossing, ...]
    segments: tuple[Segment, ...]
    blocks: tuple[Block, ...]
    fences: tuple[FenceRun, ...]
    safe_points: tuple[tuple[float, float, float], ...]
    """(x, y, heading_deg) on the roads that leave the core, inside the path ends."""
    sea_sides: tuple[str, ...] = ()

    def by_group(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in self.crossings:
            out[c.group] = out.get(c.group, 0) + 1
        return dict(sorted(out.items()))

    def coverage(self) -> dict[str, float]:
        """Metres of the fence line by visible guard, and walled metres."""
        out: dict[str, float] = {}
        for s in self.segments:
            key = s.guard.split(":", 1)[0]
            out[key] = out.get(key, 0.0) + (s.s1 - s.s0)
        out["walled"] = sum(s.s1 - s.s0 for s in self.segments if s.walled)
        out["unwalled"] = sum(s.s1 - s.s0 for s in self.segments if not s.walled)
        return dict(sorted(out.items()))

    def note(self) -> str:
        cov = self.coverage()
        return (
            f"map edge: {len(self.crossings)} crossings {self.by_group()}; "
            f"{len(self.blocks)} guard objects; fence line by guard "
            + ", ".join(f"{k} {v:.0f} m" for k, v in cov.items())
            + f"; {len(self.safe_points)} safe points; sea sides {list(self.sea_sides) or 'none'}"
        )


# --------------------------------------------------------------------------------------
# Geometry helpers
# --------------------------------------------------------------------------------------


def _side_of(x: float, y: float, half: float) -> str:
    d = {
        "south": abs(y + half),
        "east": abs(x - half),
        "north": abs(y - half),
        "west": abs(x + half),
    }
    return min(SIDES, key=lambda s: (d[s], SIDES.index(s)))


def _inward(side: str) -> tuple[float, float]:
    return {"south": (0.0, 1.0), "east": (-1.0, 0.0), "north": (0.0, -1.0), "west": (1.0, 0.0)}[
        side
    ]


def _side_point(side: str, s: float, half: float, inset: float) -> tuple[float, float]:
    """The point ``s`` metres along a side (from its anticlockwise start), on the line
    ``inset`` inside the edge. Sides run: south west->east, east south->north, north
    east->west, west north->south."""
    a = -half + s
    h = half - inset
    if side == "south":
        return a, -h
    if side == "east":
        return h, a
    if side == "north":
        return -a, h
    return -h, -a


def _along(side: str, x: float, y: float, half: float) -> float:
    if side == "south":
        return x + half
    if side == "east":
        return y + half
    if side == "north":
        return half - x
    return half - y


def _box_hits(p: F64, half: float) -> list[tuple[int, float, float, float]]:
    """Where the polyline (n, >=2) meets the box outline: (segment index, t, x, y)."""
    hits = []
    for k in range(p.shape[0] - 1):
        a, b = p[k, :2], p[k + 1, :2]
        for axis in (0, 1):
            for wall in (-half, half):
                da, db = a[axis] - wall, b[axis] - wall
                if da == db or ((da > 0) == (db > 0) and da != 0 and db != 0):
                    continue
                t = da / (da - db) if da != db else 0.0
                if not 0.0 <= t <= 1.0:
                    continue
                q = a + (b - a) * t
                if abs(q[1 - axis]) <= half + 1e-6:
                    hits.append((k, float(t), float(q[0]), float(q[1])))
    return hits


# --------------------------------------------------------------------------------------
# Crossings
# --------------------------------------------------------------------------------------

_PATHS = frozenset({"footway", "path", "cycleway", "bridleway", "steps", "pedestrian"})


def _road_group(edge: RoadEdge) -> str:
    from saearth.generate.roadlook import group_of

    if not edge.for_vehicles or edge.highway in _PATHS:
        return "path"
    return group_of(edge)


def find_crossings(
    graph: RoadGraph | None,
    rail_beds: Iterable[tuple[str, F64, float, bool]] = (),
    water_rects: Iterable[tuple[float, float, float, float, float]] = (),
    *,
    half: float = CORE_HALF_M,
    style: EdgeStyle = DEFAULT_STYLE,
    touch_m: float = 0.5,
    water_border_m: float = 2.5,
) -> tuple[Crossing, ...]:
    """Every road, path, rail bed and water body that meets the edge.

    ``graph`` is clipped to the core (edges end on the edge); ``rail_beds`` are
    ``(id, points (n, >=2), width, carries trains)`` and may run past the edge;
    ``water_rects`` are ``(x0, y0, x1, y1, level)`` (the stock water planes stop 2 m
    inside the edge)."""
    out: list[Crossing] = []
    if graph is not None:
        for e in sorted(graph.edges, key=lambda q: q.id):
            if e.tunnel:
                continue
            p = np.asarray(e.points, dtype=np.float64)
            if p.shape[0] < 2:
                continue
            for end, nxt in ((0, 1), (-1, -2)):
                x, y = float(p[end, 0]), float(p[end, 1])
                if max(abs(x), abs(y)) < half - touch_m:
                    continue
                d = p[nxt, :2] - p[end, :2]
                n = float(np.hypot(*d))
                if n < 1e-6:
                    continue
                side = _side_of(x, y, half)
                out.append(
                    Crossing(
                        "path" if _road_group(e) == "path" else "road",
                        _road_group(e),
                        e.id,
                        side,
                        x,
                        y,
                        float(d[0] / n),
                        float(d[1] / n),
                        float(e.width_m),
                        e.name,
                        bool(e.oneway),
                    )
                )
    for bed_id, pts, width, trains in sorted(rail_beds, key=lambda b: b[0]):
        p = np.asarray(pts, dtype=np.float64)
        for k, _t, x, y in _box_hits(p, half):
            side = _side_of(x, y, half)
            a, b = p[k, :2], p[k + 1, :2]
            d = b - a
            n = float(np.hypot(*d))
            if n < 1e-6:
                continue
            u = d / n
            ix, iy = _inward(side)
            if u[0] * ix + u[1] * iy < 0:
                u = -u
            out.append(
                Crossing(
                    "rail",
                    "rail_route" if trains else "rail_dead",
                    bed_id,
                    side,
                    x,
                    y,
                    float(u[0]),
                    float(u[1]),
                    float(width),
                )
            )
    # Water: runs of water planes along each side, one crossing per run.
    rects = sorted(water_rects)
    for side in SIDES:
        spans: list[tuple[float, float, float]] = []
        for x0, y0, x1, y1, lv in rects:
            if side == "south" and y0 <= -half + water_border_m:
                spans.append((x0 + half, x1 + half, lv))
            elif side == "north" and y1 >= half - water_border_m:
                spans.append((half - x1, half - x0, lv))
            elif side == "east" and x1 >= half - water_border_m:
                spans.append((y0 + half, y1 + half, lv))
            elif side == "west" and x0 <= -half + water_border_m:
                spans.append((half - y1, half - y0, lv))
        spans.sort()
        merged: list[list[float]] = []
        for sa, sb, lv in spans:
            if merged and sa <= merged[-1][1] + 4.0:
                merged[-1][1] = max(merged[-1][1], sb)
                merged[-1][2] = max(merged[-1][2], lv)
            else:
                merged.append([sa, sb, lv])
        for sa, sb, lv in merged:
            mid = (sa + sb) / 2
            x, y = _side_point(side, mid, half, 0.0)
            ix, iy = _inward(side)
            sea = abs(lv - style.sea_level_m) <= style.sea_tolerance_m
            out.append(
                Crossing(
                    "water",
                    "sea" if sea else "water",
                    f"water:{side}:{sa:.0f}",
                    side,
                    x,
                    y,
                    ix,
                    iy,
                    float(sb - sa),
                    level=float(lv),
                )
            )
    return tuple(out)


# --------------------------------------------------------------------------------------
# The perimeter
# --------------------------------------------------------------------------------------


def _cover_at(
    x: float, y: float, surfaces: NDArray[np.integer] | None, spacing: float, origin: float
) -> str:
    if surfaces is None:
        return "open"
    r = min(max(int((y - origin) // spacing), 0), surfaces.shape[0] - 1)
    c = min(max(int((x - origin) // spacing), 0), surfaces.shape[1] - 1)
    v = Surface(int(surfaces[r, c]))
    if v in BUILT:
        return "built"
    if v in FOREST:
        return "forest"
    if v == Surface.RIVER_BED:
        return "water"
    return "open"


def plan_edge(
    ground: Ground,
    *,
    graph: RoadGraph | None = None,
    rail_beds: Iterable[tuple[str, F64, float, bool]] = (),
    water_rects: Iterable[tuple[float, float, float, float, float]] = (),
    surfaces: NDArray[np.integer] | None = None,
    spacing: float = 12.5,
    half: float = CORE_HALF_M,
    style: EdgeStyle = DEFAULT_STYLE,
    forest_fence: bool = True,
) -> EdgePlan:
    """The guards of the whole perimeter. ``ground(x, y)`` is the drawn ground (road
    surface where there is one); ``surfaces`` the cover class per terrain cell
    (``SurfaceGrid.classes``) on the grid of ``spacing`` from ``-half``.

    ``forest_fence`` False (the edge thicket of ``generate.thicket`` is planted): a
    segment whose cover is forest gets no visible fence, its guard is ``thicket``; the
    invisible wall stays (the owner's decision of 2026-11-27, docs/spikes/41)."""
    rects = sorted(water_rects)
    crossings = find_crossings(graph, rail_beds, rects, half=half, style=style)
    side_len = 2 * half
    # Gaps along each side: (s0, s1, crossing).
    gaps: dict[str, list[tuple[float, float, Crossing]]] = {s: [] for s in SIDES}
    for c in crossings:
        if c.kind == "water":
            continue
        s = _along(c.side, c.x, c.y, half)
        # The way's width across the fence line (oblique crossings are wider).
        ix, iy = _inward(c.side)
        cosang = max(abs(c.dx * ix + c.dy * iy), 0.3)
        w = c.width_m / cosang / 2 + style.gap_extra_m
        if c.group == "path":
            w = max(w, 3.5)
        gaps[c.side].append((s - w, s + w, c))

    def water_level(x: float, y: float) -> float | None:
        for x0, y0, x1, y1, lv in rects:
            if x0 - 2.5 <= x <= x1 + 2.5 and y0 - 2.5 <= y <= y1 + 2.5:
                return lv
        return None

    segments: list[Segment] = []
    n = round(side_len / style.sample_m)
    for side in SIDES:
        ix, iy = _inward(side)
        for k in range(n):
            s0, s1 = k * style.sample_m, (k + 1) * style.sample_m
            sm = (s0 + s1) / 2
            fx, fy = _side_point(side, sm, half, style.fence_inset_m)
            ex, ey = _side_point(side, sm, half, 0.0)
            gap = next((c for a, b, c in gaps[side] if a < s1 and b > s0), None)
            lv = water_level(fx, fy)
            if lv is None:
                lv = water_level(ex - ix * style.wall_inset_m, ey - iy * style.wall_inset_m)
            if lv is not None and abs(lv - style.sea_level_m) <= style.sea_tolerance_m:
                segments.append(Segment(side, s0, s1, "sea", "none", False))
                continue
            if gap is not None:
                segments.append(Segment(side, s0, s1, "gap", f"gap:{gap.feature}", True))
                continue
            if lv is not None:
                segments.append(Segment(side, s0, s1, "water", "natural", True))
                continue
            zf = float(ground(np.array([fx]), np.array([fy]))[0])
            ze = float(ground(np.array([ex]), np.array([ey]))[0])
            rise = ze - zf
            if rise >= math.tan(math.radians(style.cliff_deg)) * style.fence_inset_m:
                segments.append(Segment(side, s0, s1, "cliff", "natural", True))
                continue
            cover = _cover_at(fx, fy, surfaces, spacing, -half)
            if cover == "water":
                segments.append(Segment(side, s0, s1, "water", "natural", True))
                continue
            if cover == "built":
                role = "edge_wall"
            elif cover == "forest" and not forest_fence:
                role = "thicket"
            else:
                role = "edge_wood"
            segments.append(Segment(side, s0, s1, cover, role, True))
    sea_sides = tuple(
        s
        for s in SIDES
        if sum(1 for g in segments if g.side == s and g.cover == "sea") * 2
        > sum(1 for g in segments if g.side == s)
    )
    fences = _fence_runs(segments, gaps, half, style)
    blocks = _blocks(crossings, style, half)
    # A path's gate belongs in a fence: where neither side of the gap has one (a
    # thicket, a cliff, water), the gate would stand alone in the open (docs/spikes/46).
    fenced = set(FENCE_LOOKS)
    lone: set[str] = set()
    for side in SIDES:
        segs = [g for g in segments if g.side == side]
        for k, g in enumerate(segs):
            if g.cover != "gap":
                continue
            feature = g.guard.removeprefix("gap:")
            before = next((x for x in reversed(segs[:k]) if x.cover != "gap"), None)
            after = next((x for x in segs[k + 1 :] if x.cover != "gap"), None)
            if not any(x is not None and x.guard in fenced for x in (before, after)):
                lone.add(feature)
    path_features = {c.feature for c in crossings if c.group == "path"}
    blocks = tuple(b for b in blocks if not (b.feature in lone and b.feature in path_features))
    safe = _safe_points(crossings, half, style)
    return EdgePlan(style, half, crossings, tuple(segments), blocks, fences, safe, sea_sides)


def _fence_runs(
    segments: Sequence[Segment],
    gaps: Mapping[str, Sequence[tuple[float, float, Crossing]]],
    half: float,
    style: EdgeStyle,
) -> tuple[FenceRun, ...]:
    """Fence runs along the fence line: consecutive samples of one look, cut exactly at
    the gaps, sampled every 2 m."""
    runs: list[FenceRun] = []
    for side in SIDES:
        segs = [s for s in segments if s.side == side]
        cuts = sorted((a, b) for a, b, _ in gaps[side])
        for role, group in itertools.groupby(segs, key=lambda s: s.guard):
            items = list(group)
            if role not in FENCE_LOOKS:
                continue
            a, b = items[0].s0, items[-1].s1
            # Fence lines meet at the corners: run on to the corner of the fence square.
            if a <= 0.0:
                a = style.fence_inset_m
            if b >= 2 * half:
                b = 2 * half - style.fence_inset_m
            pieces = [(a, b)]
            for ca, cb in cuts:
                nxt = []
                for pa, pb in pieces:
                    if cb <= pa or ca >= pb:
                        nxt.append((pa, pb))
                        continue
                    if ca > pa:
                        nxt.append((pa, ca))
                    if cb < pb:
                        nxt.append((cb, pb))
                pieces = nxt
            for pa, pb in pieces:
                if pb - pa < 1.0:
                    continue
                count = max(math.ceil((pb - pa) / 2.0), 1)
                ss = np.linspace(pa, pb, count + 1)
                pts = np.array([_side_point(side, float(s), half, style.fence_inset_m) for s in ss])
                height = style.wall_fence_height_m if role == "edge_wall" else style.fence_height_m
                runs.append(
                    FenceRun(
                        id=f"edge:{side}:{pa:.1f}",
                        feature=f"edge:{side}",
                        kind="edge",
                        look=role,
                        points=pts,
                        height_m=height,
                        thick_m=0.0,
                    )
                )
    return tuple(sorted(runs, key=lambda r: r.id))


def _clusters(crossings: Sequence[Crossing], half: float, gap_m: float = 6.0) -> list[Crossing]:
    """Road crossings of one group and side whose carriageways lie within ``gap_m`` of
    each other along the edge (the two halves of a divided road, a slip road beside its
    main road) as one crossing spanning them all; other crossings as they are."""
    out: list[Crossing] = []
    keyed: dict[tuple[str, str], list[Crossing]] = {}
    for c in crossings:
        if c.kind == "road":
            keyed.setdefault((c.side, c.group), []).append(c)
        else:
            out.append(c)
    for (side, _group), items in sorted(keyed.items()):
        items.sort(key=lambda c: (_along(side, c.x, c.y, half), c.feature))
        run: list[Crossing] = []

        def flush(run: list[Crossing], side: str = side) -> None:
            if len(run) == 1:
                out.append(run[0])
                return
            lo = min(_along(side, c.x, c.y, half) - c.width_m / 2 for c in run)
            hi = max(_along(side, c.x, c.y, half) + c.width_m / 2 for c in run)
            x, y = _side_point(side, (lo + hi) / 2, half, 0.0)
            ix, iy = _inward(side)
            dx = sum(c.dx for c in run)
            dy = sum(c.dy for c in run)
            n = math.hypot(dx, dy)
            dx, dy = (dx / n, dy / n) if n > 1e-6 else (ix, iy)
            first = run[0]
            out.append(
                Crossing(
                    first.kind,
                    first.group,
                    "+".join(c.feature for c in run),
                    side,
                    x,
                    y,
                    dx,
                    dy,
                    hi - lo,
                    first.name or next((c.name for c in run if c.name), None),
                    False,
                )
            )

        for c in items:
            if run:
                prev = run[-1]
                gap = (_along(side, c.x, c.y, half) - c.width_m / 2) - (
                    _along(side, prev.x, prev.y, half) + prev.width_m / 2
                )
                if gap > gap_m:
                    flush(run)
                    run = []
            run.append(c)
        if run:
            flush(run)
    return out


def _blocks(crossings: Sequence[Crossing], style: EdgeStyle, half: float) -> tuple[Block, ...]:
    """Stock pieces of each crossing's guard. Positions are object centres; headings
    turn the object's long side across the way (``Block.heading_deg`` is for a model
    long along its x axis; ``place_blocks`` corrects by the model's own box). Light
    dynamic pieces (cones, boards) are kept few: they live in the game's object pool."""
    out: list[Block] = []
    for c in _clusters(crossings, half):
        if c.kind == "water":
            continue
        models = BLOCK_MODELS.get(c.group)
        if not models:
            continue
        across = math.degrees(math.atan2(c.dx, -c.dy))  # +x across the way
        facing = math.degrees(math.atan2(c.dy, c.dx))  # +x into the core
        px, py = -c.dy, c.dx  # unit across
        inset = style.fence_inset_m if c.group in ("path", "rail_route") else style.block_inset_m
        bx, by = c.x + c.dx * inset, c.y + c.dy * inset
        half_w = c.width_m / 2
        if c.group == "rail_route":
            for sgn in (1.0, -1.0):
                off = half_w + 2.0
                out.append(
                    Block(
                        models[0],
                        bx + px * off * sgn,
                        by + py * off * sgn,
                        facing,
                        c.feature,
                        "board",
                    )
                )
            continue
        if c.group in ("minor", "rail_dead") and c.width_m > 9.0:
            # Wider than one piece: a row of them, slightly overlapping.
            count = math.ceil((c.width_m + 1.0) / 9.0)
            for k in range(count):
                off = (k - (count - 1) / 2) * min(9.0, (c.width_m + 1.0) / count)
                out.append(
                    Block(models[0], bx + px * off, by + py * off, across, c.feature, "barrier")
                )
        elif c.group in ("motorway", "main") and c.width_m > 27.0:
            count = math.ceil((c.width_m + 2.0) / 27.0)
            for k in range(count):
                off = (k - (count - 1) / 2) * 27.0
                out.append(
                    Block(models[0], bx + px * off, by + py * off, across, c.feature, "barrier")
                )
        else:
            out.append(Block(models[0], bx, by, across, c.feature, "barrier"))
        if c.group == "minor" and len(models) > 2:
            # A warning board on the right-hand verge and two cones in front.
            wx = c.x + c.dx * (inset + style.warn_ahead_m)
            wy = c.y + c.dy * (inset + style.warn_ahead_m)
            off = half_w + 0.8
            out.append(Block(models[1], wx - px * off, wy - py * off, facing, c.feature, "board"))
            cx, cy = c.x + c.dx * (inset + 6.0), c.y + c.dy * (inset + 6.0)
            for sgn in (1.0, -1.0):
                off = max(half_w - 1.5, 0.5) * sgn
                out.append(
                    Block(models[2], cx + px * off, cy + py * off, facing, c.feature, "cone")
                )
        if c.group in ("service", "track") and len(models) > 1:
            off = half_w + 1.2
            out.append(Block(models[1], bx + px * off, by + py * off, across, c.feature, "gatebox"))
    return tuple(sorted(out, key=lambda b: (b.feature, b.role, b.x, b.y)))


def _safe_points(
    crossings: Sequence[Crossing], half: float, style: EdgeStyle
) -> tuple[tuple[float, float, float], ...]:
    out = []
    for c in crossings:
        if c.kind != "road":
            continue
        d = style.vehicle_path_end_m + style.safe_ahead_m
        x, y = c.x + c.dx * d, c.y + c.dy * d
        if max(abs(x), abs(y)) > half - style.block_inset_m:
            continue
        out.append(
            (round(x, 1), round(y, 1), round(math.degrees(math.atan2(c.dy, c.dx)) - 90.0, 1))
        )
    return tuple(sorted(set(out)))


# --------------------------------------------------------------------------------------
# Placing the stock pieces
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PlacedBlock:
    model: str
    model_id: int
    x: float
    y: float
    z: float
    """Object origin (the ground function's frame)."""
    heading_deg: float
    feature: str
    role: str


def place_blocks(
    plan: EdgePlan,
    boxes: Mapping[str, tuple[int, Sequence[float]]],
    ground: Ground,
) -> tuple[tuple[PlacedBlock, ...], tuple[str, ...]]:
    """Origins and headings of the plan's blocks. ``boxes``: model name -> (id, model
    box (min x, min y, min z, max x, max y, max z)). The model's long side goes across
    the way; its base stands on the lowest ground under its footprint. Returns the
    placed blocks and the models missing from ``boxes``."""
    out: list[PlacedBlock] = []
    missing: set[str] = set()
    for b in plan.blocks:
        got = boxes.get(b.model)
        if got is None:
            missing.add(b.model)
            continue
        mid, box = got
        x0, y0, z0, x1, y1, _z1 = (float(v) for v in box)
        heading = b.heading_deg
        if b.role in ("barrier", "gatebox") and (y1 - y0) > (x1 - x0):
            heading -= 90.0  # long along y: turn so y goes across
        h = math.radians(heading)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        ox = b.x - (cx * math.cos(h) - cy * math.sin(h))
        oy = b.y - (cx * math.sin(h) + cy * math.cos(h))
        # Ground under the footprint's ends and centre: stand on the lowest, so a piece
        # across a slope sinks into the uphill side instead of floating over the
        # downhill one (docs/spikes/46).
        corners = np.array([[x0, cy], [x1, cy], [cx, cy], [cx, y0], [cx, y1]])
        wx = ox + corners[:, 0] * math.cos(h) - corners[:, 1] * math.sin(h)
        wy = oy + corners[:, 0] * math.sin(h) + corners[:, 1] * math.cos(h)
        z = float(np.min(ground(wx, wy))) - z0
        out.append(
            PlacedBlock(
                b.model,
                int(mid),
                round(ox, 3),
                round(oy, 3),
                round(z, 3),
                round(heading % 360.0, 3),
                b.feature,
                b.role,
            )
        )
    return tuple(out), tuple(sorted(missing))


# --------------------------------------------------------------------------------------
# Wall, apron and fences as structures
# --------------------------------------------------------------------------------------


def edge_structures(
    plan: EdgePlan,
    ground: Ground,
    *,
    fence: bool = True,
    apron: bool = True,
) -> Structures:
    """The invisible wall and the apron (collision only) and the fences (drawn and
    collided), per 250 m tile, in the bridges' structure form. Positions in the ground
    function's frame."""
    st = plan.style
    half = plan.half
    coll: dict[int, list[tuple[F64, int]]] = {}

    def add(tri: F64, surface: Surface) -> None:
        mid = tri.mean(axis=0)
        t = tile_index(
            float(min(max(mid[0], -half), half - 1e-3)), float(min(max(mid[1], -half), half - 1e-3))
        )
        coll.setdefault(t, []).append((tri, int(surface)))

    def quad(a: F64, b: F64, c: F64, d: F64, surface: Surface) -> None:
        add(np.array([a, b, c]), surface)
        add(np.array([a, c, d]), surface)

    walled = {(s.side, round(s.s0, 3)) for s in plan.segments if s.walled}
    sea = {(s.side, round(s.s0, 3)) for s in plan.segments if not s.walled}
    n = round(2 * half / st.sample_m)
    for side in SIDES:
        ss = np.arange(n + 1) * st.sample_m
        # Walls run past the corners so the sides overlap there.
        ss_ext = ss.copy()
        ss_ext[0] -= st.wall_thick_m + st.wall_inset_m
        ss_ext[-1] += st.wall_thick_m + st.wall_inset_m
        for inset in (st.wall_inset_m, st.wall_inset_m + st.wall_thick_m):
            pts = np.array([_side_point(side, float(s), half, inset) for s in ss_ext])
            # Ground along the wall line and under its two faces' midpoints.
            g = np.asarray(ground(pts[:, 0], pts[:, 1]), dtype=np.float64)
            mids = (pts[:-1] + pts[1:]) / 2
            gm = np.asarray(ground(mids[:, 0], mids[:, 1]), dtype=np.float64)
            for k in range(n):
                if (side, round(float(ss[k]), 3)) not in walled:
                    continue
                lo = min(g[k], g[k + 1], gm[k]) - st.wall_below_m
                hi = max(g[k], g[k + 1], gm[k]) + st.wall_height_m
                a = np.array([pts[k, 0], pts[k, 1], lo])
                b = np.array([pts[k + 1, 0], pts[k + 1, 1], lo])
                quad(a, b, np.array([*pts[k + 1], hi]), np.array([*pts[k], hi]), Surface.BUILDING)
        if apron:
            edge = np.array([_side_point(side, float(s), half, 0.0) for s in ss])
            out = np.array([_side_point(side, float(s), half, -st.apron_m) for s in ss])
            ge = np.asarray(ground(edge[:, 0], edge[:, 1]), dtype=np.float64)
            for k in range(n):
                if (side, round(float(ss[k]), 3)) in sea:
                    continue
                za, zb = ge[k] - 0.3, ge[k + 1] - 0.3
                quad(
                    np.array([*edge[k], za]),
                    np.array([*out[k], za]),
                    np.array([*out[k + 1], zb]),
                    np.array([*edge[k + 1], zb]),
                    Surface.ROCK,
                )
    if apron:
        # Corner squares of the apron at the corner's ground.
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            z = float(ground(np.array([sx * half]), np.array([sy * half]))[0]) - 0.3
            c0 = np.array([sx * half, sy * half, z])
            c1 = np.array([sx * (half + st.apron_m), sy * half, z])
            c2 = np.array([sx * (half + st.apron_m), sy * (half + st.apron_m), z])
            c3 = np.array([sx * half, sy * (half + st.apron_m), z])
            quad(c0, c1, c2, c3, Surface.ROCK)
    collision: dict[int, CollisionTile] = {}
    for key in sorted(coll):
        tris = np.stack([t for t, _ in coll[key]])
        nt = tris.shape[0]
        collision[key] = CollisionTile(
            key,
            tris.reshape(-1, 3),
            np.arange(nt * 3, dtype=np.int64).reshape(-1, 3),
            np.array([s for _, s in coll[key]], dtype=np.uint8),
        )
    base = Structures({}, collision, (), {})
    if not fence or not plan.fences:
        return base
    from saearth.generate.kit_fences import fence_structures, merge_structures

    fences = fence_structures(plan.fences, FENCE_LOOKS, ground)
    return merge_structures(fences, base)


# --------------------------------------------------------------------------------------
# Keep-outs for the kit, props and stands
# --------------------------------------------------------------------------------------


def keep_edges(plan: EdgePlan, margin: float = 1.0) -> tuple[RoadEdge, ...]:
    """The fence line and every guard object as keep-out edges (``highway`` "edge"),
    for stages that take keep-outs as edges; never part of the road graph."""
    out: list[RoadEdge] = []
    for r in plan.fences:
        pts = tuple((float(x), float(y)) for x, y in np.asarray(r.points)[:, :2])
        if len(pts) >= 2:
            out.append(_keep(r.id, pts, 2 * margin + 0.4))
    for k, b in enumerate(plan.blocks):
        h = math.radians(b.heading_deg)
        size = {"barrier": 15.0, "board": 0.6, "cone": 0.4, "gatebox": 1.0}.get(b.role, 2.0)
        dx, dy = math.cos(h) * size, math.sin(h) * size
        pts = ((b.x - dx, b.y - dy), (b.x + dx, b.y + dy))
        out.append(_keep(f"edge-block:{k}", pts, 2.0 + 2 * margin))
    return tuple(out)


def _keep(eid: str, pts: tuple[tuple[float, float], ...], width: float) -> RoadEdge:
    return RoadEdge(
        id=eid,
        start=f"{eid}@a",
        end=f"{eid}@b",
        points=pts,
        highway="edge",
        mode="vehicle",
        lanes_forward=0,
        lanes_backward=0,
        width_m=width,
        width_source="tag",
        oneway=False,
        speed_kmh=0.0,
    )


# --------------------------------------------------------------------------------------
# Traffic paths
# --------------------------------------------------------------------------------------


def _clip_polyline(p: F64, lim: float) -> list[tuple[F64, bool, bool]]:
    """Pieces of a polyline (n, 3) inside the square ``|x|, |y| <= lim``: (points, the
    piece starts at the original start, ends at the original end)."""
    inside = (np.abs(p[:, 0]) <= lim) & (np.abs(p[:, 1]) <= lim)
    pieces: list[tuple[F64, bool, bool]] = []
    cur: list[F64] = []
    start_orig = False

    def cross(a: F64, b: F64) -> F64:
        # The point where a -> b crosses the square (a inside, b outside or reverse).
        lo, hi = 0.0, 1.0
        a_in = abs(a[0]) <= lim and abs(a[1]) <= lim
        for _ in range(40):
            m = (lo + hi) / 2
            q = a + (b - a) * m
            q_in = abs(q[0]) <= lim and abs(q[1]) <= lim
            if q_in == a_in:
                lo = m
            else:
                hi = m
        return a + (b - a) * (lo if a_in else hi)

    for k in range(p.shape[0]):
        if inside[k]:
            if not cur:
                if k == 0:
                    start_orig = True
                else:
                    cur.append(cross(p[k], p[k - 1]))
                    start_orig = False
            cur.append(p[k])
        else:
            if cur:
                cur.append(cross(p[k - 1], p[k]))
                pieces.append((np.array(cur), start_orig, False))
                cur = []
    if cur:
        pieces.append((np.array(cur), start_orig, True))
    return [
        q
        for q in pieces
        if q[0].shape[0] >= 2 and float(np.hypot(*np.diff(q[0][:, :2], axis=0).T).sum()) > 1.0
    ]


TURN_ROUND_REACH_M = 60.0
"""A one-way end cut at the edge is joined to a way back in at most this far away."""


def _turn_arc(  # type: ignore[no-untyped-def]
    p, q, t: tuple[float, float], steps: int = 8
) -> tuple[tuple[float, float, float], ...]:
    """Interior points of a half circle from graph node ``p`` to ``q`` bulging along the
    travel direction ``t`` (towards the edge), so the turn round is one smooth U-turn
    across the median instead of two right angles (flattened to at most 15 m ahead)."""
    dx, dy = q.x - p.x, q.y - p.y
    r = math.hypot(dx, dy) / 2
    if r < 1.0:
        return ()
    ux, uy = dx / (2 * r), dy / (2 * r)
    # the part of t across the chord, pointing forward
    fx, fy = t[0] - (t[0] * ux + t[1] * uy) * ux, t[1] - (t[0] * ux + t[1] * uy) * uy
    fn = math.hypot(fx, fy)
    if fn < 1e-6:
        fx, fy, fn = -uy, ux, 1.0
    fx, fy = fx / fn, fy / fn
    cx, cy = (p.x + q.x) / 2, (p.y + q.y) / 2
    ahead = min(r, 15.0)  # stay well short of the block (40 m further on)
    pts = []
    for k in range(1, steps):
        th = math.pi * k / steps
        c, sn = math.cos(th), math.sin(th)
        pts.append(
            (
                round(cx - ux * r * c + fx * ahead * sn, 3),
                round(cy - uy * r * c + fy * ahead * sn, 3),
                round(p.z + (q.z - p.z) * k / steps, 3),
            )
        )
    return tuple(pts)


def _prune_sinks(edges: Sequence[Any]) -> tuple[list[Any], int]:
    """Vehicle edges without the ones that lead only into a node no car can leave (every
    lane there arrives; a two-way dead end is fine: cars turn round on it), repeated
    until none is left. Returns (edges, links removed)."""
    edges = list(edges)
    removed = 0
    while True:
        leaves: dict[int, int] = {}
        arrives: dict[int, int] = {}
        for e in edges:
            if e.lanes_forward > 0:
                leaves[e.a] = leaves.get(e.a, 0) + 1
                arrives[e.b] = arrives.get(e.b, 0) + 1
            if e.lanes_backward > 0:
                leaves[e.b] = leaves.get(e.b, 0) + 1
                arrives[e.a] = arrives.get(e.a, 0) + 1
        sinks = {n for n in arrives if not leaves.get(n)}
        if not sinks:
            return edges, removed
        keep = [
            e
            for e in edges
            if not (
                (e.lanes_forward > 0 and e.b in sinks) or (e.lanes_backward > 0 and e.a in sinks)
            )
        ]
        removed += len(edges) - len(keep)
        edges = keep


def trim_paths(pg, half: float = CORE_HALF_M, style: EdgeStyle = DEFAULT_STYLE):  # type: ignore[no-untyped-def]
    """The path graph with every vehicle path ending ``vehicle_path_end_m`` and every
    ped path ``ped_path_end_m`` inside the edge; one-way carriageways cut there get a
    turn-round link to the nearest cut carriageway leading back in. Returns
    ``(path graph, note)``."""
    from dataclasses import replace

    from saearth.generate import pathnodes

    def trim(nodes, edges, lim, vehicle: bool):  # type: ignore[no-untyped-def]
        nodes = dict(nodes)
        next_id = max(nodes, default=-1) + 1
        out = []
        # (node, "in" | "out" | "two", travel direction towards the edge, on a bridge) of
        # cut ends: "in" ends a one-way carriageway heading out, "out" starts one leading
        # back in.
        cut_ends: list[tuple[int, str, tuple[float, float], bool]] = []
        cut = 0

        def heading(q0: F64, q1: F64) -> tuple[float, float]:
            d = q1[:2] - q0[:2]
            n = float(np.hypot(*d)) or 1.0
            return float(d[0] / n), float(d[1] / n)

        for e in edges:
            a, b = nodes[e.a], nodes[e.b]
            p = np.array([(a.x, a.y, a.z), *e.points, (b.x, b.y, b.z)], dtype=np.float64)
            if (np.abs(p[:, :2]) <= lim).all():
                out.append(e)
                continue
            cut += 1
            for piece, from_a, to_b in _clip_polyline(p, lim):
                na = e.a
                nb = e.b
                if not from_a:
                    na = next_id
                    next_id += 1
                    q0 = piece[0]
                    nodes[na] = pathnodes.GraphNode(float(q0[0]), float(q0[1]), float(q0[2]))
                if not to_b:
                    nb = next_id
                    next_id += 1
                    q1 = piece[-1]
                    nodes[nb] = pathnodes.GraphNode(float(q1[0]), float(q1[1]), float(q1[2]))
                interior = tuple(tuple(float(v) for v in q) for q in piece[1:-1])
                out.append(replace(e, a=na, b=nb, points=interior))
                if not vehicle:
                    continue
                one_way = e.lanes_forward == 0 or e.lanes_backward == 0
                fwd = e.lanes_forward > 0
                if not to_b:
                    kind = ("in" if fwd else "out") if one_way else "two"
                    cut_ends.append((nb, kind, heading(piece[-2], piece[-1]), e.bridge))
                if not from_a:
                    kind = ("out" if fwd else "in") if one_way else "two"
                    cut_ends.append((na, kind, heading(piece[1], piece[0]), e.bridge))
        used = {n for e in out for n in (e.a, e.b)}
        nodes = {k: v for k, v in sorted(nodes.items()) if k in used}
        links = 0
        pruned = 0
        if vehicle:
            # A one-way carriageway cut short at grade: link its end to the start of the
            # nearest cut carriageway leading back in (the other half of a divided road)
            # with a U-turn across the median (kept open of rails, ``bridges``). Never on a
            # bridge: the gap between two decks has nothing to drive on.
            starts = [n for n, kind, _, br in cut_ends if kind == "out" and not br]
            for n, kind, t, br in sorted(cut_ends):
                if kind != "in" or br or n not in nodes or not starts:
                    continue
                p = nodes[n]

                def dist(m: int, p=p) -> float:  # type: ignore[no-untyped-def]
                    return math.hypot(nodes[m].x - p.x, nodes[m].y - p.y)

                best = min(starts, key=lambda m: (dist(m), m))
                if dist(best) > TURN_ROUND_REACH_M:
                    continue
                out.append(
                    pathnodes.VehicleEdge(
                        n,
                        best,
                        points=_turn_arc(p, nodes[best], t),
                        lanes_forward=1,
                        lanes_backward=0,
                        width=7.0,
                    )
                )
                links += 1
            # Whatever one-way stub is left with no way on and no way back (a link road
            # on a bridge, an exit with no partner) loses its traffic back to the last
            # node where traffic can go elsewhere: no car is sent where it must stop.
            out, pruned = _prune_sinks(out)
            used = {n for e in out for n in (e.a, e.b)}
            nodes = {k: v for k, v in nodes.items() if k in used}
        return nodes, out, cut, (links, pruned)

    vn, ve, vcut, (links, pruned) = trim(
        pg.vehicle.nodes, pg.vehicle.edges, half - style.vehicle_path_end_m, True
    )
    pn, pe, pcut, _ = trim(pg.ped.nodes, pg.ped.edges, half - style.ped_path_end_m, False)
    new = pathnodes.PathGraph(
        vehicle=pathnodes.RoadGraph(nodes=vn, edges=ve),
        ped=pathnodes.PedGraph(nodes=pn, edges=pe),
    )
    note = (
        f"paths at the edge: {vcut} vehicle and {pcut} ped edges cut "
        f"{style.vehicle_path_end_m:.0f} / {style.ped_path_end_m:.0f} m inside, "
        f"{links} turn-round links, {pruned} one-way stub links without a way back taken "
        f"out of traffic"
    )
    return new, note


# --------------------------------------------------------------------------------------
# The perimeter audit on built collision
# --------------------------------------------------------------------------------------


def audit_walls(
    meshes: Iterable[tuple[F64, NDArray[np.int64]]],
    ground: Ground,
    *,
    half: float = CORE_HALF_M,
    step_m: float = 1.0,
    probe_in_m: float = 20.0,
    probe_out_m: float = 5.0,
    heights: Sequence[float] = (0.5, 2.0, 10.0, 25.0),
    skip: Callable[[str, float], bool] | None = None,
    bin_m: float = 10.0,
) -> dict[str, Any]:
    """Walk the whole perimeter every ``step_m`` and test, at each height above the
    ground, a horizontal probe from ``probe_in_m`` inside the edge to ``probe_out_m``
    outside it against the collision triangles (world positions, the ground's frame).
    Returns the probe count, the blocked probes, the open metres and the open stretches
    (side, from, to metres along it); ``skip``-ped probes (open sea) are not counted."""
    tris = [np.asarray(p, dtype=np.float64)[np.asarray(t)] for p, t in meshes if len(t)]
    T = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
    open_runs: list[tuple[str, float, float]] = []
    total = 0
    blocked = 0
    for side in SIDES:
        ix, iy = _inward(side)
        # Depth inside the edge and distance along the side of every triangle corner.
        depth = np.empty(T.shape[:2])
        along = np.empty(T.shape[:2])
        for k in range(3):
            x, y = T[:, k, 0], T[:, k, 1]
            if side == "south":
                depth[:, k], along[:, k] = y + half, x + half
            elif side == "east":
                depth[:, k], along[:, k] = half - x, y + half
            elif side == "north":
                depth[:, k], along[:, k] = half - y, half - x
            else:
                depth[:, k], along[:, k] = x + half, half - y
        near = (depth.min(axis=1) <= probe_in_m) & (depth.max(axis=1) >= -probe_out_m)
        Ts, amin, amax = T[near], along[near].min(axis=1), along[near].max(axis=1)
        zmin, zmax = Ts[:, :, 2].min(axis=1), Ts[:, :, 2].max(axis=1)
        bins: dict[int, list[int]] = {}
        for ti, (a0, a1) in enumerate(zip(amin, amax, strict=True)):
            for b in range(math.floor(a0 / bin_m), math.floor(a1 / bin_m) + 1):
                bins.setdefault(b, []).append(ti)
        n = round(2 * half / step_m)
        # The ground under every probe of the side in one call (the ground is a function
        # of each point alone, so each value is the one a call per probe gives).
        gx_all, gy_all = [], []
        for k in range(n):
            ex, ey = _side_point(side, (k + 0.5) * step_m, half, 0.0)
            gx_all.append(ex + ix * 3.0)
            gy_all.append(ey + iy * 3.0)
        gz_all = ground(np.array(gx_all), np.array(gy_all)) if n else np.zeros(0)
        bin_rows = {b: np.array(v, dtype=np.int64) for b, v in bins.items()}
        no_rows = np.array([], dtype=np.int64)
        run_start: float | None = None
        for k in range(n):
            s = (k + 0.5) * step_m
            if skip is not None and skip(side, s):
                if run_start is not None:
                    open_runs.append((side, run_start, s - step_m / 2))
                    run_start = None
                continue
            ex, ey = _side_point(side, s, half, 0.0)
            pa = np.array([ex + ix * probe_in_m, ey + iy * probe_in_m])
            pb = np.array([ex - ix * probe_out_m, ey - iy * probe_out_m])
            gz = float(gz_all[k])
            idx = bin_rows.get(math.floor(s / bin_m), no_rows)
            ok = True
            for hz in heights:
                z = gz + hz
                sel = idx[(zmin[idx] <= z) & (zmax[idx] >= z)] if idx.size else idx
                if not _segment_hits(Ts[sel], np.array([*pa, z]), np.array([*pb, z])):
                    ok = False
                    break
            total += 1
            if ok:
                blocked += 1
                if run_start is not None:
                    open_runs.append((side, run_start, s - step_m / 2))
                    run_start = None
            elif run_start is None:
                run_start = s - step_m / 2
        if run_start is not None:
            open_runs.append((side, run_start, 2 * half))
    return {
        "probes": total,
        "blocked": blocked,
        "open_m": (total - blocked) * step_m,
        "open_stretches": open_runs,
    }


def _segment_hits(tris: F64, a: F64, b: F64) -> bool:
    """Does the segment a-b cross any triangle (Moller-Trumbore, vectorised)."""
    if tris.shape[0] == 0:
        return False
    d = b - a
    v0, v1, v2 = tris[:, 0], tris[:, 1], tris[:, 2]
    e1, e2 = v1 - v0, v2 - v0
    p = _cross3(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    t = a - v0
    u = np.einsum("ij,ij->i", t, p) * inv
    q = _cross3(t, e1)
    v = np.einsum("j,ij->i", d, q) * inv
    w = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= 0) & (v >= 0) & (u + v <= 1) & (w >= 0) & (w <= 1)
    return bool(hit.any())


def _cross3(a: F64, b: F64) -> F64:
    """``np.cross(a, b)`` of (arrays of) 3-vectors on the last axis, float64: the same
    products and differences into the same C-ordered (..., 3) array, without the
    general function's axis handling (which cost more than the arithmetic per probe)."""
    cp = np.empty((*np.broadcast_shapes(a.shape[:-1], b.shape[:-1]), 3))
    a0, a1, a2 = a[..., 0], a[..., 1], a[..., 2]
    b0, b1, b2 = b[..., 0], b[..., 1], b[..., 2]
    np.multiply(a1, b2, out=cp[..., 0])
    cp[..., 0] -= a2 * b1
    np.multiply(a2, b0, out=cp[..., 1])
    cp[..., 1] -= a0 * b2
    np.multiply(a0, b1, out=cp[..., 2])
    cp[..., 2] -= a1 * b0
    return cp
