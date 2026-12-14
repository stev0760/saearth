"""A map without its country and region downloaded: build_map downloads just that source
before the build starts (the owner's decision: no silent fall back to the default look),
stops in plain words when that download fails, and leaves it alone when the map's own
settings fix both the locale and the driving side, or when it is there already. The
build check says the same before anything runs. A fake network stands in for the
service; no game files."""

from __future__ import annotations

import base64
import struct
from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build import cached, runner
from saearth.fetch import mapdata, overture
from saearth.generate.locales import load_locales
from saearth.library import Library, Recipe
from saearth.model import coords


def square(x0: float, y0: float, x1: float, y1: float) -> bytes:
    """A little-endian WKB polygon of one ring (lon, lat)."""
    ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
    out = struct.pack("<BIII", 1, 3, 1, len(ring))
    for x, y in ring:
        out += struct.pack("<dd", x, y)
    return out


def row(
    rid: str, subtype: str, box: tuple[float, ...], cc: str, region: str | None
) -> dict[str, Any]:
    return {
        "id": rid,
        "subtype": subtype,
        "class": "land",
        "country": cc,
        "region": region,
        "names": {"primary": rid},
        "geometry": base64.b64encode(square(*box)).decode("ascii"),
        "bbox": {"xmin": box[0], "ymin": box[1], "xmax": box[2], "ymax": box[3]},
    }


CENTER = (65.0, 21.0)
"""A made-up place inside the made-up Swedish areas below."""
ROWS = [
    row("se", "country", (10, 55, 25, 70), "SE", None),
    row("bd", "region", (15, 63, 25, 69), "SE", "SE-BD"),
]
NO_CONNECTION = "network unavailable: [Errno 11001] getaddrinfo failed"


class Net:
    """The fetch layer's replaceable network: every call fails as offline, unless the
    Overture read is answered from ``ROWS`` (``served``)."""

    def __init__(self) -> None:
        self.calls = 0

    def post(self, url: str, body: bytes) -> bytes:
        self.calls += 1
        raise OSError(NO_CONNECTION)

    def get(self, url: str, byte_range: tuple[int, int] | None = None) -> bytes:
        self.calls += 1
        raise OSError(NO_CONNECTION)

    def download(self, url: str, dest: Path) -> bool:
        self.calls += 1
        raise OSError(NO_CONNECTION)

    def network(self) -> mapdata.Network:
        return mapdata.Network(self.post, self.get, self.download)


@pytest.fixture
def net(monkeypatch: pytest.MonkeyPatch) -> Net:
    """Every download of map data goes through the fake network."""
    fake = Net()
    real = mapdata.fetch

    def fetch(*args: Any, **kwargs: Any) -> list[mapdata.Outcome]:
        return real(*args, **{**kwargs, "net": fake.network()})

    monkeypatch.setattr(mapdata, "fetch", fetch)
    return fake


def serve_divisions(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Answer the Overture read of the division areas from ``ROWS`` (the cache code runs
    as it does for a real download). Returns the kinds read."""
    read: list[str] = []

    def answer(get: Any, release: str, kind: str, box: Any) -> overture.OvertureRows:
        read.append(kind)
        return overture.OvertureRows(release, kind, box, tuple(ROWS), ())

    monkeypatch.setattr(overture, "_read", answer)
    return read


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The build itself, recorded: whether the country was there when it started, the
    recipe it was given and whether it was asked to build everything."""
    seen: list[dict[str, Any]] = []

    def check(library: Library, entry: Any, install: Any) -> dict[str, Any]:
        return {"map_id": entry.map_id, "ready": True, "items": []}

    def build(library: Library, entry: Any, install: Any, **kw: Any) -> dict[str, Any]:
        lat, lon = entry.recipe.center
        seen.append(
            {
                "missing": runner.country_missing(library, entry),
                "place": cached.known_country(
                    library.cache_dir,
                    coords.LocalFrame(lat, lon),
                    (-coords.CORE_HALF_M, coords.CORE_HALF_M),
                    lat,
                    lon,
                ),
                "settings": dict(entry.recipe.settings),
                "full": kw.get("full"),
            }
        )
        return {"map_id": entry.map_id, "rebuilt": "scripts", "rebuilt_note": ""}

    monkeypatch.setattr(runner, "check", check)
    monkeypatch.setattr(runner, "build", build)
    return seen


def _map(library: Library, **settings: Any) -> Any:
    doc = {"name": "Testby", "center": list(CENTER), "ring_km": 0.0, "settings": settings}
    return library.create_map(Recipe.from_dict(doc))


def _by_hand() -> dict[str, str]:
    return {"locale": load_locales().names()[0], "driving_side": "right"}


# --------------------------------------------------------------------------------------
# When the build needs the country
# --------------------------------------------------------------------------------------


def test_the_country_is_needed_unless_locale_and_side_are_both_set() -> None:
    assert runner.country_needed({})
    assert runner.country_needed(None)
    assert runner.country_needed({"locale": ""})  # automatic
    assert runner.country_needed({"locale": load_locales().names()[0]})  # side from it
    assert runner.country_needed({"driving_side": "left"})  # locale from it
    assert not runner.country_needed(_by_hand())
    assert runner.country_needed({"locale": 3, "driving_side": "right"})  # unusable


# --------------------------------------------------------------------------------------
# build_map
# --------------------------------------------------------------------------------------


def test_missing_and_online_downloads_it_then_builds(
    ctx: EngineContext,
    library: Library,
    net: Net,
    builds: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    read = serve_divisions(monkeypatch)
    entry = _map(library)
    assert runner.country_missing(library, entry)
    said: list[str] = []
    out = REGISTRY.call(
        ctx.with_progress(lambda f, m: said.append(m)), "build_map", {"map_id": entry.map_id}
    )
    assert read == ["divisions/division_area"]
    assert net.calls == 0  # nothing else was asked for
    assert len(builds) == 1
    started = builds[0]
    assert started["missing"] is False
    assert (started["place"].country, started["place"].region) == ("SE", "SE-BD")
    # The download pinned the map's data source: the build got the recipe as it is now.
    assert started["settings"].get("map_data") == mapdata.OVERTURE
    assert started["full"] is True  # nothing stored was made with the country
    assert out["downloaded"] == ["country"]
    assert out["story_note"].startswith("Downloaded the country and region for this map")
    assert any("Downloading the country and region" in m for m in said)
    assert "done" not in said
    # The next build has it and downloads nothing.
    again = REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    assert again["downloaded"] == [] and not again["story_note"]
    assert builds[1]["full"] is False


@pytest.mark.parametrize(
    ("error", "words"),
    [
        (NO_CONNECTION, "could not reach"),
        ("HTTP 504 Gateway Timeout (server busy or query timed out)", "did not answer in time"),
    ],
)
def test_a_failed_download_stops_before_anything_is_built(
    ctx: EngineContext,
    library: Library,
    builds: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
    error: str,
    words: str,
) -> None:
    class Failing(Net):
        def get(self, url: str, byte_range: tuple[int, int] | None = None) -> bytes:
            raise OSError(error)

    fake = Failing()
    real = mapdata.fetch
    monkeypatch.setattr(mapdata, "fetch", lambda *a, **k: real(*a, **{**k, "net": fake.network()}))
    entry = _map(library)
    with pytest.raises(EngineError) as caught:
        REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    err = caught.value
    assert err.message == (
        "The country and region of this map could not be downloaded, so it was not built"
    )
    assert words in err.why and "does not guess" in err.why
    assert "online" in err.fix and "locale" in err.fix and "driving_side" in err.fix
    assert err.retryable is True
    assert error.split(" (")[0] in err.detail
    assert builds == []
    assert not runner.out_dir(entry).exists()
    assert runner.country_missing(library, library.open_map(entry.map_id))


def test_locale_and_side_set_by_hand_downloads_nothing(
    ctx: EngineContext,
    library: Library,
    builds: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_fetch(*a: Any, **k: Any) -> Any:
        raise AssertionError("the build downloaded the country")

    monkeypatch.setattr(mapdata, "fetch", no_fetch)
    entry = _map(library, **_by_hand())
    out = REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    assert out["downloaded"] == []
    assert builds[0]["missing"] is False and builds[0]["place"] is None


def test_already_downloaded_downloads_nothing(
    ctx: EngineContext,
    library: Library,
    net: Net,
    builds: list[dict[str, Any]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    serve_divisions(monkeypatch)
    entry = _map(library)
    REGISTRY.call(ctx, "fetch_map_data", {"map_id": entry.map_id, "only": ["country"]})
    assert not runner.country_missing(library, library.open_map(entry.map_id))

    def no_fetch(*a: Any, **k: Any) -> Any:
        raise AssertionError("the build downloaded the country again")

    monkeypatch.setattr(mapdata, "fetch", no_fetch)
    out = REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    assert out["downloaded"] == [] and builds[0]["place"].country == "SE"


def test_build_map_is_marked_as_reaching_the_network() -> None:
    assert REGISTRY.get("build_map").open_world


# --------------------------------------------------------------------------------------
# The build check (preflight): truthful, and it downloads nothing
# --------------------------------------------------------------------------------------


def _items(library: Library, entry: Any) -> dict[str, dict[str, Any]]:
    found = runner.check(library, library.open_map(entry.map_id), None)
    return {i["id"]: i for i in found["items"]}


def test_check_says_the_build_downloads_a_missing_country_first(library: Library, net: Net) -> None:
    items = _items(library, _map(library))
    item = items["map_data_country"]
    assert item["title"] == "Country and region"
    assert item["state"] == "warning" and not item["required"]
    assert item["summary"] == "Not downloaded yet: the build downloads them first."
    assert "needs a connection" in item["explanation"]
    assert "by hand" in item["explanation"]
    assert item["action"]["only"] == ["country"]
    optional = items.get("map_data_optional")
    if optional is not None:  # other optional sources keep today's words
        assert (
            "Country" not in optional["summary"] and "no country" not in (optional["explanation"])
        )
    assert "country" in items["map_data"]["action"]["only"]
    assert net.calls == 0


def test_check_keeps_the_optional_words_when_set_by_hand(library: Library, net: Net) -> None:
    items = _items(library, _map(library, **_by_hand()))
    assert "map_data_country" not in items
    optional = items["map_data_optional"]
    assert "Country and region" in optional["summary"]
    assert "can be built without it" in optional["explanation"]
    assert "no country" in optional["explanation"]
    assert "North American" not in optional["explanation"]  # the locale is chosen
    assert net.calls == 0


def test_check_says_nothing_when_the_country_is_there(
    ctx: EngineContext, library: Library, net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve_divisions(monkeypatch)
    entry = _map(library)
    REGISTRY.call(ctx, "fetch_map_data", {"map_id": entry.map_id, "only": ["country"]})
    items = _items(library, entry)
    assert "map_data_country" not in items
    assert "Country" not in items.get("map_data_optional", {}).get("summary", "")
    assert "country" not in items["map_data"]["action"]["only"]


def test_the_locale_view_says_the_build_downloads_it(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    auto = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})["locale"][
        "automatic"
    ]
    assert auto["downloaded"] is False and auto["build_downloads"] is True
    by_hand = _map(library, **_by_hand())
    auto = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": by_hand.map_id})["locale"][
        "automatic"
    ]
    assert auto["build_downloads"] is False


def test_the_rebuild_plan_says_a_download_first_builds_everything(
    ctx: EngineContext, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Stored work could be used, but the country comes first: check_build says the
    build makes everything again, as build_map then does."""
    stored = {
        "mode": "scripts",
        "why": ["stored"],
        "changed": [],
        "redo_from": "shops",
        "saves": {"carry_over": "yes", "summary": "carry over"},
    }
    monkeypatch.setattr(runner, "plan", lambda *a, **k: dict(stored))
    missing = REGISTRY.call(ctx, "check_build", {"map_id": _map(library).map_id})["rebuild"]
    assert missing["mode"] == "full" and missing["redo_from"] == "elevation"
    assert "downloaded first" in missing["why"][0]
    assert missing["saves"]["carry_over"] == "maybe"
    by_hand = _map(library, **_by_hand())
    kept = REGISTRY.call(ctx, "check_build", {"map_id": by_hand.map_id})["rebuild"]
    assert kept["mode"] == "scripts"


def _store_every_cut(library: Library, entry: Any, install: Path, reads: dict[str, Any]) -> None:
    """Stored work at every cut, keyed as ``runner.plan`` keys it now, as a build that
    read ``reads`` leaves it."""
    from saearth.build import stages
    from saearth.build.pipeline import BuildInputs
    from saearth.edits import EditLog

    opts = runner.options_for(entry).normalised()
    inputs = BuildInputs(
        entry.recipe, library.root, install, entry, EditLog(entry.edits_path).effective()
    )
    keys = stages.cut_keys(stages.cut_views(*stages.world_view(opts, inputs)))
    store = runner.stage_store(library, entry, install)
    out = entry.build_dir / "out"
    for cut in stages.CUTS:
        store.save(
            cut,
            keys[cut],
            state={},
            out=out,
            opened=set(),
            log_entries=[],
            reads=reads,
            extra={},
        )


@pytest.mark.parametrize("settings", [{}, _by_hand()])
def test_work_stored_without_the_country_is_not_used_once_it_is_downloaded(
    ctx: EngineContext,
    library: Library,
    net: Net,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    settings: dict[str, str],
) -> None:
    """A build made without the country (its locale and side set by hand, or before this
    rule) stored its work; the country is downloaded later by any way (the check's
    button, fetch_map_data): the stored work is not used, since a build reading the
    country would not have made it. No divisions file existed before, so no file row of
    the stored work could tell."""
    install = tmp_path / "game"
    install.mkdir()
    entry = _map(library, **settings)
    _store_every_cut(library, entry, install, {"elevation": ["x"]})
    assert runner.plan(library, entry, install)["mode"] == "scripts"
    serve_divisions(monkeypatch)
    REGISTRY.call(ctx, "fetch_map_data", {"map_id": entry.map_id, "only": ["country"]})
    entry = library.open_map(entry.map_id)  # the fetch pinned the data source
    _store_every_cut(library, entry, install, {"elevation": ["x"]})
    plan = runner.plan(library, entry, install)
    assert plan["mode"] == "full"
    assert any("country and region" in w for w in plan["why"])
    # Work stored by a build that did read the country is used.
    _store_every_cut(library, entry, install, {"elevation": ["x"], "country": ["d"]})
    assert runner.plan(library, entry, install)["mode"] == "scripts"
