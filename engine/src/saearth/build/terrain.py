"""The terrain tiles, the ring, the radar, props, traffic paths and teleport places of a
built map: the helpers ``tools/spikes/realterrain.py`` kept for itself, moved here
unchanged so the engine's build (``saearth.build.pipeline``) can use them.

Untyped code under a relaxed mypy setting (see pyproject.toml); splitting it into
``generate/`` (compute) and ``writers/`` (files) is follow-up work.
"""

from __future__ import annotations

import math
import time
from collections.abc import Iterable
from pathlib import Path

import numpy as np
from rwfury import ColBounds, ColModel

from saearth.build import cached
from saearth.build.glue import stock
from saearth.catalog.build import ensure_index
from saearth.catalog.index import Catalog
from saearth.catalog.query import required_assets
from saearth.edits import Edit
from saearth.generate import airfield as gair
from saearth.generate import pathnodes
from saearth.generate import props as gprops
from saearth.generate import signals as gsignals
from saearth.generate.roads import terrain_height
from saearth.heartbeat import beat
from saearth.model import coords
from saearth.model.pins import effective_pins
from saearth.model.roadgraph import CLASS_DEFAULTS
from saearth.writers.ipl import IplInst, quaternion_from_heading, write_ipl
from saearth.writers.mesh import Material, TriMesh

MAP_DIR = "data/maps/saearth"


FIRST_ID = 18631


STOCK_TXD = "lodlawnland"


SPACING = 12.5  # metres between height samples (finer than the data, so roads fit)


STEPS = int(coords.TILE_M / SPACING)  # quads per tile side


LOD_STRIDE = 10  # the stand-in uses every tenth sample


DATUM_MARGIN = 20.0


SUN = (-0.5, 0.5, 0.7071)
# Vertex colours come out about twice as bright in game as written.


BRIGHTNESS = 0.5


FIELD = (120, 150, 80)


RIVER_BED = (92, 80, 60)  # tiles under water (--water)
CREEK_BED = (74, 70, 60)  # a creek drawn as ground (docs/spikes/110)


FOREST = (50, 90, 50)


ROCK = (120, 115, 105)
# --props: shaded colours are scaled toward a dark canopy green by the forest weight.


CANOPY_TINT = (0.45, 0.62, 0.42)


PROPS_PER_IPL = 1000  # well under the 4096 limit; a ~1000-line file crashed once (spike 03)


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
            positions=pos,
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
        positions=pos,
        triangles=[tuple(t) for t in tris.tolist()],
        uvs=uvs,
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
    streams=None,
) -> str:
    """radar00..radar143 TXDs drawn from our layers (saearth.generate.radar), loose in
    the map folder so they take the place of the stock tiles; plus a preview PNG."""
    from saearth.generate import radar
    from saearth.writers.png import write_png
    from saearth.writers.txd import Texture, write_txd

    t0 = time.time()
    if tex is not None:
        from saearth.generate.groundlook import GROUND_LOOK

        # The first class of each look (a biome may draw two classes with one look).
        names = {}
        for k, v in sorted((tex.ground_look or GROUND_LOOK).items(), key=lambda kv: -int(kv[0])):
            names[v] = k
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
        streams=streams,
    )
    picture = radar.render_map(layers)
    write_png(picture, out / "radar-preview.png")
    tiles = radar.radar_tiles(picture)
    for number, tile in tiles.items():
        beat()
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


TRAFFIC_CLASSES = frozenset(ROAD_CLASS) - {"service", "track"} | {
    "residential",
    "living_street",
}

TOWN_SPEED_KMH = 65.0
"""A trunk road at or below this speed limit runs through a built-up area (urban
limits: 50 or 60 km/h, 25 to 40 mph) and gets the not-highway bit (PT-2)."""


HIGHWAY_CLEAR_M = 150.0
"""A build takes the highway bit off the path nodes within this distance of a level
junction (``pathnodes.CompileOptions.highway_clear_m``, docs/spikes/95): room for a car
at 2.3 times the cruise speed to come down to the cruise speed before it has to turn."""


def highway_bit(edge) -> bool:
    """Whether a road's traffic path nodes get the game's highway bit (PT-2).

    The game reads a node's two highway bits as a speed setting for cruising traffic
    (``CCarCtrl::FindSpeedMultiplierWithSpeedFromNodes``): highway 2.3 times the car's
    cruise speed, not-highway 1.0, and a car created on a highway node starts at the
    2.3 times speed. The stock files set the highway bit on freeways only, never on a
    town street (measured from the stock files, PT-2). So motorways and their slip
    roads always get it; a trunk road (a national or US route, which often runs
    through a town as its main street) only when its speed limit is above
    ``TOWN_SPEED_KMH``; a trunk slip road with no mapped limit (its speed is the class
    default) keeps it, as its through road usually does."""
    if edge.highway in ("motorway", "motorway_link"):
        return True
    if edge.highway not in ("trunk", "trunk_link"):
        return False
    if edge.highway == "trunk_link" and edge.speed_kmh == CLASS_DEFAULTS["trunk_link"].speed_kmh:
        return True
    return edge.speed_kmh > TOWN_SPEED_KMH


def merge_meshes(parts: list[TriMesh]) -> TriMesh:
    """One vertex-coloured mesh from several."""
    positions: list = []
    triangles: list = []
    colours: list = []
    for part in parts:
        base = len(positions)
        positions.extend(part.positions)
        colours.extend(part.colors or [])
        if base:
            triangles.extend((a + base, b + base, c + base) for a, b, c in part.triangles)
        else:
            triangles.extend(part.triangles)
    if (
        positions
        and len(colours) == len(positions)
        and all(type(part) is TriMesh for part in parts)
    ):
        # Checked meshes, every one with colours: the joined fields are checked already.
        return TriMesh._trusted(tuple(positions), tuple(triangles), colors=tuple(colours))
    return TriMesh(positions=positions, triangles=triangles, colors=colours)


def path_graph(
    graph,
    graded,
    heights,
    datum: float,
    signal_phases=None,
    centre_z=None,
    cuts=None,
    walk_z=None,
) -> pathnodes.PathGraph:
    """The engine road graph as the path compiler's input, with heights in game Z.

    ``signal_phases`` (from the props plan: (junction node ID, approach edge ID,
    phase)) puts a traffic light with that phase on each listed approach, the same
    phase the placed light model shows. ``centre_z`` (``RoadMeshes.centre_z`` of draped
    roads) gives vehicle path heights on the draped surface instead of the profile;
    pedestrian nodes where a footway meets a road take the road's height. ``cuts``
    (edge ID -> distances along its profile) split a vehicle edge into several with
    path nodes there (the approach nodes at level crossings, ``railway.approach_cuts``).
    ``walk_z`` (edge ID -> (distance along its points, height), the stairs of
    ``streetscape``) gives pedestrian nodes on steps the stair's walking height."""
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
                        highway=highway_bit(edge),
                        bridge=edge.bridge,
                        light_a=first and (edge.start, edge.id) in phases,
                        light_b=last and (edge.end, edge.id) in phases,
                        phase_a=phases.get((edge.start, edge.id)) if first else None,
                        phase_b=phases.get((edge.end, edge.id)) if last else None,
                    )
                )
        if edge.mode == "pedestrian" and not edge.tunnel and not edge.bridge:
            stair = (walk_z or {}).get(edge.id)
            za = road_node_z.get(edge.start)
            zb = road_node_z.get(edge.end)
            if stair is not None:
                za = float(stair[1][0]) - datum if za is None else za
                zb = float(stair[1][-1]) - datum if zb is None else zb
            a = node_for(ped_nodes, edge.start, za)
            b = node_for(ped_nodes, edge.end, zb)
            if a == b:
                continue
            if stair is not None:
                interior = tuple(
                    (float(x), float(y), float(z) - datum)
                    for (x, y), z in zip(edge.points[1:-1], stair[1][1:-1], strict=True)
                )
            else:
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


def build_props(
    frame,
    extent,
    library,
    install,
    road_graph,
    building_set,
    water_bodies,
    real,
    keep_out=(),
    rules=None,
    region=None,
    on_road=None,
):
    """Mapped and rule-made trees and street furniture as stock-model placements.
    ``on_road``: the test of points on the drawn road surface (kept clear).
    ``region``: the prop region (``props.REGIONS``, by biome); temperate when None."""
    times = {}
    start = time.perf_counter()
    raw = cached.prop_data(Path(library) / "cache", frame, extent).raw
    features = gprops.build_prop_features(raw, frame, extent)
    times["fetch"] = time.perf_counter() - start
    start = time.perf_counter()
    catalog_dir = Path(library) / "catalog"
    ensure_index(Path(install), catalog_dir)
    catalog = Catalog.load(catalog_dir)
    kept = stock.kept_model_names(Path(install))
    models = gprops.choose_models(
        catalog,
        keep=kept,
        dynamic=stock.object_dat_names(Path(install)),
        region=region if region is not None else gprops.TEMPERATE,
    )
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
        on_road=on_road,
        **({} if rules is None else {"rules": rules}),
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
            f"props not placed {dict(plan.rejected)}; nudged off walks, stairs and "
            f"forecourts {dict(plan.nudged)}; {'; '.join(plan.notes)}",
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
        IplInst(
            p.model_id,
            p.model,
            0,
            p.x,
            p.y,
            float(z),
            *quaternion_from_heading(p.heading),
        )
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


PLACES_FILE = "saearth-places.txt"  # read by the runtime plugin's teleport keys


PLACE_INSET_M = 300.0


def _heading(dx: float, dy: float) -> float:
    """Game heading in degrees for a direction: 0 faces north, 90 faces west."""
    return math.degrees(math.atan2(-dx, dy)) % 360.0


def pinned_place_lines(settings: object, edits: Iterable[Edit] = ()) -> list[str]:
    """Teleport places the user pinned for this map: the pins of the override log
    (layer ``pinned_places``, ``saearth.model.pins``) on top of the older recipe setting
    ``pinned_places`` (a list of ``{"name", "x", "y"}`` with an optional
    ``heading_deg``; map metres from the centre; heading 0 = north, counter-clockwise).
    A pin that is not well formed, lies outside the core or repeats a name is left
    out."""
    return [p.place_line() for p in effective_pins(settings, edits, coords.CORE_HALF_M)]


def play_places(
    heights,
    road_graph,
    building_set,
    prop_features,
    start: tuple[float, float] = (0.0, 0.0),
    start_heading: float | None = None,
) -> list[str]:
    """Places for the plugin's teleport keys, as "name x y z [heading]" lines with z
    "ground" (the plugin finds the ground there). Places are found in the map data by
    rule (tags, sizes, lengths), never by a place's own name; map text never becomes a
    place name. A place whose data is missing is left out. Spots the user pins for one
    map come from its override log (``pinned_place_lines``)."""
    half = coords.CORE_HALF_M
    inner = half - PLACE_INSET_M
    lines = [
        "# name x y z [heading]; z is a number or ground / ground+N. Written by realterrain.py.",
        "# Keys (defaults): F7 next place, F6 previous place, F8 report. To change them add a",
        "# line such as: keys previous=F6 next=F7 report=F8",
        f"spawn {start[0]:.1f} {start[1]:.1f} ground"
        + ("" if start_heading is None else f" {start_heading % 360.0:.1f}"),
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
                halls,
                key=lambda b: (
                    float(np.hypot(*np.asarray(b.outer).mean(axis=0))),
                    b.id,
                ),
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

    # The longest vehicle bridge inside the inset, by length on the map.
    def length(edge) -> float:
        pts = np.asarray(edge.points, dtype=float)
        return float(np.hypot(*np.diff(pts, axis=0).T).sum()) if len(pts) > 1 else 0.0

    bridges = sorted(
        (
            e
            for e in vehicle_edges
            if e.bridge and all(abs(px) < inner and abs(py) < inner for px, py in e.points)
        ),
        key=lambda e: (-length(e), e.id),
    )
    if bridges:
        x, y, h = mid(bridges[0])
        lines.append(f"longest_bridge {x:.1f} {y:.1f} ground {h:.0f}")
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
