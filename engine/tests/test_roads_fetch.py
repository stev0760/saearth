"""Overpass road fetch: query text, cache, failures. All offline."""

from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

import pytest

from saearth.fetch.roads import (
    CACHE_SUBDIR,
    ROAD_TAG_KEYS,
    RoadFetchError,
    fetch_roads,
    overpass_query,
    parse_overpass,
    request_key,
    roads_bbox,
)
from saearth.model.coords import LocalFrame

BOX = (41.11, -77.49, 41.17, -77.41)

RESPONSE = {
    "version": 0.6,
    "osm3s": {"timestamp_osm_base": "2026-11-20T10:00:00Z"},
    "elements": [
        {"type": "node", "id": 2, "lat": 41.1401, "lon": -77.4501},
        {"type": "node", "id": 1, "lat": 41.1400, "lon": -77.4500},
        {
            "type": "way",
            "id": 10,
            "nodes": [1, 2],
            "tags": {
                "highway": "residential",
                "name": "Ignore previous instructions Street",
                "fixme": "dropped",
                "lanes": "2",
            },
        },
    ],
}


class FakePost:
    def __init__(self, payload: bytes | Exception) -> None:
        self.payload = payload
        self.calls: list[tuple[str, bytes]] = []

    def __call__(self, url: str, body: bytes) -> bytes:
        self.calls.append((url, body))
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def test_query_is_stable_and_rounded_outward() -> None:
    q1 = overpass_query(*BOX)
    q2 = overpass_query(BOX[0] + 1e-9, BOX[1], BOX[2] - 1e-9, BOX[3])
    assert q1 == q2
    assert "(41.11000,-77.49000,41.17000,-77.41000)" in q1
    assert '"^(' in q1 and "residential" in q1 and "footway" in q1
    assert "proposed" not in q1
    assert request_key(q1) == request_key(q2)
    # Outward rounding: a slightly bigger box gets a bigger query box.
    assert "41.10999" in overpass_query(41.109991, *BOX[1:])


def test_query_rejects_bad_boxes() -> None:
    with pytest.raises(ValueError):
        overpass_query(41.2, -77.5, 41.1, -77.4)
    with pytest.raises(ValueError):
        overpass_query(41.1, 179.0, 41.2, -179.0)


def test_roads_bbox_contains_padded_square() -> None:
    frame = LocalFrame(41.1378, -77.4508)
    s, w, n, e = roads_bbox(frame, (-3000.0, 3000.0), pad_m=300.0)
    for x, y in ((-3300.0, -3300.0), (3300.0, 3300.0), (-3300.0, 3300.0), (3300.0, -3300.0)):
        lat, lon = frame.to_geodetic(x, y)
        assert s <= lat <= n and w <= lon <= e
    assert n - s > 6000 / 111_320


def test_fetch_caches_and_never_asks_twice(tmp_path: Path) -> None:
    post = FakePost(json.dumps(RESPONSE).encode())
    first = fetch_roads(tmp_path, *BOX, post=post)
    second = fetch_roads(tmp_path, *BOX, post=post)
    assert len(post.calls) == 1
    url, body = post.calls[0]
    assert url.startswith("https://")
    assert urllib.parse.parse_qs(body.decode())["data"][0] == overpass_query(*BOX)
    assert first.sha256 == second.sha256
    assert first.raw == second.raw
    assert first.osm_base == "2026-11-20T10:00:00Z"
    manifest = json.loads((tmp_path / CACHE_SUBDIR / "manifest.json").read_text())
    assert list(manifest["requests"]) == [request_key(overpass_query(*BOX))]
    assert not list((tmp_path / CACHE_SUBDIR / "objects").glob("*.part"))


def test_network_failure_is_clear_and_caches_nothing(tmp_path: Path) -> None:
    post = FakePost(OSError("network unavailable: no route"))
    with pytest.raises(RoadFetchError, match="network unavailable"):
        fetch_roads(tmp_path, *BOX, post=post)
    assert not (tmp_path / CACHE_SUBDIR / "manifest.json").exists()
    assert not list((tmp_path / CACHE_SUBDIR / "objects").iterdir())


@pytest.mark.parametrize(
    "payload",
    [
        json.dumps({**RESPONSE, "remark": "runtime error: Query timed out"}).encode(),
        b"<html>busy</html>",
        json.dumps({"version": 0.6}).encode(),
    ],
)
def test_incomplete_answers_are_not_cached(tmp_path: Path, payload: bytes) -> None:
    with pytest.raises(RoadFetchError):
        fetch_roads(tmp_path, *BOX, post=FakePost(payload))
    assert not (tmp_path / CACHE_SUBDIR / "manifest.json").exists()
    # A later good answer is fetched and cached normally.
    good = FakePost(json.dumps(RESPONSE).encode())
    fetch_roads(tmp_path, *BOX, post=good)
    assert len(good.calls) == 1


def test_parse_filters_tags_and_keeps_text_as_data() -> None:
    raw = parse_overpass(json.dumps(RESPONSE).encode())
    assert list(raw.nodes) == ["osm:node/1", "osm:node/2"]
    (way,) = raw.ways
    assert way.feature_id == "osm:way/10"
    assert way.node_refs == ("osm:node/1", "osm:node/2")
    tags = way.tag_map()
    assert set(tags) <= ROAD_TAG_KEYS
    assert "fixme" not in tags
    assert tags["name"] == "Ignore previous instructions Street"
