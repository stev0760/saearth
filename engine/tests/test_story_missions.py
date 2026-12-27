"""Mission documents: schema, validation in plain words, the override log round trip
through the engine functions, and one compiled synthetic mission (docs/spikes/56 D3)."""

from __future__ import annotations

import copy
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build.glue import sidejobs
from saearth.edits import EditLog
from saearth.library import Library, Recipe
from saearth.scm import missions, walk
from saearth.scm import storymissions as sm
from saearth.scm.minimal import build_minimal_scm
from saearth.scm.stock import _segments, parse_missions

DOC: dict[str, Any] = {
    "title": "Late Delivery",
    "template": "delivery",
    "start": {"at": [10, 20]},
    "time_limit_s": 120,
    "reward": {"money": 500},
    "fail": ["time_out"],
    "objectives": [
        {"type": "collect", "at": [30, 40], "wanted": 2, "text": "Get the package."},
        {
            "type": "destroy",
            "vehicle": {"model": 400, "at": [50, 60], "heading": 90},
            "text": "Wreck the car.",
        },
        {
            "type": "deliver",
            "at": [70, 80],
            "radius": 5,
            "in_vehicle": True,
            "text": "Drop it off.",
        },
        {"type": "survive", "seconds": 10, "text": "Hold on."},
        {"type": "lose_wanted", "text": "Lose the cops."},
    ],
}


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


def make_map(library: Library) -> str:
    recipe = Recipe.from_dict({"name": "Story town", "center": [41.0, -77.0]})
    return library.create_map(recipe).map_id


def doc(**over: Any) -> dict[str, Any]:
    out = copy.deepcopy(DOC)
    out.update({"id": "mission:late_delivery", "number": 64})
    out.update(over)
    return out


def test_valid_document_has_no_problems() -> None:
    assert sm.validate_mission(doc(), check_refs=False) == []


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"id": "Late"}, "id:"),
        ({"number": 5}, "number:"),
        ({"title": "x" * 200}, "title:"),
        ({"title": "Bad ~r~ code"}, "plain letters"),
        ({"start": {"at": [9000, 0]}}, "outside the playable map"),
        ({"objectives": []}, "1 to 16"),
        ({"objectives": [{"type": "teleport", "text": "x"}]}, "give a type"),
        ({"fail": ["time_out"], "time_limit_s": 0}, "time_out needs"),
        ({"reward": {"money": -1}}, "reward.money"),
        ({"colour": "red"}, "not a field"),
        (
            {
                "objectives": [
                    {"type": "destroy", "vehicle": {"model": 9, "at": [1, 1]}, "text": "x"}
                ]
            },
            "vehicle model",
        ),
    ],
)
def test_problems_are_in_plain_words(change: dict[str, Any], words: str) -> None:
    problems = sm.validate_mission(doc(**change), check_refs=False)
    assert any(words in p for p in problems), problems


def test_references_are_checked_against_the_map() -> None:
    d = doc(contact="contact:abc", unlocks_after=["mission:other"])
    d["start"] = {"at": [1, 1], "place": "story:bar:x"}
    problems = sm.validate_mission(d, check_refs=True)
    assert any("no contact" in p for p in problems)
    assert any("no story place" in p for p in problems)
    assert any("no mission mission:other" in p for p in problems)
    ok = sm.validate_mission(
        d,
        places=frozenset({"story:bar:x"}),
        contacts=frozenset({"contact:abc"}),
        missions_known=frozenset({"mission:other"}),
    )
    assert ok == []


def test_compiled_mission_walks_and_has_the_stock_shape() -> None:
    compiled = sm.compile_mission(doc(), ground=lambda x, y: 5.0)
    assert compiled.problems == () and compiled.entry is not None
    assert compiled.text[sm.text_key(64, 0)] == "Late Delivery"
    assert len(compiled.text) == 1 + len(DOC["objectives"])
    block = compiled.entry.block
    code = walk.walk(block)
    assert walk.check_targets(code, 0) == []
    # GOSUB body; after a death or arrest the failure text (GOSUB); GOSUB cleanup; end.
    assert [i.opcode for i in code[:7]] == [0x0050, 0x00D6, 0x0112, 0x004D, 0x0050, 0x0050, 0x004E]
    ops = {i.opcode for i in code}
    assert {0x0213, 0x00A5, 0x0100, 0x010F, 0x010E, 0x030C, 0x00D8} <= ops
    script = missions.MissionScript((compiled.entry,))
    script.validate()
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=script)
    table = parse_missions(data)
    main = walk.walk(data, _segments(data)[-1][2], table.main_size)
    starts = [i for i in main if i.opcode == 0x00FF]
    assert len(starts) == 1 and starts[0].operands[1].value == 10.0
    assert script.progress_total() == 1


DEFEND = {
    "type": "defend",
    "at": [40, 40],
    "seconds": 60,
    "radius": 15,
    "attackers": {"model": 7, "count": 3, "weapon": "bat"},
    "protect": {"ped": 15},
    "text": "Keep him breathing.",
}
CHASE = {
    "type": "chase",
    "vehicle": {"model": 400, "at": [1, 1], "heading": 90},
    "driver": 22,
    "speed": 20,
    "text": "Catch the van.",
}
TAKEOVER = {"type": "take_over_zone", "at": [5, 5], "gang": "vagos", "text": "Take the block."}


def _walked(d: dict[str, Any], **kw: Any) -> list[Any]:
    compiled = sm.compile_mission(d, ground=lambda x, y: 0.0, **kw)
    assert compiled.problems == () and compiled.entry is not None, compiled.problems
    code = walk.walk(compiled.entry.block)
    assert walk.check_targets(code, 0) == []
    script = missions.MissionScript((compiled.entry,))
    script.validate()
    build_minimal_scm((0.0, 0.0, 10.0), missions=script)
    assert compiled.entry.locals_used >= 40
    return code


def test_defend_holds_a_place_against_attackers_from_road_points() -> None:
    code = _walked(doc(time_limit_s=0, fail=[], objectives=[DEFEND]))
    ops = [i.opcode for i in code]
    assert ops.count(0x02C1) == 3  # one nearest road point per attacker
    creates = [i for i in code if i.opcode == 0x009A]
    assert [c.operands[1].value for c in creates] == [15, 7, 7, 7]  # the protected ped first
    assert ops.count(0x05E2) == 3 and ops.count(0x01B2) == 3  # kill task, bat
    assert 0x0118 in ops and 0x00EC in ops  # protected one dead, the player left
    assert 0x03C3 in ops  # the hold's clock on screen when the mission has none


def test_chase_flees_along_the_roads_and_passes_on_a_wreck_or_the_driver() -> None:
    code = _walked(doc(time_limit_s=0, fail=[], objectives=[CHASE]))
    ops = [i.opcode for i in code]
    assert {0x00A5, 0x0129, 0x00A8, 0x00AD, 0x00AE, 0x0202, 0x0186} <= set(ops)
    wander = ops.index(0x00A8)
    assert ops.index(0x0202) < wander  # waits for the player first


def test_vehicle_destroyed_fails_on_a_wreck_of_the_chased_or_defended_car() -> None:
    def car_checks(d: dict[str, Any]) -> int:
        return sum(1 for i in _walked(d) if i.opcode & 0x7FFF == 0x0119)

    drive = {"type": "deliver", "at": [70, 80], "in_vehicle": True, "text": "Bring it."}
    guard = {**DEFEND, "protect": {"vehicle": {"model": 400, "heading": 0}}}
    for objectives in ([CHASE, drive], [guard, drive]):
        off = car_checks(doc(time_limit_s=0, fail=[], objectives=objectives))
        on = car_checks(doc(time_limit_s=0, fail=["vehicle_destroyed"], objectives=objectives))
        assert on > off, objectives
    # The car of a destroy objective is the target: its wreck never fails the mission.
    wreck = DOC["objectives"][1]
    assert car_checks(doc(time_limit_s=0, fail=[], objectives=[wreck, drive])) == car_checks(
        doc(time_limit_s=0, fail=["vehicle_destroyed"], objectives=[wreck, drive])
    )


def test_takeover_runs_the_stock_war_on_the_zone_at_the_point() -> None:
    seen: list[tuple[float, float]] = []

    def zone_at(x: float, y: float) -> str:
        seen.append((x, y))
        return "SZ00042"

    code = _walked(
        doc(time_limit_s=0, fail=[], objectives=[TAKEOVER]), zone_at=zone_at, war_numbers=(70,)
    )
    assert seen == [(5.0, 5.0)]
    ops = [i.opcode for i in code]
    for op in (0x08AC, 0x08B3, 0x08A3, 0x090C, 0x0879, 0x087A, 0x076D, 0x076C, 0x090D):
        assert op in ops, hex(op)
    labels = {i.operands[0].value for i in code if i.opcode in (0x076C, 0x076D, 0x08B3, 0x090C)}
    assert labels == {"SZ00042"}
    # Vagos members (ped type 9) are what a war is provoked with.
    assert {i.operands[0].value for i in code if i.opcode == 0x009A} == {9}
    # Wars are switched back on in the cleanup once this or another takeover is passed.
    passed = {i.operands[0].value for i in code if i.opcode == 0x0038}
    assert {missions.passed_global(64), missions.passed_global(70)} <= passed
    no_zone = sm.compile_mission(
        doc(time_limit_s=0, fail=[], objectives=[TAKEOVER]), zone_at=lambda x, y: None
    )
    assert no_zone.entry is None and "no zone" in no_zone.problems[0]


@pytest.mark.parametrize(
    ("objective", "words"),
    [
        ({**TAKEOVER, "gang": "grove"}, "ballas or vagos"),
        ({**DEFEND, "attackers": {"model": 7, "weapon": "rocket"}}, "attackers weapon"),
        ({**DEFEND, "protect": {"cat": 1}}, "protect"),
        ({**CHASE, "speed": 200}, "speed"),
    ],
)
def test_new_objective_problems_are_in_plain_words(objective: dict[str, Any], words: str) -> None:
    problems = sm.validate_mission(doc(objectives=[objective]), check_refs=False)
    assert any(words in p for p in problems), problems


def test_drops_pay_and_raise_the_heat() -> None:
    drop = {"type": "go_to", "at": [9, 9], "wanted": 1, "pay": 150, "text": "Drop one."}
    code = _walked(doc(time_limit_s=0, fail=[], objectives=[drop]))
    ops = [i.opcode for i in code]
    # The drop's pay comes with the reward at the pass (one payment, never on the way).
    assert 0x010E in ops and ops.count(0x0109) == 1
    assert [i.operands[1].value for i in code if i.opcode == 0x0109] == [650]


def test_text_keys_are_ours_and_distinct() -> None:
    keys = {sm.text_key(n, k) for n in range(64, 128) for k in range(17)}
    assert len(keys) == 64 * 17
    assert all(k.startswith("SAE") and len(k) == 7 for k in keys)


def test_missions_round_trip_through_the_override_log(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    added = call(ctx, "add_mission", map_id=map_id, document=copy.deepcopy(DOC))
    mid = added["mission"]["id"]
    assert mid == "mission:late_delivery" and added["mission"]["number"] == 64
    second = call(
        ctx, "add_mission", map_id=map_id, document={**copy.deepcopy(DOC), "title": "Second Run"}
    )
    assert second["mission"]["number"] == 65
    listed = call(ctx, "list_missions", map_id=map_id)["missions"]
    assert [m["id"] for m in listed] == ["mission:late_delivery", "mission:second_run"]
    assert all(m["compiles"] for m in listed)
    call(
        ctx, "edit_mission", map_id=map_id, mission_id=mid, changes={"title": "Very Late Delivery"}
    )
    with pytest.raises(EngineError, match="problems"):
        call(ctx, "edit_mission", map_id=map_id, mission_id=mid, changes={"title": ""})
    with pytest.raises(EngineError, match="do not change"):
        call(ctx, "edit_mission", map_id=map_id, mission_id=mid, changes={"number": 99})
    dry = call(ctx, "compile_mission_dry_run", map_id=map_id, mission_id=mid)
    assert dry["compiles"] and dry["bytes"] > 0 and "Very Late Delivery" in dry["text"].values()
    check = call(ctx, "validate_mission", map_id=map_id, document={"title": "x"})
    assert not check["ok"] and check["problems"]
    removed = call(ctx, "remove_mission", map_id=map_id, mission_id="mission:second_run")
    assert removed["removed"] == "mission:second_run"
    entry = library.open_map(map_id)
    log = EditLog(entry.edits_path)
    assert [e.op for e in log.effective() if e.layer == sm.LAYER] == ["add", "add", "set", "delete"]
    # The build glue compiles what the log holds.
    entries, notes, _ = sidejobs.story_entries(log.effective(), lambda x, y: 0.0)
    assert [e.id for e in entries] == [mid] and notes
    log.undo(client="test")
    assert len(call(ctx, "list_missions", map_id=map_id)["missions"]) == 2


def test_edit_mission_changes_the_reward_part_by_part(ctx: EngineContext, library: Library) -> None:
    """Every front door edits through the engine function: money alone keeps the
    respect (it opens recruiting); a part given as null is taken off."""
    from saearth.api import story

    map_id = make_map(library)
    document = {**copy.deepcopy(DOC), "reward": {"money": 500, "respect": 12}}
    mid = call(ctx, "add_mission", map_id=map_id, document=document)["mission"]["id"]

    def reward() -> Any:
        return story.map_missions(library.open_map(map_id))[mid]["reward"]

    call(ctx, "edit_mission", map_id=map_id, mission_id=mid, changes={"reward": {"money": 900}})
    assert reward() == {"money": 900, "respect": 12}
    # The app sends the whole reward: the same result.
    call(ctx, "edit_mission", map_id=map_id, mission_id=mid,
         changes={"reward": {"money": 700, "respect": 12}})  # fmt: skip
    assert reward() == {"money": 700, "respect": 12}
    call(ctx, "edit_mission", map_id=map_id, mission_id=mid, changes={"reward": {"respect": None}})
    assert reward() == {"money": 700}


def _write_story_layer(library: Library, map_id: str) -> None:
    from saearth.api import storyplaces

    entry = library.open_map(map_id)
    place = {"id": "story:bar:b1", "kind": "bar", "name": "Corner Bar", "zone": "b0_0"}
    contact = {
        "id": "contact:0123456789abcdef",
        "name": "Abel Holloway",
        "role": "bartender",
        "model": 177,
        "place": "story:bar:b1",
        "zone": "b0_0",
    }
    storyplaces._write_atomic(  # type: ignore[attr-defined]
        storyplaces.story_path(entry), {"format": 1, "places": [place], "contacts": [contact]}
    )


def test_contacts_are_edited_through_the_override_log(ctx: EngineContext, library: Library) -> None:
    map_id = make_map(library)
    with pytest.raises(EngineError, match="not been scanned"):
        call(ctx, "list_story_places", map_id=map_id)
    _write_story_layer(library, map_id)
    assert [p["id"] for p in call(ctx, "list_story_places", map_id=map_id)["places"]] == [
        "story:bar:b1"
    ]
    cid = "contact:0123456789abcdef"
    changed = call(ctx, "edit_contact", map_id=map_id, contact_id=cid, name="Abe Holloway")
    assert changed["contact"]["name"] == "Abe Holloway"
    with pytest.raises(EngineError, match="ped id"):
        call(ctx, "edit_contact", map_id=map_id, contact_id=cid, model=900)
    with pytest.raises(EngineError, match="no story place"):
        call(ctx, "edit_contact", map_id=map_id, contact_id=cid, place="story:x")
    # A mission may now name the contact and the place; a wrong one is refused.
    good = {**copy.deepcopy(DOC), "contact": cid, "start": {"at": [1, 1], "place": "story:bar:b1"}}
    assert call(ctx, "validate_mission", map_id=map_id, document=good)["ok"]
    bad = {**good, "contact": "contact:ffffffffffffffff"}
    problems = call(ctx, "validate_mission", map_id=map_id, document=bad)["problems"]
    assert any("no contact" in p for p in problems)


def test_job_map_data_from_layers() -> None:
    from types import SimpleNamespace as NS

    from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    graph = RoadGraph(
        (RoadNode("a", 0.0, 0.0), RoadNode("b", 100.0, 0.0)),
        (RoadEdge(id="e1", start="a", end="b", points=((0.0, 0.0), (100.0, 0.0)), **base),),
    )
    restarts = NS(
        hospitals=(
            NS(how="pick", x=90.0, y=10.0, z=3.0),
            NS(how="start", x=0.0, y=0.0, z=0.0),
        )
    )
    zone = NS(id="z1", district="d1", label="SZ00001", x1=0, y1=-20, x2=40, y2=20)
    plan = NS(
        zones=(zone,),
        districts=(NS(id="d1", name="Ganton Hill", source="mapped"),),
    )
    garage = NS(service="pay_n_spray", corner=(10.0, 10.0, 2.0), front=(14.0, 10.0))
    data = sidejobs.job_map_data(restarts, graph, plan, (garage,), lambda x, y: 2.0, 389)
    assert len(data.hospitals) == 1
    assert data.hospitals[0].drop == (100.0, 0.0, 3.0) and data.hospitals[0].door == (
        90.0,
        10.0,
        3.0,
    )
    assert [(d.name, d.x, d.y) for d in data.destinations] == [("Ganton Hill", 0.0, 0.0)]
    assert data.sprays == ((12.0, 10.0, 2.0),)
    assert data.zone_labels == frozenset({"SZ00001"})


def test_time_limit_runs_on_the_game_timer_and_writes_the_shown_clock() -> None:
    """Spike 61: the game's on-screen timer counts slow (whole milliseconds per frame),
    so the time left comes from the game timer each frame and is written into the
    variable the clock shows; the fail fires when that reaches 0."""
    compiled = sm.compile_mission(doc(), ground=lambda x, y: 0.0)
    assert compiled.entry is not None
    code = walk.walk(compiled.entry.block)
    ops = [i.opcode for i in code]
    assert ops.count(0x01BD) >= 2  # the start, and every check
    writes = [i for i in code if i.opcode == 0x008A]
    assert writes and all(i.operands[0].value == missions.G_ONSCREEN_TIMER for i in writes)
    # Nothing waits for the game to count the shown variable down any more.
    assert not any(
        i.opcode == 0x0018 and i.operands[0].value == missions.G_ONSCREEN_TIMER for i in code
    )
    # The checks sit in every loop that waits: one per wait of the objectives.
    waits = sum(1 for i in code if i.opcode == 0x0001)
    checks = sum(1 for i in code if i.opcode == 0x0019 and i.operands[0].value == 29)
    assert checks >= waits - 1  # the model-load wait of the destroy objective has none


def test_ambush_multi_destroy_and_outro_validate_and_compile() -> None:
    d = doc(
        template="sabotage",
        outro="CJ: Clean sweep. Whole town heard that.",
        objectives=[
            {
                "type": "destroy",
                "vehicle": {"model": 413, "at": [40, 50], "heading": 90},
                "wanted": 1,
                "pay": 150,
                "text": "Torch the first van.",
            },
            {
                "type": "destroy",
                "vehicle": {"model": 482, "at": [120, 80], "heading": 180},
                "wanted": 2,
                "pay": 300,
                "text": "Wreck the second van.",
            },
            {
                "type": "ambush",
                "at": [120, 80],
                "radius": 45,
                "enemies": {"model": 124, "count": 3, "weapon": "pistol"},
                "enemies_at": [[130, 80], [110, 80], [120, 95]],
                "wanted": 2,
                "pay": 250,
                "text": "Drop the ambush crew!",
            },
        ],
    )
    assert sm.validate_mission(d, check_refs=False) == []
    compiled = sm.compile_mission(d, ground=lambda x, y: 2.0)
    assert compiled.problems == () and compiled.entry is not None
    code = walk.walk(compiled.entry.block)
    assert walk.check_targets(code, 0) == []
    # Two distinct cars created and both released in cleanup; three ambush peds created.
    cars = [i.operands[4].value for i in code if i.opcode == 0x00A5]
    assert len(cars) == 2 and len(set(cars)) == 2
    released = {i.operands[0].value for i in code if i.opcode == 0x01C3}
    assert set(cars) <= released
    assert sum(1 for i in code if i.opcode == 0x009A) == 3
    # Outro text key emitted right before MISSION PASSED.
    outro_key = sm.text_key(64, sm.OUTRO_LINE)
    assert compiled.text[outro_key] == "CJ: Clean sweep. Whole town heard that."
    prints = [
        k for k, i in enumerate(code) if i.opcode == 0x00BC and i.operands[0].value == outro_key
    ]
    passed = next(k for k, i in enumerate(code) if i.opcode == 0x01E3)
    assert prints and prints[0] < passed
    # Validation catches bad ambush and bad outro.
    bad = copy.deepcopy(d)
    bad["outro"] = "Bad ~g~ formatting"
    bad["objectives"][2]["enemies"]["weapon"] = "bazooka"
    probs = sm.validate_mission(bad, check_refs=False)
    assert any("outro:" in p for p in probs) and any("enemies weapon" in p for p in probs)


def test_available_missions_have_a_start_blip() -> None:
    first = sm.compile_mission(doc(), ground=lambda x, y: 0.0).entry
    second = sm.compile_mission(
        doc(id="mission:second", number=65, unlocks_after=["mission:late_delivery"]),
        ground=lambda x, y: 0.0,
        numbers={"mission:late_delivery": 64},
    ).entry
    assert first is not None and second is not None
    data = build_minimal_scm((0.0, 0.0, 10.0), missions=missions.MissionScript((first, second)))
    table = parse_missions(data)
    main = walk.walk(data, _segments(data)[-1][2], table.main_size)
    adds = [i for i in main if i.opcode == 0x02A7]
    assert [i.operands[4].value for i in adds] == [missions.G_OWN_BLIPS, missions.G_OWN_BLIPS + 4]
    removes = [i.operands[0].value for i in main if i.opcode == 0x0164]
    assert missions.G_OWN_BLIPS in removes and missions.G_OWN_BLIPS + 4 in removes
    # The second one's blip waits for the first one's passed flag.
    passed = {i.operands[0].value for i in main if i.opcode == 0x0038}
    assert missions.passed_global(64) in passed and missions.passed_global(65) in passed


def test_repeatable_job_keeps_cash_without_story_credit() -> None:
    job = doc(reward={"money": 500, "respect": 12})
    entry = sm.compile_mission(job, repeatable=True).entry
    assert entry and entry.progress == 0 and entry.respect == 0
    ops = [i.opcode for i in walk.walk(entry.block)]
    assert sm.OP_PLAYER_MADE_PROGRESS not in ops
    assert missions.OP_AWARD_PLAYER_MISSION_RESPECT not in ops
    assert sm.OP_ADD_SCORE in ops
    normal = sm.compile_mission(job).entry
    assert normal and normal.progress == 1
    assert "SAERECR" in dict(normal.text)


def test_dependency_cycle_rejected() -> None:
    base = {
        "mission:a": doc(id="mission:a", number=64, unlocks_after=["mission:b"]),
        "mission:b": doc(id="mission:b", number=65, unlocks_after=["mission:a"]),
    }
    with pytest.raises(ValueError, match="Circular"):
        sidejobs.story_entries([], None, story=sidejobs.StoryContext(base=base))


def test_a_package_lies_above_the_surface_not_in_it() -> None:
    """A collect pickup's centre is lifted like the map's other pickups; a height given
    by hand stays as written."""
    import struct

    def pickup_z(at: list[float]) -> float:
        d = doc()
        d["objectives"] = [{"type": "collect", "at": at, "text": "Get the package."}]
        compiled = sm.compile_mission(d, ground=lambda x, y: 5.0)
        assert compiled.entry is not None, compiled.problems
        code = bytes(compiled.entry.block)
        at_op = code.index(struct.pack("<H", sm.OP_CREATE_PICKUP))
        floats = [
            struct.unpack_from("<f", code, i + 1)[0]
            for i in range(at_op, at_op + 40)
            if code[i] == 6
        ]
        return float(floats[2])

    assert pickup_z([30, 40]) == pytest.approx(5.0 + sm.PICKUP_LIFT_M)
    assert pickup_z([30, 40, 9.0]) == pytest.approx(9.0)
