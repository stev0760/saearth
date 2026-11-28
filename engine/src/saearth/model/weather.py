"""The weather of a map: the recipe setting, the named profiles and the default by rule
from the place's climate.

The recipe setting (``settings.weather``), read by the build and written by the app:

    {"profile": "<id>", "mix": {"sunny": n, "cloudy": n, "rain": n, "fog": n,
                                "storm": n, "sandstorm": n}}

``mix`` values are non-negative numbers, relative weights that the reader scales to sum
to 1 (``storm`` is a thunderstorm; ``sandstorm`` suits dry places). Unknown keys are
ignored and a missing kind counts 0. When ``mix`` is present it wins and ``profile`` is
only its label (``custom`` for a mix the user set by hand); a known ``profile`` without
``mix`` means that profile's shares. A missing or unusable setting means the default for
the place: the profile the climate rule picks for the map's centre
(``suggest_profile``). Test runs stay forced sunny whatever the setting says (the
runtime plugin's test mode), so this is for players only.

The game-side reader: ``map_weather(recipe.settings, *recipe.center)`` returns a
``Weather`` with the normalised shares in ``WEATHER_KINDS`` order.

The profiles and the climate rule live in ``data/weather/profiles.txt``
(``SAEARTH_WEATHER_DIR`` overrides the folder), so profiles and regions are added
without code. The climate class comes from the bundled Koeppen-Geiger grid of Beck et
al. (2023), 1991-2020, 0.1 degree, CC BY 4.0 (``data/weather/README.md``,
``docs/decisions/0012-weather-climate-grid.md``). Everything here is offline and
deterministic: the same point gives the same answer.
"""

from __future__ import annotations

import functools
import math
import os
import re
import shlex
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "BUILD_USES_WEATHER",
    "CUSTOM_PROFILE",
    "ENV_WEATHER_DIR",
    "SETTING",
    "WEATHER_KINDS",
    "ClimateGuess",
    "Profile",
    "Weather",
    "WeatherError",
    "WeatherTable",
    "default_weather_dir",
    "describe_mix",
    "koppen_class",
    "load_weather_table",
    "map_weather",
    "normalise_mix",
    "parse_weather_table",
    "read_weather_setting",
    "suggest_profile",
    "weather_setting",
]

SETTING = "weather"
"""The recipe settings key."""
BUILD_USES_WEATHER = True
"""Whether the map build writes this setting into the game yet. Set to True by the
change that makes the build (``saearth.build``) read it; while False the app says that
the setting is kept for later."""
WEATHER_KINDS = ("sunny", "cloudy", "rain", "fog", "storm", "sandstorm")
"""The kinds of weather a mix shares out, in this order everywhere."""
CUSTOM_PROFILE = "custom"
"""The profile id of a mix set by hand."""
ENV_WEATHER_DIR = "SAEARTH_WEATHER_DIR"
PROFILES_FILE = "profiles.txt"
GRID_FILE = "koppen-geiger-1991-2020-0p1.tif"
LEGEND_FILE = "koppen-geiger-legend.txt"

KIND_LABELS = {
    "sunny": "Sunny",
    "cloudy": "Cloudy",
    "rain": "Rain",
    "fog": "Fog",
    "storm": "Thunderstorms",
    "sandstorm": "Sandstorms",
}
_PROFILE_ID = re.compile(r"[a-z][a-z0-9_]{0,39}")
_KM_PER_DEG = 111.32


class WeatherError(ValueError):
    """A weather setting or the profiles file is not valid."""


# --------------------------------------------------------------------------------------
# Mixes
# --------------------------------------------------------------------------------------


def normalise_mix(raw: object) -> dict[str, float]:
    """The shares of a mix, scaled to sum to 1, every kind present in
    ``WEATHER_KINDS`` order. Unknown keys are ignored. Raises ``WeatherError`` for a
    value that is not a finite non-negative number, or when nothing is above 0."""
    if not isinstance(raw, Mapping):
        raise WeatherError("the weather mix must be an object of kind: share")
    values: dict[str, float] = {}
    for kind in WEATHER_KINDS:
        value = raw.get(kind, 0)
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise WeatherError(f"the share of {kind} must be a number")
        if not math.isfinite(value) or value < 0:
            raise WeatherError(f"the share of {kind} must be 0 or more")
        values[kind] = float(value)
    total = sum(values.values())
    if total <= 0:
        raise WeatherError("at least one kind of weather needs a share above 0")
    return {kind: values[kind] / total for kind in WEATHER_KINDS}


def describe_mix(mix: Mapping[str, float]) -> str:
    """One plain line of what the player will see, from normalised shares: "Sunny
    about 5 in 10 game hours, cloudy 3 in 10, rain 1 in 10; fog and thunderstorms now
    and then." The game changes its weather on the hour of the game clock."""
    shares = sorted(
        ((float(mix.get(k, 0.0)), k) for k in WEATHER_KINDS if mix.get(k, 0.0) > 0),
        key=lambda item: (-item[0], WEATHER_KINDS.index(item[1])),
    )
    if not shares:
        return ""
    top, top_kind = shares[0]
    if top >= 0.995:
        return f"Always {KIND_LABELS[top_kind].lower()}: no other weather."
    often: list[str] = []
    rare: list[str] = []
    for share, kind in shares:
        tenths = round(share * 10)
        if share >= 0.075:  # below that "1 in 10" would overstate it
            often.append(f"{KIND_LABELS[kind].lower()} {tenths} in 10")
        else:
            rare.append(KIND_LABELS[kind].lower())
    if often:
        first = often[0].split(" ", 1)
        often[0] = f"{first[0].capitalize()} about {first[1]} game hours"
    text = ", ".join(often)
    if rare:
        names = rare[0] if len(rare) == 1 else ", ".join(rare[:-1]) + " and " + rare[-1]
        text = f"{text}; {names} now and then" if text else f"{names.capitalize()} now and then"
    return text + "."


# --------------------------------------------------------------------------------------
# The profiles file
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Profile:
    id: str
    label: str
    mix: dict[str, float]
    """Normalised shares, ``WEATHER_KINDS`` order."""
    note: str = ""

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "mix": {k: round(v, 4) for k, v in self.mix.items()},
            "note": self.note,
            "description": describe_mix(self.mix),
        }


@dataclass(frozen=True)
class WeatherTable:
    name: str
    profiles: tuple[Profile, ...]
    climates: dict[str, tuple[str, str | None]]
    """Koeppen-Geiger symbol -> (profile id, profile id near the coast or None)."""
    coast_km: float
    land_search_km: float
    highland_m: float
    fallbacks: tuple[tuple[float, str], ...]
    """(largest absolute latitude, profile id), first match wins."""

    def profile(self, profile_id: str) -> Profile | None:
        return next((p for p in self.profiles if p.id == profile_id), None)


def _fields(tokens: Sequence[str], where: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for tok in tokens:
        key, sep, value = tok.partition("=")
        if not sep or not key:
            raise WeatherError(f"{where}: expected key=value, found {tok!r}")
        if key in out:
            raise WeatherError(f"{where}: {key} given twice")
        out[key] = value
    return out


def _number(text: str, where: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise WeatherError(f"{where}: {text!r} is not a number") from None
    if not math.isfinite(value):
        raise WeatherError(f"{where}: {text!r} is not a number")
    return value


def parse_weather_table(text: str, name: str = "profiles") -> WeatherTable:
    """Parse a profiles file (format: ``data/weather/README.md``)."""
    profiles: dict[str, Profile] = {}
    climates: dict[str, tuple[str, str | None]] = {}
    numbers = {"coast_km": 30.0, "land_search_km": 50.0, "highland_m": 2500.0}
    fallbacks: list[tuple[float, str]] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        where = f"{name}:{line_no}"
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError as exc:
            raise WeatherError(f"{where}: {exc}") from None
        if not tokens:
            continue
        head, rest = tokens[0], tokens[1:]
        if head == "profile":
            if not rest or not _PROFILE_ID.fullmatch(rest[0]) or rest[0] == CUSTOM_PROFILE:
                raise WeatherError(f"{where}: profile needs an id ([a-z][a-z0-9_]*)")
            pid = rest[0]
            if pid in profiles:
                raise WeatherError(f"{where}: profile {pid!r} defined twice")
            fields = _fields(rest[1:], where)
            label = fields.pop("label", pid)
            note = fields.pop("note", "")
            unknown = sorted(set(fields) - set(WEATHER_KINDS))
            if unknown:
                raise WeatherError(f"{where}: unknown field(s) {unknown}")
            raw = {k: _number(v, where) for k, v in fields.items()}
            try:
                mix = normalise_mix(raw)
            except WeatherError as exc:
                raise WeatherError(f"{where}: {exc}") from None
            profiles[pid] = Profile(pid, label, mix, note)
        elif head == "climate":
            if len(rest) < 2:
                raise WeatherError(f"{where}: climate <class> <profile> [coast=<profile>]")
            fields = _fields(rest[2:], where)
            coast = fields.pop("coast", None)
            if fields:
                raise WeatherError(f"{where}: unknown field(s) {sorted(fields)}")
            climates[rest[0]] = (rest[1], coast)
        elif head in numbers:
            if len(rest) != 1:
                raise WeatherError(f"{where}: {head} takes one number")
            numbers[head] = _number(rest[0], where)
        elif head == "fallback":
            if len(rest) != 2:
                raise WeatherError(f"{where}: fallback <largest |latitude|> <profile>")
            fallbacks.append((_number(rest[0], where), rest[1]))
        else:
            raise WeatherError(f"{where}: unknown line {head!r}")
    if not profiles:
        raise WeatherError(f"{name}: no profiles defined")
    named = [p for c in climates.values() for p in c if p is not None]
    named += [p for _, p in fallbacks]
    missing = sorted({p for p in named if p not in profiles})
    if missing:
        raise WeatherError(f"{name}: unknown profile(s) {missing}")
    if not fallbacks or max(lat for lat, _ in fallbacks) < 90:
        raise WeatherError(f"{name}: the fallbacks must reach latitude 90")
    return WeatherTable(
        name,
        tuple(profiles.values()),
        climates,
        numbers["coast_km"],
        numbers["land_search_km"],
        numbers["highland_m"],
        tuple(fallbacks),
    )


def default_weather_dir() -> Path | None:
    """``SAEARTH_WEATHER_DIR`` if set, else ``data/weather`` of the source checkout."""
    env = os.environ.get(ENV_WEATHER_DIR)
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[4] / "data" / "weather"
    return repo if repo.is_dir() else None


def _directory(directory: Path | None) -> Path:
    base = directory or default_weather_dir()
    if base is None:
        raise WeatherError(f"no weather folder found (set {ENV_WEATHER_DIR})")
    return base


@functools.cache
def _load_table(path: Path) -> WeatherTable:
    return parse_weather_table(path.read_text(encoding="utf-8"), path.stem)


def load_weather_table(directory: Path | None = None) -> WeatherTable:
    """The profiles file of ``directory`` (default: ``default_weather_dir``)."""
    return _load_table(_directory(directory) / PROFILES_FILE)


# --------------------------------------------------------------------------------------
# The climate grid
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Grid:
    codes: Any  # numpy uint8 array, rows from 90 N down, columns from 180 W east
    west: float
    north: float
    step: float
    symbols: dict[int, str]


def _legend(path: Path) -> dict[int, str]:
    symbols: dict[int, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"\s*(\d+):\s+([A-Z][A-Za-z]{1,2})\s", line)
        if m:
            symbols[int(m.group(1))] = m.group(2)
    return symbols


@functools.cache
def _load_grid(directory: Path) -> _Grid:
    # Imported here so reading a recipe setting never needs the raster library.
    import rasterio

    with rasterio.open(directory / GRID_FILE) as src:
        codes = src.read(1)
        t = src.transform
        if abs(t.a + t.e) > 1e-9 or t.b or t.d:
            raise WeatherError(f"{GRID_FILE}: expected a plain latitude-longitude grid")
        return _Grid(codes, float(t.c), float(t.f), float(t.a), _legend(directory / LEGEND_FILE))


def _cell(grid: _Grid, lat: float, lon: float) -> tuple[int, int]:
    rows, cols = grid.codes.shape
    row = min(max(math.floor((grid.north - lat) / grid.step), 0), rows - 1)
    col = math.floor((lon - grid.west) / grid.step) % cols
    return row, col


def _cell_km(grid: _Grid, lat: float, lon: float, row: int, col: int) -> float:
    """Distance from the point to a cell's centre, flat-earth (good to a few % here)."""
    clat = grid.north - (row + 0.5) * grid.step
    clon = grid.west + (col + 0.5) * grid.step
    dlon = (clon - lon + 180.0) % 360.0 - 180.0
    return _KM_PER_DEG * math.hypot(clat - lat, dlon * math.cos(math.radians(lat)))


def _cells_within(grid: _Grid, lat: float, lon: float, km: float) -> list[tuple[float, int, int]]:
    """Cells whose centre is within ``km`` of the point, nearest first (ties by row,
    column: deterministic)."""
    rows, cols = grid.codes.shape
    row0, col0 = _cell(grid, lat, lon)
    dr = math.ceil(km / (_KM_PER_DEG * grid.step)) + 1
    cos = max(math.cos(math.radians(lat)), 0.05)
    dc = min(math.ceil(km / (_KM_PER_DEG * grid.step * cos)) + 1, cols // 2)
    out = []
    for row in range(max(row0 - dr, 0), min(row0 + dr, rows - 1) + 1):
        for k in range(-dc, dc + 1):
            col = (col0 + k) % cols
            d = _cell_km(grid, lat, lon, row, col)
            if d <= km or (row == row0 and col == col0):
                out.append((d, row, col))
    out.sort()
    return out


def koppen_class(lat: float, lon: float, directory: Path | None = None) -> str | None:
    """The Koeppen-Geiger symbol of the grid cell at the point (None over the sea)."""
    grid = _load_grid(_directory(directory))
    row, col = _cell(grid, lat, lon)
    return grid.symbols.get(int(grid.codes[row, col]))


@dataclass(frozen=True)
class ClimateGuess:
    profile: str
    koppen: str | None
    """The climate class used, or None when the estimate by latitude was used."""
    near_sea: bool
    method: str
    """``grid`` (the cell at the place), ``nearest_land`` (the place's cell is sea; the
    nearest land cell within ``land_search_km``) or ``estimate`` (no land near: by
    latitude and elevation)."""
    reason: str

    def to_json(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "koppen": self.koppen,
            "near_sea": self.near_sea,
            "method": self.method,
            "reason": self.reason,
        }


def suggest_profile(
    lat: float,
    lon: float,
    elevation_m: float | None = None,
    *,
    table: WeatherTable | None = None,
    directory: Path | None = None,
) -> ClimateGuess:
    """The profile the rule picks for a place: its Koeppen-Geiger class from the
    bundled grid (or the nearest land cell when the point is on a sea cell), through
    the file's ``climate`` table, with the coastal profile when open sea is within
    ``coast_km``. With no land near (open sea, a small island the grid does not have),
    a rough estimate by latitude, and "northern" at or above ``highland_m`` when the
    elevation is given. Deterministic and offline."""
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise WeatherError("latitude must be -90..90 and longitude -180..180")
    base = _directory(directory)
    table = table or load_weather_table(base)
    grid = _load_grid(base)
    row, col = _cell(grid, lat, lon)
    symbol = grid.symbols.get(int(grid.codes[row, col]))
    method = "grid"
    if symbol is None:
        for _, r, c in _cells_within(grid, lat, lon, table.land_search_km):
            symbol = grid.symbols.get(int(grid.codes[r, c]))
            if symbol is not None:
                method = "nearest_land"
                break
    if symbol is None or symbol not in table.climates:
        if elevation_m is not None and elevation_m >= table.highland_m:
            pid = next((p for _, p in table.fallbacks if p == "northern"), table.fallbacks[-1][1])
            reason = f"no climate class here; high ground ({elevation_m:.0f} m)"
        else:
            pid = next(p for limit, p in table.fallbacks if abs(lat) <= limit)
            reason = f"no climate class here; a rough estimate from the latitude ({lat:.1f})"
        return ClimateGuess(pid, None, True, "estimate", reason)
    near_sea = any(
        grid.codes[r, c] == 0 for _, r, c in _cells_within(grid, lat, lon, table.coast_km)
    )
    inland, coast = table.climates[symbol]
    pid = coast if near_sea and coast is not None else inland
    where = "the nearest land" if method == "nearest_land" else "this place"
    sea = f", open sea within {table.coast_km:g} km" if near_sea else ""
    reason = f"climate class {symbol} at {where}{sea}"
    return ClimateGuess(pid, symbol, near_sea, method, reason)


# --------------------------------------------------------------------------------------
# The recipe setting
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Weather:
    profile: str
    mix: dict[str, float]
    """Normalised shares, ``WEATHER_KINDS`` order."""
    source: str
    """``recipe`` (the map's setting) or ``default`` (the rule's pick for the place)."""

    @property
    def always_sunny(self) -> bool:
        return self.mix["sunny"] >= 0.9999

    def to_json(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "mix": {k: round(v, 4) for k, v in self.mix.items()},
            "source": self.source,
            "description": describe_mix(self.mix),
        }


def read_weather_setting(settings: object, table: WeatherTable | None = None) -> Weather | None:
    """The map's weather setting, strictly: None when there is none, ``WeatherError``
    when it is there but not usable (the app reports that). ``table`` resolves a
    profile given without a mix (default: the bundled profiles)."""
    raw = settings.get(SETTING) if isinstance(settings, Mapping) else None
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise WeatherError("the weather setting must be an object with profile and mix")
    profile = raw.get("profile", CUSTOM_PROFILE)
    if not isinstance(profile, str) or not (
        profile == CUSTOM_PROFILE or _PROFILE_ID.fullmatch(profile)
    ):
        raise WeatherError("the weather profile must be a profile id")
    if raw.get("mix") is not None:
        return Weather(profile, normalise_mix(raw["mix"]), "recipe")
    known = (table or load_weather_table()).profile(profile)
    if known is None:
        raise WeatherError(f"unknown weather profile {profile!r} and no mix given")
    return Weather(profile, dict(known.mix), "recipe")


def weather_setting(settings: object, table: WeatherTable | None = None) -> Weather | None:
    """The map's weather setting, leniently: None when there is none or it is not
    usable (the build then uses the default for the place)."""
    try:
        return read_weather_setting(settings, table)
    except WeatherError:
        return None


def map_weather(
    settings: object,
    lat: float,
    lon: float,
    *,
    table: WeatherTable | None = None,
    directory: Path | None = None,
) -> Weather:
    """The weather a build uses: the map's setting, else the rule's profile for the
    map's centre (``suggest_profile`` without elevation, so the app and the build
    agree). Call as ``map_weather(recipe.settings, *recipe.center)``."""
    table = table or load_weather_table(directory)
    found = weather_setting(settings, table)
    if found is not None:
        return found
    guess = suggest_profile(lat, lon, table=table, directory=directory)
    chosen = table.profile(guess.profile)
    if chosen is None:  # parse_weather_table checks every named profile exists
        raise WeatherError(f"unknown profile {guess.profile!r}")
    return Weather(chosen.id, dict(chosen.mix), "default")
