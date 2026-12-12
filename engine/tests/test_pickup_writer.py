"""The pickup game writer: the items file, the script commands (round trip through
main.scm), and the plan on a synthetic built world (heights per surface, tags on built
walls, stunt jumps re-flown with a ramp off the road, hidden vehicles within the car
generator budget, limits reported, nothing dropped silently). Synthetic data only."""

from __future__ import annotations

import math
import struct
from typing import Any

import numpy as np
import pytest

from saearth.generate.pickup_candidates import PickupCandidate
from saearth.generate.pickup_items import (
    PickupItemsError,
    load_pickup_items,
    parse_pickup_items,
    weighted_choice,
)
from saearth.generate.pickup_rules import parse_pickup_rules
from saearth.generate.pickup_selection import KindSelection, PickupPick, PickupSelection
from saearth.generate.pickup_sites import Site
from saearth.generate.pickup_writer import (
    JUMP_SPEEDS,
    LIFT_M,
    BuildWorld,
    plan_pickup_world,
)
from saearth.model.buildings import Building, ring_centroid, signed_area
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.pickups import (
    MAX_PICKUPS,
    OP_ADD_STUNT_JUMP,
    OP_CREATE_PICKUP,
    OP_CREATE_PICKUP_WITH_AMMO,
    Collectible,
    PickupScript,
    ScriptPickup,
    StuntJump,
    read_pickup_script,
    round_floats,
)
from saearth.writers.ipl import IplInst, parse_ipl, quaternion_from_heading, write_ipl

START = (10.0, 20.0, 30.0)

RULES = parse_pickup_rules(
    """
scale stock_area_km2=1
kind oyster label="Oyster" family=collectible stock=4 max=4 spacing=20
kind horseshoe label="Horseshoe" family=collectible stock=4 max=4 spacing=20
kind snapshot label="Snapshot" family=collectible stock=4 max=4 spacing=20 float=3
kind spray_tag label="Spray tag" family=collectible stock=4 max=4 spacing=20
kind stunt_jump label="Jump" family=stunt_jump stock=2 max=2 spacing=20
kind body_armour label="Armour" family=pickup stock=4 max=4 spacing=20
kind weapon_pistol label="Pistol" family=pickup stock=4 max=4 spacing=20 variant=pistol
kind vehicle_land label="Vehicle" family=vehicle stock=4 max=4 spacing=20
kind vehicle_boat label="Boat" family=vehicle stock=4 max=4 spacing=20
rule oyster 1 site=underwater
rule horseshoe 1 site=roof|park
rule snapshot 1 site=landmark
rule spray_tag 1 site=wall
rule stunt_jump 1 site=jump
rule body_armour 1 site=building_back
rule weapon_pistol 1 site=alley
rule vehicle_land 1 site=rail_yard
rule vehicle_boat 1 site=shore
""",
    "test",
)
KINDS = {k.id: k for k in RULES.kinds}
ITEMS = parse_pickup_items(
    """
item body_armour model=1242
variant pistol colt45 model=346 ammo=35 weight=8
variant pistol deagle model=348 ammo=30 weight=5
tag tag_front id=1524 weight=1
tag_face -x
tag_height 1.6
ramp ramp_bot id=2939 length=5.66 lip=2.47 width=6.0
vehicle vehicle_land quad model=471 weight=1
vehicle vehicle_boat squalo model=446 weight=1
""",
    "test-items",
)


# --- the script commands -----------------------------------------------------------


def sample_script() -> PickupScript:
    return PickupScript(
        (
            ScriptPickup(346, 100.5, -20.25, 15.0, ammo=35),
            ScriptPickup(1242, -3000.0, 2999.0, 4.5),
        ),
        (
            Collectible("snapshot", 1.0, 2.0, 3.0),
            Collectible("horseshoe", 4.0, 5.0, 6.0),
            Collectible("oyster", 7.0, 8.0, -9.0),
        ),
        (
            StuntJump(
                (1.0, 2.0, 3.0),
                (2.5, 3.0, 2.0),
                (40.0, 50.0, 6.0),
                (12.0, 8.0, 7.0),
                (20.0, 30.0, 25.0),
                500,
            ),
        ),
    )


def test_script_round_trip_through_main_scm() -> None:
    script = sample_script()
    data = build_minimal_scm(START, pickups=script)
    back = read_pickup_script(data)
    assert back == script
    # The commands carry the layouts the stock script uses: 032B with ammo for a
    # weapon, 0213 for an item, fifteen floats and an int for a jump.
    assert struct.pack("<H", OP_CREATE_PICKUP_WITH_AMMO) + b"\x05" + struct.pack("<h", 346) in data
    assert struct.pack("<H", OP_CREATE_PICKUP) + b"\x05" + struct.pack("<h", 1242) in data
    assert struct.pack("<H", OP_ADD_STUNT_JUMP) + b"\x06" in data


def test_script_is_unchanged_without_pickups() -> None:
    assert build_minimal_scm(START) == build_minimal_scm(START, pickups=None)
    with_empty = build_minimal_scm(START, pickups=PickupScript())
    assert with_empty == build_minimal_scm(START)


def test_script_limits_and_values() -> None:
    too_many = PickupScript(
        tuple(ScriptPickup(1242, 0.0, 0.0, 0.0) for _ in range(MAX_PICKUPS + 1))
    )
    with pytest.raises(ValueError, match="620"):
        build_minimal_scm(START, pickups=too_many)
    for bad in (
        PickupScript((ScriptPickup(0, 0.0, 0.0, 0.0),)),
        PickupScript((ScriptPickup(1242, 5000.0, 0.0, 0.0),)),
        PickupScript((), (Collectible("pearl", 0.0, 0.0, 0.0),)),
        PickupScript((), (), (StuntJump((0, 0, 0), (0, 1, 1), (0, 0, 0), (1, 1, 1), (0, 0, 0)),)),
    ):
        with pytest.raises(ValueError):
            bad.validate()


def test_floats_as_stored() -> None:
    assert round_floats([0.1]) != (0.1,)
    assert math.isclose(round_floats([0.1])[0], 0.1, rel_tol=1e-6)


# --- the items file ------------------------------------------------------------------


def test_shipped_items_load() -> None:
    items = load_pickup_items()
    assert items.items["body_armour"].model_id == 1242
    assert items.items["police_bribe"].model_id == 1247
    assert {i.name for i in items.variants["pistol"]} == {"colt45", "silenced", "desert_eagle"}
    assert sum(t.weight for t in items.tags) == 100  # the stock map's tags
    assert items.ramp is not None and items.ramp.model_id == 2939
    assert all(400 <= v.model_id <= 611 for g in items.vehicles.values() for v in g)


def test_items_errors_and_choice() -> None:
    with pytest.raises(PickupItemsError):
        parse_pickup_items("item armour")
    with pytest.raises(PickupItemsError):
        parse_pickup_items("vehicle vehicle_land tank model=12 weight=1")
    with pytest.raises(PickupItemsError):
        parse_pickup_items("bogus line")
    opts = ITEMS.variants["pistol"]
    picks = [weighted_choice(opts, f"k{i}") for i in range(400)]
    assert picks == [weighted_choice(opts, f"k{i}") for i in range(400)]
    share = picks.count(0) / len(picks)
    assert 0.5 < share < 0.75  # weight 8 of 13


# --- the plan on a synthetic built world -------------------------------------------


def box(bid: str, x: float, y: float, w: float, h: float) -> Building:
    ring = np.array([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], dtype=np.float64)
    if signed_area(ring) < 0:
        ring = ring[::-1].copy()
    return Building(
        id=bid,
        kind="building",
        outer=ring,
        holes=(),
        type_class="house",
        building_tag="house",
        area_m2=abs(signed_area(ring)),
        centroid=ring_centroid(ring),
        height_m=6.0,
    )


def road_graph() -> RoadGraph:
    """A street along y = 0 from x = -400 to 100 (a dead end at x = 100), 8 m wide."""
    nodes = (RoadNode("a", -400.0, 0.0), RoadNode("b", 100.0, 0.0))
    e = RoadEdge(
        id="osm:way/1#0",
        start="a",
        end="b",
        points=((-400.0, 0.0), (100.0, 0.0)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
        source_id="osm:way/1",
    )
    return RoadGraph(nodes, (e,))


def world(**kw: Any) -> BuildWorld:
    """Flat ground at z 10 except a 4 m deep pond at x in 300..400, y in -50..50 (level
    10), and ground falling 0.3 m per metre beyond x = 150 (a drop for the jump).
    Road and deck: a 1 m bridge deck at 8 m over the ground at x in -100..-80, the
    street's own top elsewhere on it."""

    def ground(x: float, y: float) -> float:
        if 300.0 <= x <= 400.0 and -50.0 <= y <= 50.0:
            return 6.0
        return 10.0 - max(0.0, x - 150.0) * 0.3 if x < 250.0 else -20.0

    def surface(x: float, y: float) -> float:
        if -100.0 <= x <= -80.0 and abs(y - 200.0) < 4.0:
            return 18.0
        if abs(y) <= 4.0 and -400.0 <= x <= 100.0:
            return 10.1
        return math.nan

    def water(x: float, y: float) -> float:
        return 10.0 if 300.0 <= x <= 400.0 and -50.0 <= y <= 50.0 else math.nan

    base: dict[str, Any] = {
        "ground": ground,
        "surface": surface,
        "water": water,
        "buildings": (box("b:1", -200.0, 20.0, 20.0, 10.0),),
        "roof_z": {"b:1": 16.0},
        "roads": road_graph(),
        "extent": (-1000.0, 1000.0),
        "edge_m": 60.0,
    }
    base.update(kw)
    return BuildWorld(**base)


def site(sid: str, typ: str, x: float, y: float, surface: str, **kw: Any) -> Site:
    return Site(sid, typ, x, y, kw.pop("heading", None), surface, 0.0, "on_foot", 0, {}, **kw)


def pick(kind: str, s: Site, origin: str = "default", difficulty: int = 2) -> PickupPick:
    cand = PickupCandidate(f"{kind}/{s.id}", kind, s, 1.0, difficulty, (), "")
    return PickupPick(cand.id, kind, origin, s.x, s.y, s.heading_deg, 1.0, difficulty, cand)


def selection(picks: list[PickupPick]) -> PickupSelection:
    by_kind: dict[str, list[PickupPick]] = {}
    for p in picks:
        by_kind.setdefault(p.kind, []).append(p)
    return PickupSelection(
        tuple(
            KindSelection(k, len(by_kind.get(k.id, ())), tuple(by_kind.get(k.id, ())), 9)
            for k in RULES.kinds
        ),
        (),
    )


def jump_site(x: float = 100.0, heading: float = 270.0, trigger: str = "dead_end") -> Site:
    return site(
        "jump:a",
        "jump",
        x,
        0.0,
        "road",
        heading=heading,
        jump={
            "takeoff": [x, 0.0],
            "heading_deg": heading,
            "run_up_start": [x - 60.0, 0.0],
            "landing": [x + 50.0, 0.0],
            "trigger": trigger,
        },
    )


def test_heights_follow_the_built_surfaces() -> None:
    picks = [
        pick("horseshoe", site("ground:a", "park", -300.0, 100.0, "ground")),
        pick("horseshoe", site("roof:b:1", "roof", -190.0, 25.0, "roof")),
        pick("oyster", site("underwater:a", "underwater", 350.0, 0.0, "underwater")),
        pick("snapshot", site("landmark:x", "landmark", -300.0, -100.0, "ground")),
        pick("body_armour", site("back:a", "building_back", -50.0, 2.0, "road")),
    ]
    pw = plan_pickup_world(selection(picks), ITEMS, world())
    z = {p.pick_id: p.z for p in pw.placed}
    assert z["horseshoe/ground:a"] == pytest.approx(10.0 + LIFT_M)
    assert z["horseshoe/roof:b:1"] == pytest.approx(16.0 + LIFT_M)
    assert z["oyster/underwater:a"] == pytest.approx(6.5)  # on the bed, under the surface
    assert z["snapshot/landmark:x"] == pytest.approx(10.0 + LIFT_M + 3.0)
    assert z["body_armour/back:a"] == pytest.approx(10.1 + LIFT_M)  # the street's top
    kinds = [c.kind for c in pw.script.collectibles]
    assert kinds == ["oyster", "horseshoe", "horseshoe", "snapshot"]  # kind order
    assert pw.script.pickups[0].model_id == 1242
    assert not pw.dropped


def test_picks_without_their_surface_are_dropped_with_a_finding() -> None:
    picks = [
        pick("horseshoe", site("roof:gone", "roof", -500.0, 300.0, "roof")),
        pick("oyster", site("underwater:dry", "underwater", -500.0, -300.0, "underwater")),
        pick("horseshoe", site("ground:inside", "park", -190.0, 25.0, "ground")),
        pick("horseshoe", site("ground:edge", "park", 960.0, 0.0, "ground")),
    ]
    pw = plan_pickup_world(selection(picks), ITEMS, world())
    assert not pw.placed
    reasons = {d.pick_id: d.reason for d in pw.dropped}
    assert "no built building" in reasons["horseshoe/roof:gone"]
    assert "no built water" in reasons["oyster/underwater:dry"]
    assert "inside a built building" in reasons["horseshoe/ground:inside"]
    assert "outside" in reasons["horseshoe/ground:edge"]
    found = pw.findings()
    assert len(found) == 4 and all(f.kind == "pickup_not_written" for f in found)
    fix = found[0].fixes[0].edits[0]
    assert (fix.layer, fix.props) == ("pickups", {"state": "rejected"})


def test_tag_on_the_nearest_built_wall_facing_out() -> None:
    # 3 m south of the building's south wall (y = 20), facing south.
    p = pick("spray_tag", site("wall:b:1", "wall", -190.0, 17.0, "wall", heading=180.0))
    pw = plan_pickup_world(selection([p]), ITEMS, world())
    (tag,) = pw.tags
    assert tag.model == "tag_front" and tag.model_id == 1524
    assert tag.y == pytest.approx(20.0 - 0.02)
    assert tag.facing_deg == pytest.approx(180.0)  # south, game heading
    assert tag.z == pytest.approx(10.0 + 1.6)
    # The model faces its -X axis: turned so -X points south, i.e. +X north (90 deg).
    assert tag.rotation_deg == pytest.approx(90.0)
    (inst,) = pw.insts()
    assert inst[:2] == (1524, "tag_front")


def test_tag_without_a_wall_is_dropped() -> None:
    p = pick("spray_tag", site("wall:none", "under_bridge", 500.0, 500.0, "under_deck"))
    pw = plan_pickup_world(selection([p]), ITEMS, world())
    assert not pw.tags and "no built wall" in pw.dropped[0].reason


def test_tag_never_goes_on_a_roof_on_posts_or_a_raised_part() -> None:
    # Report 96 (docs/spikes/47): a park shelter (a roof on posts) has no wall, so a tag
    # on its outline floated in the air. Only the shelter is near: the tag is dropped.
    from dataclasses import replace

    shelter = replace(box("shelter", -200.0, 20.0, 20.0, 10.0), roof="slab")
    raised = replace(box("raised", -200.0, 20.0, 20.0, 10.0), tag_min_height_m=3.0)
    for b in (shelter, raised):
        p = pick("spray_tag", site("wall:b:1", "wall", -190.0, 17.0, "wall", heading=180.0))
        pw = plan_pickup_world(selection([p]), ITEMS, world(buildings=(b,)))
        assert not pw.tags and "no built wall" in pw.dropped[0].reason, b.id
    # With a real building behind the shelter the tag goes on the building's wall.
    house = box("house", -200.0, 12.0, 20.0, 3.0)
    p = pick("spray_tag", site("wall:b:1", "wall", -190.0, 17.0, "wall", heading=180.0))
    pw = plan_pickup_world(selection([p]), ITEMS, world(buildings=(shelter, house)))
    (tag,) = pw.tags
    assert tag.y == pytest.approx(15.0 + 0.02)  # the house's north wall, facing north


def test_jump_gets_a_ramp_off_the_road_and_boxes_from_the_flight() -> None:
    # Dead end at x = 100 heading east (game heading 270), the ground drops past 150.
    pw = plan_pickup_world(selection([pick("stunt_jump", jump_site())]), ITEMS, world())
    assert not pw.dropped, pw.dropped
    (jp,) = pw.jumps
    rx, ry, rz = jp.ramp_xyz
    assert rx > 100.0 + 4.0 - 0.01 and ry == pytest.approx(0.0)  # past the road's end
    assert rz == pytest.approx(10.0)
    j = jp.jump
    lip = rx + 5.66
    assert j.start[0] == pytest.approx(lip + 3.0, abs=0.01)
    assert j.start[2] == pytest.approx(10.0 + 2.47 + 1.5, abs=0.01)
    # The landing box covers the slow and the fast flight.
    lo = j.landing[0] - j.landing_half[0]
    hi = j.landing[0] + j.landing_half[0]
    assert lo <= lip + jp.length_m[0] <= lip + jp.length_m[1] <= hi
    assert jp.length_m[0] < jp.length_m[1]
    assert j.reward == 500
    assert pw.script.jumps == (j,)
    ids = [i[0] for i in pw.insts()]
    assert ids == [2939]
    assert jp.heading_deg == pytest.approx(270.0)
    assert JUMP_SPEEDS[0] >= 20.0  # the game arms a jump only from 20 m/s


def test_crest_only_in_the_elevation_data_is_dropped() -> None:
    p = pick("stunt_jump", jump_site(x=-300.0, trigger="crest"))
    pw = plan_pickup_world(selection([p]), ITEMS, world())
    assert not pw.jumps and "only in the elevation data" in pw.dropped[0].reason


def test_jump_into_a_building_is_dropped() -> None:
    # Heading west (90) from x = -150: the building at x -200..-180 is in the way
    # only if the flight passes it; put one right across the line.
    blocker = box("b:2", -190.0, -10.0, 10.0, 20.0)
    w = world(buildings=(blocker,), roof_z={"b:2": 30.0})
    p = pick("stunt_jump", jump_site(x=-150.0, heading=90.0))
    pw = plan_pickup_world(selection([p]), ITEMS, w)
    assert not pw.jumps
    assert pw.dropped[0].reason in (
        "a built building in the flight path",
        "no room for the ramp off the carriageway on the take-off line",
    )


def test_weapons_vehicles_budget_and_limits() -> None:
    picks = [
        pick("weapon_pistol", site(f"alley:{i}", "alley", -300.0 + 20 * i, 60.0, "ground"))
        for i in range(4)
    ]
    picks += [
        pick("vehicle_land", site(f"yard:{i}", "rail_yard", -300.0 + 30 * i, 150.0, "ground"))
        for i in range(3)
    ]
    picks.append(pick("vehicle_boat", site("shore:a", "shore", 296.0, 0.0, "ground")))
    pw = plan_pickup_world(selection(picks), ITEMS, world(), car_generator_budget=2, seed=7)
    models = {p.model_id for p in pw.script.pickups}
    assert models <= {346, 348}
    assert all(p.ammo in (35, 30) for p in pw.script.pickups)
    assert len(pw.vehicles) == 2
    budget = [d for d in pw.dropped if "car generator" in d.reason]
    assert len(budget) == 2  # the third land vehicle and the boat
    assert any("car generators" in n for n in pw.limits)
    assert any(f.kind == "pickup_limit" for f in pw.findings())
    again = plan_pickup_world(selection(picks), ITEMS, world(), car_generator_budget=2, seed=7)
    assert again == pw  # deterministic


def test_boat_goes_on_built_water() -> None:
    p = pick("vehicle_boat", site("shore:a", "shore", 296.0, 0.0, "ground"))
    pw = plan_pickup_world(selection([p]), ITEMS, world())
    (v,) = pw.vehicles
    assert v.model_id == 446 and v.z == pytest.approx(10.0) and 300.0 <= v.x <= 400.0


def test_enabled_kinds_and_places() -> None:
    picks = [
        pick("horseshoe", site("ground:a", "park", -300.0, 100.0, "ground")),
        pick("oyster", site("underwater:a", "underwater", 350.0, 0.0, "underwater")),
        pick("spray_tag", site("wall:b:1", "wall", -190.0, 17.0, "wall", heading=180.0)),
        pick("stunt_jump", jump_site()),
    ]
    pw = plan_pickup_world(selection(picks), ITEMS, world(), enabled={"horseshoe", "oyster"})
    assert {p.kind for p in pw.placed} == {"horseshoe", "oyster"}
    assert not pw.tags and not pw.jumps
    assert pw.counts == {"horseshoe": (1, 1), "oyster": (1, 1)}
    names = [line.split()[0] for line in pw.places]
    assert names == ["pickup_oyster", "pickup_horseshoe"]
    oyster = pw.places[0].split()
    assert float(oyster[3]) == pytest.approx(10.2)  # on the water surface
    full = plan_pickup_world(selection(picks), ITEMS, world())
    by_name = {line.split()[0]: line.split() for line in full.places}
    assert by_name["pickup_stunt_jump"][1:4] == ["40.0", "0.0", "ground"]  # the run-up
    tag = by_name["pickup_spray_tag"]
    assert float(tag[2]) == pytest.approx(17.0, abs=0.1) and tag[4] == "0"  # facing north


def test_tag_and_ramp_insts_round_trip(tmp_path: Any) -> None:
    picks = [
        pick("spray_tag", site("wall:b:1", "wall", -190.0, 17.0, "wall", heading=180.0)),
        pick("stunt_jump", jump_site()),
    ]
    pw = plan_pickup_world(selection(picks), ITEMS, world())
    insts = [
        IplInst(mid, name, 0, x, y, z, *quaternion_from_heading(rot))
        for mid, name, x, y, z, rot in pw.insts()
    ]
    path = tmp_path / "pickups.ipl"
    write_ipl(insts, path)
    back = [i for i in parse_ipl(path) if isinstance(i, IplInst)]
    assert len(back) == len(insts)
    assert [(i.id, i.model, i.x, i.y, i.z) for i in back] == [
        (i.id, i.model, i.x, i.y, i.z) for i in insts
    ]
    for got, want in zip(back, insts, strict=True):
        assert isinstance(got, IplInst)
        assert (got.qx, got.qy, got.qz, got.qw) == pytest.approx(
            (want.qx, want.qy, want.qz, want.qw)
        )


def test_under_deck_pick_lies_on_the_ground_and_its_place_is_beside_the_deck() -> None:
    p = pick("horseshoe", site("under_bridge:a", "under_bridge", -90.0, 200.0, "under_deck"))
    pw = plan_pickup_world(selection([p]), ITEMS, world())
    (placed,) = pw.placed
    assert placed.z == pytest.approx(10.0 + LIFT_M)  # the ground, not the deck at 18
    (line,) = pw.places
    _, x, y, z, _ = line.split()
    assert z == "ground"
    assert not (-100.0 <= float(x) <= -80.0 and abs(float(y) - 200.0) < 4.0)


def test_a_hidden_boat_needs_depth_under_its_whole_hull() -> None:
    """The pond's centre line alone is deep (a slot 6 m wide); the old test read the
    centre only and put a boat there, on a bed 0.3 m under the surface."""

    def ground(x: float, y: float) -> float:
        if 300.0 <= x <= 400.0 and -50.0 <= y <= 50.0:
            return 6.0 if abs(y) <= 3.0 else 9.7
        return 10.0

    p = pick("vehicle_boat", site("shore:a", "shore", 296.0, 0.0, "ground"))
    pw = plan_pickup_world(selection([p]), ITEMS, world(ground=ground))
    assert not pw.vehicles
    (d,) = pw.dropped
    assert "under the whole hull" in d.reason
    # The same pick on the deep pond is placed, the hull afloat everywhere.
    ok = plan_pickup_world(selection([p]), ITEMS, world())
    (v,) = ok.vehicles
    assert 300.0 + 8.0 <= v.x <= 400.0 - 8.0 and abs(v.y) <= 50.0 - 8.0
