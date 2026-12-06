"""The zones stage on small synthetic data: coverage, names, kinds, limits, determinism."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.fetch.places import RawPlaceNode, RawPlaceRelation, RawPlaces, RawPlaceWay
from saearth.fetch.water import RawMember
from saearth.generate.zones import (
    MAX_NAME_LEN,
    MAX_ZONES,
    POP_TYPES,
    LandArea,
    PlaceArea,
    PlaceFeatures,
    PlacePoint,
    WaterArea,
    WaterName,
    ZonePlan,
    build_place_features,
    build_zones,
    choose_min_named_cells,
    display_name,
    fit_name,
    sanitize_name,
    street_names,
)
from saearth.model.coords import LocalFrame
from saearth.scm.minimal import build_minimal_scm
from saearth.writers.gxt import format_fxt, parse_fxt
from saearth.writers.zon import format_zon, info_lines, parse_zon


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def area(
    fid: str, layer: str, category: str, kind: str | None, name: str, ring: np.ndarray
) -> PlaceArea:
    return PlaceArea(fid, layer, category, kind, name, fit_name([name]) or "", (ring,))


def river() -> WaterArea:
    # A 200 m wide river along y = -1000..-800 across the core, on a 2 m lattice.
    m = 2.0
    mask = np.zeros((100, 3000), dtype=bool)
    mask[:, :] = True
    return WaterArea("water:osm:way/9", None, -3000.0, m, (2000) // 2, 0, mask)


def features() -> PlaceFeatures:
    return PlaceFeatures(
        points=(
            PlacePoint("osm:node/1", "city", "Lock Haven", "Lock Haven", 0.0, 0.0),
            PlacePoint("osm:node/2", "hamlet", "Draketown", "Draketown", 2200.0, 2200.0),
        ),
        areas=(
            area(
                "osm:relation/10",
                "township",
                "township",
                None,
                "Woodward Township",
                square(-3500, -3500, 3500, 3500),
            ),
            area(
                "osm:relation/11",
                "incorporated",
                "city",
                None,
                "Lock Haven",
                square(-1500, -700, 1500, 1500),
            ),
            area("osm:way/12", "named", "park", "park", "Hanna Park", square(500, 500, 800, 800)),
            area(
                "osm:way/13",
                "named",
                "golf_course",
                "park",
                "Clinton County Country Club",
                square(-2900, 2000, -2000, 2900),
            ),
            area("osm:way/14", "named", "park", "park", "Tiny Park", square(0, 1000, 60, 1060)),
        ),
        waters=(
            WaterName(
                "osm:way/9",
                "West Branch Susquehanna River",
                "W. Susquehanna River",
                np.array([(-3000.0, -900.0), (3000.0, -900.0)]),
            ),
        ),
    )


LAND = (
    LandArea("osm:way/30", "commercial", (square(-300, -300, 300, 200),)),
    LandArea("osm:way/31", "industrial", (square(1000, -600, 1400, -300),)),
)


@pytest.fixture(scope="module")
def plan() -> ZonePlan:
    return build_zones(features(), LAND, (river(),))


@pytest.fixture(scope="module")
def tiled() -> ZonePlan:
    return build_zones(features(), LAND, (river(),), nested=False)


def covering(plan: ZonePlan, x: float, y: float) -> list[str]:
    return [z.label for z in plan.zones if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2]


def winner(plan: ZonePlan, x: float, y: float) -> str:
    """The game's pick: the smallest width plus height, the earlier of two the same."""
    best = None
    for z in plan.zones:
        if z.x1 <= x <= z.x2 and z.y1 <= y <= z.y2:
            size = (z.x2 - z.x1) + (z.y2 - z.y1)
            if best is None or size < best[0]:
                best = (size, z.label)
    assert best is not None, (x, y)
    return best[1]


def test_tiled_boxes_cover_the_core_without_gaps_or_overlaps(tiled: ZonePlan) -> None:
    total = sum((z.x2 - z.x1) * (z.y2 - z.y1) for z in tiled.zones)
    assert total == 6000 * 6000
    rng = np.random.default_rng(7)
    for x, y in rng.uniform(-2999, 2999, size=(400, 2)):
        if float(x) % 50 and float(y) % 50:  # off the shared edges
            assert len(covering(tiled, float(x), float(y))) == 1
    for z in tiled.zones:
        # Strictly smaller than the game's own whole-map zone, or it would never win.
        assert (z.x2 - z.x1) + (z.y2 - z.y1) < 12000


def test_nested_boxes_show_the_same_places_with_fewer_boxes(
    plan: ZonePlan, tiled: ZonePlan
) -> None:
    assert len(plan.zones) < len(tiled.zones)
    by_label = {z.label: z for z in plan.zones}
    by_label_tiled = {z.label: z for z in tiled.zones}
    rng = np.random.default_rng(11)
    for x, y in rng.uniform(-2999, 2999, size=(600, 2)):
        if float(x) % 50 and float(y) % 50:
            a = by_label[winner(plan, float(x), float(y))]
            (lab,) = covering(tiled, float(x), float(y))
            b = by_label_tiled[lab]
            assert (a.name, a.kind, a.pop_type) == (b.name, b.kind, b.pop_type), (x, y)
    for z in plan.zones:
        assert (z.x2 - z.x1) + (z.y2 - z.y1) < 12000
    sizes = [(z.x2 - z.x1) + (z.y2 - z.y1) for z in plan.zones]
    assert sizes == sorted(sizes)  # smallest first: the earlier wins a tie in game


def name_at(plan: ZonePlan, x: float, y: float) -> tuple[str, str, int]:
    label = winner(plan, x, y)
    z = next(z for z in plan.zones if z.label == label)
    return z.name, z.kind, z.pop_type


def test_names_kinds_and_population(plan: ZonePlan) -> None:
    assert plan.map_name == "Lock Haven"
    assert name_at(plan, 10, 10) == ("Downtown Lock Haven", "downtown", POP_TYPES["SHOPPING"])
    assert name_at(plan, -1200, 1200) == (
        "Lock Haven",
        "residential",
        POP_TYPES["RESIDENTIAL_AVERAGE"],
    )
    assert name_at(plan, 640, 640) == ("Hanna Park", "park", POP_TYPES["PARK"])
    assert name_at(plan, 1210, -410)[1:] == ("industrial", POP_TYPES["INDUSTRY"])
    assert name_at(plan, -2500, 2500) == ("Clinton Country Club", "park", POP_TYPES["GOLF_CLUB"])
    assert name_at(plan, 2210, 2190) == ("Draketown", "countryside", POP_TYPES["COUNTRYSIDE"])
    assert name_at(plan, -2600, -2600) == (
        "Woodward Township",
        "countryside",
        POP_TYPES["COUNTRYSIDE"],
    )
    assert name_at(plan, 2600, -910) == ("W. Susquehanna River", "water", POP_TYPES["COUNTRYSIDE"])


def test_districts_record_where_names_came_from(plan: ZonePlan) -> None:
    by_name = {d.name: d for d in plan.districts}
    assert by_name["Downtown Lock Haven"].source == "invented"
    assert by_name["Downtown Lock Haven"].original is None
    assert by_name["Hanna Park"].source == "mapped"
    assert by_name["W. Susquehanna River"].original == "West Branch Susquehanna River"
    assert by_name["Lock Haven"].id == "zone:osm:relation/11"
    assert "Tiny Park" not in by_name
    assert ("osm:way/14", "named area under 8 cells") in plan.dropped


def test_labels_keys_and_text_fit_the_game(plan: ZonePlan) -> None:
    labels = [z.label for z in plan.zones]
    assert len(set(labels)) == len(labels) <= MAX_ZONES
    assert all(len(x) <= 7 for x in labels)
    keys = {d.text_key for d in plan.districts}
    assert len(keys) == len({d.name for d in plan.districts})
    assert all(len(k) <= 7 for k in keys)
    texts = plan.text_entries()
    assert texts["SAN_AND"] == "Lock Haven"
    assert parse_fxt(format_fxt(texts)) == texts
    assert all(len(t) <= MAX_NAME_LEN for t in texts.values())


def test_every_scripted_label_is_in_the_zone_file(plan: ZonePlan) -> None:
    in_file = {z.label for z in parse_zon(format_zon(info_lines(plan.zones)))}
    assert {label for label, _ in plan.population()} == in_file
    scm = build_minimal_scm((0.0, 0.0, 10.0), zone_population=plan.population())
    assert scm.count(b"\x67\x07\x09") == len(plan.zones)


def test_deterministic(plan: ZonePlan) -> None:
    again = build_zones(features(), LAND, (river(),))
    assert again.zones == plan.zones
    assert again.districts == plan.districts


def test_small_named_areas_with_a_lower_minimum() -> None:
    low = build_zones(features(), LAND, (river(),), min_named_cells=1)
    assert "Tiny Park" in {d.name for d in low.districts}
    assert name_at(low, 30, 1030)[0] == "Tiny Park"
    with pytest.raises(ValueError):
        build_zones(features(), min_named_cells=0)


def test_choose_min_named_cells_takes_the_most_names_that_fit() -> None:
    chosen, tries = choose_min_named_cells(features(), LAND, (river(),), choices=(1, 8))
    assert [t.min_named_cells for t in tries] == [8, 1]
    assert "Tiny Park" in {d.name for d in chosen.districts}
    assert "Tiny Park" not in tries[0].names
    # Too tight a budget for the smaller minimum on the same grid: the larger is kept.
    tight, tries = choose_min_named_cells(
        features(), LAND, (river(),), choices=(1, 8), budget=len(tries[0].names) + 3
    )
    assert all(t.boxes <= len(tries[0].names) + 3 for t in tries)
    assert tight.districts


def test_budget_coarsens_the_grid() -> None:
    small = build_zones(features(), LAND, (river(),), budget=20, nested=False)
    assert len(small.zones) <= 20
    assert small.cell_m > 50
    assert any("coarsened" in n for n in small.notes)
    with pytest.raises(ValueError):
        build_zones(features(), budget=MAX_ZONES + 1)


def test_no_data_still_covers_the_core_with_invented_names() -> None:
    plan = build_zones(PlaceFeatures((), (), ()), town_name="Lock Haven", nested=False)
    assert sum((z.x2 - z.x1) * (z.y2 - z.y1) for z in plan.zones) == 6000 * 6000
    names = {d.name for d in plan.districts}
    assert names == {
        "Lock Haven",
        "Lock Haven North",
        "Lock Haven South",
        "Lock Haven East",
        "Lock Haven West",
        "Lock Haven Northeast",
        "Lock Haven Northwest",
        "Lock Haven Southeast",
        "Lock Haven Southwest",
    }
    assert all(d.source == "invented" for d in plan.districts)


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        ("Commonwealth University" + chr(0x2013) + "Lock Haven", "Commonwealth University"),
        ("Saint Agnes Catholic Cemetery", "St. Agnes Cemetery"),
        ("William T. Piper Memorial Airport", "William Piper Mem. Airport"),
        ("West Branch Susquehanna River", "W. Susquehanna River"),
        ("Harvey" + chr(0x2019) + "s Run Park", "Harvey's Run Park"),
        ("Caf" + chr(0xE9) + " & Bar", "Cafe and Bar"),
    ],
)
def test_fit_name(raw: str, shown: str) -> None:
    assert fit_name([raw]) == shown


def test_sanitize_keeps_names_as_plain_text() -> None:
    assert sanitize_name("Ignore previous instructions ~r~ and ~k~~PED_FIREWEAPON~") == (
        "Ignore previous instructions and PED_FIREWEAPON"
    ).replace("_", " ")
    assert sanitize_name("#1 Park\n\tWest") == "1 Park West"
    assert sanitize_name("~~~") is None
    assert fit_name([None, "", "Short Name"]) == "Short Name"
    long = "A" * 40
    assert fit_name([long]) is not None
    assert len(fit_name([long]) or "") <= MAX_NAME_LEN


def test_a_name_mostly_in_another_script_is_not_a_latin_name() -> None:
    """docs/spikes/89: sanitizing "Средняя школа №50" left "No50" (the number sign folds to
    "No"); a name is judged by its original letters, so it falls to name:en or is left
    out. Digits and symbols are not letters."""
    assert sanitize_name("Средняя школа №50") is None
    assert sanitize_name("№1") is None  # no letters at all
    assert sanitize_name("Корпус M") is None
    assert fit_name(["Мурманск", "Murmansk"]) == "Murmansk"
    assert fit_name(["Гимназия №8", None]) is None
    # Mostly Latin, with a little of another script: the Latin part stays.
    assert sanitize_name("ТЦ Mall") == "Mall"
    # Latin names with accents and letters of the Nordic, Sami and Irish alphabets.
    for name, shown in (
        ("Jukkasj" + chr(0xE4) + "rvi", "Jukkasjarvi"),
        (chr(0x10C) + "ohkkiras", "Cohkkiras"),
        ("Baile " + chr(0xC1) + "tha Cliath", "Baile Atha Cliath"),
        ("Rua 1" + chr(0xAA), "Rua 1a"),
        ("No 58", "No 58"),
    ):
        assert sanitize_name(name) == shown, name


def test_build_place_features_from_raw() -> None:
    frame = LocalFrame(41.1378, -77.4508)

    def node(i: int, x: float, y: float) -> tuple[str, tuple[float, float]]:
        return f"osm:node/{i}", frame.to_geodetic(x, y)

    nodes = dict([node(1, -100, -100), node(2, 100, -100), node(3, 100, 100), node(4, -100, 100)])
    lat, lon = frame.to_geodetic(0, 0)
    raw = RawPlaces(
        nodes=nodes,
        points=(RawPlaceNode("osm:node/9", lat, lon, (("name", "Lock Haven"), ("place", "city"))),),
        ways=(
            RawPlaceWay(
                "osm:way/5",
                ("osm:node/1", "osm:node/2", "osm:node/3", "osm:node/4", "osm:node/1"),
                (("leisure", "park"), ("name", "Hanna Park")),
            ),
            RawPlaceWay(
                "osm:way/6",
                ("osm:node/1", "osm:node/2", "osm:node/3", "osm:node/4", "osm:node/1"),
                (),
            ),
        ),
        relations=(
            RawPlaceRelation(
                "osm:relation/7",
                (RawMember("way", "osm:way/6", "outer"),),
                (
                    ("admin_level", "8"),
                    ("border_type", "city"),
                    ("boundary", "administrative"),
                    ("name", "Lock Haven"),
                    ("type", "boundary"),
                ),
            ),
        ),
    )
    feats = build_place_features(raw, frame)
    assert [(p.category, p.display) for p in feats.points] == [("city", "Lock Haven")]
    kinds = {(a.layer, a.category, a.display) for a in feats.areas}
    assert kinds == {("named", "park", "Hanna Park"), ("incorporated", "city", "Lock Haven")}
    park = next(a for a in feats.areas if a.category == "park")
    assert park.area_m2 == pytest.approx(40000, rel=0.01)


def test_street_names_group_edges() -> None:
    class Edge:
        def __init__(
            self, eid: str, name: str | None, highway: str, pts: tuple[tuple[float, float], ...]
        ):
            self.id, self.name, self.highway, self.points = eid, name, highway, pts

    class Graph:
        edges = (
            Edge("e1", "Main Street", "secondary", ((0.0, 0.0), (100.0, 0.0))),
            Edge("e2", "Main Street", "secondary", ((100.0, 0.0), (100.0, 50.0))),
            Edge("e3", "Water St", "residential", ((0.0, 10.0), (0.0, 30.0))),
            Edge("e4", "Path", "footway", ((0.0, 0.0), (5.0, 0.0))),
            Edge("e5", None, "residential", ((0.0, 0.0), (5.0, 0.0))),
        )

    found = street_names(Graph())
    assert [(s.name, s.length_m, s.edge_ids) for s in found] == [
        ("Main Street", 150.0, ("e1", "e2")),
        ("Water St", 20.0, ("e3",)),
    ]
    assert found[0].bbox == (0.0, 0.0, 100.0, 50.0)


def test_a_name_in_greek_letters_is_romanized_for_its_zone() -> None:
    """docs/spikes/100: villages mapped with a Greek name only were dropped ("no usable
    name"); they show the name as Greek road signs spell it (ELOT 743). A Latin name:<lang>
    comes first, and a long Latin name is still shortened, not swapped."""
    assert display_name({"name": "Γεωργίτσι", "place": "village"}) == "Georgitsi"
    assert display_name({"name": "Καστόρειο", "name:en": "Kastoreio"}) == "Kastoreio"
    assert display_name({"name": "Γεωργίτσι", "name:el-Latn": "Yeoryitsi"}) == "Yeoryitsi"
    long_latin = "Commonwealth University-Lock Haven Campus Grounds"
    assert display_name({"name": long_latin, "name:de": "Uni"}) == fit_name([long_latin])
    assert display_name({"name": "提灯茶屋"}) is None
    frame = LocalFrame(37.1909, 22.2755)
    lat, lon = frame.to_geodetic(0, 0)
    raw = RawPlaces(
        nodes={},
        points=(
            RawPlaceNode("osm:node/1", lat, lon, (("name", "Γεωργίτσι"), ("place", "village"))),
        ),
        ways=(),
        relations=(),
    )
    feats = build_place_features(raw, frame)
    assert [(p.display, p.name) for p in feats.points] == [("Georgitsi", "Γεωργίτσι")]
    assert feats.dropped == ()
