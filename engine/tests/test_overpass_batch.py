"""Combined Overpass requests: the queries of all missing sources go out as one request
per group (core, ring), and the answer is split back into each source's own cache
entry, the same entries a request per source would have made. A fake Overpass that
understands combined queries stands in for the service."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from saearth.fetch import mapdata
from saearth.fetch import overpass_batch as batch
from saearth.fetch.overture_buildings import DEFAULT_RELEASE
from saearth.model.coords import LocalFrame

LAT, LON = 41.1376, -77.4469
EXTENT = (-3000.0, 3000.0)
RING_KM = 20.0
STAMP = "2026-11-20T00:00:00Z"


def queries() -> dict[str, list[str]]:
    frame = LocalFrame(LAT, LON)
    return {
        s.id: mapdata.capture_queries(s.id, frame, EXTENT, DEFAULT_RELEASE, RING_KM)
        for s in mapdata.SOURCES
        if s.provider == mapdata.OVERPASS
    }


def elements_for(body: list[str]) -> list[dict[str, object]]:
    """What the fake server answers for a part: a node and a way that depend only on
    the part's statements (so a part answers the same alone and in a batch)."""
    seed = int(hashlib.sha256("\n".join(body).encode()).hexdigest()[:8], 16)
    a, b = 1 + seed % 100000, 200000 + seed % 100000
    return [
        {"type": "node", "id": a, "lat": LAT, "lon": LON, "tags": {"natural": "tree"}},
        {"type": "node", "id": a + 1, "lat": LAT + 0.001, "lon": LON},
        {"type": "node", "id": a + 2, "lat": LAT + 0.001, "lon": LON + 0.001},
        {
            "type": "way",
            "id": b,
            "nodes": [a, a + 1, a + 2, a],
            "tags": {"highway": "residential", "natural": "wood", "name": "Test"},
        },
    ]


class FakeOverpass:
    """Answers single and combined queries; counts requests."""

    def __init__(self, combined_error: str | None = None, remark: bool = False) -> None:
        self.posts: list[str] = []
        self.combined_error = combined_error
        self.remark = remark

    def post(self, url: str, body: bytes) -> bytes:
        query = batch.query_of(body)
        assert query is not None
        self.posts.append(query)
        lines = [ln.strip() for ln in query.splitlines()]
        if "make saearth_part" not in query:
            part = batch.parse_query(query)
            assert part is not None
            return self.doc(elements_for(list(part.body)))
        if self.combined_error:
            raise OSError(self.combined_error)
        out: list[dict[str, object]] = []
        current: list[str] = []
        k = 0
        skip_out = False
        for line in lines[2:]:
            if skip_out:
                assert line == "out;"
                skip_out = False
                continue
            if line.startswith("make saearth_part"):
                assert f'index="{k}"' in line
                out += elements_for(current)
                out.append({"type": "saearth_part", "id": k + 1, "tags": {"index": str(k)}})
                current, k, skip_out = [], k + 1, True
            elif line:
                current.append(line)
        return self.doc(out)

    def doc(self, elements: list[dict[str, object]]) -> bytes:
        d: dict[str, object] = {
            "version": 0.6,
            "osm3s": {"timestamp_osm_base": STAMP},
            "elements": elements,
        }
        if self.remark:
            d["remark"] = "runtime error: Query timed out"
        return json.dumps(d, indent=1).encode()

    def get(self, url: str, byte_range: tuple[int, int] | None = None) -> bytes:
        if url == mapdata.STATUS_URL:
            return b"Rate limit: 2\n2 slots available now.\n"
        raise OSError("HTTP 504 Gateway Timeout")

    def network(self) -> mapdata.Network:
        return mapdata.Network(self.post, self.get, lambda url, dest: False, self.get)


def fetch(cache: Path, fake: FakeOverpass, combine: bool = True) -> dict[str, mapdata.Outcome]:
    out = mapdata.fetch(
        cache,
        LAT,
        LON,
        6.0,
        DEFAULT_RELEASE,
        progress=lambda f, m: None,
        net=fake.network(),
        ring_km=RING_KM,
        sleep=lambda s: None,
        combine=combine,
    )
    return {o.id: o for o in out}


def cache_contents(cache: Path) -> dict[str, object]:
    """Every OSM cache entry by its request key: the parsed answer's elements."""
    out: dict[str, object] = {}
    for manifest in sorted((cache / "osm").glob("*/manifest.json")):
        doc = json.loads(manifest.read_text(encoding="utf-8"))
        for key, entry in doc["requests"].items():
            blob = (manifest.parent / "objects" / f"{entry['sha256']}.json").read_bytes()
            parsed = json.loads(blob)
            out[f"{manifest.parent.name}/{key}"] = (parsed["elements"], entry.get("osm_base"))
    return out


def test_every_query_the_stages_send_can_be_combined() -> None:
    found = queries()
    assert sum(len(v) for v in found.values()) >= 11
    for sid, texts in found.items():
        assert texts, sid
        for text in texts:
            part = batch.parse_query(text)
            assert part is not None, (sid, text)
            assert not any("[bbox:" in line for line in part.body)
            # Every query statement carries a box of its own after the rewrite.
            for line in part.body:
                if line.split("[", 1)[0] in ("node", "way", "relation", "nwr", "nw"):
                    assert batch._HAS_BOX.search(line), line


def test_global_box_is_written_into_each_statement() -> None:
    q = (
        "/* t */\n[out:json][timeout:180][bbox:1.5,2.5,3.5,4.5];\n(\n"
        '  way["natural"="water"];\n  way["x"](if:length()>400);\n);\n(._;>;);\nout body;\n'
    )
    part = batch.parse_query(q)
    assert part is not None
    assert part.body == (
        "(",
        'way["natural"="water"](1.5,2.5,3.5,4.5);',
        'way["x"](if:length()>400)(1.5,2.5,3.5,4.5);',
        ");",
        "(._;>;);",
        "out body;",
    )
    assert part.timeout_s == 180


@pytest.mark.parametrize(
    "text",
    [
        "[out:json];\nway['x'];\nout;",  # no box at all: the planet
        "[out:xml][timeout:5];\nway(1,2,3,4);\nout;",
        "[out:json][maxsize:1][bbox:1,2,3,4];\nway['x'];\nout;",
        "[out:json][bbox:1,2,3,4];\nforeach{ out; }\n",
        "[out:json][bbox:1,2,3,4];\nway['x'];\n",
    ],
)
def test_unknown_shapes_are_not_combined(text: str) -> None:
    assert batch.parse_query(text) is None


def test_one_request_per_group_fills_the_same_cache_entries(tmp_path: Path) -> None:
    one = FakeOverpass()
    first = fetch(tmp_path / "batched", one)
    # The core's queries in one request; the ring's single query goes alone.
    assert len(one.posts) == 2
    assert "make saearth_part" in one.posts[0] and "ring land cover" in one.posts[1]
    per = FakeOverpass()
    fetch(tmp_path / "single", per, combine=False)
    assert len(per.posts) == sum(len(v) for v in queries().values())
    for sid in ("roads", "water", "land_use", "railways", "districts", "ring_land_cover"):
        assert first[sid].state == "fetched", first[sid]
    assert cache_contents(tmp_path / "batched") == cache_contents(tmp_path / "single")
    # Nothing is asked again.
    again = fetch(tmp_path / "batched", one)
    assert len(one.posts) == 2
    assert again["roads"].state == "cached"


def test_an_incomplete_combined_answer_falls_back_to_one_request_per_source(
    tmp_path: Path,
) -> None:
    fake = FakeOverpass(remark=True)
    out = fetch(tmp_path, fake)
    # The combined request, then each source alone (also incomplete: not kept; the
    # railway stage stops after its first query fails).
    assert len(fake.posts) == 1 + sum(len(v) for v in queries().values()) - 1
    assert out["roads"].state == "failed" and out["roads"].retryable
    assert not cache_contents(tmp_path)


def test_a_busy_combined_request_is_not_followed_by_a_dozen_more(tmp_path: Path) -> None:
    fake = FakeOverpass(combined_error="HTTP 429 Too Many Requests")
    out = fetch(tmp_path, fake)
    # The combined request rides out the busy rule (both servers, a wait, both again),
    # then its sources report busy without asking alone; the ring asks on its own.
    assert len(fake.posts) == 4 + 1
    for sid in ("roads", "water", "kit", "districts"):
        assert out[sid].state == "failed" and out[sid].retryable, out[sid]
    assert out["ring_land_cover"].state == "fetched"


def test_split_rejects_missing_or_disordered_markers() -> None:
    def doc(elements: list[object]) -> bytes:
        return json.dumps({"elements": elements}).encode()

    marker = {"type": "saearth_part", "id": 1, "tags": {"index": "0"}}
    with pytest.raises(batch.BatchError):
        batch.split_answer(doc([marker]), 2)
    with pytest.raises(batch.BatchError):
        batch.split_answer(doc([{**marker, "tags": {"index": "1"}}]), 1)
    with pytest.raises(batch.BatchError):
        batch.split_answer(doc([marker, {"type": "node", "id": 5}]), 1)
    parts = batch.split_answer(doc([{"type": "node", "id": 5}, marker]), 1)
    assert json.loads(parts[0])["elements"] == [{"type": "node", "id": 5}]


def test_status_page_wait() -> None:
    assert mapdata.status_delay("Rate limit: 2\n2 slots available now.\n") == 0.0
    busy = (
        "Rate limit: 2\nSlot available after: 2026-11-28T02:40:01Z, in 12 seconds.\n"
        "Slot available after: 2026-11-28T02:40:31Z, in 42 seconds.\n"
    )
    assert mapdata.status_delay(busy) == 12.0
    slept: list[float] = []
    said: list[str] = []
    waited = mapdata.status_wait(lambda url: busy.encode(), said.append, slept.append)
    assert waited == 12.0 and sum(slept) == 12.0
    assert any("no free slot" in s for s in said)

    def broken(url: str) -> bytes:
        raise OSError("network unavailable")

    assert mapdata.status_wait(broken, said.append, slept.append) == 0.0
