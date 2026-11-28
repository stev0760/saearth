"""Ground surface classes on small synthetic grids, the SA id table, and the road and
area masks."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate import surfaces as gs
from saearth.generate._propfeatures import PropArea, PropFeatures
from saearth.generate.surfaces import Surface
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

SPACING = 10.0
ORIGIN = (0.0, 0.0)
NODES = (11, 11)  # 10 x 10 cells over 100 x 100 m
CELLS = (10, 10)


def flat() -> np.ndarray:
    return np.zeros(NODES, dtype=np.float32)


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def area(aid: str, kind: str, ring: np.ndarray) -> PropArea:
    return PropArea(aid, kind, (ring,), ())


def road(width: float = 4.0, highway: str = "residential") -> RoadGraph:
    edge = RoadEdge(
        id="e",
        start="a",
        end="b",
        points=((0.0, 55.0), (100.0, 55.0)),
        highway=highway,
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=width,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )
    return RoadGraph((RoadNode("a", 0.0, 55.0), RoadNode("b", 100.0, 55.0)), (edge,))


def test_table_ids_are_unique_where_they_must_be_and_bytes() -> None:
    for info in gs.SA_SURFACES.values():
        assert 0 <= info.id <= 255
    assert set(gs.SA_SURFACES) == set(Surface)
    # Farmland slots take their ids from the biome table (docs/spikes/57).
    shared = (Surface.ROAD, Surface.TRACK, Surface.BUILDING, Surface.PARK_GRASS, *gs.FIELD_SLOTS)
    terrain = [s for s in Surface if s not in shared]
    assert len({gs.sa_id(s) for s in terrain}) == len(terrain)


def test_check_surface_names() -> None:
    names = [f"S{i}" for i in range(200)]
    for info in gs.SA_SURFACES.values():
        names[info.id] = info.name
    assert gs.check_surface_names(names) == []
    names[gs.sa_id(Surface.WOOD)] = "P_SAND"
    problems = gs.check_surface_names(names)
    assert len(problems) == 1 and "WOOD" in problems[0]
    assert gs.check_surface_names(names[:5])


def test_default_is_field() -> None:
    grid = gs.classify_surfaces(flat(), SPACING, gs.GroundLayers())
    assert grid.classes.shape == CELLS
    assert grid.counts() == {"FIELD": 100}


def test_priorities() -> None:
    forest = np.zeros(NODES, dtype=np.float32)
    forest[:, :6] = 1.0
    urban = np.zeros(CELLS, dtype=bool)
    urban[:, :] = True
    road_mask = np.zeros(CELLS, dtype=bool)
    road_mask[5, :] = True
    paved = np.zeros(CELLS, dtype=bool)
    paved[8, 8] = True
    bed = np.zeros(NODES, dtype=bool)
    bed[0:3, 8:] = True
    layers = gs.GroundLayers(forest=forest, urban=urban, road=road_mask, paved=paved, bed=bed)
    c = gs.classify_surfaces(flat(), SPACING, layers).classes
    assert c[2, 2] == Surface.WOOD  # wood beats urban
    assert c[2, 6] == Surface.URBAN_GRASS  # weight mean 0 east of the wood
    assert c[5, 2] == Surface.UNDER_ROAD  # road beats wood
    assert c[8, 8] == Surface.PAVED
    assert c[0, 9] == Surface.RIVER_BED
    assert c[3, 9] == Surface.BANK


def test_wood_edge_and_rock() -> None:
    forest = np.zeros(NODES, dtype=np.float32)
    forest[:, 5] = 1.0  # cells 4 and 5 have corner mean 0.5
    h = flat().astype(np.float64)
    h[:, 9:] = 30.0  # cells in column 8 rise 30 m over 10 m
    c = gs.classify_surfaces(h, SPACING, gs.GroundLayers(forest=forest)).classes
    assert c[3, 4] == Surface.WOOD_EDGE
    assert c[3, 2] == Surface.FIELD
    assert c[3, 8] == Surface.ROCK


def test_shapes_are_checked() -> None:
    with pytest.raises(ValueError, match="shape"):
        gs.classify_surfaces(flat(), SPACING, gs.GroundLayers(road=np.zeros(NODES, dtype=bool)))
    with pytest.raises(ValueError, match="forest"):
        gs.classify_surfaces(flat(), SPACING, gs.GroundLayers(forest=np.zeros(CELLS)))


def test_tile_materials_order_matches_grid_mesh() -> None:
    classes = np.full(CELLS, int(Surface.FIELD), dtype=np.uint8)
    classes[0, 1] = int(Surface.WOOD)
    classes[1, 0] = int(Surface.ROCK)
    grid = gs.SurfaceGrid(classes)
    mats = grid.tile_materials(0, 0, 2)
    f, w, r = gs.sa_id(Surface.FIELD), gs.sa_id(Surface.WOOD), gs.sa_id(Surface.ROCK)
    # Two faces per cell, row-major: (0,0) (0,1) (1,0) (1,1).
    assert mats == [f, f, w, w, r, r, f, f]


def test_road_cells_cover_every_touched_cell() -> None:
    mask = gs.road_cells(road(width=4.0), ORIGIN, SPACING, CELLS, margin_m=0.0)
    # Centre line y = 55, half width 2 (+1 m sampling slack): only row 5 (50..60).
    assert mask[5].all()
    assert not mask[4].any() and not mask[6].any()
    wide = gs.road_cells(road(width=12.0), ORIGIN, SPACING, CELLS, margin_m=0.0)
    # Half width 6: 49..61 touches rows 4, 5 and 6.
    assert wide[4].all() and wide[5].all() and wide[6].all()
    assert not wide[3].any() and not wide[7].any()


def test_tunnels_and_footways_are_not_roads() -> None:
    g = road()
    e = g.edges[0]
    tunnel = RoadGraph(g.nodes, (RoadEdge(**{**e.__dict__, "tunnel": True}),))
    foot = RoadGraph(g.nodes, (RoadEdge(**{**e.__dict__, "mode": "pedestrian"}),))
    for graph in (tunnel, foot):
        assert not gs.road_cells(graph, ORIGIN, SPACING, CELLS).any()


def test_ground_layers_from_features_and_buildings() -> None:
    features = PropFeatures(
        points=(),
        rows=(),
        areas=(
            area("w/1", "park", square(0, 0, 30, 30)),
            area("w/2", "parking", square(70, 0, 100, 20)),
            area("w/3", "scrub", square(0, 70, 30, 100)),
        ),
    )
    layers = gs.ground_layers(
        NODES,
        ORIGIN,
        SPACING,
        features=features,
        graph=road(),
        building_rings=[(square(42, 82, 58, 98),)],
    )
    c = gs.classify_surfaces(flat(), SPACING, layers).classes
    assert c[1, 1] == Surface.PARK_GRASS
    assert c[0, 8] == Surface.PAVED
    assert c[8, 1] == Surface.SCRUB
    assert c[8, 4] == Surface.PAVED and c[8, 5] == Surface.PAVED  # building centres inside
    assert c[8, 7] == Surface.URBAN_GRASS  # near the building
    assert c[5, 3] == Surface.UNDER_ROAD
    assert c[2, 6] == Surface.FIELD


def test_road_face_surfaces() -> None:
    colours = np.array([[92, 92, 94, 255], [128, 108, 84, 255], [102, 86, 67, 255]], np.uint8)
    tris = np.array([[0, 1, 2], [1, 0, 2], [2, 0, 1]])
    assert gs.road_face_surfaces(colours, tris) == [
        gs.sa_id(Surface.ROAD),
        gs.sa_id(Surface.TRACK),
        gs.sa_id(Surface.TRACK),
    ]


def test_deterministic() -> None:
    rng = np.random.default_rng(7)
    h = rng.normal(0, 3, NODES)
    forest = rng.random(NODES)
    a = gs.classify_surfaces(h, SPACING, gs.GroundLayers(forest=forest)).classes
    b = gs.classify_surfaces(h.copy(), SPACING, gs.GroundLayers(forest=forest.copy())).classes
    assert np.array_equal(a, b)


def test_paved_yards_in_commercial_land() -> None:
    building = [(square(42, 82, 58, 98),)]
    features = PropFeatures(
        points=(), rows=(), areas=(area("w/9", "commercial", square(0, 60, 100, 100)),)
    )
    plain = gs.ground_layers(NODES, ORIGIN, SPACING, features=features, building_rings=building)
    yards = gs.ground_layers(
        NODES, ORIGIN, SPACING, features=features, building_rings=building, yards=True
    )
    a = gs.classify_surfaces(flat(), SPACING, plain).classes
    b = gs.classify_surfaces(flat(), SPACING, yards).classes
    assert a[8, 3] == Surface.URBAN_GRASS and b[8, 3] == Surface.PAVED  # beside the building
    assert b[8, 7] == Surface.URBAN_GRASS  # two cells away
    assert b[2, 2] == a[2, 2]  # outside the commercial land


def test_walk_lines_stop_grass_but_keep_the_look() -> None:
    """Drawn walks on the terrain join the road layer: no grass is scattered through
    them (spike 23)."""
    walk = (np.array([[5.0, 2.0], [5.0, 40.0]]), 1.0)
    with_walk = gs.ground_layers((5, 5), (0.0, 0.0), 12.5, walk_lines=[walk])
    plain = gs.ground_layers((5, 5), (0.0, 0.0), 12.5)
    assert with_walk.road is not None and with_walk.road[:, 0].all()
    assert not with_walk.road[:, 3].any()
    assert plain.road is None
    grid = gs.classify_surfaces(np.zeros((5, 5)), 12.5, with_walk)
    assert (grid.classes[:, 0] == int(Surface.UNDER_ROAD)).all()
    assert gs.sa_id(Surface.STAIRS) == 161
