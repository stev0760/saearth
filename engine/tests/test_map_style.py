"""A map's biome and locale in the app (task BL-3): the recipe setting ``locale``, its
check in plain words, the choice the build makes with and without it, and the engine
function that shows the choices, the automatic values and the settings. No game files
and no network."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.build import cached, mapstyle, runner
from saearth.fetch.country import Country
from saearth.generate import biome as gbiome
from saearth.generate import locales as glocales
from saearth.generate.locales import LocaleError, load_locales, map_setting, parse_locales
from saearth.library import Library, Recipe

DATA = Path(__file__).resolve().parents[2] / "data"
TABLE = """
locale us countries=US preset=ne-us-small-town arid=sw-us-desert-town
locale west regions=US-OR,US-CA preset=ne-us-small-town
locale europe countries=DE,FR preset=eu-central-town markings=white
locale default countries=default preset=ne-us-small-town
"""
PLACES = (
    None,  # not downloaded
    Country(None, None),  # no area holds the center (open sea)
    Country("US", "US-PA", "Lock Haven"),
    Country("US", "US-OR", "Astoria"),
    Country("DE", "DE-RP", "Cochem"),
    Country("SE", "SE-BD", "Kiruna"),  # no line names the country
    Country("IE", None),
)


def _map(library: Library, **recipe: Any) -> Any:
    doc = {"name": "Testville", "center": [41.1378, -77.4508], "ring_km": 0.0} | recipe
    return library.create_map(Recipe.from_dict(doc))


@pytest.fixture
def country(monkeypatch: pytest.MonkeyPatch) -> dict[str, Country | None]:
    """The map's cached country, as the build check reads it (set per test)."""
    found: dict[str, Country | None] = {"answer": Country("US", "US-PA", "Testville")}
    monkeypatch.setattr(cached, "known_country", lambda *a, **k: found["answer"])
    return found


# --------------------------------------------------------------------------------------
# The setting and the build's choice
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("text", [TABLE, None])
def test_no_setting_is_the_choice_of_before(text: str | None) -> None:
    """A map without the setting (missing, None or "") takes exactly the locale the
    country and region picked before BL-3, for every kind of place."""
    table = parse_locales(text) if text else load_locales()
    for settings in ({}, {"locale": ""}, {"locale": None}, {"locale": "  "}, None):
        assert map_setting(settings) == ""
        for place in PLACES:
            before = table.choose(*((place.country, place.region) if place else (None, None)))
            chosen, why = table.for_map(map_setting(settings), place)
            assert chosen is before
            assert (chosen, why) == table.automatic(place)


def test_automatic_says_what_picked_the_locale() -> None:
    table = parse_locales(TABLE)
    words = {
        str(p.describe() if p else None): table.automatic(p) for p in PLACES
    }  # (locale, why) by place
    assert [(loc.name if loc else None, why) for loc, why in words.values()] == [
        ("default", "the country is not downloaded"),
        ("default", "no country holds the map's center"),
        ("us", "from the country US"),
        ("west", "from the region US-OR"),
        ("europe", "from the country DE"),
        ("default", "no locale names the country SE"),
        ("default", "no locale names the country IE"),
    ]
    assert parse_locales("").automatic(Country("US", None)) == (None, "no locale table")


def test_the_setting_wins_and_says_so() -> None:
    table = parse_locales(TABLE)
    us = Country("US", "US-PA")
    loc, why = table.for_map("europe", us)
    assert loc is not None and loc.name == "europe" and loc.preset == "eu-central-town"
    assert why == "the map setting; automatic would be us"
    loc, why = table.for_map("us", us)
    assert loc is not None and loc.name == "us" and why == "the map setting"
    loc, why = table.for_map("europe", None)  # not downloaded: the setting still holds
    assert loc is not None and loc.name == "europe"
    assert why == "the map setting; automatic would be default"


def test_an_unknown_locale_is_a_plain_error() -> None:
    table = parse_locales(TABLE)
    with pytest.raises(LocaleError, match=r"there is no locale 'atlantis'.*us, west, europe"):
        table.for_map("atlantis", Country("US", "US-PA"))
    with pytest.raises(LocaleError, match="must be a locale name"):
        map_setting({"locale": 5})
    assert table.names() == ("us", "west", "europe", "default")
    with pytest.raises(LocaleError, match="the locales are: none"):
        parse_locales("").named("us")


def test_the_real_table_offers_the_central_european_town() -> None:
    """The setting can put a map in a locale its country does not pick (the Lock Haven
    proof build: central-europe), and the preset follows the locale."""
    from saearth.build.glue import farmglue
    from saearth.build.options import BuildOptions

    table = load_locales()
    loc, why = table.for_map("central-europe", Country("US", "US-PA", "Lock Haven"))
    assert loc is not None and why == "the map setting; automatic would be us"
    temperate = gbiome.load_biomes().named("temperate")
    assert farmglue.preset_for(BuildOptions(), temperate, loc) == (
        "eu-central-town",
        "the central-europe locale's preset",
    )


# --------------------------------------------------------------------------------------
# Setting it: set_build_switches, the build check
# --------------------------------------------------------------------------------------


def test_set_biome_and_locale(ctx: EngineContext, library: Library, country: Any) -> None:
    entry = _map(library)
    before = library.open_map(entry.map_id).recipe.to_dict()
    found = REGISTRY.call(ctx, "check_build", {"map_id": entry.map_id})["switches"]
    assert (found["biome"], found["locale"]) == ("", "")
    out = REGISTRY.call(
        ctx,
        "set_build_switches",
        {"map_id": entry.map_id, "biome": "boreal", "locale": "central-europe"},
    )
    assert (out["switches"]["biome"], out["switches"]["locale"]) == ("boreal", "central-europe")
    settings = library.open_map(entry.map_id).recipe.settings
    assert settings["biome"] == "boreal" and settings["locale"] == "central-europe"
    # Leaving one out keeps it; "" goes back to automatic and removes the setting, so
    # the recipe is the one of a map never set (same digest, same build path).
    REGISTRY.call(ctx, "set_build_switches", {"map_id": entry.map_id, "trains": True})
    assert library.open_map(entry.map_id).recipe.settings["locale"] == "central-europe"
    out = REGISTRY.call(
        ctx, "set_build_switches", {"map_id": entry.map_id, "biome": "", "locale": ""}
    )
    assert (out["switches"]["biome"], out["switches"]["locale"]) == ("", "")
    after = library.open_map(entry.map_id).recipe.to_dict()
    assert {k: v for k, v in after["settings"].items() if k != "trains"} == before["settings"]


def test_set_refuses_unknown_names_in_plain_words(ctx: EngineContext, library: Library) -> None:
    entry = _map(library)
    with pytest.raises(EngineError) as caught:
        REGISTRY.call(ctx, "set_build_switches", {"map_id": entry.map_id, "locale": "atlantis"})
    message = caught.value.message
    assert message.startswith('There is no locale "atlantis". The locales are: ')
    assert set(load_locales().names()) <= set(message.rstrip(".").split(": ", 1)[1].split(", "))
    assert "automatic" in caught.value.fix
    with pytest.raises(EngineError, match='There is no biome "jungle"'):
        REGISTRY.call(ctx, "set_build_switches", {"map_id": entry.map_id, "biome": "jungle"})
    assert "locale" not in library.open_map(entry.map_id).recipe.settings


def test_check_stops_a_build_with_an_unknown_setting(
    ctx: EngineContext, library: Library, country: Any
) -> None:
    """A recipe from another version (or edited by hand) naming a locale this version
    does not have: the check says so and the build is refused before it starts."""
    entry = _map(library, settings={"locale": "atlantis", "biome": "jungle"})
    found = runner.check(library, library.open_map(entry.map_id), None)
    item = next(i for i in found["items"] if i["id"] == "biome_locale")
    assert item["state"] == "problem" and item["required"] and not found["ready"]
    assert '"atlantis"' in item["summary"] and '"jungle"' in item["summary"]
    with pytest.raises(EngineError) as caught:
        REGISTRY.call(ctx, "build_map", {"map_id": entry.map_id})
    assert "Biome and locale" in caught.value.why
    good = _map(library, name="Goodville", settings={"locale": "central-europe"})
    found = runner.check(library, library.open_map(good.map_id), None)
    assert not [i for i in found["items"] if i["id"] == "biome_locale"]


# --------------------------------------------------------------------------------------
# Showing it: get_map_biome_and_locale
# --------------------------------------------------------------------------------------


def test_the_function_shows_choices_automatic_and_setting(
    ctx: EngineContext, library: Library, country: Any
) -> None:
    entry = _map(library)
    out = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})
    biome, locale = out["biome"], out["locale"]
    assert [c["name"] for c in biome["choices"]] == list(gbiome.load_biomes().biomes)
    assert [c["name"] for c in locale["choices"]] == list(load_locales().names())
    # Lock Haven's climate class is Dfa: the temperate biome, the default one.
    assert biome["automatic"] == {
        "name": "temperate",
        "why": "from the climate (Dfa)",
        "climate": "Dfa",
    }
    assert biome["setting"] == "" and biome["next_build"] == "temperate"
    assert locale["automatic"]["name"] == "us" and locale["automatic"]["downloaded"]
    assert locale["automatic"]["why"] == "from the country US"
    assert locale["setting"] == "" and locale["next_build"] == "us"
    assert out["building_preset"] == {"name": "ne-us-small-town", "why": "the us locale's preset"}
    # Set through the switches: the next build's locale and preset follow.
    REGISTRY.call(
        ctx,
        "set_build_switches",
        {"map_id": entry.map_id, "locale": "british-isles", "biome": "boreal"},
    )
    out = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})
    assert out["locale"]["setting"] == "british-isles"
    assert out["locale"]["next_build"] == "british-isles"
    assert out["locale"]["chosen_by"] == "the map setting; automatic would be us"
    assert out["locale"]["automatic"]["name"] == "us"  # still shown beside the choice
    assert out["biome"]["setting"] == out["biome"]["next_build"] == "boreal"
    assert out["biome"]["automatic"]["name"] == "temperate"
    assert out["building_preset"]["name"] == "british-isles-town"


def test_the_function_says_when_the_country_is_not_downloaded(
    ctx: EngineContext, library: Library, country: Any
) -> None:
    country["answer"] = None
    entry = _map(library)
    out = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})
    auto = out["locale"]["automatic"]
    assert auto["name"] == "default" and not auto["downloaded"]
    assert auto["why"] == "the country is not downloaded"
    assert auto["country"] is None and auto["region"] is None
    country["answer"] = Country("IE", "IE-M", "Cork")
    auto = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})["locale"][
        "automatic"
    ]
    assert (auto["name"], auto["why"], auto["region"]) == (
        "british-isles",
        "from the country IE",
        "IE-M",
    )


def test_the_function_shows_a_stale_setting(
    ctx: EngineContext, library: Library, country: Any
) -> None:
    entry = _map(library, settings={"locale": "atlantis"})
    out = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})
    assert out["locale"]["setting"] == "atlantis" and '"atlantis"' in out["locale"]["problem"]
    assert out["locale"]["next_build"] == "us"  # what automatic would give; the check stops it
    assert out["biome"]["problem"] == ""


def test_lines_added_to_the_data_files_show_up_without_code(
    ctx: EngineContext,
    library: Library,
    country: Any,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Jobs adding a biome or a locale line need no code change for the app to offer it:
    the tables are read when asked."""
    locales = tmp_path / "locales.txt"
    locales.write_text(
        (DATA / "locales" / "locales.txt").read_text(encoding="utf-8")
        + "\nlocale added-by-test countries=ZZ preset=ne-us-small-town\n",
        encoding="utf-8",
    )
    biomes = tmp_path / "biomes.txt"
    biomes.write_text(
        (DATA / "biomes" / "biomes.txt").read_text(encoding="utf-8")
        + "\nbiome added-by-test climates=EF preset=ne-us-small-town tested=no\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(glocales.ENV_LOCALES_FILE, str(locales))
    monkeypatch.setenv(gbiome.ENV_BIOMES_FILE, str(biomes))
    entry = _map(library)
    out = REGISTRY.call(ctx, "get_map_biome_and_locale", {"map_id": entry.map_id})
    assert "added-by-test" in [c["name"] for c in out["locale"]["choices"]]
    assert "added-by-test" in [c["name"] for c in out["biome"]["choices"]]
    out = REGISTRY.call(
        ctx,
        "set_build_switches",
        {"map_id": entry.map_id, "locale": "added-by-test", "biome": "added-by-test"},
    )
    assert (out["switches"]["locale"], out["switches"]["biome"]) == (
        "added-by-test",
        "added-by-test",
    )
    assert mapstyle.setting_problems(library.open_map(entry.map_id).recipe.settings) == {}


def test_front_doors_name_the_function() -> None:
    from saearth.cli.main import _build_parser as build_parser
    from saearth.mcp.toolnames import TOOL_NAMES

    assert "get_map_biome_and_locale" in TOOL_NAMES
    assert REGISTRY.get("get_map_biome_and_locale").read_only
    args = build_parser().parse_args(
        ["switches", "lock-haven-pa", "--locale", "central-europe", "--biome", ""]
    )
    assert (args.locale, args.biome) == ("central-europe", "")
    assert build_parser().parse_args(["biome-locale", "lock-haven-pa"]).map_id == "lock-haven-pa"
