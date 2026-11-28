"""Flood banks raised along mapped dykes (saearth.generate.banks), synthetic ground."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest

from saearth.edits import Edit
from saearth.generate import banks as gb
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.model.coords import LocalFrame

SPACING = 12.5
ORIGIN = (-200.0, -200.0)


def ground(z: float = 50.0) -> np.ndarray:
    n = int(400 / SPACING) + 1
    return np.full((n, n), z, dtype=np.float32)


def at(h: np.ndarray, x: float, y: float) -> float:
    spec = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], h.shape[0], h.shape[1])
    return float(sample_triangles(h.astype(np.float64), spec, np.array([x]), np.array([y]))[0])


def line(kind: str = "dyke", height: float | None = None) -> gb.BankLine:
    pts = np.array([[-150.0, 3.0], [150.0, 3.0]])
    return gb.BankLine("osm:way/9", pts, kind, height)


def grade(h: np.ndarray, lines: list[gb.BankLine], **kw: Any) -> gb.BankGrade:
    args: dict[str, Any] = {"height_m": 3.0, "crest_m": 4.0, "slope": 2.5}
    args.update(kw)
    return gb.grade_banks(h, SPACING, ORIGIN, lines, **args)


def test_bank_stands_its_height_above_the_lower_side() -> None:
    h = ground()
    g = grade(h, [line()])
    new = g.heights
    assert at(new, 0.0, 0.0) == pytest.approx(53.0, abs=0.05)  # the node row on the crest
    assert at(new, 0.0, 60.0) == pytest.approx(50.0)  # back to the ground beyond the foot
    assert 50.0 < at(new, 0.0, 15.0) < 53.0  # the side slope
    assert g.heights_used["osm:way/9"] == (3.0, "preset")
    assert g.length_m == pytest.approx(300.0, abs=1.0)
    assert (np.asarray(new) >= h - 1e-6).all()  # only raised


def test_tag_and_override_set_the_height() -> None:
    h = ground()
    assert at(grade(h, [line(height=5.0)]).heights, 0.0, 0.0) == pytest.approx(55.0, abs=0.05)
    edits = [Edit(1, "set", "banks", "osm:way/9", {"height": 2.0})]
    over = gb.bank_heights(edits, ["osm:way/9"])
    assert gb.bank_heights(edits, []) == {}
    g = grade(h, [line(height=5.0)], overrides=over)
    assert at(g.heights, 0.0, 0.0) == pytest.approx(52.0, abs=0.05)
    assert g.heights_used["osm:way/9"] == (2.0, "edit")


def test_road_cuts_through_and_water_is_never_raised() -> None:
    h = ground()
    road = (np.array([[0.0, -150.0], [0.0, 150.0]]), 4.0)
    g = grade(h, [line()], roads=[road])
    assert at(g.heights, 0.0, 3.0) == pytest.approx(50.0, abs=0.01)  # the gap
    assert at(g.heights, 60.0, 0.0) == pytest.approx(53.0, abs=0.05)
    water = np.zeros(h.shape, dtype=bool)
    water[:, : h.shape[1] // 2] = True
    g = grade(h, [line()], water=water)
    assert at(g.heights, -100.0, 12.5) == pytest.approx(50.0)  # the side in the water
    assert at(g.heights, 100.0, 12.5) > 52.0  # the side on land
    assert at(g.heights, -100.0, 0.0) == pytest.approx(53.0, abs=0.05)  # the crest stays


def test_embankment_lines_are_listed_not_raised_and_lines_parse() -> None:
    h = ground()
    g = grade(h, [line(kind="embankment")])
    assert g.changed_nodes == 0 and g.skipped[0][0] == "osm:way/9"
    frame = LocalFrame(41.0, -77.0)
    nodes = {"n1": frame.to_geodetic(0.0, 0.0), "n2": frame.to_geodetic(100.0, 0.0)}
    (bl,) = gb.bank_lines(
        [("osm:way/1", ("n1", "n2"), {"man_made": "dyke", "height": "4 m"})], nodes, frame
    )
    assert bl.height_m == pytest.approx(4.0) and bl.points[1, 0] == pytest.approx(100.0, abs=0.01)
    (bad,) = gb.bank_lines([("osm:way/2", ("n1", "n2"), {"height": "tall"})], nodes, frame)
    assert bad.height_m is None


def test_banks_are_deterministic() -> None:
    h = ground()
    a = grade(h, [line(), gb.BankLine("osm:way/1", np.array([[0, -100], [0, 100.0]]), "dyke")])
    b = grade(h, [line(), gb.BankLine("osm:way/1", np.array([[0, -100], [0, 100.0]]), "dyke")])
    assert np.array_equal(a.heights, b.heights)


def test_crest_stands_over_a_higher_town_side_too() -> None:
    """The coarse elevation smears a levee into a terrace: the crest still stands over
    the higher (town) side, not only over the river side."""
    h = ground()
    n = h.shape[0]
    axis = ORIGIN[1] + np.arange(n) * SPACING
    h[axis < 0.0, :] = 45.0  # the river side is 5 m lower
    g = grade(h, [line()], above_high_m=1.5)
    assert at(g.heights, 0.0, 0.0) >= 51.5 - 0.05
    assert at(g.heights, 0.0, 0.0) == pytest.approx(51.5, abs=0.3)
