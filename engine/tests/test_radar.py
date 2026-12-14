"""Radar picture and tiles from synthetic layers."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate import radar
from saearth.generate.surfaces import Surface


def square(x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], dtype=np.float64)


def test_orientation_and_layers() -> None:
    classes = np.full((48, 48), Surface.FIELD, dtype=np.uint8)
    classes[:24, :24] = Surface.WOOD  # south-west quarter
    layers = radar.MapLayers(
        extent=(-600.0, 600.0),
        cell_classes=classes,
        cell_spacing=25.0,
        water_rings=[(square(300, 300, 500, 500),)],  # north-east
        building_rings=[(square(-500, 400, -400, 500),)],  # north-west
        roads=[radar.RoadLine(np.array([(-600.0, -100.0), (600.0, -100.0)]), 10.0, "main")],
    )
    img = radar.render_map(layers, size=120, style=radar.CLEAN)
    assert img.shape == (120, 120, 4)
    px = 1200 / 120

    def at(x: float, y: float) -> tuple[int, ...]:
        col = int((x + 600) / px)
        row = int((600 - y) / px)
        return tuple(int(v) for v in img[row, col, :3])

    assert at(-300, -300) == radar.CLEAN.ground[Surface.WOOD]  # south-west, lower left
    assert at(300, -300) == radar.CLEAN.ground[Surface.FIELD]
    assert at(400, 400) == radar.CLEAN.water
    assert at(-450, 450) == radar.CLEAN.building
    assert at(0, -100) == radar.CLEAN.road["main"]
    assert at(0, -130) != radar.CLEAN.road["main"]


def test_tiles_numbered_from_north_west() -> None:
    img = np.zeros((24, 24, 4), dtype=np.uint8)
    img[0:2, 0:2] = 1  # north-west corner
    img[22:24, 22:24] = 2  # south-east corner
    tiles = radar.radar_tiles(img, grid=12)
    assert len(tiles) == 144
    assert (tiles[0] == 1).all() and (tiles[143] == 2).all()
    assert tiles[11].shape == (2, 2, 4)
    with pytest.raises(ValueError):
        radar.radar_tiles(np.zeros((25, 25, 4), np.uint8))


def test_render_deterministic() -> None:
    layers = radar.MapLayers(
        extent=(-100.0, 100.0),
        roads=[radar.RoadLine(np.array([(-90.0, -90.0), (90.0, 80.0)]), 4.0, "minor")],
    )
    a = radar.render_map(layers, size=64)
    b = radar.render_map(layers, size=64)
    assert np.array_equal(a, b)
    assert (a[..., :3] == radar.CLEAN.road["minor"]).all(axis=-1).any()


def test_streams_water_as_water_and_dry_beds_as_ground() -> None:
    # A channel's water in the water colour, a dry creek bed in a ground colour (not a
    # blue that reads as water), each at least a pixel wide though a few metres wide.
    cells = np.zeros((300, 300), dtype=np.uint8)
    cells[:, 50:52] = 1  # 4 m of water, x -500..-496
    cells[:, 200:202] = 2  # 4 m of dry bed, x -200..-196
    layers = radar.MapLayers(extent=(-600.0, 0.0), streams=(-600.0, 2.0, cells))
    img = radar.render_map(layers, size=120)  # 5 m a pixel
    style = radar.CLEAN
    row = img[60, :, :3]
    assert (row == style.water).all(axis=1).sum() >= 1
    bed = (row == style.stream_bed).all(axis=1)
    assert bed.sum() >= 1
    assert style.stream_bed != style.water
    assert int(np.flatnonzero(bed)[0]) in (79, 80)
