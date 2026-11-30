"""Place search: recorded answers made by hand (no live calls), non-Latin names, the
cache, the rate limit, coordinates, and the engine function's plain errors."""

from __future__ import annotations

import json
import os
import urllib.parse
from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.config import Config
from saearth.fetch import geocode
from saearth.settings import update


def answer(*places: dict[str, Any]) -> bytes:
    return json.dumps(list(places), ensure_ascii=False).encode("utf-8")


TOKYO = {
    "place_id": 1,
    "osm_type": "relation",
    "osm_id": 1543125,
    "lat": "35.6768601",
    "lon": "139.7638947",
    "category": "boundary",
    "type": "administrative",
    "name": "東京都",
    "display_name": "東京都, 日本",
    "boundingbox": ["20.2145811", "35.8984245", "135.8536855", "154.205541"],
    "namedetails": {"name": "東京都", "name:en": "Tokyo"},
}
KYIV = {
    "osm_type": "relation",
    "osm_id": 421866,
    "lat": "50.4500336",
    "lon": "30.5241361",
    "category": "boundary",
    "type": "administrative",
    "name": "Київ",
    "display_name": "Київ, Україна",
    "boundingbox": ["50.213273", "50.590798", "30.2394401", "30.8259457"],
    "namedetails": {"name": "Київ"},
}
CAIRO = {
    "osm_type": "node",
    "osm_id": 5,
    "lat": "30.0443879",
    "lon": "31.2357257",
    "category": "place",
    "type": "city",
    "name": "Cairo",
    "display_name": "Cairo, Egypt",
    "namedetails": {"name": "القاهرة", "name:en": "Cairo"},
}


class Recorder:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.urls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        return self.body


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture(autouse=True)
def fresh_rate_limit() -> None:
    geocode._last_request[0] = float("-inf")


def test_non_latin_names_survive(tmp_path: Path) -> None:
    get = Recorder(answer(TOKYO, KYIV, CAIRO))
    places, cached = geocode.search(tmp_path, "東京", "ja", get=get)
    assert cached is False
    assert [p.name for p in places] == ["東京都", "Київ", "Cairo"]
    assert places[2].local_name == "القاهرة"
    assert places[0].bbox == (20.2145811, 135.8536855, 35.8984245, 154.205541)
    assert places[0].osm == "relation/1543125"
    assert places[1].kind == "boundary/administrative"
    query = urllib.parse.parse_qs(urllib.parse.urlsplit(get.urls[0]).query)
    assert query["q"] == ["東京"]
    assert query["accept-language"] == ["ja"]
    assert query["format"] == ["jsonv2"]


def test_second_search_comes_from_the_cache(tmp_path: Path) -> None:
    get = Recorder(answer(KYIV))
    geocode.search(tmp_path, "  Київ ", get=get)
    places, cached = geocode.search(tmp_path, "Київ", get=get)
    assert cached is True
    assert len(get.urls) == 1
    assert places[0].name == "Київ"
    # Offline, the cache still answers.
    again, _ = geocode.search(tmp_path, "Київ", get=get, online=False)
    assert again == places


def test_one_request_per_second(tmp_path: Path) -> None:
    clock = Clock()
    get = Recorder(answer(KYIV))
    geocode.search(tmp_path, "a", get=get, clock=clock, sleep=clock.sleep)
    geocode.search(tmp_path, "b", get=get, clock=clock, sleep=clock.sleep)
    clock.now += 5
    geocode.search(tmp_path, "c", get=get, clock=clock, sleep=clock.sleep)
    assert clock.slept == [1.0]
    assert len(get.urls) == 3


def test_coordinates_need_no_network(tmp_path: Path) -> None:
    def no_network(url: str) -> bytes:
        raise AssertionError(url)

    places, _ = geocode.search(tmp_path, "51.8985, -8.4756", get=no_network)
    assert (places[0].lat, places[0].lon) == (51.8985, -8.4756)
    assert geocode.parse_coordinates("41,137 -77,451") == (41.137, -77.451)
    assert geocode.parse_coordinates("Paris") is None
    assert geocode.parse_coordinates("95, 10") is None


def test_offline_without_cache_says_so(tmp_path: Path) -> None:
    with pytest.raises(geocode.GeocodeError) as raised:
        geocode.search(tmp_path, "Cork", get=Recorder(b"[]"), online=False)
    assert raised.value.offline


def test_busy_service(tmp_path: Path) -> None:
    def busy(url: str) -> bytes:
        raise OSError("HTTP 429 Too Many Requests")

    with pytest.raises(geocode.GeocodeError) as raised:
        geocode.search(tmp_path, "Cork", get=busy)
    assert raised.value.busy
    # A failure is not cached.
    assert not (tmp_path / geocode.CACHE_SUBDIR / geocode.MANIFEST_NAME).exists()


def test_certificate_failure_is_not_called_offline(tmp_path: Path) -> None:
    def refused(url: str) -> bytes:
        raise OSError(
            "network unavailable: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify "
            "failed: certificate has expired (_ssl.c:1010)"
        )

    with pytest.raises(geocode.GeocodeError) as raised:
        geocode.search(tmp_path, "Cork", get=refused)
    assert raised.value.certificate
    assert not raised.value.offline


def test_bad_answers(tmp_path: Path) -> None:
    with pytest.raises(geocode.GeocodeError):
        geocode.parse_answer(b"<html>")
    assert geocode.parse_answer(answer({"lat": "x", "lon": "1"}, {"lat": "1", "lon": "2"})) == [
        geocode.Place("", "", "", 1.0, 2.0, "", None, "")
    ]
    hostile = geocode.parse_answer(answer({"lat": "1", "lon": "2", "name": "a\u0000b‮c"}))
    assert hostile[0].name == "abc"


def test_engine_function_errors_are_plain(tmp_path: Path) -> None:
    settings = tmp_path / "s.json"
    ctx = EngineContext(Config(tmp_path / "lib", None, None, settings), "test")
    update(settings, place_search_online=False)
    with pytest.raises(EngineError) as raised:
        REGISTRY.call(ctx, "search_places", {"query": "Lock Haven"})
    assert "switched off" in raised.value.message
    assert raised.value.fix
    result = REGISTRY.call(ctx, "search_places", {"query": "41.1376, -77.4469"})
    assert result["places"][0]["kind"] == "coordinates"
    assert REGISTRY.get("search_places").open_world


@pytest.mark.skipif(
    not os.environ.get("SAEARTH_NETWORK_TESTS"), reason="SAEARTH_NETWORK_TESTS is not set"
)
def test_live_search(tmp_path: Path) -> None:
    places, _ = geocode.search(tmp_path, "Lock Haven, Pennsylvania")
    assert places and abs(places[0].lat - 41.14) < 0.2


def test_out_of_range_coordinates_are_refused_not_searched(
    ctx: EngineContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_search(*args: object, **kwargs: object) -> object:
        raise AssertionError("searched")

    monkeypatch.setattr(geocode, "search", no_search)
    with pytest.raises(EngineError, match="not on the Earth"):
        REGISTRY.call(ctx, "search_places", {"query": "-95, 500"})
