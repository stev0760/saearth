"""Flood banks fetch: query, cache, retry, offline, parse. All offline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from saearth.fetch.banks import (
    CACHE_SUBDIR,
    BankFetchError,
    fetch_banks,
    overpass_banks_query,
)

BOX = (41.11, -77.49, 41.17, -77.41)
RESPONSE = {
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {"type": "node", "id": 1, "lat": 41.14, "lon": -77.45},
        {"type": "node", "id": 2, "lat": 41.141, "lon": -77.45},
        {"type": "node", "id": 3, "lat": 41.141, "lon": -77.449},
        {
            "type": "way",
            "id": 10,
            "nodes": [1, 2],
            "tags": {"man_made": "dyke", "height": "4", "operator": "x"},
        },
        {"type": "way", "id": 11, "nodes": [2, 3], "tags": {"man_made": "embankment"}},
        {"type": "way", "id": 12, "nodes": [1, 3], "tags": {"man_made": "pier"}},
        {"type": "way", "id": 13, "nodes": [1, 3], "tags": {"highway": "path"}},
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


def test_query_asks_for_dykes_and_embankments_only() -> None:
    q = overpass_banks_query(*BOX)
    assert '"man_made"~"^(dyke|embankment)$"' in q
    assert "relation" not in q and "(._;>;);" in q
    assert q == overpass_banks_query(BOX[0] + 1e-9, BOX[1], BOX[2], BOX[3])


def test_fetch_caches_and_parses(tmp_path: Path) -> None:
    post = Post(json.dumps(RESPONSE).encode())
    first = fetch_banks(tmp_path, *BOX, post=post)
    second = fetch_banks(tmp_path, *BOX, post=post)
    assert post.calls == 1
    assert first.sha256 == second.sha256 and first.osm_base == "2026-11-20T10:00:00Z"
    assert (tmp_path / CACHE_SUBDIR / "manifest.json").is_file()
    assert [w.feature_id for w in first.raw.ways] == ["osm:way/10", "osm:way/11"]
    assert dict(first.raw.ways[0].tags) == {"height": "4", "man_made": "dyke"}
    assert len(first.raw.nodes) == 3


def test_retry_then_fail_and_offline(tmp_path: Path) -> None:
    waits: list[float] = []
    post = Post(OSError("busy"), json.dumps(RESPONSE).encode())
    fetch_banks(tmp_path, *BOX, post=post, sleep=waits.append)
    assert post.calls == 2 and waits == [60.0]
    with pytest.raises(BankFetchError):
        fetch_banks(
            tmp_path / "other", *BOX, post=Post(OSError("a"), OSError("b")), sleep=waits.append
        )
    with pytest.raises(BankFetchError):
        fetch_banks(tmp_path / "third", *BOX, offline=True)
    assert fetch_banks(tmp_path, *BOX, offline=True).raw.ways  # cached: fine offline
