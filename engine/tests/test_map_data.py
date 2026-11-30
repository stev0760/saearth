"""The new map's data plan and fetch: sources with licences, per-source outcomes, plain
failure reasons and retries. A fake network stands in for every service."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.fetch import mapdata

EMPTY_OVERPASS = json.dumps(
    {"elements": [], "osm3s": {"timestamp_osm_base": "2026-11-20T00:00:00Z"}}
).encode()


class FakeNet:
    def __init__(self, post_error: str | None = None) -> None:
        self.post_error = post_error
        self.posts = 0
        self.gets = 0

    def post(self, url: str, body: bytes) -> bytes:
        self.posts += 1
        if self.post_error:
            raise OSError(self.post_error)
        return EMPTY_OVERPASS

    def get(self, url: str, byte_range: tuple[int, int] | None = None) -> bytes:
        self.gets += 1
        raise OSError("HTTP 504 Gateway Timeout")

    def download(self, url: str, dest: Path) -> bool:
        return False  # no tile there (open sea), a valid answer

    def network(self) -> mapdata.Network:
        return mapdata.Network(self.post, self.get, self.download)


def run(cache: Path, net: FakeNet, only: list[str] | None = None) -> dict[str, mapdata.Outcome]:
    out = mapdata.fetch(
        cache,
        41.1376,
        -77.4469,
        6.0,
        "2026-11-18.0",
        only=only,
        progress=lambda f, m: None,
        net=net.network(),
        sleep=lambda seconds: None,
    )
    return {o.id: o for o in out}


def test_every_source_has_licence_and_attribution() -> None:
    assert len(set(mapdata.SOURCE_IDS)) == len(mapdata.SOURCES)
    for source in mapdata.SOURCES:
        assert source.provider and source.licence and source.attribution and source.url


def test_fetch_reports_each_source(tmp_path: Path) -> None:
    net = FakeNet()
    first = run(tmp_path, net)
    assert set(first) == set(mapdata.SOURCE_IDS)
    fetched = ("roads", "water", "building_tags", "land_use", "pois", "railways", "banks")
    for sid in (*fetched, "districts"):
        assert first[sid].state == "fetched", first[sid]
    assert first["elevation"].state == "fetched"
    for sid in ("buildings", "places"):
        assert first[sid].state == "failed"
        assert first[sid].retryable
        assert "busy" in first[sid].message
    # Overpass requests went out one per source; the second run asks only for the rest.
    posts = net.posts
    second = run(tmp_path, net)
    assert second["roads"].state == "cached"
    assert net.posts == posts
    assert second["buildings"].state == "failed"


def test_describe_marks_what_is_cached(tmp_path: Path) -> None:
    run(tmp_path, FakeNet(), only=["roads"])
    listed = {
        s["id"]: s for s in mapdata.describe(tmp_path, 41.1376, -77.4469, 6.0, "2026-11-18.0")
    }
    assert listed["roads"]["cached"] is True
    assert listed["water"]["cached"] is False
    assert listed["roads"]["attribution"].startswith("Map data © OpenStreetMap")


@pytest.mark.parametrize(
    ("error", "words", "retryable"),
    [
        ("HTTP 429 Too Many Requests (rate limited: wait and try again)", "busy", True),
        ("HTTP 504 Gateway Timeout (server busy or query timed out)", "busy", True),
        ("network unavailable: [Errno 11001] getaddrinfo failed", "no connection", True),
        (
            "network unavailable: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
            "certificate has expired (_ssl.c:1010)",
            "secure connection",
            True,
        ),
        ("Overpass reported an incomplete result: 'runtime error'", "cut short", True),
    ],
)
def test_failures_in_plain_words(tmp_path: Path, error: str, words: str, retryable: bool) -> None:
    result = run(tmp_path, FakeNet(error), only=["roads"])["roads"]
    assert result.state == "failed"
    assert words in result.message
    assert result.retryable is retryable
    assert result.why and result.fix
    assert error.split(" (")[0] in result.detail


def test_engine_functions(ctx: EngineContext, monkeypatch: pytest.MonkeyPatch) -> None:
    created = REGISTRY.call(ctx, "create_map", {"name": "Київ", "lat": 50.45, "lon": 30.52})
    described = REGISTRY.call(ctx, "describe_data_sources", {"lat": 50.45, "lon": 30.52})
    assert described["all_cached"] is False
    assert described["download_mb"] > 0
    net = FakeNet()
    real = mapdata.fetch

    def fake(*args: Any, **kwargs: Any) -> list[mapdata.Outcome]:
        return real(*args, **{**kwargs, "net": net.network()})

    monkeypatch.setattr(mapdata, "fetch", fake)
    result = REGISTRY.call(ctx, "fetch_map_data", {"map_id": created["map_id"]})
    assert result["complete"] is False
    assert result["missing_required"] == ["buildings"]
    assert result["usable"] is False
    retry = REGISTRY.call(ctx, "fetch_map_data", {"map_id": created["map_id"], "only": ["roads"]})
    assert [r["state"] for r in retry["results"]] == ["cached"]
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "fetch_map_data", {"map_id": created["map_id"], "only": ["nope"]})
    with pytest.raises(EngineError):
        REGISTRY.call(ctx, "describe_data_sources", {"lat": 89.0, "lon": 0.0})
    assert REGISTRY.get("fetch_map_data").open_world


class Servers:
    """A fake Overpass: answers per server from a script of errors (None: an answer)."""

    def __init__(self, script: list[tuple[str, str | None]]) -> None:
        self.script = list(script)
        self.asked: list[str] = []

    def post(self, url: str, body: bytes) -> bytes:
        self.asked.append(url)
        expected, error = self.script.pop(0)
        assert url == expected
        if error:
            raise OSError(error)
        return EMPTY_OVERPASS


A, B = mapdata.OVERPASS_SERVERS
BUSY = "HTTP 504 Gateway Timeout (server busy or query timed out: try again later)"


def patient(servers: Servers, said: list[str], slept: list[float]) -> Any:
    return mapdata.patient_post(servers.post, said.append, sleep=slept.append)


def test_a_busy_server_is_followed_by_the_other_at_once() -> None:
    said: list[str] = []
    slept: list[float] = []
    servers = Servers([(A, BUSY), (B, None)])
    assert patient(servers, said, slept)(A, b"q") == EMPTY_OVERPASS
    assert servers.asked == [A, B] and slept == []
    assert any("busy" in s for s in said)


def test_both_busy_waits_then_asks_both_again() -> None:
    said: list[str] = []
    slept: list[float] = []
    servers = Servers([(A, BUSY), (B, BUSY), (A, BUSY), (B, None)])
    assert patient(servers, said, slept)(A, b"q") == EMPTY_OVERPASS
    assert sum(slept) == mapdata.BUSY_WAIT_S
    assert any("asking again in 30 s" in s for s in said)


def test_all_busy_is_reported_busy_with_every_server() -> None:
    servers = Servers([(A, BUSY), (B, BUSY), (A, BUSY), (B, BUSY)])
    with pytest.raises(OSError) as caught:
        patient(servers, [], [])(A, b"q")
    assert mapdata.is_busy(caught.value)
    assert "overpass-api.de" in str(caught.value) and "kumi" in str(caught.value)


def test_other_errors_and_other_addresses_pass_straight_through() -> None:
    servers = Servers([(A, "network unavailable: refused")])
    with pytest.raises(OSError, match="network unavailable"):
        patient(servers, [], [])(A, b"q")
    other = Servers([("https://example.invalid/x", None)])
    assert patient(other, [], [])("https://example.invalid/x", b"q") == EMPTY_OVERPASS


def test_stop_during_the_wait_stops_the_download(tmp_path: Path) -> None:
    class Cancelled(Exception):
        pass

    def progress(fraction: float, message: str) -> None:
        if "asking again" in message:
            raise Cancelled()

    with pytest.raises(Cancelled):
        mapdata.fetch(
            tmp_path,
            41.1376,
            -77.4469,
            6.0,
            "2026-11-18.0",
            only=["roads"],
            progress=progress,
            net=FakeNet(BUSY).network(),
            sleep=lambda seconds: None,
        )


def test_required_sources_are_the_ones_the_build_needs(ctx: EngineContext) -> None:
    from saearth.build.options import BuildOptions
    from saearth.build.runner import needed_sources

    described = REGISTRY.call(
        ctx, "describe_data_sources", {"lat": 41.14, "lon": -77.45, "ring_km": 20.0}
    )
    required = {s["id"] for s in described["sources"] if s["required"]}
    builder = {
        sid for sid, blocking in needed_sources(BuildOptions.from_recipe(20.0, {})) if blocking
    }
    assert required == builder
    assert {"elevation", "banks", "districts"} <= required
    assert "kit" not in required and "railways" not in required


def test_credits_carry_every_provider_and_the_worldcover_line(ctx: EngineContext) -> None:
    out = REGISTRY.call(ctx, "data_credits", {})["credits"]
    providers = {c["provider"] for c in out}
    assert {s.provider for s in mapdata.SOURCES} <= providers
    cover = next(c for c in out if "WorldCover" in c["provider"])
    assert (
        "Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover"
        in (cover["attribution"])
    )
    assert "CC BY 4.0" in cover["licence"] and "modified" in cover["licence"]
    assert "10.5281/zenodo.7254221" in cover["licence"]
    osm = [c for c in out if c["provider"] == mapdata.OVERPASS]
    assert len(osm) == 1 and "Roads" in osm[0]["used_for"]
