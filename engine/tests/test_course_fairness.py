"""Fixes from the night2 in-game validation (2026-12-27): every mission clock carries
the stock short label, the vehicle courses' clocks are fair by rule, a vehicle course runs without
walkers or traffic and puts them back on every way out, camp fires are lit near and
kept burning, props sit on the ground, the opening's help boxes keep off mission
screens, and the finder's trail rule. Invented data; the stock facts the fixes rest on
are read from the user's files and skip without ``SAEARTH_SA_INSTALL``."""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

import pytest

from saearth.generate import roadlook
from saearth.generate import story as gs
from saearth.generate import story_terrain as st
from saearth.generate.story_templates import kit, offroad
from saearth.generate.street_style import (
    DEFAULT_STREET_STYLE,
    UNPAVED_ROLES,
    load_street_style,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm import missions as m
from saearth.scm import storymissions as sm
from saearth.scm import walk

DISPLAY_TIMER = 0x03C3
SET_PED_DENSITY = 0x03DE
SET_CAR_DENSITY = 0x01EB
GOSUB = 0x0050


def _code(doc: dict[str, Any], ground: Any = None) -> list[walk.Instruction]:
    c = sm.compile_mission(doc, ground=ground or (lambda x, y: 5.0))
    assert c.entry is not None, c.problems
    code = walk.walk(c.entry.block)
    assert walk.check_targets(code, 0) == []
    return code


def _cleanup_start(code: list[walk.Instruction]) -> int:
    """Position of the cleanup: the target of the shell's last GOSUB (pass, fail, wasted
    and busted all end there, ``missions.mission_shell``)."""
    gosubs = [i for i in code[:8] if i.opcode == GOSUB]
    return abs(gosubs[-1].targets()[0][1])


BIKE = {"model": 468, "at": [100.0, 100.0], "heading": 0.0}


def course_doc(**over: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "id": "mission:course_test",
        "number": 70,
        "title": "Dirt Track",
        "template": "dirt_race",
        "start": {"at": [0.0, 0.0]},
        "time_limit_s": 0,
        "reward": {"money": 500},
        "fail": [],
        "objectives": [
            {
                "type": "get_vehicle",
                "vehicle": BIKE,
                "leave_s": 20,
                "text": "Get on the dirt bike at the start of the trail.",
            },
            {
                "type": "course",
                "points": [[150.0, 150.0], [300.0, 200.0], [450.0, 250.0]],
                "radius": 8,
                "in_vehicle": True,
                "seconds": 120,
                "text": "Follow the checkpoints down the trail. Don't stop.",
            },
            {
                "type": "defend",
                "at": [460.0, 260.0],
                "radius": 20,
                "attackers": {"model": 105, "count": 2, "weapon": "pistol"},
                "seconds": 30,
                "text": "Hold the spot until they give up.",
            },
        ],
    }
    doc.update(over)
    return doc


# ---- D1: the clock's label ---------------------------------------------------------------


@pytest.mark.parametrize("limit", [0, 300])
def test_every_clock_shows_the_stock_short_label(limit: int) -> None:
    """The mission clock, a course's clock and a hold's clock all show the stock "Time"
    of the MAIN table (``missions.STOCK_TIME``), never an objective's whole line."""
    doc = course_doc()
    if limit:
        # A mission clock: the course has no clock of its own then, nor the hold.
        doc.update(time_limit_s=limit, fail=["time_out"])
        del doc["objectives"][1]["seconds"]
    code = _code(doc)
    timers = [i for i in code if i.opcode == DISPLAY_TIMER]
    assert len(timers) == (1 if limit else 2)
    assert {i.operands[2].value for i in timers} == {m.STOCK_TIME}


def test_the_stock_time_label_is_short_and_in_main(sa_install: Path) -> None:
    from saearth.writers.gxt import read_gxt

    gxt = read_gxt(sa_install / "text" / "american.gxt")
    assert gxt.main.get(m.STOCK_TIME) == b"Time"


# ---- D2: fair clocks ---------------------------------------------------------------------

SPEEDS = gs._rules()["course_speed_mps"]
PAIRS = [(v, g) for v, grounds in SPEEDS.items() if v != "about" for g in grounds]


@pytest.mark.parametrize(("vehicle", "ground"), PAIRS)
def test_no_row_asks_more_than_a_good_run(vehicle: str, ground: str) -> None:
    """On every row, the average the clock asks is at most the good run's speed (so a
    good run passes, with the row's margin to spare); on the first row it is at most the
    first-time speed and leaves the first row's margin on top."""
    first, good = SPEEDS[vehicle][ground]
    assert 0 < first < good
    rows = gs._rows()
    full = float(gs._rules()["course_margin_full_s"])
    for metres in (800.0, 1650.0, 4000.0):
        # The row's margin, all of it on a course a good run takes ``full`` s or longer
        # over, that share of it on a shorter one (a short course is not mostly margin).
        share = min(1.0, metres / good / full)
        for k, row in enumerate(rows):
            t = kit.course_time(metres, vehicle, ground, row)
            margin = float(row["margin_s"]) * share
            assert metres / t <= good + 1e-9
            assert t - metres / good >= margin - 1e-6
            if k == 0:
                assert t - metres / first >= margin - 1e-6
        # Harder rows never give more time.
        times = [kit.course_time(metres, vehicle, ground, r) for r in rows]
        assert times == sorted(times, reverse=True)
    paces = [float(r["course_pace"]) for r in rows]
    assert (paces[0], paces[-1]) == (0.0, 1.0)


def test_the_night2_dirt_course_is_fair() -> None:
    """The course of the night2 run: 1,650 m of wooded trail. A steady 13 m/s took 126 s
    and failed the 120 s clock; now the last row asks at most 12 m/s and the first row
    leaves a first-time rider at 8 m/s 40 s to spare."""
    course = {"wooded_share": 0.99, "max_grade": 0.3}
    assert offroad.ground(course) == "trail"
    rows = gs._rows()
    hard = kit.course_time(1650.0, "dirt_bike", "trail", rows[-1])
    easy = kit.course_time(1650.0, "dirt_bike", "trail", rows[0])
    assert hard >= 1650.0 / 13.0 + 20
    assert 1650.0 / hard <= 12.0
    assert easy >= 1650.0 / 8.0 + 40
    assert offroad.ground({"wooded_share": 0.1, "max_grade": 0.09}) == "track"


def _handling_top(sa_install: Path) -> dict[str, float]:
    """fMaxVelocity (column 13) of each handling.cfg line, by handling name."""
    out = {}
    for line in (sa_install / "data" / "handling.cfg").read_text(errors="replace").splitlines():
        parts = line.split()
        if len(parts) > 13 and parts[0][0].isalpha() and parts[0].isupper():
            try:
                out[parts[0]] = float(parts[12])
            except ValueError:
                continue
    return out


HANDLING = {
    "dirt_bike": "DIRTBIKE",
    "quad": "QUADBIKE",
    "mountain_bike": "MTB",
    "sandking": "SANDKING",
    "bf_injection": "BFINJECT",
    "dinghy": "DINGHY",
    "speeder": "SPEEDER",
    "jetmax": "CUPBOAT",
}


def test_course_speeds_stay_well_under_the_vehicles_tops(sa_install: Path) -> None:
    tops = _handling_top(sa_install)
    for vehicle, name in HANDLING.items():
        top_mps = tops[name] / 3.6
        for _first, good in SPEEDS[vehicle].values():
            assert good <= 0.5 * top_mps, (vehicle, good, top_mps)


# ---- D3: no walkers or traffic on a vehicle course --------------------------------------


def test_a_vehicle_course_clears_walkers_and_traffic_and_puts_them_back() -> None:
    code = _code(course_doc())
    dens = [
        (i.pos, i.opcode, i.operands[0].value)
        for i in code
        if i.opcode in (SET_PED_DENSITY, SET_CAR_DENSITY)
    ]
    cleanup = _cleanup_start(code)
    body = [d for d in dens if d[0] < cleanup]
    tail = [d for d in dens if d[0] >= cleanup]
    # Off at the course's start, on again at its end.
    assert [(o, v) for _, o, v in body] == [
        (SET_PED_DENSITY, 0.0),
        (SET_CAR_DENSITY, 0.0),
        (SET_PED_DENSITY, 1.0),
        (SET_CAR_DENSITY, 1.0),
    ]
    # And on again in the cleanup, which a pass, a fail, a death and an arrest all run.
    assert sorted((o, v) for _, o, v in tail) == [(SET_CAR_DENSITY, 1.0), (SET_PED_DENSITY, 1.0)]


def test_a_course_on_foot_leaves_the_streets_alone() -> None:
    doc = course_doc()
    doc["objectives"] = [dict(doc["objectives"][1], in_vehicle=False)]
    code = _code(doc)
    assert not [i for i in code if i.opcode in (SET_PED_DENSITY, SET_CAR_DENSITY)]


def test_the_density_commands_as_stock_uses_them(sa_install: Path) -> None:
    from saearth.scm import opcodes, reader

    data = (sa_install / "data" / "script" / "main.scm").read_bytes()
    script = reader.read_main(data)
    seen: dict[int, set[object]] = {SET_PED_DENSITY: set(), SET_CAR_DENSITY: set()}
    for block in (script.main, *script.missions):
        for ins in block.code:
            if ins.opcode in seen:
                assert len(ins.instruction.operands) == 1
                seen[ins.opcode].add(ins.instruction.operands[0].value)
    for op, values in seen.items():
        assert opcodes.PARAM_COUNTS[op] == 1
        assert {0.0, 1.0} <= values, hex(op)


# ---- D4 and D6: camp fire and props ------------------------------------------------------


def _slope(x: float, y: float) -> float:
    """Ground rising 0.25 m per metre to the east."""
    return 50.0 + 0.25 * x


def camp_doc() -> dict[str, Any]:
    doc = course_doc(time_limit_s=0, fail=[])
    doc["objectives"] = [
        {"type": "go_to", "at": [0.0, 0.0], "radius": 10, "text": "Get to the woods."},
        {
            "type": "hunt",
            "area": {"at": [300.0, 0.0], "radius": 60},
            "targets_at": [[310.0, 5.0], [290.0, -5.0]],
            "enemies": {"model": 105, "weapon": "pistol"},
            "text": "Search the woods around the marker. Kill the whole crew.",
        },
    ]
    doc["props"] = [
        {"prop": "fire", "at": [300.0, 0.0], "objective": 2},
        {"prop": "crate", "at": [302.0, 2.0], "heading": 45.0, "objective": 2},
        {"prop": "woodpile", "at": [297.5, 0.0], "heading": 0.0, "objective": 2},
        {"prop": "chair", "at": [300.0, 3.0, 40.0], "objective": 2},
    ]
    return doc


def test_props_sit_at_the_lowest_ground_under_them_never_lifted() -> None:
    code = _code(camp_doc(), ground=_slope)
    made = {
        int(i.operands[0].value): tuple(float(o.value) for o in i.operands[1:4])  # type: ignore[arg-type]
        for i in code
        if i.opcode == sm.OP_CREATE_OBJECT
    }
    for name, at, heading in (("crate", (302.0, 2.0), 45.0), ("woodpile", (297.5, 0.0), 0.0)):
        model, box = sm.PROPS[name]
        x, y, z = made[model]
        corners = sm._footprint(at[0], at[1], heading, box)
        lowest = min(_slope(px, py) for px, py in corners)
        assert (x, y) == at
        # CREATE_OBJECT puts the collision box's bottom at z: the lowest corner's ground,
        # a little sunk, and never the old lift of the model's lowest vertex on top.
        assert z == pytest.approx(lowest - sm.PROP_SINK_M, abs=0.01)
        assert z < _slope(*at)
    # A height given in the document is where the bottom goes.
    assert made[sm.PROPS["chair"][0]][2] == 40.0


def test_a_camp_fire_is_lit_near_and_kept_burning() -> None:
    code = _code(camp_doc(), ground=_slope)
    fires = [i for i in code if i.opcode == sm.OP_START_SCRIPT_FIRE]
    cleanup = _cleanup_start(code)
    # Not lit when its objective starts: the only fires are in the props subroutine,
    # which every wait calls.
    sub = next(i.pos for i in code if i.opcode == sm.OP_START_SCRIPT_FIRE)
    calls = [i for i in code if i.opcode == GOSUB and i.targets() and abs(i.targets()[0][1]) <= sub]
    assert len(calls) >= 3  # at the objective's start and in the waits
    assert len(fires) == 2 and all(f.pos < cleanup for f in fires)
    # Lit once the player is within PROP_NEAR_M of it ...
    k = next(j for j, i in enumerate(code) if i is fires[0])
    near = [i for i in code[k - 6 : k] if i.opcode == sm.OP_LOCATE_CHAR_ANY_MEANS_2D]
    assert near and near[0].operands[3].value == sm.PROP_NEAR_M
    # ... at the ground there, size 1, not spreading.
    x, y, z, spread, size = (o.value for o in fires[0].operands[:5])
    assert (x, y, z, spread, size) == (300.0, 0.0, _slope(300.0, 0.0), 0, sm.PROP_FIRE_SIZE)
    # Lit again when it has gone out or its time is up: a new fire, then the old removed.
    k2 = next(j for j, i in enumerate(code) if i is fires[1])
    before = [i.opcode for i in code[k2 - 8 : k2]]
    assert sm.OP_IS_SCRIPT_FIRE_EXTINGUISHED in before
    assert any(
        i.opcode == sm.OP_IS_INT_LVAR_GREATER_THAN_NUMBER_
        and i.operands[1].value == sm.PROP_FIRE_REFRESH_MS
        for i in code[k2 - 8 : k2]
    )
    after = [i.opcode for i in code[k2 + 1 : k2 + 4]]
    assert after[:2] == [sm.OP_REMOVE_SCRIPT_FIRE, sm.OP_SET_LVAR_INT_TO_LVAR_INT]
    # The cleanup removes the fire burning at the end (one handle, always the current).
    tail = [i for i in code if i.pos >= cleanup]
    assert [i.opcode for i in tail].count(sm.OP_REMOVE_SCRIPT_FIRE) == 1


def test_a_mission_without_a_fire_has_no_props_subroutine() -> None:
    doc = camp_doc()
    doc["props"] = [p for p in doc["props"] if p["prop"] != "fire"]
    code = _code(doc, ground=_slope)
    assert not [i for i in code if i.opcode == sm.OP_START_SCRIPT_FIRE]
    assert [i.opcode for i in code[:8]].count(GOSUB) == [i.opcode for i in code].count(GOSUB)


def test_hay_stacks_stand_level_at_their_lowest_ground() -> None:
    doc = course_doc(time_limit_s=0, fail=[])
    doc["template"] = "field_burn"
    doc["objectives"] = [
        {
            "type": "burn",
            "targets_at": [[100.0, 0.0]],
            "heading": 0.0,
            "catch_m": 4,
            "weapon": "molotov",
            "ammo": 6,
            "text": "Burn the hay.",
        }
    ]
    code = _code(doc, ground=_slope)
    bales = [i for i in code if i.opcode == sm.OP_CREATE_OBJECT]
    assert len(bales) == len(sm.BALE_STACK)
    _, box = sm.BALE
    under = [
        q
        for along, up in sm.BALE_STACK
        if up == 0.0
        for q in sm._footprint(100.0 + along, 0.0, 0.0, box)
    ]
    base = min(_slope(x, y) for x, y in under) - sm.PROP_SINK_M
    for ins, (_, up) in zip(bales, sm.BALE_STACK, strict=True):
        assert float(ins.operands[3].value) == pytest.approx(base + up, abs=0.01)  # type: ignore[arg-type]


# ---- D: the opening's help boxes ---------------------------------------------------------


def test_opening_help_waits_for_quiet_and_goes_when_a_mission_starts() -> None:
    from saearth.scm.minimal import Assembler

    ms = m.MissionScript((), opening=(("SAEOP01", "one"), ("SAEOP02", "two")))
    asm = Assembler()
    asm.op(m.OP_WAIT, 0)  # no jump may land on offset 0
    ms.emit_opening(asm)
    asm.op(m.OP_GOTO, m._l("op_start"))
    code = walk.walk(asm.assemble_mission())
    ops = [i.opcode for i in code]
    prints = [k for k, o in enumerate(ops) if o == m.OP_PRINT_HELP_FOREVER]
    assert len(prints) == 2
    for k in prints:
        # Before each box: the quiet test on the thread's timer, longer than the 5 s
        # pass or fail print.
        quiet = [i for i in code[k - 4 : k] if i.opcode == m.OP_IS_INT_LVAR_GREATER_THAN_NUMBER]
        assert quiet and quiet[0].operands[1].value == m.OPENING_QUIET_MS > 5000
        assert quiet[0].operands[0].value == 32
    # While a box is up the mission flag is watched; a start clears it at once.
    flag_tests = [
        i
        for i in code
        if i.opcode == m.OP_IS_INT_VAR_EQUAL_TO_NUMBER and i.operands[0].value == m.MISSION_FLAG
    ]
    assert len(flag_tests) == 4  # before and while each of the two boxes
    assert ops.count(m.OP_CLEAR_HELP) == 4  # shown in full, or cut short


# ---- D3: the finder's trail ---------------------------------------------------------------

BASE: dict[str, Any] = dict(
    lanes_forward=1, lanes_backward=1, width_m=3.0, width_source="default", oneway=False,
    speed_kmh=20.0,
)  # fmt: skip


def _edge(
    eid: str,
    a: str,
    b: str,
    pts: list[tuple[float, float]],
    highway: str,
    mode: Literal["vehicle", "pedestrian", "both"] = "pedestrian",
    surface: str | None = None,
    subclass: str | None = None,
) -> RoadEdge:
    return RoadEdge(
        id=eid, start=a, end=b, points=tuple(pts), highway=highway, mode=mode,
        surface=surface, subclass=subclass, source_id=eid, **BASE,
    )  # fmt: skip


def trail_graph() -> RoadGraph:
    """A lone untagged path in the hills; a campus path with walks all round it; a dirt
    path; a paved path; a track; a sidewalk."""
    nodes = [RoadNode(f"n{k}", 0.0, 0.0) for k in range(20)]
    edges = [
        _edge("lone", "n0", "n1", [(-1000, 1000), (-1000, 1600)], "path"),
        _edge("campus", "n2", "n3", [(500, 0), (500, 600)], "path"),
        *(
            _edge(f"walk{j}", f"n{4 + j}", f"n{5 + j}", [(420 + 40 * j, 0), (420 + 40 * j, 600)],
                  "footway")
            for j in range(5)
            if 420 + 40 * j != 500
        ),
        _edge("dirt", "n12", "n13", [(1000, -1000), (1000, -400)], "path", surface="dirt"),
        _edge("paved", "n14", "n15", [(-1000, -1000), (-1000, -400)], "path", surface="asphalt"),
        _edge("track", "n16", "n17", [(0, -1000), (0, -400)], "track", mode="both"),
        _edge("sidewalk", "n18", "n19", [(200, -1000), (200, -400)], "footway",
              surface="dirt", subclass="sidewalk"),
    ]  # fmt: skip
    return RoadGraph(tuple(nodes), tuple(edges))


def test_trail_is_dirt_or_a_lone_path_never_a_park_walk() -> None:
    cfg = st.rules()["kinds"]["offroad"]
    got = st.trail_edges(trail_graph(), cfg)
    assert {"lone", "dirt", "track"} <= got
    assert not got & {"campus", "paved", "sidewalk"}
    assert not any(e.startswith("walk") for e in got)


def test_a_lone_path_with_walks_added_round_it_stops_being_trail() -> None:
    cfg = copy.deepcopy(st.rules()["kinds"]["offroad"])
    g = trail_graph()
    assert "lone" in st.trail_edges(g, cfg)
    rule = replace(roadlook.LONE_TRAIL, max_other_m=-1.0)
    assert "lone" not in st.trail_edges(g, cfg, rule)
    assert math.isfinite(roadlook.LONE_TRAIL.radius_m)


def test_trail_is_exactly_what_the_build_draws_as_dirt() -> None:
    """The finder's trail and the streetscape's walk look come from one rule: every way
    counted as trail is drawn with an unpaved look (a road as a track, a walk as gravel
    or dirt), and no walk drawn unpaved is left out of the trail (sidewalks aside)."""
    g = trail_graph()
    trails = st.trail_edges(g, st.rules()["kinds"]["offroad"])
    lone = roadlook.lone_trail_ids(g)
    for preset in ("ne-us-small-town", None):
        style = load_street_style(preset) if preset else DEFAULT_STREET_STYLE
        for e in g.edges:
            if e.for_vehicles:
                drawn_dirt = roadlook.road_look(e).startswith("track")
            else:
                drawn_dirt = style.walk_role(e.surface, e.id in lone) in UNPAVED_ROLES
            if e.id in trails:
                assert drawn_dirt, e.id
            elif (e.subclass or "") not in roadlook.SIDEWALK_SUBCLASSES:
                assert not drawn_dirt, e.id
    assert "lone" in trails and "campus" not in trails


def test_every_unpaved_surface_draws_an_unpaved_walk_in_every_preset() -> None:
    presets = sorted(
        p.stem for p in (Path(__file__).resolve().parents[2] / "data" / "presets").glob("*.txt")
    )
    assert presets
    for preset in presets:
        style = load_street_style(preset)
        for surface in sorted(roadlook.UNPAVED_SURFACES):
            assert style.look_role(surface) in UNPAVED_ROLES, (preset, surface)
        assert style.walk_role(None, True) == "dirt"
        assert style.walk_role(None, False) == "walk"
        assert style.walk_role("asphalt", True) == "asphalt"


def test_a_way_down_takes_the_street_not_the_sidewalk_beside_it() -> None:
    """A sidewalk joined at both ends of a town street, the way the finder's old count
    took for trail: the way down now runs on the street."""
    import test_story_highground as hg

    graph = hg.hill_graph(True)
    side = RoadEdge(
        id="sw", start="tc", end="tx",
        points=((-300.0, -600.0), (-300.0, -605.0), (-600.0, -605.0), (-600.0, -600.0)),
        highway="footway", mode="pedestrian", subclass="sidewalk", **BASE,
    )  # fmt: skip
    inputs = replace(hg.hill_inputs(), graph=RoadGraph(graph.nodes, (*graph.edges, side)))
    (d,) = st.find_features(inputs)["features"]["descent"]
    beside = [p for p in d["points"] if -590 < p[0] < -310 and abs(p[1] + 600) < 20]
    assert beside, "the way down passes along that street"
    assert all(abs(p[1] + 600) < 1.0 for p in beside)


def test_a_camp_centre_is_the_most_level_point_near_it() -> None:
    """On a slope with a level terrace 25 m from the best hiding spot, the camp's centre
    (where its fire and props go) moves onto the terrace; without the reach it stays."""
    from types import SimpleNamespace

    import numpy as np

    import test_story_terrain as tt

    cell = 12.5
    h = tt.heights()
    axis = -tt.HALF + np.arange(h.shape[0]) * cell
    gx, gy = np.meshgrid(axis, axis)
    z = 100.0 + 0.3 * gx
    tx, ty = -800.0, -800.0  # the terrace, on grid points
    flat = np.hypot(gx - tx, gy - ty) <= 1.5 * cell
    z[flat] = 100.0 + 0.3 * tx
    inputs = tt.terrain_inputs(heights=z)
    s = SimpleNamespace(g=st._grid(inputs, cell))
    # The best-scored spot two cells west of the terrace, hiding places all round.
    pts = [(tx - 2 * cell, ty), (tx, ty)]
    pts += [(tx + 40.0 * math.cos(a), ty + 40.0 * math.sin(a)) for a in np.linspace(0, 6, 8)]
    xs = np.array([p[0] for p in pts])
    ys = np.array([p[1] for p in pts])
    score = np.array([10.0, 1.0] + [0.5] * 8)
    cfg = dict(st.rules()["kinds"]["woods"])
    (camp,) = st._camps(s, xs, ys, score, [], {**cfg, "max_camps": 1})  # type: ignore[arg-type]
    assert camp["at"] == [tx, ty]
    (stay,) = st._camps(s, xs, ys, score, [], {**cfg, "max_camps": 1, "camp_level_reach_m": 0})  # type: ignore[arg-type]
    assert stay["at"] == [tx - 2 * cell, ty]
