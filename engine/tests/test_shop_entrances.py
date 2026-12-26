"""A game shop only where the player can walk in (owner, 2026-11-29 and 2026-12-02): a
picked shop that cannot get an entrance gives way to the next-ranked candidate of its
service that can; a shop picked by hand is kept and reported; a pick left without an
entrance keeps the business's own front. Synthetic data only, invented names."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from saearth.build.glue.bizfronts import BusinessPlan, business_sites
from saearth.generate.business import parse_business_styles, parse_front_table
from saearth.generate.poi_candidates import Candidate
from saearth.generate.poi_rules import Scale, ServiceDef
from saearth.generate.poi_selection import (
    Pick,
    Selection,
    replace_unenterable,
    select_spots,
    swap_picks,
)
from saearth.generate.restarts import DoorFinder
from saearth.generate.shop_doors import entrance_spot, parse_door_table, plan_shop_doors
from saearth.model.buildings import Building
from test_restarts import flat, make, street

TABLE = parse_door_table("door guns AMMUN1 sprite=6\n", "test")
SERVICES = (
    ServiceDef("bar", "Bar", 1, 1, 1, 300.0, "marker", None, 0),
    ServiceDef("guns", "Guns", 2, 2, 2, 300.0, "door", None, 1),
)


def shop(bid: str, x: float, *, room: bool) -> Building:
    """A shop north of the street along y = 0: its front wall 20 m from the centre line
    (room for an entrance) or 5.5 m (0.5 m to the kerb line, too little room)."""
    return make(bid, x - 10, 20.0 if room else 5.5, 20, 15)


def cand(service: str, name: str, building: str, x: float, score: float) -> Candidate:
    return Candidate(
        id=f"{service}/{name}",
        service=service,
        feature=name,
        match="real",
        variant=None,
        score=score,
        reasons=(),
        x=x,
        y=27.0,
        building=building,
        door=None,
        name=None,
        sources=(),
        datasets=(),
        rule="",
    )


def world(*, g5_room: bool = True) -> tuple[list[Building], dict[str, tuple[Candidate, ...]]]:
    buildings = [
        shop("B1", -400, room=False),
        shop("B2", 0, room=True),
        shop("B3", -350, room=False),
        shop("B4", -300, room=True),
        shop("B5", 400, room=g5_room),
    ]
    candidates = {
        "bar": (cand("bar", "b1", "B4", -300, 9.0),),
        "guns": (
            cand("guns", "g1", "B1", -400, 9.0),  # picked, too little room
            cand("guns", "g2", "B2", 0, 8.0),  # picked, fine
            cand("guns", "g3", "B3", -350, 7.0),  # next, but no room either
            cand("guns", "g4", "B4", -300, 6.0),  # room, but the bar has its building
            cand("guns", "g5", "B5", 400, 5.0),  # room: the replacement
        ),
    }
    return buildings, candidates


def selection(candidates, overrides=None) -> Selection:  # type: ignore[no-untyped-def]
    return select_spots(SERVICES, candidates, Scale(), 36.0, 100, overrides, rules=None)


def door_test(buildings: list[Building]):  # type: ignore[no-untyped-def]
    finder = DoorFinder(buildings, street())

    def why_not(p: Pick) -> str | None:
        if TABLE.door_for(p.service, p.variant) is None:
            return None
        spot, why, note = entrance_spot(finder, p)
        return None if spot is not None else (why or note or "no door")

    return why_not


def ids(sel: Selection, service: str) -> list[str]:
    return [p.id for s in sel.services if s.service.id == service for p in s.picks]


def test_a_pick_without_room_is_replaced_by_the_next_ranked_that_has_room() -> None:
    buildings, candidates = world()
    base = selection(candidates)
    assert ids(base, "guns") == ["guns/g1", "guns/g2"]
    assert ids(base, "bar") == ["bar/b1"]
    new, found = replace_unenterable(base, door_test(buildings), ["guns"])
    # g3 has no room either and g4's building is the bar's: g5 takes g1's place.
    assert ids(new, "guns") == ["guns/g5", "guns/g2"]
    assert ids(new, "bar") == ["bar/b1"]  # no other pick moves
    (r,) = found
    assert r.old.id == "guns/g1" and r.new is not None and r.new.id == "guns/g5"
    assert not r.by_hand and "too little room" in r.why
    assert r.new.note is not None and r.new.note.startswith("replaces guns/g1")
    # Every pick of the new selection gets its door with the shop doors' own test.
    picks = [p for s in new.services for p in s.picks if s.service.id == "guns"]
    doors, notes = plan_shop_doors(picks, buildings, street(), flat, TABLE, {"AMMUN1"})
    assert [d.pick_id for d in doors] == ["guns/g5", "guns/g2"] and notes == ()
    # Before: the same test leaves g1 without a door, for the reason the build logs.
    old = [p for s in base.services for p in s.picks if s.service.id == "guns"]
    doors, notes = plan_shop_doors(old, buildings, street(), flat, TABLE, {"AMMUN1"})
    assert [d.pick_id for d in doors] == ["guns/g2"]
    assert notes == (f"guns/g1: {r.why}",)


def test_a_shop_picked_by_hand_is_kept_and_reported() -> None:
    buildings, candidates = world()
    base = selection(candidates, {"guns/g1": {"state": "chosen"}})
    assert ids(base, "guns") == ["guns/g1", "guns/g2"]
    new, found = replace_unenterable(base, door_test(buildings), ["guns"])
    assert ids(new, "guns") == ["guns/g1", "guns/g2"]  # kept, nothing added
    (r,) = found
    assert r.by_hand and r.new is None and r.old.origin == "chosen"


def test_no_candidate_left_that_gets_an_entrance() -> None:
    buildings, candidates = world(g5_room=False)
    base = selection(candidates)
    new, found = replace_unenterable(base, door_test(buildings), ["guns"])
    assert ids(new, "guns") == ["guns/g2"]
    (r,) = found
    assert r.old.id == "guns/g1" and r.new is None and not r.by_hand


def test_only_the_listed_services_are_checked_and_all_fit_is_a_no_op() -> None:
    buildings, candidates = world()
    base = selection(candidates)
    same, found = replace_unenterable(base, door_test(buildings), ["bar"])
    assert same == base and found == ()
    same, found = replace_unenterable(base, lambda p: None)
    assert same == base and found == ()


def test_stored_replacements_apply_again() -> None:
    """A build that takes its world from the store applies the replacements by ID."""
    buildings, candidates = world()
    base = selection(candidates)
    new, found = replace_unenterable(base, door_test(buildings), ["guns"])
    swaps = {r.old.id: (r.new.id, r.why) for r in found if r.new is not None}
    again = swap_picks(base, swaps)
    assert [p.id for s in again.services for p in s.picks] == [
        p.id for s in new.services for p in s.picks
    ]
    assert [p.note for s in again.services for p in s.picks] == [
        p.note for s in new.services for p in s.picks
    ]
    # A swap whose candidate is gone leaves the pick.
    assert swap_picks(base, {"guns/g1": ("guns/gone", "x")}) == base


def test_a_pick_without_an_entrance_keeps_the_business_own_front() -> None:
    """No game brand front: a real match gets the front a matched shop that is not a
    pick gets (no door, own name), a substitute no business front at all."""
    table = parse_front_table("front guns kind=store sign=sign_g awning=40,40,40\n")
    styles = parse_business_styles("business store roof=flat build=16x13 sign=6 tint=yes\n")
    rule = table.front_for("guns", None)
    assert rule is not None
    buildings, candidates = world()
    real = Pick(
        "guns/g1", "guns", "chosen", -400, 27, None, "real", None, 9.0, candidates["guns"][0], None
    )
    sub_c = dataclasses.replace(candidates["guns"][1], match="substitute")
    sub = Pick("guns/g2", "guns", "chosen", 0, 27, None, "substitute", None, 8.0, sub_c, None)
    fine_c = candidates["guns"][4]
    fine = Pick("guns/g5", "guns", "default", 400, 27, None, "real", None, 5.0, fine_c, None)
    plan = BusinessPlan()  # type: ignore[no-untyped-call]
    plan.table, plan.styles = table, styles
    plan.resolved = [
        (real, rule, SimpleNamespace(building="B1")),
        (sub, rule, SimpleNamespace(building="B2")),
        (fine, rule, SimpleNamespace(building="B5")),
    ]
    plan.no_entrance = {"guns/g1": "kept", "guns/g2": "kept"}
    sites = {s.pick_id: s for s in business_sites(plan, buildings)}  # type: ignore[no-untyped-call]
    assert set(sites) == {"guns/g1", "guns/g5"}
    assert sites["guns/g1"].front_only and sites["guns/g1"].style.roof == "keep"
    assert not sites["guns/g1"].style.tint_walls
    assert not sites["guns/g5"].front_only and sites["guns/g5"].style.roof == "flat"


def test_a_door_on_a_car_park_front_has_room_straight_out_of_it() -> None:
    """A building whose decided front faces the car park behind it, not its nearest
    street: the room in front of its door is measured straight out of the door, to the
    first carriageway; with none within reach no street limits it, so the marker and the
    exit stand at their full distance (docs/spikes/102, the late change). The nearest
    street, behind the building, must not cut the room to nothing."""
    from saearth.generate.building_class import Front
    from saearth.generate.restarts import WIDE_REACH_M
    from saearth.generate.shop_doors import EXIT_OUT_M, MARKER_OUT_M
    from saearth.model.roadgraph import RoadGraph
    from test_restarts import pick

    b = make("h1", -10.0, 20.0, 20.0, 12.0)  # the street at y = 0 is behind it
    lot = {"h1": Front((0.0, 1.0), 0.5, "parking", "parking", 0)}
    p = pick("clothes_shop", "n1", 0.0, 26.0, "h1")
    finder = DoorFinder([b], street(), lot)
    assert "h1" in finder.off_street
    found, _ = finder.find(p)
    assert found is not None and found.how == "front"
    d = found.door
    assert d.heading_deg == 0.0 and d.y > 32.0
    assert d.edge_id == "" and d.distance_m == WIDE_REACH_M
    spot, why, _ = entrance_spot(finder, p)
    assert spot is not None, why
    assert spot.marker[1] == pytest.approx(32.0 + MARKER_OUT_M, abs=0.01)
    assert spot.exit[1] == pytest.approx(32.0 + EXIT_OUT_M, abs=0.01)

    # A carriageway straight out of the door limits the room: 46 m is its near edge.
    north = street(50.0)
    roads = RoadGraph(
        (*street().nodes, *(dataclasses.replace(n, id=n.id + "n") for n in north.nodes)),
        (
            *street().edges,
            dataclasses.replace(north.edges[0], id="e2", start="an", end="bn"),
        ),
    )
    found, _ = DoorFinder([b], roads, lot).find(p)
    assert found is not None
    assert found.door.edge_id == "e2"
    assert found.door.distance_m == pytest.approx(46.0 - found.door.y + 4.0, abs=0.5)
