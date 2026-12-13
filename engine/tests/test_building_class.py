"""Typing of untyped footprints, street fronts, attached rows, and the style choice."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from saearth.generate import building_class as bc
from saearth.generate import buildings as gb
from saearth.generate.building_preset import parse_building_preset
from saearth.generate.building_style import choose_styles, roof_rules, style_counts
from saearth.model.buildings import Building, Campus, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

PRESET_TEXT = """
region t
defaults foundation=a soffit=a chimney=a porch=a dock=a canopy=a spire=a
facade sid wall=a upper=b door=d garage=g shop=s bay=3 tints=200,200,200/100,100,100/150,150,150
facade brick wall=a upper=b door=d shop=s bay=4 tints=150,90,70/140,80,60
class house facades=sid:1,brick:1 roofs=r1:1,r2:1 flat=f1 porch=1.0 chimney=1.0 overhang=0.4
class garage facades=sid front=garage pitched=yes span=8 area=90
class commercial facades=brick flat=f1 front=shop parapet=0.9
class church facades=brick roofs=r1 pitched=yes pitch=45 span=24 area=1200 steeple=yes
class default facades=sid flat=f1
landuse residential 22:shed 60:garage 400:house inf:apartments
landuse industrial 40:shed inf:industrial
landuse commercial 30:shed inf:commercial
landuse campus 30:shed inf:university
group residential house,apartments
group commercial commercial,retail,civic
outbuilding max_area=60 near=12 ratio=1.8 garage_min=18
neighbours radius=80 min=3 share=0.5
mainstreet roads=primary within=10 min_area=100 near=2 radius=60 class=commercial
name church church
"""
PRESET = parse_building_preset(PRESET_TEXT)


def make(
    bid: str, x: float, y: float, w: float, h: float, cls: str = "unknown", **kw: Any
) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class=cls,
        building_tag="yes" if cls == "unknown" else cls,
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
        **kw,
    )


def square_area(x0: float, y0: float, x1: float, y1: float) -> tuple[np.ndarray, ...]:
    return (np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64),)


def road(eid: str, pts: list[tuple[float, float]], highway: str = "residential") -> RoadGraph:
    nodes = (RoadNode(f"{eid}a", *pts[0]), RoadNode(f"{eid}b", *pts[-1]))
    edge = RoadEdge(
        id=eid,
        start=f"{eid}a",
        end=f"{eid}b",
        points=tuple(pts),
        highway=highway,
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )
    return RoadGraph(nodes, (edge,))


def test_landuse_and_outbuilding_and_size() -> None:
    house = make("b1", 0, 0, 10, 12)  # 120 m2 in residential land
    garage = make("b2", 13, 0, 5, 6)  # 30 m2, 3 m from the house
    lone_small = make("b3", 200, 200, 5, 5)  # 25 m2, nothing around, no land use
    big = make("b4", 50, 0, 25, 30)  # 750 m2 in residential land: apartments
    factory = make("b5", 500, 0, 40, 40)  # in industrial land
    areas = [
        bc.LandUseArea("lu1", "residential", square_area(-20, -20, 120, 120)),
        bc.LandUseArea("lu2", "industrial", square_area(480, -20, 560, 60)),
    ]
    res = bc.classify_buildings([house, garage, lone_small, big, factory], PRESET, areas=areas)
    got = {b.id: (b.inferred_class, b.class_reason) for b in res.buildings}
    assert got["b1"] == ("house", "landuse:residential")
    assert got["b2"] == ("garage", "outbuilding")
    assert got["b3"] == (None, "size")
    assert got["b4"] == ("apartments", "landuse:residential")
    assert got["b5"] == ("industrial", "landuse:industrial")
    assert gb.rule_class(res.buildings[3]) == "apartments"
    # Mapped classes are never changed.
    mapped = make("m1", 0, 0, 10, 12, cls="church")
    out = bc.classify_buildings([mapped], PRESET, areas=areas).buildings[0]
    assert out.inferred_class is None and out.type_class == "church"


def test_rest_rows_are_opt_in() -> None:
    """``landuse rest`` (docs/spikes/89) types what no rule reached, by area; a preset
    without it leaves those footprints to the class by footprint area, as before."""
    lone_small = make("b3", 200, 200, 5, 9)  # 45 m2, nothing around, no land use
    lone_mid = make("b6", 900, 900, 14, 16)  # 224 m2, nothing around
    in_park = make("b7", 1500, 0, 6, 8)  # 48 m2 in a park: no row for parks here
    house = make("b1", 0, 0, 10, 12)  # in residential land: the land-use row wins
    areas = [
        bc.LandUseArea("lu1", "residential", square_area(-20, -20, 120, 120)),
        bc.LandUseArea("lu3", "park", square_area(1480, -20, 1560, 60)),
    ]
    blds = [lone_small, lone_mid, in_park, house]
    before = bc.classify_buildings(blds, PRESET, areas=areas)
    got = {b.id: (b.inferred_class, b.class_reason) for b in before.buildings}
    assert got["b3"] == got["b6"] == got["b7"] == (None, "size")
    assert [gb.rule_class(b) for b in before.buildings[:3]] == ["garage", "house", "garage"]
    text = PRESET_TEXT + "landuse rest 60:shed 150:house inf:residential" + chr(10)
    rest = bc.classify_buildings(blds, parse_building_preset(text), areas=areas)
    got = {b.id: (b.inferred_class, b.class_reason) for b in rest.buildings}
    assert got["b3"] == ("shed", "rest")
    assert got["b6"] == ("residential", "rest")
    assert got["b7"] == ("shed", "rest")
    assert got["b1"] == ("house", "landuse:residential")
    assert rest.by_reason == {"landuse:residential": 1, "rest": 3}


def test_neighbours_name_campus_and_mainstreet() -> None:
    shops = [make(f"s{k}", 20 * k, 20, 12, 12, cls="commercial") for k in range(4)]
    middle = make("u1", 30, 40, 12, 12)  # 144 m2 among shops, no land use, no road
    named = make("u2", 300, 300, 20, 30, name="First Church of Christ")
    campus = (Campus("c1", "university", "U", square_area(590, 590, 700, 700)),)
    hall = make("u3", 600, 600, 30, 30)
    on_main = make("u4", 80, 4, 12, 12)  # 2 m from a primary road, shops near
    graph = road("e1", [(-50, -2), (300, -2)], "primary")
    fronts = bc.road_fronts([*shops, middle, named, hall, on_main], graph)
    res = bc.classify_buildings(
        [*shops, middle, named, hall, on_main], PRESET, campuses=campus, fronts=fronts
    )
    got = {b.id: (b.inferred_class, b.class_reason) for b in res.buildings}
    assert got["u2"] == ("church", "name")
    assert got["u3"] == ("university", "landuse:campus")
    assert got["u4"] == ("commercial", "mainstreet")
    assert got["u1"][1] == "neighbours:commercial"


def test_road_fronts_direction_setback_side() -> None:
    house = make("h", 0, 10, 10, 10)  # outline 10 m north of the road centreline
    graph = road("e1", [(-50, 0), (50, 0)])
    f = bc.road_fronts([house], graph)["h"]
    assert np.allclose(f.direction, (0.0, -1.0))
    assert abs(f.setback_m - (10.0 - 4.0)) < 1e-6
    assert f.edge_id == "e1" and f.highway == "residential" and f.side == 1
    # Driveways (service) do not give a front; nothing in reach gives none.
    assert bc.road_fronts([house], road("s", [(-50, 0), (50, 0)], "service")) == {}
    far = make("far", 0, 500, 10, 10)
    assert "far" not in bc.road_fronts([far], graph)


def test_road_fronts_kept_per_graph_are_the_fronts_worked_out_afresh() -> None:
    """Answers kept for a road graph are given again only for the same footprint on
    the same graph; another graph or another outline is worked out afresh."""
    houses = [make(f"h{k}", 20.0 * k - 60, 8 + 3 * k, 10, 10) for k in range(7)]
    graph = road("e1", [(-80, 0), (80, 0)])
    full = bc.road_fronts(houses, graph)
    assert bc.road_fronts(houses[2:5], graph) == {k: full[k] for k in ("h2", "h3", "h4")}
    fresh = bc._FrontIndex(graph)
    assert full == {k: f for k in sorted(full) if (f := fresh._front(*_front_args(houses, k)))}
    # Same IDs on another graph (the same values, another object): its own answers.
    other = road("e1", [(-80, 30), (80, 30)])
    assert bc.road_fronts(houses, other) != full
    moved = [make(f"h{k}", 20.0 * k - 60, 40 + 3 * k, 10, 10) for k in range(7)]
    assert bc.road_fronts(moved, graph) != full


def _front_args(houses: list[Any], bid: str) -> tuple[float, float, Any, float]:
    b = next(h for h in houses if h.id == bid)
    return b.centroid[0], b.centroid[1], b.outer, bc.FRONT_REACH_M


def test_attached_groups() -> None:
    a = make("a", 0, 0, 6, 10, attached=True)
    b = make("b", 6, 0, 6, 10, attached=True)
    c = make("c", 12.3, 0, 6, 10, attached=True)
    d = make("d", 40, 0, 6, 10)
    g = bc.attached_groups([d, c, b, a])
    assert g == {"a": "a", "b": "a", "c": "a", "d": "d"}


def _styled(*bs: Building, fronts: dict[str, bc.Front] | None = None) -> dict[str, Any]:
    decided = gb.decide_roofs(gb.decide_heights(list(bs)).buildings, rules=roof_rules(PRESET))
    groups = bc.attached_groups(decided.buildings)
    return choose_styles(decided.buildings, PRESET, fronts or {}, groups)


def test_styles_deterministic_and_rows_share_walls() -> None:
    row = [make(f"r{k}", 8 * k, 0, 8, 12, cls="house", attached=True) for k in range(6)]
    s1 = _styled(*row)
    s2 = _styled(*reversed(row))
    assert s1 == s2
    assert len({s.facade for s in s1.values()}) == 1
    assert len({s.roof_look for s in s1.values()}) == 1
    # Paint still varies inside the row (seeded by each building's own ID).
    assert len({s.tint for s in s1.values()}) > 1


def test_styles_front_porch_shop_and_roofs() -> None:
    house = make("h", 0, 10, 10, 8, cls="house")
    shop = make("s", 100, 3, 12, 12, cls="commercial")
    garage = make("g", 30, 10, 6, 6, cls="garage")
    church = make("c", 200, 30, 12, 26, cls="church")
    graph = road("e1", [(-50, 0), (300, 0)])
    fronts = bc.road_fronts([house, shop, garage, church], graph)
    styles = _styled(house, shop, garage, church, fronts=fronts)
    assert styles["h"].front_kind == "door" and styles["h"].porch and styles["h"].chimney
    assert styles["h"].overhang_m == 0.4
    assert styles["s"].front_kind == "shop" and styles["s"].parapet_m == 0.9
    assert styles["g"].front_kind == "garage"
    assert styles["c"].steeple and styles["c"].roof_look == "r1"
    # A part of a church (docs/spikes/86) never gets a generated steeple.
    part = replace(make("p", 400, 30, 12, 26, cls="church"), kind="part")
    assert not _styled(part)["p"].steeple
    counts = style_counts(styles)
    assert counts["front"]["shop"] == 1 and counts["extras"]["steeple"] == 1
    # The regional rule gives the church a steep pitched roof and the garage one too.
    roofed = gb.decide_roofs(
        gb.decide_heights([church, garage]).buildings, rules=roof_rules(PRESET)
    ).buildings
    forms = {b.id: b.roof for b in roofed}
    assert forms["c"] == "gabled" and forms["g"] in ("gabled", "hipped")
    ch = next(b for b in roofed if b.id == "c")
    assert ch.height_m is not None and ch.eave_m is not None
    assert ch.height_m - ch.eave_m > 5.0  # 45 degrees over a 12 m span
