"""Real names on generic businesses, fronts for matched shops, sign fronts for buildings
behind their car park, and tenants' boards beside a business front
(docs/spikes/35-road-signs-and-names.md). Synthetic data, invented names."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pytest

from saearth.generate.building_class import Front
from saearth.generate.business import (
    BusinessSite,
    load_front_table,
    parse_business_styles,
    parse_front_table,
)
from saearth.generate.shopnames import (
    NO_BOARD,
    board_look,
    front_only_sites,
    is_matched,
    sign_fronts,
)
from saearth.generate.signs import wall_slots
from saearth.model.buildings import Building, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

TABLE = parse_front_table(
    """
front burger_shot kind=food sign=sign_b
front barber kind=row sign=sign_x name=real
front gym kind=row label="Gym" name=real also=leisure=sports_centre
front fuel_station kind=fuel sign=sign_f
"""
)
STYLES = parse_business_styles(
    """
business food roof=flat build=16x13 sign=6 tint=yes
business row roof=keep build=8x12 sign=3 tint=no
business fuel roof=flat build=10x8 sign=3
"""
)


@dataclass(frozen=True)
class Cand:
    id: str
    service: str
    match: str
    building: str | None
    name: str | None
    rule: str
    sources: tuple[str, ...] = ()
    variant: str | None = None
    feature: str = ""


def make(bid: str, x: float, y: float, w: float, h: float) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="retail",
        building_tag="retail",
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
    )


def test_front_table_names_and_also() -> None:
    barber = TABLE.front_for("barber", None)
    gym = TABLE.front_for("gym", None)
    burger = TABLE.front_for("burger_shot", None)
    assert barber is not None and barber.names == "real"
    assert burger is not None and burger.names == "stock"
    assert gym is not None and gym.also == ("leisure=sports_centre",)
    with pytest.raises(ValueError):
        parse_front_table("front x kind=row name=maybe")


def test_shipped_table_generic_real_chains_stock() -> None:
    t = load_front_table()
    for s in ("barber", "tattoo", "gym", "bar_club", "car_dealer"):
        rule = t.front_for(s, None)
        assert rule is not None and rule.names == "real", s
    for s, v in (
        ("burger_shot", None),
        ("cluckin_bell", None),
        ("well_stacked_pizza", None),
        ("ammu_nation", None),
        ("twenty_four_seven", None),
        ("clothes_shop", "binco"),
        ("clothes_shop", "suburban"),
        ("clothes_shop", "didier_sachs"),
    ):
        rule = t.front_for(s, v)
        assert rule is not None and rule.names == "stock", (s, v)


def test_matched_shops_get_fronts_without_doors() -> None:
    cands = {
        "barber": [
            Cand(
                "barber/a",
                "barber",
                "real",
                "b1",
                "Snip Theory",
                "shop=hairdresser",
                ("osm:node/1",),
            ),
            Cand("barber/b", "barber", "substitute", "b2", "Nail Nook", "shop=beauty"),
            Cand("barber/c", "barber", "real", "b3", "Picked Cuts", "shop=hairdresser"),
            Cand("barber/d", "barber", "real", None, "Nowhere Cuts", "shop=hairdresser"),
        ],
        "gym": [
            Cand(
                "gym/a", "gym", "substitute", "b4", "Riverside Sports Hall", "leisure=sports_centre"
            )
        ],
        "fuel_station": [
            Cand("fuel_station/a", "fuel_station", "real", "b5", "Pump", "amenity=fuel")
        ],
        "burger_shot": [
            Cand("burger_shot/a", "burger_shot", "real", "b1", "Bun Stop", "cuisine=burger")
        ],
    }
    res = front_only_sites(
        ["burger_shot", "barber", "gym", "fuel_station"],
        cands,
        picked={"barber/c"},
        table=TABLE,
        styles=STYLES,
        drawn={"b1", "b2", "b3", "b4", "b5"},
        taken=set(),
    )
    got = {s.pick_id: s for s in res.sites}
    # The earlier service takes the building first; substitutes only by ``also``.
    assert set(got) == {"burger_shot/a", "gym/a"}
    assert res.left_out == {
        "building has a front already": 1,
        "fuel front needs a pick": 1,
        "not in a building": 1,
    }
    for s in res.sites:
        assert s.front_only and s.style.roof == "keep" and not s.style.tint_walls
    assert board_look(got["gym/a"], res.names) == "name:Riverside Sports Hall"
    # A chain-style shop without a door shows its own name (the owner's decision of
    # 2026-11-27): the stock parody brand then always means the shop can be entered.
    assert board_look(got["burger_shot/a"], res.names) == "name:Bun Stop"
    from dataclasses import replace

    pick = replace(got["burger_shot/a"], front_only=False)
    assert board_look(pick, res.names) is None  # a pick with a door keeps the brand
    assert board_look(pick, res.names, {"burger_shot"}) is None
    assert board_look(pick, res.names, {"gym"}) == "name:Bun Stop"  # no door for it
    # No name and no door: never the game's sign (owner, 2026-12-02); the generic
    # label of the service where the table has one, else no board.
    assert board_look(pick, {}, {"gym"}) == NO_BOARD
    assert board_look(pick, {}, {"burger_shot"}) is None  # a door: the stock board stays
    assert is_matched(cands["barber"][1], ()) is False


def test_no_entrance_never_shows_a_game_sign() -> None:
    """A shop that cannot be entered and has no name of its own takes its service's
    generic label, else no board; a generic service's own drawn label stays."""
    table = parse_front_table(
        """
front clothes_shop/binco kind=store sign=sign_binco
front clothes_shop/suburban kind=store label="SubUrban"
front clothes_shop kind=store label="Clothes"
front burger_shot kind=food sign=sign_b
front barber kind=row sign=sign_x name=real
front gym kind=row label="Gym" name=real
"""
    )

    def site(service: str, variant: str | None, *, front_only: bool) -> BusinessSite:
        rule = table.front_for(service, variant)
        assert rule is not None
        return BusinessSite(
            f"{service}/x",
            service,
            "b1",
            rule,
            STYLES.get(rule.kind) or STYLES["row"],
            front_only=front_only,
        )

    binco = site("clothes_shop", "binco", front_only=True)
    assert board_look(binco, {}, None, table) == "name:Clothes"
    assert board_look(binco, {"clothes_shop/x": "Thread Hall"}, None, table) == "name:Thread Hall"
    # The game's own drawn label of a brand (SubUrban) is a game brand too.
    suburban = site("clothes_shop", "suburban", front_only=True)
    assert board_look(suburban, {}, None, table) == "name:Clothes"
    assert board_look(site("burger_shot", None, front_only=True), {}, None, table) == NO_BOARD
    assert board_look(site("barber", None, front_only=True), {}, None, table) == NO_BOARD
    assert board_look(site("gym", None, front_only=True), {}, None, table) is None
    # With an entrance every stock board stays.
    assert board_look(site("clothes_shop", "binco", front_only=False), {}, None, table) is None
    assert board_look(site("barber", None, front_only=False), {}, None, table) is None


def test_sign_front_faces_the_car_park_of_a_set_back_mall() -> None:
    mall = make("mall", 0.0, 0.0, 200.0, 50.0)  # centroid 100 m from the road
    road = RoadEdge(
        id="r",
        start="a",
        end="b",
        points=((-200.0, -125.0), (400.0, -125.0)),
        highway="secondary",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=9.0,
        width_source="default",
        oneway=False,
        speed_kmh=50.0,
    )
    graph = RoadGraph((RoadNode("a", -200.0, -125.0), RoadNode("b", 400.0, -125.0)), (road,))
    lot = [np.array([(0.0, -100.0), (200.0, -100.0), (200.0, -5.0), (0.0, -5.0)])]
    have: dict[str, Front] = {}
    got = sign_fronts([mall], graph, have, [lot])
    f = got["mall"]
    assert f.highway == "parking" and f.direction[1] < -0.9
    # Without the car park the road counts, measured from the outline.
    got = sign_fronts([mall], graph, have, [])
    assert got["mall"].highway == "secondary" and got["mall"].setback_m == pytest.approx(125.0)
    # A building with a street front keeps its own.
    keep = Front((0.0, 1.0), 5.0, "residential", "x", 1)
    assert sign_fronts([mall], graph, {"mall": keep}, [lot]) == {}


def test_tenants_slots_leave_the_business_front_free() -> None:
    slots = wall_slots(100.0, 4, (30.0, 6.0))
    for t, length in slots:
        assert length > 0
        lo, hi = t - length / 2, t + length / 2
        assert hi <= 30.0 - 3.0 - 0.4 + 1e-9 or lo >= 30.0 + 3.0 + 0.4 - 1e-9
    assert wall_slots(20.0, 2) == [(5.0, 10.0), (15.0, 10.0)]


def test_business_site_defaults_unchanged() -> None:
    rule = TABLE.front_for("burger_shot", None)
    assert rule is not None
    s = BusinessSite("p", "burger_shot", "b", rule, STYLES["food"])
    assert s.look is None and s.front_only is False
