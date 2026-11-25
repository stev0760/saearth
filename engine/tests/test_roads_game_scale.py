"""Game-lane widths and bridges with nothing under them."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate.roads import (
    GAME_LANE_SPACING_M,
    game_lane_reach_m,
    game_min_width_m,
    ground_shallow_bridges,
    widen_for_game_lanes,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 6.0,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def line(**kw: Any) -> RoadEdge:
    return edge("e", "a", "b", [(0.0, 0.0), (100.0, 0.0)], **kw)


@pytest.mark.parametrize(
    ("kw", "reach"),
    [
        ({}, 2.7),  # 1 + 1: lane centres 2.7 m either side
        ({"oneway": True, "lanes_forward": 1, "lanes_backward": 0}, 0.0),
        ({"oneway": True, "lanes_forward": 2, "lanes_backward": 0}, 2.7),
        ({"oneway": True, "lanes_forward": 3, "lanes_backward": 0}, 2.7),  # clamped to 2
        ({"lanes_forward": 2, "lanes_backward": 2}, 2.7),  # two-way clamped to 1 + 1
    ],
)
def test_lane_reach_follows_the_compiled_lanes(kw: dict[str, Any], reach: float) -> None:
    assert game_lane_reach_m(line(**kw)) == pytest.approx(reach)


def test_lane_reach_without_clamps() -> None:
    e = line(lanes_forward=2, lanes_backward=2)
    assert game_lane_reach_m(e, max_lanes_two_way=2) == pytest.approx(1.5 * GAME_LANE_SPACING_M)


def test_min_widths() -> None:
    assert game_min_width_m(line()) == pytest.approx(8.2)
    assert game_min_width_m(line(oneway=True, lanes_backward=0)) == pytest.approx(2.8)


def test_widen_keeps_the_mapped_width_and_skips_unrouted_classes() -> None:
    nodes = {"a": (0.0, 0.0), "b": (100.0, 0.0), "c": (100.0, 100.0), "d": (0.0, 100.0)}
    es = [
        edge("street", "a", "b", [nodes["a"], nodes["b"]]),
        edge("drive", "b", "c", [nodes["b"], nodes["c"]], highway="service", width_m=4.0),
        edge("wide", "c", "d", [nodes["c"], nodes["d"]], highway="primary", width_m=12.0),
        edge(
            "oneway",
            "d",
            "a",
            [nodes["d"], nodes["a"]],
            oneway=True,
            lanes_backward=0,
            width_m=3.5,
        ),
        edge("path", "a", "c", [nodes["a"], nodes["c"]], highway="footway", mode="pedestrian"),
    ]
    g = RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))
    out, step = widen_for_game_lanes(g)
    by = {e.id: e for e in out.edges}
    assert by["street"].width_m == pytest.approx(8.2)
    assert by["street"].mapped_width_m == 6.0
    assert by["street"].true_width_m == 6.0
    for eid in ("drive", "wide", "oneway", "path"):
        assert by[eid].mapped_width_m is None
        assert by[eid].width_m == {e.id: e for e in es}[eid].width_m
    assert [c[0] for c in step.changed] == ["street"]
    # Idempotent.
    again, step2 = widen_for_game_lanes(out)
    assert not step2.changed
    assert {e.id: e.width_m for e in again.edges} == {e.id: e.width_m for e in out.edges}


SPACING = 12.5
LO = -400.0


def grid(fn: Any) -> NDArray[np.float32]:
    axis = np.arange(LO, -LO + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    out: NDArray[np.float32] = fn(gx, gy).astype(np.float32)
    return out


def bridge_graph(length: float, crossing: bool = False) -> RoadGraph:
    h = length / 2
    nodes = {"w": (-300.0, 0.0), "a": (-h, 0.0), "b": (h, 0.0), "e": (300.0, 0.0)}
    es = [
        edge("west", "w", "a", [nodes["w"], nodes["a"]]),
        edge("deck1", "a", "m", [nodes["a"], (0.0, 0.0)], bridge=True, layer=1),
        edge("deck2", "m", "b", [(0.0, 0.0), nodes["b"]], bridge=True, layer=1),
        edge("east", "b", "e", [nodes["b"], nodes["e"]]),
    ]
    nodes["m"] = (0.0, 0.0)
    if crossing:
        nodes.update({"s": (0.0, -200.0), "n": (0.0, 200.0)})
        es.append(edge("under", "s", "n", [nodes["s"], nodes["n"]]))
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(es))


def flat(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    return 100.0 + 0.02 * gx + 0.0 * gy


def gorge(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    return 100.0 - 8.0 * np.clip(1.0 - np.abs(gx) / 30.0, 0.0, 1.0) + 0.0 * gy


def test_bridge_over_flat_ground_becomes_road() -> None:
    out, step = ground_shallow_bridges(bridge_graph(60.0), grid(flat), SPACING, (LO, LO))
    by = {e.id: e for e in out.edges}
    for eid in ("deck1", "deck2"):  # judged as one chain
        assert not by[eid].bridge
        assert by[eid].mapped_bridge
    assert len(step.notes) == 1
    assert {c[0] for c in step.changed} == {"deck1", "deck2"}


def test_bridge_over_a_gorge_keeps_its_deck() -> None:
    out, step = ground_shallow_bridges(bridge_graph(80.0), grid(gorge), SPACING, (LO, LO))
    assert all(e.bridge for e in out.edges if e.id.startswith("deck"))
    assert not step.changed


def test_overpass_keeps_its_deck_on_flat_ground() -> None:
    out, _ = ground_shallow_bridges(bridge_graph(60.0, True), grid(flat), SPACING, (LO, LO))
    assert all(e.bridge for e in out.edges if e.id.startswith("deck"))
    # A waterway under it counts the same.
    river = (np.array([[-1.0, -100.0], [1.0, 100.0]]),)
    out, _ = ground_shallow_bridges(bridge_graph(60.0), grid(flat), SPACING, (LO, LO), under=river)
    assert all(e.bridge for e in out.edges if e.id.startswith("deck"))


def test_short_bridge_becomes_road_even_over_a_drop() -> None:
    out, _ = ground_shallow_bridges(bridge_graph(6.0), grid(gorge), SPACING, (LO, LO))
    assert not any(e.bridge for e in out.edges)
