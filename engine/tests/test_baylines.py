"""Bay lines on car parks: which lots get them, the lines from the bays, the draped
meshes, and the opaque stock decal through the TXD writer and reader."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.build.glue.texturing import opaque_texture
from saearth.catalog.txdread import decode_rgba, read_txd
from saearth.generate import baylines as gb
from saearth.generate import parking as gp
from saearth.generate._propfeatures import (
    PropArea,
    PropFeatures,
    distance_to_rings,
    points_inside,
)
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.writers.txd import Texture, build_txd

SPACING = 12.5
ORIGIN = (-500.0, -500.0)
N = 81
SPEC = GridSpec(SPACING, ORIGIN[0], ORIGIN[1], N, N)
EXTENT = (-400.0, 400.0)


def rect(cx: float, cy: float, w: float, d: float) -> np.ndarray:
    return np.array(
        [
            (cx - w / 2, cy - d / 2),
            (cx + w / 2, cy - d / 2),
            (cx + w / 2, cy + d / 2),
            (cx - w / 2, cy + d / 2),
        ],
        dtype=np.float64,
    )


def lot(aid: str, ring: np.ndarray, *tags: tuple[str, str]) -> PropArea:
    return PropArea(aid, "parking", (ring,), (("amenity", "parking"), *tags))


def plane(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    return np.asarray(100.0 + 0.03 * x + 0.01 * y)


def grid() -> np.ndarray:
    ys, xs = np.mgrid[0:N, 0:N] * SPACING
    out: np.ndarray = plane(xs + ORIGIN[0], ys + ORIGIN[1]).astype(np.float64)
    return out


def bays_of(*areas: PropArea) -> tuple[tuple[str, str, float, float, float], ...]:
    plan = gp.decide_parking(
        PropFeatures((), (), tuple(sorted(areas, key=lambda a: a.id))),
        gp.VehicleSites((), (), ()),
        extent=EXTENT,
        ground=plane,
    )
    return plan.bays


def test_the_plan_lists_every_level_bay_filled_or_not() -> None:
    big = lot("osm:way/1", rect(0, 0, 60, 40))
    plan = gp.decide_parking(
        PropFeatures((), (), (big,)), gp.VehicleSites((), (), ()), extent=EXTENT, ground=plane
    )
    assert len(plan.bays) > len(plan.generators) > 0
    assert list(plan.bays) == sorted(plan.bays)
    gens = {(round(g.x, 3), round(g.y, 3)) for g in plan.generators}
    assert gens <= {(b[2], b[3]) for b in plan.bays}
    assert {b[0] for b in plan.bays} == {"osm:way/1"}


def test_only_large_graded_paved_lots_with_bays_are_marked() -> None:
    big = lot("osm:way/1", rect(0, 0, 60, 40))
    small = lot("osm:way/2", rect(100, 0, 20, 20))
    gravel = lot("osm:way/3", rect(0, 100, 60, 40), ("surface", "gravel"))
    steep = lot("osm:way/4", rect(-100, -100, 60, 40))
    bays = bays_of(big, small, gravel, steep)
    graded = {"osm:way/1", "osm:way/2", "osm:way/3"}
    marked = gb.marked_lots((big, small, gravel, steep), graded, bays)
    assert marked == {"osm:way/1"}
    # A lot left as it is (too steep for terraces) gets none.
    assert "osm:way/4" not in gb.marked_lots((steep,), set(), bays)


def test_lines_run_along_the_long_sides_of_every_bay_once() -> None:
    # Two bays side by side facing north, and one more facing south: 3 + 2 lines.
    w, d = gp.BAY_WIDTH_M, gp.BAY_DEPTH_M
    bays = [
        ("a", "lot", 0.0, 0.0, 90.0),
        ("a", "lot", w, 0.0, 270.0),
        ("a", "lot", 0.0, 20.0, 90.0),
    ]
    lines = gb.lines_of(bays, w, d)["a"]
    assert len(lines) == 5
    for x0, y0, x1, y1 in lines:
        assert np.hypot(x1 - x0, y1 - y0) == pytest.approx(d)
        assert x1 == pytest.approx(x0)
    xs = sorted({round(x0, 3) for x0, *_ in lines})
    assert xs == pytest.approx([-w / 2, w / 2, 3 * w / 2])
    assert gb.lines_of(bays[::-1], w, d) == gb.lines_of(bays, w, d)


def test_line_meshes_lie_on_the_ground_inside_their_lot() -> None:
    big = lot("osm:way/1", rect(0, 0, 60, 40))
    bays = bays_of(big)
    h = grid()
    out = gb.bay_line_meshes(
        (big,),
        {"osm:way/1"},
        bays,
        h,
        SPACING,
        ORIGIN,
        width_m=gp.BAY_WIDTH_M,
        depth_m=gp.BAY_DEPTH_M,
    )
    assert out.lots == 1 and out.lines > len(bays) and out.triangles > 0
    for tile in out.tiles.values():
        pos = tile.positions
        ground = sample_triangles(h, SPEC, pos[:, 0], pos[:, 1])
        assert np.abs(pos[:, 2] - ground - gb.LINE_LIFT_M).max() < 1e-6
        ring = (rect(0, 0, 60, 40),)
        inside = points_inside(ring, pos[:, 0], pos[:, 1])
        assert (inside | (distance_to_rings(ring, pos[:, 0], pos[:, 1]) <= gb.LINE_W_M)).all()
    # Nothing for a lot that is not marked.
    none = gb.bay_line_meshes(
        (big,), set(), bays, h, SPACING, ORIGIN, width_m=gp.BAY_WIDTH_M, depth_m=gp.BAY_DEPTH_M
    )
    assert none.lines == 0 and not none.tiles


def test_a_line_reaching_past_the_lot_is_left_out() -> None:
    w, d = gp.BAY_WIDTH_M, gp.BAY_DEPTH_M
    ring = rect(0, 0, 20, 20)
    a = lot("a", ring)
    bays = [("a", "lot", 0.0, 0.0, 90.0), ("a", "lot", 9.0, 0.0, 90.0)]
    out = gb.bay_line_meshes((a,), {"a"}, bays, grid(), SPACING, ORIGIN, width_m=w, depth_m=d)
    # The second bay's outer line stands at x = 10.35, past the lot's edge at 10.
    assert out.left_out == 1 and out.lines == 3


def test_the_decal_goes_into_the_txd_opaque_with_its_colour() -> None:
    # A decal like the stock one: white, its line opaque-ish, the rest transparent.
    rgba = np.full((16, 16, 4), 255, dtype=np.uint8)
    rgba[:, :, 3] = 0
    rgba[1:3, :, 3] = 153
    src = Texture(
        "decal", 16, 16, rgba.tobytes(), has_alpha=True, compression="none", mipmaps=False
    )
    (stored,) = read_txd(build_txd([src]))
    out = opaque_texture(stored, "sae_g_bay_line")
    (back,) = read_txd(build_txd([out]))
    got = decode_rgba(back, 0).reshape(16, 16, 4)
    assert back.name == "sae_g_bay_line"
    assert (got[..., 3] == 255).all()
    assert (got[..., :3] >= 250).all()


def test_bays_laid_across_each_other_get_lines_once() -> None:
    w, d = gp.BAY_WIDTH_M, gp.BAY_DEPTH_M
    # Two bays side by side, and a third laid along a crossing aisle over the first.
    bays = [
        ("a", "lot", 0.0, 0.0, 90.0),
        ("a", "lot", w, 0.0, 90.0),
        ("a", "lot", 1.0, 0.5, 0.0),
    ]
    assert len(gb.lines_of(bays, w, d)["a"]) == 3
