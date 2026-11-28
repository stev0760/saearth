"""Road grading keeps the terrain off the road beyond the cap (docs/spikes/54)."""

from __future__ import annotations

import dataclasses

import numpy as np

from saearth.generate import roadcap
from saearth.generate._roadgrade import GradeResult
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


def graph() -> RoadGraph:
    e = RoadEdge(
        id="r#0",
        start="a",
        end="b",
        points=((0.0, -100.0), (0.0, 100.0)),
        highway="tertiary",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=50.0,
    )
    return RoadGraph((RoadNode("a", 0.0, -100.0), RoadNode("b", 0.0, 100.0)), (e,))


def result(heights: np.ndarray) -> GradeResult:
    return GradeResult(
        heights=heights.astype(np.float32),
        profiles={},
        node_heights={},
        bridges=(),
        unsupported_tunnels=(),
        max_raise_m=0.0,
        max_cut_m=0.0,
        changed_cells=0,
        spacing=12.5,
        origin=(-100.0, -100.0),
    )


def test_a_cut_beside_the_road_is_clipped_to_the_cap_and_reported() -> None:
    before = np.full((17, 17), 100.0)
    after = before.copy()
    # Column 10 is x = 25 m, 21 m off the road edge: asked to cut 30 m.
    after[8, 10] = 70.0
    # Column 8 is x = 0, on the road: a 30 m cut there is left as graded.
    after[4, 8] = 70.0
    got = roadcap.cap_grading(before, result(after), graph())
    h = np.asarray(got.grade.heights)
    assert abs(h[8, 10] - (100.0 - roadcap.CAP_M)) < 1e-4
    assert abs(h[4, 8] - 70.0) < 1e-4
    kinds = sorted(f.kind for f in got.findings)
    assert kinds == ["road_grade_capped", "road_grade_extreme"]
    assert got.clipped_nodes == 1


def test_nothing_changes_under_the_cap() -> None:
    before = np.full((17, 17), 100.0)
    after = before.copy()
    after[8, 10] = 80.0
    got = roadcap.cap_grading(before, result(after), graph())
    assert got.findings == () and got.clipped_nodes == 0
    assert np.array_equal(np.asarray(got.grade.heights), after.astype(np.float32))
    assert dataclasses.is_dataclass(got)
