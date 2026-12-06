"""The game's bottom clouds at the stock height over the map's roads
(saearth.generate.clouds, docs/spikes/94)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth.generate import clouds
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode
from saearth.writers import mapsettings


def test_the_stock_clearance_is_the_stock_map_s() -> None:
    clearance = clouds.CLEARANCE_OVER_ROADS_M
    assert abs(clearance - 142.8) < 1e-9


def test_low_roads_keep_the_stock_band() -> None:
    # A coastal town: roads round 15 m, like the stock map's.
    result = clouds.bottom_clouds(np.array([5.0, 15.0, 17.0, 40.0]), np.ones(4))
    assert result.base_m == 0.0
    assert "stock band" in result.note()


def test_high_roads_lift_the_band_over_their_median() -> None:
    # An inland town at 200 m with one short road up a 380 m hill (1.2 % of the length).
    z = np.array([190.0, 200.0, 205.0, 210.0, 380.0])
    result = clouds.bottom_clouds(z, np.array([100.0, 100.0, 100.0, 100.0, 5.0]))
    assert result.median_road_m == 205.0
    assert result.base_m == 348.0  # ceil(205 + 142.8)
    assert result.roads_in_band == pytest.approx(5.0 / 405.0)  # the hill road reaches them
    assert "348 to 378 m" in result.note()


def test_a_mountain_map_keeps_its_roads_under_the_band() -> None:
    # docs/spikes/100: roads from 450 to 1,430 m, a third of their length over the
    # median + 142.8 m. The band starts where only the stock map's share of the road
    # length (2.2 %) reaches it.
    z = np.linspace(450.0, 1430.0, 1000)
    result = clouds.bottom_clouds(z, np.ones(1000))
    assert result.base_m > result.median_road_m + clouds.CLEARANCE_OVER_ROADS_M
    assert result.roads_in_band <= clouds.STOCK_ROADS_IN_BAND + 0.002
    assert result.roads_in_band > 0.0  # the highest tracks still reach it
    assert "above all but 2.2 %" in result.note()


def test_the_median_is_by_road_length() -> None:
    # One long road at 300 m outweighs four short ones at 100 m.
    z = np.array([100.0, 100.0, 100.0, 100.0, 300.0])
    w = np.array([10.0, 10.0, 10.0, 10.0, 100.0])
    assert clouds.bottom_clouds(z, w).median_road_m == 300.0


def test_no_roads_keep_the_stock_band() -> None:
    result = clouds.bottom_clouds(np.zeros(0), np.zeros(0))
    assert result.base_m == 0.0 and result.roads_in_band == 0.0


def test_road_samples_follow_vehicle_roads_only() -> None:
    nodes = (RoadNode("a", 0.0, 0.0), RoadNode("b", 100.0, 0.0), RoadNode("c", 0.0, 50.0))
    common: dict[str, Any] = {
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.2,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    car = RoadEdge("e1", "a", "b", ((0.0, 0.0), (100.0, 0.0)), "residential", "vehicle", **common)
    foot = RoadEdge("e2", "a", "c", ((0.0, 0.0), (0.0, 50.0)), "footway", "pedestrian", **common)
    graph = RoadGraph(nodes, (car, foot))
    assert car.for_vehicles and not foot.for_vehicles
    z, w = clouds.road_samples(graph, lambda xs, ys: 200.0 + xs, step_m=10.0)
    assert len(z) == 10 and w.sum() == pytest.approx(100.0)
    assert z[0] == pytest.approx(205.0) and z[-1] == pytest.approx(295.0)


def test_map_settings_clouds_round_trip(tmp_path: Path) -> None:
    path = tmp_path / mapsettings.FILE_NAME
    lifted = mapsettings.MapSettings(clouds=mapsettings.CloudSettings(bottom_base_m=348.0))
    mapsettings.write_settings(path, lifted)
    text = path.read_text(encoding="ascii")
    assert "[clouds]\nbottom_base=348\n" in text
    read = mapsettings.read_settings(text)
    assert read == lifted
    # Survives the later read, replace and write of the build's own steps.
    later = dataclasses.replace(read, limits=mapsettings.LimitSettings(20000, 9000))
    mapsettings.write_settings(path, later)
    again = mapsettings.read_settings(path.read_text(encoding="ascii"))
    assert again.clouds.bottom_base_m == 348.0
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
