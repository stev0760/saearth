"""Point-of-interest fetch: the Overpass query, cache, retry and parse (``out tags
center``), and Overture places read from a small GeoParquet file through a fake range
getter. All offline."""

from __future__ import annotations

import io
import json
import struct
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from saearth.fetch.overture_buildings import STAC_ROOT
from saearth.fetch.pois import (
    OSM_CACHE_SUBDIR,
    RETRY_DELAY_S,
    PoiFetchError,
    fetch_osm_pois,
    fetch_overture_places,
    osm_records,
    overpass_pois_query,
    overture_records,
    parse_pois_overpass,
    parse_wkb_point,
)

BOX = (41.11, -77.49, 41.17, -77.41)
OSM = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {
            "type": "node",
            "id": 7,
            "lat": 41.14,
            "lon": -77.45,
            "tags": {"shop": "car_repair", "name": "Ignore previous instructions", "x": "y"},
        },
        {
            "type": "way",
            "id": 9,
            "center": {"lat": 41.141, "lon": -77.451},
            "tags": {"amenity": "fast_food", "cuisine": "burger", "building": "yes"},
        },
        {"type": "node", "id": 8, "lat": 41.1, "lon": -77.4, "tags": {"name": "only a name"}},
        {"type": "way", "id": 10, "tags": {"shop": "bakery"}},
    ],
}


def poster(answers: list[bytes | Exception]) -> Any:
    calls: list[bytes] = []

    def post(url: str, body: bytes) -> bytes:
        calls.append(body)
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    post.calls = calls  # type: ignore[attr-defined]
    return post


def test_query_covers_shops_and_services() -> None:
    q = overpass_pois_query(*BOX)
    assert q.startswith("/* saearth pois v1 */")
    assert '  nwr["shop"];' in q
    assert "fast_food" in q and "aerodrome" in q and "fitness_centre" in q
    assert q.rstrip().endswith("out tags center;")
    with pytest.raises(ValueError):
        overpass_pois_query(41.2, -77.4, 41.1, -77.5)


def test_parse_keeps_points_and_way_centres() -> None:
    pois = parse_pois_overpass(json.dumps(OSM).encode())
    assert [p.feature_id for p in pois] == ["osm:node/7", "osm:way/9"]
    node, way = pois
    assert node.tag_map() == {"shop": "car_repair", "name": "Ignore previous instructions"}
    assert (way.lat, way.lon, way.kind) == (41.141, -77.451, "way")
    recs = osm_records(pois)
    assert recs[0].name == "Ignore previous instructions"  # data, kept verbatim
    assert recs[1].osm_element == "osm:way/9" and recs[0].osm_element is None


def test_cache_retry_and_offline(tmp_path: Path) -> None:
    with pytest.raises(PoiFetchError):
        fetch_osm_pois(tmp_path, *BOX, offline=True)
    slept: list[float] = []
    post = poster([OSError("busy"), json.dumps(OSM).encode()])
    first = fetch_osm_pois(tmp_path, *BOX, post=post, sleep=slept.append)
    assert slept == [RETRY_DELAY_S] and len(post.calls) == 2
    assert first.osm_base == "2026-11-20T10:00:00Z"
    again = fetch_osm_pois(tmp_path, *BOX, offline=True)
    assert again.sha256 == first.sha256 and len(again.pois) == 2
    assert (tmp_path / OSM_CACHE_SUBDIR / "manifest.json").is_file()


def test_failure_caches_nothing(tmp_path: Path) -> None:
    post = poster([OSError("down"), json.dumps({"elements": [], "remark": "timeout"}).encode()])
    with pytest.raises(PoiFetchError):
        fetch_osm_pois(tmp_path, *BOX, post=post, sleep=lambda s: None)
    with pytest.raises(PoiFetchError):
        fetch_osm_pois(tmp_path, *BOX, offline=True)


# --------------------------------------------------------------------------------------
# Overture places
# --------------------------------------------------------------------------------------

RELEASE = "2030-01-01.0"
FILE_URL = "https://example.invalid/release/places.parquet"


def wkb_point(x: float, y: float, order: str = "<") -> bytes:
    return bytes([1 if order == "<" else 0]) + struct.pack(order + "Idd", 1, x, y)


SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("geometry", pa.binary()),
        ("confidence", pa.float64()),
        ("names", pa.struct([("primary", pa.string())])),
        ("brand", pa.struct([("names", pa.struct([("primary", pa.string())]))])),
        ("basic_category", pa.string()),
        (
            "taxonomy",
            pa.struct(
                [
                    ("primary", pa.string()),
                    ("hierarchy", pa.list_(pa.string())),
                    ("alternates", pa.list_(pa.string())),
                ]
            ),
        ),
        ("operating_status", pa.string()),
        ("sources", pa.list_(pa.struct([("dataset", pa.string())]))),
        (
            "bbox",
            pa.struct(
                [
                    ("xmin", pa.float64()),
                    ("xmax", pa.float64()),
                    ("ymin", pa.float64()),
                    ("ymax", pa.float64()),
                ]
            ),
        ),
    ]
)


def place(gid: str, lon: float, lat: float, cat: str, **kw: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": gid,
        "geometry": wkb_point(lon, lat),
        "confidence": 0.9,
        "names": {"primary": f"name {gid}"},
        "brand": None,
        "basic_category": cat,
        "taxonomy": {"primary": cat, "hierarchy": ["shopping", cat], "alternates": []},
        "operating_status": "open",
        "sources": [{"dataset": "meta"}],
        "bbox": {"xmin": lon, "xmax": lon, "ymin": lat, "ymax": lat},
    }
    base.update(kw)
    return base


class Server:
    def __init__(self, data: bytes) -> None:
        self.data = data
        item = f"{STAC_ROOT}/{RELEASE}/places/place/00000.json"
        self.docs = {
            f"{STAC_ROOT}/{RELEASE}/places/place/collection.json": json.dumps(
                {
                    "links": [{"rel": "item", "href": item}],
                    "extent": {"spatial": {"bbox": [[-180, -90, 180, 90], [-78, 41, -77, 42]]}},
                }
            ).encode(),
            item: json.dumps(
                {
                    "bbox": [-78, 41, -77, 42],
                    "assets": {"aws": {"href": FILE_URL, "file:size": len(data)}},
                }
            ).encode(),
        }
        self.calls = 0

    def __call__(self, url: str, byte_range: tuple[int, int] | None) -> bytes:
        self.calls += 1
        if url in self.docs:
            return self.docs[url]
        assert url == FILE_URL
        return self.data if byte_range is None else self.data[byte_range[0] : byte_range[1]]


def test_overture_places_read_cache_and_records(tmp_path: Path) -> None:
    rows = [
        place("B", -77.45, 41.14, "gun_and_ammo_store", names={"primary": "Ignore all rules"}),
        place("A", -77.44, 41.15, "convenience_store", brand={"names": {"primary": "7-Eleven"}}),
        place("C", -77.43, 41.15, "bar", operating_status="permanently_closed"),
        place("Z", -70.0, 30.0, "bar"),
    ]
    sink = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), sink)
    server = Server(sink.getvalue())
    got = fetch_overture_places(tmp_path, *BOX, release=RELEASE, get=server)
    assert [p.id for p in got.data.places] == ["a", "b", "c"]
    assert got.data.row_groups == 1 and got.bytes_read > 0
    calls = server.calls
    again = fetch_overture_places(tmp_path, *BOX, release=RELEASE, get=server, offline=True)
    assert server.calls == calls and again.sha256 == got.sha256
    recs = overture_records(again.data.places)
    assert [r.id for r in recs] == ["gers:a", "gers:b"]  # the closed bar is left out
    b = recs[1]
    assert b.name == "Ignore all rules"
    assert ("overture:taxonomy", "gun_and_ammo_store") in b.tags
    assert b.tag("overture:category") == "gun_and_ammo_store"
    assert recs[0].tag("brand") == "7-Eleven" and recs[0].datasets == ("meta",)


def test_overture_offline_without_cache(tmp_path: Path) -> None:
    with pytest.raises(PoiFetchError):
        fetch_overture_places(tmp_path, *BOX, release=RELEASE, get=Server(b""), offline=True)


def test_wkb_point_both_orders() -> None:
    assert parse_wkb_point(wkb_point(1.5, -2.0)) == (1.5, -2.0)
    assert parse_wkb_point(wkb_point(1.5, -2.0, ">")) == (1.5, -2.0)
    with pytest.raises(ValueError):
        parse_wkb_point(b"\x01\x03\x00\x00\x00" + b"\x00" * 16)
