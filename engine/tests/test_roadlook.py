"""Road looks and composed road textures, on synthetic images."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.generate import roadlook as rl
from saearth.generate._roadmesh import NO_LOOK
from saearth.generate.roads import build_road_meshes, grade_terrain
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def edge(**kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "id": "e",
        "start": "a",
        "end": "b",
        "points": ((0.0, 0.0), (100.0, 0.0)),
        "highway": "primary",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 50.0,
    }
    base.update(kw)
    return RoadEdge(**base)


@pytest.mark.parametrize(
    ("kw", "look"),
    [
        ({}, "main_b1f1"),
        (
            {"highway": "motorway", "oneway": True, "lanes_backward": 0, "lanes_forward": 2},
            "motorway_b0f2",
        ),
        ({"highway": "residential"}, "minor_b1f1"),
        ({"highway": "service", "lanes_backward": 0, "oneway": True}, "service_b0f1"),
        ({"highway": "track"}, "track_dirt"),
        ({"highway": "residential", "surface": "gravel"}, "track_gravel"),
        ({"lanes_forward": 7, "lanes_backward": 7}, "main_b4f4"),
    ],
)
def test_road_look(kw: dict[str, Any], look: str) -> None:
    assert rl.road_look(edge(**kw)) == look


def test_junction_and_base_looks() -> None:
    assert rl.junction_look(edge()) == "main_plain"
    assert rl.junction_look(edge(highway="track")) == "track_dirt"
    assert rl.base_look("main_b1f1") == "tarmac_main"
    assert rl.base_look("motorway_plain") == "tarmac_motorway"
    assert rl.base_look("track_gravel") == "track_gravel"
    assert rl.base_look(rl.SKIRT_LOOK) == rl.SKIRT_LOOK


def test_us_lines_two_way() -> None:
    lines = rl.look_lines("main_b1f1", 8.2)
    yellow = [ln for ln in lines if ln.rgb == rl.YELLOW]
    white = [ln for ln in lines if ln.rgb == rl.WHITE]
    assert len(yellow) == 2  # double centre line
    assert abs((yellow[0].u + yellow[1].u) / 2 - 0.5) < 1e-9
    assert len(white) == 2 and all(not ln.dashed for ln in white)
    assert min(ln.u for ln in white) < 0.1 and max(ln.u for ln in white) > 0.9


def test_us_lines_one_way_and_lanes() -> None:
    lines = rl.look_lines("motorway_b0f2", 9.0)
    left = min(lines, key=lambda ln: ln.u)
    assert left.rgb == rl.YELLOW  # left edge of a one-way carriageway
    dashed = [ln for ln in lines if ln.dashed]
    assert len(dashed) == 1 and abs(dashed[0].u - 0.5) < 1e-9
    assert rl.look_lines("minor_b1f1", 6.0) == []  # unmarked class
    assert rl.look_lines("main_plain", 8.0) == []
    assert rl.look_lines("track_dirt", 4.0) == []


def test_white_lines() -> None:
    """Europe and the British Isles: every line white, one dashed centre line."""
    lines = rl.look_lines("main_b1f1", 8.2, "white")
    assert lines and all(ln.rgb == rl.WHITE for ln in lines)
    centre = [ln for ln in lines if ln.dashed]
    assert len(centre) == 1 and abs(centre[0].u - 0.5) < 1e-9
    one_way = rl.look_lines("motorway_b0f2", 9.0, "white")
    assert all(ln.rgb == rl.WHITE for ln in one_way)


def test_left_hand_lines_are_mirrored() -> None:
    """On the left the forward lanes are left of the centre line and the median edge of
    a one-way carriageway is its right edge."""
    right = rl.look_lines("main_b1f2", 11.0)
    left = rl.look_lines("main_b1f2", 11.0, right_hand=False)
    centre_r = [ln.u for ln in right if ln.rgb == rl.YELLOW]
    centre_l = [ln.u for ln in left if ln.rgb == rl.YELLOW]
    assert sum(centre_r) / 2 < 0.5 < sum(centre_l) / 2  # one lane back, two forward
    assert sorted(1.0 - u for u in centre_r) == pytest.approx(sorted(centre_l))
    one_way = rl.look_lines("motorway_b0f2", 9.0, right_hand=False)
    assert max(one_way, key=lambda ln: ln.u).rgb == rl.YELLOW
    assert min(one_way, key=lambda ln: ln.u).rgb == rl.WHITE
    # A symmetric road reads the same both ways.
    same = {(round(ln.u, 9), ln.rgb, ln.dashed) for ln in rl.look_lines("main_b1f1", 8.2)}
    flip = rl.look_lines("main_b1f1", 8.2, right_hand=False)
    assert {(round(ln.u, 9), ln.rgb, ln.dashed) for ln in flip} == same


def test_compose_paints_lines_and_wraps() -> None:
    rng = np.random.default_rng(1)
    base = rng.integers(60, 90, size=(64, 64, 4), dtype=np.uint8)
    lines = [rl.Line(0.5, 0.05, (255, 255, 0)), rl.Line(0.25, 0.05, (255, 255, 255), dashed=True)]
    img = rl.compose_road(base, 4.0, 8.0, lines, size=128, dash_on=0.25)
    assert img.shape == (128, 128, 4) and (img[..., 3] == 255).all()
    centre_col = img[:, 64, :3].astype(int)
    assert (centre_col[:, 0] > 180).all() and (centre_col[:, 2] < 120).all()  # yellow
    dash_col = img[:, 32, :3].astype(int)
    assert (dash_col[:20, 2] > 180).all() and (dash_col[60:, 2] < 120).all()
    plain = rl.compose_road(base, 4.0, 8.0, [], size=128)
    # Two base repeats each way: the image wraps along the road (rows) and across.
    assert np.array_equal(plain[:64], plain[64:])
    assert np.array_equal(plain[:, :64], plain[:, 64:])


def test_across_texture_turns_stripes() -> None:
    stripes = np.zeros((32, 32, 4), np.uint8)
    stripes[:, 12:20] = 200  # a stripe along the rows: columns vary
    assert rl.across_texture(stripes) is stripes
    turned = rl.across_texture(np.ascontiguousarray(stripes.transpose(1, 0, 2)))
    assert np.array_equal(turned, stripes)


def test_nominal_widths() -> None:
    e1 = edge(width_m=8.0)
    e2 = edge(id="f", width_m=10.0)
    e3 = edge(id="g", highway="residential", width_m=6.0)
    assert rl.nominal_widths([e1, e2, e3]) == {"main_b1f1": 9.0, "minor_b1f1": 6.0}


def test_road_meshes_carry_looks() -> None:
    nodes = {"a": (-200.0, 0.0), "b": (0.0, 0.0), "c": (200.0, 0.0), "d": (0.0, 200.0)}
    edges = (
        edge(id="ab", start="a", end="b", points=((-200.0, 0.0), (0.0, 0.0))),
        edge(id="bc", start="b", end="c", points=((0.0, 0.0), (200.0, 0.0))),
        edge(id="bd", start="b", end="d", points=((0.0, 0.0), (0.0, 200.0)), highway="residential"),
    )
    g = RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), edges)
    h = np.full((49, 49), 100.0, dtype=np.float32)
    res = grade_terrain(h, 25.0, (-600.0, -600.0), g)
    m = build_road_meshes(g, res, skirts=False)
    assert set(m.look_names) == {"main_b1f1", "minor_b1f1", "main_plain"}
    seen = set()
    for tile in m.tiles.values():
        assert tile.looks is not None
        assert (tile.colors[:, 3] == 255).all()
        faces = tile.face_looks()
        assert faces.shape[0] == tile.triangles.shape[0]
        assert (faces != NO_LOOK).all()
        seen |= {m.look_names[int(f)] for f in faces}
    assert seen == set(m.look_names)
