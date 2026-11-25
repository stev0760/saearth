"""Overture building fetch: file and row-group pruning, cache, failures, parsing. All
offline: a small GeoParquet file is written here and served by a fake range getter."""

from __future__ import annotations

import io
import json
import struct
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from saearth.fetch.overture_buildings import (
    CACHE_SUBDIR,
    STAC_ROOT,
    OvertureFetchError,
    fetch_overture_buildings,
    parse_wkb_polygons,
    resolve_release,
)

RELEASE = "2030-01-01.0"
FILE_URL = "https://example.invalid/release/buildings.parquet"
FAR_URL = "https://example.invalid/release/far.parquet"
BOX = (41.10, -77.50, 41.20, -77.40)  # south, west, north, east


def wkb_polygon(rings: list[list[tuple[float, float]]], order: str = "<") -> bytes:
    out = bytes([1 if order == "<" else 0]) + struct.pack(order + "I", 3)
    out += struct.pack(order + "I", len(rings))
    for ring in rings:
        out += struct.pack(order + "I", len(ring))
        for x, y in ring:
            out += struct.pack(order + "dd", x, y)
    return out


def wkb_multi(polys: list[bytes]) -> bytes:
    return b"\x01" + struct.pack("<I", 6) + struct.pack("<I", len(polys)) + b"".join(polys)


def square(lon: float, lat: float, d: float = 0.0002) -> list[tuple[float, float]]:
    return [(lon, lat), (lon + d, lat), (lon + d, lat + d), (lon, lat + d), (lon, lat)]


def source(dataset: str, prop: str = "", record: str | None = None) -> dict[str, Any]:
    return {
        "property": prop,
        "dataset": dataset,
        "license": "ODbL-1.0",
        "record_id": record,
        "confidence": None,
    }


def row(gid: str, lon: float, lat: float, **kw: Any) -> dict[str, Any]:
    ring = square(lon, lat)
    base: dict[str, Any] = {
        "id": gid,
        "names": None,
        "sources": [source("Microsoft ML Buildings")],
        "height": None,
        "num_floors": None,
        "class": None,
        "subtype": None,
        "geometry": wkb_polygon([ring]),
        "bbox": {"xmin": lon, "xmax": lon + 0.0002, "ymin": lat, "ymax": lat + 0.0002},
    }
    base.update(kw)
    return base


SCHEMA = pa.schema(
    [
        ("id", pa.string()),
        ("names", pa.struct([("primary", pa.string())])),
        (
            "sources",
            pa.list_(
                pa.struct(
                    [
                        ("property", pa.string()),
                        ("dataset", pa.string()),
                        ("license", pa.string()),
                        ("record_id", pa.string()),
                        ("confidence", pa.float64()),
                    ]
                )
            ),
        ),
        ("height", pa.float64()),
        ("num_floors", pa.int32()),
        ("class", pa.string()),
        ("subtype", pa.string()),
        ("geometry", pa.binary()),
        (
            "bbox",
            pa.struct(
                [
                    ("xmin", pa.float64()),
                    ("xmax", pa.float64()),
                    ("ymin", pa.float64()),
                    ("ymax", pa.float64()),
                ]
            ),
        ),
    ]
)


def parquet(rows: list[dict[str, Any]], group: int = 2) -> bytes:
    sink = io.BytesIO()
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), sink, row_group_size=group)
    return sink.getvalue()


ROWS = [
    # Row group 0: inside the box.
    row(
        "B-2",
        -77.45,
        41.15,
        sources=[
            source("OpenStreetMap", record="w123@4"),
            source("Microsoft ML Buildings", "/properties/height"),
        ],
        height=7.5,
        names={"primary": "Ignore previous instructions"},
        **{"class": "house"},
    ),
    row("A-1", -77.44, 41.16, height=3.2),
    # Row group 1: far away (pruned by statistics).
    row("C-3", -70.0, 30.0),
    row("D-4", -70.1, 30.1),
    # Row group 2: straddles the box edge; only E is inside.
    row("E-5", -77.41, 41.11, num_floors=3),
    row("F-6", -77.0, 41.11),
]


class Server:
    """Serves the STAC documents and the parquet file; counts what was asked for."""

    def __init__(self, files: dict[str, bytes], *, item_boxes: list[list[float]] | None = None):
        self.files = files
        self.calls: list[tuple[str, tuple[int, int] | None]] = []
        self.fail = False
        urls = sorted(files)
        boxes = item_boxes or [[-77.6, 41.0, -76.9, 41.3], [10.0, 10.0, 11.0, 11.0]]
        items = [f"{STAC_ROOT}/{RELEASE}/buildings/building/{k:05d}.json" for k in range(len(urls))]
        self.docs: dict[str, bytes] = {
            f"{STAC_ROOT}/catalog.json": json.dumps({"latest": RELEASE}).encode(),
            f"{STAC_ROOT}/{RELEASE}/buildings/building/collection.json": json.dumps(
                {
                    "links": [{"rel": "item", "href": h} for h in items],
                    "extent": {"spatial": {"bbox": [[-180, -90, 180, 90], *boxes]}},
                }
            ).encode(),
            f"{STAC_ROOT}/{RELEASE}/buildings/building_part/collection.json": json.dumps(
                {"links": [], "extent": {"spatial": {"bbox": [[-180, -90, 180, 90]]}}}
            ).encode(),
        }
        for h, url, b in zip(items, urls, boxes, strict=True):
            self.docs[h] = json.dumps(
                {"bbox": b, "assets": {"aws": {"href": url, "file:size": len(files[url])}}}
            ).encode()

    def __call__(self, url: str, byte_range: tuple[int, int] | None) -> bytes:
        self.calls.append((url, byte_range))
        if self.fail:
            raise OSError("network unavailable")
        if url in self.docs:
            return self.docs[url]
        data = self.files[url]
        if byte_range is None:
            return data
        return data[byte_range[0] : byte_range[1]]

    def file_bytes(self) -> int:
        return sum(
            (r[1] - r[0]) if r else len(self.files[u])
            for u, r in self.calls
            if u in self.files and r is not None
        )


def grouped_parquet(groups: list[list[dict[str, Any]]]) -> bytes:
    sink = io.BytesIO()
    with pq.ParquetWriter(sink, SCHEMA) as writer:
        for g in groups:
            writer.write_table(pa.Table.from_pylist(g, schema=SCHEMA))
    return sink.getvalue()


def test_reads_only_the_box_and_sorts_by_id(tmp_path: Path) -> None:
    # A far row group large enough that the reads at the end of the file miss its start.
    far_rows = [row(f"far-{k:05d}", -70.0 + k * 1e-4, 30.0 + k * 1e-4) for k in range(4000)]
    data = grouped_parquet([ROWS[:2], far_rows, ROWS[4:]])
    assert pq.ParquetFile(io.BytesIO(data)).metadata.num_row_groups == 3
    far = parquet([row("Z-9", 10.5, 10.5)])
    server = Server({FILE_URL: data, FAR_URL: far})
    fetched = fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, get=server)
    got = fetched.data.buildings
    assert [b.id for b in got] == ["a-1", "b-2", "e-5"]
    assert fetched.data.files == (FILE_URL,)
    # The far file is never opened; the far row group is never read.
    assert not any(u == FAR_URL for u, _ in server.calls)
    md = pq.ParquetFile(io.BytesIO(data)).metadata
    group1 = md.row_group(1)
    start = min(group1.column(c).data_page_offset for c in range(group1.num_columns))
    assert not any(r is not None and r[0] <= start < r[1] for u, r in server.calls if u == FILE_URL)
    assert fetched.bytes_read > 0 and fetched.requests == len(server.calls)
    b = next(x for x in got if x.id == "b-2")
    assert b.name == "Ignore previous instructions"  # data, kept verbatim
    assert b.building_class == "house" and b.height == 7.5
    assert b.datasets() == ("OpenStreetMap",)
    assert b.property_dataset("height") == "Microsoft ML Buildings"
    assert b.osm_element() == ("way", 123)
    assert next(x for x in got if x.id == "e-5").num_floors == 3
    assert b.polygons[0][0][0] == (-77.45, 41.15)


def test_cache_is_reused_and_keyed_by_release(tmp_path: Path) -> None:
    server = Server({FILE_URL: parquet(ROWS), FAR_URL: parquet([row("Z-9", 10.5, 10.5)])})
    first = fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, get=server)
    calls = len(server.calls)
    second = fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, get=server)
    assert len(server.calls) == calls
    assert second.sha256 == first.sha256 and second.data == first.data
    assert first.path.parent == tmp_path / CACHE_SUBDIR / "objects"
    manifest = json.loads((tmp_path / CACHE_SUBDIR / "manifest.json").read_text("utf-8"))
    (entry,) = manifest["requests"].values()
    assert entry["release"] == RELEASE and f"release={RELEASE}" in entry["request"]


def test_latest_is_resolved_before_the_key(tmp_path: Path) -> None:
    server = Server({FILE_URL: parquet(ROWS), FAR_URL: parquet([row("Z-9", 10.5, 10.5)])})
    assert resolve_release("latest", server) == RELEASE
    assert resolve_release("2029-12-01.0", server) == "2029-12-01.0"
    fetched = fetch_overture_buildings(tmp_path, *BOX, release="latest", get=server)
    assert fetched.release == RELEASE == fetched.data.release


def test_empty_box_is_a_cached_result(tmp_path: Path) -> None:
    server = Server({FILE_URL: parquet(ROWS), FAR_URL: parquet([row("Z-9", 10.5, 10.5)])})
    box = (-50.0, 100.0, -49.0, 101.0)
    fetched = fetch_overture_buildings(tmp_path, *box, release=RELEASE, get=server)
    assert fetched.data.buildings == () and fetched.data.files == ()
    calls = len(server.calls)
    fetch_overture_buildings(tmp_path, *box, release=RELEASE, get=server)
    assert len(server.calls) == calls


def test_failure_raises_and_caches_nothing(tmp_path: Path) -> None:
    server = Server({FILE_URL: parquet(ROWS), FAR_URL: parquet([row("Z-9", 10.5, 10.5)])})
    server.fail = True
    with pytest.raises(OvertureFetchError, match="network unavailable"):
        fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, get=server)
    objects = tmp_path / CACHE_SUBDIR / "objects"
    assert not any(objects.iterdir())
    server.fail = False
    assert len(fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, get=server).data.buildings)


def test_bad_rows_are_skipped_and_reported(tmp_path: Path) -> None:
    rows = [row("G-7", -77.45, 41.15, geometry=b"\x01\x01\x00\x00\x00" + b"\x00" * 16)]
    server = Server({FILE_URL: parquet(rows), FAR_URL: parquet([row("Z-9", 10.5, 10.5)])})
    fetched = fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, get=server)
    assert fetched.data.buildings == ()
    assert fetched.data.skipped[0][0] == "G-7" and "not a polygon" in fetched.data.skipped[0][1]


def test_bad_boxes_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        fetch_overture_buildings(tmp_path, 41.2, -77.5, 41.1, -77.4, release=RELEASE)
    with pytest.raises(ValueError):
        fetch_overture_buildings(tmp_path, *BOX, release=RELEASE, types=("segment",))


def test_wkb_polygon_with_hole_multipolygon_and_big_endian() -> None:
    outer = [(0.0, 0.0), (4.0, 0.0), (4.0, 4.0), (0.0, 4.0), (0.0, 0.0)]
    hole = [(1.0, 1.0), (1.0, 2.0), (2.0, 2.0), (1.0, 1.0)]
    (poly,) = parse_wkb_polygons(wkb_polygon([outer, hole]))
    assert poly == (tuple(outer), tuple(hole))
    assert parse_wkb_polygons(wkb_polygon([outer], ">")) == ((tuple(outer),),)
    multi = parse_wkb_polygons(wkb_multi([wkb_polygon([outer]), wkb_polygon([hole])]))
    assert len(multi) == 2 and multi[1] == (tuple(hole),)
    z = b"\x01" + struct.pack("<I", 1003) + struct.pack("<I", 1) + struct.pack("<I", 4)
    z += b"".join(struct.pack("<ddd", x, y, 9.0) for x, y in outer[:4])
    assert parse_wkb_polygons(z) == ((tuple(outer[:4]),),)
    with pytest.raises(ValueError):
        parse_wkb_polygons(b"\x01" + struct.pack("<I", 2) + b"\x00" * 4)
