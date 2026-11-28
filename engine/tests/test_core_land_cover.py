"""The core's land cover: the WorldCover window read (against a small sparse GeoTIFF
served by a fake range GET), the 10 m layer in the local frame, "only where OSM maps
nothing", the polygons and their ids, and that mapped woods keep exactly their trees."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from saearth.fetch import worldcover as wc
from saearth.generate._propfeatures import PropArea
from saearth.generate.forest_style import parse_forest_style
from saearth.generate.landcover import Cover, LandCoverLayer, core_layer, near_points
from saearth.generate.stands import plan_stands
from saearth.model.coords import LocalFrame

LAT, LON = 39.75, -76.70  # inside tile N39W078


def write_tile(path: Path, window: tuple[int, int, int, int], codes: np.ndarray) -> None:
    """A WorldCover-shaped tile (36000 px, 1024 tiles, deflate) with only ``window``
    (row, col, height, width) written: the rest is sparse, as no-data."""
    import rasterio
    from rasterio.transform import from_origin
    from rasterio.windows import Window

    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=wc.TILE_PIXELS,
        height=wc.TILE_PIXELS,
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_origin(-78.0, 42.0, 1 / 12000, 1 / 12000),
        tiled=True,
        blockxsize=1024,
        blockysize=1024,
        compress="deflate",
        SPARSE_OK=True,
        nodata=0,
    ) as ds:
        r, c, h, w = window
        ds.write(codes, 1, window=Window(c, r, w, h))


class FakeBucket:
    def __init__(self, files: dict[str, Path]) -> None:
        self.files = files
        self.calls: list[tuple[str, tuple[int, int] | None]] = []

    def get(self, url: str, byte_range: tuple[int, int] | None = None) -> bytes:
        self.calls.append((url, byte_range))
        path = self.files.get(url)
        if path is None:
            raise OSError(f"HTTP 404 Not Found for {url}")
        data = path.read_bytes()
        if byte_range is None:
            return data
        return data[byte_range[0] : byte_range[1]]


@pytest.fixture(scope="module")
def tile(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, np.ndarray, tuple[int, int]]:
    path = tmp_path_factory.mktemp("wc") / "tile.tif"
    # Pixel of (LAT, LON) in the tile: row from the north, column from the west.
    row = int((42.0 - LAT) * 12000) - 400
    col = int((LON + 78.0) * 12000) - 500
    rng = np.random.default_rng(5)
    codes = rng.choice(np.array([10, 30, 40, 50], dtype=np.uint8), size=(900, 1100))
    write_tile(path, (row, col, 900, 1100), codes)
    return path, codes, (row, col)


def test_window_read_matches_the_file(tmp_path: Path, tile) -> None:  # type: ignore[no-untyped-def]
    path, codes, (row, col) = tile
    bucket = FakeBucket({wc.tile_url("N39W078"): path})
    # Edges a hair inside the pixel edges (the box is rounded outward to whole pixels).
    e = 0.01 / 12000
    south, north = 42.0 - (row + 700) / 12000 + e, 42.0 - (row + 100) / 12000 - e
    west, east = -78.0 + (col + 200) / 12000 + e, -78.0 + (col + 900) / 12000 - e
    got = wc.fetch_worldcover(tmp_path, south, west, north, east, get=bucket.get)
    assert got.data.codes.shape == (600, 700)
    assert np.array_equal(got.data.codes, codes[100:700, 200:900])
    assert got.requests == len(bucket.calls) <= 4
    # Cached: no more requests, and offline works.
    n = len(bucket.calls)
    again = wc.fetch_worldcover(tmp_path, south, west, north, east, get=bucket.get, offline=True)
    assert len(bucket.calls) == n and again.sha256 == got.sha256
    assert np.array_equal(again.data.codes, got.data.codes)


def test_sea_without_a_tile_is_a_cached_empty_result(tmp_path: Path) -> None:
    bucket = FakeBucket({})
    got = wc.fetch_worldcover(tmp_path, 39.1, -71.2, 39.15, -71.1, get=bucket.get)
    assert got.data.missing == ("N39W072",) and not got.data.codes.any()
    with pytest.raises(wc.WorldCoverFetchError):
        wc.fetch_worldcover(tmp_path, 40.1, -71.2, 40.15, -71.1, get=bucket.get, offline=True)


def test_tile_names() -> None:
    assert wc.tile_name(39.75, -76.7) == "N39W078"
    assert wc.tile_name(-0.5, 0.5) == "S03E000"
    assert wc.tiles_for_bbox(41.9, -75.1, 42.1, -74.9) == sorted(
        ["N39W078", "N39W075", "N42W078", "N42W075"]
    )


def synthetic(codes: np.ndarray) -> wc.WorldCover:
    """A WorldCover object around (LAT, LON) of the given codes."""
    h, w = codes.shape
    col0 = int(np.floor(LON * 12000)) - w // 2
    row0 = int(np.floor(LAT * 12000)) + h // 2
    return wc.WorldCover(codes.astype(np.uint8), col0, row0, ("N39W078",), ())


def test_layer_is_in_the_local_frame_and_respects_mapped_areas() -> None:
    frame = LocalFrame(LAT, LON)
    codes = np.full((200, 200), 40, dtype=np.uint8)  # cropland
    # A wood in the north-east quarter of the source window.
    codes[:100, 100:] = 10
    layer = core_layer(synthetic(codes), frame, (-500.0, 500.0), ())
    assert layer.shape == (100, 100) and layer.origin == (-500.0, -500.0)
    x = np.array([200.0, -200.0])
    y = np.array([200.0, -200.0])
    assert list(layer.class_at(x, y)) == [Cover.WOODED, Cover.CROPLAND]
    mapped = PropArea(
        "osm:way/1",
        "farmland",
        (np.array([(0.0, 0.0), (300.0, 0.0), (300.0, 300.0), (0.0, 300.0)]),),
        (("landuse", "farmland"),),
    )
    layer2 = core_layer(synthetic(codes), frame, (-500.0, 500.0), (mapped,))
    assert layer2.mapped.sum() == 30 * 30
    assert not layer2.unmapped(Cover.WOODED)[layer2.mapped].any()
    woods = layer2.areas(Cover.WOODED, kind="wood")
    assert woods and all(a.id.startswith("worldcover:wooded/") for a in woods)
    assert all(a.id > "osm:" for a in woods)  # mapped areas win where both hold a point
    total = sum(a.area_m2 for a in woods)
    assert total == pytest.approx(float(layer2.unmapped(Cover.WOODED).sum()) * 100.0)


def test_areas_trace_holes_and_drop_small_pieces() -> None:
    classes = np.zeros((20, 20), dtype=np.uint8)
    classes[2:12, 2:12] = Cover.WOODED
    classes[5:8, 5:8] = Cover.GRASSLAND  # a clearing
    classes[15, 15] = Cover.WOODED  # one lone cell
    layer = LandCoverLayer(classes, np.zeros_like(classes, bool), (0.0, 0.0), 10.0, "test")
    all_areas = layer.areas(Cover.WOODED)
    assert [a.id for a in all_areas] == ["worldcover:wooded/15_15", "worldcover:wooded/2_2"]
    big = layer.areas(Cover.WOODED, min_area_m2=300.0)
    assert len(big) == 1 and len(big[0].rings) == 2
    assert big[0].area_m2 == pytest.approx((100 - 9) * 100.0)
    near = near_points(np.array([[25.0, 25.0]]), 0.0, 10.0, (20, 20), 20.0)
    trimmed = layer.areas(Cover.WOODED, exclude=near)
    assert sum(a.area_m2 for a in trimmed) < sum(a.area_m2 for a in all_areas)


def test_mapped_woods_keep_their_trees_when_land_cover_adds_a_neighbour() -> None:
    style = parse_forest_style(
        "forest kind oak type=broadleaf leaf=a bark=b height=14-20 crown=0.6 spread=0.3 lift=45\n"
        "forest mix broadleaved oak=1\nforest default broadleaved\n"
        "forest stand spacing=6 jitter=0.9 edge=15 edge_keep=0.4 ragged=8\n"
        "forest area wood density=1.0\n"
    )
    osm = PropArea(
        "osm:way/7",
        "wood",
        (np.array([(0.0, 0.0), (200.0, 0.0), (200.0, 200.0), (0.0, 200.0)]),),
        (("natural", "wood"),),
    )
    # A land-cover wood that overlaps the mapped one by a few metres, as cell-edge
    # outlines do along a mapped edge.
    lc = PropArea(
        "worldcover:wooded/0_0",
        "wood",
        (np.array([(190.0, 0.0), (400.0, 0.0), (400.0, 200.0), (190.0, 200.0)]),),
        (("landcover", "wooded"),),
    )

    def flat(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.full(np.shape(x), 100.0)

    def free(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return np.ones(np.shape(x), dtype=bool)

    alone = plan_stands([osm], style, extent=(-3000.0, 3000.0), ground=flat, free=free)
    both = plan_stands([osm, lc], style, extent=(-3000.0, 3000.0), ground=flat, free=free)
    assert len(both) > len(alone)
    a = {(round(x, 6), round(y, 6)) for x, y in zip(alone.x, alone.y, strict=True)}
    b = {(round(x, 6), round(y, 6)) for x, y in zip(both.x, both.y, strict=True)}
    assert a <= b
    inside = (both.x <= 200.0) & (both.x >= 0.0)
    ours = {(round(x, 6), round(y, 6)) for x, y in zip(both.x[inside], both.y[inside], strict=True)}
    assert a <= ours


def test_mapped_land_use_takes_every_use_area_but_not_designations() -> None:
    import json

    frame = LocalFrame(LAT, LON)

    def node(i: int, dx: float, dy: float) -> dict[str, object]:
        return {"type": "node", "id": i, "lat": LAT + dy * 1e-4, "lon": LON + dx * 1e-4}

    nodes = [node(1, 0, 0), node(2, 1, 0), node(3, 1, 1), node(4, 0, 1)]
    square = [1, 2, 3, 4, 1]
    doc_a = {
        "elements": [
            *nodes,
            {"type": "way", "id": 10, "nodes": square, "tags": {"amenity": "school"}},
            {"type": "way", "id": 11, "nodes": square, "tags": {"leisure": "nature_reserve"}},
            {"type": "way", "id": 12, "nodes": [1, 2, 3], "tags": {"landuse": "quarry"}},
            {"type": "way", "id": 13, "nodes": [1, 2, 3]},
            {"type": "way", "id": 14, "nodes": [3, 4, 1]},
            {
                "type": "relation",
                "id": 20,
                "members": [
                    {"type": "way", "ref": 13, "role": "outer"},
                    {"type": "way", "ref": 14, "role": "outer"},
                ],
                "tags": {"type": "multipolygon", "landuse": "quarry"},
            },
        ]
    }
    # The same school in a second answer, untagged there: counted once, with its tags.
    doc_b = {"elements": [*nodes, {"type": "way", "id": 10, "nodes": square}]}
    from saearth.generate.landcover import mapped_land_use

    areas = mapped_land_use([json.dumps(doc_b).encode(), json.dumps(doc_a).encode()], frame)
    assert [(a.id, a.kind) for a in areas] == [
        ("osm:relation/20", "landuse=quarry"),
        ("osm:way/10", "amenity=school"),
    ]
    assert areas[0].area_m2 == pytest.approx(areas[1].area_m2)
