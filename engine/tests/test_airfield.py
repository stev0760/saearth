"""Airfield surface on synthetic terrain: straight runway profile, level aprons, pinned
taxiways, the blend back to the ground, draped meshes and keep-outs."""

from __future__ import annotations

import itertools

import numpy as np
import pytest

from saearth.generate import airfield as ga
from saearth.generate._propspace import SegmentIndex
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.parking import AirArea, AirfieldSurface, AirStrip

SPACING = 12.5
ORIGIN = (-500.0, -500.0)
N = 81  # 1000 m square of nodes


def bumpy() -> np.ndarray:
    ys, xs = np.mgrid[0:N, 0:N] * SPACING
    xs = xs + ORIGIN[0]
    ys = ys + ORIGIN[1]
    out: np.ndarray = (100.0 + 0.004 * xs + 0.5 * np.sin(xs / 37.0) * np.cos(ys / 53.0)).astype(
        np.float32
    )
    return out


def surface(runway_surface: str | None = "asphalt") -> AirfieldSurface:
    runway = AirStrip(
        "osm:way/1",
        "runway",
        np.array([(-400.0, 0.0), (400.0, 0.0)]),
        23.0,
        "tag",
        runway_surface,
        "09/27",
    )
    taxi = AirStrip(
        "osm:way/2",
        "taxiway",
        np.array([(0.0, 0.0), (0.0, 100.0), (50.0, 150.0)]),
        10.5,
        "default",
        None,
        None,
    )
    apron = AirArea(
        "osm:way/3",
        "apron",
        (np.array([(20.0, 140.0), (160.0, 140.0), (160.0, 200.0), (20.0, 200.0)]),),
        None,
    )
    return AirfieldSurface(
        (runway, taxi), (apron,), (("osm:node/9", "Test Field", None, (0.0, 80.0)),)
    )


def spec(h: np.ndarray) -> GridSpec:
    return GridSpec(SPACING, ORIGIN[0], ORIGIN[1], h.shape[0], h.shape[1])


def test_runway_is_one_straight_slope_and_apron_one_level() -> None:
    h = bumpy()
    g = ga.grade_airfield(h, SPACING, ORIGIN, surface())
    runway = next(s for s in g.strips if s.kind == "runway")
    # Straight between its ends.
    slope = np.diff(runway.z) / np.diff(runway.s)
    assert np.ptp(slope) < 1e-9
    xs = np.linspace(-390, 390, 200)
    for off in (-11.0, 0.0, 11.0):
        z = sample_triangles(g.heights, spec(h), xs, np.full_like(xs, off))
        assert np.max(np.abs(z - np.interp(xs, runway.xy[:, 0], runway.z))) < 1e-4
    (apron,) = g.areas
    gx, gy = np.meshgrid(np.linspace(25, 155, 30), np.linspace(145, 195, 12))
    z = sample_triangles(g.heights, spec(h), gx.ravel(), gy.ravel())
    assert np.ptp(z) < 1e-4
    assert z[0] == pytest.approx(apron.level, abs=1e-4)
    assert g.changed_nodes > 0


def test_taxiway_meets_the_runway_and_apron_without_a_step() -> None:
    h = bumpy()
    g = ga.grade_airfield(h, SPACING, ORIGIN, surface())
    taxi = next(s for s in g.strips if s.kind == "taxiway")
    runway = next(s for s in g.strips if s.kind == "runway")
    (apron,) = g.areas
    assert taxi.z[0] == pytest.approx(float(np.interp(0.0, runway.xy[:, 0], runway.z)), abs=1e-6)
    assert taxi.z[-1] == pytest.approx(apron.level, abs=1e-6)
    assert np.max(np.abs(np.diff(taxi.z))) < 0.1  # no step along the line
    assert {j[1] for j in g.joints} == {"osm:way/1", "osm:way/3"}


def test_ground_away_from_the_airfield_is_untouched_and_blended_near_it() -> None:
    h = bumpy()
    g = ga.grade_airfield(h, SPACING, ORIGIN, surface())
    far = (slice(0, 10), slice(0, 10))  # south-west corner, > 100 m away
    assert np.array_equal(g.heights[far], h[far])
    # 20 m beyond the runway edge (inside the blend), between the two.
    z0 = float(sample_triangles(h, spec(h), np.array([100.0]), np.array([-40.0]))[0])
    z1 = float(sample_triangles(g.heights, spec(h), np.array([100.0]), np.array([-40.0]))[0])
    assert abs(z1 - z0) <= abs(z0 - 100.4) + 1.0


def test_grass_runway_is_graded_but_not_meshed() -> None:
    h = bumpy()
    g = ga.grade_airfield(h, SPACING, ORIGIN, surface("grass"))
    runway = next(s for s in g.strips if s.kind == "runway")
    assert not runway.paved
    meshes = ga.airfield_meshes(g, g.heights, extent=(-500.0, 500.0))
    paved = ga.airfield_meshes(
        ga.grade_airfield(h, SPACING, ORIGIN, surface()), g.heights, extent=(-500.0, 500.0)
    )
    assert 0 < meshes.triangles < paved.triangles
    assert len(ga.paved_rings(surface("grass"))) < len(ga.paved_rings(surface()))


def test_meshes_lie_on_the_ground_and_face_up() -> None:
    h = bumpy()
    g = ga.grade_airfield(h, SPACING, ORIGIN, surface())
    meshes = ga.airfield_meshes(g, g.heights, lift=0.05, extent=(-500.0, 500.0))
    assert meshes.tiles and not meshes.skipped
    for mesh in meshes.tiles.values():
        ground = sample_triangles(g.heights, spec(h), mesh.positions[:, 0], mesh.positions[:, 1])
        assert np.max(np.abs(mesh.positions[:, 2] - 0.05 - ground)) < 1e-4
        p = mesh.positions[mesh.triangles]
        cross = (p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1]) - (
            p[:, 1, 1] - p[:, 0, 1]
        ) * (p[:, 2, 0] - p[:, 0, 0])
        assert (cross > 0).all()
    area = 0.0
    for m in meshes.tiles.values():
        p = m.positions[m.triangles]
        u, v = p[:, 1, :2] - p[:, 0, :2], p[:, 2, :2] - p[:, 0, :2]
        area += float(np.sum(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])) / 2)
    # Runway 800 x 23, apron 140 x 60, taxiway about 170 x 10.5 (overlaps counted twice).
    assert 800 * 23 + 140 * 60 < area < 800 * 23 + 140 * 60 + 2500


def test_keep_out_lines_cover_strips_and_aprons() -> None:
    lines = ga.keep_out_lines(surface())
    segs = []
    for pts, half in lines:
        for a, b in itertools.pairwise(pts):
            segs.append((a[0], a[1], b[0], b[1], half, 0))
    index = SegmentIndex(segs, reach=60.0)
    x = np.array([0.0, 300.0, 90.0, 0.0, 300.0])
    y = np.array([5.0, -10.0, 170.0, 60.0, 300.0])
    clear = index.clearance(x, y)
    assert (clear[:4] < 0).all()  # runway, runway edge, apron middle, taxiway
    assert clear[4] > 50


def test_deterministic() -> None:
    h = bumpy()
    a = ga.grade_airfield(h, SPACING, ORIGIN, surface())
    b = ga.grade_airfield(h, SPACING, ORIGIN, surface())
    assert np.array_equal(a.heights, b.heights)
    assert a.joints == b.joints
