"""The one real download: Copernicus GLO-30 for Lock Haven, PA.

Runs only when SAEARTH_NETWORK_TESTS is set. The cache is <SAEARTH_LIBRARY>/cache when
that is set (dev runs use local/library), else a pytest temp folder.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
import rasterio

from saearth.config import ENV_LIBRARY
from saearth.fetch.dem import fetch_dem, verify_tile
from saearth.generate.heightgrid import grid_bbox, sample_heights
from saearth.model.coords import LocalFrame

LOCK_HAVEN = (41.1378, -77.4508)


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_lock_haven_real_download(tmp_path: Path) -> None:
    library = os.environ.get(ENV_LIBRARY)
    cache = Path(library) / "cache" if library else tmp_path / "cache"
    frame = LocalFrame(*LOCK_HAVEN)
    extent = (-3000.0, 3000.0)
    dem = fetch_dem(cache, *grid_bbox(frame, extent))
    assert [t.name for t in dem.tiles] == ["Copernicus_DSM_COG_10_N41_00_W078_00_DEM"]
    for tile in dem.tiles:
        verify_tile(tile)

    heights = sample_heights(frame, dem, extent, 30.0)
    assert heights.shape == (201, 201)
    centre = float(heights[100, 100])

    # Independent check of position and orientation: the raw pixel nearest the centre.
    tile = dem.tiles[0]
    assert tile.path is not None
    with rasterio.open(tile.path) as src:
        row, col = src.index(LOCK_HAVEN[1], LOCK_HAVEN[0])
        raw = float(src.read(1)[row, col])

    print(
        f"\nLock Haven centre {centre:.2f} m (raw nearest pixel {raw:.2f} m), "
        f"core min {heights.min():.2f} m, max {heights.max():.2f} m"
    )
    assert 140.0 < centre < 210.0
    assert abs(centre - raw) < 5.0
    assert np.isfinite(heights).all()
    assert 100.0 < float(heights.min()) < float(heights.max()) < 800.0
