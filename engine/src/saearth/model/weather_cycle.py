"""The game's weather sequence for a map, made from its weather mix.

San Andreas changes the weather on the hour of the game clock: it moves one step along
a fixed list of 64 weather types and blends from the old type to the new one over the
hour (gta-reversed ``CWeather::Update``, read as documentation). The exe holds five such
lists, one per stock weather region, and picks the region from the camera position by
stock city boxes (``CWeather::FindWeatherRegion``) that cover most of the -3000..3000
area a generated map uses. So the runtime plugin writes one list, made here, into all
five (``plugin/src/weather.cpp``); the region no longer matters and the stock mechanism
cycles the map's own weather. A forced weather still wins over the list, so the
plugin's test mode (forced sunny) is unaffected.

What the player sees in an hour depends on the pair (old, new), not on one entry:

- rain falls while either type of the pair is a rain type (8 or 16), and lightning and
  thunder only come while both are (the burst roll needs old and new rainy). So a
  ``rain`` share is laid as single rain entries between dry ones (showers with no
  thunder), and a ``storm`` share as runs of two or three rain entries (the hours
  inside a run carry the lightning);
- fog is type 9, a sandstorm type 19 (both also used by the stock lists), cloud 15;
- sunny hours are 13 (extra sunny) and 14 (sunny), the countryside family the stock
  default list uses; 14 stands next to other weather so a change starts and ends soft.

Shares become whole entries of 64 by largest remainder (a kind with any share gets at
least one entry, a storm at least two). The episodes are shuffled with a generator
seeded from the map id, and the sunny hours are spread between them, so a map always
gets the same sequence (rule 8) and two maps with the same mix differ. Entry 0 is sunny
when the mix has any sun: a new game starts on it. 64 hours are 2 days and 16 hours,
so the same weather comes back at another time of day each cycle (the hour alignment
repeats only every 8 game days).
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from saearth.model.weather import WEATHER_KINDS, normalise_mix

__all__ = [
    "CLOUDY",
    "CYCLE_LENGTH",
    "EXTRA_SUNNY",
    "FOG",
    "RAIN",
    "RAIN_TYPES",
    "SANDSTORM",
    "SUNNY",
    "WeatherCycle",
    "entry_counts",
    "hour_kinds",
    "weather_cycle",
]

CYCLE_LENGTH = 64
"""Entries in each of the exe's weather lists (gta-reversed ``WEATHER_TYPES_LIST_SIZE``;
measured: five 64-byte lists in the user's 1.0 exe)."""
EXTRA_SUNNY = 13
SUNNY = 14
CLOUDY = 15
RAIN = 16
FOG = 9
SANDSTORM = 19
RAIN_TYPES = frozenset({8, 16})
"""The types the game counts as rainy (rain, wet roads, lightning)."""
_SUNNY_TYPES = frozenset({EXTRA_SUNNY, SUNNY})


@dataclass(frozen=True)
class WeatherCycle:
    types: tuple[int, ...]
    """The 64 weather type ids, entry 0 first."""
    counts: dict[str, int]
    """Hours per kind as the player gets them (``hour_kinds``), ``WEATHER_KINDS``
    order; equal to ``entry_counts`` unless the mix has too few dry hours to keep
    single showers apart (they then come as storms)."""

    def ini_value(self) -> str:
        return ",".join(str(t) for t in self.types)


def entry_counts(mix: Mapping[str, float], length: int = CYCLE_LENGTH) -> dict[str, int]:
    """Whole entries per kind from the shares: largest remainder, at least one entry
    for every kind with a share, at least two for a storm (lightning needs two rain
    entries in a row). The extra entries come from the kind with the most."""
    shares = normalise_mix(mix)
    raw = {k: shares[k] * length for k in WEATHER_KINDS}
    counts = {k: int(raw[k]) for k in WEATHER_KINDS}
    order = sorted(WEATHER_KINDS, key=lambda k: (-(raw[k] - counts[k]), WEATHER_KINDS.index(k)))
    for k in order[: length - sum(counts.values())]:
        counts[k] += 1
    for k in WEATHER_KINDS:
        need = 2 if k == "storm" else 1
        while shares[k] > 0 and counts[k] < need:
            donor = max(WEATHER_KINDS, key=lambda d: (counts[d], -WEATHER_KINDS.index(d)))
            if donor == k or counts[donor] <= 1:
                break
            counts[donor] -= 1
            counts[k] += 1
    return counts


def _runs(total: int, low: int, high: int, rng: random.Random) -> list[int]:
    """Split ``total`` into runs of ``low``..``high`` (a remainder below ``low`` joins
    the last run)."""
    out: list[int] = []
    left = total
    while left > 0:
        n = min(left, rng.randint(low, high))
        if 0 < left - n < low:
            n = left
        out.append(n)
        left -= n
    return out


def _seed(seed: str) -> random.Random:
    digest = hashlib.sha256(f"saearth-weather|{seed}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))  # noqa: S311 (seeded on purpose)


def weather_cycle(mix: Mapping[str, float], seed: str) -> WeatherCycle:
    """The 64-entry weather sequence for a mix (relative shares by ``WEATHER_KINDS``),
    the same for the same mix and seed (use the map id)."""
    counts = entry_counts(mix)
    rng = _seed(seed)
    cloudy = counts["cloudy"]
    episodes: list[list[int]] = []
    wet: list[list[int]] = []
    for n in _runs(counts["storm"], 2, 3, rng) if counts["storm"] else []:
        wet.append([RAIN] * n)
    wet += [[RAIN] for _ in range(counts["rain"])]
    # Cloud before and after rain where the mix has cloud for it.
    for core in wet:
        ep = list(core)
        for side in (0, 1):
            if cloudy > 0:
                ep = [CLOUDY, *ep] if side == 0 else [*ep, CLOUDY]
                cloudy -= 1
        episodes.append(ep)
    for kind, wtype in (("fog", FOG), ("sandstorm", SANDSTORM)):
        if counts[kind]:
            episodes += [[wtype] * n for n in _runs(counts[kind], 1, 3, rng)]
    if cloudy:
        episodes += [[CLOUDY] * n for n in _runs(cloudy, 1, 3, rng)]
    rng.shuffle(episodes)
    sunny = counts["sunny"]
    gaps = [0] * max(len(episodes), 1)
    if episodes:
        # A sunny hour before the first episode (entry 0, the new game's weather), and
        # between two episodes that would otherwise put rain next to rain.
        needs = [0] + [
            k
            for k in range(1, len(episodes))
            if episodes[k - 1][-1] in RAIN_TYPES and episodes[k][0] in RAIN_TYPES
        ]
        if episodes[-1][-1] in RAIN_TYPES and episodes[0][0] in RAIN_TYPES and 0 not in needs:
            needs.append(0)
        for k in needs:
            if sunny > 0:
                gaps[k] += 1
                sunny -= 1
        # The rest spread evenly, the remainder to gaps picked by the seed.
        base, extra = divmod(sunny, len(gaps))
        for k in range(len(gaps)):
            gaps[k] += base
        for k in sorted(rng.sample(range(len(gaps)), extra)):
            gaps[k] += 1
    else:
        gaps[0] = sunny
    types: list[int] = []
    for k, gap in enumerate(gaps):
        types += _sunny_run(gap, first=k == 0, has_episodes=bool(episodes))
        if k < len(episodes):
            types += episodes[k]
    assert len(types) == CYCLE_LENGTH, (len(types), counts)
    # What the player gets, read back from the pairs: a mix with too few dry hours to
    # keep showers apart turns them into storms, and the counts say so.
    seen = hour_kinds(types)
    return WeatherCycle(tuple(types), {k: seen.count(k) for k in WEATHER_KINDS})


def _sunny_run(n: int, *, first: bool, has_episodes: bool) -> list[int]:
    """``n`` sunny hours: extra sunny, with plain sunny next to other weather."""
    if n <= 0:
        return []
    run = [EXTRA_SUNNY] * n
    if has_episodes:
        run[-1] = SUNNY  # the hour before the next episode
        if not first and n >= 3:
            run[0] = SUNNY  # the hour after the last one
    return run


def hour_kinds(types: Sequence[int]) -> list[str]:
    """What each entry gives the player, read as the game reads pairs (the ring wraps):
    ``storm`` for a rain entry next to another rain entry (lightning in that hour),
    ``rain`` for a rain entry between dry ones, else the entry's own kind."""
    n = len(types)
    out = []
    for k, t in enumerate(types):
        if t in RAIN_TYPES:
            near = types[k - 1] in RAIN_TYPES or types[(k + 1) % n] in RAIN_TYPES
            out.append("storm" if near else "rain")
        elif t in _SUNNY_TYPES:
            out.append("sunny")
        elif t == FOG:
            out.append("fog")
        elif t == SANDSTORM:
            out.append("sandstorm")
        else:
            out.append("cloudy")
    return out
