"""Draped paved areas (car parks)."""

from __future__ import annotations

import numpy as np

from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.generate.paved import LOT_LIFT_M, paved_area_meshes


def test_lot_lies_on_the_ground_and_splits_at_tiles() -> None:
    spacing = 12.5
    n = 81  # 1000 m of nodes from -500
    ys, xs = np.mgrid[0:n, 0:n] * spacing
    h = 50.0 + 0.05 * xs + 0.02 * ys + 2.0 * np.sin(xs / 37.0)
    ring = np.array([(230.0, -20.0), (290.0, -20.0), (290.0, 40.0), (230.0, 40.0)])
    hole = np.array([(250.0, 0.0), (260.0, 0.0), (260.0, 10.0), (250.0, 10.0)])
    far = np.array([(5000.0, 0.0), (5010.0, 0.0), (5010.0, 10.0)])
    m = paved_area_meshes(
        [("lot", [ring, hole]), ("far", [far])],
        h,
        spacing,
        (-500.0, -500.0),
        extent=(-500.0, 500.0),
        tile_m=250.0,
    )
    assert m.areas == 1 and m.skipped == (("far", "outside the core"),)
    assert len(m.tiles) == 4  # x = 250 and y = 0 are tile lines
    spec = GridSpec(spacing, -500.0, -500.0, n, n)
    area = 0.0
    for tile in m.tiles.values():
        p = tile.positions
        ground = sample_triangles(h, spec, p[:, 0], p[:, 1])
        assert np.allclose(p[:, 2], ground + LOT_LIFT_M, atol=1e-6)
        t = p[tile.triangles]
        cross = (t[:, 1, 0] - t[:, 0, 0]) * (t[:, 2, 1] - t[:, 0, 1]) - (
            t[:, 1, 1] - t[:, 0, 1]
        ) * (t[:, 2, 0] - t[:, 0, 0])
        assert (cross > 0).all()
        area += float(cross.sum()) / 2
    assert abs(area - (60 * 60 - 10 * 10)) < 1e-6
