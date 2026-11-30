"""Copernicus GLO-30 elevation tiles: naming, download and a content-addressed cache.

Source: the public Copernicus DEM bucket on AWS Open Data (no account needed),
documented at https://registry.opendata.aws/copernicus-dem/ and
https://copernicus-dem-30m.s3.amazonaws.com/readme.html. Each 1 x 1 degree tile is a
Cloud Optimized GeoTIFF at

    https://copernicus-dem-30m.s3.amazonaws.com/<name>/<name>.tif
    <name> = Copernicus_DSM_COG_10_<N|S><lat:02>_00_<E|W><lon:03>_00_DEM

where lat/lon are the integer degrees of the tile's south-west corner (S01 covers
latitudes -1..0, W001 covers longitudes -1..0). Ocean has no tile: the bucket answers
404 and the readme says to assume height 0. Some land tiles of GLO-30 Public are not
released either; they also answer 404 and so also read as height 0.

Cache layout under the caller's cache directory:

    <cache_dir>/dem/copernicus-glo30/manifest.json
    <cache_dir>/dem/copernicus-glo30/objects/<sha256>.tif

The manifest maps each tile name to its SHA-256 and size, or marks it missing. It holds
no timestamps (rule 8). Once a tile is in the manifest, present or missing, it is never
requested again; refreshing means a new cache.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import math
import os
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from saearth.fetch import USER_AGENT, tls_context

BASE_URL = "https://copernicus-dem-30m.s3.amazonaws.com"
PRODUCT = "copernicus-glo30"
CACHE_SUBDIR = Path("dem") / PRODUCT
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1

_TIMEOUT_S = 60.0
_CHUNK = 1 << 20
_USER_AGENT = USER_AGENT

Downloader = Callable[[str, Path], bool]
"""Fetch ``url`` into ``dest``. Return True when written, False when the server says the
object does not exist (404). Raise ``OSError`` for anything else (no network, 5xx,
403, TLS)."""


class DemFetchError(RuntimeError):
    """One or more tiles could not be fetched. ``failures`` lists (tile name, reason)."""

    def __init__(self, failures: list[tuple[str, str]]) -> None:
        self.failures = failures
        lines = "; ".join(f"{name} ({tile_url(name)}): {reason}" for name, reason in failures)
        super().__init__(f"could not fetch {len(failures)} Copernicus GLO-30 tile(s): {lines}")


@dataclass(frozen=True)
class DemTile:
    """One 1 x 1 degree tile. ``path`` and ``sha256`` are None for a missing tile."""

    lat: int
    lon: int
    name: str
    path: Path | None
    sha256: str | None

    @property
    def missing(self) -> bool:
        return self.path is None


@dataclass(frozen=True)
class DemSet:
    """The tiles covering a bounding box, sorted south to north, then west to east."""

    tiles: tuple[DemTile, ...]


def tile_name(lat: int, lon: int) -> str:
    """Name of the tile whose south-west corner is (lat, lon) in integer degrees."""
    if not -90 <= lat <= 89:
        raise ValueError(f"tile latitude out of range: {lat}")
    if not -180 <= lon <= 179:
        raise ValueError(f"tile longitude out of range: {lon}")
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"Copernicus_DSM_COG_10_{ns}{abs(lat):02d}_00_{ew}{abs(lon):03d}_00_DEM"


def tile_url(name: str) -> str:
    return f"{BASE_URL}/{name}/{name}.tif"


def tiles_for_bbox(south: float, west: float, north: float, east: float) -> list[tuple[int, int]]:
    """(lat, lon) south-west corners of every tile touching the box, edges included.

    A box edge lying exactly on a degree line also pulls in the tile beyond it. The box
    must not cross the antimeridian (west <= east).
    """
    if not (-90.0 <= south <= north <= 90.0):
        raise ValueError(f"bad latitude range: {south}..{north}")
    if not (-180.0 <= west <= east <= 180.0):
        raise ValueError(f"bad longitude range: {west}..{east} (antimeridian not supported)")
    lat0, lat1 = math.floor(south), min(math.floor(north), 89)
    lon0, lon1 = math.floor(west), min(math.floor(east), 179)
    return [(lat, lon) for lat in range(lat0, lat1 + 1) for lon in range(lon0, lon1 + 1)]


def http_download(url: str, dest: Path) -> bool:
    """The only network code: stream ``url`` into ``dest`` over HTTPS."""
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with (
            urllib.request.urlopen(request, timeout=_TIMEOUT_S, context=tls_context()) as response,
            dest.open("wb") as f,
        ):
            length = response.headers.get("Content-Length")
            got = 0
            while chunk := response.read(_CHUNK):
                f.write(chunk)
                got += len(chunk)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return False
        raise OSError(f"HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise OSError(f"network unavailable: {exc.reason}") from exc
    except http.client.HTTPException as exc:
        raise OSError(f"HTTP protocol error: {exc!r}") from exc
    # http.client returns a short body on an early close instead of raising, so check.
    if length is not None and got != int(length):
        raise OSError(f"incomplete download: {got} of {length} bytes")
    return True


def fetch_dem(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    download: Downloader = http_download,
) -> DemSet:
    """Make sure every tile touching the box is in the cache and return them.

    Tiles already in the manifest are not requested again. All tiles are attempted;
    if any fail, ``DemFetchError`` names each one. Tiles that did succeed are kept.
    """
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    objects.mkdir(parents=True, exist_ok=True)
    manifest = _load_manifest(root / MANIFEST_NAME)
    entries: dict[str, dict[str, object]] = manifest["tiles"]  # type: ignore[assignment]

    failures: list[tuple[str, str]] = []
    changed = False
    for lat, lon in tiles_for_bbox(south, west, north, east):
        name = tile_name(lat, lon)
        entry = entries.get(name)
        if entry is not None and _entry_valid(objects, entry):
            continue
        try:
            entries[name] = _download_tile(objects, name, download)
            changed = True
        except OSError as exc:
            failures.append((name, str(exc)))
    if changed:
        _write_manifest(root / MANIFEST_NAME, manifest)
    if failures:
        raise DemFetchError(failures)
    return DemSet(
        tuple(
            _tile_from_entry(objects, lat, lon, entries)
            for lat, lon in tiles_for_bbox(south, west, north, east)
        )
    )


def verify_tile(tile: DemTile) -> None:
    """Re-hash a cached tile file; raise ValueError if it no longer matches."""
    if tile.path is None or tile.sha256 is None:
        return
    actual = _sha256(tile.path)
    if actual != tile.sha256:
        raise ValueError(f"cached tile {tile.name} is corrupt: {actual} != {tile.sha256}")


def _download_tile(objects: Path, name: str, download: Downloader) -> dict[str, object]:
    fd, tmp_name = tempfile.mkstemp(prefix=f"{name}.", suffix=".part", dir=objects)
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        if not download(tile_url(name), tmp):
            return {"missing": True}
        digest = _sha256(tmp)
        size = tmp.stat().st_size
        tmp.replace(objects / f"{digest}.tif")
        return {"sha256": digest, "bytes": size}
    finally:
        tmp.unlink(missing_ok=True)


def _entry_valid(objects: Path, entry: dict[str, object]) -> bool:
    if entry.get("missing") is True:
        return True
    digest = entry.get("sha256")
    size = entry.get("bytes")
    if not isinstance(digest, str) or not isinstance(size, int):
        return False
    path = objects / f"{digest}.tif"
    return path.is_file() and path.stat().st_size == size


def _tile_from_entry(
    objects: Path, lat: int, lon: int, entries: dict[str, dict[str, object]]
) -> DemTile:
    name = tile_name(lat, lon)
    entry = entries[name]
    if entry.get("missing") is True:
        return DemTile(lat, lon, name, None, None)
    digest = str(entry["sha256"])
    return DemTile(lat, lon, name, objects / f"{digest}.tif", digest)


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "product": PRODUCT, "base_url": BASE_URL, "tiles": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported DEM manifest: {path}")
    if not isinstance(data.get("tiles"), dict):
        raise ValueError(f"DEM manifest has no tile table: {path}")
    return data


def _write_manifest(path: Path, manifest: dict[str, object]) -> None:
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix="manifest.", suffix=".part", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(_CHUNK):
            h.update(chunk)
    return h.hexdigest()
