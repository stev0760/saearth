from __future__ import annotations

import pytest

from saearth.model.ids import geometry_id, gers_id, osm_id, stable_id

SQUARE = [[[-77.45, 41.13], [-77.44, 41.13], [-77.44, 41.14], [-77.45, 41.14], [-77.45, 41.13]]]


def test_preference_order() -> None:
    geometry = ("Polygon", SQUARE)
    assert stable_id(gers="08B2A", osm=("way", 5), geometry=geometry) == "gers:08b2a"
    assert stable_id(osm=("way", 5), geometry=geometry) == "osm:way/5"
    assert stable_id(geometry=geometry).startswith("geom:")


def test_needs_something() -> None:
    with pytest.raises(ValueError):
        stable_id()


def test_geometry_id_is_stable_and_known() -> None:
    # A fixed expected value guards against accidental changes to the hashing scheme,
    # which would orphan every geometry-keyed edit in existing maps.
    assert geometry_id("Point", [-77.4508, 41.1378]) == "geom:45880d3c6da1cac756ac"


def test_geometry_id_ignores_float_noise() -> None:
    noisy = [[[x + 1e-10, y - 1e-10] for x, y in SQUARE[0]]]
    assert geometry_id("Polygon", noisy) == geometry_id("Polygon", SQUARE)


def test_geometry_id_accepts_tuples_and_ints() -> None:
    assert geometry_id("Point", (10, 20)) == geometry_id("Point", [10.0, 20.0])
    assert geometry_id("Point", [-0.0, 0]) == geometry_id("Point", [0.0, 0.0])


def test_geometry_id_distinguishes_type_and_shape() -> None:
    assert geometry_id("LineString", SQUARE[0]) != geometry_id("MultiPoint", SQUARE[0])
    assert geometry_id("Point", [1.0, 2.0]) != geometry_id("Point", [2.0, 1.0])


def test_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        gers_id("  ")
    with pytest.raises(ValueError):
        osm_id("area", 1)
    with pytest.raises(ValueError):
        osm_id("way", 0)
    with pytest.raises(TypeError):
        geometry_id("Point", ["a", "b"])
    with pytest.raises(TypeError):
        geometry_id("Point", [True, False])
