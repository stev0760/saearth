"""Water polygons from raw OSM-shaped data: rings, islands, merging, dropping."""

from __future__ import annotations

import numpy as np

from saearth.generate.water import build_water_bodies
from test_water_scene import EXTENT, FRAME, HALF_WIDTH, RawBuilder, box, river_raw


def test_multipolygon_with_island() -> None:
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    river = next(b for b in build.bodies if b.kind == "river")
    assert river.id == "water:osm:relation/10"
    assert river.name == "Test River"
    lat = build.lattice
    full = river.patch.full(lat.n)

    def at(x: float, y: float) -> bool:
        return bool(full[int((y - lat.lo) // lat.m), int((x - lat.lo) // lat.m)])

    assert at(-200.0, 0.0) and at(0.0, 25.0) and at(390.0, -20.0)
    assert not at(0.0, 0.0)  # the island
    assert not at(-200.0, 40.0)
    # Area: 800 m (clipped to the extent) x 60 m minus the 100 x 20 m island.
    assert abs(river.area_m2 - (800 * 2 * HALF_WIDTH - 100 * 20)) < 2 * 800 * 2 + 1000


def test_tiny_pond_dropped_and_recorded() -> None:
    build = build_water_bodies(river_raw(), FRAME, EXTENT)
    assert [b.kind for b in build.bodies].count("pond") == 1
    reasons = dict(build.dropped)
    assert "below" in reasons["water:osm:way/6"]


def test_overlapping_polygons_merge_touching_do_not() -> None:
    b = RawBuilder()
    b.way(1, b.ring(box(-100.0, -100.0, 0.0, 0.0)), natural="water", water="lake")
    b.way(2, b.ring(box(-50.0, -50.0, 50.0, 50.0)), natural="water", water="lake")
    b.way(3, b.ring(box(50.0, -50.0, 150.0, 50.0)), natural="water", water="pond")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    ids = sorted(body.feature_ids for body in build.bodies)
    assert ids == [("osm:way/1", "osm:way/2"), ("osm:way/3",)]
    merged = next(body for body in build.bodies if len(body.feature_ids) == 2)
    assert merged.id == "water:osm:way/1"
    assert abs(merged.area_m2 - (10000 + 10000 - 2500)) < 600


def test_centreline_only_river_is_buffered_and_narrow_stream_dropped() -> None:
    b = RawBuilder()
    b.way(1, b.line([(-300.0, 100.0), (300.0, 100.0)]), waterway="river", width="24")
    b.way(2, b.line([(-300.0, -100.0), (300.0, -100.0)]), waterway="stream")
    build = build_water_bodies(b.build(), FRAME, EXTENT)
    (river,) = build.bodies
    assert river.kind == "river" and abs(river.area_m2 - 600 * 24) < 600 * 4
    assert "stream centreline 3.0 m wide" in dict(build.dropped)["osm:way/2"]


def test_build_is_deterministic() -> None:
    a = build_water_bodies(river_raw(), FRAME, EXTENT)
    b = build_water_bodies(river_raw(), FRAME, EXTENT)
    assert [x.id for x in a.bodies] == [x.id for x in b.bodies]
    for x, y in zip(a.bodies, b.bodies, strict=True):
        assert np.array_equal(x.patch.mask, y.patch.mask) and x.patch.r0 == y.patch.r0
