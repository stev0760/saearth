"""The map edge and the ways out of the water in a build (docs/spikes/34): the glue
between the pipeline's layers and ``saearth.generate.mapedge`` / ``waterexit``.

Called from ``saearth.build.pipeline`` at five points, each a few lines there:

1. ``water_exits`` after the flood banks, on the final terrain grid (metres above sea):
   beaches where a swimmer would be trapped (terrain only: structures come later);
2. ``plan`` before the props: the perimeter, crossings and guards, and the keep-outs
   the props, the kit and the forest stands stay out of;
3. ``structures`` before the textures: the wall, apron and fences merged into the
   bridge and roadside structures (drawn and collided in the tile models);
4. ``write`` at the files stage: the guard objects (``edge.ipl``), the ``[edge]``
   section of ``saearth-map.ini`` and the safe places;
5. ``audit`` after the tiles: the perimeter walked on the collision as written, the
   water traps measured with every structure's walls, ``edge-report.json``.

Untyped glue under the relaxed mypy setting, like the rest of ``saearth.build.glue``.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from saearth.generate import mapedge, waterexit
from saearth.model import coords

REPORT_FILE = "edge-report.json"
EDGE_BAND = (coords.CORE_HALF_M, 8.0)
"""Water within this of the core edge is bounded by the edge, not a bank."""
FLOOR_BELOW_M = 20.0
SEA_TRIALS = 60
"""Own choice: with a sea the beach planner tries at most this many sites in all (each
try runs the whole check again, about 5 s on Astoria's estuary: docs/spikes/81)."""
SEA_FLOOR_Z = -80.0
"""With a side open to the sea, the floor is at most this game Z: below the seabed of
the game's own ocean outside the box (-70), which a swimmer past the edge can reach
(docs/spikes/81)."""
"""The plugin's floor: this far below the lowest ground of the core."""


def _terrain(heights, spacing, origin):
    from saearth.generate.roads import terrain_height

    def ground(x, y):
        xs = np.clip(np.asarray(x, dtype=np.float64), -coords.CORE_HALF_M, coords.CORE_HALF_M)
        ys = np.clip(np.asarray(y, dtype=np.float64), -coords.CORE_HALF_M, coords.CORE_HALF_M)
        return terrain_height(heights, spacing, origin, xs, ys)

    return ground


def surface_ground(heights, spacing, origin, ride=None, lift_m=None):
    """The drawn ground in metres above sea: the terrain, or the road surface (less
    the drape lift) where it stands higher."""
    terrain = _terrain(heights, spacing, origin)
    if ride is None:
        return terrain

    def ground(x, y):
        g = terrain(x, y)
        xs = np.asarray(x, dtype=np.float64)
        ys = np.asarray(y, dtype=np.float64)
        top = np.asarray(ride[1].top(xs, ys), dtype=np.float64) - (lift_m or 0.0)
        return np.where(np.isfinite(top), np.maximum(g, top), g)

    return ground


def _rects(water, offset=0.0):
    """The drawn water as level rectangles; a rapid (a sloped quad) as 2 m strips across
    its fall, each at the surface over its middle."""
    if water is None:
        return []
    out = []
    for r in water.rects:
        if not getattr(r, "sloped", False):
            out.append((r.x0, r.y0, r.x1, r.y1, r.level_m - offset))
            continue
        lo, hi = (r.x0, r.x1) if r.axis == 0 else (r.y0, r.y1)
        n = max(round((hi - lo) / 2.0), 1)
        for k in range(n):
            a, b = lo + (hi - lo) * k / n, lo + (hi - lo) * (k + 1) / n
            mid = (a + b) / 2
            z = float(r.z_at(mid, mid)) - offset
            out.append((a, r.y0, b, r.y1, z) if r.axis == 0 else (r.x0, a, r.x1, b, z))
    return out


# --------------------------------------------------------------------------------------
# 1. Water exits
# --------------------------------------------------------------------------------------


def water_exits(graded, water, carve, rail_build, spacing, origin):
    """(graded with beaches, beach plan, before report, note). Terrain only.

    With a sea (docs/spikes/81) the check covers millions of cells and the beach planner
    runs it again for every site it tries, so the planner gets ``SEA_TRIALS`` tries in
    all; maps without a sea are planned as before."""
    import dataclasses

    has_sea = carve is not None and any(r.kind == "sea" for r in carve.levels.regions)
    field = waterexit.water_field(_rects(water), (-coords.CORE_HALF_M, coords.CORE_HALF_M))
    heights = np.asarray(graded.heights, dtype=np.float64)

    def ground_of(h):
        return _terrain(h, spacing, origin)

    before = waterexit.trap_report(field, ground_of(heights), edge=EDGE_BAND)
    lines = []
    if rail_build is not None:
        for b in rail_build.beds or rail_build.plan.beds:
            p = np.asarray(b.points, dtype=np.float64)
            if p.shape[0] >= 2:
                lines.append((p[:, :2], float(b.width_m) + 6.0))
    protect = waterexit.protected_nodes(
        heights.shape,
        spacing,
        origin,
        lines,
        base=None if carve is None else np.asarray(carve.road_nodes, dtype=bool),
    )
    plan = waterexit.plan_beaches(
        heights,
        spacing,
        origin,
        field,
        before,
        protect,
        ground_of=ground_of,
        edge=EDGE_BAND,
        max_trials=SEA_TRIALS if has_sea else None,
        # The terrain mesh: a point's height comes from the corners of its grid cell.
        local_ground=True,
    )
    out = graded
    if plan.beaches:
        out = dataclasses.replace(graded, heights=plan.heights.astype(graded.heights.dtype))
    note = f"{before.summary()} (terrain only, before); {plan.summary()}"
    return out, plan, before, note


# --------------------------------------------------------------------------------------
# 2. The plan
# --------------------------------------------------------------------------------------


def _cover_fn(features, building_set, spacing):
    """Cover class per terrain cell from the map data: forest (woods, scrub), built
    (residential, commercial, industrial land use, car parks, or a building within a
    cell), open otherwise. Codes as ``Surface`` values for ``plan_edge``."""
    from saearth.generate import props as gprops
    from saearth.generate._propfeatures import points_inside
    from saearth.generate.surfaces import Surface

    n = round(2 * coords.CORE_HALF_M / spacing)
    classes = np.full((n, n), int(Surface.FIELD), dtype=np.uint8)
    # Only the cells along the edge matter: a band two fence insets deep.
    band = 4
    rr, cc = np.nonzero(
        (np.minimum.outer(np.arange(n), np.arange(n)) < band)
        | (np.maximum.outer(np.arange(n), np.arange(n)) >= n - band)
    )
    xs = -coords.CORE_HALF_M + (cc + 0.5) * spacing
    ys = -coords.CORE_HALF_M + (rr + 0.5) * spacing
    if features is not None:
        weight = gprops.forest_weight(
            features, (-coords.CORE_HALF_M, -coords.CORE_HALF_M), spacing, (n + 1, n + 1)
        )
        w = (weight[rr, cc] + weight[rr + 1, cc] + weight[rr, cc + 1] + weight[rr + 1, cc + 1]) / 4
        classes[rr[w >= 0.5], cc[w >= 0.5]] = int(Surface.WOOD)
        built = np.zeros(xs.shape, dtype=bool)
        for area in features.areas_of("residential", "commercial", "industrial", "parking"):
            built |= points_inside(area.rings, xs, ys)
        classes[rr[built], cc[built]] = int(Surface.PAVED)
    if building_set is not None:
        for b in building_set.buildings:
            cx, cy = b.centroid
            if max(abs(cx), abs(cy)) < coords.CORE_HALF_M - band * spacing - 30:
                continue
            c = int((cx + coords.CORE_HALF_M) // spacing)
            r = int((cy + coords.CORE_HALF_M) // spacing)
            if 0 <= r < n and 0 <= c < n:
                classes[r, c] = int(Surface.BUILDING)
    return classes


def plan(
    heights,
    lift_m,
    ride,
    road_graph,
    rail_build,
    water,
    features,
    building_set,
    spacing,
    origin,
    forest_fence=True,
):
    """(edge plan, keep-out edges, note). ``heights`` in metres above sea. With
    ``forest_fence`` False (the edge thicket is planted) wooded edge gets no fence, only
    the invisible wall behind the thicket (``mapedge.plan_edge``)."""
    ground = surface_ground(heights, spacing, origin, ride, lift_m)
    beds = []
    if rail_build is not None:
        route_ids = set()
        for b in rail_build.beds or rail_build.plan.beds:
            if getattr(b, "on_route", False):
                route_ids.add(b.id)
        for b in rail_build.beds or rail_build.plan.beds:
            if b.cls == "disused":
                continue  # an old line at the edge needs no gap in the guard
            p = np.asarray(b.points, dtype=np.float64)
            beds.append((b.id, p[:, :2], float(b.width_m), b.id in route_ids))
    surfaces = _cover_fn(features, building_set, spacing)
    edge_plan = mapedge.plan_edge(
        ground,
        graph=road_graph,
        rail_beds=beds,
        water_rects=_rects(water),
        surfaces=surfaces,
        spacing=spacing,
        forest_fence=forest_fence,
    )
    return edge_plan, mapedge.keep_edges(edge_plan), edge_plan.note()


def trim_paths(edge_plan, path_graph, notes=None):
    """The path graph cut short of the roadblocks (unchanged without a plan); the
    stage's note goes to ``notes`` when given."""
    if edge_plan is None:
        return path_graph
    trimmed, note = mapedge.trim_paths(path_graph, edge_plan.half, edge_plan.style)
    if notes is not None:
        notes.append(note)
    return trimmed


# --------------------------------------------------------------------------------------
# 3. Structures
# --------------------------------------------------------------------------------------


def structures(existing, edge_plan, heights, spacing, origin, ride=None, lift_m=None, fences=True):
    """The bridge structures with the edge's wall, apron and (textured maps) fences
    merged in."""
    from saearth.generate.kit_fences import merge_structures

    ground = surface_ground(heights, spacing, origin, ride, lift_m)
    edge = mapedge.edge_structures(edge_plan, ground, fence=fences)
    if existing is None:
        return edge
    return merge_structures(existing, edge)


# --------------------------------------------------------------------------------------
# 4. Files
# --------------------------------------------------------------------------------------


def block_boxes(library):
    """Model name -> (id, box) from the library's stock catalogue."""
    from saearth.catalog.index import Catalog

    cat = Catalog.load(Path(library) / "catalog")
    out = {}
    for names in mapedge.BLOCK_MODELS.values():
        for name in names:
            entry = cat.get(name)
            if entry is None or not entry.get("dff"):
                continue
            bbox = entry["dff"].get("bbox")
            if bbox and len(bbox) == 6:
                out[name] = (int(entry["id"]), tuple(float(v) for v in bbox))
    return out


def write(edge_plan, library, heights_game, spacing, origin, datum, maps, ride=None, lift_m=None):
    """(ipl file name or None, EdgeSettings, places lines, note). ``heights_game`` is
    the final grid in game Z."""
    from saearth.writers import mapsettings
    from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl

    ground_asl = surface_ground(heights_game + datum, spacing, origin, ride, lift_m)
    placed, missing = mapedge.place_blocks(edge_plan, block_boxes(library), ground_asl)
    insts = [
        IplInst(
            p.model_id,
            p.model,
            0,
            p.x,
            p.y,
            round(p.z - datum, 3),
            *quaternion_from_heading(p.heading_deg),
        )
        for p in placed
    ]
    name = None
    if insts:
        write_ipl(insts, Path(maps) / "edge.ipl")
        name = "edge.ipl"
    half = coords.CORE_HALF_M
    safe = []
    for x, y, h in edge_plan.safe_points:
        z = float(ground_asl(np.array([x]), np.array([y]))[0]) - datum + 1.0
        safe.append((x, y, round(z, 2), h))
    settings = mapsettings.EdgeSettings(
        enabled=True,
        min_x=-half,
        min_y=-half,
        max_x=half,
        max_y=half,
        sea_sides=edge_plan.sea_sides,
        floor_z=round(
            min(
                float(np.min(heights_game)) - FLOOR_BELOW_M,
                SEA_FLOOR_Z if edge_plan.sea_sides else math.inf,
            ),
            1,
        ),
        safe_points=tuple(safe[: mapsettings.MAX_SAFE_POINTS]),
    )
    places = edge_places(edge_plan, ground_asl, datum)
    note = (
        f"edge objects: {len(insts)} in edge.ipl "
        + str(_count(p.model for p in placed))
        + (f"; models missing from the catalogue: {list(missing)}" if missing else "")
        + f"; plugin floor z {settings.floor_z}, {len(settings.safe_points)} safe places"
    )
    return name, settings, places, note


def _count(names):
    out = {}
    for n in names:
        out[n] = out.get(n, 0) + 1
    return dict(sorted(out.items()))


def edge_places(edge_plan, ground_asl, datum):
    """Teleport places for the in-game check: per guard group its widest crossing (120 m
    inside, facing out), per fence cover its longest stretch (40 m inside, facing out)."""
    lines = ["# map edge (docs/spikes/34)"]
    best = {}
    for c in sorted(edge_plan.crossings, key=lambda q: (q.group, -q.width_m, q.feature)):
        best.setdefault(c.group, c)
    for group, c in sorted(best.items()):
        d = 120.0
        x, y = c.x + c.dx * d, c.y + c.dy * d
        heading = math.degrees(math.atan2(c.dx, -c.dy)) % 360.0  # facing out of the core
        lines.append(f"edge_{group} {x:.1f} {y:.1f} ground+1 {heading:.0f}")
    runs = {}
    import itertools

    for (side, cover), group in itertools.groupby(
        edge_plan.segments, key=lambda s: (s.side, s.cover)
    ):
        items = list(group)
        length = items[-1].s1 - items[0].s0
        mid = (items[0].s0 + items[-1].s1) / 2
        if cover in ("gap",):
            continue
        if cover not in runs or length > runs[cover][0]:
            runs[cover] = (length, side, mid)
    for cover, (_length, side, mid) in sorted(runs.items()):
        x, y = mapedge._side_point(side, mid, edge_plan.half, 40.0)
        ix, iy = mapedge._inward(side)
        heading = math.degrees(math.atan2(ix, -iy)) % 360.0
        lines.append(f"edge_fence_{cover} {x:.1f} {y:.1f} ground+1 {heading:.0f}")
    return lines


# --------------------------------------------------------------------------------------
# 5. Audit and report
# --------------------------------------------------------------------------------------


def collision_meshes(col_models, records, datum):
    """World-placed collision triangles of the written tile models (game Z): positions
    are the model's own plus the placement origin from the tile records."""
    origins = {r["name"]: r["origin"] for r in records if "origin" in r}
    out = []
    for m in col_models:
        o = origins.get(m.name)
        if o is None:
            continue
        verts = getattr(m, "vertices", None)
        faces = getattr(m, "faces", None)
        if not verts or not faces:
            continue
        v = np.array([[p[0], p[1], p[2]] for p in (_xyz(q) for q in verts)], dtype=np.float64)
        f = np.array([_abc(q) for q in faces], dtype=np.int64)
        out.append((v + np.asarray(o, dtype=np.float64), f))
    return out


def _xyz(v):
    if hasattr(v, "x"):
        return (float(v.x), float(v.y), float(v.z))
    return (float(v[0]), float(v[1]), float(v[2]))


def _abc(f):
    if hasattr(f, "a"):
        return (int(f.a), int(f.b), int(f.c))
    return (int(f[0]), int(f[1]), int(f[2]))


def audit(edge_plan, meshes_game, heights_game, spacing, origin):
    """The perimeter walked on the written collision (game Z); open sea skipped."""
    ground = _terrain(heights_game, spacing, origin)
    sea = {(s.side, round(s.s0, 3)) for s in edge_plan.segments if not s.walled}
    step = edge_plan.style.sample_m

    def skip(side, s):
        k = math.floor(s / step) * step
        return (side, round(k, 3)) in sea

    return mapedge.audit_walls(meshes_game, ground, skip=skip)


def final_traps(water, heights_game, datum, spacing, origin, wall_meshes_game):
    """The trap check on the final terrain with every structure's walls (game Z)."""
    field = waterexit.water_field(_rects(water, datum), (-coords.CORE_HALF_M, coords.CORE_HALF_M))
    walls = waterexit.wall_segments(wall_meshes_game)
    return waterexit.trap_report(
        field, _terrain(heights_game, spacing, origin), walls, edge=EDGE_BAND
    )


def write_report(out, edge_plan, audit_result, traps_before, traps_after, beach_plan, datum):
    doc: dict[str, Any] = {
        "crossings": [
            {
                "kind": c.kind,
                "group": c.group,
                "guard": c.guard,
                "feature": c.feature,
                "name": c.name,
                "side": c.side,
                "x": round(c.x, 1),
                "y": round(c.y, 1),
                "width_m": round(c.width_m, 1),
            }
            for c in edge_plan.crossings
        ],
        "by_group": edge_plan.by_group(),
        "fence_line_m": {k: round(v, 1) for k, v in edge_plan.coverage().items()},
        "sea_sides": list(edge_plan.sea_sides),
        "audit": None
        if audit_result is None
        else {
            "probes": audit_result["probes"],
            "blocked": audit_result["blocked"],
            "open_m": audit_result["open_m"],
            "open_stretches": [
                [s, round(a, 1), round(b, 1)] for s, a, b in audit_result["open_stretches"]
            ],
        },
        "water": {
            "before": None if traps_before is None else _trap_doc(traps_before),
            "after": None if traps_after is None else _trap_doc(traps_after),
            "beaches": []
            if beach_plan is None
            else [
                {
                    "x": round(b.x, 1),
                    "y": round(b.y, 1),
                    "level_game_z": round(b.level - datum, 2),
                    "nodes": b.nodes,
                    "max_cut_m": round(b.max_cut_m, 2),
                    "max_fill_m": round(b.max_fill_m, 2),
                }
                for b in beach_plan.beaches
            ],
            "left": [] if beach_plan is None else [list(v) for v in beach_plan.left],
        },
    }
    (Path(out) / REPORT_FILE).write_text(
        json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


def _trap_doc(r):
    return {
        "shore_m": r.shore_m,
        "exit_shore_m": r.exit_shore_m,
        "trapped_shore_m": r.trapped_shore_m,
        "bodies": r.bodies,
        "bodies_without_exit": r.bodies_without_exit,
        "stretches": [
            {
                "x": round(g.x, 1),
                "y": round(g.y, 1),
                "shore_m": g.shore_m,
                "distance_m": None if not math.isfinite(g.distance_m) else g.distance_m,
            }
            for g in sorted(r.groups, key=lambda g: (-g.shore_m, g.x, g.y))
        ],
    }


def audit_note(result):
    stretches = result["open_stretches"]
    return (
        f"map edge audit (written collision): {result['blocked']} of {result['probes']} "
        f"perimeter probes blocked at every height, {result['open_m']:.0f} m open"
        + (f": {[(s, round(a), round(b)) for s, a, b in stretches[:8]]}" if stretches else "")
    )


def findings(edge_audit, traps):
    """Stage notes for the "needs a look" list: open perimeter stretches, water with no
    way out within the swim reach."""
    out = []
    if edge_audit is not None:
        for side, a, b in edge_audit["open_stretches"]:
            out.append(("edge", f"map edge open on the {side} side from {a:.0f} to {b:.0f} m"))
    if traps is not None:
        for g in sorted(traps.groups, key=lambda g: (-g.shore_m, g.x, g.y)):
            out.append(
                (
                    "water",
                    f"water trap: {g.shore_m:.0f} m of shore with no way out within "
                    f"{waterexit.SWIM_REACH_M:.0f} m at ({g.x:.0f}, {g.y:.0f})",
                )
            )
    return out
