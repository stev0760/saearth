"""The ride detector (``saearth.generate.roadride``) and its findings."""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate import analysis
from saearth.generate._roadgrade import EdgeProfile
from saearth.generate.roadride import (
    CROSSFALL_LIMIT,
    measure_ride,
    spot_table,
    surface_sampler,
    wheel_offset,
)
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

F64 = NDArray[np.float64]


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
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
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def straight() -> tuple[RoadGraph, dict[str, EdgeProfile]]:
    """A 100 m road north along x = 0, profile at 10 m."""
    g = RoadGraph(
        (RoadNode("s", 0.0, 0.0), RoadNode("n", 0.0, 100.0)),
        (edge("road", "s", "n", [(0.0, 0.0), (0.0, 100.0)]),),
    )
    s = np.arange(0.0, 100.0 + 1e-9, 2.0)
    xy = np.column_stack([np.zeros_like(s), s])
    return g, {"road": EdgeProfile("road", xy, s, np.full(s.size, 10.0), "graded")}


def test_sampler_reads_the_highest_surface_from_above() -> None:
    low = np.array([[[0, 0, 1.0], [10, 0, 1.0], [0, 10, 1.0]]])
    high = np.array([[[0, 0, 5.0], [10, 0, 5.0], [0, 10, 6.0]]])
    wall = np.array([[[0, 0, 0.0], [10, 0, 0.0], [10, 0, 5.0]]])
    s = surface_sampler([low, high, wall])
    assert s.tris.shape[0] == 2  # the vertical face is left out
    z = s.top(np.array([2.0, 20.0]), np.array([2.0, 20.0]))
    assert z[0] == 5.2
    assert np.isnan(z[1])
    # Capped: the deck above is skipped, the road below found.
    assert s.top(np.array([2.0]), np.array([2.0]), np.array([3.0]))[0] == 1.0


def test_cross_fall_and_twist_are_measured() -> None:
    g, profiles = straight()

    def tilted(x: F64, y: F64, below: F64 | None = None) -> F64:
        # Within the carriageway: tilting 10 % to the east, but only north of y = 50.
        z = 10.0 + np.where(y > 50.0, -0.1 * x, 0.0)
        out: F64 = np.where(np.abs(x) <= 4.1, z, np.nan)
        return out

    report = measure_ride(g, profiles, tilted, lambda x, y: np.full(np.shape(x), 9.0))
    r = report.edges["road"]
    north = r.valid & (r.xy[:, 1] > 55)
    south = r.valid & (r.xy[:, 1] < 45)
    assert np.allclose(np.abs(r.crossfall[north]), 0.1)
    assert np.allclose(r.crossfall[south], 0.0)
    assert np.abs(r.twist[r.valid]).max() > 0.01
    assert np.allclose(r.grade[south], 0.0)
    # Off the edge the ground is 1 m lower: a 1 m drop (plus nothing else).
    assert np.allclose(r.edge_step[south], 1.0)
    assert wheel_offset(g.edges[0]) == 3.5
    summary = report.summary()
    assert summary["crossfall"]["over_limit"] > 0.3
    table = spot_table(report, {"here": (0.0, 80.0)}, radius=10.0)
    assert table["here"]["crossfall"] > CROSSFALL_LIMIT


def test_rough_roads_become_findings_with_stable_ids() -> None:
    g, profiles = straight()

    def rough(x: F64, y: F64, below: F64 | None = None) -> F64:
        z = 10.0 - 0.2 * x * (y > 50.0)
        out: F64 = np.where(np.abs(x) <= 4.1, z, np.nan)
        return out

    def smooth(x: F64, y: F64, below: F64 | None = None) -> F64:
        out: F64 = np.where(np.abs(x) <= 4.1, 10.0, np.nan)
        return out

    found = analysis.detect_rough_roads(g, measure_ride(g, profiles, rough))
    assert len(found) == 1
    f = found[0]
    assert f.kind == "rough_road"
    assert f.severity == "medium"
    assert f.features == ("road",)
    assert f.id == analysis.finding_id("rough_road", ["road"])
    assert f.data["crossfall"] >= 0.2
    assert f.position is not None and f.position[1] > 45
    assert analysis.detect_rough_roads(g, measure_ride(g, profiles, smooth)) == []


def test_junction_samples_are_left_out() -> None:
    pts = {"j": (0.0, 0.0), "a": (0.0, 100.0), "b": (100.0, 0.0), "c": (0.0, -100.0)}
    es = [
        edge("n", "j", "a", [pts["j"], pts["a"]]),
        edge("e", "j", "b", [pts["j"], pts["b"]]),
        edge("s", "j", "c", [pts["j"], pts["c"]]),
    ]
    g = RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in pts.items()), tuple(es))
    profiles = {}
    for e in es:
        p = np.array(e.points)
        s = np.linspace(0.0, 100.0, 51)
        xy = p[0] + (p[1] - p[0]) * (s / 100.0)[:, None]
        profiles[e.id] = EdgeProfile(e.id, xy, s, np.zeros(s.size), "graded")

    def flat(x: F64, y: F64, below: F64 | None = None) -> F64:
        out: F64 = np.zeros(np.shape(x))
        return out

    r = measure_ride(g, profiles, flat).edges["n"]
    near = np.hypot(r.xy[:, 0], r.xy[:, 1]) <= 8.2 + 2.0
    assert not r.valid[near].any()
    assert r.valid[~near].all()
