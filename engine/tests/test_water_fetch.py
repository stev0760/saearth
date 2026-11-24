"""Overpass water fetch: query, cache, retry, failures. All offline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from saearth.fetch.water import (
    CACHE_SUBDIR,
    RETRY_DELAY_S,
    WaterFetchError,
    fetch_water,
    overpass_water_query,
    parse_water_overpass,
)

BOX = (41.11, -77.49, 41.17, -77.41)
RESPONSE = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {"type": "node", "id": 1, "lat": 41.14, "lon": -77.45},
        {"type": "node", "id": 2, "lat": 41.141, "lon": -77.45},
        {"type": "node", "id": 3, "lat": 41.141, "lon": -77.449},
        {"type": "way", "id": 10, "nodes": [1, 2, 3, 1]},
        {
            "type": "relation",
            "id": 20,
            "members": [{"type": "way", "ref": 10, "role": "outer"}],
            "tags": {"type": "multipolygon", "natural": "water", "water": "river", "note": "x"},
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


def test_query_lists_the_water_features() -> None:
    q = overpass_water_query(*BOX)
    for part in (
        '"natural"="water"',
        '"waterway"="riverbank"',
        "reservoir|basin",
        "river|stream|canal",
    ):
        assert part in q
    assert "relation" in q and "(._;>;);" in q
    assert q == overpass_water_query(BOX[0] + 1e-9, BOX[1], BOX[2], BOX[3])


def test_retry_once_then_cache(tmp_path: Path) -> None:
    sleeps: list[float] = []
    post = Post(OSError("HTTP 504 Gateway Timeout"), json.dumps(RESPONSE).encode())
    got = fetch_water(tmp_path, *BOX, post=post, sleep=sleeps.append)
    assert post.calls == 2 and sleeps == [RETRY_DELAY_S]
    again = fetch_water(tmp_path, *BOX, post=Post(), sleep=sleeps.append)
    assert again.raw == got.raw and got.osm_base == "2026-11-20T10:00:00Z"


def test_two_failures_raise_and_cache_nothing(tmp_path: Path) -> None:
    remark = json.dumps({**RESPONSE, "remark": "runtime error: Query timed out"}).encode()
    post = Post(OSError("network unavailable: no route"), remark)
    with pytest.raises(WaterFetchError, match="2 attempt"):
        fetch_water(tmp_path, *BOX, post=post, sleep=lambda s: None)
    assert not (tmp_path / CACHE_SUBDIR / "manifest.json").exists()
    assert not list((tmp_path / CACHE_SUBDIR / "objects").iterdir())


def test_parse_keeps_relations_members_and_filters_tags() -> None:
    raw = parse_water_overpass(json.dumps(RESPONSE).encode())
    assert [w.feature_id for w in raw.ways] == ["osm:way/10"]
    (rel,) = raw.relations
    assert rel.feature_id == "osm:relation/20"
    assert [(m.kind, m.ref, m.role) for m in rel.members] == [("way", "osm:way/10", "outer")]
    assert "note" not in rel.tag_map() and rel.tag_map()["water"] == "river"
