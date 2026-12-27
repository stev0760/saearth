"""No two service doors on one point (validation 2026-12-26: a 24/7 under a fuel
canopy took its door on the building beside it, which already had a Burger Shot's door,
and the 24/7 could not be entered). The later pick in the services' order gets no door,
says whose door is there, and gives way to the next-ranked candidate of its service.
Synthetic data only, invented names."""

from __future__ import annotations

import dataclasses

from saearth.generate.poi_selection import Pick, replace_unenterable
from saearth.generate.restarts import DoorFinder
from saearth.generate.shop_doors import (
    DOOR_GAP_M,
    claim_entrances,
    clash_why,
    door_clash,
    door_overlaps,
    entrance_spot,
    parse_door_table,
    plan_garages,
    plan_shop_doors,
    taken_doors,
)
from test_restarts import flat, make, pick, street
from test_shop_entrances import cand, selection

TABLE = parse_door_table(
    "door food FDBURG sprite=10\ndoor store X7_11S\ndoor guns AMMUN1 sprite=6\n"
    "garage spray 5 sprite=63\n",
    "test",
)
LINKS = {"FDBURG", "X7_11S", "AMMUN1"}


def canopy(bid: str, x: float, y: float, w: float, h: float):  # type: ignore[no-untyped-def]
    """A roof on posts (a fuel canopy): no wall to hold a door."""
    return dataclasses.replace(make(bid, x, y, w, h), roof="slab")


def test_a_door_moved_off_a_roof_onto_a_building_with_a_door_is_refused() -> None:
    shop = make("S", -10, 20, 20, 15)
    roof = canopy("R", 20, 20, 12, 10)
    picks = [pick("food", "f1", 0, 27, "S"), pick("store", "s1", 26, 25, "R")]
    finder = DoorFinder([shop, roof], street())
    # Each alone gets the same door on the shop's front (the finder's roof rule).
    a, _, _ = entrance_spot(finder, picks[0])
    b, _, note = entrance_spot(finder, picks[1])
    assert a is not None and b is not None and a.marker == b.marker
    assert note is not None and "roof on posts" in note
    # Together: the first in the services' order keeps it, the other is told why.
    doors, notes = plan_shop_doors(picks, [shop, roof], street(), flat, TABLE, LINKS)
    assert [d.pick_id for d in doors] == ["food/f1"]
    assert f"store/s1: {clash_why('food/f1', 0.0)}" in notes
    # The order decides, not the service: the store first keeps the door.
    doors, _ = plan_shop_doors(picks[::-1], [shop, roof], street(), flat, TABLE, LINKS)
    assert [d.pick_id for d in doors] == ["store/s1"]


def test_two_picks_in_one_building_share_no_door() -> None:
    b = make("B", -10, 20, 20, 15)
    picks = [pick("food", "f1", -5, 27, "B"), pick("guns", "g1", 5, 27, "B")]
    doors, notes = plan_shop_doors(picks, [b], street(), flat, TABLE, LINKS)
    assert [d.pick_id for d in doors] == ["food/f1"]
    assert any(n.startswith("guns/g1: its door would stand") for n in notes)
    assert door_overlaps(doors, ()) == []


def test_doors_far_enough_apart_are_both_kept() -> None:
    a = make("A", -40, 20, 20, 15)
    b = make("B", 10, 20, 20, 15)
    picks = [pick("food", "f1", -30, 27, "A"), pick("store", "s1", 20, 27, "B")]
    doors, notes = plan_shop_doors(picks, [a, b], street(), flat, TABLE, LINKS)
    assert [d.pick_id for d in doors] == ["food/f1", "store/s1"] and notes == ()


def test_the_clash_test_covers_markers_and_exits() -> None:
    b = make("B", -10, 20, 20, 15)
    finder = DoorFinder([b], street())
    spot, _, _ = entrance_spot(finder, pick("food", "f1", 0, 27, "B"))
    assert spot is not None
    assert door_clash(spot, []) is None
    assert door_clash(spot, [("x", spot)]) == ("x", 0.0)
    mx, my = spot.marker
    near = dataclasses.replace(spot, marker=(mx + DOOR_GAP_M - 0.1, my), exit=(mx + 2.9, my - 3))
    far = dataclasses.replace(spot, marker=(mx + DOOR_GAP_M + 0.1, my), exit=(mx + 3.1, my - 3))
    assert door_clash(spot, [("near", near)]) is not None
    assert door_clash(spot, [("far", far)]) is None
    # Far apart, but leaving the other door would put the player on this marker.
    onto = dataclasses.replace(spot, marker=(mx, my - 5.0), exit=(mx, my - 0.5))
    assert door_clash(spot, [("onto", onto)]) is not None


def test_a_refused_pick_takes_no_room_and_claims_follow_the_order() -> None:
    b = make("B", -10, 20, 20, 15)
    tight = make("T", 30, 5.5, 20, 15)  # no room in front: no door of its own
    finder = DoorFinder([b, tight], street())
    picks = [
        pick("guns", "g0", 40, 12, "T"),
        pick("food", "f1", 0, 27, "B"),
        pick("store", "s1", 0, 27, "B"),
    ]
    claims = claim_entrances(finder, picks, lambda p: True)
    assert claims["guns/g0"][0] is None and "too little room" in (claims["guns/g0"][1] or "")
    assert claims["food/f1"][0] is not None
    assert claims["store/s1"][0] is None
    assert [pid for pid, _ in taken_doors(claims)] == ["food/f1"]


def test_the_later_pick_gives_way_to_its_next_ranked_candidate() -> None:
    """As the build settles entrances: the guns pick stands under a canopy beside the
    bar, its door would be the bar's, so it is replaced by the next-ranked guns
    candidate that has a door of its own (g5, picked too, keeps its own)."""
    buildings = [
        make("B2", -10, 20, 20, 15),
        canopy("R", 20, 20, 12, 10),
        make("B5", 390, 20, 20, 15),
        make("B6", -410, 20, 20, 15),
    ]
    candidates = {
        "bar": (cand("bar", "b1", "B2", 0, 9.0),),
        "guns": (
            cand("guns", "g1", "R", 26, 9.0),
            cand("guns", "g5", "B5", 400, 5.0),
            cand("guns", "g6", "B6", -400, 4.0),
        ),
    }
    table = parse_door_table("door bar FDBURG\ndoor guns AMMUN1\n", "test")
    finder = DoorFinder(buildings, street())
    base = selection(candidates)
    picks: list[Pick] = [p for s in base.services for p in s.picks]
    assert [p.id for p in picks] == ["bar/b1", "guns/g1", "guns/g5"]
    claims = claim_entrances(finder, picks, lambda p: table.door_for(p.service, None) is not None)
    taken = taken_doors(claims)

    def why_not(p: Pick) -> str | None:
        if p.id in claims:
            spot, why, _ = claims[p.id]
        else:
            spot, why, _ = entrance_spot(finder, p)
            clash = door_clash(spot, taken) if spot is not None else None
            if clash is not None:
                spot, why = None, clash_why(*clash)
        return None if spot is not None else why

    new, found = replace_unenterable(base, why_not, ["guns"])
    (r,) = found
    assert r.old.id == "guns/g1" and r.new is not None and r.new.id == "guns/g6"
    assert "door of bar/b1" in r.why
    final = [p for s in new.services for p in s.picks]
    doors, notes = plan_shop_doors(final, buildings, street(), flat, table, LINKS | {"FDBURG"})
    assert [d.pick_id for d in doors] == ["bar/b1", "guns/g6", "guns/g5"] and notes == ()


def test_overlaps_left_in_a_final_plan_are_reported() -> None:
    b = make("B", -10, 20, 20, 15)
    finder = DoorFinder([b], street())
    spot, _, _ = entrance_spot(finder, pick("food", "f1", 0, 27, "B"))
    assert spot is not None
    doors, _ = plan_shop_doors([pick("food", "f1", 0, 27, "B")], [b], street(), flat, TABLE, LINKS)
    stacked = (*doors, dataclasses.replace(doors[0], pick_id="store/s1", marker="X7_11S"))
    assert door_overlaps(stacked, ()) == [
        "store/s1: its door marker stands 0.0 m from the door marker of food/f1; the two overlap"
    ]
    # A garage box in front of the same door covers the marker.
    garages, _ = plan_garages([pick("spray", "p1", 0, 27, "B")], [b], street(), flat, TABLE)
    assert door_overlaps(doors, garages) == [
        "food/f1: its door marker stands inside the drive-in box of the garage of spray/p1"
    ]
    # A garage on another building leaves the door alone.
    other = make("O", 60, 20, 20, 15)
    garages, _ = plan_garages([pick("spray", "p2", 70, 27, "O")], [other], street(), flat, TABLE)
    assert door_overlaps(doors, garages) == []
