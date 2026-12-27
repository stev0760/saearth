"""The woods family of terrain missions (docs/research/terrain-missions.md): hunted, camp
raid and dead drops (``saearth.generate.story_templates.woodland``), and the mission
pieces they added (``escape``, the hunt's camp options, ``arm``, the new props):
generation on the synthetic map with and without terrain, the compiled structure, every
point settled, and the cleanup on every way a mission ends. Invented data only."""

from __future__ import annotations

import copy
import itertools
import math
from typing import Any

import pytest

from saearth.build.glue import clearglue
from saearth.generate import clearance as cl
from saearth.generate import story as gs
from saearth.generate.story_templates import woodland as wl
from saearth.scm import missions as m
from saearth.scm import storymissions as sm
from saearth.scm import walk
from test_story_generator import inputs
from test_story_terrain import terrain_doc

WOODS = ("hunted", "camp_raid", "dead_drops")


def woods_doc() -> dict[str, Any]:
    """The synthetic terrain with a clearing in its wood, men's places round it."""
    doc = terrain_doc()
    around = [
        [-1500.0 + 90 * math.cos(a / 6 * math.pi), -1300.0 + 90 * math.sin(a / 6 * math.pi)]
        for a in range(12)
    ]
    doc["features"]["clearing"] = [
        {"id": "clearing:-1500_-1300", "kind": "clearing", "at": [-1500.0, -1300.0],
         "z": 100.0, "area_m2": 5000, "flat_radius_m": 25.0, "wooded_share": 0.8,
         "ring_wooded_share": 0.9, "woods": "woods:-1700_-1450",
         "access": {"at": [-1400.0, -1180.0], "road": "street", "m": 156}, "around": around}
    ]  # fmt: skip
    return doc


def build(what: str, row: int, terrain: dict[str, Any] | None = None) -> dict[str, Any] | str:
    """One mission of a template for the first contact at a difficulty row, as the
    generator makes it (points moved out of buildings, blanks filled)."""
    ctx, _, with_spot = gs._setup(inputs(terrain=terrain if terrain is not None else woods_doc()))
    contact, home = with_spot[0]
    ctx.row_idx, ctx.row = row, gs._rows()[row]
    got = gs._build(ctx, what, home, gs._blanks(ctx, contact, home, None), f"t|{what}", 3)
    if isinstance(got, str):
        return got
    built, template, title, _ = got
    return {
        "id": f"mission:{what}", "number": 70, "title": title, "template": template,
        "contact": None, "start": {"at": [home.x, home.y]}, "time_limit_s": 0,
        "reward": {"money": 0}, "fail": [], **built,
    }  # fmt: skip


def compiled(doc: dict[str, Any]) -> sm.Compiled:
    c = sm.compile_mission(doc, ground=lambda x, y: 5.0)
    assert c.entry is not None, c.problems
    assert walk.check_targets(walk.walk(c.entry.block), 0) == []
    return c


def ops(block: bytes) -> list[int]:
    return [i.opcode for i in walk.walk(block)]


def cleanup_ops(block: bytes) -> list[int]:
    """The commands of the cleanup: from the target of the shell's last GOSUB on. Pass,
    fail, wasted and busted all end there (``missions.mission_shell``)."""
    code = walk.walk(block)
    gosubs = [i for i in code[:8] if i.opcode == m.OP_GOSUB]
    start = abs(gosubs[-1].targets()[0][1])
    return [i.opcode for i in code if i.pos >= start]


# ---- generation -------------------------------------------------------------------------


def test_not_offered_without_woods() -> None:
    plain = gs.generate_story(inputs(), "long")
    assert not set(WOODS) & {c["template"] for c in plain.chain}
    for what in WOODS:
        assert any(f"{what}: not offered" in n for n in plain.notes)
    no_camp_street = woods_doc()
    for c in no_camp_street["features"]["woods"][0]["camps"]:
        del c["street"]
    no_camp_street["features"]["clearing"] = []
    for what in WOODS:
        assert isinstance(build(what, 0, no_camp_street), str)


@pytest.mark.parametrize("row", [0, 2, 5])
@pytest.mark.parametrize("what", WOODS)
def test_every_row_makes_a_valid_mission(what: str, row: int) -> None:
    doc = build(what, row)
    assert isinstance(doc, dict), doc
    assert sm.validate_mission(doc, check_refs=False) == []
    c = compiled(doc)
    for line in c.text.values():
        assert len(line) <= 100 and "{" not in line and "#" not in line
    assert doc["objectives"][0]["type"] == "go_to"  # an obvious start: the road
    assert doc["reward"]["money"] > 0


def test_a_story_with_woods_uses_them_and_stays_whole() -> None:
    seen: set[str] = set()
    for number in range(4):
        story = gs.generate_story(inputs(terrain=woods_doc(), number=number), "long")
        order = [c["id"] for c in story.chain]
        assert story.missions[order[-1]]["template"] == "finale"
        numbers = {k: int(d["number"]) for k, d in story.missions.items()}
        for doc in story.missions.values():
            if doc["template"] in WOODS:
                seen.add(doc["template"])
                assert doc.get("briefing") and doc.get("outro")
                assert sm.validate_mission(doc, check_refs=False) == []
                assert sm.compile_mission(doc, ground=lambda x, y: 0.0, numbers=numbers).entry
    assert seen == set(WOODS)


# ---- hunted -----------------------------------------------------------------------------


@pytest.mark.parametrize("row", [0, 5])
def test_hunted_document(row: int) -> None:
    doc = build("hunted", row)
    assert isinstance(doc, dict)
    go, pick, run = doc["objectives"]
    assert [go["type"], pick["type"], run["type"]] == ["go_to", "collect", "escape"]
    assert run["at"] == go["at"]  # back out to where the car was left
    rules = gs._rows()[row]
    men = run["enemies_at"]
    assert len(men) == min(8, rules["hunted_men"] + rules["hunted_then"])
    meet, road = tuple(pick["at"]), tuple(go["at"])
    first = run.get("first", len(men))
    assert first == rules["hunted_men"] or (first == len(men) and "then_m" not in run)
    for p in men[:first]:
        # Behind him as he turns for the road, or beside him at the package; never
        # between him and the road.
        along, side = wl._frame(tuple(p), meet, road)
        assert math.dist(p, road) > math.dist(meet, road) or (abs(side) >= 24 and along <= 31)
        assert wl.SPOT_FROM_MEET_M[0] - 6 <= math.dist(p, meet) <= wl.SPOT_FROM_MEET_M[1] + 6
    if row == 0:
        assert "first" not in run and run["enemies"]["weapon"] == "pistol"
    else:
        # LOCATE tests a box: the package lies outside the second group's trigger box
        # round the road, also when it is off at a diagonal (as here).
        assert max(abs(meet[0] - road[0]), abs(meet[1] - road[1])) > run["then_m"]
        assert run["then_weapon"] == "ak47"
        for p in men[first:]:
            _, side = wl._frame(tuple(p), meet, road)
            assert abs(side) >= 40 - 6
    assert doc["arm"] == {"weapon": "pistol", "ammo": wl.HUNTED_ARM[1]}
    assert {p["prop"] for p in doc["props"]} == {"fire", "chair", "crate"}


def test_hunted_springs_at_the_package_from_the_sides() -> None:
    """With places beside the package, half the first group comes from there (close
    enough for a pistol to reach a running man), the rest from behind."""
    doc = woods_doc()
    meet, road = (-1700.0, -1450.0), (-1400.0, -1200.0)
    for side in (55.0, -55.0):
        doc["features"]["woods"][0]["camps"][0]["hide"].append(
            [round(c, 1) for c in wl._at(meet, road, 0.0, side)]
        )
    got = build("hunted", 2, doc)
    assert isinstance(got, dict)
    run = got["objectives"][2]
    first = run["enemies_at"][: run["first"]]
    frames = [wl._frame(tuple(p), meet, road) for p in first]
    beside = [p for p, (a, s) in zip(first, frames, strict=True) if abs(s) >= 28 and a >= -31]
    behind = [p for p in first if math.dist(p, road) > math.dist(meet, road)]
    assert len(beside) == gs._rows()[2]["hunted_men"] // 2 and behind
    assert all(math.dist(p, meet) <= 75 + 6 for p in beside)


def test_one_story_does_not_send_the_player_to_one_spot_twice() -> None:
    """Each woods mission marks its spot and its road used; the next takes another."""
    doc = woods_doc()
    # The second camp reached from a road of its own, near enough for both missions.
    doc["features"]["woods"][0]["camps"][1].update(street=[-1900.0, -1700.0], walk_m=283)
    ctx, _, with_spot = gs._setup(inputs(terrain=doc))
    contact, home = with_spot[0]
    ctx.row_idx, ctx.row = 0, gs._rows()[0]
    spots = []
    for what in ("hunted", "dead_drops"):
        got = gs._build(ctx, what, home, gs._blanks(ctx, contact, home, None), f"u|{what}", 3)
        assert not isinstance(got, str)
        spots.append(tuple(got[0]["objectives"][0]["at"]))
    assert len({k for k in ctx.used_terrain if k.startswith("woods-spot:")}) == 2
    assert len(set(spots)) == 2  # two roads into the one wood, one each


def test_hunted_script() -> None:
    doc = build("hunted", 5)
    assert isinstance(doc, dict)
    c = compiled(doc)
    assert c.entry is not None
    got = ops(c.entry.block)
    n = len(doc["objectives"][2]["enemies_at"])
    # Each man made once, only off the screen and in range, then sent at the player.
    assert got.count(sm.OP_IS_POINT_ON_SCREEN) == n
    assert got.count(sm.OP_CREATE_CHAR) == n
    assert got.count(sm.OP_TASK_KILL_CHAR_ON_FOOT) == n
    assert got.count(sm.OP_SET_CHAR_ACCURACY) == n
    # Breaking off at the road and again in the cleanup: out of sight taken away, the
    # rest run.
    assert got.count(sm.OP_DELETE_CHAR) == 2 * n
    assert got.count(sm.OP_TASK_SMART_FLEE_CHAR) == 2 * n
    # The pistol: kept back when he carries another gun of its slot.
    assert got.count(sm.OP_HAS_CHAR_GOT_WEAPON) == 2
    assert got.count(sm.OP_SET_CURRENT_CHAR_WEAPON) == 1
    assert c.entry.locals_used <= m.MAX_MISSION_LOCALS


# ---- camp raid --------------------------------------------------------------------------


@pytest.mark.parametrize("row", [0, 2, 5])
def test_camp_raid_document(row: int) -> None:
    doc = build("camp_raid", row)
    assert isinstance(doc, dict)
    kinds = [ob["type"] for ob in doc["objectives"]]
    rules = gs._rows()[row]
    then = rules["raid_then"]
    want = ["go_to", "hunt", "collect", *(["escape"] if then else []), "deliver"]
    assert kinds == want
    go, hunt = doc["objectives"][:2]
    # The clearing is the camp, reached on foot from its access.
    assert hunt["area"]["at"] == [-1500.0, -1300.0] and go["at"] == [-1400.0, -1180.0]
    assert hunt["marker"] == "point" and hunt["face_at"] == hunt["area"]["at"]
    assert len(hunt["targets_at"]) == rules["raid_guards"] + rules["raid_lookouts"]
    assert hunt["lookouts"] == rules["raid_lookouts"]
    assert hunt["enemies"]["models"] == list(wl.COUNTRY_TOUGHS)
    assert doc["objectives"][2]["pickup_model"] == wl.BAG
    assert doc["objectives"][-1]["at"] == doc["start"]["at"]  # the stash to the contact
    if then:
        esc = doc["objectives"][3]
        assert len(esc["enemies_at"]) == then and esc["at"] == go["at"]
        centre, way = (-1500.0, -1300.0), tuple(go["at"])
        for p in esc["enemies_at"]:
            along, side = wl._frame(tuple(p), centre, way)
            assert math.degrees(math.atan2(abs(side), along)) >= 45  # off the way out
    assert doc["arm"]["weapon"] == rules["raid_arm"]
    names = [p["prop"] for p in doc["props"]]
    assert names.count("fire") == 1 and {"military_crate", "gun_crate", "ammo_box"} <= set(names)
    assert len(names) <= sm.MAX_PROPS


def test_camp_raid_falls_back_to_a_camp_in_the_trees() -> None:
    doc = build("camp_raid", 0, terrain_doc())  # no clearing
    assert isinstance(doc, dict)
    assert doc["objectives"][1]["area"]["at"] == [-1700.0, -1450.0]


def test_camp_raid_script() -> None:
    doc = build("camp_raid", 5)
    assert isinstance(doc, dict)
    c = compiled(doc)
    assert c.entry is not None
    got = ops(c.entry.block)
    hunt = doc["objectives"][1]
    # The crew turned to the fire (the lookouts away from it), a plain blip on the camp.
    assert got.count(sm.OP_SET_CHAR_HEADING) == len(hunt["targets_at"])
    assert sm.OP_CHANGE_BLIP_SCALE not in got
    objects = [p for p in doc["props"] if p["prop"] != "fire"]
    assert got.count(sm.OP_CREATE_OBJECT) == len(objects)
    # The new props are the stock models of the table.
    assert {sm.PROPS[n][0] for n in ("gun_crate", "military_crate", "ammo_box")} <= set(
        a.value for i in walk.walk(c.entry.block) if i.opcode == sm.OP_CREATE_OBJECT
        for a in i.operands[:1]
    )  # fmt: skip


# ---- dead drops -------------------------------------------------------------------------


@pytest.mark.parametrize("row", [0, 5])
def test_dead_drops_document(row: int) -> None:
    doc = build("dead_drops", row)
    assert isinstance(doc, dict)
    obs = doc["objectives"]
    count = gs._rows()[row]["drop_count"]
    assert [o["type"] for o in obs] == ["go_to", *["collect"] * count, "deliver"]
    assert obs[-1]["at"] == obs[0]["at"]
    texts = [o["text"] for o in obs[1:-1]]
    assert all(a != b for a, b in itertools.pairwise(texts))
    assert doc["fail"] == ["time_out"] and doc["time_out_text"]
    assert 60 <= doc["time_limit_s"] <= 3600 and doc["time_limit_s"] % 10 == 0
    # Every bag at one of the camp's hiding places, each a blip of its own in turn.
    hide = {tuple(p) for c in terrain_doc()["features"]["woods"][0]["camps"] for p in c["hide"]}
    assert all(tuple(o["at"]) in hide for o in obs[1:-1])
    got = ops(compiled(doc).entry.block)  # type: ignore[union-attr]
    assert got.count(sm.OP_CREATE_PICKUP) == count


def test_harder_rows_give_less_time() -> None:
    easy, hard = build("dead_drops", 0), build("dead_drops", 1)
    assert isinstance(easy, dict) and isinstance(hard, dict)
    assert hard["time_limit_s"] <= easy["time_limit_s"]


# ---- the pieces -------------------------------------------------------------------------


def test_escape_hunt_and_arm_validation_in_plain_words() -> None:
    doc = build("hunted", 5)
    assert isinstance(doc, dict)
    bad = copy.deepcopy(doc)
    bad["objectives"][2]["enemies_at"] = []
    bad["arm"] = {"weapon": "bat", "ammo": 1}
    problems = " ".join(sm.validate_mission(bad, check_refs=False))
    assert "enemies_at: a list of 1 to 8 points" in problems and "arm:" in problems
    bad = copy.deepcopy(doc)
    bad["objectives"][2]["first"] = 2
    del bad["objectives"][2]["then_m"]
    assert any("then_m" in p for p in sm.validate_mission(bad, check_refs=False))
    raid = build("camp_raid", 5)
    assert isinstance(raid, dict)
    raid["objectives"][1]["marker"] = "huge"
    raid["objectives"][1]["lookouts"] = 9
    problems = " ".join(sm.validate_mission(raid, check_refs=False))
    assert "marker" in problems and "lookouts" in problems


def test_arm_keeps_a_gun_the_player_already_has() -> None:
    doc = build("hunted", 0)
    assert isinstance(doc, dict)
    code = walk.walk(compiled(doc).entry.block)  # type: ignore[union-attr]
    checked = sorted(
        int(i.operands[1].value)  # type: ignore[arg-type]
        for i in code
        if i.opcode == sm.OP_HAS_CHAR_GOT_WEAPON
    )
    assert checked == [23, 24]  # the silenced pistol and the desert eagle stay his


def test_every_new_point_is_placed_reached_and_settled() -> None:
    doc = build("camp_raid", 5)
    assert isinstance(doc, dict)
    where = [p.where for p in sm.placed_points(doc)]
    reach = [w for w, _ in sm.reach_points(doc)]
    esc = 1 + [o["type"] for o in doc["objectives"]].index("escape")
    for j in range(len(doc["objectives"][esc - 1]["enemies_at"])):
        assert f"objective {esc} enemies_at {j + 1}" in where
        assert f"objective {esc} enemies_at {j + 1}" in reach
    assert f"objective {esc} at" in where and "objective 2 targets_at 1" in where
    assert all(f"prop {j + 1} at" in where for j in range(len(doc["props"])))
    # A trunk on a man coming out of the trees and on the stash: both are moved clear.
    man = doc["objectives"][esc - 1]["enemies_at"][0]
    stash = doc["props"][4]["at"]
    trunks = clearglue.Trunks([man[0], stash[0]], [man[1], stash[1]])
    moved, notes = clearglue.MissionPoints(cl.SolidIndex([]), None, trunks).settle(
        copy.deepcopy(doc)
    )
    mx, my = moved["objectives"][esc - 1]["enemies_at"][0]
    assert math.hypot(mx - man[0], my - man[1]) >= clearglue.TRUNK_CLEAR_M
    sx, sy = moved["props"][4]["at"]
    assert math.hypot(sx - stash[0], sy - stash[1]) >= clearglue.TRUNK_CLEAR_M
    assert len(notes) == 2


@pytest.mark.parametrize("what", WOODS)
def test_cleanup_on_every_exit(what: str) -> None:
    """Pass, fail, wasted and busted all run the one cleanup: every blip, pickup,
    prop, fire and man the mission may have made is taken away there."""
    doc = build(what, 5)
    assert isinstance(doc, dict)
    c = compiled(doc)
    assert c.entry is not None
    block = c.entry.block
    code = walk.walk(block)
    # The shell: the body, the death or arrest text, then always the cleanup.
    assert [i.opcode for i in code[:1]] == [m.OP_GOSUB]
    tail = cleanup_ops(block)
    assert tail[-1] == sm.OP_RETURN or m.OP_RETURN in tail
    assert sm.OP_REMOVE_BLIP in tail and sm.OP_REMOVE_PICKUP in tail
    objects = [p for p in doc.get("props", ()) if p["prop"] != "fire"]
    fires = [p for p in doc.get("props", ()) if p["prop"] == "fire"]
    assert tail.count(sm.OP_DELETE_OBJECT) == len(objects)
    assert tail.count(sm.OP_REMOVE_SCRIPT_FIRE) == len(fires)
    men = sum(len(o.get("enemies_at") or ()) for o in doc["objectives"] if o["type"] == "escape")
    hunt = sum(len(o.get("targets_at") or ()) for o in doc["objectives"] if o["type"] == "hunt")
    assert tail.count(sm.OP_DELETE_CHAR) == men
    assert tail.count(sm.OP_TASK_SMART_FLEE_CHAR) == men
    assert tail.count(sm.OP_MARK_CHAR_AS_NO_LONGER_NEEDED) == men + hunt
    if doc.get("time_limit_s"):
        assert sm.OP_CLEAR_ONSCREEN_TIMER in tail
