"""The cemetery fill (docs/spikes/103-cemeteries.md): the table, the long axis, the rows
inside a synthetic cemetery, the keep-outs, the caps, the plots on level ground, the
stable ids and their removal, and the placement file the pool guard thins first."""

from __future__ import annotations

import itertools
import math
import os
import random
from pathlib import Path

import numpy as np
import pytest

from saearth.build import poolguard
from saearth.build.glue import kitglue
from saearth.generate import cemetery as gcem
from saearth.generate import kit as gkit
from saearth.generate import kit_space as gspace
from saearth.generate._propfeatures import PropArea, distance_to_rings, points_inside
from saearth.generate.kit_style import KitStyle, KitStyleError, load_kit_style, parse_kit_lines
from saearth.model.buildings import Building
from saearth.model.roadgraph import RoadGraph
from test_kit import model
from test_poolguard import ipl
from test_props_rules import edge, graph, house, square

EXTENT = (-400.0, 400.0)
STONE = model("gravestone", "stone_a", (-0.25, -0.9, 0.25, 0.9), 1.2, facing="along_y")
PLOT = model(
    "graveplot",
    "plot_a",
    (-5.5, -10.7, 5.5, 10.7),
    1.5,
    facing="along_y",
    sink_m=0.25,
    distance=150.0,
)
AREA = PropArea("osm:way/1", "cemetery", (square(-100.0, -40.0, 100.0, 40.0),), ())


def style(extra: str = "") -> KitStyle:
    base = load_kit_style()
    return parse_kit_lines(extra, "test", base) if extra else base


def space(
    roads: RoadGraph | None = None,
    buildings: tuple[Building, ...] = (),
    objects: tuple[tuple[float, float, float], ...] = (),
) -> gspace.KitSpace:
    return gspace.KitSpace.build(
        graph=roads, buildings=buildings, water=None, extent=EXTENT, objects=objects
    )


def fill(
    areas: tuple[PropArea, ...] = (AREA,),
    extra: str = "",
    sp: gspace.KitSpace | None = None,
    models: dict[str, tuple[gkit.KitModelInfo, ...]] | None = None,
    **kw: object,
) -> gcem.CemeteryPlan:
    return gcem.plan_cemeteries(
        areas,
        style(extra),
        {"gravestone": (STONE,)} if models is None else models,
        sp if sp is not None else space(),
        **kw,  # type: ignore[arg-type]
    )


# --------------------------------------------------------------------------------------
# The table
# --------------------------------------------------------------------------------------


def test_the_cemetery_table_is_read_with_the_kit_file() -> None:
    st = load_kit_style("ne-us-small-town")
    assert st.roles("gravestone") and st.roles("graveplot")
    assert 2.5 <= st.num("cemetery", "row") <= 3.5
    assert 1.2 <= st.num("cemetery", "stone") <= 2.0
    assert st.num("budget", "graves") > 0
    plot = st.roles("graveplot")[0]
    assert plot.sink_m > 0 and plot.distance_m > 0
    assert all(m.weight > 0 for m in st.roles("gravestone"))


def test_bad_cemetery_lines_are_errors() -> None:
    with pytest.raises(KitStyleError):
        parse_kit_lines("kit cemetery nonsense=1")
    with pytest.raises(KitStyleError):
        parse_kit_lines("kit model gravestone s id=1 weight=-1")


def test_the_table_names_models_of_the_install() -> None:
    """Every gravestone model of the table is defined by the user's install under the id
    the table gives (game files: skipped unless SAEARTH_SA_INSTALL is set)."""
    install = os.environ.get("SAEARTH_SA_INSTALL")
    if not install:
        pytest.skip("SAEARTH_SA_INSTALL is not set")
    defined: dict[str, int] = {}
    for path in sorted((Path(install) / "data" / "maps").rglob("*")):
        if path.suffix.lower() != ".ide":
            continue
        for line in path.read_text(encoding="latin-1").splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 4 and parts[0].isdigit():
                defined[parts[1].lower()] = int(parts[0])
    st = load_kit_style()
    for m in (*st.roles("gravestone"), *st.roles("graveplot")):
        assert defined.get(m.name.lower()) == m.model_id, m.name


# --------------------------------------------------------------------------------------
# Geometry
# --------------------------------------------------------------------------------------


def test_long_axis_of_a_turned_rectangle() -> None:
    a = math.radians(30.0)
    c, s = math.cos(a), math.sin(a)
    ring = np.array([(u * c - v * s + 7, u * s + v * c - 3) for u, v in square(-50, -10, 50, 10)])
    tx, ty, cx, cy, length, width = gcem.long_axis([ring])
    assert (tx, ty) == pytest.approx((c, s), abs=1e-4)
    assert (cx, cy) == pytest.approx((7.0, -3.0), abs=1e-2)
    assert (length, width) == pytest.approx((100.0, 20.0), abs=1e-2)
    # The same line whichever way the ring runs or starts.
    again = gcem.long_axis([np.roll(ring[::-1], 2, axis=0)])
    assert again[:2] == pytest.approx((tx, ty), abs=1e-4)


def test_quotas_share_the_cap_by_area() -> None:
    assert gcem.quotas([10000.0, 30000.0], 400, 600, 40) == [100, 300]
    assert gcem.quotas([100.0, 99900.0], 400, 250, 40) == [40, 250]
    many = gcem.quotas([1000.0] * 50, 400, 600, 40)
    assert sum(many) <= 400 and set(many) == {8}
    assert gcem.quotas([], 400, 600, 40) == []


# --------------------------------------------------------------------------------------
# The fill
# --------------------------------------------------------------------------------------


def test_rows_of_stones_inside_the_area() -> None:
    plan = fill()
    stones = [p for p, _ in plan.placements]
    assert len(stones) > 100
    xy = np.array([(p.x, p.y) for p in stones])
    rings = list(AREA.rings)
    assert bool(points_inside(rings, xy[:, 0], xy[:, 1]).all())
    edge_m = style().num("cemetery", "edge")
    assert float(distance_to_rings(rings, xy[:, 0], xy[:, 1]).min()) >= edge_m - 1e-6
    # Rows run along the long axis (x here): few distinct y, a fixed distance apart.
    ys = sorted({p.y for p in stones})
    assert len(ys) < len(stones) / 5
    row = style().num("cemetery", "row")
    aisle = style().num("cemetery", "aisle")
    steps = {round(b - a, 3) for a, b in itertools.pairwise(ys)}
    assert steps <= {round(row, 3), round(row + aisle, 3)}
    # Stones of a row keep their distance, and the row is slightly uneven.
    by_row: dict[float, list[float]] = {}
    for p in stones:
        by_row.setdefault(p.y, []).append(p.x)
    gaps = [
        b - a for xs in by_row.values() for a, b in zip(sorted(xs), sorted(xs)[1:], strict=False)
    ]
    assert min(gaps) >= 1.8 - 2 * style().num("cemetery", "jitter") + 0.3 - 1e-6
    assert len({round(g, 2) for g in gaps}) > 10
    # The stone's width (model y) runs along the row, a few degrees either way.
    turn = style().num("cemetery", "turn")
    for p in stones:
        off = (p.heading - 270.0 + 180.0) % 360.0 - 180.0
        assert abs(off) <= turn + 1e-6
    assert {p.category for p in stones} == {"gravestone"}
    assert {p.rule for p in stones} == {"cemetery"}
    assert all(p.id.startswith("kit/cemetery/osm:way/1/") for p in stones)
    assert len({p.id for p in stones}) == len(stones)


def test_stones_keep_off_a_road_a_building_and_a_tree() -> None:
    roads = graph(edge("r", "a", "b", [(0.0, -80.0), (0.0, 80.0)], "service", 4.0))
    chapel = house("chapel", -50.0, 0.0, 12.0, 12.0)
    trees = ((60.0, 10.0, 3.0),)
    sp = space(roads, (chapel,), trees)
    plan = fill(sp=sp, extra="kit budget graves=5000\nkit cemetery max=5000")
    stones = [p for p, _ in plan.placements]
    assert stones
    for p in stones:
        assert abs(p.x) > 2.0 + 0.25  # the carriageway's half width and the stone's
        assert not (abs(p.x + 50.0) < 6.0 and abs(p.y) < 6.0)
        assert math.hypot(p.x - 60.0, p.y - 10.0) > 3.0
    refused = plan.fills[0].refused
    assert refused.get("carriageway", 0) > 0
    assert refused.get("building", 0) > 0 and refused.get("object", 0) > 0
    # Both sides of the road are filled.
    assert any(p.x < -3 for p in stones) and any(p.x > 3 for p in stones)
    objs = [
        (p.id, p.category, gspace.footprint_points(p.x, p.y, p.heading, box), True)
        for p, box in plan.placements
    ]
    assert gspace.measure(objs, sp, (chapel,)) == {}


def test_the_fill_is_deterministic_whatever_the_input_order() -> None:
    other = PropArea("osm:way/2", "cemetery", (square(150.0, -30.0, 210.0, 60.0),), ())
    first = fill((AREA, other))
    areas = [other, AREA]
    random.Random(4).shuffle(areas)
    again = fill(tuple(areas))
    assert first.placements == again.placements
    assert [f.area for f in first.fills] == ["osm:way/1", "osm:way/2"]


def test_caps_per_area_and_per_map() -> None:
    other = PropArea("osm:way/2", "cemetery", (square(150.0, -80.0, 350.0, 80.0),), ())
    plan = fill((AREA, other), extra="kit budget graves=90\nkit cemetery max=50 min=10")
    by_area = {f.area: f.stones for f in plan.fills}
    assert by_area == {"osm:way/1": 30, "osm:way/2": 50}
    assert len(plan.placements) == 80
    # The first of an area is worth 1, the last the least: the writer's order.
    values = [p.value for p, _ in plan.placements if p.source == "osm:way/1"]
    assert max(values) == 1.0 and min(values) > 0 and len(set(values)) == len(values)
    none = fill(extra="kit budget graves=0")
    assert none.placements == ()


def test_steep_ground_takes_no_stone() -> None:
    def ground(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.where(np.asarray(x) > 0, np.asarray(x) * 0.5, 0.0)

    plan = fill(ground=ground, extra="kit budget graves=5000\nkit cemetery max=5000")
    assert plan.placements
    assert all(p.x < 1.0 for p, _ in plan.placements)
    assert plan.fills[0].refused.get("steep", 0) > 0


def test_level_ground_takes_plots_and_slopes_single_stones() -> None:
    def ground(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.where(np.asarray(x) > 0, np.asarray(x) * 0.1, 0.0)

    sp = space()
    plan = fill(sp=sp, models={"gravestone": (STONE,), "graveplot": (PLOT,)}, ground=ground)
    plots = [p for p, _ in plan.placements if p.category == "graveplot"]
    stones = [p for p, _ in plan.placements if p.category == "gravestone"]
    assert plots and stones
    assert all(p.x + 10.7 <= 0.5 for p in plots)  # only on the level half
    assert all(p.id.startswith("kit/cemetery/osm:way/1/p") for p in plots)
    assert all(p.sink_m == 0.25 for p in plots)
    assert {round(p.heading) for p in plots} <= {90, 270}  # rows along the long axis
    assert plan.distances == {"plot_a": 150.0}
    assert plan.fills[0].refused.get("plot ground not level", 0) > 0
    # No stone stands inside a plot.
    for s in stones:
        for p in plots:
            assert not (abs(s.x - p.x) < 10.7 and abs(s.y - p.y) < 5.5)


def test_a_deleted_stone_goes_and_nothing_else_moves() -> None:
    extra = "kit budget graves=60\nkit cemetery max=60"
    before = fill(extra=extra)
    ids = [p.id for p, _ in before.placements]
    gone = ids[7]
    after = fill(extra=extra, deleted=frozenset({gone}))
    assert [p for p, _ in after.placements] == [p for p, _ in before.placements if p.id != gone]
    assert after.fills[0].deleted == 1
    empty = fill(extra=extra, deleted=frozenset({"osm:way/1"}))
    assert empty.placements == ()


# --------------------------------------------------------------------------------------
# In the kit and the placement files
# --------------------------------------------------------------------------------------


def test_the_kit_places_the_cemetery_and_its_edit_removes_a_stone() -> None:
    models = {"gravestone": (STONE,), "graveplot": (PLOT,)}

    def run(deleted: frozenset[str] = frozenset()) -> gkit.KitPlan:
        return gkit.decide_kit(
            style("kit budget per_km2=0 per_tile=0"),
            models,
            space(),
            features=None,
            graph=None,
            buildings=(),
            fronts={},
            cemeteries=(AREA,),
            deleted=deleted,
        )

    plan = run()
    graves = [p for p in plan.placements if p.category in gkit.GRAVE_ROLES]
    # The kit's own caps (per km2, per tile) do not apply: the rule has its cap.
    assert graves and len(graves) == len(plan.placements)
    assert plan.caps["graves"] == style().num("budget", "graves")
    assert any(n.startswith("cemeteries: 1 areas") for n in plan.notes)
    assert plan.distances == {"plot_a": 150.0}
    less = run(frozenset({graves[0].id}))
    assert [p.id for p in less.placements] == [p.id for p in graves[1:]]
    off = gkit.decide_kit(
        style(),
        models,
        space(),
        features=None,
        graph=None,
        buildings=(),
        fronts={},
        cemeteries=(AREA,),
        rules=frozenset({"mapped"}),
    )
    assert off.placements == ()


def test_gravestones_get_their_own_files_first_stones_first(tmp_path: Path) -> None:
    plan = gkit.decide_kit(
        style("kit budget graves=40\nkit cemetery max=40"),
        {"gravestone": (STONE,)},
        space(),
        features=None,
        graph=None,
        buildings=(),
        fronts={},
        cemeteries=(AREA,),
    )
    heights = np.zeros((481, 481))
    names = kitglue.write(plan, heights, tmp_path)
    assert names == ["graves00.ipl"]
    rows = poolguard.read_placements(tmp_path)
    by_value = sorted(plan.placements, key=lambda p: (-p.value, p.id))
    assert [(round(r.x, 2), round(r.y, 2)) for r in rows] == [
        (round(p.x, 2), round(p.y, 2)) for p in by_value
    ]


def test_the_pool_guard_takes_gravestones_first_from_the_end(tmp_path: Path) -> None:
    maps = tmp_path / "maps"
    maps.mkdir()
    ipl(maps / "terrain00.ipl", [("sae_t000", i, 0.0) for i in range(50)])
    ipl(maps / "kit00.ipl", [("CJ_Dumpster", i, 1.0) for i in range(10)])
    ipl(maps / "fieldfence00.ipl", [("fence_a", float(i), 2.0) for i in range(10)])
    ipl(maps / "graves00.ipl", [("stone_a", float(i), 3.0) for i in range(10)])
    places = poolguard.read_placements(maps)
    b = 80 + poolguard.BUILDING_OUTSIDE_MAP
    drop, rep = poolguard.plan_thinning(places, frozenset(), building_budget=b - 4)
    assert rep.removed == {"gravestones": 4}
    assert sorted(p.x for p in places if (p.file, p.line) in drop) == [6.0, 7.0, 8.0, 9.0]
    _drop, rep2 = poolguard.plan_thinning(places, frozenset(), building_budget=b - 13)
    assert rep2.removed == {"gravestones": 10, "field fences": 3}
