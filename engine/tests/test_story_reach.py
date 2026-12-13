"""Missions that cannot break (docs/spikes/69): points out of buildings, a takeover held
to one zone box, markers off dead enemies, icons by kind, the save named after the
last mission passed."""

from __future__ import annotations

import copy
from types import SimpleNamespace
from typing import Any

from saearth.generate import story as gs
from saearth.generate.story_reach import Blockers
from saearth.scm import missions, walk
from saearth.scm import storymissions as sm
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

SQUARE = ("b:1", [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)])
"""A 40 m building with its street along the south side (y = -10)."""


def blockers() -> Blockers:
    return Blockers([SQUARE])


def test_inside_and_clearance() -> None:
    b = blockers()
    assert b.inside(20.0, 20.0) == "b:1"
    assert b.inside(20.0, -5.0) is None
    assert not b.clear(20.0, -1.0, 1.5)  # outside but against the wall
    assert b.clear(20.0, -2.0, 1.5)
    assert Blockers.from_json(b.to_json()).inside(20.0, 20.0) == "b:1"


def test_a_point_inside_walks_out_towards_its_street() -> None:
    b = blockers()
    street = lambda x, y: (20.0, -10.0)  # noqa: E731
    x, y = b.reach(20.0, 5.0, street) or (0.0, 0.0)
    assert x == 20.0 and -3.6 <= y <= -1.5  # just outside the south wall, facing the street
    assert b.reach(20.0, -5.0, street) == (20.0, -5.0)  # a clear point stays
    # No street known: the nearest clear point on rings round it.
    found = b.reach(38.0, 20.0, None)
    assert found is not None and b.clear(*found)


DOC: dict[str, Any] = {
    "id": "mission:shop_run",
    "number": 64,
    "title": "Shop Run",
    "template": "delivery",
    "contact": "contact:c1",
    "start": {"at": [20, -5], "heading": 180},
    "objectives": [
        {"type": "collect", "at": [60, 60], "text": "Get it."},
        {"type": "deliver", "at": [20, 20], "text": "Drop it."},
    ],
}


def test_the_check_names_points_inside_a_building() -> None:
    problems = sm.validate_mission(copy.deepcopy(DOC), check_refs=False, blockers=blockers())
    assert len(problems) == 1 and problems[0].startswith("objective 2 at:")
    assert "inside a building" in problems[0]
    assert sm.validate_mission(copy.deepcopy(DOC), check_refs=False) == []  # no footprints known
    # The contact beside the start counts too (2 m to the left of the way it faces).
    inside = copy.deepcopy(DOC)
    inside["objectives"] = inside["objectives"][:1]
    inside["start"] = {"at": [-1.0, 20.0], "heading": 180}  # the contact stands at x = 1, inside
    problems = sm.validate_mission(inside, check_refs=False, blockers=blockers())
    assert [p.split(":")[0] for p in problems] == ["the contact beside the start"]


def _town(blockers: Blockers | None) -> gs.StoryInputs:
    """Two places with doors whose markers land inside their own buildings, a street
    between them."""
    streets = tuple(gs.Street(float(x), -10.0, 90.0, "e1") for x in range(-600, 601, 25))
    places = (
        {"id": "story:a", "kind": "bar", "name": "Alpha", "door": [20.0, 1.0, 0.0],
         "position": [20.0, 20.0], "hosts": ["mission_start"]},
        {"id": "story:b", "kind": "bar", "name": "Beta", "door": [520.0, 1.0, 0.0],
         "position": [520.0, 20.0], "hosts": ["mission_start"]},
    )  # fmt: skip
    contacts = ({"id": "contact:a", "name": "Ann", "place": "story:a", "model": 15},)
    return gs.StoryInputs(
        map_id="town", places=places, contacts=contacts, zones=(), streets=streets,
        blockers=blockers,
    )  # fmt: skip


def test_generated_points_stay_out_of_buildings() -> None:
    b = Blockers([SQUARE, ("b:2", [(500.0, 0.0), (540.0, 0.0), (540.0, 40.0), (500.0, 40.0)])])
    loose = gs.generate_story(_town(None), "short")
    held = gs.generate_story(_town(b), "short")
    assert loose.missions and held.missions
    inside = [
        (w, p)
        for d in loose.missions.values()
        for w, p in sm.reach_points(d)
        if b.inside(*p) is not None
    ]
    assert inside  # the door markers 2.5 m out land inside the blocks (door facing in)
    for d in held.missions.values():
        assert sm.validate_mission(d, check_refs=False, blockers=b) == [], d


def _zones() -> tuple[gs.Zone, ...]:
    big = gs.Zone(
        "z:big", "d:1", "Big", "residential", (-500.0, -500.0, 500.0, 500.0), "ballas", 25
    )
    small = gs.Zone("z:small", "d:2", "Small", "residential", (-100.0, -100.0, 100.0, 100.0),
                    "ballas", 25)  # fmt: skip
    return (big, small)


def test_a_takeover_keeps_to_one_zone_box() -> None:
    streets = tuple(
        gs.Street(float(x), float(y), 90.0, f"e{y}")
        for y in (-300, -50, 50, 300)
        for x in range(-480, 481, 20)
    )
    inputs = gs.StoryInputs(
        map_id="ward", places=({"id": "story:h", "kind": "bar", "position": [0.0, -290.0]},),
        contacts=({"id": "contact:h", "name": "Hal", "place": "story:h", "model": 15},),
        zones=_zones(), streets=streets,
    )  # fmt: skip
    ctx = gs._Ctx(inputs, gs._Grid(streets), {})
    home = gs._Spot({"id": "story:h"}, 0.0, -290.0, 0.0)
    t = next(t for t in gs.templates()["templates"] if t["id"] == "takeover")
    found = gs._takeover(ctx, t, home, {"contact": ("Hal", "x")}, "k", 0)
    assert isinstance(found, dict)
    ob = found["objectives"][0]
    finder = sm.zone_finder(
        [SimpleNamespace(id=z.id, label=z.id.upper()[2:], x1=z.box[0], y1=z.box[1],
                         x2=z.box[2], y2=z.box[3]) for z in _zones()]
    )  # fmt: skip
    label = finder(*ob["at"])
    assert label is not None
    assert 3 <= len(ob["provokers_at"]) <= 4
    assert {finder(*q) for q in ob["provokers_at"]} == {label}


TAKEOVER = {
    "type": "take_over_zone",
    "at": [5, 5],
    "gang": "ballas",
    "provokers_at": [[10, 10], [20, 10], [10, 20]],
    "text": "Take it.",
}


def _compiled(d: dict[str, Any], **kw: Any) -> list[Any]:
    compiled = sm.compile_mission(d, ground=lambda x, y: 0.0, **kw)
    assert compiled.problems == () and compiled.entry is not None, compiled.problems
    code = walk.walk(compiled.entry.block)
    assert walk.check_targets(code, 0) == []
    build_minimal_scm((0.0, 0.0, 10.0), missions=missions.MissionScript((compiled.entry,)))
    return code


def test_a_mission_awards_its_respect_and_a_new_game_sets_the_total() -> None:
    """The stock commands: 0998 on passing, 0997 once at a new game with the total that
    makes one point of a mission's respect one point of total respect."""
    d = {**copy.deepcopy(DOC), "contact": None}
    d["reward"] = {**d.get("reward", {}), "respect": 12}
    code = _compiled(d)
    assert [i.operands[0].value for i in code if i.opcode == 0x0998] == [12]
    passed = next(k for k, i in enumerate(code) if i.opcode == 0x0318)
    assert next(k for k, i in enumerate(code) if i.opcode == 0x0998) < passed
    plain = _compiled({**copy.deepcopy(DOC), "contact": None})
    assert not [i for i in plain if i.opcode == 0x0998]
    compiled = sm.compile_mission(d, ground=lambda x, y: 0.0)
    assert compiled.entry is not None
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=missions.MissionScript((compiled.entry,)))
    main = walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)
    assert [i.operands[0].value for i in main if i.opcode == 0x0997] == [360]
    too_much = {**d, "reward": {"money": 0, "respect": 101}}
    assert any(
        "reward.respect" in p
        for p in sm.compile_mission(too_much, ground=lambda x, y: 0.0).problems
    )


def test_the_war_starts_only_inside_the_box_and_the_gang_stands_in_it() -> None:
    box = SimpleNamespace(id="z", label="SZ00042", x1=0, y1=0, x2=100, y2=50)
    d = {**copy.deepcopy(DOC), "contact": None, "objectives": [TAKEOVER], "template": "takeover"}
    code = _compiled(d, zone_at=sm.zone_finder([box]))
    ops = [i.opcode for i in code]
    inside = next(k for k, i in enumerate(code) if i.opcode == 0x00EC)
    assert [o.value for o in code[inside].operands[1:5]] == [50.0, 25.0, 50.0, 25.0]
    assert inside < ops.index(0x0879) and inside < ops.index(0x08B3)  # wars on once inside
    creates = [i for i in code if i.opcode == 0x009A]
    assert [(c.operands[2].value, c.operands[3].value) for c in creates] == [
        (10.0, 10.0),
        (20.0, 10.0),
        (10.0, 20.0),
    ]
    # A gang member outside the box (the zones changed since the story was made) stands
    # beside the start of the fight instead; the mission is not left out for it.
    out = copy.deepcopy(d)
    out["objectives"][0]["provokers_at"][1] = [300, 10]
    moved = sm.compile_mission(out, ground=lambda x, y: 0.0, zone_at=sm.zone_finder([box]))
    assert moved.entry is not None and any("moved beside" in n for n in moved.notes)
    code = walk.walk(moved.entry.block)
    spots = [
        (float(c.operands[2].value), float(c.operands[3].value))  # type: ignore[arg-type]
        for c in code
        if c.opcode == 0x009A
    ]
    assert spots[1] != (300.0, 10.0) and all(0 <= x <= 100 and 0 <= y <= 50 for x, y in spots)


def test_markers_go_when_their_enemy_dies_and_at_the_end() -> None:
    box = SimpleNamespace(id="z", label="SZ00042", x1=0, y1=0, x2=100, y2=50)
    d = {**copy.deepcopy(DOC), "contact": None, "objectives": [TAKEOVER], "template": "takeover"}
    code = _compiled(d, zone_at=sm.zone_finder([box]))
    blips = [i.operands[1].value for i in code if i.opcode == 0x0187]
    assert len(blips) == 3
    removed = [i.operands[0].value for i in code if i.opcode == 0x0164]
    for hb in blips:
        # in the waits (on death), when won, and in the cleanup
        assert removed.count(hb) >= 3, hb


def test_icons_by_kind_and_the_save_name() -> None:
    assert sm.icon_for({"template": "delivery"}) == 51
    assert sm.icon_for({"template": "dealing"}) == 52
    assert sm.icon_for({"template": "race"}) == 53
    assert sm.icon_for({"template": "chase"}) == 55
    assert sm.icon_for({"template": "heat"}) == 43
    assert sm.icon_for({"template": "defend"}) == 19
    assert sm.icon_for({"template": "takeover", "objectives": [TAKEOVER]}) == 59
    vagos = {**TAKEOVER, "gang": "vagos"}
    assert sm.icon_for({"template": "takeover", "objectives": [vagos]}) == 60
    assert sm.icon_for({"template": "custom"}) == 37
    d = {**copy.deepcopy(DOC), "contact": None}
    compiled = sm.compile_mission(d, ground=lambda x, y: 0.0)
    assert compiled.entry is not None and compiled.entry.place_trigger is not None
    assert compiled.entry.place_trigger.sprite == 51
    code = walk.walk(compiled.entry.block)
    names = [i.operands[0].value for i in code if i.opcode == 0x0318]
    assert names == [sm.text_key(64, 0)]
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=missions.MissionScript((compiled.entry,)))
    main = walk.walk(data, _segments(data)[-1][2], parse_missions(data).main_size)
    assert [i.operands[3].value for i in main if i.opcode == 0x02A7] == [51]


def test_ambush_enemies_at_checked_against_blockers() -> None:
    d = copy.deepcopy(DOC)
    d["objectives"] = [
        {
            "type": "ambush",
            "at": [20, -5],
            "enemies": {"model": 124, "count": 2, "weapon": "pistol"},
            "enemies_at": [[20, -8], [20, 20]],
            "text": "Drop 'em.",
        }
    ]
    probs = sm.validate_mission(d, check_refs=False, blockers=blockers())
    assert len(probs) == 1 and probs[0].startswith("objective 1 enemies_at 2:")
