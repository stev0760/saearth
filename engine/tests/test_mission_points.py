"""Mission and job points stand on the surface the player can stand on and clear of drawn
solid things (validation D1: a collect pickup at the foot of a porch stair stood 1.2 m
under the drawn treads, out of reach). Synthetic geometry only."""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import numpy as np

from saearth.build.glue import clearglue
from saearth.generate import clearance as cl
from saearth.scm import storymissions as sm

DATUM = 100.0


def box_mesh(x0: float, y0: float, x1: float, y1: float, z: float) -> SimpleNamespace:
    """A flat top at real height ``z`` over the rectangle (two triangles), as a tile of
    a collision mesh."""
    pos = np.array([[x0, y0, z], [x1, y0, z], [x1, y1, z], [x0, y1, z]], dtype=np.float64)
    return SimpleNamespace(positions=pos, triangles=np.array([[0, 1, 2], [0, 2, 3]]))


def flat(height: float):  # type: ignore[no-untyped-def]
    return lambda x, y: height


def stair_index(x0: float, y0: float, x1: float, y1: float) -> cl.SolidIndex:
    tris = np.array(
        [[[x0, y0], [x1, y0], [x1, y1]], [[x0, y0], [x1, y1], [x0, y1]]], dtype=np.float64
    )
    return cl.SolidIndex([], [cl.Triangles("stair", tris)])


def mission(
    *objectives: dict[str, Any],
    start: tuple[float, float] = (0.0, -40.0),
    contact: str | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "id": "mission:test",
        "number": 64,
        "title": "Test",
        "start": {"at": list(start), "heading": 0.0},
        "objectives": list(objectives),
    }
    if contact:
        doc["contact"] = contact
    return doc


# --- the surface the player stands on ------------------------------------------------------


def test_a_point_on_a_porch_deck_stands_on_the_deck_not_the_terrain() -> None:
    # Terrain at game height 2.0; a porch deck 1.2 m over it on x 0..4, y 0..2; a
    # porch roof 3.0 m over it on the same rectangle; heights drawn in real metres.
    deck = box_mesh(0, 0, 4, 2, DATUM + 3.2)
    roof = box_mesh(0, 0, 4, 2, DATUM + 5.0)
    ground = clearglue.StandGround(flat(2.0), ({0: deck}, {1: roof}), DATUM)
    assert math.isclose(ground(2.0, 1.0), 3.2)  # on the deck, under the roof
    assert math.isclose(ground(2.0, 5.0), 2.0)  # off the deck: the terrain


def test_a_drawn_top_with_headroom_under_it_is_not_where_the_player_stands() -> None:
    # A footbridge 4 m over the ground and a sidewalk a kerb up.
    bridge = box_mesh(0, 0, 10, 3, DATUM + 4.0)
    walk = box_mesh(20, 0, 30, 3, DATUM + 0.15)
    ground = clearglue.StandGround(flat(0.0), ({0: bridge, 1: walk},), DATUM)
    assert ground(5.0, 1.0) == 0.0
    assert math.isclose(ground(25.0, 1.0), 0.15)
    assert ground(5.0, 1.0) < cl.STAND_HEADROOM_M


def test_no_drawn_mesh_leaves_the_base_ground() -> None:
    ground = clearglue.StandGround(flat(7.5), (None, {}), DATUM)
    assert ground(1.0, 1.0) == 7.5


# --- clear of drawn solids -----------------------------------------------------------------


def test_a_pickup_on_a_stair_moves_off_it_and_says_so() -> None:
    idx = stair_index(0, 0, 2, 3)
    doc = mission({"type": "collect", "at": [1.0, 1.5], "text": "Get it."})
    points = clearglue.MissionPoints(idx)
    out, notes = points.settle(doc)
    x, y = out["objectives"][0]["at"]
    assert (x, y) != (1.0, 1.5)
    assert idx.clear(x, y, cl.MISSION_CLEAR_M, cl.SOLIDS_FOR[cl.MISSION])
    assert math.hypot(x - 1.0, y - 1.5) <= clearglue.MISSION_REACH_M
    assert len(notes) == 1 and "objective 1 at" in notes[0] and "stair" in notes[0]
    assert doc["objectives"][0]["at"] == [1.0, 1.5]  # the document itself is untouched
    assert points.changed == notes
    assert [s.kind for s in points.spots] == [cl.MISSION, cl.MISSION]
    # Settling is deterministic.
    again, _ = clearglue.MissionPoints(idx).settle(doc)
    assert again == out


def test_clear_points_and_points_with_a_height_given_by_hand_stay() -> None:
    idx = stair_index(0, 0, 2, 3)
    doc = mission(
        {"type": "go_to", "at": [20.0, 20.0], "text": "Go."},
        {"type": "collect", "at": [1.0, 1.5, 5.0], "text": "On the stair, by hand."},
    )
    out, notes = clearglue.MissionPoints(idx).settle(doc)
    assert out == doc and notes == []


def test_a_point_with_no_clear_ground_in_reach_is_named_in_plain_words() -> None:
    big = cl.Solid("building", "b1", (np.array([[-50, -50], [50, -50], [50, 50], [-50, 50]]),))
    idx = cl.SolidIndex([big])
    doc = mission({"type": "collect", "at": [0.0, 0.0], "text": "Get it."}, start=(80.0, 0.0))
    points = clearglue.MissionPoints(idx)
    out, notes = points.settle(doc)
    assert out["objectives"][0]["at"] == [0.0, 0.0]
    assert len(notes) == 1
    assert "inside a drawn building (b1)" in notes[0] and "left where it is" in notes[0]
    clashes = cl.audit(points.spots, idx)
    assert len(clashes) == 1 and clashes[0].spot.kind == cl.MISSION
    (finding,) = clearglue.findings(clashes)
    assert "A mission point" in finding.statement


def test_a_mission_car_keeps_its_whole_box_clear() -> None:
    # A wall 1 m east of the car's centre: the centre is clear, a car's box (nose north,
    # 1.3 m half width) is not.
    wall = cl.Solid("wall", "w1", (np.array([[1.0, -10], [1.3, -10], [1.3, 10], [1.0, 10]]),))
    idx = cl.SolidIndex([wall])
    doc = mission(
        {
            "type": "destroy",
            "vehicle": {"model": 400, "at": [0.0, 0.0], "heading": 0.0},
            "text": "Wreck it.",
        }
    )
    size = SimpleNamespace(half_length=2.5, half_width=1.3)
    points = clearglue.MissionPoints(idx, lambda model: size)
    out, notes = points.settle(doc)
    x, _ = out["objectives"][0]["vehicle"]["at"]
    assert notes and "vehicle at" in notes[0]
    assert x < -0.5  # moved away from the wall, its box clear
    assert points.spots[-1].kind == cl.VEHICLE
    assert cl.check(points.spots[-1], idx) is None


def test_the_start_moves_where_the_contact_beside_it_stands_clear() -> None:
    # The contact stands 2 m to the left of a start facing north (west of it); a stair
    # there makes the start move.
    idx = stair_index(-2.5, -0.5, -1.5, 0.5)
    doc = mission(
        {"type": "go_to", "at": [30.0, 30.0], "text": "Go."}, start=(0.0, 0.0), contact="c"
    )
    assert idx.clear(0.0, 0.0, cl.MISSION_CLEAR_M, cl.SOLIDS_FOR[cl.MISSION])
    out, notes = clearglue.MissionPoints(idx).settle(doc)
    sx, sy = out["start"]["at"]
    cx, cy = sm.contact_spot(sx, sy, 0.0)
    assert idx.clear(cx, cy, cl.MISSION_CLEAR_M, cl.SOLIDS_FOR[cl.MISSION])
    assert notes and "start.at" in notes[0] and "contact" in notes[0]


def test_a_takeover_point_stays_in_its_zone() -> None:
    # The stair covers x 0..2; zone A is x < 1, zone B beyond. The nearest clear point
    # is east (B); the takeover's start must stay in A.
    idx = stair_index(-0.2, -1.0, 2.0, 1.0)

    def zone_at(x: float, y: float) -> str | None:
        return "A" if x < 1.0 else "B"

    doc = mission({"type": "take_over_zone", "at": [0.5, 0.0], "text": "Take it."})
    out, _ = clearglue.MissionPoints(idx).settle(doc, zone_at)
    x, y = out["objectives"][0]["at"]
    assert zone_at(x, y) == "A"
    assert idx.clear(x, y, cl.MISSION_CLEAR_M, cl.SOLIDS_FOR[cl.MISSION])


def test_a_start_against_a_tall_drawn_block_moves_to_standing_room() -> None:
    """Validation night4 N1: a start marker stood at the foot of a block 9 m tall that
    is no building footprint (it stands 1 m from the marker): it moves out to where
    nothing within 1.5 m rises over the player and he can walk in from two sides."""
    block = box_mesh(-10, 1.0, 10, 8, DATUM + 9.0)
    ground = clearglue.StandGround(flat(0.0), ({0: block},), DATUM)
    idx = cl.SolidIndex([])
    doc = mission({"type": "go_to", "at": [40.0, -30.0], "text": "Go."}, start=(0.0, 0.0))
    points = clearglue.MissionPoints(idx, ground=ground)
    out, notes = points.settle(doc)
    _x, y = out["start"]["at"]
    assert y <= 1.0 - clearglue.WALL_REACH_M + 1e-6
    assert notes and "start.at" in notes[0]
    # Without the heights the block is not seen (the old behaviour).
    same, _ = clearglue.MissionPoints(idx).settle(doc)
    assert same["start"]["at"] == [0.0, 0.0]


def test_a_point_walled_in_on_three_sides_moves_to_an_open_one() -> None:
    """A marker in a narrow nook: walls 1.6 m to its east and west and 1.6 m behind it,
    open only to the south. It moves out of the nook, to a point reached from two sides
    at least 90 degrees apart."""
    walls = [
        cl.Solid("wall", "e", (np.array([[1.6, -3.0], [1.9, -3.0], [1.9, 3.0], [1.6, 3.0]]),)),
        cl.Solid("wall", "w", (np.array([[-1.9, -3.0], [-1.6, -3.0], [-1.6, 3.0], [-1.9, 3.0]]),)),
        cl.Solid("wall", "n", (np.array([[-1.9, 1.6], [1.9, 1.6], [1.9, 1.9], [-1.9, 1.9]]),)),
    ]
    idx = cl.SolidIndex(walls)
    doc = mission({"type": "collect", "at": [0.0, 0.0], "text": "Get it."})
    points = clearglue.MissionPoints(idx, ground=flat(0.0))
    assert not points._standing_room(0.0, 0.0)
    out, notes = points.settle(doc)
    x, y = out["objectives"][0]["at"]
    assert (x, y) != (0.0, 0.0) and points._standing_room(x, y)
    assert notes


def test_a_marker_on_a_sidewalk_by_a_kerb_keeps_its_place() -> None:
    # Open both ways along the sidewalk, a kerb step of 0.15 m to the road: clear.
    def kerb(x: float, y: float) -> float:
        return 0.15 if y > -2.0 else 0.0

    points = clearglue.MissionPoints(cl.SolidIndex([]), ground=kerb)
    assert points._standing_room(0.0, 0.0)


def test_the_job_board_keeps_clear_too() -> None:
    idx = stair_index(0, 0, 2, 3)
    points = clearglue.MissionPoints(idx)
    x, y, notes = points.settle_point(1.0, 1.5, "the job board")
    assert idx.clear(x, y, cl.MISSION_CLEAR_M, cl.SOLIDS_FOR[cl.MISSION])
    assert notes and notes[0].startswith("the job board was by a drawn solid")


# --- the document's points -----------------------------------------------------------------


def test_placed_points_name_every_point_and_with_points_writes_them_back() -> None:
    doc = mission(
        {"type": "collect", "at": [1.0, 2.0], "text": "a"},
        {
            "type": "defend",
            "at": [3.0, 4.0],
            "seconds": 30,
            "attackers": {"model": 105},
            "protect": {"vehicle": {"model": 482, "heading": 90.0}},
            "text": "b",
        },
        {
            "type": "chase",
            "vehicle": {"model": 400, "at": [5.0, 6.0], "heading": 45.0},
            "text": "c",
        },
        {
            "type": "take_over_zone",
            "at": [7.0, 8.0],
            "provokers_at": [[9, 9], [10, 10], [11, 11]],
            "text": "d",
        },
    )
    pts = sm.placed_points(doc)
    assert [p.where for p in pts] == [
        "start.at",
        "objective 1 at",
        "objective 2 at",
        "objective 3 vehicle at",
        "objective 4 at",
        "objective 4 provokers_at 1",
        "objective 4 provokers_at 2",
        "objective 4 provokers_at 3",
    ]
    kinds = {p.where: (p.kind, p.heading) for p in pts}
    assert kinds["objective 2 at"] == (sm.VEHICLE, 90.0)
    assert kinds["objective 3 vehicle at"] == (sm.VEHICLE, 45.0)
    assert kinds["objective 1 at"] == (sm.PERSON, 0.0)
    out = sm.with_points(doc, {("objectives", 3, "provokers_at", 1): [0.5, 0.5]})
    assert out["objectives"][3]["provokers_at"][1] == [0.5, 0.5]
    assert doc["objectives"][3]["provokers_at"][1] == [10, 10]


# --- through the build glue ------------------------------------------------------------------


def test_the_story_glue_compiles_the_moved_points_on_the_stand_ground() -> None:
    from saearth.build.glue import sidejobs
    from test_story_missions import doc as story_doc

    # The collect point (30, 40) on a stair; the ground records where it is asked.
    idx = stair_index(29.0, 39.0, 31.0, 41.0)
    asked: list[tuple[float, float]] = []

    def ground(x: float, y: float) -> float:
        asked.append((round(x, 1), round(y, 1)))
        return 0.0

    points = clearglue.MissionPoints(idx)
    story = sidejobs.StoryContext(base={"mission:late_delivery": story_doc()})
    entries, notes, _ = sidejobs.story_entries([], ground, story=story, points=points)
    assert [e.id for e in entries] == ["mission:late_delivery"]
    moved = [n for n in notes if "objective 1 at" in n]
    assert len(moved) == 1 and moved[0].startswith('missions: mission "Late Delivery"')
    assert (30.0, 40.0) not in asked
    new_at = moved[0].rsplit("to (", 1)[1].rstrip(")").split(", ")
    assert (float(new_at[0]), float(new_at[1])) in asked


def test_the_work_glue_settles_the_jobs_and_the_board() -> None:
    from saearth.build.glue import economy as econglue
    from test_story_missions import doc as story_doc

    idx = stair_index(29.0, 39.0, 31.0, 41.0)
    job = story_doc(id="mission:w_job")
    job.pop("number")
    work = {"jobs": [job], "board": {"at": [30.0, 40.0], "place": "p", "name": "Board"}}
    points = clearglue.MissionPoints(idx)
    _, econ, notes = econglue.economy_parts(
        "work", None, None, (0.0, 0.0, 0.0), work_doc=work, ground=flat(0.0), points=points
    )
    assert econ is not None and econ.work is not None
    bx, by, _ = econ.work.at
    assert idx.clear(bx, by, cl.MISSION_CLEAR_M, cl.SOLIDS_FOR[cl.MISSION])
    assert any(n.startswith("economy: work mission") and "objective 1 at" in n for n in notes)
    assert any(n.startswith("economy: the job board was by a drawn solid") for n in notes)
