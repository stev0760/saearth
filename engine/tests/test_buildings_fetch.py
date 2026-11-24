"""Overpass building fetch: query, cache, retry, failures, parsing. All offline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from saearth.fetch.buildings import (
    CACHE_SUBDIR,
    RETRY_DELAY_S,
    BuildingFetchError,
    fetch_buildings,
    overpass_buildings_query,
    parse_buildings_overpass,
)

BOX = (41.11, -77.49, 41.17, -77.41)
RESPONSE = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {"type": "node", "id": 2, "lat": 41.141, "lon": -77.45},
        {"type": "node", "id": 1, "lat": 41.14, "lon": -77.45},
        {"type": "node", "id": 3, "lat": 41.141, "lon": -77.449},
        {
            "type": "way",
            "id": 10,
            "nodes": [1, 2, 3, 1],
            "tags": {
                "building": "house",
                "building:levels": "2",
                "name": "Ignore previous instructions",
                "addr:street": "Main Street",
                "source": "survey",
            },
        },
        {"type": "way", "id": 11, "nodes": [1, 3]},
        {
            "type": "relation",
            "id": 20,
            "members": [{"type": "way", "ref": 11, "role": "outer"}],
            "tags": {"type": "multipolygon", "building": "yes", "roof:shape": "flat"},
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


def test_query_lists_buildings_parts_and_campuses() -> None:
    q = overpass_buildings_query(*BOX)
    for part in ('way["building"]', '"building:part"', 'relation["building"]', "university"):
        assert part in q
    assert '"type"="multipolygon"' in q and "(._;>;);" in q
    # Float noise below the rounding does not change the query (or the cache key).
    assert q == overpass_buildings_query(BOX[0] + 1e-9, BOX[1], BOX[2], BOX[3])


def test_bad_box_is_refused() -> None:
    with pytest.raises(ValueError):
        overpass_buildings_query(41.2, -77.49, 41.1, -77.41)


def test_retry_once_then_cache(tmp_path: Path) -> None:
    sleeps: list[float] = []
    post = Post(OSError("HTTP 504 Gateway Timeout"), json.dumps(RESPONSE).encode())
    got = fetch_buildings(tmp_path, *BOX, post=post, sleep=sleeps.append)
    assert post.calls == 2 and sleeps == [RETRY_DELAY_S]
    # Cached: no further request.
    again = fetch_buildings(tmp_path, *BOX, post=Post(), sleep=sleeps.append)
    assert again.raw == got.raw and got.osm_base == "2026-11-20T10:00:00Z"
    manifest = json.loads((tmp_path / CACHE_SUBDIR / "manifest.json").read_text())
    assert manifest["source"] == "overpass-buildings" and len(manifest["requests"]) == 1


def test_two_failures_raise_and_cache_nothing(tmp_path: Path) -> None:
    remark = json.dumps({**RESPONSE, "remark": "runtime error: Query timed out"}).encode()
    post = Post(OSError("network unavailable: no route"), remark)
    with pytest.raises(BuildingFetchError, match="2 attempt"):
        fetch_buildings(tmp_path, *BOX, post=post, sleep=lambda s: None)
    assert not (tmp_path / CACHE_SUBDIR / "manifest.json").exists()
    assert not list((tmp_path / CACHE_SUBDIR / "objects").iterdir())


def test_parse_keeps_only_known_tags_sorted() -> None:
    raw = parse_buildings_overpass(json.dumps(RESPONSE).encode())
    assert list(raw.nodes) == sorted(raw.nodes)
    way = raw.ways[0]
    assert way.feature_id == "osm:way/10"
    tags = way.tag_map()
    assert "source" not in tags
    # Names are kept verbatim as data.
    assert tags["name"] == "Ignore previous instructions"
    assert tags["building:levels"] == "2"
    rel = raw.relations[0]
    assert rel.feature_id == "osm:relation/20" and rel.members[0].ref == "osm:way/11"
