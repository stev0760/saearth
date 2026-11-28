"""Weather: the named profiles, the default by rule for a place, and a map's weather
setting (``settings.weather`` in its recipe; shape and reader in
``saearth.model.weather``). Test runs stay forced sunny whatever the setting says."""

from __future__ import annotations

from typing import Any

from saearth.api.registry import INVALID_INPUT, EngineContext, EngineError, engine_function
from saearth.library import MapEntry, Recipe
from saearth.model import weather as w

TEST_RUN_NOTE = "Test runs are always sunny, whatever is chosen here."
BUILD_NOTE = (
    "Builds do not use the weather yet: the choice is kept with the map and takes effect "
    "once the game side reads it."
)


def build_note() -> str:
    return "" if w.BUILD_USES_WEATHER else BUILD_NOTE


CREDIT = "Climate classes: Beck et al. (2023), Koeppen-Geiger maps 1991-2020, CC BY 4.0."


def _table() -> w.WeatherTable:
    try:
        return w.load_weather_table()
    except (OSError, w.WeatherError) as exc:
        raise EngineError(
            INVALID_INPUT,
            "The weather profiles cannot be read",
            why="The data folder of SAndbox Earth is missing or damaged.",
            fix="Reinstall SAndbox Earth.",
            detail=str(exc),
        ) from exc


def _suggest(lat: float, lon: float, elevation_m: float | None) -> w.ClimateGuess:
    try:
        return w.suggest_profile(lat, lon, elevation_m, table=_table())
    except w.WeatherError as exc:
        raise EngineError(INVALID_INPUT, str(exc)) from exc
    except OSError as exc:
        raise EngineError(
            INVALID_INPUT,
            "The climate map cannot be read",
            why="The data folder of SAndbox Earth is missing or damaged.",
            fix="Reinstall SAndbox Earth.",
            detail=str(exc),
        ) from exc


def weather_value(profile: str | None, mix: dict[str, Any] | None) -> dict[str, Any]:
    """The recipe value for a profile and/or a mix, validated: a profile alone stores
    its shares (in percent), a mix alone is ``custom``. Raises EngineError."""
    table = _table()
    if profile is None and mix is None:
        raise EngineError(INVALID_INPUT, "give a weather profile, a mix, or both")
    if profile is not None and profile != w.CUSTOM_PROFILE and table.profile(profile) is None:
        known = [p.id for p in table.profiles]
        raise EngineError(INVALID_INPUT, f"unknown weather profile {profile!r}; known: {known}")
    if mix is None:
        chosen = table.profile(profile or "")
        if chosen is None:
            raise EngineError(INVALID_INPUT, "a custom weather profile needs a mix")
        shares = chosen.mix
    else:
        try:
            shares = w.normalise_mix(mix)
        except w.WeatherError as exc:
            raise EngineError(INVALID_INPUT, str(exc)) from exc
    return {
        "profile": profile or w.CUSTOM_PROFILE,
        "mix": {k: round(v * 100, 1) for k, v in shares.items()},
    }


@engine_function(read_only=True)
def list_weather_profiles(ctx: EngineContext) -> dict[str, Any]:
    """The named weather profiles a map can use (Temperate, Maritime, Mediterranean,
    Continental, Northern, Semi-arid, Desert, Tropical, Always sunny): each with its
    shares of sunny, cloudy, rain, fog, storm (thunderstorm) and sandstorm, a note on
    the climates it suits and a one-line description of what the player sees. Also the
    weather kinds in order."""
    del ctx
    table = _table()
    return {
        "kinds": list(w.WEATHER_KINDS),
        "kind_labels": dict(w.KIND_LABELS),
        "profiles": [p.to_json() for p in table.profiles],
        "test_run_note": TEST_RUN_NOTE,
        "build_note": build_note(),
        "credit": CREDIT,
    }


@engine_function(read_only=True)
def suggest_weather(
    ctx: EngineContext, lat: float, lon: float, elevation_m: float | None = None
) -> dict[str, Any]:
    """The weather profile the rule picks for a place (WGS84 lat, lon; elevation in
    metres if known): the place's Koeppen-Geiger climate class from the bundled grid
    (Beck et al. 2023, 1991-2020, 0.1 degree), the coastal variant when the open sea is
    near, and a rough estimate by latitude where the grid has no land. Offline and
    deterministic. Returns the profile with its shares and description and why it was
    picked."""
    del ctx
    guess = _suggest(lat, lon, elevation_m)
    chosen = _table().profile(guess.profile)
    return {
        "suggested": guess.to_json(),
        "profile": chosen.to_json() if chosen is not None else None,
        "credit": CREDIT,
    }


def map_weather_doc(entry: MapEntry) -> dict[str, Any]:
    table = _table()
    lat, lon = entry.recipe.center
    guess = _suggest(lat, lon, None)
    problem = ""
    try:
        current = w.read_weather_setting(entry.recipe.settings, table)
    except w.WeatherError as exc:
        current = None
        problem = f"The map's weather setting is not usable ({exc}); the default applies."
    effective = current or w.map_weather({}, lat, lon, table=table)
    label = table.profile(effective.profile)
    return {
        "map_id": entry.map_id,
        "center": [lat, lon],
        "weather": effective.to_json() | {"label": label.label if label is not None else "Custom"},
        "setting": entry.recipe.settings.get(w.SETTING),
        "suggested": guess.to_json(),
        "problem": problem,
        "test_run_note": TEST_RUN_NOTE,
        "build_note": build_note(),
    }


@engine_function(read_only=True)
def get_map_weather(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """A map's weather: the shares in effect (its recipe setting, else the default the
    rule picks for its centre: source "recipe" or "default") with a one-line
    description, the raw setting, the rule's suggestion and why, and a problem note
    when the setting is there but not usable."""
    return map_weather_doc(ctx.library.open_map(map_id))


@engine_function(idempotent=True)
def set_map_weather(
    ctx: EngineContext,
    map_id: str,
    profile: str | None = None,
    mix: dict[str, float] | None = None,
    use_default: bool = False,
) -> dict[str, Any]:
    """Set a map's weather (kept in its recipe, shared with it; takes effect at the
    next build): a named profile (list_weather_profiles), or a mix of shares
    {"sunny", "cloudy", "rain", "fog", "storm", "sandstorm"} (non-negative numbers,
    scaled to sum to 1; profile then labels it, "custom" when left out). use_default
    true removes the setting, so the rule's pick for the place applies."""
    entry = ctx.library.open_map(map_id)
    doc = entry.recipe.to_dict()
    settings = dict(doc.get("settings") or {})
    if use_default:
        if profile is not None or mix is not None:
            raise EngineError(INVALID_INPUT, "use_default takes no profile or mix")
        settings.pop(w.SETTING, None)
    else:
        settings[w.SETTING] = weather_value(profile, mix)
    doc["settings"] = settings
    Recipe.from_dict(doc).save(entry.recipe_path)
    return map_weather_doc(ctx.library.open_map(map_id))


@engine_function(read_only=True)
def describe_weather_mix(ctx: EngineContext, mix: dict[str, float]) -> dict[str, Any]:
    """The one-line description of a weather mix (shares of sunny, cloudy, rain, fog,
    storm, sandstorm; scaled to sum to 1) and the shares themselves, as the app shows
    them while sliders move. Changes nothing."""
    del ctx
    try:
        shares = w.normalise_mix(mix)
    except w.WeatherError as exc:
        raise EngineError(INVALID_INPUT, str(exc)) from exc
    return {
        "mix": {k: round(v, 4) for k, v in shares.items()},
        "description": w.describe_mix(shares),
    }
