"""Terrain grading on synthetic height grids."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate._roadgrade import (
    GRADE_CHANGE_MAX,
    EdgeProfile,
    align_overlaps,
    gaussian_filter,
    limit_grade_change,
    median_filter,
)
from saearth.generate.roads import grade_terrain, terrain_height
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


def graph(nodes: dict[str, tuple[float, float]], edges: list[RoadEdge]) -> RoadGraph:
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in nodes.items()), tuple(edges))


def grid(
    spacing: float, lo: float, hi: float, fn: Any
) -> tuple[NDArray[np.float32], tuple[float, float]]:
    axis = np.arange(lo, hi + spacing / 2, spacing)
    gx, gy = np.meshgrid(axis, axis)  # gy varies along rows: row = south to north
    return fn(gx, gy).astype(np.float32), (lo, lo)


def slope_north(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    return 100.0 + 0.15 * gy


def bumpy(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
    return 100.0 + 0.05 * gx + 1.5 * np.sin(gx / 9.0) * np.cos(gy / 11.0)


def _straight_road(y: float = 0.0, **kw: Any) -> RoadGraph:
    n = {"w": (-150.0, y), "e": (150.0, y)}
    return graph(n, [edge("road", "w", "e", [n["w"], n["e"]], **kw)])


def test_road_across_slope_is_level_across_its_width() -> None:
    h, origin = grid(2.0, -200.0, 200.0, slope_north)
    res = grade_terrain(h, 2.0, origin, _straight_road())
    out = res.heights
    axis = np.arange(-200.0, 201.0, 2.0)
    rows = np.nonzero(np.abs(axis) <= 4.0)[0]  # carriageway 3 m + shoulder 1 m
    cols = np.nonzero(np.abs(axis) <= 100.0)[0]
    block = out[np.ix_(rows, cols)].astype(np.float64)
    assert np.ptp(block, axis=0).max() < 1e-3  # level across
    prof = res.profiles["road"]
    centre = np.interp(axis[cols], prof.xy[:, 0], prof.z)
    assert np.abs(block - centre).max() < 1e-3  # and at the road's own height
    assert centre == pytest.approx(100.0, abs=0.05)  # the slope's height at y = 0


def test_profile_is_smooth_along_bumpy_ground() -> None:
    h, origin = grid(2.0, -200.0, 200.0, bumpy)
    res = grade_terrain(h, 2.0, origin, _straight_road(highway="primary", width_m=8.0))
    prof = res.profiles["road"]
    raw = terrain_height(h, 2.0, origin, prof.xy[:, 0], prof.xy[:, 1], triangles=False)
    second_raw = np.abs(np.diff(raw, 2)).max()
    second = np.abs(np.diff(prof.z, 2)).max()
    assert second < second_raw / 20.0
    # The trend survives smoothing: 0.05 m per metre along x.
    slope = np.polyfit(prof.xy[:, 0], prof.z, 1)[0]
    assert slope == pytest.approx(0.05, abs=0.01)


def test_ground_far_from_roads_is_untouched_and_input_kept() -> None:
    h, origin = grid(2.0, -200.0, 200.0, bumpy)
    before = h.copy()
    res = grade_terrain(h, 2.0, origin, _straight_road())
    assert np.array_equal(h, before)
    axis = np.arange(-200.0, 201.0, 2.0)
    reach = 3.0 + 1.0 + 2.0 * math.sqrt(2) + 12.0
    far_rows = np.abs(axis) > reach
    assert np.array_equal(res.heights[far_rows], h[far_rows])
    assert res.max_change_m > 0
    assert res.changed_cells > 0


def test_orientation_rows_are_north() -> None:
    """A road along x at y = +50 on a 25 m grid changes rows, not columns."""
    h, origin = grid(25.0, -100.0, 100.0, slope_north)
    res = grade_terrain(h, 25.0, origin, _straight_road(y=50.0))
    changed = np.argwhere(res.heights != h)
    rows = set(changed[:, 0].tolist())
    road_row = round((50.0 - origin[1]) / 25.0)
    assert road_row == 6
    assert rows <= {road_row - 2, road_row - 1, road_row, road_row + 1, road_row + 2}
    assert road_row - 1 in rows and road_row + 1 in rows
    assert not rows & {0, 1, 2}
    # Coarse grid: the core covers one cell diagonal, so the rows either side of the
    # road are set to road height too and the bed is level across.
    prof = res.profiles["road"]
    for col in range(9):
        x = origin[0] + col * 25.0
        z = float(np.interp(x, prof.xy[:, 0], prof.z))
        for row in (road_row - 1, road_row, road_row + 1):
            assert res.heights[row, col] == pytest.approx(z, abs=1e-3)


def test_bridge_leaves_ground_alone_including_abutments() -> None:
    def valley(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
        return 100.0 - 30.0 * np.exp(-((gx / 40.0) ** 2))

    h, origin = grid(2.0, -200.0, 200.0, valley)
    n = {"w": (-180.0, 0.0), "a": (-60.0, 0.0), "b": (60.0, 0.0), "e": (180.0, 0.0)}
    es = [
        edge("west", "w", "a", [n["w"], n["a"]]),
        edge("bridge", "a", "b", [n["a"], n["b"]], bridge=True, layer=1),
        edge("east", "b", "e", [n["b"], n["e"]]),
    ]
    res = grade_terrain(h, 2.0, origin, graph(n, es))
    axis = np.arange(-200.0, 201.0, 2.0)
    under = np.ix_(np.abs(axis) <= 8.0, (axis > -58.0) & (axis < 58.0))
    assert np.array_equal(res.heights[under], h[under])
    assert res.bridges == ("bridge",)
    deck = res.profiles["bridge"]
    assert deck.kind == "bridge"
    assert deck.z[0] == pytest.approx(res.node_heights["a"])
    assert deck.z[-1] == pytest.approx(res.node_heights["b"])
    assert deck.z.min() > 90.0  # spans the valley, does not dive into it
    # Approaches are graded.
    approach = np.ix_(np.abs(axis) <= 2.0, (axis > -170.0) & (axis < -70.0))
    assert not np.array_equal(res.heights[approach], h[approach])


def test_tunnels_are_reported_and_not_graded() -> None:
    h, origin = grid(2.0, -200.0, 200.0, slope_north)
    n = {"w": (-150.0, 0.0), "a": (-50.0, 0.0), "b": (50.0, 0.0), "e": (150.0, 0.0)}
    es = [
        edge("west", "w", "a", [n["w"], n["a"]]),
        edge("tunnel", "a", "b", [n["a"], n["b"]], tunnel=True, layer=-1),
        edge("east", "b", "e", [n["b"], n["e"]]),
    ]
    res = grade_terrain(h, 2.0, origin, graph(n, es))
    assert res.unsupported_tunnels == ("tunnel",)
    axis = np.arange(-200.0, 201.0, 2.0)
    over = np.ix_(np.abs(axis) <= 4.0, np.abs(axis) < 40.0)
    assert np.array_equal(res.heights[over], h[over])


def test_roads_meeting_have_no_step() -> None:
    """A tertiary meets a residential street at a T on bumpy ground."""
    h, origin = grid(2.0, -200.0, 200.0, bumpy)
    n = {"w": (-150.0, 0.0), "j": (0.0, 0.0), "e": (150.0, 0.0), "s": (10.0, -150.0)}
    es = [
        edge("main_w", "w", "j", [n["w"], n["j"]], highway="tertiary", width_m=7.0),
        edge("main_e", "j", "e", [n["j"], n["e"]], highway="tertiary", width_m=7.0),
        edge("side", "s", "j", [n["s"], (5.0, -60.0), n["j"]]),
    ]
    res = grade_terrain(h, 2.0, origin, graph(n, es))
    zj = res.node_heights["j"]
    assert res.profiles["main_w"].z[-1] == pytest.approx(zj, abs=1e-9)
    assert res.profiles["main_e"].z[0] == pytest.approx(zj, abs=1e-9)
    assert res.profiles["side"].z[-1] == pytest.approx(zj, abs=1e-9)
    # The graded grid around the junction node agrees with it.
    near = terrain_height(res.heights, 2.0, origin, [0.0, 1.0, -1.0], [0.0, -1.0, 1.0])
    assert np.abs(near - zj).max() < 0.05
    # The through road is one stroke: no kink in slope at the junction.
    z = np.concatenate([res.profiles["main_w"].z, res.profiles["main_e"].z[1:]])
    assert np.abs(np.diff(z, 2)).max() < 0.02


def test_pedestrian_edges_are_ignored() -> None:
    h, origin = grid(2.0, -200.0, 200.0, slope_north)
    res = grade_terrain(
        h, 2.0, origin, _straight_road(mode="pedestrian", highway="footway", width_m=2.0)
    )
    assert np.array_equal(res.heights, h)
    assert not res.profiles


def test_filters_renormalise_at_the_ends() -> None:
    values = np.full(30, 5.0)
    assert np.allclose(gaussian_filter(values, 4.0), 5.0)
    assert np.allclose(median_filter(values, 13), 5.0)
    spike = values.copy()
    spike[10] = 50.0
    assert median_filter(spike, 13)[10] == 5.0


def test_grading_is_deterministic() -> None:
    h, origin = grid(5.0, -200.0, 200.0, bumpy)
    n = {"w": (-150.0, 0.0), "j": (0.0, 0.0), "e": (150.0, 0.0), "s": (10.0, -150.0)}
    es = [
        edge("main_w", "w", "j", [n["w"], n["j"]]),
        edge("main_e", "j", "e", [n["j"], n["e"]]),
        edge("side", "s", "j", [n["s"], n["j"]]),
    ]
    a = grade_terrain(h, 5.0, origin, graph(n, es))
    b = grade_terrain(h, 5.0, origin, graph(dict(reversed(list(n.items()))), list(reversed(es))))
    assert np.array_equal(a.heights, b.heights)
    assert list(a.profiles) == list(b.profiles)
    for k in a.profiles:
        assert np.array_equal(a.profiles[k].z, b.profiles[k].z)
    assert a.node_heights == b.node_heights


def test_close_roads_at_different_heights_keep_their_own_beds() -> None:
    """Two parallel roads 20 m apart across a steep slope, not joined: with the
    close-roads rule each one's carriageway is graded to its own profile; blending them
    (the earlier rule) pulls both beds toward the average."""

    def hillside(gx: NDArray[np.float64], gy: NDArray[np.float64]) -> NDArray[np.float64]:
        return 100.0 + 0.4 * gy + 0.0 * gx

    h, origin = grid(12.5, -200.0, 200.0, hillside)
    nodes = {"a": (-150.0, 0.0), "b": (150.0, 0.0), "c": (-150.0, 20.0), "d": (150.0, 20.0)}
    g = graph(
        nodes,
        [
            edge("low", "a", "b", [nodes["a"], nodes["b"]]),
            edge("high", "c", "d", [nodes["c"], nodes["d"]]),
        ],
    )
    xs = np.linspace(-100.0, 100.0, 41)

    def misfit(separate: float | None) -> float:
        res = grade_terrain(h, 12.5, origin, g, separate_dz_m=separate)
        worst = 0.0
        for eid, y in (("low", 0.0), ("high", 20.0)):
            prof = res.profiles[eid]
            # On the centrelines; the one cell row between the roads necessarily
            # holds both heights and is left to the draped mesh (retaining face).
            t = terrain_height(res.heights, 12.5, origin, xs, np.full(xs.size, y))
            z = np.interp(xs, prof.xy[:, 0], prof.z)
            worst = max(worst, float(np.abs(t - z).max()))
        return worst

    separated = misfit(1.5)
    blended = misfit(None)
    assert separated < 0.05
    assert blended > 1.0


def test_close_roads_at_one_height_still_blend() -> None:
    h, origin = grid(12.5, -200.0, 200.0, lambda gx, gy: 100.0 + 0.0 * gx + 0.0 * gy)
    nodes = {"a": (-150.0, 0.0), "b": (150.0, 0.0), "c": (-150.0, 20.0), "d": (150.0, 20.0)}
    g = graph(
        nodes,
        [
            edge("low", "a", "b", [nodes["a"], nodes["b"]]),
            edge("high", "c", "d", [nodes["c"], nodes["d"]]),
        ],
    )
    a = grade_terrain(h, 12.5, origin, g)
    b = grade_terrain(h, 12.5, origin, g, separate_dz_m=None)
    assert np.allclose(a.heights, b.heights)


def test_grade_change_is_limited_where_the_profile_bends_hard() -> None:
    s = np.arange(0.0, 400.0, 2.0)
    # A 40 m hump of 6 m on a flat road: grade changes far faster than the limit.
    z = 100.0 + 6.0 * np.exp(-0.5 * ((s - 200.0) / 8.0) ** 2)
    out = limit_grade_change(z, 2.0)
    curv = np.abs(np.diff(out, 2)) / 4.0
    assert curv.max() <= GRADE_CHANGE_MAX * 1.5
    assert out[0] == z[0] and out[-1] == z[-1]
    # Where it was already gentle it is untouched.
    assert np.allclose(out[:40], z[:40])
    gentle = 100.0 + 0.05 * s
    assert np.array_equal(limit_grade_change(gentle, 2.0), gentle)


def _profile(eid: str, pts: NDArray[np.float64], z: NDArray[np.float64]) -> EdgeProfile:
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(pts, axis=0).T))])
    return EdgeProfile(eid, pts, s, z, "graded")


def test_a_slip_road_takes_its_main_roads_height_where_they_overlap() -> None:
    xs = np.arange(0.0, 300.0 + 1e-9, 2.0)
    main_xy = np.column_stack([xs, np.zeros_like(xs)])
    main_z = 100.0 + 0.04 * xs
    # The slip road leaves the main road at x = 0, runs alongside 5 m off it (the 8.2 m
    # carriageways overlap) to x = 150, then turns away; its own profile sits 0.8 m low.
    side = np.where(xs < 150.0, 5.0, 5.0 + (xs - 150.0) * 0.8)
    slip_xy = np.column_stack([xs, side])
    slip_z = main_z - 0.8 * np.clip(xs / 20.0, 0.0, 1.0)
    edges = {
        "main": edge("main", "a", "b", [tuple(p) for p in main_xy], highway="motorway"),
        "slip": edge("slip", "a", "c", [tuple(p) for p in slip_xy], highway="motorway_link"),
    }
    profiles = {
        "main": _profile("main", main_xy, main_z),
        "slip": _profile("slip", slip_xy, slip_z),
    }
    out = align_overlaps(edges, profiles)
    assert set(out) == {"slip"}  # the main road keeps its height
    new = out["slip"]
    s = profiles["slip"].s
    mid = (s > 40.0) & (s < 120.0)
    assert np.abs(new[mid] - main_z[mid]).max() < 0.05
    # Far beyond the overlap the slip road keeps its own profile, and its ends stay.
    far = s > 260.0
    assert np.allclose(new[far], slip_z[far], atol=1e-3)
    assert new[0] == slip_z[0] and new[-1] == slip_z[-1]


def test_roads_far_apart_in_height_are_not_aligned() -> None:
    xs = np.arange(0.0, 200.0 + 1e-9, 2.0)
    a_xy = np.column_stack([xs, np.zeros_like(xs)])
    b_xy = np.column_stack([xs, np.full_like(xs, 6.0)])
    edges = {
        "a": edge("a", "p", "q", [tuple(p) for p in a_xy], highway="primary"),
        "b": edge("b", "r", "t", [tuple(p) for p in b_xy]),
    }
    profiles = {
        "a": _profile("a", a_xy, np.full(xs.size, 100.0)),
        "b": _profile("b", b_xy, np.full(xs.size, 95.0)),
    }
    assert align_overlaps(edges, profiles) == {}


def test_alignment_bends_a_road_no_faster_than_the_grade_change_limit() -> None:
    """A road leaving a junction beside a stronger one that climbs away: the eased-in
    height correction adds at most the grade-change limit."""
    xs = np.arange(0.0, 200.0 + 1e-9, 2.0)
    main_xy = np.column_stack([xs, np.zeros_like(xs)])
    main_z = 100.0 + 0.12 * np.clip(xs - 10.0, 0.0, None)
    side = 5.0 + 0.3 * xs
    side_xy = np.column_stack([xs, side])
    side_z = np.full(xs.size, 100.0)
    edges = {
        "main": edge("main", "j", "a", [tuple(p) for p in main_xy], highway="secondary"),
        "side": edge("side", "j", "b", [tuple(p) for p in side_xy], highway="service"),
    }
    profiles = {
        "main": _profile("main", main_xy, main_z),
        "side": _profile("side", side_xy, side_z),
    }
    out = align_overlaps(edges, profiles)
    assert "side" in out
    s = profiles["side"].s
    z = np.interp(np.arange(0.0, s[-1], 2.0), s, out["side"])
    assert np.abs(np.diff(z, 2)).max() / 4.0 <= GRADE_CHANGE_MAX * 1.25
