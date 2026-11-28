"""ESA WorldCover 10 m land cover for a bounding box, read by range requests from the
public cloud-optimised tiles, with a cache.

WorldCover (https://esa-worldcover.org) classifies the land surface of the whole Earth at
10 m from Sentinel-1 and Sentinel-2 imagery of 2021 (version 200) into eleven classes:
10 tree cover, 20 shrubland, 30 grassland, 40 cropland, 50 built-up, 60 bare or sparse
vegetation, 70 snow and ice, 80 permanent water, 90 herbaceous wetland, 95 mangroves,
100 moss and lichen (0: no data). It is published under CC BY 4.0 as 3 x 3 degree
GeoTIFFs on AWS Open Data (``s3://esa-worldcover``), each 36,000 x 36,000 pixels of
1/12,000 degree in WGS84, tiled 1024 x 1024 and deflate-compressed (cloud-optimised).

A box is read without downloading a tile (about 100 to 500 MB each): one range request
for the file's header and first directory (the tile offsets), then one request per run
of adjacent tiles that meet the box, decoded here (a TIFF directory and zlib, no GDAL).
A 6 x 6 km core touches 1 to 4 tiles of 1024 pixels, a few hundred KB.

The discipline is that of the other fetch stages: the network is one replaceable
function (``RangeGetter``, the same as Overture's), the cache key is the SHA-256 of the
exact request text (product, version and box rounded outward to the pixel grid), the
result is stored as canonical JSON named by its own SHA-256, files are written
atomically, nothing comes from the local clock (rule 8), and a key already in the
manifest is never requested again. A box over open sea (no tile: HTTP 404 or 403) is a
valid, cached result of no data.

Cache layout under the caller's cache directory:

    <cache_dir>/worldcover/manifest.json
    <cache_dir>/worldcover/objects/<sha256>.json
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import struct
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.roads import _store, _write_json_atomic

__all__ = [
    "ATTRIBUTION",
    "CACHE_SUBDIR",
    "CLASS_NAMES",
    "LICENCE",
    "PIXELS_PER_DEGREE",
    "WorldCover",
    "WorldCoverFetch",
    "WorldCoverFetchError",
    "fetch_worldcover",
    "request_text",
    "tile_name",
    "tile_url",
    "tiles_for_bbox",
]

SOURCE = "esa-worldcover"
CACHE_SUBDIR = Path("worldcover")
MANIFEST_NAME = "manifest.json"
MANIFEST_VERSION = 1
FORMAT_VERSION = 1
PRODUCT = "ESA_WorldCover_10m_2021_v200"
BASE_URL = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map"
PIXELS_PER_DEGREE = 12000
TILE_DEGREES = 3
TILE_PIXELS = TILE_DEGREES * PIXELS_PER_DEGREE
HEADER_PROBE_BYTES = 1 << 16
LICENCE = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)"
ATTRIBUTION = (
    "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
    "processed by ESA WorldCover consortium"
)
CLASS_NAMES = {
    0: "no data",
    10: "tree cover",
    20: "shrubland",
    30: "grassland",
    40: "cropland",
    50: "built-up",
    60: "bare or sparse vegetation",
    70: "snow and ice",
    80: "permanent water bodies",
    90: "herbaceous wetland",
    95: "mangroves",
    100: "moss and lichen",
}

RangeGetter = Callable[[str, tuple[int, int] | None], bytes]
U8 = NDArray[np.uint8]


class WorldCoverFetchError(RuntimeError):
    """The WorldCover read failed; nothing was cached."""


@dataclass(frozen=True, eq=False)
class WorldCover:
    """Class codes on the WorldCover pixel grid. ``codes[0, 0]`` is the north-west
    pixel; pixel ``(r, c)`` covers longitudes ``(col0 + c) / 12000 .. + 1/12000`` and
    latitudes ``(row0 - r - 1) / 12000 .. (row0 - r) / 12000``."""

    codes: U8
    col0: int
    """Global column of the west edge: ``round(west longitude * 12000)``."""
    row0: int
    """Global row of the north edge: ``round(north latitude * 12000)``."""
    tiles: tuple[str, ...]
    """Tiles read, by name; tiles without data (sea) are listed as missing."""
    missing: tuple[str, ...]

    @property
    def west(self) -> float:
        return self.col0 / PIXELS_PER_DEGREE

    @property
    def north(self) -> float:
        return self.row0 / PIXELS_PER_DEGREE

    def sample(self, lat: NDArray[np.float64], lon: NDArray[np.float64]) -> U8:
        """The class code at each point (0 outside the box)."""
        c = np.floor(lon * PIXELS_PER_DEGREE).astype(np.int64) - self.col0
        r = self.row0 - 1 - np.floor(lat * PIXELS_PER_DEGREE).astype(np.int64)
        h, w = self.codes.shape
        ok = (r >= 0) & (r < h) & (c >= 0) & (c < w)
        out = np.zeros(lat.shape, dtype=np.uint8)
        out[ok] = self.codes[r[ok], c[ok]]
        return out


@dataclass(frozen=True)
class WorldCoverFetch:
    data: WorldCover
    path: Path
    sha256: str
    bytes_read: int
    requests: int


def tile_name(lat: float, lon: float) -> str:
    """The 3 x 3 degree tile holding a point, named by its south-west corner."""
    la = int(math.floor(lat / TILE_DEGREES) * TILE_DEGREES)
    lo = int(math.floor(lon / TILE_DEGREES) * TILE_DEGREES)
    return f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}"


def tile_url(name: str) -> str:
    return f"{BASE_URL}/{PRODUCT}_{name}_Map.tif"


def _tile_corner(name: str) -> tuple[int, int]:
    """(south latitude, west longitude) of a tile name."""
    la = int(name[1:3]) * (1 if name[0] == "N" else -1)
    lo = int(name[4:7]) * (1 if name[3] == "E" else -1)
    return la, lo


def _pixel_box(south: float, west: float, north: float, east: float) -> tuple[int, int, int, int]:
    """(row_south, col_west, row_north, col_east) global pixel edges, rounded outward."""
    p = PIXELS_PER_DEGREE
    return (
        math.floor(south * p),
        math.floor(west * p),
        math.ceil(north * p),
        math.ceil(east * p),
    )


def tiles_for_bbox(south: float, west: float, north: float, east: float) -> list[str]:
    rs, cw, rn, ce = _pixel_box(south, west, north, east)
    out: list[str] = []
    t = TILE_PIXELS
    for la in range((rs // t) * t, rn, t):
        for lo in range((cw // t) * t, ce, t):
            out.append(tile_name(la / PIXELS_PER_DEGREE + 1e-9, lo / PIXELS_PER_DEGREE + 1e-9))
    return sorted(set(out))


def request_text(south: float, west: float, north: float, east: float) -> str:
    rs, cw, rn, ce = _pixel_box(south, west, north, east)
    return f"saearth worldcover v{FORMAT_VERSION}\nproduct={PRODUCT}\npixels={rs},{cw},{rn},{ce}\n"


def fetch_worldcover(
    cache_dir: Path,
    south: float,
    west: float,
    north: float,
    east: float,
    *,
    get: RangeGetter,
    offline: bool = False,
) -> WorldCoverFetch:
    """Make sure the land cover of the box is cached and return it."""
    if not (-90.0 <= south < north <= 90.0):
        raise ValueError(f"bad latitude range: {south}..{north}")
    if not (-180.0 <= west < east <= 180.0):
        raise ValueError(f"bad longitude range: {west}..{east}")
    root = cache_dir / CACHE_SUBDIR
    objects = root / "objects"
    manifest_path = root / MANIFEST_NAME
    manifest = _load_manifest(manifest_path)
    entries: dict[str, dict[str, object]] = manifest["requests"]  # type: ignore[assignment]
    text = request_text(south, west, north, east)
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    entry = entries.get(key)
    if entry is None or not _entry_valid(objects, entry):
        if offline:
            raise WorldCoverFetchError("land cover is not cached for this box (offline)")
        counter = _Counting(get)
        try:
            data = _read_box(counter, *_pixel_box(south, west, north, east))
        except (OSError, ValueError, zlib.error, struct.error) as exc:
            raise WorldCoverFetchError(f"could not read ESA WorldCover: {exc}") from exc
        blob = _encode(data)
        objects.mkdir(parents=True, exist_ok=True)
        digest = _store(objects, blob)
        entry = {
            "sha256": digest,
            "bytes": len(blob),
            "request": text,
            "bytes_read": counter.bytes,
            "requests": counter.requests,
        }
        entries[key] = entry
        _write_json_atomic(manifest_path, manifest)
    digest = str(entry["sha256"])
    path = objects / f"{digest}.json"
    read, count = entry.get("bytes_read"), entry.get("requests")
    return WorldCoverFetch(
        _decode(path.read_bytes()),
        path,
        digest,
        read if isinstance(read, int) else 0,
        count if isinstance(count, int) else 0,
    )


# --------------------------------------------------------------------------------------
# Reading a cloud-optimised GeoTIFF
# --------------------------------------------------------------------------------------


class _Counting:
    def __init__(self, get: RangeGetter) -> None:
        self.get = get
        self.bytes = 0
        self.requests = 0

    def __call__(self, url: str, byte_range: tuple[int, int] | None) -> bytes:
        data = self.get(url, byte_range)
        self.bytes += len(data)
        self.requests += 1
        return data


@dataclass(frozen=True)
class _Layout:
    width: int
    height: int
    tile_w: int
    tile_h: int
    offsets: tuple[int, ...]
    counts: tuple[int, ...]
    predictor: int


_TYPES = {1: ("B", 1), 3: ("H", 2), 4: ("I", 4), 16: ("Q", 8)}


def _read_layout(get: RangeGetter, url: str) -> _Layout:
    """The first (full-resolution) image directory of a classic little-endian TIFF."""
    head = get(url, (0, HEADER_PROBE_BYTES))
    if head[:4] != b"II*\x00":
        raise ValueError(f"{url} is not a little-endian classic TIFF")
    (ifd,) = struct.unpack_from("<I", head, 4)
    buf = head

    def need(end: int) -> None:
        nonlocal buf
        if end > len(buf):
            buf = buf + get(url, (len(buf), end + HEADER_PROBE_BYTES))

    need(ifd + 2)
    (n,) = struct.unpack_from("<H", buf, ifd)
    need(ifd + 2 + 12 * n)
    tags: dict[int, tuple[int, ...]] = {}
    for k in range(n):
        tag, typ, count, value = struct.unpack_from("<HHII", buf, ifd + 2 + 12 * k)
        if typ not in _TYPES:
            continue
        fmt, size = _TYPES[typ]
        if size * count <= 4:
            raw = struct.pack("<I", value)[: size * count]
        else:
            need(value + size * count)
            raw = buf[value : value + size * count]
        tags[tag] = struct.unpack(f"<{count}{fmt}", raw)
    if tags.get(259, (1,))[0] != 8 or tags.get(258, (8,))[0] != 8:
        raise ValueError(f"{url}: expected 8-bit deflate tiles")
    return _Layout(
        tags[256][0],
        tags[257][0],
        tags[322][0],
        tags[323][0],
        tags[324],
        tags[325],
        tags.get(317, (1,))[0],
    )


def _read_box(get: RangeGetter, rs: int, cw: int, rn: int, ce: int) -> WorldCover:
    """Class codes for the global pixel box (south row, west col, north row, east col)."""
    height, width = rn - rs, ce - cw
    codes = np.zeros((height, width), dtype=np.uint8)
    names = tiles_for_bbox(
        rs / PIXELS_PER_DEGREE,
        cw / PIXELS_PER_DEGREE,
        rn / PIXELS_PER_DEGREE,
        ce / PIXELS_PER_DEGREE,
    )
    read: list[str] = []
    missing: list[str] = []
    for name in names:
        url = tile_url(name)
        la, lo = _tile_corner(name)
        top = (la + TILE_DEGREES) * PIXELS_PER_DEGREE  # global row of the tile's north edge
        left = lo * PIXELS_PER_DEGREE
        # The box in this tile's pixel rows (from the north) and columns.
        r0, r1 = max(0, top - rn), min(TILE_PIXELS, top - rs)
        c0, c1 = max(0, cw - left), min(TILE_PIXELS, ce - left)
        if r0 >= r1 or c0 >= c1:
            continue
        try:
            layout = _read_layout(get, url)
        except OSError as exc:
            if "HTTP 404" in str(exc) or "HTTP 403" in str(exc):
                missing.append(name)  # no tile: open sea
                continue
            raise
        read.append(name)
        across = math.ceil(layout.width / layout.tile_w)
        for tr in range(r0 // layout.tile_h, (r1 - 1) // layout.tile_h + 1):
            first, last = c0 // layout.tile_w, (c1 - 1) // layout.tile_w
            idx = [tr * across + tc for tc in range(first, last + 1)]
            lo_b = min(layout.offsets[i] for i in idx if layout.counts[i])
            hi_b = max(layout.offsets[i] + layout.counts[i] for i in idx if layout.counts[i])
            run = get(url, (lo_b, hi_b))
            for tc, i in zip(range(first, last + 1), idx, strict=True):
                if not layout.counts[i]:
                    continue
                raw = run[layout.offsets[i] - lo_b : layout.offsets[i] - lo_b + layout.counts[i]]
                flat = np.frombuffer(zlib.decompress(raw), dtype=np.uint8)
                tile = flat[: layout.tile_w * layout.tile_h].reshape(layout.tile_h, layout.tile_w)
                if layout.predictor == 2:
                    tile = np.cumsum(tile, axis=1, dtype=np.uint8)
                # Paste the part of this tile that lies in the box.
                ty0, tx0 = tr * layout.tile_h, tc * layout.tile_w
                ya, yb = max(ty0, r0), min(ty0 + layout.tile_h, r1)
                xa, xb = max(tx0, c0), min(tx0 + layout.tile_w, c1)
                if ya >= yb or xa >= xb:
                    continue
                oy, ox = rn - (top - ya), (left + xa) - cw
                codes[oy : oy + (yb - ya), ox : ox + (xb - xa)] = tile[
                    ya - ty0 : yb - ty0, xa - tx0 : xb - tx0
                ]
    return WorldCover(codes, cw, rn, tuple(read), tuple(missing))


# --------------------------------------------------------------------------------------
# Cache
# --------------------------------------------------------------------------------------


def _encode(data: WorldCover) -> bytes:
    doc = {
        "format": FORMAT_VERSION,
        "source": SOURCE,
        "product": PRODUCT,
        "col0": data.col0,
        "row0": data.row0,
        "shape": list(data.codes.shape),
        "tiles": list(data.tiles),
        "missing": list(data.missing),
        "codes": base64.b64encode(zlib.compress(data.codes.tobytes(), 9)).decode("ascii"),
    }
    return (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def _decode(blob: bytes) -> WorldCover:
    doc = json.loads(blob.decode("utf-8"))
    if doc.get("format") != FORMAT_VERSION:
        raise ValueError("unsupported WorldCover cache entry")
    h, w = doc["shape"]
    codes = np.frombuffer(zlib.decompress(base64.b64decode(doc["codes"])), dtype=np.uint8)
    return WorldCover(
        codes.reshape(h, w).copy(),
        int(doc["col0"]),
        int(doc["row0"]),
        tuple(doc["tiles"]),
        tuple(doc["missing"]),
    )


def _entry_valid(objects: Path, entry: dict[str, object]) -> bool:
    digest, size = entry.get("sha256"), entry.get("bytes")
    if not isinstance(digest, str) or not isinstance(size, int):
        return False
    path = objects / f"{digest}.json"
    return path.is_file() and path.stat().st_size == size


def _load_manifest(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {"version": MANIFEST_VERSION, "source": SOURCE, "requests": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != MANIFEST_VERSION:
        raise ValueError(f"unsupported WorldCover manifest: {path}")
    if not isinstance(data.get("requests"), dict):
        raise ValueError(f"WorldCover manifest has no request table: {path}")
    return data
