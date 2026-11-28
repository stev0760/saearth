"""The scenic ring's land cover: the fetch stage (offline, a fake network) and the
classification into cover shares (docs/spikes/39-ring-land-cover.md)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from saearth.build import cached
from saearth.build.glue import farland
from saearth.fetch import landcover, mapdata
from saearth.model.coords import LocalFrame
from saearth.ring import landcover as rl

FRAME = LocalFrame(41.1378, -77.4508)
BOX = (41.0, -77.6, 41.3, -77.3)


def _node(i: int, x: float, y: float) -> dict[str, object]:
    lat, lon = FRAME.to_geodetic(x, y)
    return {"type": "node", "id": i, "lat": lat, "lon": lon}


def _square(
    first: int, x0: float, y0: float, size: float
) -> tuple[list[dict[str, object]], list[int]]:
    pts = [(x0, y0), (x0 + size, y0), (x0 + size, y0 + size), (x0, y0 + size)]
    nodes = [_node(first + k, x, y) for k, (x, y) in enumerate(pts)]
    return nodes, [first, first + 1, first + 2, first + 3, first]


def answer() -> bytes:
    """A wood 4 km square, a field inside it, a lake inside the field, a town apart; a
    wood relation with a hole; a named way (names are dropped)."""
    els: list[dict[str, object]] = []
    n, ring = _square(1, -2000.0, 4000.0, 4000.0)
    els += n
    els.append({"type": "way", "id": 10, "nodes": ring, "tags": {"landuse": "forest", "name": "X"}})
    n, ring = _square(20, -1000.0, 5000.0, 2000.0)
    els += n
    els.append({"type": "way", "id": 11, "nodes": ring, "tags": {"landuse": "farmland"}})
    n, ring = _square(40, -250.0, 5750.0, 500.0)
    els += n
    els.append({"type": "way", "id": 12, "nodes": ring, "tags": {"natural": "water"}})
    n, ring = _square(60, 5000.0, -5000.0, 1000.0)
    els += n
    els.append({"type": "way", "id": 13, "nodes": ring, "tags": {"landuse": "residential"}})
    # A multipolygon wood with an inner ring (a clearing).
    n, outer = _square(80, -8000.0, -8000.0, 3000.0)
    els += n
    n, inner = _square(90, -7000.0, -7000.0, 1000.0)
    els += n
    els.append({"type": "way", "id": 20, "nodes": outer})
    els.append({"type": "way", "id": 21, "nodes": inner})
    els.append(
        {
            "type": "relation",
            "id": 30,
            "members": [
                {"type": "way", "ref": 20, "role": "outer"},
                {"type": "way", "ref": 21, "role": "inner"},
            ],
            "tags": {"type": "multipolygon", "natural": "wood"},
        }
    )
    doc = {"version": 0.6, "osm3s": {"timestamp_osm_base": "2026-11-27T00:00:00Z"}, "elements": els}
    return json.dumps(doc).encode("utf-8")


class Net:
    def __init__(self, fail: int = 0) -> None:
        self.calls = 0
        self.fail = fail

    def post(self, url: str, body: bytes) -> bytes:
        self.calls += 1
        if self.calls <= self.fail:
            raise OSError("HTTP 504 Gateway Timeout")
        assert b"saearth+ring+land+cover" in body
        return answer()


def test_query_text_is_stable_and_coarse() -> None:
    q = landcover.overpass_landcover_query(*BOX)
    assert q == landcover.overpass_landcover_query(*BOX)
    assert "(if:length()>400)" in q and '"landuse"~"^(' in q and "forest" in q
    assert q != landcover.overpass_landcover_query(41.0, -77.6, 41.31, -77.3)
    with pytest.raises(ValueError):
        landcover.overpass_landcover_query(41.3, -77.6, 41.0, -77.3)


def test_fetch_caches_and_reads_back_offline(tmp_path: Path) -> None:
    net = Net(fail=1)
    first = landcover.fetch_landcover(tmp_path, *BOX, post=net.post, sleep=lambda s: None)
    assert net.calls == 2  # one failure, one retry
    again = landcover.fetch_landcover(tmp_path, *BOX, offline=True)
    assert again.sha256 == first.sha256 and again.raw == first.raw
    assert first.osm_base == "2026-11-27T00:00:00Z"
    way = next(w for w in first.raw.ways if w.feature_id.endswith("10"))
    assert way.tag_map() == {"landuse": "forest"}  # the name is dropped
    with pytest.raises(landcover.LandCoverFetchError):
        landcover.fetch_landcover(tmp_path, 41.0, -77.6, 41.31, -77.3, offline=True)
    with pytest.raises(landcover.LandCoverFetchError):
        landcover.fetch_landcover(
            tmp_path / "other", *BOX, post=Net(fail=9).post, sleep=lambda s: None
        )


def test_source_is_listed_with_its_licence_and_only_for_a_ring(tmp_path: Path) -> None:
    source = next(s for s in mapdata.SOURCES if s.id == "ring_land_cover")
    assert "ODbL" in source.licence and not source.required
    net = mapdata.Network(
        post=Net().post, get=mapdata.OFFLINE.get, download=mapdata.OFFLINE.download
    )
    out = mapdata.fetch(
        tmp_path,
        41.1378,
        -77.4508,
        6.0,
        "x",
        only=["ring_land_cover"],
        progress=lambda f, m: None,
        net=net,
        ring_km=20.0,
    )
    assert out[0].state == "fetched"
    assert mapdata.is_cached(
        "ring_land_cover", tmp_path, FRAME, (-3000.0, 3000.0), "x", ring_km=20.0
    )
    assert not mapdata.is_cached(
        "ring_land_cover", tmp_path, FRAME, (-3000.0, 3000.0), "x", ring_km=25.0
    )
    # The build reads it from the cache only; a miss is the stage's own error.
    assert cached.ring_land_cover(tmp_path, FRAME, 20.0).raw.ways
    with pytest.raises(landcover.LandCoverFetchError):
        cached.ring_land_cover(tmp_path, FRAME, 25.0)


def test_cover_classes() -> None:
    assert rl.cover_class({"landuse": "forest"}) == rl.WOOD
    assert rl.cover_class({"natural": "wood", "landuse": "residential"}) == rl.WOOD
    assert rl.cover_class({"landuse": "farmland"}) == rl.OPEN
    assert rl.cover_class({"natural": "wetland", "wetland": "swamp"}) == rl.WOOD
    assert rl.cover_class({"natural": "wetland"}) == rl.OPEN
    assert rl.cover_class({"waterway": "riverbank"}) == rl.WATER
    assert rl.cover_class({"landuse": "industrial"}) == rl.BUILT
    assert rl.cover_class({"amenity": "school"}) is None


def shares(tmp_path: Path) -> tuple[rl.CoverShares, np.ndarray]:
    raw = landcover.parse_landcover_overpass(answer())
    areas = rl.cover_areas(raw, FRAME)
    classes = rl.paint(areas, 10000.0, 62.5)
    return rl.ring_shares(classes, 81, 4), classes


def node(v: float) -> int:
    return round((v + 10000.0) / 250.0)


def test_smaller_areas_and_water_win(tmp_path: Path) -> None:
    s, _ = shares(tmp_path)
    # Deep in the wood, in the field inside it, in the lake inside the field.
    assert s.wood[node(5500), node(-1500)] == pytest.approx(1.0)
    assert s.open[node(5250), node(-750)] == pytest.approx(1.0)
    assert s.water[node(6000), node(0)] == pytest.approx(1.0)
    assert s.built[node(-4500), node(5500)] == pytest.approx(1.0)
    # The relation's hole is not wooded; its ring is; outside everything is unknown.
    assert s.wood[node(-6500), node(-6500)] == pytest.approx(0.0)
    assert s.wood[node(-7500), node(-7500)] == pytest.approx(1.0)
    assert s.known[node(0), node(-9000)] == pytest.approx(0.0)
    # A sample on the wood's edge is part wooded.
    edge = s.wood[node(4000), node(0)]
    assert 0.3 < edge < 0.7
    assert np.all(s.known <= 1.0 + 1e-9)


def test_blend_uses_inferred_cover_only_where_unmapped(tmp_path: Path) -> None:
    s, _ = shares(tmp_path)
    inferred = np.full(s.wood.shape, 0.8)
    cover = rl.blend_cover(s, inferred)
    assert cover[node(5250), node(-750)] == pytest.approx(0.0)  # mapped field
    assert cover[node(0), node(-9000)] == pytest.approx(0.8)  # unmapped
    assert cover[node(5500), node(-1500)] == pytest.approx(1.0)


def test_single_holes_in_woods_close() -> None:
    c = np.ones((7, 7))
    c[3, 3] = 0.0
    c[0:3, 0:3] = 0.0  # a real clearing of nine samples stays
    out = rl.fill_holes(c)
    assert out[3, 3] >= 0.75
    assert out[1, 1] == 0.0


def test_ring_ground_shades_toward_the_canopy_by_cover() -> None:
    z = np.zeros((5, 5))
    light = np.full((5, 5), 0.7)
    cover = np.zeros((5, 5))
    cover[2, 2] = 1.0
    cover[2, 3] = 0.5
    rgb = farland.ring_ground(z, 250.0, light, cover, None, {"field": (120, 150, 80)}, (48, 54, 34))
    open_, wood, half = rgb[0, 0], rgb[2, 2], rgb[2, 3]
    assert open_.sum() > half.sum() > wood.sum()
    assert np.allclose(half, (open_ + wood) / 2, atol=3)
