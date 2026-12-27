"""The high-ground missions (docs/research/terrain-missions.md, "The high-ground
family"): the finder's ways down from a summit into town (``descent``), the downhill
template made on them (a mountain bike at a top a car reaches, a dirt bike ridden up
where none does), its document, compiled script and cleanup. Invented data only."""

from __future__ import annotations

import math
from typing import Any, Literal

import numpy as np
import pytest

from saearth.generate import story as gs
from saearth.generate import story_terrain as st
from saearth.generate.story_templates import highground
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.scm import storymissions as sm
from saearth.scm import walk
from test_story_generator import inputs

HALF = 1500.0
BASE: dict[str, Any] = dict(
    lanes_forward=1, lanes_backward=1, width_m=6.0, width_source="default", oneway=False,
    speed_kmh=50.0,
)  # fmt: skip
TOP = (800.0, 800.0)
TOWN = (-600.0, -600.0)


def _edge(
    eid: str,
    a: str,
    b: str,
    pts: list[tuple[float, float]],
    kind: str,
    mode: Literal["vehicle", "pedestrian", "both"] = "both",
) -> RoadEdge:
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), highway=kind, mode=mode, **BASE)


def hill_graph(street_at_top: bool, other_way: bool = False) -> RoadGraph:
    """Streets through a town in the south-west, a way from the town up to the summit
    in the north-east, and with ``street_at_top`` a street past the top (the way a
    track a car drives); without, the way is a footpath and no car gets near the top.
    ``other_way``: a second footpath off the top, south and round into the town."""
    nodes = [
        RoadNode("tw", -1000.0, -600.0), RoadNode("tc", -300.0, -600.0),
        RoadNode("ts", -600.0, -1000.0), RoadNode("tn", -600.0, -200.0),
        RoadNode("tx", -600.0, -600.0), RoadNode("top", 780.0, 780.0),
    ]  # fmt: skip
    edges = [
        _edge("s1", "tw", "tx", [(-1000, -600), (-600, -600)], "residential"),
        _edge("s2", "tx", "tc", [(-600, -600), (-300, -600)], "residential"),
        _edge("s3", "ts", "tx", [(-600, -1000), (-600, -600)], "residential"),
        _edge("s4", "tx", "tn", [(-600, -600), (-600, -200)], "residential"),
        _edge(
            "k1",
            "tc",
            "top",
            [(-300, -600), (100, -100), (450, 350), (780, 780)],
            "track" if street_at_top else "path",
            "both" if street_at_top else "pedestrian",
        ),
    ]
    if other_way:
        edges.append(
            _edge("k2", "top", "ts", [(780, 780), (950, 300), (400, -500), (-600, -1000)],
                  "path", "pedestrian")
        )  # fmt: skip
    if street_at_top:
        nodes += [RoadNode("r0", 760.0, 1250.0), RoadNode("r1", 1250.0, 760.0)]
        edges.append(_edge("s5", "r0", "r1", [(760, 1250), (850, 850), (1250, 760)], "residential"))
    return RoadGraph(tuple(nodes), tuple(edges))


def heights(peak: float = 260.0) -> np.ndarray:
    axis = -HALF + np.arange(int(2 * HALF / 12.5) + 1) * 12.5
    gx, gy = np.meshgrid(axis, axis)
    hill = peak * np.exp(-((gx - TOP[0]) ** 2 + (gy - TOP[1]) ** 2) / (2 * 420.0**2))
    return np.asarray(100.0 + hill, dtype=np.float64)


def town() -> tuple[np.ndarray, ...]:
    out = []
    for i in range(8):
        for j in range(8):
            x0, y0 = TOWN[0] - 170 + 45 * i, TOWN[1] - 170 + 45 * j
            if abs(x0 + 10 - TOWN[0]) < 20 or abs(y0 + 10 - TOWN[1]) < 20:
                continue  # the streets through the middle
            out.append(np.array([[x0, y0], [x0 + 20, y0], [x0 + 20, y0 + 20], [x0, y0 + 20]]))
    return tuple(out)


def hill_inputs(
    street_at_top: bool = True, peak: float = 260.0, other_way: bool = False
) -> st.TerrainInputs:
    return st.TerrainInputs(
        half=HALF,
        heights=heights(peak),
        graph=hill_graph(street_at_top, other_way),
        buildings=town(),
    )


# ---- the finder ----------------------------------------------------------------------


def test_descent_from_a_top_a_car_reaches() -> None:
    found = st.find_features(hill_inputs())
    assert found["finder"] == st.FINDER_VERSION and "descent" in st.KINDS
    (d,) = found["features"]["descent"]
    cfg = st.rules()["kinds"]["descent"]
    assert d["drop_m"] >= cfg["min_drop_m"] and "climb" not in d
    assert d["access"]["m"] <= cfg["access_m"]
    assert math.hypot(d["at"][0] - TOP[0], d["at"][1] - TOP[1]) < 60
    assert math.hypot(d["end"][0] - TOWN[0], d["end"][1] - TOWN[1]) < 320  # a town street
    assert cfg["min_length_m"] <= d["length_m"] <= cfg["max_length_m"]
    assert d["offroad_m"] >= cfg["min_offroad_share"] * d["length_m"]
    zs = [p[2] for p in d["points"]]
    assert zs[0] - zs[-1] == pytest.approx(d["drop_m"], abs=0.2)
    assert {p[3] for p in d["points"]} <= {"trail", "street"}


def test_descent_without_a_car_near_the_top_rides_up_first() -> None:
    # The only way off the top is the way up: riding back down it is no run.
    alone = st.find_features(hill_inputs(street_at_top=False))
    assert alone["counts"]["descent"] == 0
    (d,) = st.find_features(hill_inputs(street_at_top=False, other_way=True))["features"]["descent"]
    climb = d["climb"]
    assert "access" not in d
    assert (
        climb["gain_m"] > 100
        and climb["max_grade"] <= st.rules()["kinds"]["descent"]["climb_max_grade"]
    )
    # Upward: from where it leaves the streets to the top of the descent.
    assert climb["points"][0][2] < climb["points"][-1][2]
    assert climb["points"][-1][:2] == pytest.approx(d["points"][0][:2], abs=1.0)
    # The run goes down the other way, not back down the way up.
    assert st._retraced(d["points"], climb["points"]) <= 0.1
    assert any(abs(p[0] - 950) < 40 and abs(p[1] - 300) < 40 for p in d["points"])


def test_a_small_hill_gives_no_descent() -> None:
    low = st.find_features(hill_inputs(peak=95.0))
    assert low["counts"]["descent"] == 0
    assert st.find_features(hill_inputs()) == st.find_features(hill_inputs())


# ---- the template ----------------------------------------------------------------------


def _descent(fid: str, top: tuple[float, float], climb: bool) -> dict[str, Any]:
    """A straight way down from ``top`` 2.5 km to the south-west, 25 m a point."""
    pts = []
    for k in range(101):
        f = k / 100.0
        x, y = top[0] - 1770.0 * f, top[1] - 1770.0 * f
        pts.append([round(x, 1), round(y, 1), round(400.0 - 230.0 * f, 1),
                    "street" if k > 80 else "trail"])  # fmt: skip
    doc: dict[str, Any] = {
        "id": fid, "kind": "descent", "at": pts[0][:2], "summit": "high_ground:x",
        "z": 400.0, "end": pts[-1][:2], "end_z": 170.0, "drop_m": 230.0, "length_m": 2500,
        "offroad_m": 2000, "climb_m": 0.0, "longest_climb_m": 0.0, "max_grade": 0.12,
        "points": pts,
    }  # fmt: skip
    if climb:
        up = [
            [top[0] + 25.0 * k, top[1] + 10.0 * k, 250.0 + 6.0 * (40 - k)]
            for k in range(40, -1, -1)
        ]
        doc["climb"] = {"from": up[0][:2], "length_m": 1080, "gain_m": 240.0, "max_grade": 0.24,
                        "points": up}  # fmt: skip
    else:
        doc["access"] = {"at": pts[0][:2], "m": 0}
    return doc


def descent_doc() -> dict[str, Any]:
    return {
        "format": 1,
        "kind": "story_terrain",
        "finder": st.FINDER_VERSION,
        "features": {
            "descent": [
                _descent("descent:1200_1400", (1200.0, 1400.0), climb=False),
                _descent("descent:-200_1900", (-200.0, 1900.0), climb=True),
            ]
        },
    }


@pytest.fixture(scope="module")
def hill_story() -> gs.StoryResult:
    return gs.generate_story(inputs(terrain=descent_doc()), "long")


def _downhills(story: gs.StoryResult) -> list[dict[str, Any]]:
    return [d for d in story.missions.values() if d["template"] == "downhill"]


def test_downhill_needs_a_descent(hill_story: gs.StoryResult) -> None:
    t = {t["id"]: t for t in gs.templates()["templates"]}["downhill"]
    assert gs.offered(inputs(terrain=descent_doc()), t)
    assert not gs.offered(inputs(), t)
    no_way = descent_doc()
    no_way["features"]["descent"] = []
    assert not gs.offered(inputs(terrain=no_way), t)
    assert len(_downhills(hill_story)) == 2  # both ways down, each once


def test_downhill_documents(hill_story: gs.StoryResult) -> None:
    by_model = {d["objectives"][0]["vehicle"]["model"]: d for d in _downhills(hill_story)}
    assert set(by_model) == {highground.MOUNTAIN_BIKE, highground.SANCHEZ}
    mtb = by_model[highground.MOUNTAIN_BIKE]
    assert [o["type"] for o in mtb["objectives"]] == ["get_vehicle", "course"]
    get, down = mtb["objectives"]
    assert get["leave_s"] >= 12 and get["warn_text"] and get["left_text"] and get["wrecked_text"]
    assert down["in_vehicle"] and down["seconds"] >= 120 and mtb["time_out_text"]
    assert 8 <= len(down["points"]) <= highground.MAX_CHECKPOINTS
    assert not mtb["time_limit_s"] and mtb.get("briefing")
    dirt = by_model[highground.SANCHEZ]
    assert [o["type"] for o in dirt["objectives"]] == ["get_vehicle", "course", "course"]
    _, up, down = dirt["objectives"]
    assert not up.get("seconds") and down["seconds"] >= 60
    # The ride up ends where the timed run starts: at the top.
    assert math.hypot(up["points"][-1][0] + 200, up["points"][-1][1] - 1900) < 1
    for doc in (mtb, dirt):
        assert sm.validate_mission(doc, check_refs=False) == []
        for line in [o["text"] for o in doc["objectives"]] + list(doc.get("briefing", ())):
            assert len(line) <= 100 and "{" not in line


def test_every_downhill_point_is_settled(hill_story: gs.StoryResult) -> None:
    for doc in _downhills(hill_story):
        placed = {p.where for p in sm.placed_points(doc)}
        reach = {w for w, _ in sm.reach_points(doc)}
        assert "objective 1 vehicle at" in placed and "objective 1 vehicle at" in reach
        for k, ob in enumerate(doc["objectives"], start=1):
            for j in range(1, len(ob.get("points") or ()) + 1):
                assert f"objective {k} point {j}" in placed
        car = next(p for p in sm.placed_points(doc) if p.where == "objective 1 vehicle at")
        assert car.kind == sm.VEHICLE


def _ops(block: bytes) -> list[int]:
    return [i.opcode for i in walk.walk(block)]


def test_downhill_script_and_cleanup(hill_story: gs.StoryResult) -> None:
    numbers = {k: int(d["number"]) for k, d in hill_story.missions.items()}
    for doc in _downhills(hill_story):
        compiled = sm.compile_mission(doc, ground=lambda x, y: 5.0, numbers=numbers)
        assert compiled.entry is not None, compiled.problems
        code = walk.walk(compiled.entry.block)
        assert walk.check_targets(code, 0) == []
        ops = [i.opcode for i in code]
        courses = [o for o in doc["objectives"] if o["type"] == "course"]
        cps = sum(len(o["points"]) for o in courses)
        # One checkpoint a point, deleted when reached; one guarded delete per course in
        # the cleanup, which every end (passed, failed, wasted, busted) runs.
        assert ops.count(sm.OP_CREATE_CHECKPOINT) == cps
        assert ops.count(sm.OP_DELETE_CHECKPOINT) == cps + len(courses)
        assert ops.count(sm.OP_CREATE_CAR) == 1 and sm.OP_MARK_CAR_AS_NO_LONGER_NEEDED in ops
        assert sm.OP_CLEAR_ONSCREEN_TIMER in ops
        get = doc["objectives"][0]
        lines = set(compiled.text.values())
        assert {
            get["warn_text"],
            get["left_text"],
            get["wrecked_text"],
            doc["time_out_text"],
        } <= lines
        # Every blip the mission makes is removed in the cleanup.
        cleanup = [i for i in code if i.pos >= _cleanup_pos(compiled.entry.block)]
        assert any(i.opcode == sm.OP_REMOVE_BLIP for i in cleanup)
        assert sum(1 for i in cleanup if i.opcode == sm.OP_DELETE_CHECKPOINT) == len(courses)


def _cleanup_pos(block: bytes) -> int:
    """Where the cleanup starts (``missions.mission_shell``: the body's GOSUB returns
    from a pass or a fail, the dead path's from wasted or busted, and both then GOSUB
    the cleanup): after the second RETURN of the block, the dead path's."""
    code = walk.walk(block)
    rets = [i.pos for i in code if i.opcode == 0x0051]
    assert len(rets) == 3  # the body, the dead path, the cleanup
    return rets[1]


def test_remake_keeps_a_downhill_whole(hill_story: gs.StoryResult) -> None:
    order = [c["id"] for c in hill_story.chain]
    mid = next(k for k, d in hill_story.missions.items() if d["template"] == "downhill")
    got = gs.remake_mission(
        inputs(terrain=descent_doc()), hill_story.missions, order, mid, "place", 1, "long"
    )
    assert isinstance(got, dict) and got["template"] == "downhill"
