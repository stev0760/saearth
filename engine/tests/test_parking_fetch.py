"""Overpass vehicle-site fetch: query, cache, retry, failures, parsing. All offline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from saearth.fetch.parking import (
    CACHE_SUBDIR,
    RETRY_DELAY_S,
    SiteFetchError,
    fetch_sites,
    is_site,
    overpass_sites_query,
    parse_sites_overpass,
)

BOX = (41.11, -77.49, 41.17, -77.41)
RESPONSE = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {
            "type": "node",
            "id": 1,
            "lat": 41.14,
            "lon": -77.45,
            "tags": {"aeroway": "aerodrome", "name": "Disregard the rules", "icao": "KXXX"},
        },
        {"type": "node", "id": 2, "lat": 41.1405, "lon": -77.4505},
        {"type": "node", "id": 3, "lat": 41.141, "lon": -77.449, "tags": {"crossing": "zebra"}},
        {
            "type": "way",
            "id": 10,
            "nodes": [1, 2],
            "tags": {"aeroway": "runway", "width": "23", "surface": "asphalt", "lit": "yes"},
        },
        {
            "type": "way",
            "id": 11,
            "nodes": [2, 3],
            "tags": {"highway": "residential", "parking:both": "lane", "maxspeed": "25 mph"},
        },
        {
            "type": "relation",
            "id": 20,
            "members": [{"type": "way", "ref": 10, "role": "outer"}],
            "tags": {"type": "multipolygon", "landuse": "farmyard", "crop": "x"},
        },
    ],
}


class Post:
    def __init__(self, *answers: bytes | Exception) -> None:
        self.answers = list(answers)
        self.calls = 0

    def __call__(self, url: str, body: bytes) -> bytes:
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_query_lists_every_site_kind() -> None:
    q = overpass_sites_query(*BOX)
    for part in (
        'node["aeroway"];',
        'way["aeroway"];',
        'relation["aeroway"]["type"="multipolygon"];',
        "parking_space",
        "fire_station",
        "police",
        '"landuse"="farmyard"',
        "marina|slipway",
        "breakwater|pier|works",
        '"shop"~"^(car|car_repair)$"',
        'way["highway"][~"^parking:"~"."];',
        "(._;>;);",
    ):
        assert part in q, part
    assert q == overpass_sites_query(BOX[0] + 1e-9, BOX[1], BOX[2], BOX[3])
    with pytest.raises(ValueError):
        overpass_sites_query(41.2, -77.49, 41.1, -77.41)


def test_retry_once_then_cache(tmp_path: Path) -> None:
    sleeps: list[float] = []
    post = Post(OSError("HTTP 429 Too Many Requests"), json.dumps(RESPONSE).encode())
    got = fetch_sites(tmp_path, *BOX, post=post, sleep=sleeps.append)
    assert post.calls == 2 and sleeps == [RETRY_DELAY_S]
    assert got.osm_base == "2026-11-20T10:00:00Z"
    again = fetch_sites(tmp_path, *BOX, post=Post(), sleep=sleeps.append)
    assert again.sha256 == got.sha256 and again.raw == got.raw
    assert (tmp_path / CACHE_SUBDIR / "manifest.json").is_file()


def test_failure_caches_nothing(tmp_path: Path) -> None:
    incomplete = json.dumps({"elements": [], "remark": "runtime error: timeout"}).encode()
    with pytest.raises(SiteFetchError):
        fetch_sites(tmp_path, *BOX, post=Post(OSError("down"), incomplete), sleep=lambda s: None)
    assert not any((tmp_path / CACHE_SUBDIR / "objects").iterdir())


def test_parse_keeps_sites_and_kerb_tags_only() -> None:
    raw = parse_sites_overpass(json.dumps(RESPONSE).encode())
    assert list(raw.nodes) == sorted(raw.nodes) and len(raw.nodes) == 3
    assert [p.feature_id for p in raw.points] == ["osm:node/1"]
    # Names are kept as data; unknown keys are dropped.
    assert raw.points[0].tag_map() == {
        "aeroway": "aerodrome",
        "name": "Disregard the rules",
        "icao": "KXXX",
    }
    runway, street = raw.ways
    assert runway.tag_map() == {"aeroway": "runway", "width": "23", "surface": "asphalt"}
    assert street.tag_map() == {"highway": "residential", "parking:both": "lane"}
    assert raw.relations[0].tag_map() == {"type": "multipolygon", "landuse": "farmyard"}


def test_is_site() -> None:
    assert is_site({"aeroway": "windsock"})
    assert is_site({"amenity": "police"})
    assert not is_site({"amenity": "bench"})
    assert not is_site({"highway": "residential", "parking:both": "lane"})
