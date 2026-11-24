"""Copernicus GLO-30 tile naming and the DEM cache. All offline."""

from __future__ import annotations

import hashlib
import json
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from saearth.fetch import dem
from saearth.fetch.dem import (
    CACHE_SUBDIR,
    MANIFEST_NAME,
    DemFetchError,
    fetch_dem,
    http_download,
    tile_name,
    tile_url,
    tiles_for_bbox,
    verify_tile,
)


class FakeNet:
    """Stands in for the network: serves bytes per tile name, counts calls."""

    def __init__(self, missing: set[str] | None = None, broken: set[str] | None = None) -> None:
        self.calls: list[str] = []
        self.missing = missing or set()
        self.broken = broken or set()

    def __call__(self, url: str, dest: Path) -> bool:
        self.calls.append(url)
        name = url.rsplit("/", 1)[-1].removesuffix(".tif")
        if name in self.broken:
            raise OSError("network unavailable: test")
        if name in self.missing:
            return False
        dest.write_bytes(f"tile {name}".encode())
        return True


def test_tile_name_format() -> None:
    assert tile_name(41, -78) == "Copernicus_DSM_COG_10_N41_00_W078_00_DEM"
    assert tile_name(0, 0) == "Copernicus_DSM_COG_10_N00_00_E000_00_DEM"
    assert tile_name(-1, -1) == "Copernicus_DSM_COG_10_S01_00_W001_00_DEM"
    assert tile_name(-90, 179) == "Copernicus_DSM_COG_10_S90_00_E179_00_DEM"
    assert tile_name(5, -180) == "Copernicus_DSM_COG_10_N05_00_W180_00_DEM"


def test_tile_url() -> None:
    name = tile_name(41, -78)
    assert tile_url(name) == (
        "https://copernicus-dem-30m.s3.amazonaws.com/"
        "Copernicus_DSM_COG_10_N41_00_W078_00_DEM/Copernicus_DSM_COG_10_N41_00_W078_00_DEM.tif"
    )


def test_tile_name_range() -> None:
    with pytest.raises(ValueError):
        tile_name(90, 0)
    with pytest.raises(ValueError):
        tile_name(0, 180)


def test_bbox_inside_one_tile() -> None:
    assert tiles_for_bbox(41.1, -77.6, 41.2, -77.3) == [(41, -78)]


def test_bbox_crossing_degree_lines() -> None:
    assert tiles_for_bbox(41.9, -78.1, 42.1, -77.9) == [(41, -79), (41, -78), (42, -79), (42, -78)]


def test_bbox_crossing_equator_and_prime_meridian() -> None:
    tiles = tiles_for_bbox(-0.5, -0.5, 0.5, 0.5)
    assert tiles == [(-1, -1), (-1, 0), (0, -1), (0, 0)]
    names = [tile_name(*t) for t in tiles]
    assert names[0] == "Copernicus_DSM_COG_10_S01_00_W001_00_DEM"
    assert names[3] == "Copernicus_DSM_COG_10_N00_00_E000_00_DEM"


def test_bbox_edge_on_degree_line_includes_next_tile() -> None:
    assert tiles_for_bbox(41.5, -77.5, 42.0, -77.2) == [(41, -78), (42, -78)]


def test_bbox_bad_input() -> None:
    with pytest.raises(ValueError):
        tiles_for_bbox(42.0, 0.0, 41.0, 1.0)
    with pytest.raises(ValueError):
        tiles_for_bbox(0.0, 179.5, 1.0, -179.5)


def test_second_fetch_does_not_touch_network(tmp_path: Path) -> None:
    net = FakeNet()
    first = fetch_dem(tmp_path, 41.9, -78.1, 42.1, -77.9, download=net)
    assert len(net.calls) == 4
    again = FakeNet()
    second = fetch_dem(tmp_path, 41.9, -78.1, 42.1, -77.9, download=again)
    assert again.calls == []
    assert first == second


def test_cache_is_content_addressed(tmp_path: Path) -> None:
    result = fetch_dem(tmp_path, 41.1, -77.6, 41.2, -77.3, download=FakeNet())
    (tile,) = result.tiles
    body = f"tile {tile.name}".encode()
    digest = hashlib.sha256(body).hexdigest()
    assert tile.sha256 == digest
    assert tile.path == tmp_path / CACHE_SUBDIR / "objects" / f"{digest}.tif"
    assert tile.path.read_bytes() == body
    manifest = json.loads((tmp_path / CACHE_SUBDIR / MANIFEST_NAME).read_text("utf-8"))
    assert manifest["tiles"][tile.name] == {"bytes": len(body), "sha256": digest}
    verify_tile(tile)
    # No temp files left behind.
    assert sorted(p.name for p in tile.path.parent.iterdir()) == [f"{digest}.tif"]


def test_manifest_has_no_wall_clock_and_is_reproducible(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    fetch_dem(a, -0.5, -0.5, 0.5, 0.5, download=FakeNet())
    fetch_dem(b, -0.5, -0.5, 0.5, 0.5, download=FakeNet())
    text_a = (a / CACHE_SUBDIR / MANIFEST_NAME).read_bytes()
    assert text_a == (b / CACHE_SUBDIR / MANIFEST_NAME).read_bytes()
    assert set(json.loads(text_a)) == {"base_url", "product", "tiles", "version"}


def test_missing_tile_is_ocean_and_cached(tmp_path: Path) -> None:
    ocean = tile_name(30, -40)
    net = FakeNet(missing={ocean})
    result = fetch_dem(tmp_path, 30.2, -39.8, 30.4, -39.6, download=net)
    (tile,) = result.tiles
    assert tile.missing and tile.path is None and tile.sha256 is None
    again = FakeNet()
    fetch_dem(tmp_path, 30.2, -39.8, 30.4, -39.6, download=again)
    assert again.calls == []


def test_network_failure_names_every_failed_tile(tmp_path: Path) -> None:
    bad = {tile_name(41, -79), tile_name(42, -78)}
    with pytest.raises(DemFetchError) as info:
        fetch_dem(tmp_path, 41.9, -78.1, 42.1, -77.9, download=FakeNet(broken=bad))
    assert sorted(name for name, _ in info.value.failures) == sorted(bad)
    message = str(info.value)
    for name in bad:
        assert name in message
        assert tile_url(name) in message
    # The good tiles were kept; a retry only asks for the failed ones.
    retry = FakeNet()
    fetch_dem(tmp_path, 41.9, -78.1, 42.1, -77.9, download=retry)
    assert sorted(retry.calls) == sorted(tile_url(n) for n in bad)
    objects = tmp_path / CACHE_SUBDIR / "objects"
    assert not [p for p in objects.iterdir() if p.suffix == ".part"]


def test_deleted_object_is_fetched_again(tmp_path: Path) -> None:
    (tile,) = fetch_dem(tmp_path, 41.1, -77.6, 41.2, -77.3, download=FakeNet()).tiles
    assert tile.path is not None
    tile.path.unlink()
    net = FakeNet()
    fetch_dem(tmp_path, 41.1, -77.6, 41.2, -77.3, download=net)
    assert len(net.calls) == 1


def test_verify_tile_detects_corruption(tmp_path: Path) -> None:
    (tile,) = fetch_dem(tmp_path, 41.1, -77.6, 41.2, -77.3, download=FakeNet()).tiles
    assert tile.path is not None
    tile.path.write_bytes(b"x" * tile.path.stat().st_size)
    with pytest.raises(ValueError, match="corrupt"):
        verify_tile(tile)


def _raise(exc: Exception) -> Any:
    def opener(*args: object, **kwargs: object) -> Any:
        raise exc

    return opener


def test_http_download_404_is_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    err = urllib.error.HTTPError("https://x/y.tif", 404, "Not Found", Message(), None)
    monkeypatch.setattr(urllib.request, "urlopen", _raise(err))
    assert http_download("https://x/y.tif", tmp_path / "t") is False


def test_http_download_403_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    err = urllib.error.HTTPError("https://x/y.tif", 403, "Forbidden", Message(), None)
    monkeypatch.setattr(urllib.request, "urlopen", _raise(err))
    with pytest.raises(OSError, match="403"):
        http_download("https://x/y.tif", tmp_path / "t")


def test_no_network_gives_clear_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(urllib.request, "urlopen", _raise(urllib.error.URLError("no route")))
    with pytest.raises(DemFetchError) as info:
        fetch_dem(tmp_path, 41.1, -77.6, 41.2, -77.3)
    message = str(info.value)
    assert "Copernicus_DSM_COG_10_N41_00_W078_00_DEM" in message
    assert "network unavailable" in message
    assert dem.BASE_URL in message


class ShortResponse:
    """A response whose headers promise more bytes than the body delivers."""

    def __init__(self, promised: int, body: bytes) -> None:
        self.headers = {"Content-Length": str(promised)}
        self._body = body

    def read(self, amt: int = -1) -> bytes:
        out, self._body = self._body, b""
        return out

    def __enter__(self) -> ShortResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_truncated_download_is_not_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def opener(*args: object, **kwargs: object) -> ShortResponse:
        return ShortResponse(100, b"x" * 50)

    monkeypatch.setattr(urllib.request, "urlopen", opener)
    with pytest.raises(DemFetchError) as info:
        fetch_dem(tmp_path, 41.1, -77.6, 41.2, -77.3)
    assert "Copernicus_DSM_COG_10_N41_00_W078_00_DEM" in str(info.value)
    assert "incomplete download: 50 of 100 bytes" in str(info.value)
    root = tmp_path / CACHE_SUBDIR
    assert list((root / "objects").iterdir()) == []
    assert not (root / MANIFEST_NAME).exists()
