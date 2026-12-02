"""Biomes and farmland (docs/spikes/57-biomes-and-farmland.md): the biome table, field
layout from mapped areas and from a synthetic land-cover layer, the ground classes, the
kit's field fences, hedges and trees, the turned fence picture, farm tracks and typing.
No game files and no network: the land-cover layer is synthetic."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pytest

from saearth.catalog.looks import load_look_table
from saearth.generate import farmland as gfarm
from saearth.generate import groundlook as gl
from saearth.generate import kit as gkit
from saearth.generate import kit_space as gspace
from saearth.generate import plantbudget
from saearth.generate import surfaces as gs
from saearth.generate._propfeatures import PropArea, PropFeatures
from saearth.generate.biome import BiomeError, load_biomes, parse_biomes, surface_overrides
from saearth.generate.kit import FenceRun
from saearth.generate.kit_fences import fence_structures
from saearth.generate.kit_style import load_kit_style
from saearth.generate.props import Placement
from saearth.generate.surfaces import FIELD_SLOTS, NO_FIELD, Surface
from test_props_rules import edge, graph, house

TABLE = load_biomes()
TEMPERATE = TABLE.named("temperate")
STYLE = load_kit_style("ne-us-small-town")
NAMES = [
    "DEFAULT",
    *[f"X{i}" for i in range(1, 9)],
    "GRASS_SHORT_LUSH",
    "GRASS_MEDIUM_LUSH",
    "GRASS_LONG_LUSH",
    "GRASS_SHORT_DRY",
]


def square(x0: float, y0: float, s: float) -> np.ndarray:
    return np.array([(x0, y0), (x0 + s, y0), (x0 + s, y0 + s), (x0, y0 + s)], dtype=np.float64)


def area(aid: str, ring: np.ndarray, landuse: str, kind: str = "farmland") -> PropArea:
    return PropArea(aid, kind, (ring,), (("landuse", landuse),))


# --------------------------------------------------------------------------------------
# Biome table
# --------------------------------------------------------------------------------------


def test_biome_by_climate() -> None:
    assert TABLE.for_climate("Cfa").name == "temperate"
    assert TABLE.for_climate("Dfb").name == "temperate"
    assert TABLE.for_climate(None).name == "temperate"
    for k in ("BWh", "BWk", "BSh", "BSk"):
        assert TABLE.for_climate(k).name == "arid"
    arid = TABLE.named("arid")
    assert not arid.tested
    # Mapped (irrigated) fields only: no fields from the land cover, no fences.
    assert arid.farmland and not arid.rules.land_cover and not arid.bounds


def test_temperate_keeps_the_stock_ground() -> None:
    table = TEMPERATE.ground_look_table(fields=False)
    assert table == dict(gl.GROUND_LOOK)
    full = TEMPERATE.ground_look_table()
    assert {k: v for k, v in full.items() if k not in FIELD_SLOTS} == dict(gl.GROUND_LOOK)
    assert Surface.FIELD not in TEMPERATE.surface_names()


def test_arid_changes_open_ground_and_lawn() -> None:
    arid = TABLE.named("arid")
    table = arid.ground_look_table()
    assert table[Surface.FIELD] == "desert_scrub"
    assert table[Surface.URBAN_GRASS] == "desert_dirt"
    assert table[Surface.ROCK] == "desert_rock"
    assert arid.surface_names()[Surface.FIELD] == "P_SAND"
    assert not arid.woods_scrub
    # Land-cover classes have slots of their own.
    assert {c for c, _ in arid.cover_codes("shrub")} <= {int(x) for x in FIELD_SLOTS}
    assert len(arid.cover_codes("bare")) == 2


def test_boreal_for_the_subarctic_climates() -> None:
    for k in ("Dfc", "Dfd", "Dwc", "Dwd", "Dsc", "Dsd"):
        assert TABLE.for_climate(k).name == "boreal"
    boreal = TABLE.named("boreal")
    assert not boreal.tested and not boreal.farmland
    table = boreal.ground_look_table()
    assert table[Surface.FIELD] == "boreal_grass"
    assert table[Surface.ROCK] == "boreal_rock"
    # Lawns and mapped scrub keep the stock looks.
    assert table[Surface.URBAN_GRASS] == gl.GROUND_LOOK[Surface.URBAN_GRASS]
    assert table[Surface.SCRUB] == gl.GROUND_LOOK[Surface.SCRUB]
    assert boreal.woods_mix == "needleleaved"
    looks = load_look_table()
    for choices in boreal.cover.values():
        for c in choices:
            assert c.look in looks
    slots = boreal.slots()
    assert len(slots) == len(set(slots)) <= len(FIELD_SLOTS)


def test_slots_are_distinct_pairs() -> None:
    slots = TEMPERATE.slots()
    assert len(slots) == len(set(slots)) <= len(FIELD_SLOTS)
    for use, choices in TEMPERATE.fields.items():
        for i in range(len(choices)):
            assert TEMPERATE.slot_code(use, i) in [int(s) for s in FIELD_SLOTS]


def test_surface_overrides_resolve_names() -> None:
    names = [*NAMES, *(f"Y{i}" for i in range(13, 40)), "CORNFIELD"]
    names[26] = "DIRT"
    over, problems = surface_overrides(TEMPERATE, names)
    got = dict(over)
    assert got[int(TEMPERATE.slot_code("crop", 0))] == 40
    assert got[int(TEMPERATE.slot_code("crop", 1))] == 26
    assert got[int(TEMPERATE.slot_code("pasture", 0))] == 11
    assert not problems
    _, problems = surface_overrides(TEMPERATE, NAMES)
    assert problems  # CORNFIELD and DIRT are not in the short list


@pytest.mark.parametrize(
    "text",
    [
        "ground temperate open look=a surface=B",  # biome not declared
        "biome a climates=default\nbiome b climates=default",  # two defaults
        "biome a climates=default\nfield a crop looks=x",  # no surface
        "biome a climates=default\nfield a crop looks=x:S\nbound a crop fence=0.8 hedge=0.5",
        "biome a climates=default\nbound a crop fence=1",  # bound with no field
        "biome a climates=default\nwhat a",
    ],
)
def test_bad_tables_are_errors(text: str) -> None:
    with pytest.raises(BiomeError):
        parse_biomes(text)


# --------------------------------------------------------------------------------------
# Fields
# --------------------------------------------------------------------------------------


def test_mapped_fields_by_landuse_and_stable_looks() -> None:
    feats = PropFeatures(
        (),
        (),
        (
            area("osm:way/1", square(0, 0, 100), "farmland"),
            area("osm:way/2", square(200, 0, 100), "meadow", "grass"),
            area("osm:way/3", square(400, 0, 100), "orchard"),
            area("osm:way/4", square(600, 0, 100), "residential", "residential"),
        ),
    )
    fields = gfarm.mapped_fields(feats, TEMPERATE)
    assert [(f.id, f.use) for f in fields] == [
        ("osm:way/1", "crop"),
        ("osm:way/2", "meadow"),
        ("osm:way/3", "orchard"),
    ]
    again = gfarm.mapped_fields(feats, TEMPERATE)
    assert [f.code for f in fields] == [f.code for f in again]


def test_neighbouring_fields_differ() -> None:
    ids = [f"worldcover:cropland/{i}_0" for i in range(60)]
    looks = {gfarm._choose(TEMPERATE, "crop", i) for i in ids}
    assert len(looks) == len(TEMPERATE.fields["crop"])


@dataclass
class FakeLayer:
    classes: np.ndarray
    mapped: np.ndarray
    origin: tuple[float, float] = (-300.0, -300.0)
    spacing_m: float = 10.0


def synthetic_layer() -> FakeLayer:
    """60 x 60 cells of 10 m: cropland in the west half, grassland in the east, a road
    running north-south through the cropland at x = -150."""
    c = np.full((60, 60), 4, dtype=np.uint8)  # CROPLAND
    c[:, 30:] = 3  # GRASSLAND
    return FakeLayer(c, np.zeros_like(c, dtype=bool))


def test_land_cover_fields_split_by_a_road_and_simplified() -> None:
    pytest.importorskip("saearth.generate.landcover")
    layer = synthetic_layer()
    g = graph(edge("r", "a", "b", [(-150, -310), (-150, 310)], width=6.0))
    layout = gfarm.layout_fields(TEMPERATE, None, layer, graph=g)
    crop = [f for f in layout.fields if f.use == "crop"]
    pasture = [f for f in layout.fields if f.use == "pasture"]
    assert len(crop) == 2  # the road splits the cropland
    assert len(pasture) == 1
    for f in layout.fields:
        assert f.source == "land cover"
        assert f.id.startswith("worldcover:")
        assert all(len(r) <= 12 for r in f.rings)  # a square, not a staircase
    # Same input, same layout.
    again = gfarm.layout_fields(TEMPERATE, None, layer, graph=g)
    assert [f.id for f in again.fields] == [f.id for f in layout.fields]


def test_mapped_cells_and_built_up_grass_are_left_alone() -> None:
    pytest.importorskip("saearth.generate.landcover")
    layer = synthetic_layer()
    layer.mapped[:, :30] = True  # OSM maps the west half
    layer.classes[20:25, 40:45] = 5  # a built-up spot in the grass
    layout = gfarm.layout_fields(TEMPERATE, None, layer)
    assert {f.use for f in layout.fields} <= {"pasture"}
    # The grass now lies mostly near built-up ground? Only 5 x 5 cells: still pasture.
    layer.classes[::6, 30:] = 5  # rows of houses all through the grass
    layout = gfarm.layout_fields(TEMPERATE, None, layer)
    assert not layout.fields


def test_large_cropland_is_cut_into_strips() -> None:
    pytest.importorskip("saearth.generate.landcover")
    c = np.full((60, 60), 4, dtype=np.uint8)
    layer = FakeLayer(c, np.zeros_like(c, dtype=bool))
    layout = gfarm.layout_fields(TEMPERATE, None, layer)
    total = sum(f.area_m2 for f in layout.fields)
    assert len(layout.fields) == 3  # 36 ha at most 16 ha a field
    assert total == pytest.approx(360000, rel=0.02)
    assert all(f.area_m2 <= TEMPERATE.rules.max_m2 * 1.05 for f in layout.fields)


def test_cover_adapter_refuses_other_objects() -> None:
    assert gfarm.cover_adapter(object()) is None


def test_simplify_ring_drops_staircase_steps() -> None:
    xs = np.arange(0, 101, 10.0)
    stairs = [(x, x + d) for x in xs for d in (0, 10)]
    ring = np.array([*stairs, (100, 0)], dtype=np.float64)
    out = gfarm.simplify_ring(ring, 8.0)
    assert len(out) < len(ring) / 3


# --------------------------------------------------------------------------------------
# Ground
# --------------------------------------------------------------------------------------


def test_fields_change_only_their_cells() -> None:
    n = 41
    heights = np.zeros((n, n))
    spacing = 12.5
    origin = (-250.0, -250.0)
    feats = PropFeatures(
        (),
        (),
        (
            area("osm:way/9", square(-100, -100, 150), "farmland"),
            PropArea("osm:way/8", "residential", (square(100, 100, 100),), ()),
        ),
    )
    layout = gfarm.FarmLayout(TEMPERATE, tuple(gfarm.mapped_fields(feats, TEMPERATE)))
    cells = layout.field_cells(origin, spacing, (n - 1, n - 1))
    b = house("barn", 0.0, 0.0, 20, 20, "farm")
    rings = [(b.outer,)]
    off = gs.classify_surfaces(
        heights,
        spacing,
        gs.ground_layers((n, n), origin, spacing, features=feats, building_rings=rings),
    )
    on = gs.classify_surfaces(
        heights,
        spacing,
        gs.ground_layers(
            (n, n), origin, spacing, features=feats, building_rings=rings, fields=cells
        ),
    )
    changed = off.classes != on.classes
    assert changed.any()
    assert np.isin(on.classes[changed], [int(s) for s in FIELD_SLOTS]).all()
    assert (cells[changed] != NO_FIELD).all()
    # The barn keeps its yard: its own cells and those beside them are not field.
    r, c = int((0 - origin[1]) / spacing), int((0 - origin[0]) / spacing)
    slots = [int(s) for s in FIELD_SLOTS]
    for dr, dc in ((0, 0), (-1, 0), (1, 0), (0, -1), (0, 1)):
        assert on.classes[r + dr, c + dc] not in slots


def test_overrides_set_sa_ids_only_of_their_classes() -> None:
    classes = np.array([[0, 16], [17, 5]], dtype=np.uint8)
    plain = gs.SurfaceGrid(classes)
    over = gs.SurfaceGrid(classes, overrides=((16, 40), (17, 26)))
    assert plain.sa_ids()[0, 0] == over.sa_ids()[0, 0]
    assert plain.sa_ids()[1, 1] == over.sa_ids()[1, 1]
    assert over.sa_ids()[0, 1] == 40 and over.sa_ids()[1, 0] == 26


def test_new_scatter_surfaces_are_budgeted() -> None:
    for sa in (40, 11, 12, 76):
        assert plantbudget.scatters(np.array([sa]))[0]
        assert not plantbudget.scatters(plantbudget.twin_of(np.array([sa])))[0]


def test_look_indices_with_a_biome_table() -> None:
    table = TEMPERATE.ground_look_table()
    names = sorted(set(table.values()))
    looks = gl.LookSet.build({n: (100.0, 100.0, 100.0) for n in names}, {n: 8.0 for n in names})
    app = gl.appearance_classes(np.array([[16, 0]], dtype=np.uint8), None, table)
    idx = gl.look_indices(app, looks, table)
    assert looks.names[int(idx[0, 0])] == table[Surface.FIELD_1]
    # Without the biome table a field slot falls back to the open ground.
    app2 = gl.appearance_classes(np.array([[16, 0]], dtype=np.uint8))
    assert app2[0, 0] == int(Surface.FIELD)


# --------------------------------------------------------------------------------------
# Boundaries
# --------------------------------------------------------------------------------------


def pasture(fid: str, ring: np.ndarray) -> gfarm.Field:
    return gfarm._field(TEMPERATE, fid, "pasture", (ring,), "osm")


def test_sides_point_inward() -> None:
    f = pasture("p", square(0, 0, 100))
    layout = gfarm.FarmLayout(TEMPERATE, (f,))
    sides = gfarm.field_sides(layout)
    assert len(sides) == 4 and all(s.kind == "fence" for s in sides)
    for s in sides:
        mid = (s.points[0] + s.points[1]) / 2 + s.inward[0] * 2
        assert 0 < mid[0] < 100 and 0 < mid[1] < 100


FENCE_PIECE = gkit.KitModelInfo(
    role="fieldfence",
    name="DYN_F_R_WOOD_1b",
    model_id=1410,
    facing="along_x",
    box=(-2.32, -0.07, 2.35, 0.09),
    base_z=-0.77,
    height=1.55,
    dynamic=True,
    axis="x",
    length_m=4.67,
)


def field_scene(fields: list[gfarm.Field], features=None, buildings=()):  # type: ignore[no-untyped-def]
    g = graph(edge("track", "a", "b", [(50, -60), (50, 160)], highway="track", width=3.0))
    space = gspace.KitSpace.build(
        graph=g, buildings=list(buildings), water=None, extent=(-300.0, 300.0), keep_edges=()
    )
    layout = gfarm.FarmLayout(TEMPERATE, tuple(fields))
    edges = gfarm.field_edges(layout)
    plan = gkit.decide_kit(
        STYLE,
        {"fieldfence": (FENCE_PIECE,)},
        space,
        features=features,
        graph=g,
        buildings=list(buildings),
        fronts={},
        fields=edges,
    )
    return plan, g


def pieces_of(plan: gkit.KitPlan) -> list[Placement]:
    return [p for p in plan.placements if p.category == "fieldfence"]


def test_pasture_fence_leaves_a_gate_at_a_track() -> None:
    plan, _g = field_scene([pasture("p", square(0, 0, 100))])
    # No static field fence remains: only knock-over pieces (docs/spikes/63).
    assert not [r for r in plan.runs if r.id.startswith("kit/fields/") and r.kind == "panel"]
    pieces = pieces_of(plan)
    assert pieces and all(p.dynamic and p.model == "DYN_F_R_WOOD_1b" for p in pieces)
    clear = TEMPERATE.rules.clear_m
    for p in pieces:
        if abs(p.y) < 1 or abs(p.y - 100) < 1:  # pieces on the sides the track crosses
            assert abs(p.x - 50) >= 1.5 + clear + 4.67 / 2 - 1.01  # a gate at the track
    # About the free length of the outline (400 m less two gates) in 4.67 m pieces.
    assert 70 <= len(pieces) <= 86


def test_a_shared_side_is_built_once() -> None:
    plan, _g = field_scene(
        [pasture("a", square(-300, 200, 80)), pasture("b", square(-220, 200, 80))]
    )
    shared = [p for p in pieces_of(plan) if abs(p.x + 220) < 0.01]
    assert 14 <= len(shared) <= 17  # one row of pieces on the shared 80 m side, not two


def test_tree_lines_and_hedges_on_crop_fields() -> None:
    fields = [
        gfarm._field(
            TEMPERATE, f"c{i}", "crop", (square(-280 + 0 * i, -280 + 110 * i, 100),), "osm"
        )
        for i in range(5)
    ]
    plan, _g = field_scene(fields)
    runs = [r for r in plan.runs if r.id.startswith("kit/fields/")]
    assert all(r.kind == "hedge" for r in runs)
    assert plan.field_trees
    assert {t[1] for t in plan.field_trees} == {"hedgerow"}


def test_orchard_rows_inside_the_outline() -> None:
    f = gfarm._field(TEMPERATE, "o", "orchard", (square(0, 0, 60),), "osm")
    pts = gfarm.orchard_points(f, TEMPERATE)
    assert pts
    xy = np.array([(x, y) for _i, x, y in pts])
    inset = TEMPERATE.trees["orchard"].inset_m
    assert (xy >= inset - 1e-6).all() and (xy <= 60 - inset + 1e-6).all()


def test_turned_fence_picture() -> None:
    run = FenceRun("f", "f", "panel", "rails", np.array([[0.0, 0.0], [2.0, 0.0]]), 1.2, 0.0)
    flat = fence_structures([run], {"rails": "fence_rails"}, lambda x, y: np.zeros_like(x))
    turned = fence_structures(
        [run], {"rails": "fence_rails"}, lambda x, y: np.zeros_like(x), frozenset({"rails"})
    )
    a = next(iter(flat.tiles.values())).uvs
    b = next(iter(turned.tiles.values())).uvs
    assert np.allclose(a[:, ::-1], b)


def test_farm_tracks_only_through_fields() -> None:
    g = graph(
        edge("in", "a", "b", [(10, 10), (90, 90)], highway="service"),
        edge("out", "c", "d", [(200, 200), (290, 290)], highway="service"),
    )
    layout = gfarm.FarmLayout(TEMPERATE, (pasture("p", square(0, 0, 100)),))
    g2, n = gfarm.farm_tracks(g, layout)
    assert n == 1
    surf = {e.id: e.surface for e in g2.edges}
    assert surf == {"in": "unpaved", "out": None}
    assert g.edges[0].surface is None  # the original graph is untouched


def test_farmstead_boxes_beside_fields_only() -> None:
    layout = gfarm.FarmLayout(TEMPERATE, (pasture("p", square(0, 0, 100)),))
    near = house("near", 120.0, 50.0, 20, 20)
    far = house("far", 300.0, 50.0, 20, 20)
    inside = house("in", 50.0, 50.0, 20, 20)
    town = house("town", 110.0, 10.0, 10, 10)
    boxes = gfarm.farmstead_boxes([near, far, inside, town], layout, [(square(100, 0, 20),)])
    assert [b[0] for b in boxes] == ["farmstead:near"]


def test_no_biome_table_means_stock_ground(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # type: ignore[no-untyped-def]
    from saearth.build.glue import farmglue

    monkeypatch.setenv("SAEARTH_BIOMES_FILE", str(tmp_path / "missing.txt"))

    class Recipe:
        settings = None
        center = (40.0, -77.0)

    class Opts:
        biome = ""

    biome, note = farmglue.choose_biome(Recipe, Opts)  # type: ignore[no-untyped-call]
    assert not biome.farmland and not biome.ground
    assert biome.ground_look_table() == dict(gl.GROUND_LOOK)
    assert "no farmland" in note


def test_mapped_barriers_win_over_inferred_edges() -> None:
    hedge = gkit.KitLine(
        "osm:way/77", "hedge", np.array([[-300.0, 200.0], [-220.0, 200.0]]), (("barrier", "hedge"),)
    )
    feats = gkit.KitFeatures((), (hedge,), {})
    plan, _g = field_scene([pasture("a", square(-300, 200, 80))], feats)
    pieces = pieces_of(plan)
    assert pieces
    assert not [p for p in pieces if abs(p.y - 200.0) < 0.5]  # the mapped side is not doubled
    assert any(r.feature == "osm:way/77" for r in plan.runs)  # the mapped hedge is built


def test_field_pieces_nearest_roads_first_up_to_the_cap() -> None:
    style = load_kit_style("ne-us-small-town")
    from dataclasses import replace

    rules = {k: dict(v) for k, v in style.rules.items()}
    rules["budget"]["field_pieces"] = "20"
    capped = replace(style, rules=rules)
    g = graph(edge("track", "a", "b", [(50, -60), (50, 160)], highway="track", width=3.0))
    space = gspace.KitSpace.build(
        graph=g, buildings=[], water=None, extent=(-300.0, 300.0), keep_edges=()
    )
    layout = gfarm.FarmLayout(TEMPERATE, (pasture("p", square(0, 0, 100)),))
    plan = gkit.decide_kit(
        capped,
        {"fieldfence": (FENCE_PIECE,)},
        space,
        features=None,
        graph=g,
        buildings=[],
        fronts={},
        fields=gfarm.field_edges(layout),
    )
    pieces = pieces_of(plan)
    assert len(pieces) == 20
    # The kept ones are the chunks nearest the track at x = 50: none on the two sides
    # 50 m from it.
    assert not [p for p in pieces if abs(p.x) < 1 or abs(p.x - 100) < 1]
    assert plan.rejected.get("budget:field fence pieces", 0) > 0


def test_cover_looks_fill_unmapped_open_ground_only() -> None:
    from saearth.build.glue import farmglue

    arid = TABLE.named("arid")
    c = np.full((60, 60), 2, dtype=np.uint8)  # SHRUB
    c[:, :20] = 6  # BARE
    c[:, 40:] = 1  # WOODED
    mapped = np.zeros_like(c, dtype=bool)
    mapped[:10, :] = True

    class Layer(FakeLayer):
        def cell_of(self, x, y):  # type: ignore[no-untyped-def]
            col = np.floor((np.asarray(x) - self.origin[0]) / self.spacing_m).astype(np.int64)
            row = np.floor((np.asarray(y) - self.origin[1]) / self.spacing_m).astype(np.int64)
            ok = (row >= 0) & (row < 60) & (col >= 0) & (col < 60)
            return np.clip(row, 0, 59), np.clip(col, 0, 59), ok

        def unmapped(self, *classes):  # type: ignore[no-untyped-def]
            return np.isin(self.classes, [int(k) for k in classes]) & ~self.mapped

    layer = Layer(c, mapped)
    layout = gfarm.FarmLayout(arid, ())
    farmglue.ORIGIN = (-300.0, -300.0)  # the synthetic grid's corner
    try:
        cells = farmglue.cells(layout, (49, 49), 12.5, layer)  # type: ignore[no-untyped-call]
    finally:
        farmglue.ORIGIN = (-3000.0, -3000.0)
    bare = {k for k, _ in arid.cover_codes("bare")}
    shrub = {k for k, _ in arid.cover_codes("shrub")}
    assert set(np.unique(cells[20:, :12]).tolist()) <= bare  # x < -150: bare
    assert set(np.unique(cells[20:, 20:30]).tolist()) <= shrub
    assert (cells[20:, 40:] == NO_FIELD).all()  # woods: the forest's
    assert (cells[:7, :] == NO_FIELD).all()  # mapped: OSM says what is there
