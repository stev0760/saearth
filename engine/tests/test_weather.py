"""Weather: the recipe setting's reader, the profiles file, the climate rule on the
bundled grid (real coordinates, made-up names), and the engine functions."""

from __future__ import annotations

import json
from typing import Any

import pytest

from saearth.api import REGISTRY, EngineContext, EngineError
from saearth.cli.main import EXIT_OK, main
from saearth.library import Library
from saearth.model import weather as w


def call(ctx: EngineContext, function: str, **params: Any) -> Any:
    return REGISTRY.call(ctx, function, params)


# --- the setting -----------------------------------------------------------------------


def test_mix_is_normalised_in_kind_order_and_unknown_keys_are_ignored() -> None:
    mix = w.normalise_mix({"rain": 1, "sunny": 3, "hail": 99})
    assert list(mix) == list(w.WEATHER_KINDS)
    assert mix["sunny"] == 0.75 and mix["rain"] == 0.25 and mix["fog"] == 0.0


@pytest.mark.parametrize(
    "bad",
    [{"sunny": -1}, {"sunny": 0}, {}, {"sunny": True}, {"sunny": "5"}, {"sunny": float("nan")}],
)
def test_unusable_mixes_are_refused(bad: dict[str, Any]) -> None:
    with pytest.raises(w.WeatherError):
        w.normalise_mix(bad)


def test_setting_mix_wins_over_profile_and_profile_alone_means_its_shares() -> None:
    table = w.load_weather_table()
    got = w.read_weather_setting(
        {"weather": {"profile": "desert", "mix": {"sunny": 1, "cloudy": 1}}}, table
    )
    assert got is not None and got.profile == "desert" and got.mix["sunny"] == 0.5
    alone = w.read_weather_setting({"weather": {"profile": "maritime"}}, table)
    maritime = table.profile("maritime")
    assert alone is not None and maritime is not None and alone.mix == maritime.mix
    assert w.read_weather_setting({}, table) is None
    with pytest.raises(w.WeatherError):
        w.read_weather_setting({"weather": {"profile": "no_such_thing"}}, table)
    assert w.weather_setting({"weather": "sunny"}, table) is None


def test_missing_or_bad_setting_means_the_rule_default_for_the_place() -> None:
    # Made-up name, real coordinates: a small Pennsylvania valley town (Dfa).
    valley_town = (41.1378, -77.4508)
    default = w.map_weather({}, *valley_town)
    assert default.source == "default" and default.profile == "continental"
    assert default.mix["sunny"] >= 0.5  # the owner: sunny days, definitely
    broken = w.map_weather({"weather": {"mix": {"sunny": -5}}}, *valley_town)
    assert broken == default
    set_ = w.map_weather({"weather": {"profile": "always_sunny"}}, *valley_town)
    assert set_.source == "recipe" and set_.always_sunny


def test_description_is_one_plain_line() -> None:
    table = w.load_weather_table()
    for p in table.profiles:
        text = w.describe_mix(p.mix)
        assert text.endswith(".") and "\n" not in text and text[0].isupper()
    assert w.describe_mix({"sunny": 1.0}) == "Always sunny: no other weather."
    assert w.describe_mix(w.normalise_mix({"sunny": 6, "rain": 3, "fog": 0.5})).startswith(
        "Sunny about 6 in 10 game hours, rain 3 in 10; fog now and then"
    )


# --- the profiles file -------------------------------------------------------------------


def test_profiles_file_names_only_known_profiles_and_covers_every_class() -> None:
    table = w.load_weather_table()
    ids = [p.id for p in table.profiles]
    assert ids[:2] == ["temperate", "maritime"] and "always_sunny" in ids
    legend = w._legend(w.default_weather_dir() / w.LEGEND_FILE)  # type: ignore[operator]
    assert set(legend.values()) == set(table.climates)
    for p in table.profiles:
        assert p.mix["sunny"] >= 0.3, p.id  # GTA first: every profile keeps sunny days


def test_profiles_file_errors_are_plain() -> None:
    with pytest.raises(w.WeatherError, match="unknown profile"):
        w.parse_weather_table("profile a sunny=1\nclimate Cfb b\nfallback 90 a\n")
    with pytest.raises(w.WeatherError, match="latitude 90"):
        w.parse_weather_table("profile a sunny=1\nfallback 40 a\n")
    with pytest.raises(w.WeatherError, match="unknown field"):
        w.parse_weather_table("profile a sunny=1 hail=2\nfallback 90 a\n")


# --- the climate rule (real coordinates, made-up names) ----------------------------------

PLACES = [
    ("valley town, eastern US", 41.1378, -77.4508, "continental", "Dfa"),
    ("desert city, southwest US", 33.45, -112.07, "desert", "BWh"),
    ("harbour town, south Ireland", 51.90, -8.47, "maritime", "Cfb"),
    ("river town, west Germany", 50.15, 7.17, "temperate", "Cfb"),
    ("mining town, north Sweden", 67.85, 20.22, "northern", "Dfc"),
    ("equator city-state", 1.35, 103.80, "tropical", "Af"),
    ("coast city, California", 34.05, -118.25, "mediterranean", "Csa"),
    ("capital, Arabian peninsula", 24.70, 46.70, "desert", "BWh"),
]


@pytest.mark.parametrize(("label", "lat", "lon", "profile", "koppen"), PLACES)
def test_rule_picks_a_profile_by_climate(
    label: str, lat: float, lon: float, profile: str, koppen: str
) -> None:
    guess = w.suggest_profile(lat, lon)
    assert (guess.profile, guess.koppen, guess.method) == (profile, koppen, "grid"), label
    assert guess.reason


def test_coast_splits_oceanic_climates() -> None:
    harbour = w.suggest_profile(51.90, -8.47)
    inland = w.suggest_profile(50.15, 7.17)
    assert harbour.near_sea and not inland.near_sea
    assert harbour.koppen == inland.koppen == "Cfb"


def test_open_sea_falls_back_to_a_rough_estimate_and_elevation_counts_there() -> None:
    mid_pacific = w.suggest_profile(0.0, -140.0)
    assert mid_pacific.method == "estimate" and mid_pacific.koppen is None
    assert mid_pacific.profile == "tropical"
    assert w.suggest_profile(50.0, -30.0).profile == "maritime"  # North Atlantic
    assert w.suggest_profile(0.0, -140.0, 3000.0).profile == "northern"


def test_rule_is_deterministic_and_takes_the_antimeridian() -> None:
    a = w.suggest_profile(-17.7, 178.0)  # Fiji side
    b = w.suggest_profile(-17.7, 178.0)
    assert a == b
    assert w.suggest_profile(65.0, -180.0).profile in {
        p.id for p in w.load_weather_table().profiles
    }
    with pytest.raises(w.WeatherError):
        w.suggest_profile(95.0, 0.0)


# --- engine functions --------------------------------------------------------------------


def test_profiles_and_suggestion_functions(ctx: EngineContext) -> None:
    out = call(ctx, "list_weather_profiles")
    assert out["kinds"] == list(w.WEATHER_KINDS)
    assert out["profiles"][0]["description"] and "sunny" in out["test_run_note"]
    s = call(ctx, "suggest_weather", lat=33.45, lon=-112.07)
    assert s["suggested"]["profile"] == "desert" and s["profile"]["mix"]["sandstorm"] > 0
    assert "CC BY 4.0" in s["credit"]


def test_map_weather_set_custom_and_back_to_default(ctx: EngineContext, library: Library) -> None:
    made = call(ctx, "create_map", name="Harbour", lat=51.90, lon=-8.47)
    assert made["recipe"]["ring_km"] == 20.0 and "weather" not in made["recipe"]["settings"]
    mid = made["map_id"]
    got = call(ctx, "get_map_weather", map_id=mid)
    assert got["weather"]["source"] == "default" and got["weather"]["profile"] == "maritime"

    out = call(ctx, "set_map_weather", map_id=mid, profile="mediterranean")
    assert out["weather"]["source"] == "recipe" and out["weather"]["label"] == "Mediterranean"
    recipe = json.loads(library.open_map(mid).recipe_path.read_text(encoding="utf-8"))
    assert recipe["settings"]["weather"]["profile"] == "mediterranean"
    assert set(recipe["settings"]["weather"]["mix"]) == set(w.WEATHER_KINDS)

    out = call(ctx, "set_map_weather", map_id=mid, mix={"sunny": 80, "rain": 20})
    assert out["weather"]["profile"] == "custom" and out["weather"]["label"] == "Custom"
    assert out["weather"]["mix"]["sunny"] == 0.8

    with pytest.raises(EngineError, match="unknown weather profile"):
        call(ctx, "set_map_weather", map_id=mid, profile="hail")
    with pytest.raises(EngineError, match="above 0"):
        call(ctx, "set_map_weather", map_id=mid, mix={"sunny": 0})

    out = call(ctx, "set_map_weather", map_id=mid, use_default=True)
    assert out["weather"]["source"] == "default" and out["setting"] is None


def test_create_map_takes_the_wizard_weather(ctx: EngineContext) -> None:
    made = call(
        ctx, "create_map", name="Valley", lat=41.1378, lon=-77.4508, weather_profile="temperate"
    )
    assert made["recipe"]["settings"]["weather"]["profile"] == "temperate"


def test_cli_weather_suggest(capsys: pytest.CaptureFixture[str], library: Library) -> None:
    assert main(["--library", str(library.root), "weather", "suggest", "67.85", "20.22"]) == 0
    assert EXIT_OK == 0
    assert json.loads(capsys.readouterr().out)["suggested"]["profile"] == "northern"


def test_describe_weather_mix(ctx: EngineContext) -> None:
    out = call(ctx, "describe_weather_mix", mix={"sunny": 9, "fog": 1})
    assert out["mix"]["sunny"] == 0.9
    assert out["description"] == "Sunny about 9 in 10 game hours, fog 1 in 10."


def test_build_uses_weather_flag_matches_the_build() -> None:
    """Guard: the app says builds ignore the weather while BUILD_USES_WEATHER is False.
    The change that makes saearth.build read the setting must flip the flag."""
    from pathlib import Path

    import saearth.build as build

    root = Path(build.__file__).parent
    reads = any(
        "map_weather" in p.read_text(encoding="utf-8")
        or "model.weather" in p.read_text(encoding="utf-8")
        for p in root.rglob("*.py")
    )
    assert reads == w.BUILD_USES_WEATHER
