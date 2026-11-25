#!/usr/bin/env python3
"""Build a real-terrain spike: the 6 x 6 km core of a recipe as terrain tiles.

    python tools/dev.py py tools/spikes/realterrain.py [recipe.json] [options]
    bash tools/spikes/shoot.sh realterrain NAME [options]

Writes local/spikes/realterrain/ (never committed) and a shot list. It uses the
empty-world recipe (see docs/spikes/02-empty-world.md) and replaces the test hills
with elevation from Copernicus GLO-30, fetched through the engine's own fetch stage:

- 24 x 24 tiles of 250 m. Each tile is one model with collision and its own origin.
- One low-detail stand-in per tile, drawn from far away, linked as the tile's LOD.
- Vertex colours only: land cover is faked from slope, with a baked hillshade.

Throwaway spike code. The real pipeline will mesh adaptively and texture properly.
"""

from __future__ import annotations

import argparse
import dataclasses
import math
import os
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from rwfury import Col, ColBounds, ColModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseimg
import emptyworld
import facades
import groundcover
import looks
import mapextras
import needslook
import railway
import ring
import roadshots
import texturing
from saearth.catalog.build import ensure_index
from saearth.catalog.index import Catalog
from saearth.catalog.query import required_assets
from saearth.fetch.dem import fetch_dem
from saearth.fetch.props import fetch_props, props_bbox
from saearth.fetch.roads import fetch_roads, roads_bbox
from saearth.fetch.water import fetch_water
from saearth.generate import airfield as gair
from saearth.generate import buildings as gbuildings
from saearth.generate import parking as gpark
from saearth.generate import pathnodes
from saearth.generate import props as gprops
from saearth.generate import signals as gsignals
from saearth.generate import water as gwater
from saearth.generate._roaddrape import abutment_points, ramp_weight
from saearth.generate.gradesep import SeparationPlan, plan_grade_separations
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.generate.road_edits import BUILDINGS_LAYER, apply_road_edits, deleted_features
from saearth.generate.roads import (
    ROAD_CLEARANCE_M,
    build_road_meshes,
    clean_graph,
    grade_terrain,
    ground_shallow_bridges,
    settle_ground_under_roads,
    terrain_height,
    widen_for_game_lanes,
)
from saearth.library import Recipe
from saearth.model import coords
from saearth.model.buildings import build_buildings
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadGraph, build_graph
from saearth.scm.minimal import write_minimal_scm
from saearth.writers import mapsettings
from saearth.writers.col import build_col_model
from saearth.writers.dff import write_dff
from saearth.writers.gtadat import GtaDatLine, Kind, format_gta_dat
from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl
from saearth.writers.mesh import Material, TriMesh
from saearth.writers.mesh import merge_meshes as merge_textured
from saearth.writers.water import WaterPlane, WaterVertex, write_water

ROOT = Path(__file__).resolve().parents[2]
NAME = "realterrain"
OUT = ROOT / "local" / "spikes" / NAME
SHOTS = ROOT / "local" / "spikes" / f"{NAME}.shots.txt"
MAP_DIR = "data/maps/saearth"
DEFAULT_RECIPE = ROOT / "recipes" / "lock-haven-pa.json"

FIRST_ID = 18631
STOCK_TXD = "lodlawnland"
SPACING = 12.5  # metres between height samples (finer than the data, so roads fit)
STEPS = int(coords.TILE_M / SPACING)  # quads per tile side
LOD_STRIDE = 10  # the stand-in uses every tenth sample
DATUM_MARGIN = 20.0

# Light direction for the baked shading: from the north-west, 45 degrees up.
SUN = (-0.5, 0.5, 0.7071)
# Vertex colours come out about twice as bright in game as written.
BRIGHTNESS = 0.5
FIELD = (120, 150, 80)
RIVER_BED = (92, 80, 60)  # tiles under water (--water)
FOREST = (50, 90, 50)
ROCK = (120, 115, 105)
# --props: shaded colours are scaled toward a dark canopy green by the forest weight.
CANOPY_TINT = (0.45, 0.62, 0.42)
PROPS_PER_IPL = 1000  # well under the 4096 limit; a ~1000-line file crashed once (spike 03)
RAIL_ABOVE_BED_M = 0.1  # node z = wheel bottom; drawn rails at +0.08 (docs/spikes/17-railway.md)


def shade_colours(
    heights: np.ndarray, spacing: float = SPACING, field=FIELD, rock=ROCK
) -> np.ndarray:
    """An RGB colour per height sample: slope picks the land cover, the sun shades it."""
    dz_dy, dz_dx = np.gradient(heights.astype(np.float64), spacing)
    normal = np.stack([-dz_dx, -dz_dy, np.ones_like(dz_dx)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    light = np.clip(normal @ np.array(SUN), 0.0, 1.0)
    slope = np.degrees(np.arctan(np.hypot(dz_dx, dz_dy)))
    forest = np.clip((slope - 5.0) / 10.0, 0.0, 1.0)[..., None]
    rock_colour = rock
    rock = np.clip((slope - 32.0) / 8.0, 0.0, 1.0)[..., None]
    base = np.array(field) * (1 - forest) + np.array(FOREST) * forest
    base = base * (1 - rock) + np.array(rock_colour) * rock
    shaded = base * (0.45 + 0.75 * light[..., None]) * BRIGHTNESS
    return np.clip(shaded, 0, 255).astype(np.uint8)


def grid_mesh(
    heights: np.ndarray,
    colours: np.ndarray,
    row0: int,
    col0: int,
    stride: int,
    origin: tuple[float, float, float],
) -> TriMesh:
    """A regular grid mesh over one tile, taking every `stride`-th sample."""
    count = STEPS // stride
    positions = []
    vertex_colours = []
    for i in range(count + 1):
        for j in range(count + 1):
            row = row0 + i * stride
            col = col0 + j * stride
            x = -coords.CORE_HALF_M + col * SPACING
            y = -coords.CORE_HALF_M + row * SPACING
            positions.append((x - origin[0], y - origin[1], float(heights[row, col]) - origin[2]))
            r, g, b = (int(value) for value in colours[row, col])
            vertex_colours.append((r, g, b, 255))
    triangles = []
    side = count + 1
    for i in range(count):
        for j in range(count):
            a = i * side + j
            b = a + 1
            c = a + side
            d = c + 1
            triangles += [(a, b, d), (a, d, c)]
    return TriMesh(positions=positions, triangles=triangles, colors=vertex_colours)


RING_SPACING = 250.0  # sample spacing of the ring height grid
RING_INNER_KM = 9.0  # the inner band reaches this far; the outer band starts here
RING_OUTER_STRIDE = 4  # the outer band uses every fourth sample (1 km)


def band_mesh(
    heights: np.ndarray,
    colours: np.ndarray,
    half_extent: float,
    stride: int,
    hole: float,
    reach: float,
    sink: float,
    z_origin: float,
) -> TriMesh:
    """A square band of terrain between the hole and the reach, as one mesh centred on
    the map origin. Vertices on the inner edge are sunk a little so the finer terrain
    inside sits on top instead of leaving cracks."""
    step = RING_SPACING * stride
    count = round(2 * reach / step)
    first = round((half_extent - reach) / RING_SPACING)
    index: dict[tuple[int, int], int] = {}
    positions = []
    vertex_colours = []
    triangles = []

    def vertex(i: int, j: int) -> int:
        key = (i, j)
        if key not in index:
            x = -reach + j * step
            y = -reach + i * step
            row = first + i * stride
            col = first + j * stride
            z = float(heights[row, col])
            if max(abs(x), abs(y)) <= hole + 1e-6:
                z -= sink
            index[key] = len(positions)
            positions.append((x, y, z - z_origin))
            r, g, b = (int(value) for value in colours[row, col])
            vertex_colours.append((r, g, b, 255))
        return index[key]

    for i in range(count):
        for j in range(count):
            x0 = -reach + j * step
            y0 = -reach + i * step
            inside = (
                x0 >= -hole - 1e-6
                and x0 + step <= hole + 1e-6
                and y0 >= -hole - 1e-6
                and y0 + step <= hole + 1e-6
            )
            if inside:
                continue
            a = vertex(i, j)
            b = vertex(i, j + 1)
            c = vertex(i + 1, j)
            d = vertex(i + 1, j + 1)
            triangles += [(a, b, d), (a, d, c)]
    return TriMesh(positions=positions, triangles=triangles, colors=vertex_colours)


def skirt_mesh(heights, colours, row0, col0, stride, origin, depth, tex=None) -> TriMesh:
    """Strips under the tile edges (saearth.generate.groundlook.tile_skirts), coloured
    like the edge (stand-ins) or textured like the edge cell (tiles, with tex)."""
    from saearth.generate import groundlook as gl

    pos, tris, nodes = gl.tile_skirts(
        heights,
        SPACING,
        (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
        row0,
        col0,
        STEPS,
        stride,
        depth,
        origin,
    )
    cols = heights.shape[1]
    r, c = nodes // cols, nodes % cols
    if tex is None:
        rgb = colours[r, c]
        return TriMesh(
            positions=[tuple(p) for p in pos.tolist()],
            triangles=[tuple(t) for t in tris.tolist()],
            colors=[(int(a), int(b), int(d), 255) for a, b, d in rgb.tolist()],
        )
    # Textured: the look of the cell inside the tile at each strip, UVs along the edge.
    cr = np.clip(r - (r == row0 + STEPS), row0, row0 + STEPS - 1)
    cc = np.clip(c - (c == col0 + STEPS), col0, col0 + STEPS - 1)
    looks = tex.cell_looks[cr, cc]
    face_look = looks[tris[:, 0]]
    period = tex.looks.periods[looks]
    along = (pos[:, 0] + pos[:, 1]) / period
    uvs = np.column_stack([along, pos[:, 2] / period])
    tint = (
        128.0
        * tex.node_rgb[r, c]
        / np.maximum(tex.looks.means[looks], 1.0)
        * tex.shade[r, c][:, None]
    )
    rgb = np.clip(np.rint(tint * 0.8), 0, 255).astype(int)
    used = sorted(set(int(v) for v in face_look))
    remap = {old: new for new, old in enumerate(used)}
    return TriMesh(
        positions=[tuple(p) for p in pos.tolist()],
        triangles=[tuple(t) for t in tris.tolist()],
        uvs=[tuple(u) for u in uvs.tolist()],
        colors=[(a, b, d, 255) for a, b, d in rgb.tolist()],
        materials=[Material(texture=tex.ground_names[tex.looks.names[i]]) for i in used],
        face_materials=[remap[int(v)] for v in face_look],
    )


def write_radar(
    models,
    out,
    surface_grid,
    tex,
    road_graph,
    building_set,
    prop_features,
    air_surface,
    heights,
    prop_features_ok,
    rails=(),
    building_colours=None,
) -> str:
    """radar00..radar143 TXDs drawn from our layers (saearth.generate.radar), loose in
    the map folder so they take the place of the stock tiles; plus a preview PNG."""
    from saearth.generate import radar
    from saearth.writers.png import write_png
    from saearth.writers.txd import Texture, write_txd

    t0 = time.time()
    if tex is not None:
        from saearth.generate.groundlook import GROUND_LOOK

        names = {v: k for k, v in GROUND_LOOK.items()}
        classes = np.vectorize(lambda i: int(names[tex.looks.names[i]]))(tex.cell_looks)
        classes = classes.astype(np.uint8)
    elif surface_grid is not None:
        classes = surface_grid.classes
    else:
        classes = None
    paved = []
    if prop_features_ok:
        paved += [a.rings for a in prop_features.areas_of("parking")]
    if air_surface is not None:
        paved += [tuple(r) for r in gair.paved_rings(air_surface)]
    layers = radar.MapLayers(
        extent=(-coords.CORE_HALF_M, coords.CORE_HALF_M),
        cell_classes=classes,
        cell_spacing=SPACING,
        paved_rings=paved,
        building_rings=[]
        if building_set is None
        else [(b.outer, *b.holes) for b in building_set.buildings],
        building_colours=[]
        if building_set is None or building_colours is None
        else [
            building_colours[b.id][1] if b.id in building_colours else (150, 132, 120)
            for b in building_set.buildings
        ],
        roads=radar.road_lines(road_graph.edges) if road_graph is not None else [],
        rails=rails,
    )
    picture = radar.render_map(layers)
    write_png(picture, out / "radar-preview.png")
    tiles = radar.radar_tiles(picture)
    for number, tile in tiles.items():
        name = f"radar{number:02d}"
        write_txd(
            [Texture(name, tile.shape[1], tile.shape[0], tile.tobytes(), mipmaps=False)],
            models / f"{name}.txd",
        )
    return (
        f"radar: {len(tiles)} tiles of {tiles[0].shape[0]} px from our layers, "
        f"preview radar-preview.png, {time.time() - t0:.1f} s"
    )


def whole_bounds(name: str, mesh: TriMesh) -> ColModel:
    """Bounds-only collision entry covering the whole mesh."""
    xs, ys, zs = zip(*mesh.positions, strict=True)
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    centre = tuple((a + b) / 2 for a, b in zip(lo, hi, strict=True))
    radius = max(math.dist(centre, p) for p in mesh.positions) + 1.0
    return ColModel(
        name=name,
        model_id=0,
        version=3,
        bounds=ColBounds(center=centre, radius=radius, min=lo, max=hi),
        vertices=[],
        faces=[],
    )


ROAD_CLASS = {
    "motorway": pathnodes.RoadClass.HIGHWAY,
    "motorway_link": pathnodes.RoadClass.HIGHWAY,
    "trunk": pathnodes.RoadClass.HIGHWAY,
    "trunk_link": pathnodes.RoadClass.HIGHWAY,
    "primary": pathnodes.RoadClass.MAJOR,
    "primary_link": pathnodes.RoadClass.MAJOR,
    "secondary": pathnodes.RoadClass.MAJOR,
    "secondary_link": pathnodes.RoadClass.MAJOR,
    "tertiary": pathnodes.RoadClass.MINOR,
    "tertiary_link": pathnodes.RoadClass.MINOR,
    "unclassified": pathnodes.RoadClass.MINOR,
    "service": pathnodes.RoadClass.SERVICE,
    "track": pathnodes.RoadClass.TRACK,
}
# Road classes that get traffic paths. Driveways, parking aisles and tracks are drawn
# but cars are not routed along them in this first test.
TRAFFIC_CLASSES = frozenset(ROAD_CLASS) - {"service", "track"} | {"residential", "living_street"}


def merge_meshes(parts: list[TriMesh]) -> TriMesh:
    """One vertex-coloured mesh from several."""
    positions: list = []
    triangles: list = []
    colours: list = []
    for part in parts:
        base = len(positions)
        positions.extend(part.positions)
        colours.extend(part.colors or [])
        triangles.extend((a + base, b + base, c + base) for a, b, c in part.triangles)
    return TriMesh(positions=positions, triangles=triangles, colors=colours)


def river_shots(graph, graded, water, datum: float) -> list[str]:
    """A bank view along the river and a view from above a bridge over it: the longest
    bridge whose middle is over a water rectangle."""

    def over(x: float, y: float):
        return next((r for r in water.rects if r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1), None)

    best = None
    for edge in graph.edges:
        profile = graded.profiles.get(edge.id)
        if not edge.bridge or profile is None or len(profile.xy) < 4:
            continue
        mid = profile.xy[len(profile.xy) // 2]
        if over(float(mid[0]), float(mid[1])) and (best is None or profile.length > best.length):
            best = profile
    if best is None:
        return []
    mx, my = (float(v) for v in best.xy[len(best.xy) // 2])
    mz = float(best.z[len(best.z) // 2]) - datum
    level = over(mx, my).level_m - datum
    dx, dy = (float(v) for v in best.xy[-1] - best.xy[0])
    norm = math.hypot(dx, dy)
    ux, uy = dx / norm, dy / norm
    # Along the river is across the bridge; take the side that stays over water.
    sides = ((-uy, ux), (uy, -ux))
    along = max(
        sides,
        key=lambda d: sum(over(mx + d[0] * s, my + d[1] * s) is not None for s in (200, 300, 400)),
    )
    bx, by = (float(v) for v in best.xy[0])
    bz = float(best.z[0]) - datum
    bank = f"river_bank {bx - ux * 15:.1f} {by - uy * 15:.1f} {bz + 2:.1f}"
    bank_look = f"{bx + along[0] * 500:.1f} {by + along[1] * 500:.1f} {level:.1f}"
    above = f"above_bridge {mx + along[0] * 80:.1f} {my + along[1] * 80:.1f} {mz + 45:.1f}"
    return [
        f"{bank} {bank_look}",
        f"{above} {mx:.1f} {my:.1f} {mz:.1f}",
        f"probe in_river {mx + along[0] * 120:.1f} {my + along[1] * 120:.1f} {level + 3:.1f}",
        # Diagnostic: stock has a lake at Z 40.6 here; with our water.dat it must be gone.
        "stock_lake -850 2100 120 -850 2500 40",
    ]


def path_graph(
    graph, graded, heights, datum: float, signal_phases=None, centre_z=None, cuts=None
) -> pathnodes.PathGraph:
    """The engine road graph as the path compiler's input, with heights in game Z.

    ``signal_phases`` (from the props plan: (junction node ID, approach edge ID,
    phase)) puts a traffic light with that phase on each listed approach, the same
    phase the placed light model shows. ``centre_z`` (``RoadMeshes.centre_z`` of draped
    roads) gives vehicle path heights on the draped surface instead of the profile;
    pedestrian nodes where a footway meets a road take the road's height. ``cuts``
    (edge ID -> distances along its profile) split a vehicle edge into several with
    path nodes there (the approach nodes at level crossings, ``railway.approach_cuts``)."""
    phases = {(n, e): ph for n, e, ph in (signal_phases or ())}
    cuts = cuts or {}
    extra_number = len(graph.nodes)
    centre_z = centre_z or {}
    road_node_z: dict[str, float] = {}
    for edge in graph.edges:
        zs_here = centre_z.get(edge.id)
        if zs_here is not None and len(zs_here):
            road_node_z.setdefault(edge.start, float(zs_here[0]) - datum)
            road_node_z.setdefault(edge.end, float(zs_here[-1]) - datum)
    ids = {node.id: number for number, node in enumerate(graph.nodes)}
    lookup = {node.id: node for node in graph.nodes}
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)

    def ground(x: float, y: float) -> float:
        x = min(max(x, -coords.CORE_HALF_M), coords.CORE_HALF_M)
        y = min(max(y, -coords.CORE_HALF_M), coords.CORE_HALF_M)
        z = terrain_height(heights, SPACING, origin, np.array([x]), np.array([y]))
        return float(np.asarray(z).ravel()[0]) - datum

    vehicle_nodes: dict[int, pathnodes.GraphNode] = {}
    vehicle_edges = []
    ped_nodes: dict[int, pathnodes.GraphNode] = {}
    ped_edges = []

    def node_for(store: dict, node_id: str, z: float | None) -> int:
        number = ids[node_id]
        if number not in store:
            node = lookup[node_id]
            store[number] = pathnodes.GraphNode(
                node.x, node.y, ground(node.x, node.y) if z is None else z
            )
        return number

    for edge in graph.edges:
        if edge.for_vehicles and edge.highway in TRAFFIC_CLASSES and not edge.tunnel:
            profile = graded.profiles.get(edge.id)
            if profile is None:
                continue
            zs = [float(z) - datum for z in centre_z.get(edge.id, profile.z)]
            a = node_for(vehicle_nodes, edge.start, zs[0])
            b = node_for(vehicle_nodes, edge.end, zs[-1])
            if a == b:
                continue
            # Pieces between the end nodes and any cut points (level crossing approaches).
            xy = np.asarray(profile.xy, dtype=np.float64)
            zarr = np.asarray(zs, dtype=np.float64)
            s_all = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(xy, axis=0).T))])
            marks = [c for c in cuts.get(edge.id, ()) if 0.5 < c < s_all[-1] - 0.5]
            ends = [(a, 0.0)]
            for c in sorted(marks):
                x_c = float(np.interp(c, s_all, xy[:, 0]))
                y_c = float(np.interp(c, s_all, xy[:, 1]))
                vehicle_nodes[extra_number] = pathnodes.GraphNode(
                    x_c, y_c, float(np.interp(c, s_all, zarr))
                )
                ends.append((extra_number, c))
                extra_number += 1
            ends.append((b, float(s_all[-1])))
            for k in range(len(ends) - 1):
                (na, sa), (nb, sb) = ends[k], ends[k + 1]
                inside = (s_all > sa + 1e-6) & (s_all < sb - 1e-6)
                interior = tuple(
                    (float(x), float(y), float(z))
                    for (x, y), z in zip(xy[inside], zarr[inside], strict=True)
                )
                first, last = k == 0, k == len(ends) - 2
                vehicle_edges.append(
                    pathnodes.VehicleEdge(
                        na,
                        nb,
                        points=interior,
                        lanes_forward=max(edge.lanes_forward, 0),
                        lanes_backward=0 if edge.oneway else max(edge.lanes_backward, 0),
                        width=float(edge.width_m),
                        road_class=ROAD_CLASS.get(edge.highway, pathnodes.RoadClass.LOCAL),
                        bridge=edge.bridge,
                        light_a=first and (edge.start, edge.id) in phases,
                        light_b=last and (edge.end, edge.id) in phases,
                        phase_a=phases.get((edge.start, edge.id)) if first else None,
                        phase_b=phases.get((edge.end, edge.id)) if last else None,
                    )
                )
        if edge.mode == "pedestrian" and not edge.tunnel and not edge.bridge:
            a = node_for(ped_nodes, edge.start, road_node_z.get(edge.start))
            b = node_for(ped_nodes, edge.end, road_node_z.get(edge.end))
            if a == b:
                continue
            interior = tuple((float(x), float(y), ground(x, y)) for x, y in edge.points[1:-1])
            ped_edges.append(pathnodes.PedEdge(a, b, points=interior, width=float(edge.width_m)))
    return pathnodes.PathGraph(
        vehicle=pathnodes.RoadGraph(nodes=vehicle_nodes, edges=vehicle_edges),
        ped=pathnodes.PedGraph(nodes=ped_nodes, edges=ped_edges),
    )


def bounds_only(
    name: str, mesh: TriMesh, origin: tuple[float, float, float], inset: float
) -> ColModel:
    """Bounds-only collision entry for a stand-in.

    With `inset` the declared box and sphere are kept that far inside the -3000..3000
    world box (in world terms), so a stand-in at the map edge does not reach it.
    """
    xs, ys, zs = zip(*mesh.positions, strict=True)
    limit = coords.CORE_HALF_M - inset
    lo = [min(xs), min(ys), min(zs)]
    hi = [max(xs), max(ys), max(zs)]
    for axis in (0, 1):
        lo[axis] = max(lo[axis], -limit - origin[axis])
        hi[axis] = min(hi[axis], limit - origin[axis])
    centre = tuple((a + b) / 2 for a, b in zip(lo, hi, strict=True))
    radius = max(math.dist(centre, p) for p in mesh.positions) + 1.0
    if inset > 0:
        reach = min(
            limit - abs(origin[0] + centre[0]),
            limit - abs(origin[1] + centre[1]),
        )
        radius = min(radius, max(reach, 1.0))
    return ColModel(
        name=name,
        model_id=0,
        version=3,
        bounds=ColBounds(center=centre, radius=radius, min=tuple(lo), max=tuple(hi)),
        vertices=[],
        faces=[],
    )


def building_part(tile_mesh, shift) -> TriMesh:
    """A building tile mesh shifted to the tile origin, colours at game brightness (grey
    for collision, which has none)."""
    fields = tile_mesh.trimesh_fields(shift)
    colours = fields.get("colors") or [(128, 128, 128, 255)] * len(fields["positions"])
    return TriMesh(
        positions=fields["positions"],
        triangles=fields["triangles"],
        colors=[
            (int(r * BRIGHTNESS), int(g * BRIGHTNESS), int(b * BRIGHTNESS), a)
            for r, g, b, a in colours
        ],
    )


def building_shots_for(meshes, building_set, graph, graded, ground, datum: float) -> list[str]:
    """A street view down the best road through the densest tile (most buildings), an
    oblique view over that tile, and one over the largest campus outline in the data."""
    counts: dict[int, int] = {}
    for standing in meshes.standing:
        counts[standing.tile] = counts.get(standing.tile, 0) + 1
    dense = max(sorted(counts), key=lambda k: counts[k])
    box = coords.tile_bounds(dense)
    cx, cy = (box.min_x + box.max_x) / 2, (box.min_y + box.max_y) / 2
    shots = []
    rank = {"primary": 0, "secondary": 1, "tertiary": 2, "unclassified": 3, "residential": 4}
    best = None
    if graph is not None and graded is not None:
        for edge in graph.edges:
            profile = graded.profiles.get(edge.id)
            if edge.highway not in rank or profile is None or edge.bridge:
                continue
            xy = profile.xy
            inside = np.nonzero(
                (xy[:, 0] >= box.min_x)
                & (xy[:, 0] <= box.max_x)
                & (xy[:, 1] >= box.min_y)
                & (xy[:, 1] <= box.max_y)
            )[0]
            if inside.size < 20 or inside[0] + 30 >= len(xy):
                continue
            key = (rank[edge.highway], -int(inside.size), edge.id)
            if best is None or key < best[0]:
                best = (key, profile, int(inside[0]))
    if best is not None:
        _, profile, here = best
        ahead = min(here + 40, len(profile.xy) - 1)
        x, y = (float(v) for v in profile.xy[here])
        ax, ay = (float(v) for v in profile.xy[ahead])
        z, az = float(profile.z[here]) - datum, float(profile.z[ahead]) - datum
        shots.append(f"main_street {x:.1f} {y:.1f} {z + 2:.1f} {ax:.1f} {ay:.1f} {az + 3:.1f}")
        shots.append(f"probe main_street {x:.1f} {y:.1f} {z + 4:.1f}")
    else:
        z = ground(cx, cy)
        shots.append(
            f"main_street {cx - 100:.1f} {cy:.1f} {z + 2:.1f} {cx + 100:.1f} {cy:.1f} {z + 3:.1f}"
        )
    z = ground(cx, cy)
    shots.append(
        f"town_oblique {cx - 180:.1f} {cy - 180:.1f} {z + 120:.1f} {cx:.1f} {cy:.1f} {z:.1f}"
    )

    def area(ring) -> float:
        x, y = ring[:, 0], ring[:, 1]
        return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))) / 2

    campuses = sorted(building_set.campuses, key=lambda c: (-sum(area(r) for r in c.rings), c.id))
    if campuses:
        ring = max(campuses[0].rings, key=area)
        ux, uy = (float(v) for v in ring.mean(axis=0))
        ux = min(max(ux, -coords.CORE_HALF_M + 300), coords.CORE_HALF_M - 300)
        uy = min(max(uy, -coords.CORE_HALF_M + 300), coords.CORE_HALF_M - 300)
        z = ground(ux, uy)
        shots.append(f"campus {ux:.1f} {uy - 280:.1f} {z + 150:.1f} {ux:.1f} {uy:.1f} {z:.1f}")
    return shots


def object_dat_names(install: Path) -> set[str]:
    """Lower-case model names with an object.dat entry (the game makes Dummys of them)."""
    names = set()
    for line in (install / "data" / "object.dat").read_text(encoding="latin-1").splitlines():
        name = line.split(",", 1)[0].strip().lower()
        if name and not name.startswith((";", "#", "*")):
            names.add(name)
    return names


def build_props(
    frame, extent, library, install, road_graph, building_set, water_bodies, real, keep_out=()
):
    """Mapped and rule-made trees and street furniture as stock-model placements."""
    times = {}
    start = time.perf_counter()
    raw = fetch_props(Path(library) / "cache", *props_bbox(frame, extent)).raw
    features = gprops.build_prop_features(raw, frame, extent)
    times["fetch"] = time.perf_counter() - start
    start = time.perf_counter()
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    catalog = Catalog.load(catalog_dir)
    kept = baseimg.kept_model_names(Path(install))
    models = gprops.choose_models(catalog, keep=kept, dynamic=object_dat_names(Path(install)))
    times["models"] = time.perf_counter() - start
    start = time.perf_counter()
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    half = coords.CORE_HALF_M

    def ground(x, y):
        return terrain_height(
            real, SPACING, origin, np.clip(x, -half, half), np.clip(y, -half, half)
        )

    plan = gprops.decide_props(
        features,
        models,
        graph=road_graph,
        buildings=building_set.buildings if building_set is not None else (),
        water=water_bodies,
        ground=ground,
        keep_out=keep_out,
    )
    times["decide"] = time.perf_counter() - start
    names = sorted({p.model for p in plan.placements})
    need = required_assets(catalog, names)
    absent = [m for m in need["models"] if m.lower() not in kept] + [
        f"{m} ({what})" for m, what in need["missing_files"]
    ]
    dynamic = sum(p.dynamic for p in plan.placements)
    note = "\n".join(
        [
            "props: mapped "
            + ", ".join(f"{k} {v}" for k, v in features.counts().items() if ":" not in k),
            f"props before budget {dict(plan.before)}",
            f"props after budget {dict(plan.after)} = {len(plan.placements)} "
            f"({dynamic} with object.dat entries), by rule {dict(plan.by_rule)}",
            f"props largest per tile: {plan.densest_tile[1]} in tile {plan.densest_tile[0]}; "
            f"most within {plan.peak_within[3]:g} m of a point: {plan.peak_within[0]}; "
            f"forest grid {plan.forest_spacing_m} m",
            f"props models {dict(plan.models_used)}",
            f"props assets: {len(need['models'])} models, {len(need['txd'])} txd, "
            f"{len(need['col'])} col; not in the slim base: {absent or 'none'}",
            f"props not placed {dict(plan.rejected)}; {'; '.join(plan.notes)}",
            "props times " + ", ".join(f"{k} {v:.1f} s" for k, v in times.items()),
        ]
    )
    return plan, features, note


def write_props(plan, heights, maps: Path) -> list[str]:
    """Placement files of stock models (no IDE lines: the stock IDs are defined by the
    kept generic IDE files), in files of their own so the terrain files' LOD indices
    stay as they are."""
    origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    half = coords.CORE_HALF_M

    def ground(x, y):
        return terrain_height(
            heights, SPACING, origin, np.clip(x, -half, half), np.clip(y, -half, half)
        )

    zs = gprops.ground_heights(plan.placements, ground)
    insts = [
        IplInst(p.model_id, p.model, 0, p.x, p.y, float(z), *quaternion_from_heading(p.heading))
        for p, z in zip(plan.placements, zs, strict=True)
    ]
    names = []
    for start in range(0, len(insts), PROPS_PER_IPL):
        name = f"props{len(names):02d}.ipl"
        write_ipl(insts[start : start + PROPS_PER_IPL], maps / name)
        names.append(name)
    return names


def signal_report(plan, areas) -> str:
    """Check the placed lights against the compiled paths: each light should show the
    phase of the nearest lit navi node parallel to it (the stock map does, 1604 of
    1605). Counts only; the build does not stop on a mismatch."""
    lit = [
        (n.x / 8, n.y / 8, n.dx / 100, n.dy / 100, n.light_behaviour)
        for a in areas
        for n in a.navi
        if n.light_behaviour
    ]
    off_axis = sum(1 for _, _, dx, dy, b in lit if b != gsignals.phase_of_direction(dx, dy))
    match = mismatch = alone = 0
    for p in plan.placements:
        if p.rule != "signals":
            continue
        fx, fy = -math.sin(math.radians(p.heading)), math.cos(math.radians(p.heading))
        near = [
            (math.hypot(x - p.x, y - p.y), b)
            for x, y, dx, dy, b in lit
            if abs(dx * fx + dy * fy) > 0.7 and math.hypot(x - p.x, y - p.y) < 30.0
        ]
        if not near:
            alone += 1
        elif min(near)[1] == gprops.light_phase(p):
            match += 1
        else:
            mismatch += 1
    return (
        f"signals: {len(plan.signal_junctions)} junctions, {len(plan.signal_phases)} "
        f"approaches, {len(lit)} lit navi nodes ({off_axis} given the other phase than "
        f"their direction so crossing roads alternate); lights vs nearest parallel lit "
        f"navi: {match} same phase, {mismatch} other phase, {alone} with none within 30 m"
    )


SIGNAL_SHOT_REPEATS = 9
SIGNAL_SHOT_WAIT_MS = 4000  # game time between repeats; the light cycle is 32.8 s


def signal_shots(plan, graph, ground) -> list[str]:
    """The same view of the busiest signalised junction (by incident road width)
    repeated so the shots cover one light cycle and queued cars can be seen, plus one
    view each of two more junctions. Camera above a corner, between two approaches."""
    nodes = {n.id: n for n in graph.nodes}
    incident: dict[str, list] = {}
    for e in graph.edges:
        if e.for_vehicles:
            for end in {e.start, e.end}:
                incident.setdefault(end, []).append(e)

    def width(node_id: str) -> float:
        return sum(e.width_m for e in incident.get(node_id, ()))

    ranked = sorted(plan.signal_junctions, key=lambda n: (-width(n), n))
    shots = []
    for rank, node_id in enumerate(ranked[:3]):
        node = nodes[node_id]
        edges = sorted(incident.get(node_id, ()), key=lambda e: (-e.width_m, e.id))
        dirs = []
        for e in edges[:2]:
            pts = np.asarray(e.points if e.start == node_id else e.points[::-1])
            d = pts[min(3, len(pts) - 1)] - pts[0]
            dirs.append(d / (np.hypot(*d) or 1.0))
        corner = sum(dirs) if len(dirs) == 2 else dirs[0]
        corner = corner / (np.hypot(*corner) or 1.0)
        cx, cy = node.x + corner[0] * 28, node.y + corner[1] * 28
        cz, tz = ground(cx, cy) + 14, ground(node.x, node.y) + 1
        repeats = SIGNAL_SHOT_REPEATS if rank == 0 else 1
        for k in range(repeats):
            shots.append(
                f"signal{rank}_t{k} {cx:.1f} {cy:.1f} {cz:.1f} {node.x:.1f} {node.y:.1f} {tz:.1f}"
                + (f" {SIGNAL_SHOT_WAIT_MS}" if k else "")
            )
    return shots


def prop_shots(plan, features, graph, ground) -> list[str]:
    """Street level along the residential street with the most trees and lamps, a
    signalised junction, the edge of a wood from the nearest road, and a park or
    cemetery. Locations come from the placements."""
    shots = []
    by_source: dict[str, list] = {}
    for p in plan.placements:
        by_source.setdefault(p.source, []).append(p)
    if graph is not None:
        best = None
        for edge in graph.edges:
            if edge.highway != "residential" or edge.bridge or edge.length < 60:
                continue
            here = [p for p in by_source.get(edge.id, ()) if p.rule in ("lamps", "street_trees")]
            key = (len(here) / edge.length, edge.id)
            if {p.rule for p in here} == {"lamps", "street_trees"} and (
                best is None or key > best[0]
            ):
                best = (key, edge)
        if best is not None:
            pts = np.asarray(best[1].points)
            a, b = pts[0] + (pts[-1] - pts[0]) * 0.15, pts[0] + (pts[-1] - pts[0]) * 0.85
            shots.append(
                f"props_street {a[0]:.1f} {a[1]:.1f} {ground(a[0], a[1]) + 1.8:.1f} "
                f"{b[0]:.1f} {b[1]:.1f} {ground(b[0], b[1]) + 2.5:.1f}"
            )
        nodes = {n.id: n for n in graph.nodes}
        lit = sorted(plan.signal_junctions, key=lambda n: (-len(by_source.get(n, ())), n))
        if lit:
            node = nodes[lit[0]]
            edges = [e for e in graph.edges if node.id in (e.start, e.end) and e.for_vehicles]
            edge = max(edges, key=lambda e: (e.length, e.id))
            pts = np.asarray(edge.points if edge.end == node.id else edge.points[::-1])
            d = pts[-1] - pts[0]
            d = d / (np.hypot(*d) or 1.0)
            cx, cy = node.x - d[0] * 35, node.y - d[1] * 35
            shots.append(
                f"props_junction {cx:.1f} {cy:.1f} {ground(cx, cy) + 4:.1f} "
                f"{node.x:.1f} {node.y:.1f} {ground(node.x, node.y) + 2:.1f}"
            )
            shots += signal_shots(plan, graph, ground)
    forest = [p for p in plan.placements if p.rule == "forest" and p.value >= 0.8]
    if forest:
        xy = np.array([(p.x, p.y) for p in forest])
        counts = [int((np.hypot(*(xy - xy[k]).T) < 50).sum()) for k in range(len(xy))]
        k = max(range(len(xy)), key=lambda i: (counts[i], forest[i].id))
        fx, fy = (float(v) for v in xy[k])
        eye = None
        if graph is not None:
            pts = np.array([pt for e in graph.edges if e.for_vehicles for pt in e.points])
            if pts.size:
                d = np.hypot(pts[:, 0] - fx, pts[:, 1] - fy)
                if d.min() < 200:
                    ex, ey = (float(v) for v in pts[int(np.argmin(d))])
                    away = np.array([ex - fx, ey - fy]) / max(float(d.min()), 1e-6)
                    eye = (ex + float(away[0]) * 15, ey + float(away[1]) * 15)
        if eye is None:
            eye = (fx - 60.0, fy - 60.0)
        shots.append(
            f"props_wood_edge {eye[0]:.1f} {eye[1]:.1f} {ground(*eye) + 2:.1f} "
            f"{fx:.1f} {fy:.1f} {ground(fx, fy) + 4:.1f}"
        )
    areas = {a.id: a for a in features.areas_of("park", "cemetery")}
    planted = [(len(by_source.get(a, ())), a) for a in sorted(areas) if by_source.get(a)]
    if planted:
        _, area_id = max(planted)
        spots = np.array([(p.x, p.y) for p in by_source[area_id]])
        cx, cy = (float(v) for v in spots.mean(axis=0))
        ex, ey = cx, cy - 45.0
        shots.append(
            f"props_{areas[area_id].kind} {ex:.1f} {ey:.1f} {ground(ex, ey) + 2:.1f} "
            f"{cx:.1f} {cy:.1f} {ground(cx, cy) + 2:.1f}"
        )
    return shots


SHOT_GROUPS = (
    "core",
    "far",
    "roads",
    "drape",
    "water",
    "buildings",
    "props",
    "signals",
    "ground",
    "zones",
    "airfield",
    "parked",
    "restart",
    "looks",
    "rail",
    "raildrive",
    "facades",
)
"""Shot list groups (``--shots``). ``core`` is a short overview; the rest are opt-in, so
a run stays inside the harness's time. ``restart`` starts a second new game."""
DEFAULT_SHOTS = "core"

PLACES_FILE = "saearth-places.txt"  # read by the runtime plugin's teleport keys
PLACE_INSET_M = 300.0


def _heading(dx: float, dy: float) -> float:
    """Game heading in degrees for a direction: 0 faces north, 90 faces west."""
    return math.degrees(math.atan2(-dx, dy)) % 360.0


def play_places(heights, road_graph, building_set, prop_features) -> list[str]:
    """Places for the plugin's teleport keys, as "name x y z [heading]" lines with z
    "ground" (the plugin finds the ground there). Named places are found in the map
    data by tag or by a street name compared with a constant; map text never becomes
    a place name. A place whose data is missing is left out."""
    half = coords.CORE_HALF_M
    inner = half - PLACE_INSET_M
    lines = [
        "# name x y z [heading]; z is a number or ground / ground+N. Written by realterrain.py.",
        "# Keys (defaults): F7 next place, F6 previous place, F8 report. To change them add a",
        "# line such as: keys previous=F6 next=F7 report=F8",
        "spawn 0.0 0.0 ground",
    ]

    def mid(edge) -> tuple[float, float, float]:
        pts = np.asarray(edge.points, dtype=float)
        i = len(pts) // 2
        a, b = pts[max(i - 1, 0)], pts[min(i, len(pts) - 1)]
        if len(pts) % 2 == 0:
            x, y = (a + b) / 2
        else:
            x, y = pts[i]
        return float(x), float(y), _heading(float(b[0] - a[0]), float(b[1] - a[1]))

    vehicle_edges = [] if road_graph is None else [e for e in road_graph.edges if e.for_vehicles]
    if building_set is not None:
        halls = [b for b in building_set.buildings if ("amenity", "townhall") in tuple(b.use_tags)]
        if halls:
            hall = min(
                halls, key=lambda b: (float(np.hypot(*np.asarray(b.outer).mean(axis=0))), b.id)
            )
            hx, hy = (float(v) for v in np.asarray(hall.outer).mean(axis=0))
            # Stand on the nearest street point in front of the town hall.
            best = None
            for edge in vehicle_edges:
                if edge.bridge:
                    continue
                for px, py in edge.points:
                    d = math.hypot(px - hx, py - hy)
                    if best is None or d < best[0]:
                        best = (d, float(px), float(py))
            dx, dy = (best[1], best[2]) if best is not None and best[0] < 150 else (hx, hy)
            lines.append(f"downtown {dx:.1f} {dy:.1f} ground")
        campuses = [c for c in building_set.campuses if c.kind == "university"] or list(
            building_set.campuses
        )

        def area(ring) -> float:
            x, y = ring[:, 0], ring[:, 1]
            return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))) / 2

        if campuses:
            campus = max(campuses, key=lambda c: (sum(area(r) for r in c.rings), c.id))
            ring = max(campus.rings, key=area)
            ux, uy = (float(v) for v in ring.mean(axis=0))
            lines.append(f"university {ux:.1f} {uy:.1f} ground")
            west = max(float(ring[:, 0].min()) - 200.0, -inner)
            lines.append(f"west_of_university {west:.1f} {uy:.1f} ground 90")
    bridges = sorted(
        (e for e in vehicle_edges if e.bridge and e.name and "jay" in e.name.lower()),
        key=lambda e: (-len(e.points), e.id),
    )
    if bridges:
        x, y, h = mid(bridges[0])
        lines.append(f"jay_street_bridge {x:.1f} {y:.1f} ground {h:.0f}")
    motorways = sorted(
        (
            e
            for e in vehicle_edges
            if e.highway == "motorway"
            and not e.bridge
            and all(abs(px) < inner and abs(py) < inner for px, py in e.points)
        ),
        key=lambda e: (-len(e.points), e.id),
    )
    if motorways:
        x, y, h = mid(motorways[0])
        lines.append(f"highway {x:.1f} {y:.1f} ground {h:.0f}")
    corners = (
        ("corner_sw", -1, -1),
        ("corner_se", 1, -1),
        ("corner_nw", -1, 1),
        ("corner_ne", 1, 1),
    )
    for name, sx, sy in corners:
        lines.append(f"{name} {sx * inner:.1f} {sy * inner:.1f} ground")
    # The highest point inside the inset, preferring mapped woods.
    rows, cols = heights.shape
    ys = -half + np.arange(rows)[:, None] * SPACING
    xs = -half + np.arange(cols)[None, :] * SPACING
    usable = (np.abs(xs) <= inner) & (np.abs(ys) <= inner)
    label = "hilltop"
    if prop_features is not None:
        weight = gprops.forest_weight(prop_features, (-half, -half), SPACING, heights.shape)
        if (usable & (weight > 0.5)).any():
            usable = usable & (weight > 0.5)
            label = "wooded_hilltop"
    # A real top: the highest sample within 250 m all round, not one on the inset edge.
    reach = int(250.0 / SPACING)
    padded = np.pad(heights, reach, mode="edge")
    window = 2 * reach + 1
    around = np.lib.stride_tricks.sliding_window_view(padded, window, axis=0).max(axis=-1)
    around = np.lib.stride_tricks.sliding_window_view(around, window, axis=1).max(axis=-1)
    edge = (np.abs(xs) > inner - SPACING) | (np.abs(ys) > inner - SPACING)
    tops = usable & ~edge & (heights >= around)
    masked = np.where(tops if tops.any() else usable, heights, -np.inf)
    row, col = np.unravel_index(int(np.argmax(masked)), heights.shape)
    lines.append(f"{label} {-half + col * SPACING:.1f} {-half + row * SPACING:.1f} ground")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Build the real-terrain spike folder.")
    parser.add_argument("recipe", nargs="?", type=Path, default=DEFAULT_RECIPE)
    parser.add_argument("--far-clip", type=float, default=3000.0)
    parser.add_argument("--ring-km", type=float, default=0.0, help="scenic ring reach, 0 for none")
    parser.add_argument("--roads", action="store_true", help="grade, draw and path the roads")
    parser.add_argument("--no-paths", action="store_true", help="with --roads: no traffic paths")
    parser.add_argument(
        "--mapped-widths",
        action="store_true",
        help="with --roads: draw mapped widths, not the game-lane minimum (8.2 m for 1 + 1)",
    )
    parser.add_argument(
        "--no-drape",
        action="store_true",
        help="with --roads: the earlier road surface (ground sunk under it, skirts everywhere)",
    )
    parser.add_argument(
        "--road-section",
        choices=("level", "follow"),
        default="level",
        help="with --roads: draped road cross-sections level on the smoothed profile with "
        "verges to the ground (default), or following the ground as before spike 19",
    )
    parser.add_argument("--water", action="store_true", help="rivers and lakes with carved beds")
    parser.add_argument("--buildings", action="store_true", help="extruded building footprints")
    parser.add_argument(
        "--buildings-source",
        choices=("osm", "overture"),
        default="overture",
        help="with --buildings: footprints from OpenStreetMap (Overpass) or Overture",
    )
    parser.add_argument(
        "--facades",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --buildings: building classes from land use and the regional preset, "
        "facade and roof textures from the install, porches, chimneys, parapets, "
        "steeples, docks (default; --no-facades: vertex-colour boxes; "
        "docs/spikes/18-facades.md)",
    )
    parser.add_argument(
        "--standins",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --facades: stock models in place of extrusions where the preset lists "
        "one that fits (barns, small churches, fuel canopies; default)",
    )
    parser.add_argument(
        "--building-preset",
        default="ne-us-small-town",
        help="regional building preset in data/presets (with --facades)",
    )
    parser.add_argument("--props", action="store_true", help="trees and street furniture")
    parser.add_argument(
        "--surfaces", action="store_true", help="collision surface ids from the ground cover"
    )
    parser.add_argument(
        "--tree-lods", action="store_true", help="with --props: trees drawn from far away"
    )
    parser.add_argument(
        "--round-crowns",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --tree-lods: broadleaf crowns (default; --no-round-crowns: pyramids)",
    )
    parser.add_argument(
        "--radar",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="radar and pause-map tiles drawn from our layers (default; --no-radar: stock)",
    )
    parser.add_argument(
        "--textures",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="ground and road textures from the user's install, draped car parks "
        "(default; --no-textures: vertex colour only; docs/spikes/16)",
    )
    parser.add_argument("--lod-distance", type=float, default=1500.0)
    parser.add_argument(
        "--lod-stride",
        type=int,
        default=2,
        help="stand-in terrain uses every Nth height sample (default 2: 25 m; 10: 125 m, "
        "the earlier stand-ins)",
    )
    parser.add_argument(
        "--lod-sink",
        type=float,
        default=0.5,
        help="stand-in terrain lowered by this (m; default 0.5, 0 for none)",
    )
    parser.add_argument(
        "--skirts",
        type=float,
        default=6.0,
        help="strips this deep under tile and stand-in edges against cracks (default 6 m, "
        "0 for none)",
    )
    parser.add_argument("--unlinked", action="store_true", help="stand-ins not linked as LODs")
    parser.add_argument(
        "--lod-col", action="store_true", help="give stand-ins a bounds-only collision entry"
    )
    parser.add_argument("--lod-far", action="store_true", help="--lod-count picks the farthest")
    parser.add_argument(
        "--lod-inset", type=float, default=0.0, help="keep stand-in bounds this far inside the box"
    )
    parser.add_argument("--lod-tiles", default="", help="explicit tile indices that get stand-ins")
    parser.add_argument("--tiles-per-ipl", type=int, default=144)
    parser.add_argument("--lod-count", type=int, default=0, help="0 means every tile")
    parser.add_argument("--no-lod", action="store_true", help="tiles only, no stand-ins")
    parser.add_argument("--tile-distance", type=float, default=299.0)
    parser.add_argument(
        "--zones", action="store_true", help="zones, place names and population types"
    )
    parser.add_argument(
        "--parked", action="store_true", help="parked-vehicle generators (implies --airfield)"
    )
    parser.add_argument(
        "--parked-ipl",
        action="store_true",
        help="with --parked: generators in a text IPL (first game after start only) "
        "instead of the script (every new game)",
    )
    parser.add_argument(
        "--airfield", action="store_true", help="runways, taxiways and aprons as flat ground"
    )
    parser.add_argument(
        "--rail",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="with --roads: the railway (track files, graded and drawn beds, level crossings "
        "with barriers, approach path nodes; default; --no-rail: none, and the stock track "
        "files load; docs/spikes/17-railway.md)",
    )
    parser.add_argument(
        "--rail-freight-only",
        action="store_true",
        help="with --rail: random trains are freight only (map setting read by the plugin; "
        "default: the stock mix with Brown Streak passenger sets)",
    )
    parser.add_argument(
        "--rail-boxcars",
        action="store_true",
        help="with --rail-freight-only: box cars mixed into the freight sets",
    )
    parser.add_argument(
        "--rail-max-speed",
        type=float,
        default=0.0,
        help="with --rail: cap on random train speed in m/s (map setting read by the plugin; "
        "default 0: stock speeds)",
    )
    parser.add_argument(
        "--rail-height",
        type=float,
        default=RAIL_ABOVE_BED_M,
        help="with --rail: track node height above the ballast top (m)",
    )
    parser.add_argument(
        "--shots",
        default=DEFAULT_SHOTS,
        help="shot groups, comma separated, or all: " + ", ".join(SHOT_GROUPS),
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output folder (default local/spikes/realterrain); the shot list goes beside it",
    )
    args = parser.parse_args()
    if args.out is not None:
        global OUT, SHOTS
        OUT = args.out.resolve()
        SHOTS = OUT.parent / f"{OUT.name}.shots.txt"
    wanted_shots = set(SHOT_GROUPS) if args.shots == "all" else set(args.shots.split(","))
    if wanted_shots - set(SHOT_GROUPS):
        sys.exit(f"unknown shot groups {sorted(wanted_shots - set(SHOT_GROUPS))}")
    args.airfield = args.airfield or args.parked
    # Facades need buildings and the map's texture dictionary; stand-ins need facades.
    args.facades = args.facades and args.buildings and args.textures
    args.standins = args.standins and args.facades

    install = os.environ.get("SAEARTH_SA_INSTALL")
    library = os.environ.get("SAEARTH_LIBRARY")
    if not install or not library:
        sys.exit("SAEARTH_SA_INSTALL and SAEARTH_LIBRARY must be set.")
    recipe = Recipe.load(args.recipe)
    frame = LocalFrame(*recipe.center)
    extent = (-coords.CORE_HALF_M, coords.CORE_HALF_M)
    dem = fetch_dem(Path(library) / "cache", *grid_bbox(frame, extent))
    real = sample_heights(frame, dem, extent, SPACING)
    original = real.copy()
    core_origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
    sites = None
    air_surface = None
    air_grade = None
    air_keep = ()
    air_note = "no airfield surface"
    if args.airfield or args.parked:
        sites = mapextras.fetch_vehicle_sites(frame, extent, library)
    if args.airfield:
        # Levelled once on the elevation so the roads grade onto the airfield level, and
        # again after road grading so the airfield wins inside its strips and aprons.
        air_surface = gpark.airfield_surface(sites)
        air_keep = gair.keep_out_edges(air_surface)
        air_grade = gair.grade_airfield(real, SPACING, core_origin, air_surface)
        real = air_grade.heights
    road_graph = None
    graded = None
    road_meshes = None
    ride = None
    road_note = "no roads"
    # Hand edits of the library map named like the recipe (override log, rule 7).
    map_entry, map_edits = needslook.map_entry_and_edits(library, recipe.name)
    graph_before_clean = None
    bridge_step = None
    sep_plan = SeparationPlan()
    edit_orphans = ()
    rails, water_lines, lines_note = (), (), "no railways (no --roads)"
    rail_build = None
    if args.rail and not args.roads:
        print("rail: left out, it needs --roads (level crossings, road pins, path nodes)")
        args.rail = False
    if args.roads:
        cache = Path(library) / "cache"
        raw = fetch_roads(cache, *roads_bbox(frame, extent)).raw
        edited = apply_road_edits(build_graph(raw, frame, extent).graph, map_edits)
        edit_orphans = edited.orphans
        graph_before_clean = edited.graph
        road_graph = clean_graph(edited.graph).graph
        road_extra = [f"{len(edited.applied)} hand edits applied, {len(edit_orphans)} not"]
        if not args.mapped_widths:
            # Stopgap until the plugin sets the lane spacing: roads at least as wide as
            # the game's lanes (docs/spikes/10-drivable-roads.md).
            road_graph, widen_step = widen_for_game_lanes(road_graph)
            road_extra.append(f"{len(widen_step.changed)} roads widened for the game's lanes")
        # Bridges with nothing under them (no drop, nothing beneath) are road. Railways
        # and drains count as beneath (docs/spikes/14-bridges-and-findings.md).
        lines = None
        if args.water:
            lines = gwater.build_water_bodies(
                fetch_water(cache, *roads_bbox(frame, extent)).raw, frame, extent
            )
        rails, water_lines, lines_note = needslook.beneath_lines(cache, frame, extent, lines)
        road_graph, bridge_step = ground_shallow_bridges(
            road_graph,
            real,
            SPACING,
            (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
            under=rails + water_lines,
        )
        road_extra.append(f"{len(bridge_step.notes)} bridge chains built as road ({lines_note})")
        # Grade separation: decks get headroom over what passes beneath, on ramps.
        road_graph, sep_plan = plan_grade_separations(road_graph, rails)
        rail_pins = []
        if args.rail:
            # The railway is planned on the ground as graded so far (metres) and the beds
            # are graded in before the roads, so road decks over the line get their
            # headroom over the bed and level crossings are pinned to the ballast top.
            rail_build = railway.plan(
                frame, extent, library, real, SPACING, road_graph, map_edits, args.rail_height
            )
            if rail_build is not None:
                real, rail_grade_note = railway.grade(real, rail_build, SPACING)
                rail_build.note += f"; beds graded before roads: {rail_grade_note}"
                rail_pins = rail_build.pins
        # Draped roads (default): graded here, the ground settled under them on the final
        # grid below. --no-drape: the ground sunk under the road surface, skirts.
        graded = grade_terrain(
            real,
            SPACING,
            (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
            road_graph,
            road_clearance_m=ROAD_CLEARANCE_M if args.no_drape else None,
            separations=sep_plan.separations,
            pins=rail_pins,
        )
        short = sum(1 for r in graded.separations if not r.met)
        road_extra.append(
            f"{len(graded.separations)} grade separations ({short} short of headroom), "
            f"{len(sep_plan.invented)} decks invented or lengthened, "
            f"{len(sep_plan.at_grade)} unresolved at-grade crossings"
        )
        if air_surface is not None:
            air_grade = gair.grade_airfield(graded.heights, SPACING, core_origin, air_surface)
            graded = dataclasses.replace(graded, heights=air_grade.heights)
        real = graded.heights
    water = None
    water_bodies = None
    water_carve = None
    water_note = "no water"
    if args.water:
        # Order: roads graded first (above), then the beds are carved into that grid and
        # the water rectangles fitted; levels come from the elevation before grading.
        cache = Path(library) / "cache"
        origin_xy = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
        bodies = gwater.build_water_bodies(
            fetch_water(cache, *roads_bbox(frame, extent)).raw, frame, extent
        )
        water_bodies = bodies
        levels = gwater.estimate_levels(bodies, original, SPACING, origin_xy)
        if graded is None:
            graded = grade_terrain(real, SPACING, origin_xy, RoadGraph((), ()))
        carve = gwater.carve_water(graded, road_graph or RoadGraph((), ()), levels)
        water_carve = carve
        water = gwater.cover_water(carve)
        graded = water.grade
        real = graded.heights
        water_note = (
            f"water: {len(bodies.bodies)} bodies, {len(levels.regions)} levels "
            f"({', '.join(f'{r.level_m:.1f}' for r in levels.regions[:6])}...), "
            f"{len(water.rects)} quads (stock limit 301), {water.unique_corners} corners "
            f"(1021), {water.block_entries} block entries (701), dropped "
            f"{len(water.dropped_regions)} small pieces"
        )
    if rail_build is not None and graded is not None:
        # Rails win over terrain: the beds again, after road grading and water carving.
        bed_heights, rail_grade_note = railway.grade(graded.heights, rail_build, SPACING)
        graded = dataclasses.replace(graded, heights=bed_heights)
        real = graded.heights
        rail_build.note += f"; beds graded again after roads and water: {rail_grade_note}"
    if road_graph is not None and graded is not None:
        if not args.no_drape:
            graded = settle_ground_under_roads(road_graph, graded, section=args.road_section)
            real = graded.heights
        if rail_build is not None:
            bed_heights, rail_settle_note = railway.settle(graded.heights, rail_build, SPACING)
            graded = dataclasses.replace(graded, heights=bed_heights)
            real = graded.heights
            rail_build.note += f"; {rail_settle_note}"
        road_meshes = build_road_meshes(
            road_graph, graded, drape=not args.no_drape, section=args.road_section
        )
        ride, ride_note = needslook.ride_report(road_graph, graded, road_meshes)
        road_extra.append(
            f"{args.road_section} sections, {road_meshes.verge_triangles} verge triangles, "
            f"{road_meshes.verge_held} edge points whose verge could not reach the ground"
        )
        road_extra.append(ride_note)
        road_note = (
            f"roads: {len(road_graph.edges)} edges, {len(road_meshes.tiles)} tiles with road "
            f"surface, {len(road_meshes.decks)} with bridge decks, grading moved ground by "
            f"up to +{graded.max_raise_m:.1f} / -{graded.max_cut_m:.1f} m "
            f"(sunk under roads by up to {graded.max_sink_m:.1f} m); "
            f"{'draped' if road_meshes.draped else 'skirted'}: "
            f"{road_meshes.surface_triangles} surface + {road_meshes.skirt_triangles} skirt "
            f"triangles, {road_meshes.held_vertices} vertices held; " + "; ".join(road_extra)
        )
    air_meshes = None
    if air_grade is not None:
        final = graded.heights if graded is not None else real
        air_meshes = gair.airfield_meshes(air_grade, final)
        air_note = mapextras.airfield_note(air_grade, air_meshes)
    building_meshes = None
    facade_plan = None
    standin_plan = None
    standin_cat = None
    standin_floors = {}
    standin_note = "no stand-ins"
    building_set = None
    building_note = "no buildings"
    if args.buildings:
        # On the final grid: after road grading and water carving.
        # --buildings-source (docs/spikes/15-overture-buildings.md); osm is the earlier path.
        from saearth.generate.building_clean import clean_machine_footprints
        from saearth.model.building_sources import building_inputs

        b_inputs = building_inputs(Path(library) / "cache", frame, extent, args.buildings_source)
        building_set = build_buildings(b_inputs.raw, frame, extent)
        if args.buildings_source == "overture":
            # Machine-derived footprints: squared, thinned, de-duplicated, off roads.
            keep_off = road_graph if not air_keep else gair.keep_out_graph(air_keep, road_graph)
            if rail_build is not None:
                keep_off = gair.keep_out_graph(rail_build.keep, keep_off)
            building_set = clean_machine_footprints(building_set, keep_off, water_bodies).buildings
        print(b_inputs.describe())
        print("building credits: " + " ".join(b_inputs.credits(building_set)))
        typing = None
        to_decide = building_set.buildings
        if args.facades:
            # Classes from land use and the regional preset (docs/spikes/18-facades.md).
            prop_raw = fetch_props(Path(library) / "cache", *props_bbox(frame, extent)).raw
            preset_obj = facades.load_building_preset(args.building_preset)
            areas = facades.land_use_areas(prop_raw, frame, extent, preset_obj)
            typing = facades.type_buildings(building_set, road_graph, areas, args.building_preset)
            to_decide = typing.buildings
            building_set = dataclasses.replace(building_set, buildings=tuple(to_decide))
        decided = gbuildings.decide_heights(to_decide)
        roof_override = facades.roof_rules(typing.preset) if typing is not None else None
        roofed = gbuildings.decide_roofs(decided.buildings, rules=roof_override).buildings
        removed = deleted_features(map_edits, BUILDINGS_LAYER)  # hand edits (findings fixes)
        roofed = [
            b
            for b in roofed
            if b.id not in removed and (b.osm_ref is None or b.osm_ref not in removed)
        ]
        if typing is not None:
            facade_plan = facades.plan_facades(install, typing, roofed)
            if args.standins:
                standin_plan, _, standin_cat = facades.plan_standins(
                    library, install, typing, roofed
                )
                standin_floors, flat_nodes = facades.flatten_for_standins(
                    real, standin_plan, roofed, road_graph, SPACING, core_origin
                )
                standin_note = (
                    f"stand-ins: {len(standin_plan.placements)} "
                    + ", ".join(
                        f"{p.model} for {p.building_id} (size error {p.size_error:.2f})"
                        for p in standin_plan.placements
                    )
                    + f"; kept the extrusion: {dict(standin_plan.rejected)}; "
                    f"cost {standin_plan.cost()}; {flat_nodes} ground nodes levelled"
                )
        building_meshes = gbuildings.build_building_meshes(
            roofed,
            real,
            SPACING,
            (-coords.CORE_HALF_M, -coords.CORE_HALF_M),
            lod_stride=args.lod_stride,
            roads=road_graph if not air_keep else gair.keep_out_graph(air_keep, road_graph),
            styles=facade_plan.styles if facade_plan is not None else None,
            looks=facade_plan.looks if facade_plan is not None else None,
            replaced=frozenset(p.building_id for p in standin_plan.placements)
            if standin_plan is not None
            else frozenset(),
        )
        overlaps = gbuildings.find_overlaps(roofed, road_graph, water_bodies)
        on_air = (
            gbuildings.find_overlaps(roofed, gair.keep_out_graph(air_keep)).roads
            if air_keep
            else ()
        )
        if rail_build is not None:
            on_bed = gbuildings.find_overlaps(roofed, gair.keep_out_graph(rail_build.keep)).roads
            rail_build.buildings_on_bed = tuple(on_bed)
        stats = building_meshes.stats()
        building_note = (
            f"buildings: {len(roofed)} ({len(building_set.dropped)} dropped), heights "
            + ", ".join(f"{k} {v * 100:.0f} %" for k, v in decided.shares().items())
            + f"; {len(overlaps.roads)} on a carriageway, {len(overlaps.water)} in water, "
            + f"{len({o.building_id for o in on_air})} on the airfield; "
            + "; ".join(
                f"{k} {v['triangles']} triangles in {v['tiles']} tiles" for k, v in stats.items()
            )
        )
        if typing is not None and facade_plan is not None:
            building_note += "\n".join(
                [
                    "",
                    typing.note,
                    facade_plan.note,
                    f"building triangles by part: {dict(building_meshes.extras)}",
                ]
            )
    prop_plan = None
    prop_features = None
    prop_note = "no props"
    if args.props:
        # After roads, water and buildings, on the final grid (before the datum).
        prop_plan, prop_features, prop_note = build_props(
            frame,
            extent,
            library,
            install,
            road_graph,
            building_set,
            water_bodies,
            real,
            keep_out=tuple(air_keep) + (rail_build.keep if rail_build is not None else ()),
        )
    if prop_features is None and (args.zones or args.parked):
        # Zones and parking need the land use and car parks even without --props.
        prop_features = gprops.build_prop_features(
            fetch_props(Path(library) / "cache", *props_bbox(frame, extent)).raw, frame, extent
        )
    zone_plan = None
    zone_note = "no zones"
    if args.zones:
        zone_plan, zone_note = mapextras.build_zone_plan(
            frame, extent, library, prop_features, water_bodies
        )
    parking_plan = None
    parked_note = "no parked vehicles"
    if args.parked:
        parking_plan, parked_note = mapextras.build_parking(
            install,
            sites,
            prop_features,
            prop_plan,
            road_graph,
            building_set,
            water_bodies,
            extra_obstacles=railway.obstacles(rail_build) if rail_build is not None else (),
        )
    ring_real = None
    if args.ring_km > 0:
        ring_half = args.ring_km * 1000.0
        ring_extent = (-ring_half, ring_half)
        ring_dem = fetch_dem(Path(library) / "cache", *grid_bbox(frame, ring_extent))
        ring_real = sample_heights(frame, ring_dem, ring_extent, RING_SPACING)
    # The datum rule from the design: lowest ring terrain minus 20 m (no coast here).
    lowest = float(real.min()) if ring_real is None else float(min(real.min(), ring_real.min()))
    datum = lowest - DATUM_MARGIN
    heights = real - datum
    colours = shade_colours(heights)
    if prop_features is not None:
        weight = gprops.forest_weight(
            prop_features, (-coords.CORE_HALF_M, -coords.CORE_HALF_M), SPACING, heights.shape
        )[..., None]
        tinted = colours.astype(np.float64) * np.array(CANOPY_TINT)
        colours = np.clip(colours * (1 - weight) + tinted * weight, 0, 255).astype(np.uint8)
    if water is not None:
        colours[water.bed] = (np.array(RIVER_BED) * BRIGHTNESS).astype(np.uint8)
    rail_lines = []
    bed_meshes = None
    if rail_build is not None:
        from saearth.generate import railbed

        rail_beds = railway.game_beds(rail_build, datum)
        rail_lines = [
            (np.asarray(b.points)[:, :2], b.width_m / 2.0) for b in rail_beds if len(b.points) > 1
        ]
        bed_meshes = railbed.bed_meshes(
            rail_beds,
            gaps=railbed.crossing_gaps(
                rail_build.plan.crossings, {e.id: e.width_m for e in road_graph.edges}
            ),
        )
        rail_build.note += (
            f"; drawn beds: {bed_meshes.beds} beds, {bed_meshes.track_length_m:.0f} m of track, "
            f"{bed_meshes.triangles} triangles in {len(bed_meshes.track)} tiles; "
            + railway.fit_note(heights, rail_build, datum, SPACING)
        )
    surface_grid = None
    surface_note = "no surfaces (all faces DEFAULT)"
    if args.surfaces:
        surface_grid, surface_note = groundcover.surface_grid(
            heights,
            SPACING,
            prop_features,
            road_graph,
            building_set,
            water,
            install,
            paved_rings=gair.paved_rings(air_surface) if air_surface is not None else (),
            yards=args.textures,
            rail_lines=rail_lines,
        )
    tex = None
    tex_note = "no textures (vertex colour only)"
    if args.textures:
        tex = texturing.prepare(
            install,
            heights,
            SPACING,
            core_origin,
            SUN,
            prop_features,
            road_graph,
            building_set,
            water,
            surface_grid,
            road_meshes,
            paved_rings=gair.paved_rings(air_surface) if air_surface is not None else (),
            rail_lines=rail_lines,
        )
        tex_note = tex.note
        if facade_plan is not None:
            # Facade and roof textures join the map's one TXD.
            tex.textures.extend(facade_plan.textures)
            tex_note += f"; {len(facade_plan.textures)} building textures"
        lod_full = texturing.lod_colours(tex, args.lod_stride, BRIGHTNESS)
        lots = None
        if prop_features is not None and "paved" in tex.looks.names:
            from saearth.generate.paved import paved_area_meshes

            lots = paved_area_meshes(
                [(a.id, a.rings) for a in prop_features.areas_of("parking")],
                heights,
                SPACING,
                core_origin,
                uv_m=tex.looks.periods[tex.looks.index("paved")],
            )
            tex_note += (
                f"; car parks draped: {lots.areas} areas, {lots.triangles} triangles, "
                f"{len(lots.skipped)} skipped"
            )
    crowns = None
    canopy_note = "no tree stand-ins"
    if args.tree_lods and prop_features is not None:
        crowns, canopy_note = groundcover.canopy_points(
            prop_features, prop_plan, heights, SPACING, surface_grid
        )

    if OUT.exists():
        shutil.rmtree(OUT)
    maps = OUT / MAP_DIR
    maps.mkdir(parents=True)
    models = OUT / "models"
    models.mkdir()

    ide_lines = ["objs"]
    pairs: list[tuple[IplInst, IplInst | None]] = []
    col = Col()
    col.models = []
    tile_count = coords.TILE_COUNT
    lod_heights = heights - args.lod_sink
    # With --lod-count N only the N tiles nearest the map centre get a stand-in.
    centre_tile = coords.tile_index(0.0, 0.0)
    by_distance = sorted(
        range(tile_count),
        key=lambda i: (
            abs(coords.tile_col_row(i)[0] - coords.tile_col_row(centre_tile)[0])
            + abs(coords.tile_col_row(i)[1] - coords.tile_col_row(centre_tile)[1]),
            i,
        ),
    )
    if args.lod_tiles:
        by_distance = [int(value) for value in args.lod_tiles.split(",")]
        args.lod_count = len(by_distance)
    if args.lod_far:
        by_distance.reverse()
    lod_tiles = set(by_distance[: args.lod_count])
    largest = {"model": (0, 0, -1), "collision": (0, 0, -1, 0), "stand-in": (0, 0, -1)}
    zero_area_faces = 0
    for index in range(tile_count):
        tile_col, tile_row = coords.tile_col_row(index)
        bounds = coords.tile_bounds(index)
        row0 = tile_row * STEPS
        col0 = tile_col * STEPS
        patch = heights[row0 : row0 + STEPS + 1, col0 : col0 + STEPS + 1]
        origin = (
            (bounds.min_x + bounds.max_x) / 2,
            (bounds.min_y + bounds.max_y) / 2,
            float((patch.min() + patch.max()) / 2),
        )
        name = f"sae_t{index:03d}"
        lod_name = f"LODsae{index:03d}"
        mesh = grid_mesh(heights, colours, row0, col0, 1, origin)
        visual = None
        if tex is not None:
            visual = [
                texturing.ground_mesh(tex, heights, SPACING, core_origin, row0, col0, STEPS, origin)
            ]
        road_parts = []
        if road_meshes is not None:
            road_parts = [
                part[index] for part in (road_meshes.tiles, road_meshes.decks) if index in part
            ]
        if air_meshes is not None and index in air_meshes.tiles:
            # Paved airfield: drawn and collided like a road surface (grey: ROAD).
            road_parts.append(air_meshes.tiles[index])
        air_part = air_meshes.tiles.get(index) if air_meshes is not None else None
        for road_part in road_parts:
            if visual is not None:
                visual.append(
                    texturing.road_mesh(
                        tex,
                        road_part,
                        (origin[0], origin[1], origin[2] + datum),
                        airfield=road_part is air_part,
                    )
                )
            # Road surface (with skirts) and bridge decks join the tile's own model and
            # collision: no extra objects.
            fields = road_part.trimesh_fields((origin[0], origin[1], origin[2] + datum))
            road = TriMesh(
                positions=fields["positions"],
                triangles=fields["triangles"],
                colors=[
                    (int(r * BRIGHTNESS), int(g * BRIGHTNESS), int(b * BRIGHTNESS), a)
                    for r, g, b, a in fields["colors"]
                ],
            )
            mesh = merge_meshes([mesh, road])
        if visual is not None and lots is not None and index in lots.tiles:
            visual.append(texturing.area_mesh(tex, lots.tiles[index], origin, "paved"))
        if visual is not None and bed_meshes is not None:
            # Drawn only: the graded ground under the bed is the collision.
            for bed_tiles, bed_look in (
                (bed_meshes.ballast, "ballast"),
                (bed_meshes.track, "track"),
            ):
                if index in bed_tiles:
                    visual.append(texturing.area_mesh(tex, bed_tiles[index], origin, bed_look))
        lod_mesh = grid_mesh(
            lod_heights,
            lod_full if tex is not None else colours,
            row0,
            col0,
            args.lod_stride,
            origin,
        )
        if args.skirts > 0:
            lod_mesh = merge_meshes(
                [
                    lod_mesh,
                    skirt_mesh(
                        lod_heights,
                        lod_full if tex is not None else colours,
                        row0,
                        col0,
                        args.lod_stride,
                        origin,
                        args.skirts,
                    ),
                ]
            )
            if visual is not None:
                visual.append(skirt_mesh(heights, None, row0, col0, 1, origin, args.skirts, tex))
        if crowns is not None:
            crown_mesh = groundcover.lod_canopy(
                crowns,
                lod_heights,
                SPACING,
                args.lod_stride,
                index,
                origin,
                BRIGHTNESS,
                shape="round" if args.round_crowns else "cone",
            )
            if crown_mesh is not None:
                lod_mesh = merge_meshes([lod_mesh, crown_mesh])
        col_mesh = mesh
        if visual is not None:
            mesh = merge_textured(visual)
        col_materials = None
        if surface_grid is not None:
            col_materials = groundcover.col_materials(
                surface_grid, row0, col0, STEPS, road_parts, road_meshes, index
            )
        if building_meshes is not None:
            # Buildings join the tile's model, collision and stand-in: no extra objects.
            shift = (origin[0], origin[1], origin[2] + datum)
            if index in building_meshes.tiles:
                if building_meshes.textured:
                    part = facades.building_part(
                        building_meshes.tiles[index], shift, building_meshes, facade_plan.looks
                    )
                else:
                    part = building_part(building_meshes.tiles[index], shift)
                if tex is not None:
                    mesh = merge_textured([mesh, part])
                else:
                    mesh = merge_meshes([mesh, part])
            if index in building_meshes.collision:
                col_mesh = merge_meshes(
                    [col_mesh, building_part(building_meshes.collision[index], shift)]
                )
            if index in building_meshes.lod:
                lod_part = building_part(building_meshes.lod[index], shift)
                lod_mesh = merge_meshes([lod_mesh, lod_part])
        write_dff(mesh, models / f"{name}.dff", model_name=name, ambient=0.0, diffuse=0.0)
        reach = None
        if args.lod_inset > 0:
            reach = max(
                coords.CORE_HALF_M - args.lod_inset - max(abs(origin[0]), abs(origin[1])), 1.0
            )
        write_dff(
            lod_mesh,
            models / f"{lod_name}.dff",
            model_name=lod_name,
            ambient=0.0,
            diffuse=0.0,
            max_bounding_radius=reach,
        )
        col_model = build_col_model(
            col_mesh, model_name=name, materials=groundcover.pad_building(col_materials, col_mesh)
        )
        col.models.append(col_model)
        # Zero-area faces are left out by the writer (each would be an invisible wall).
        zero_area_faces += col_mesh.triangle_count - len(col_model.faces)
        if building_meshes is not None:
            one = Col()
            one.models = [col_model]
            entry = (len(col_model.vertices), len(col_model.faces), index, len(one.to_bytes()))
            largest["collision"] = max(largest["collision"], entry)
            largest["model"] = max(
                largest["model"], (mesh.vertex_count, mesh.triangle_count, index)
            )
            largest["stand-in"] = max(
                largest["stand-in"], (lod_mesh.vertex_count, lod_mesh.triangle_count, index)
            )
        if args.lod_col:
            col.models.append(bounds_only(lod_name, lod_mesh, origin, args.lod_inset))
        tile_id = FIRST_ID + index
        lod_id = FIRST_ID + tile_count + index
        tile_txd = texturing.TXD_NAME if tex is not None else STOCK_TXD
        ide_lines.append(f"{tile_id}, {name}, {tile_txd}, {args.tile_distance:g}, 0")
        if args.no_lod or (args.lod_count and index not in lod_tiles):
            if args.lod_col:
                col.models.pop()
            pairs.append((IplInst(tile_id, name, 0, *origin, 0.0, 0.0, 0.0, 1.0), None))
            continue
        ide_lines.append(f"{lod_id}, {lod_name}, {STOCK_TXD}, {args.lod_distance:g}, 0")
        # LOD instances come first in the file; a tile points at its LOD by index.
        pairs.append(
            (
                IplInst(tile_id, name, 0, *origin, 0.0, 0.0, 0.0, 1.0),
                IplInst(lod_id, lod_name, 0, *origin, 0.0, 0.0, 0.0, 1.0),
            )
        )
    ring_note = "no ring"
    ring_insts: list[IplInst] = []
    if ring_real is not None:
        ring_heights = ring_real - datum
        if tex is not None:
            bases = texturing.ring_bases(tex)
            ring_colours = shade_colours(
                ring_heights, RING_SPACING, bases.get("field", FIELD), bases.get("rock", ROCK)
            )
        else:
            ring_colours = shade_colours(ring_heights, RING_SPACING)
        ring_half = args.ring_km * 1000.0
        if args.tree_lods:
            ring_heights, ring_colours = groundcover.ring_canopy(
                ring_heights, ring_colours, RING_SPACING, ring_half, coords.CORE_HALF_M
            )
        inner_reach = min(RING_INNER_KM * 1000.0, ring_half)
        z_origin = float(ring_heights.mean())
        bands = [("LODsaeringa", 1, coords.CORE_HALF_M, inner_reach, 6.0)]
        if ring_half > inner_reach:
            bands.append(("LODsaeringb", RING_OUTER_STRIDE, inner_reach, ring_half, 20.0))
        ring_id = FIRST_ID + 2 * tile_count
        for band_name, stride, hole, reach, sink in bands:
            mesh = band_mesh(
                ring_heights, ring_colours, ring_half, stride, hole, reach, sink, z_origin
            )
            write_dff(
                mesh, models / f"{band_name}.dff", model_name=band_name, ambient=0.0, diffuse=0.0
            )
            col.models.append(whole_bounds(band_name, mesh))
            ide_lines.append(f"{ring_id}, {band_name}, {STOCK_TXD}, 40000, 0")
            # Placed at the map centre: its bounds surround the box, which is what
            # makes the game draw it (see docs/spikes/01-scenic-ring.md).
            ring_insts.append(
                IplInst(ring_id, band_name, 0, 0.0, 0.0, z_origin, 0.0, 0.0, 0.0, 1.0)
            )
            ring_id += 1
        ring_note = (
            f"ring to {args.ring_km:g} km in {len(bands)} objects, "
            f"ring Z {ring_heights.min():.0f}..{ring_heights.max():.0f}"
        )
    standin_insts = []
    if standin_plan is not None and standin_plan.placements:
        extra_ide, standin_insts = facades.write_standins(
            standin_plan,
            standin_cat,
            install,
            models,
            col,
            FIRST_ID + 2 * tile_count + 10,
            standin_floors,
            datum,
        )
        ide_lines += extra_ide
    ide_lines.append("end")
    radar_note = "no radar (stock tiles)"
    if args.radar:
        radar_note = write_radar(
            models,
            OUT,
            surface_grid,
            tex,
            road_graph,
            building_set,
            prop_features,
            air_surface,
            heights,
            prop_features_ok=prop_features is not None,
            rails=railway.radar_lines(rail_build) if rail_build is not None else (),
            building_colours=building_meshes.colours
            if building_meshes is not None and building_meshes.textured
            else None,
        )
    if tex is not None:
        tex_note += f"; {texturing.TXD_NAME}.txd {texturing.write(tex, models) / 1e6:.2f} MB"
    (maps / "terrain.ide").write_text("\n".join(ide_lines) + "\n", encoding="ascii", newline="\n")
    # A placement file lists its stand-ins first; a tile names its stand-in by its
    # index in the same file. One file with more than about a thousand lines crashed
    # the game (432 linked pairs worked, 576 did not), so the tiles are split up.
    ipl_names = []
    for start in range(0, len(pairs), args.tiles_per_ipl):
        group = pairs[start : start + args.tiles_per_ipl]
        lods = [lod for _, lod in group if lod is not None]
        lines = list(lods)
        next_lod = 0
        for tile, lod in group:
            if lod is None or args.unlinked:
                lines.append(tile)
            else:
                lines.append(dataclasses.replace(tile, lod_index=next_lod))
            if lod is not None:
                next_lod += 1
        ipl_name = f"terrain{len(ipl_names):02d}.ipl"
        write_ipl(lines, maps / ipl_name)
        ipl_names.append(ipl_name)
    (maps / "terrain.col").write_bytes(col.to_bytes())
    if ring_insts:
        write_ipl(ring_insts, maps / "ring.ipl")
        ipl_names.append("ring.ipl")
    if prop_plan is not None:
        ipl_names += write_props(prop_plan, heights, maps)
    if standin_insts:
        write_ipl(standin_insts, maps / "standins.ipl")
        ipl_names.append("standins.ipl")
    rail_files_note = "no railway files"
    if rail_build is not None:

        def rail_ground(x, y):
            g = float(
                terrain_height(heights, SPACING, core_origin, np.array([x]), np.array([y]))[0]
            )
            if ride is None:
                return g
            # The road surface where there is one (level sections stand above the
            # ground sunk under them), less the lift, as the draped road had it. The
            # road meshes are in metres above sea level, heights above the datum.
            top = float(ride[1].top(np.array([x]), np.array([y]))[0]) - datum
            return max(g, top - (graded.lift_m or 0.0)) if np.isfinite(top) else g

        barriers = railway.barrier_insts(rail_build, rail_ground, datum)
        if barriers:
            write_ipl(barriers, maps / "rail.ipl")
            ipl_names.append("rail.ipl")
        settings = mapsettings.MapSettings(
            mapsettings.TrainSettings(
                freight_only=args.rail_freight_only,
                boxcars=args.rail_boxcars,
                max_speed_mps=args.rail_max_speed,
            )
        )
        rail_files_note = railway.write_files(OUT, rail_build, datum, settings)
        rail_files_note += f"; {len(barriers)} barrier models in rail.ipl"
    script_generators = None
    if parking_plan is not None:

        def parked_ground(x, y):
            return terrain_height(
                heights,
                SPACING,
                core_origin,
                np.clip(x, -coords.CORE_HALF_M, coords.CORE_HALF_M),
                np.clip(y, -coords.CORE_HALF_M, coords.CORE_HALF_M),
            )

        level = (
            mapextras.water_level_fn(water_carve, SPACING, datum)
            if water_carve is not None
            else None
        )
        if args.parked_ipl:
            parked_name, _ = mapextras.write_parked(parking_plan, parked_ground, level, maps)
            ipl_names.append(parked_name)
        else:
            script_generators = mapextras.script_generators(parking_plan, parked_ground, level)
            parked_note += f"; {len(script_generators)} generators made by the script"
    if zone_plan is not None:
        zone_files = mapextras.write_zone_files(zone_plan, OUT)
        zone_note += f"; wrote {', '.join(zone_files)}"
    path_note = "no traffic paths"
    if road_graph is not None and not args.no_paths:
        # ModLoader takes nodes*.dat only from a folder named like the archive.
        nodes_dir = OUT / "gta3.img"
        nodes_dir.mkdir()
        phases = prop_plan.signal_phases if prop_plan is not None else ()
        rail_cuts: dict = {}
        rail_cut_problems: list[str] = []
        if rail_build is not None:
            rail_cuts, rail_cut_problems = railway.approach_cuts(rail_build, road_graph, graded)
        compiled = pathnodes.compile_paths(
            path_graph(
                road_graph,
                graded,
                real,
                datum,
                signal_phases=phases,
                centre_z=road_meshes.centre_z if road_meshes is not None else None,
                cuts=rail_cuts,
            )
        )
        pathnodes.write_path_files(compiled, nodes_dir)
        areas = compiled.areas
        path_note = (
            f"paths: {sum(a.vehicle_count for a in areas)} vehicle nodes, "
            f"{sum(a.ped_count for a in areas)} ped nodes, "
            f"most navi nodes in one file {max(len(a.navi) for a in areas)}"
        )
        if rail_build is not None:
            path_note += "\n" + railway.path_check(rail_build, areas, rail_cuts, rail_cut_problems)
        if prop_plan is not None:
            path_note += "\n" + signal_report(prop_plan, areas)
            path_note += "".join("\n" + n for n in compiled.report.notes if "lit at both ends" in n)

    # Needs the slim base archive (tools/spikes/baseimg.py) installed in the work copy:
    # with it the exterior IDE lines can go, which frees the static-object store, and
    # there are no stock stream files or exterior collision archives left to shadow.
    dropped: set[str] = set()
    stock = emptyworld.filtered_stock_lines(Path(install), False, dropped, ())
    if crowns is not None and prop_plan is not None:
        stock, tree_note = groundcover.retune_tree_ides(stock, install, OUT, MAP_DIR, prop_plan)
        canopy_note += f"; {tree_note}"
    ours = format_gta_dat(
        [
            GtaDatLine(Kind.COLFILE, f"{MAP_DIR}/terrain.col", level=0),
            GtaDatLine(Kind.IDE, f"{MAP_DIR}/terrain.ide"),
            *(GtaDatLine(Kind.IPL, f"{MAP_DIR}/{ipl_name}") for ipl_name in ipl_names),
        ]
    )
    text = "\n".join(stock).rstrip() + "\n\n# sa-earth real terrain spike\n" + ours
    (OUT / "data" / "gta.dat").write_text(text, encoding="latin-1", newline="\r\n")
    if water is not None:
        # The game reads data/water.dat; ModLoader takes this one in place of the stock
        # file, so stock water (ocean pieces, inland lakes) is gone with it.
        planes = [
            WaterPlane(
                tuple(
                    WaterVertex(x, y, z, 0.0, 0.0, gwater.WAVE_AMPLITUDE, gwater.WAVE_FREQUENCY)
                    for x, y, z in rect.corners(datum)
                )
            )
            for rect in water.rects
        ]
        write_water(planes, OUT / "data" / "water.dat")
    if args.far_clip > 0:
        ring.patch_timecyc(
            Path(install) / "data" / "timecyc.dat", OUT / "data" / "timecyc.dat", args.far_clip, -1
        )

    def ground(x: float, y: float) -> float:
        col_index = round((x + coords.CORE_HALF_M) / SPACING)
        row_index = round((y + coords.CORE_HALF_M) / SPACING)
        return float(heights[row_index, col_index])

    def ground_bilinear(x: float, y: float) -> float:
        x = min(max(x, -coords.CORE_HALF_M), coords.CORE_HALF_M)
        y = min(max(y, -coords.CORE_HALF_M), coords.CORE_HALF_M)
        origin = (-coords.CORE_HALF_M, -coords.CORE_HALF_M)
        return float(terrain_height(heights, SPACING, origin, np.array([x]), np.array([y]))[0])

    start = (0.0, 0.0, ground(0.0, 0.0) + 1.5)
    script_dir = OUT / "data" / "script"
    script_dir.mkdir(parents=True)
    # Restart points default to the player start until hospitals and police stations
    # are picked from map data.
    # The zone labels the script names come from the same plan as info.zon.
    write_minimal_scm(
        script_dir / "main.scm",
        start,
        zone_population=zone_plan.population() if zone_plan is not None else None,
        car_generators=script_generators,
    )

    top = float(heights.max())
    steep = np.unravel_index(
        int(np.argmax(np.hypot(*np.gradient(heights, SPACING)))), heights.shape
    )
    steep_x = -coords.CORE_HALF_M + steep[1] * SPACING
    steep_y = -coords.CORE_HALF_M + steep[0] * SPACING
    eye = ground(0.0, 0.0) + 120.0
    road_shots: list[str] = []
    if road_graph is not None and graded is not None:
        # Street-level views along the three busiest-class roads nearest the centre.
        rank = {"primary": 0, "secondary": 1, "tertiary": 2, "residential": 3}
        candidates = sorted(
            (
                (
                    rank[edge.highway],
                    float(np.hypot(*graded.profiles[edge.id].xy.mean(axis=0))),
                    edge.id,
                )
                for edge in road_graph.edges
                if edge.highway in rank
                and edge.id in graded.profiles
                and not edge.bridge
                and len(graded.profiles[edge.id].xy) >= 40
            ),
        )
        for number, (_, _, edge_id) in enumerate(candidates[:3]):
            profile = graded.profiles[edge_id]
            here = len(profile.xy) // 4
            ahead = min(here + 40, len(profile.xy) - 1)
            x, y = (float(v) for v in profile.xy[here])
            ax, ay = (float(v) for v in profile.xy[ahead])
            z = float(profile.z[here]) - datum
            az = float(profile.z[ahead]) - datum
            road_shots.append(
                f"street{number} {x:.1f} {y:.1f} {z + 4:.1f} {ax:.1f} {ay:.1f} {az + 1:.1f}"
            )
            road_shots.append(
                f"above{number} {x:.1f} {y:.1f} {z + 60:.1f} {ax:.1f} {ay:.1f} {az:.1f}"
            )
            road_shots.append(f"probe onroad{number} {x:.1f} {y:.1f} {z + 4:.1f}")
    water_shots: list[str] = []
    if water is not None and road_graph is not None and graded is not None:
        water_shots = river_shots(road_graph, graded, water, datum)
    props_shots: list[str] = []
    if prop_plan is not None:
        props_shots = prop_shots(prop_plan, prop_features, road_graph, ground_bilinear)
    building_shots: list[str] = []
    if building_meshes is not None and building_meshes.standing:
        building_shots = building_shots_for(
            building_meshes, building_set, road_graph, graded, ground, datum
        )

    def grouped(group, lines):
        return [(group, line) for line in lines]

    signal_part = [s_ for s_ in props_shots if s_.startswith("signal")]
    props_part = [s_ for s_ in props_shots if not s_.startswith("signal")]
    ground_part = []
    if surface_grid is not None:
        ground_part += groundcover.surface_shots(surface_grid, SPACING, ground_bilinear, heights)
    if crowns is not None:
        ground_part += groundcover.woods_distance_shots(
            prop_features, SPACING, heights.shape, ground_bilinear
        )
    props_part = [s_ for s_ in props_part if s_ not in ground_part]
    town_views = [s_ for s_ in building_shots if s_.split()[0] in ("town_oblique", "main_street")]
    all_shots = [
        *grouped(
            "core",
            [
                f"from_south 0 -2900 {top + 250:.0f} 0 0 {ground(0, 0):.0f}",
                f"from_east 2900 0 {top + 250:.0f} 0 0 {ground(0, 0):.0f}",
                f"north 0 0 {eye:.0f} 0 2500 {eye - 60:.0f}",
                f"east 0 0 {eye:.0f} 2500 0 {eye - 60:.0f}",
                f"south 0 0 {eye:.0f} 0 -2500 {eye - 60:.0f}",
                f"west 0 0 {eye:.0f} -2500 0 {eye - 60:.0f}",
                f"probe centre 0 0 {ground(0, 0) + 6:.0f}",
                *town_views,
            ],
        ),
        *grouped(
            "far",
            [
                f"high_north 0 -1500 {top + 600:.0f} 0 6000 {top:.0f}",
                f"high_east -1500 0 {top + 600:.0f} 6000 0 {top:.0f}",
                f"high_south 0 1500 {top + 600:.0f} 0 -6000 {top:.0f}",
                f"high_west 1500 0 {top + 600:.0f} -6000 0 {top:.0f}",
            ],
        ),
        *grouped("roads", road_shots),
        *grouped(
            "drape",
            roadshots.drape_shots(
                road_graph, graded, original, SPACING, ground_bilinear, datum, building_set
            )
            if road_graph is not None and graded is not None
            else (),
        ),
        *grouped("water", water_shots),
        *grouped("buildings", [s_ for s_ in building_shots if s_ not in town_views]),
        *grouped("props", props_part),
        *grouped("signals", signal_part),
        *grouped("ground", ground_part),
        *grouped(
            "ground",
            [f"probe steep {steep_x:.0f} {steep_y:.0f} {ground(steep_x, steep_y) + 6:.0f}"],
        ),
        *grouped(
            "zones",
            mapextras.zone_shots(zone_plan, ground_bilinear) if zone_plan is not None else (),
        ),
        *grouped(
            "airfield",
            mapextras.airfield_shots(air_grade, ground_bilinear) if air_grade is not None else (),
        ),
        *grouped(
            "parked",
            mapextras.parked_shots(parking_plan, ground_bilinear)
            if parking_plan is not None
            else (),
        ),
        *grouped(
            "restart",
            mapextras.parked_restart_shots(parking_plan, ground_bilinear)
            if parking_plan is not None
            else (),
        ),
    ]
    places = play_places(heights, road_graph, building_set, prop_features)
    places += mapextras.extra_places(parking_plan, air_grade)
    if rail_build is not None and rail_build.plan.route is not None:
        places += railway.places(rail_build, graded)
        all_shots += grouped(
            "rail", railway.rail_shots(rail_build, graded, ground_bilinear, datum, top)
        )
        all_shots += grouped("raildrive", railway.drive_shots(rail_build, datum))
    bld_views = looks.building_views(
        building_set=building_set,
        road_graph=road_graph,
        prop_features=prop_features,
        ground=ground_bilinear,
        places=places,
    )
    if standin_plan is not None and road_graph is not None:
        segs = looks._road_segments(road_graph)
        for k, p in enumerate(standin_plan.placements[:3]):
            bld_views += looks._street_and_air(
                f"bld_standin{k}", segs, p.footprint[0], p.footprint[1], ground_bilinear
            )
    if facade_plan is not None and building_set is not None and road_graph is not None:
        bld_views += facades.style_views(
            facade_plan, building_set, looks._road_segments(road_graph), ground_bilinear
        )
    bld_views += looks.town_sweep(places, FIRST_ID)
    # Building views: their own group, and part of "looks" (docs/spikes/18-facades.md).
    all_shots += grouped("facades", bld_views)
    if "looks" in wanted_shots:
        all_shots += grouped("looks", bld_views)
        all_shots += grouped(
            "looks",
            looks.looks_shots(
                heights=heights,
                spacing=SPACING,
                ground=ground_bilinear,
                road_graph=road_graph,
                graded=graded,
                prop_features=prop_features,
                surface_grid=surface_grid,
                places=places,
                air_grade=air_grade,
                water_shots=water_shots,
                first_id=FIRST_ID,
            ),
        )
    chosen = [line for group, line in all_shots if group in wanted_shots]
    header = (
        "# name x y z lookx looky lookz [wait_ms]   |   probe name x y z   |   commands; "
        f"groups {','.join(g for g in SHOT_GROUPS if g in wanted_shots)}"
    )
    SHOTS.write_text("\n".join([header, *chosen]) + "\n", encoding="ascii", newline="\n")
    counts = {}
    for group, _ in all_shots:
        counts[group] = counts.get(group, 0) + 1
    shot_note = f"shots: {len(chosen)} lines written; available by group {counts}"
    (OUT / PLACES_FILE).write_text("\n".join(places) + "\n", encoding="ascii", newline="\n")
    if map_entry is not None:
        # The world map's place and respawn layers read these from the library map's
        # build folder (saearth.api.markers), in the mod folder's own layout.
        for rel in (Path(PLACES_FILE), Path("data") / "script" / "main.scm"):
            target = map_entry.build_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(OUT / rel, target)

    # The "needs a look" list (docs/spikes/14-bridges-and-findings.md).
    stage_notes = [("props", n) for n in (prop_plan.notes if prop_plan is not None else ())]
    stage_notes += [("parked", n) for n in (parking_plan.notes if parking_plan else ())]
    stage_notes += [("zones", n) for n in (zone_plan.notes if zone_plan is not None else ())]
    stage_notes += [("airfield", n) for n in (air_grade.notes if air_grade is not None else ())]
    if road_graph is not None and not args.no_paths:
        stage_notes += [("paths", n) for n in compiled.report.notes]
    if water is not None and water.dropped_regions:
        stage_notes.append(("water", f"{len(water.dropped_regions)} small water pieces dropped"))
    abut = abutment_points(road_graph, graded.profiles) if road_graph is not None else None
    if ride is not None:
        needslook.write_ride(OUT, ride)
    findings_note = needslook.write_findings(
        OUT,
        map_entry,
        map_edits,
        graph_before_clean=graph_before_clean,
        road_graph=road_graph,
        bridge_step=bridge_step,
        plan=sep_plan,
        graded=graded if road_graph is not None else None,
        road_meshes=road_meshes,
        rails=rails,
        water=water_lines,
        edit_orphans=edit_orphans,
        terrain=lambda x, y: terrain_height(real, SPACING, core_origin, x, y),
        abutments=None if abut is None else (lambda x, y: ramp_weight(x, y, abut) < 1.0),
        traffic_classes=TRAFFIC_CLASSES,
        building_overlaps=overlaps.roads if building_set is not None else (),
        building_centroids={b.id: b.centroid for b in building_set.buildings}
        if building_set is not None
        else None,
        unlit=prop_plan.signal_unlit if prop_plan is not None else (),
        zone_dropped=zone_plan.dropped if zone_plan is not None else (),
        zone_positions=needslook.place_positions(library, frame, extent) if zone_plan else None,
        parking_emptied=parking_plan.emptied if parking_plan is not None else (),
        notes=stage_notes,
        in_water=water_carve.roads_in_water if water_carve is not None else (),
        source=f"tools/spikes/realterrain.py {recipe.name}",
        extra=railway.findings(rail_build, building_set) if rail_build is not None else (),
        ride=ride,
    )

    print(f"Wrote {OUT} and {SHOTS}")
    print(
        f"{recipe.name}: real elevation {real.min():.1f}..{real.max():.1f} m, datum {datum:.1f}, "
        f"game Z {heights.min():.1f}..{heights.max():.1f}; {tile_count} tiles + {tile_count} LODs"
    )
    print(ring_note)
    print(road_note)
    print(water_note)
    print(building_note)
    print(standin_note)
    print(prop_note)
    print(surface_note)
    print(canopy_note)
    print(tex_note)
    print(radar_note)
    if building_meshes is not None:
        print(
            "largest tiles (vertices, faces, tile): "
            f"model {largest['model']}, collision {largest['collision'][:3]} "
            f"({largest['collision'][3]} bytes as a COL entry), stand-in {largest['stand-in']}; "
            "limit 65535 vertices and faces per model"
        )
    print(
        f"collision: {zero_area_faces} zero-area faces left out of the tiles' collision "
        "(docs/spikes/13-invisible-walls.md)"
    )
    print(path_note)
    if rail_build is not None:
        print(rail_build.note)
        print(railway.separation_note(rail_build, graded, heights, datum, SPACING))
        print(rail_files_note)
    print(air_note)
    print(zone_note)
    print(parked_note)
    print(shot_note)
    print(findings_note)
    print(
        f"{len(stock)} stock gta.dat lines kept; "
        f"far clip {args.far_clip:g}; start {start[0]:.0f}, {start[1]:.0f}, {start[2]:.1f}; "
        f"centre ground {ground(0, 0):.1f}; steepest at ({steep_x:.0f}, {steep_y:.0f})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
