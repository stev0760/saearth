"""Ground surfaces stage: what the ground is made of, one class per terrain grid cell.

San Andreas reads a surface id from every collision face. The id decides footstep and
tyre sounds, grip, skid marks, and whether the game scatters grass ("plants",
``data/plants.dat``) and procedural objects (bushes, small trees, flowers,
``data/procobj.dat``) on the face. Both are switched on per surface in
``data/surfinfo.dat`` (the ``PROC_PLANT`` and ``PROC_OBJ`` columns).

This module turns layers the other stages already make into a ``SurfaceGrid``: one
``Surface`` class per cell of the height grid (cell (r, c) spans nodes (r, c) to
(r + 1, c + 1)). Writers look the SA id up in ``SA_SURFACES``, the only table that
maps a class to a game id. Nothing here touches SA files.

Priority, highest first (``classify_surfaces``):

1. ``RIVER_BED``: at least two corners of the cell under water, and none more than
   ``BED_BANK_RISE_M`` above the highest of those (such a cell is a bank: ``BANK``, or
   ``ROCK`` when steep).
2. ``UNDER_ROAD``: the cell touches a vehicle road's footprint (half width plus a
   margin). The terrain is sunk only a few centimetres under the road surface, so
   grass on these faces would show through the tarmac. No scatter.
3. ``PAVED``: parking areas, cells whose centre is inside a building footprint and, in
   commercial and industrial land, the cells around buildings (``PAVED_YARD_CELLS``).
4. ``BANK``: next to a river-bed cell.
5. ``CREEK_BED``: a creek's bed (``saearth.generate.water.CREEK_WIDTH_M``): a stream
   too narrow to be game water, drawn as ground (docs/spikes/110).
6. ``ROCK``: slope of at least ``ROCK_SLOPE_DEG``.
7. ``WOOD`` / ``WOOD_EDGE``: mean forest weight of the corners (``forest_weight`` of
   the props stage) at least ``WOOD_WEIGHT`` / ``WOOD_EDGE_WEIGHT``.
8. Farmland (``FIELD_1`` .. ``FIELD_6``, ``saearth.generate.farmland``): crop fields,
   pasture, meadow and orchards, one slot per look of the biome's field table.
9. ``SCRUB``, ``PARK_GRASS`` (parks, cemeteries, sport grounds, mapped grass),
   ``URBAN_GRASS`` (residential, commercial and industrial land, and cells near
   buildings), then ``FIELD`` for everything else.

Faces that are not terrain: road surface faces get ``ROAD`` or ``TRACK``
(``road_face_surfaces``), bridge decks ``ROAD``, building collision ``BUILDING``.

Surface ids were chosen from the stock data files (read, not shipped); see
``docs/spikes/09-surfaces-and-tree-lods.md`` for the table and the reasons.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _terrain_native
from saearth.generate._propfeatures import PropFeatures, fill_even_odd
from saearth.model.roadgraph import RoadGraph

F64 = NDArray[np.float64]
B = NDArray[np.bool_]


class Surface(IntEnum):
    """Surface classes. Values are the codes stored in ``SurfaceGrid.classes``."""

    FIELD = 0
    URBAN_GRASS = 1
    PARK_GRASS = 2
    SCRUB = 3
    WOOD_EDGE = 4
    WOOD = 5
    ROCK = 6
    BANK = 7
    PAVED = 8
    UNDER_ROAD = 9
    RIVER_BED = 10
    ROAD = 11
    TRACK = 12
    BUILDING = 13
    RAIL = 14
    STAIRS = 15
    FIELD_1 = 16
    FIELD_2 = 17
    FIELD_3 = 18
    FIELD_4 = 19
    FIELD_5 = 20
    FIELD_6 = 21
    FIELD_7 = 22
    FIELD_8 = 23
    CREEK_BED = 24


FIELD_SLOTS: tuple[Surface, ...] = (
    Surface.FIELD_1,
    Surface.FIELD_2,
    Surface.FIELD_3,
    Surface.FIELD_4,
    Surface.FIELD_5,
    Surface.FIELD_6,
    Surface.FIELD_7,
    Surface.FIELD_8,
)
"""Farmland and land-cover ground (``saearth.generate.farmland``,
``build.glue.farmglue.cells``): one slot per (look, SA surface) pair of the map's biome
field and cover tables (``saearth.generate.biome``). Their look and SA id come
from that table (``ground_look_table``, ``SurfaceGrid.overrides``); the defaults below
only stand in when no biome says otherwise."""


@dataclass(frozen=True)
class SaSurface:
    id: int
    """Index of the line in stock ``surfinfo.dat`` (the game's fixed surface enum)."""
    name: str
    """Its name in ``surfinfo.dat``; ``check_surface_names`` compares the two."""
    why: str


SA_SURFACES: Mapping[Surface, SaSurface] = {
    Surface.FIELD: SaSurface(10, "GRASS_MEDIUM_LUSH", "green plants, no objects"),
    Surface.URBAN_GRASS: SaSurface(9, "GRASS_SHORT_LUSH", "short green plants, no objects"),
    Surface.PARK_GRASS: SaSurface(
        9, "GRASS_SHORT_LUSH", "as lawns; P_GRASS_SHORT (80) drew 2.5x scaled blades in game"
    ),
    Surface.SCRUB: SaSurface(111, "P_BUSHY", "genVEG bushes only"),
    Surface.WOOD_EDGE: SaSurface(22, "WOODLANDGROUND", "forest-floor plants, no objects"),
    Surface.WOOD: SaSurface(128, "P_FORESTSTUMPS", "plants, tall grass, cedar/fir/ash/pine"),
    Surface.ROCK: SaSurface(35, "ROCK_DRY", "no scatter, rock sounds, no climb block"),
    Surface.BANK: SaSurface(11, "GRASS_LONG_LUSH", "plants only"),
    Surface.PAVED: SaSurface(4, "PAVEMENT", "no scatter, peds treat it as pavement"),
    Surface.UNDER_ROAD: SaSurface(20, "MEADOW", "grass sounds, no scatter"),
    Surface.RIVER_BED: SaSurface(38, "WATER_RIVERBED", "stock river bed, no scatter"),
    Surface.CREEK_BED: SaSurface(
        154,
        "P_RIVERBEDSTONE",
        "stock river-bed stone: loose ground, not water (WATER_RIVERBED is flagged as "
        "water, which wets cars and peds), no plants; docs/spikes/110",
    ),
    Surface.ROAD: SaSurface(1, "TARMAC", "road"),
    Surface.TRACK: SaSurface(27, "DIRTTRACK", "unpaved road, no scatter"),
    Surface.BUILDING: SaSurface(0, "DEFAULT", "unchanged for buildings"),
    Surface.RAIL: SaSurface(178, "RAILTRACK", "stock rail track: road grip, no scatter"),
    Surface.STAIRS: SaSurface(
        161, "STAIRSSTONE", "the ramp over a flight of steps, as stock stone stairs collide"
    ),
    **{
        slot: SaSurface(10, "GRASS_MEDIUM_LUSH", "farmland slot; the biome sets the real id")
        for slot in FIELD_SLOTS
    },
}
"""The one table from surface class to SA surface id."""

ROCK_SLOPE_DEG = 40.0
BED_BANK_RISE_M = 3.0
"""Own choice: a cell with at least two corners under water whose highest corner stands
more than this above its highest wet corner is bank (or rock), not river bed. A shore
cell, a wet corner on the bed and a dry one on the bank lip, rises 1 to 2 m."""
WOOD_WEIGHT = 0.6
WOOD_EDGE_WEIGHT = 0.25
ROAD_MARGIN_M = 1.5
"""Beyond the carriageway edge (skirts, rounding of the road mesh)."""
ROAD_SAMPLE_M = 2.0
URBAN_NEAR_BUILDING_M = 40.0
PAVED_YARD_CELLS = 1
"""In commercial and industrial land, cells this many cells (square dilation) around a
building are paved: forecourts, yards and service areas."""
PAVED_YARD_KINDS = ("commercial", "industrial")

PARK_KINDS = ("park", "cemetery", "sport", "grass")
URBAN_KINDS = ("residential", "commercial", "industrial")
UNPAVED_RED_MINUS_BLUE = 15
"""Road mesh vertex colours: unpaved roads are brown (red well above blue), paved grey."""
VERGE_GREEN_MARGIN = 15
"""Road mesh vertex colours: verges are green (green well above red and blue)."""


def sa_id(surface: Surface) -> int:
    return SA_SURFACES[surface].id


def check_surface_names(names: Sequence[str]) -> list[str]:
    """Problems with ``SA_SURFACES`` against the install's surface names in id order
    (``saearth.catalog.sources.read_surface_names``). Empty when all match."""
    problems = []
    for surface, info in SA_SURFACES.items():
        if info.id >= len(names):
            problems.append(f"{surface.name}: id {info.id} not in surfinfo.dat")
        elif names[info.id].upper() != info.name:
            problems.append(f"{surface.name}: id {info.id} is {names[info.id]}, not {info.name}")
    return problems


@dataclass(frozen=True, eq=False)
class GroundLayers:
    """Per-cell masks (shape = node grid shape minus one) and per-node layers."""

    forest: NDArray[np.floating] | None = None
    """Per node, 0..1."""
    bed: B | None = None
    """Per node: under water."""
    creek: B | None = None
    """Per cell: a creek's bed (``water.WaterCover.creek_cells``)."""
    road: B | None = None
    paved: B | None = None
    scrub: B | None = None
    park: B | None = None
    urban: B | None = None
    rail: B | None = None
    """Per cell: under a railway bed."""
    fields: NDArray[np.uint8] | None = None
    """Per cell: a ``FIELD_SLOTS`` code where farmland lies (``farmland.field_cells``),
    ``NO_FIELD`` elsewhere. Fields win over the open-ground, lawn, park and scrub
    classes and lose to everything from woods up."""


NO_FIELD = 255
"""``GroundLayers.fields`` value of a cell with no farmland."""


@dataclass(frozen=True, eq=False)
class SurfaceGrid:
    classes: NDArray[np.uint8]
    """``Surface`` code per cell, shape (rows - 1, cols - 1) of the node grid."""
    keep_off: B | None = None
    """Cells kept free of trees and kit though drawn as their class: the creeks' and
    channels' beds and banks (``water.WaterCover.bed_cells``, docs/spikes/110)."""
    overrides: tuple[tuple[int, int], ...] = ()
    """(``Surface`` code, SA id) pairs that replace ``SA_SURFACES`` for this map: the
    biome's ground and field surfaces (``saearth.generate.biome``). Empty: the stock
    table, as every map before biomes."""

    def sa_ids(self) -> NDArray[np.uint8]:
        table = np.zeros(max(Surface) + 1, dtype=np.uint8)
        for surface, info in SA_SURFACES.items():
            table[surface] = info.id
        for code, sa in self.overrides:
            table[code] = sa
        out: NDArray[np.uint8] = table[self.classes]
        return out

    def tile_materials(self, row0: int, col0: int, steps: int) -> list[int]:
        """SA ids for the faces of a grid mesh over cells ``row0 .. row0 + steps`` and
        ``col0 .. col0 + steps``: two faces per cell, cells row-major (south to north,
        west to east), as ``tools/spikes/realterrain.grid_mesh`` builds them."""
        block = self.sa_ids()[row0 : row0 + steps, col0 : col0 + steps]
        return [int(v) for v in np.repeat(block.ravel(), 2)]

    def counts(self) -> dict[str, int]:
        values, numbers = np.unique(self.classes, return_counts=True)
        return {Surface(int(v)).name: int(n) for v, n in zip(values, numbers, strict=True)}


def _slope_deg(heights: F64, spacing: float) -> F64:
    """Steepest slope per cell from its two triangles' corner differences."""
    h = heights
    dx = (h[:-1, 1:] - h[:-1, :-1] + h[1:, 1:] - h[1:, :-1]) / (2 * spacing)
    dy = (h[1:, :-1] - h[:-1, :-1] + h[1:, 1:] - h[:-1, 1:]) / (2 * spacing)
    out: F64 = np.degrees(np.arctan(np.hypot(dx, dy)))
    return out


def _corner_mean(values: NDArray[np.floating]) -> F64:
    v = np.asarray(values, dtype=np.float64)
    out: F64 = (v[:-1, :-1] + v[:-1, 1:] + v[1:, :-1] + v[1:, 1:]) / 4.0
    return out


def _corner_max(values: NDArray[np.floating]) -> F64:
    v = np.asarray(values, dtype=np.float64)
    out: F64 = np.maximum(np.maximum(v[:-1, :-1], v[:-1, 1:]), np.maximum(v[1:, :-1], v[1:, 1:]))
    return out


def _dilate(mask: B, cells: int) -> B:
    out = mask.copy()
    for _ in range(cells):
        grown = out.copy()
        grown[1:, :] |= out[:-1, :]
        grown[:-1, :] |= out[1:, :]
        grown[:, 1:] |= out[:, :-1]
        grown[:, :-1] |= out[:, 1:]
        out = grown
    return out


def classify_surfaces(
    heights: NDArray[np.floating], spacing: float, layers: GroundLayers
) -> SurfaceGrid:
    """One ``Surface`` per cell of the node grid ``heights`` (see the module notes for
    the order). Pure array work: same input, same output."""
    h = np.asarray(heights, dtype=np.float64)
    shape = (h.shape[0] - 1, h.shape[1] - 1)

    def cell_mask(mask: B | None) -> B:
        if mask is None:
            return np.zeros(shape, dtype=bool)
        if mask.shape != shape:
            raise ValueError(f"cell mask has shape {mask.shape}, expected {shape}")
        return mask

    classes = np.full(shape, int(Surface.FIELD), dtype=np.uint8)

    def put(where: B, surface: Surface) -> None:
        # Lower priority first, so later calls win.
        classes[where] = int(surface)

    put(cell_mask(layers.urban), Surface.URBAN_GRASS)
    put(cell_mask(layers.park), Surface.PARK_GRASS)
    put(cell_mask(layers.scrub), Surface.SCRUB)
    if layers.fields is not None:
        if layers.fields.shape != shape:
            raise ValueError(f"field layer has shape {layers.fields.shape}, expected {shape}")
        here = layers.fields != NO_FIELD
        classes[here] = layers.fields[here]
    if layers.forest is not None:
        if layers.forest.shape != h.shape:
            raise ValueError(f"forest weight has shape {layers.forest.shape}, expected {h.shape}")
        forest = _corner_mean(layers.forest)
        put(forest >= WOOD_EDGE_WEIGHT, Surface.WOOD_EDGE)
        put(forest >= WOOD_WEIGHT, Surface.WOOD)
    steep = _slope_deg(h, spacing) >= ROCK_SLOPE_DEG
    put(steep, Surface.ROCK)
    bed = np.zeros(shape, dtype=bool)
    if layers.bed is not None:
        if layers.bed.shape != h.shape:
            raise ValueError(f"bed mask has shape {layers.bed.shape}, expected {h.shape}")
        corners = _corner_mean(layers.bed.astype(np.float64))
        bed = corners >= 0.5
        # A cell with two corners under water and the others high on the bank is a
        # bank, not river bed: drawn as river-bed stone it read as a bare cut up the
        # bank (docs/spikes/116). Steep, it is rock.
        wet_top = _corner_max(np.where(layers.bed, h, -np.inf))
        high = bed & (_corner_max(h) - wet_top > BED_BANK_RISE_M)
        bed &= ~high
        put(_dilate(bed, 1) & ~bed, Surface.BANK)
        put(high & ~steep, Surface.BANK)
        put(high & steep, Surface.ROCK)
    put(cell_mask(layers.creek), Surface.CREEK_BED)
    put(cell_mask(layers.paved), Surface.PAVED)
    put(cell_mask(layers.road), Surface.UNDER_ROAD)
    put(cell_mask(layers.rail), Surface.RAIL)
    put(bed, Surface.RIVER_BED)
    return SurfaceGrid(classes)


# --------------------------------------------------------------------------------------
# Layers from the other stages
# --------------------------------------------------------------------------------------


def _cell_centres(origin: tuple[float, float], spacing: float) -> tuple[float, float]:
    return origin[0] + spacing / 2.0, origin[1] + spacing / 2.0


def area_cells(
    features: PropFeatures,
    kinds: Iterable[str],
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
) -> B:
    """Cells whose centre is inside a mapped area of these kinds (even-odd per area)."""
    x0, y0 = _cell_centres(origin, spacing)
    out = np.zeros(shape, dtype=bool)
    for area in features.areas_of(*kinds):
        out |= fill_even_odd(area.rings, x0, y0, spacing, shape)
    return out


def ring_cells(
    rings: Iterable[Sequence[F64]],
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
) -> B:
    """Cells whose centre is inside any of the ring sets (each set even-odd)."""
    x0, y0 = _cell_centres(origin, spacing)
    out = np.zeros(shape, dtype=bool)
    for ring_set in rings:
        out |= fill_even_odd(ring_set, x0, y0, spacing, shape)
    return out


def _densify(points: F64, step: float) -> F64:
    parts = [points[:1]]
    for a, b in itertools.pairwise(points):
        n = max(1, math.ceil(float(np.hypot(*(b - a))) / step))
        t = np.arange(1, n + 1, dtype=np.float64)[:, None] / n
        parts.append(a + (b - a) * t)
    out: F64 = np.concatenate(parts)
    return out


def road_cells(
    graph: RoadGraph,
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
    *,
    margin_m: float = ROAD_MARGIN_M,
) -> B:
    """Cells (squares, not centres) that a vehicle road's footprint touches: within half
    the road width plus ``margin_m`` of its centre line. Tunnels are left out (they are
    not drawn). Conservative: the centre line is sampled every ``ROAD_SAMPLE_M`` and the
    radius grows by half that."""
    return line_cells(
        (
            (np.asarray(edge.points, dtype=np.float64), edge.width_m / 2.0 + margin_m)
            for edge in graph.edges
            if edge.for_vehicles and not edge.tunnel and len(edge.points) >= 2
        ),
        origin,
        spacing,
        shape,
    )


def line_cells(
    lines: Iterable[tuple[F64, float]],
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
) -> B:
    """Cells (squares) touched by any (polyline, half width) strip. By the compiled
    module when it is installed (``_terrain_native``), the same cells."""
    lines = list(lines)
    if _terrain_native.native() is not None:
        got = _terrain_native.line_cells(_line_points(lines, spacing), origin, spacing, shape)
        if got is not None:
            return got
    return _line_cells_py(lines, origin, spacing, shape)


def _line_points(
    lines: Sequence[tuple[F64, float]], spacing: float
) -> tuple[F64, F64, NDArray[np.int64]] | None:
    """Every line's densified points with its radius and reach (as ``_line_cells_py``
    makes them), or None when there are none."""
    parts: list[F64] = []
    radii: list[F64] = []
    reaches: list[NDArray[np.int64]] = []
    for points, half_width in lines:
        if len(points) < 2:
            continue
        pts = _densify(np.asarray(points, dtype=np.float64)[:, :2], ROAD_SAMPLE_M)
        radius = half_width + ROAD_SAMPLE_M / 2.0
        reach = math.ceil(radius / spacing) + 1
        parts.append(pts)
        radii.append(np.full(len(pts), radius, dtype=np.float64))
        reaches.append(np.full(len(pts), reach, dtype=np.int64))
    if not parts:
        return None
    return np.concatenate(parts), np.concatenate(radii), np.concatenate(reaches)


def _line_cells_py(
    lines: Iterable[tuple[F64, float]],
    origin: tuple[float, float],
    spacing: float,
    shape: tuple[int, int],
) -> B:
    """``line_cells`` in numpy, line by line: the reference."""
    rows, cols = shape
    out = np.zeros(shape, dtype=bool)
    for points, half_width in lines:
        if len(points) < 2:
            continue
        pts = _densify(np.asarray(points, dtype=np.float64)[:, :2], ROAD_SAMPLE_M)
        radius = half_width + ROAD_SAMPLE_M / 2.0
        reach = math.ceil(radius / spacing) + 1
        base_c = np.floor((pts[:, 0] - origin[0]) / spacing).astype(np.int64)
        base_r = np.floor((pts[:, 1] - origin[1]) / spacing).astype(np.int64)
        for dr in range(-reach, reach + 1):
            for dc in range(-reach, reach + 1):
                r = base_r + dr
                c = base_c + dc
                ok = (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
                if not ok.any():
                    continue
                cx0 = origin[0] + c * spacing
                cy0 = origin[1] + r * spacing
                dx = np.maximum(np.maximum(cx0 - pts[:, 0], 0.0), pts[:, 0] - (cx0 + spacing))
                dy = np.maximum(np.maximum(cy0 - pts[:, 1], 0.0), pts[:, 1] - (cy0 + spacing))
                hit = ok & (np.hypot(dx, dy) <= radius)
                out[r[hit], c[hit]] = True
    return out


def near_cells(mask: B, spacing: float, distance_m: float) -> B:
    """Cells within about ``distance_m`` (square dilation) of a cell of ``mask``."""
    return _dilate(mask, max(0, round(distance_m / spacing)))


def ground_layers(
    shape: tuple[int, int],
    origin: tuple[float, float],
    spacing: float,
    *,
    features: PropFeatures | None = None,
    forest: NDArray[np.floating] | None = None,
    graph: RoadGraph | None = None,
    building_rings: Iterable[Sequence[F64]] = (),
    bed: B | None = None,
    creek: B | None = None,
    paved_rings: Iterable[Sequence[F64]] = (),
    yards: bool = False,
    rail_lines: Iterable[tuple[F64, float]] = (),
    walk_lines: Iterable[tuple[F64, float]] = (),
    fields: NDArray[np.uint8] | None = None,
) -> GroundLayers:
    """Layers for ``classify_surfaces`` from the stages' outputs. ``shape`` is the node
    grid's; ``origin`` is node (0, 0). Any input may be missing. ``paved_rings`` are
    more paved ground (airfield strips and aprons, ``airfield.paved_rings``). ``yards``
    paves the ground around buildings in commercial and industrial land.
    ``rail_lines`` are railway beds as (centre line, half width): cells they touch get
    the ``RAIL`` class (stock ``RAILTRACK``: no grass is scattered through the bed).
    ``walk_lines`` are drawn walks and steps lying on the terrain (centre line, half
    width, ``saearth.generate.streetscape``): cells they touch join the road layer
    (``UNDER_ROAD``: no grass through the paving; drawn as the ground they lie on).
    ``fields``: farmland slot codes per cell (``farmland.field_cells``); cells in
    residential, commercial or industrial land use and the cells of buildings and
    those next to them (one cell) are left out, so a farmhouse keeps its yard.
    ``creek``: per cell, a creek's bed (``water.WaterCover.creek_cells``)."""
    cells = (shape[0] - 1, shape[1] - 1)
    buildings = ring_cells(building_rings, origin, spacing, cells)
    paved = buildings | ring_cells(paved_rings, origin, spacing, cells)
    urban = near_cells(buildings, spacing, URBAN_NEAR_BUILDING_M)
    scrub = park = None
    if features is not None:
        paved |= area_cells(features, ("parking",), origin, spacing, cells)
        urban |= area_cells(features, URBAN_KINDS, origin, spacing, cells)
        if yards:
            yard_land = area_cells(features, PAVED_YARD_KINDS, origin, spacing, cells)
            paved |= _dilate(buildings, PAVED_YARD_CELLS) & yard_land
        scrub = area_cells(features, ("scrub",), origin, spacing, cells)
        park = area_cells(features, PARK_KINDS, origin, spacing, cells)
    road = road_cells(graph, origin, spacing, cells) if graph is not None else None
    walk_list = list(walk_lines)
    if walk_list:
        walks = line_cells(walk_list, origin, spacing, cells)
        road = walks if road is None else road | walks
    rail_list = list(rail_lines)
    rail = line_cells(rail_list, origin, spacing, cells) if rail_list else None
    field_layer = None
    if fields is not None:
        if fields.shape != cells:
            raise ValueError(f"field layer has shape {fields.shape}, expected {cells}")
        field_layer = np.asarray(fields, dtype=np.uint8).copy()
        clear = _dilate(buildings, 1)
        if features is not None:
            clear |= area_cells(features, URBAN_KINDS, origin, spacing, cells)
        field_layer[clear] = NO_FIELD
    return GroundLayers(
        forest=forest,
        bed=bed,
        creek=creek,
        road=road,
        paved=paved,
        scrub=scrub,
        park=park,
        urban=urban,
        rail=rail,
        fields=field_layer,
    )


def road_face_surfaces(colors: NDArray[np.uint8], triangles: NDArray[np.integer]) -> list[int]:
    """SA ids for road mesh faces (``saearth.generate.roads.build_road_meshes``): the
    mesh colours unpaved roads brown, paved ones grey and verges green, so a face whose
    first vertex is green is ``BANK``, brown ``TRACK``, else ``ROAD``."""
    c = np.asarray(colors, dtype=np.int64)
    first = c[np.asarray(triangles, dtype=np.int64)[:, 0]]
    green = (first[:, 1] - np.maximum(first[:, 0], first[:, 2])) > VERGE_GREEN_MARGIN
    unpaved = (first[:, 0] - first[:, 2]) > UNPAVED_RED_MINUS_BLUE
    ids = {
        "bank": sa_id(Surface.BANK),
        "track": sa_id(Surface.TRACK),
        "road": sa_id(Surface.ROAD),
    }
    return [
        ids["bank"] if g else ids["track"] if u else ids["road"]
        for g, u in zip(green.tolist(), unpaved.tolist(), strict=True)
    ]
