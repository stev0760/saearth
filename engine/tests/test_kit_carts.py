"""The kit's food carts (rule carts): in parks beside their paths, on busy downtown
streets where there is room, deterministic, off every keep-out, spaced, capped,
removable by hand edit and thinned by the budget like other kit items."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Sequence

import numpy as np

from saearth.generate import kit as gkit
from saearth.generate import kit_space as gspace
from saearth.generate._propfeatures import PropArea, points_inside
from saearth.generate.building_class import road_fronts
from saearth.generate.kit_style import KitStyle, load_kit_style, parse_kit_lines
from saearth.model.buildings import Building
from test_kit import EXTENT, model
from test_props_rules import edge, graph, house

STYLE = load_kit_style("ne-us-small-town")
CARTS = {
    "foodcart": (
        model(
            "foodcart", "chillidogcart", (-0.66, -1.11, 0.7, 1.13), 2.4, model_id=1340, weight=14
        ),
        model(
            "foodcart", "icescart_prop", (-0.75, -0.93, 0.76, 0.95), 2.4, model_id=1341, weight=7
        ),
        model(
            "foodcart", "noodlecart_prop", (-0.81, -1.14, 0.83, 1.16), 2.5, model_id=1342, weight=8
        ),
    ),
}


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


PARK = PropArea("osm:way/7", "park", (square(-150.0, 20.0, 150.0, 180.0),), ())
PATH = (np.array([(-150.0, 100.0), (150.0, 100.0)]), 1.5)


def run(
    *,
    parks: Sequence[PropArea] = (PARK,),
    buildings: Sequence[Building] = (),
    walks: Sequence[tuple[np.ndarray, float]] = (PATH,),
    style: KitStyle = STYLE,
    deleted: frozenset[str] = frozenset(),
    models: dict = CARTS,  # type: ignore[type-arg]
) -> tuple[gkit.KitPlan, gspace.KitSpace]:
    g = graph(edge("e", "a", "b", [(-190, 0), (190, 0)]))
    space = gspace.KitSpace.build(
        graph=g, buildings=list(buildings), water=None, extent=EXTENT, walk_lines=walks
    )
    plan = gkit.decide_kit(
        style,
        models,
        space,
        features=None,
        graph=g,
        buildings=list(buildings),
        fronts=road_fronts(list(buildings), g),
        parks=parks,
        deleted=deleted,
        rules=frozenset({"carts"}),
    )
    return plan, space


def carts(plan: gkit.KitPlan) -> list:  # type: ignore[type-arg]
    return [p for p in plan.placements if p.category == gkit.CART_ROLE]


def test_the_style_has_the_cart_rule_and_models() -> None:
    names = {m.name for m in STYLE.roles("foodcart")}
    assert names == {"chillidogcart", "icescart_prop", "noodlecart_prop"}
    assert STYLE.num("carts", "max") > 0 and STYLE.num("carts", "spacing") >= 140


def test_a_park_gets_carts_beside_its_path_facing_it() -> None:
    plan, _space = run()
    got = carts(plan)
    assert got
    for p in got:
        assert p.id.startswith("kit/carts/osm:way/7/") and p.rule == "carts"
        assert points_inside(PARK.rings, np.array([p.x]), np.array([p.y]))[0]
        # beside the path, off it, and its front (+x) turned towards it
        assert 1.5 < abs(p.y - 100.0) < 5.0
        front_y = math.sin(math.radians(p.heading))
        assert front_y * (100.0 - p.y) > 0.9
        # the vendor's spot behind the cart is not on the path either
        h = math.radians(p.heading)
        vy = p.y - math.sin(h) * gkit.CART_VENDOR_M
        assert abs(vy - 100.0) > 1.5


def test_carts_keep_their_spacing_and_the_cap() -> None:
    big = PropArea("osm:way/8", "park", (square(-190.0, 20.0, 190.0, 190.0),), ())
    lines = "kit carts park_per_m2=5000 park_max=9 spacing=140 max=20"
    style = parse_kit_lines(lines, "test", STYLE)
    plan, _ = run(parks=(big,), style=style)
    got = carts(plan)
    assert len(got) >= 2
    for a in got:
        for b in got:
            if a.id < b.id:
                assert math.hypot(a.x - b.x, a.y - b.y) >= 140.0
    capped, space = run(parks=(big,), style=parse_kit_lines("kit carts max=1", "t", style))
    assert len(carts(capped)) == 1
    assert space.rejected.get("carts:cap", 0) >= 1


def test_small_parks_get_none() -> None:
    small = PropArea("osm:way/9", "park", (square(0.0, 20.0, 40.0, 60.0),), ())
    plan, _ = run(parks=(small,))
    assert not carts(plan)


def test_carts_are_deterministic_and_removable() -> None:
    a, _ = run()
    b, _ = run(parks=(PARK, PropArea("osm:way/1", "park", (square(-5, -190, 5, -180),), ())))
    assert [dataclasses.astuple(p) for p in carts(a)] == [dataclasses.astuple(p) for p in carts(b)]
    first = carts(a)[0].id
    c, _ = run(deleted=frozenset({first}))
    assert first not in {p.id for p in carts(c)}


def test_carts_never_stand_in_a_keep_out() -> None:
    # A building in the park beside the path: no cart (or its vendor) in or at it.
    shed = house("shed", 0.0, 106.0, w=60.0, d=6.0, cls="civic")
    plan, space = run(buildings=[shed])
    for p in carts(plan):
        pts = gspace.footprint_points(p.x, p.y, p.heading, (-gkit.CART_BACK_PAD_M, -1.2, 0.8, 1.2))
        assert space.check(pts, False) in (None, "object")  # its own disc only
        assert not (abs(p.x) < 31.0 and p.y > 100.0)


def test_a_park_without_paths_gets_a_cart_inside_its_edge() -> None:
    plan, _ = run(walks=())
    got = carts(plan)
    assert got
    for p in got:
        assert points_inside(PARK.rings, np.array([p.x]), np.array([p.y]))[0]


def test_downtown_cart_in_front_of_a_set_back_shop() -> None:
    # A row of shops close to the street (2 m: no room); one civic building stands back
    # behind a square.
    shops = [
        house(f"s{k:02d}", -150 + k * 25.0, 10.0, w=20.0, d=10.0, cls="retail") for k in range(8)
    ]
    hall = house("hall", 60.0, 40.0, w=30.0, d=20.0, cls="civic")
    plan, _space = run(parks=(), walks=(), buildings=[*shops, hall])
    got = carts(plan)
    assert len(got) == 1
    p = got[0]
    assert p.id == "kit/carts/e/0"
    # In front of the hall (between it and the street), facing the street.
    assert 46.0 < p.x < 74.0 and 7.0 < p.y < 30.0
    assert math.sin(math.radians(p.heading)) < -0.9
    # Fewer fronting shops than min_fronts: none.
    few, _ = run(parks=(), walks=(), buildings=[*shops[:3], hall])
    assert not carts(few)


def test_weighted_mix_follows_the_table() -> None:
    variants = CARTS["foodcart"]
    picks = [gkit._weighted(variants, k / 290.0).name for k in range(290)]
    assert picks.count("chillidogcart") == 140
    assert picks.count("icescart_prop") == 70
    assert picks.count("noodlecart_prop") == 80


def test_carts_are_thinned_by_the_dynamic_budget_like_other_kit_items() -> None:
    dyn = {
        "foodcart": tuple(dataclasses.replace(m, dynamic=True) for m in CARTS["foodcart"]),
    }
    style = parse_kit_lines("kit budget dynamic=0", "t", STYLE)
    plan, space = run(style=style, models=dyn)
    assert not carts(plan)
    assert plan.before.get("foodcart", 0) >= 1
    assert space.rejected.get("budget:dynamic", 0) >= 1
