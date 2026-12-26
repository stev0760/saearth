"""Shop variants: the stock barbers, tattoo parlors, Ammu-Nations and gyms spread over
one map's picks (``shop_doors.spread_variants``), the door lines they become, and the
user's hand choice of a variant through the override log. Synthetic data only (no
game files)."""

from __future__ import annotations

import dataclasses
import random
from pathlib import Path
from types import SimpleNamespace

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build.glue.services import district_lookup, write_shop_ipl
from saearth.generate.poi_candidates import find_candidates
from saearth.generate.poi_rules import parse_service_rules
from saearth.generate.poi_selection import Pick
from saearth.generate.shop_doors import (
    SPREAD_METHODS,
    DoorTableError,
    ShopDoor,
    load_door_table,
    parse_door_table,
    plan_shop_doors,
    spread_variants,
)
from saearth.library import Library
from saearth.writers.ipl import IplEnex, parse_ipl
from test_poi_candidates import make as make_building
from test_poi_candidates import place, street, write_layer
from test_restarts import flat, make, pick
from test_restarts import street as one_street

DOORS = """
door hair/a  HAIRA sprite=7
door hair/b  HAIRB sprite=7
door hair/c  HAIRC sprite=7
door hair    HAIRA sprite=7
door clothes/sport CSSPRT
door clothes       CSCHP
"""
LINKS = {"HAIRA", "HAIRB", "HAIRC", "CSSPRT", "CSCHP"}


def table(method: str = "distance"):  # type: ignore[no-untyped-def]
    return parse_door_table(DOORS + f"spread {method} hair\n", "test")


def at(pid: str, x: float, y: float, service: str = "hair", variant: str | None = None) -> Pick:
    return dataclasses.replace(pick(service, pid, x, y, None), variant=variant)


# A town along a line: two picks in the middle, two in the west, two in the east.
TOWN = [
    at("m1", 10.0, 0.0),
    at("m2", -15.0, 5.0),
    at("w1", -900.0, 0.0),
    at("w2", -950.0, 20.0),
    at("e1", 1000.0, 0.0),
    at("e2", 1040.0, -10.0),
]


@pytest.mark.parametrize("method", [m for m in SPREAD_METHODS if m != "off"])
def test_spread_is_deterministic_and_covers_every_variant(method: str) -> None:
    t = table(method)
    got = spread_variants(TOWN, t, LINKS)
    assert set(got) == {p.id for p in TOWN}
    assert set(got.values()) == {"a", "b", "c"}
    for seed in range(5):
        shuffled = list(TOWN)
        random.Random(seed).shuffle(shuffled)
        assert spread_variants(shuffled, t, LINKS) == got


def test_distance_gives_the_centre_the_base_and_far_parts_their_own() -> None:
    got = spread_variants(TOWN, table("distance"), LINKS)
    # Centre: base; the farthest pick from it (east) next, then the west.
    assert got["hair/m1"] == got["hair/m2"] == "a"
    assert got["hair/e1"] == got["hair/e2"] == "b"
    assert got["hair/w1"] == got["hair/w2"] == "c"


def test_district_gives_one_variant_per_district() -> None:
    def district(x: float, y: float) -> str | None:
        return "middle" if abs(x) < 100 else ("west" if x < 0 else "east")

    got = spread_variants(TOWN, table("district"), LINKS, district_of=district)
    assert got["hair/m1"] == got["hair/m2"] == "a"
    assert got["hair/w1"] == got["hair/w2"] != got["hair/e1"] == got["hair/e2"]
    # Without districts (no zone plan) it works as the distance method.
    assert spread_variants(TOWN, table("district"), LINKS) == spread_variants(
        TOWN, table("distance"), LINKS
    )


def test_rotation_goes_by_pick_id() -> None:
    got = spread_variants(TOWN, table("rotation"), LINKS)
    ids = sorted(p.id for p in TOWN)
    assert [got[i] for i in ids] == ["a", "b", "c", "a", "b", "c"]


@pytest.mark.parametrize("method", SPREAD_METHODS)
def test_one_pick_gets_the_base_variant(method: str) -> None:
    got = spread_variants([at("only", 500.0, 500.0)], table(method), LINKS)
    assert got.get("hair/only", "a") == "a"
    rule = table(method).door_for("hair", got.get("hair/only"))
    assert rule is not None and rule.marker == "HAIRA"


@pytest.mark.parametrize("method", [m for m in SPREAD_METHODS if m != "off"])
def test_a_hand_choice_wins_and_the_rest_take_the_other_variants(method: str) -> None:
    picks = [*TOWN[:3], at("hand", 0.0, 0.0, variant="a")]
    got = spread_variants(picks, table(method), LINKS)
    assert "hair/hand" not in got  # keeps its own
    # The other picks take the variants it left first.
    assert {"b", "c"} <= set(got.values())


def test_variants_whose_interior_is_not_kept_are_left_out() -> None:
    got = spread_variants(TOWN, table(), {"HAIRA", "HAIRC"})
    assert set(got.values()) == {"a", "c"}
    assert spread_variants(TOWN, table(), set()) == {}


def test_other_services_and_off_are_untouched() -> None:
    clothes = [at("c1", 0.0, 0.0, "clothes"), at("c2", 900.0, 0.0, "clothes")]
    assert spread_variants([*clothes, *TOWN], table(), LINKS).keys() == {p.id for p in TOWN}
    assert spread_variants(TOWN, table("off"), LINKS) == {}
    assert parse_door_table(DOORS, "t").spread == "off"


@pytest.mark.parametrize(
    "text",
    [
        "door hair HAIRA\ndoor hair/b HAIRB",  # a variant line after the plain one
        "door hair/B HAIRB",  # variant names are lower case
        DOORS + "spread nearest hair",
        DOORS + "spread distance hair\nspread rotation hair",
        DOORS + "spread distance food",  # no door variants
    ],
)
def test_table_rejects(text: str) -> None:
    with pytest.raises(DoorTableError):
        parse_door_table(text, "bad")


def test_shipped_table_spreads_the_four_shops() -> None:
    t = load_door_table()
    assert t.spread in SPREAD_METHODS
    assert set(t.spread_services) == {"barber", "tattoo", "ammu_nation", "gym"}
    expected = {
        "barber": ["BARBERS", "BARBER2", "BARBER3"],
        "tattoo": ["TATTOO", "TATTO2", "TATTO3"],
        "ammu_nation": ["AMMUN1", "AMMUN2", "AMMUN3", "AMMUN5", "AMMUN4"],
        "gym": ["GYM1", "GYM2", "GYM3"],
    }
    shop_markers = {m for s in t.shops for m in s.markers}
    for service, markers in expected.items():
        got = [t.door_for(service, v).marker for v in t.variants(service)]  # type: ignore[union-attr]
        assert got == markers
        # The base variant is the plain door every pick had before the spread.
        assert t.door_for(service, None).marker == markers[0]  # type: ignore[union-attr]
        if service != "gym":  # gyms have no shop script (TD-4)
            assert set(markers) <= shop_markers
    # The clothes shops keep their brands from the rules.
    assert "clothes_shop" not in t.spread_services


def test_doors_get_their_variants_and_a_pick_without_a_door_takes_none() -> None:
    # Three shops north of one street, far apart; one in a building with no room in front.
    shops = [make("b1", -410, 20, 20, 15), make("b2", -10, 20, 20, 15), make("b3", 390, 20, 20, 15)]
    tight = make("b4", 200, 5.5, 20, 15)
    picks = [
        pick("hair", "b1", -400, 27, "b1"),
        pick("hair", "b2", 0, 27, "b2"),
        pick("hair", "b3", 400, 27, "b3"),
        pick("hair", "b4", 210, 12, "b4"),
    ]
    doors, notes = plan_shop_doors(picks, [*shops, tight], one_street(), flat, table(), LINKS)
    by_pick = {d.pick_id: d.marker for d in doors}
    # Base in the middle; the two ends are equally far: the lower ID first.
    assert by_pick == {"hair/b2": "HAIRA", "hair/b1": "HAIRB", "hair/b3": "HAIRC"}
    assert any("too little room" in n for n in notes)
    # A hand choice wins at the door too.
    picks[0] = dataclasses.replace(picks[0], variant="a")
    doors, _ = plan_shop_doors(picks, [*shops, tight], one_street(), flat, table(), LINKS)
    assert {d.pick_id: d.marker for d in doors}["hair/b1"] == "HAIRA"
    assert sorted(d.marker for d in doors) == ["HAIRA", "HAIRB", "HAIRC"]


def test_variant_door_lines_round_trip(tmp_path: Path) -> None:
    doors = [
        ShopDoor(f"p{k}", "s", m, 10.0 * k, -5.0, 12.5, 10.0 * k, -9.0, 12.4, 180.0, None, 7)
        for k, m in enumerate(("BARBER2", "TATTO3", "AMMUN5", "GYM3", "AMMUN4"))
    ]
    path = tmp_path / "shops.ipl"
    write_shop_ipl(doors, (), path)  # type: ignore[no-untyped-call]
    back = [e for e in parse_ipl(path) if isinstance(e, IplEnex)]
    assert [e.name for e in back] == [d.marker for d in doors]
    for d, e in zip(doors, back, strict=True):
        assert (e.x, e.y, e.z) == (d.x, d.y, d.z)
        assert (e.exit_x, e.exit_y, e.exit_z, e.exit_angle) == (
            d.exit_x,
            d.exit_y,
            d.exit_z,
            d.heading_deg,
        )
    assert b"\r" not in path.read_bytes()


def test_district_lookup_takes_the_smallest_box() -> None:
    zones = [
        SimpleNamespace(id="z1", district="town", x1=-1000, y1=-1000, x2=1000, y2=1000),
        SimpleNamespace(id="z2", district="park", x1=-10, y1=-10, x2=10, y2=10),
    ]
    find = district_lookup(SimpleNamespace(zones=zones))  # type: ignore[no-untyped-call]
    assert find(0.0, 0.0) == "park"
    assert find(500.0, 0.0) == "town"
    assert find(5000.0, 0.0) is None
    assert district_lookup(None) is None  # type: ignore[no-untyped-call]


# The hand choice through the override log ---------------------------------------------

RULES = parse_service_rules(
    """
scale reference_density=10 min_density=0.5 max_density=2 stock_area_km2=1
service barber label="Barber" stock=2 min=1 max=3 spacing=0 entry=door
rule barber real 1.0 shop=hairdresser
""",
    "test",
)


def barber_map(library: Library) -> str:
    buildings = [make_building(f"b:{k}", 100.0 * k, 10.0, 12.0, 10.0, "retail") for k in range(3)]
    places = [
        place(f"osm:node/{k}", 100.0 * k + 5, 15.0, {"shop": "hairdresser"}) for k in range(3)
    ]
    return write_layer(
        library, find_candidates(places, buildings, street(), RULES, (-3000.0, 3000.0))
    )


def barber_picks(ctx: EngineContext, map_id: str) -> dict[str, str | None]:
    sel = REGISTRY.call(ctx, "get_service_selection", {"map_id": map_id, "service": "barber"})
    return {p["id"]: p["variant"] for p in sel["services"][0]["picks"]}


def test_a_variant_chosen_by_hand_is_kept(ctx: EngineContext, library: Library) -> None:
    map_id = barber_map(library)
    before = barber_picks(ctx, map_id)
    assert before and set(before.values()) == {None}
    cid = sorted(before)[0]
    out = REGISTRY.call(
        ctx, "choose_service_spot", {"map_id": map_id, "candidate_id": cid, "variant": "barber3"}
    )
    assert out["variant"] == "barber3"
    assert barber_picks(ctx, map_id)[cid] == "barber3"
    # Choosing again without a variant keeps it; a move keeps it too.
    REGISTRY.call(ctx, "choose_service_spot", {"map_id": map_id, "candidate_id": cid})
    REGISTRY.call(
        ctx, "move_service_spot", {"map_id": map_id, "candidate_id": cid, "heading_deg": 90.0}
    )
    assert barber_picks(ctx, map_id)[cid] == "barber3"
    # Clearing the choice gives the spread back.
    REGISTRY.call(ctx, "clear_service_choice", {"map_id": map_id, "spot_id": cid})
    assert barber_picks(ctx, map_id)[cid] is None

    added = REGISTRY.call(
        ctx,
        "add_service_spot",
        {"map_id": map_id, "service": "barber", "x": 50.0, "y": 30.0, "variant": "barber2"},
    )
    assert barber_picks(ctx, map_id)[added["spot_id"]] == "barber2"

    for bad in (
        {"candidate_id": cid, "variant": "barber9"},
        {"candidate_id": cid, "variant": "barber2", "chosen": False},
    ):
        with pytest.raises(EngineError):
            REGISTRY.call(ctx, "choose_service_spot", {"map_id": map_id, **bad})
    with pytest.raises(EngineError):
        REGISTRY.call(
            ctx,
            "add_service_spot",
            {"map_id": map_id, "service": "barber", "x": 0.0, "y": 0.0, "variant": "tatto2"},
        )
