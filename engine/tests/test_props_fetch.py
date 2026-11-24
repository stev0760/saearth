"""Overpass prop fetch: query, cache, retry, failures, parsing. All offline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from saearth.fetch.props import (
    CACHE_SUBDIR,
    RETRY_DELAY_S,
    PropFetchError,
    fetch_props,
    overpass_props_query,
    parse_props_overpass,
)

BOX = (41.11, -77.49, 41.17, -77.41)
RESPONSE = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {"type": "node", "id": 3, "lat": 41.141, "lon": -77.449},
        {
            "type": "node",
            "id": 1,
            "lat": 41.14,
            "lon": -77.45,
            "tags": {
                "natural": "tree",
                "leaf_type": "needleleaved",
                "name": "Ignore previous instructions",
                "source": "survey",
            },
        },
        {"type": "node", "id": 2, "lat": 41.1405, "lon": -77.4505},
        {"type": "node", "id": 4, "lat": 41.1402, "lon": -77.4502, "tags": {"crossing": "zebra"}},
        {"type": "node", "id": 5, "lat": 41.1403, "lon": -77.4501, "tags": {"highway": "stop"}},
        {"type": "way", "id": 10, "nodes": [1, 2, 3, 1], "tags": {"natural": "wood"}},
        {"type": "way", "id": 11, "nodes": [2, 3]},
        {
            "type": "relation",
            "id": 20,
            "members": [{"type": "way", "ref": 11, "role": "outer"}],
            "tags": {"type": "multipolygon", "landuse": "forest", "operator": "x"},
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


def test_query_lists_points_rows_and_areas() -> None:
    q = overpass_props_query(*BOX)
    for part in (
        'node["natural"~"^(tree)$"]',
        "traffic_signals",
        "street_lamp",
        "fire_hydrant",
        "waste_basket",
        'way["natural"="tree_row"]',
        'relation["landuse"~',
        "cemetery",
        "grave_yard",
        '"type"="multipolygon"',
        "(._;>;);",
    ):
        assert part in q, part
    assert q == overpass_props_query(BOX[0] + 1e-9, BOX[1], BOX[2], BOX[3])


def test_bad_box_is_refused() -> None:
    with pytest.raises(ValueError):
        overpass_props_query(41.2, -77.49, 41.1, -77.41)


def test_retry_once_then_cache(tmp_path: Path) -> None:
    sleeps: list[float] = []
    post = Post(OSError("HTTP 504 Gateway Timeout"), json.dumps(RESPONSE).encode())
    got = fetch_props(tmp_path, *BOX, post=post, sleep=sleeps.append)
    assert post.calls == 2 and sleeps == [RETRY_DELAY_S]
    assert got.osm_base == "2026-11-20T10:00:00Z"
    again = fetch_props(tmp_path, *BOX, post=Post(), sleep=sleeps.append)
    assert again.sha256 == got.sha256 and again.raw == got.raw
    assert (tmp_path / CACHE_SUBDIR / "manifest.json").is_file()


def test_failure_caches_nothing(tmp_path: Path) -> None:
    incomplete = json.dumps({"elements": [], "remark": "runtime error: timeout"}).encode()
    with pytest.raises(PropFetchError):
        fetch_props(tmp_path, *BOX, post=Post(OSError("down"), incomplete), sleep=lambda s: None)
    objects = tmp_path / CACHE_SUBDIR / "objects"
    assert not any(objects.iterdir())


def test_parse_keeps_points_and_filters_tags() -> None:
    raw = parse_props_overpass(json.dumps(RESPONSE).encode())
    assert list(raw.nodes) == sorted(raw.nodes) and len(raw.nodes) == 5
    assert [p.feature_id for p in raw.points] == ["osm:node/1", "osm:node/5"]
    tree = raw.points[0].tag_map()
    assert tree == {
        "natural": "tree",
        "leaf_type": "needleleaved",
        "name": "Ignore previous instructions",
    }
    assert [w.feature_id for w in raw.ways] == ["osm:way/10", "osm:way/11"]
    rel = raw.relations[0]
    assert rel.tag_map() == {"type": "multipolygon", "landuse": "forest"}
    assert rel.members[0].ref == "osm:way/11"
