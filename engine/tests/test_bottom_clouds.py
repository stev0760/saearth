"""The game's bottom clouds kept off the ground (saearth.generate.clouds, docs/spikes/94)."""

from __future__ import annotations

import dataclasses
from pathlib import Path

import numpy as np
import pytest

from saearth.generate import clouds
from saearth.writers import mapsettings

CORE = (-3000.0, 3000.0)


def _core(top: float, spacing: float = 500.0) -> np.ndarray:
    n = int((CORE[1] - CORE[0]) / spacing) + 1
    grid = np.full((n, n), 50.0, dtype=np.float32)
    grid[n // 2, n // 2] = top
    return grid


def test_low_ground_keeps_the_stock_band() -> None:
    # Cork-like: the highest ground 120 m, + 20 m clearance stays under the stock 160 m.
    result = clouds.bottom_clouds(_core(120.0), CORE, 500.0)
    assert result.base_m == 0.0
    assert result.highest_ground_m == 120.0
    assert "stock band" in result.note()


def test_high_ground_lifts_the_band_above_it() -> None:
    # Kiruna-like: ground up to 376 m in the box.
    result = clouds.bottom_clouds(_core(376.2), CORE, 500.0)
    assert result.base_m == 397.0  # ceil(376.2 + 20)
    assert "lifted to 397 to 427 m" in result.note()


def test_just_over_the_stock_band_still_lifts() -> None:
    assert clouds.bottom_clouds(_core(145.0), CORE, 500.0).base_m == 165.0
    assert clouds.bottom_clouds(_core(140.0), CORE, 500.0).base_m == 0.0


def test_ring_counts_only_within_reach_of_the_box() -> None:
    ring_extent = (-25000.0, 25000.0)
    spacing = 250.0
    n = int((ring_extent[1] - ring_extent[0]) / spacing) + 1
    ring = np.full((n, n), 60.0, dtype=np.float32)
    lo = ring_extent[0]

    def at(x: float, y: float, z: float) -> None:
        ring[round((y - lo) / spacing), round((x - lo) / spacing)] = z

    # A far mountain does not lift the clouds; a ridge just past the box does.
    at(15000.0, 0.0, 1800.0)
    far = clouds.bottom_clouds(_core(120.0), CORE, 500.0, ring, ring_extent, spacing)
    assert far.base_m == 0.0
    reach = CORE[1] + 150.0 + clouds.REACH_M
    at(reach - 100.0, 0.0, 300.0)
    near = clouds.bottom_clouds(_core(120.0), CORE, 500.0, ring, ring_extent, spacing)
    assert near.highest_ground_m == 300.0 and near.base_m == 320.0
    at(reach - 100.0, 0.0, 60.0)
    at(reach + 300.0, 0.0, 300.0)
    assert clouds.bottom_clouds(_core(120.0), CORE, 500.0, ring, ring_extent, spacing).base_m == 0.0


def test_map_settings_clouds_round_trip(tmp_path: Path) -> None:
    path = tmp_path / mapsettings.FILE_NAME
    lifted = mapsettings.MapSettings(clouds=mapsettings.CloudSettings(bottom_base_m=397.0))
    mapsettings.write_settings(path, lifted)
    text = path.read_text(encoding="ascii")
    assert "[clouds]\nbottom_base=397\n" in text
    read = mapsettings.read_settings(text)
    assert read == lifted
    # Survives the later read, replace and write of the build's own steps.
    later = dataclasses.replace(read, limits=mapsettings.LimitSettings(20000, 9000))
    mapsettings.write_settings(path, later)
    again = mapsettings.read_settings(path.read_text(encoding="ascii"))
    assert again.clouds.bottom_base_m == 397.0
    # Stock: no section at all, so maps that stay stock keep their file as before.
    assert "[clouds]" not in mapsettings.settings_text(mapsettings.MapSettings())
    assert mapsettings.read_settings("[trains]\nfreight_only=1\n").clouds.bottom_base_m == 0.0
    with pytest.raises(mapsettings.MapSettingsError):
        mapsettings.read_settings("[clouds]\nbottom_base=high\n")
    for bad in (100.0, 160.0, 5000.0, float("nan")):
        with pytest.raises(mapsettings.MapSettingsError):
            mapsettings.settings_text(
                mapsettings.MapSettings(clouds=mapsettings.CloudSettings(bottom_base_m=bad))
            )
