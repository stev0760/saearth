"""Money without cheats: rewards, income and job pay by rule from the map's house prices.

The rules are data (``data/services/economy.json``); this module only reads them and
the prices (docs/spikes/72-economy-and-betting.md):

- **prices**: the safe houses of the map's last build (``safehouses.json`` beside the
  build output), the free starter left out; before a first build the base prices of the
  house rules (``data/services/safe-houses.txt``) stand in, so a story made before any
  build still pays in the right range;
- **story rewards**: the story rule (``saearth.generate.story``) gives each mission its
  reward from distances and its place in the chain; ``fit_rewards`` multiplies all of a
  story's rewards by the one factor that meets the targets of its size (for a medium
  story: the cheapest house a third of the way in, a mid-priced one as well by the end);
- **income**: the rate and limit of the cash pickup at an owned house, and of the one
  that pays for held districts (``house_income``, ``district_income``).

Everything is a pure function of its inputs: no clock, no randomness.
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

__all__ = [
    "MAX_MONEY_PER_DAY",
    "Income",
    "district_income",
    "economy_rules",
    "fit_rewards",
    "house_income",
    "prices_from_file",
    "prices_from_layer",
    "quantile_price",
    "reward_scale",
    "rule_prices",
]

MAX_MONEY_PER_DAY = 65_535
"""The game keeps a cash pickup's money per day in 16 bits (gta-reversed ``CPickup``)."""


def _data_dir() -> Path:
    return Path(__file__).resolve().parents[4] / "data" / "services"


@cache
def economy_rules() -> dict[str, Any]:
    """The economy rules (``data/services/economy.json``)."""
    doc: dict[str, Any] = json.loads((_data_dir() / "economy.json").read_text(encoding="utf-8"))
    return doc


def prices_from_layer(doc: Mapping[str, Any]) -> tuple[int, ...]:
    """The buyable prices of a build's house layer (``safehouses.json``), sorted; the
    starter and free houses left out."""
    out = []
    for h in doc.get("houses") or ():
        if not isinstance(h, Mapping) or h.get("starter"):
            continue
        price = h.get("price")
        if isinstance(price, int | float) and price > 0:
            out.append(int(price))
    return tuple(sorted(out))


def prices_from_file(path: Path) -> tuple[int, ...]:
    """``prices_from_layer`` of a ``safehouses.json``; empty when there is none or it
    cannot be read (the caller then uses ``rule_prices``)."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    return prices_from_layer(doc) if isinstance(doc, Mapping) else ()


def rule_prices() -> tuple[int, ...]:
    """Stand-in prices before a first build: the base price of each house size in the
    house rules, sorted."""
    from saearth.generate.safe_houses import load_house_rules

    rules = load_house_rules()
    return tuple(sorted(int(s.base) for s in rules.sizes if s.base > 0))


def quantile_price(prices: Sequence[int], q: float) -> int:
    """The price at quantile ``q`` of the sorted ``prices`` (0 the cheapest, 1 the
    dearest; halves round up)."""
    if not prices:
        raise ValueError("no prices")
    ordered = sorted(prices)
    q = min(max(float(q), 0.0), 1.0)
    return int(ordered[math.floor(q * (len(ordered) - 1) + 0.5)])


def reward_scale(raw: Sequence[int], size: str, prices: Sequence[int]) -> float:
    """The factor for a story of ``size`` whose rewards at scale 1 are ``raw`` (chain
    order): the smallest that meets every target, kept between the rule's bounds."""
    r = economy_rules()["rewards"]
    lo, hi = float(r["min_scale"]), float(r["max_scale"])
    if not raw or not prices:
        return lo
    targets = r["targets"].get(size) or r["targets"]["medium"]
    need = lo
    n = len(raw)
    for t in targets:
        k = min(max(math.ceil(float(t["at"]) * n - 1e-9), 1), n)
        paid = sum(raw[:k])
        want = sum(quantile_price(prices, q) for q in t["buys"])
        if paid > 0:
            need = max(need, want / paid)
    return min(need, hi)


def fit_rewards(
    missions: MutableMapping[str, dict[str, Any]],
    order: Iterable[str],
    size: str,
    prices: Sequence[int],
) -> float:
    """Multiply the money reward of every mission in ``order`` (chain order) by the
    story's factor, rounded up to the rule's step, in place; returns the factor."""
    ids = [m for m in order if m in missions]
    raw = [int((missions[m].get("reward") or {}).get("money", 0)) for m in ids]
    scale = reward_scale(raw, size, prices)
    step = max(int(economy_rules()["rewards"]["money_step"]), 1)
    for m, money in zip(ids, raw, strict=True):
        reward = dict(missions[m].get("reward") or {})
        reward["money"] = int(math.ceil(money * scale / step) * step)
        missions[m]["reward"] = reward
    return scale


@dataclass(frozen=True)
class Income:
    per_day: int
    """Money the pickup gains per game day (24 real minutes) while the player is away."""
    limit: int
    """The most it holds."""


def _round(value: float) -> int:
    step = max(int(economy_rules()["income"]["round"]), 1)
    return int(round(value / step) * step)


def house_income(price: int) -> Income:
    """The cash pickup at an owned house of ``price`` (0 for the free starter)."""
    r = economy_rules()["income"]
    per_day = min(max(_round(price * float(r["house_share"])), 0), MAX_MONEY_PER_DAY)
    return Income(per_day, max(_round(per_day * float(r["house_limit_days"])), per_day))


def district_income(prices: Sequence[int]) -> Income:
    """The pickup that pays for held districts, at all of the territory held: its rate
    in the game is this times the share held."""
    r = economy_rules()["income"]
    if not prices:
        return Income(0, 0)
    full = _round(quantile_price(prices, 0.0) * float(r["district_full_share"]))
    full = min(max(full, 0), MAX_MONEY_PER_DAY)
    return Income(full, max(_round(full * float(r["district_limit_days"])), full))
