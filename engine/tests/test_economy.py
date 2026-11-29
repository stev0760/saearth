"""Money by rule from the map's house prices (saearth.generate.economy, spike 72)."""

from __future__ import annotations

import json

from saearth.generate import economy as ec

LOCK_HAVEN = (20000, 22000, 25000, 25000, 25000, 38000, 58000, 60000, 64000, 67000)


def test_quantiles() -> None:
    assert ec.quantile_price(LOCK_HAVEN, 0.0) == 20000
    assert ec.quantile_price(LOCK_HAVEN, 0.5) == 38000
    assert ec.quantile_price(LOCK_HAVEN, 1.0) == 67000
    assert ec.quantile_price((5,), 0.7) == 5


def test_medium_story_meets_its_targets() -> None:
    raw = [1000, 1650, 1150, 1150, 1150, 1750, 1350, 1800, 2000, 1650]
    missions = {str(k): {"reward": {"money": v}} for k, v in enumerate(raw)}
    order = [str(k) for k in range(len(raw))]
    scale = ec.fit_rewards(missions, order, "medium", LOCK_HAVEN)
    paid = [missions[k]["reward"]["money"] for k in order]
    assert 3.5 < scale < 4.5
    assert sum(paid[:4]) >= 20000  # the cheapest house a third of the way in
    assert sum(paid) >= 20000 + 38000  # and a mid-priced one by the end
    assert all(p % 50 == 0 for p in paid)
    # the shape of the rule is kept: a mission that paid more still pays more
    assert paid[8] > paid[0]


def test_dearer_map_pays_more_and_bounds_hold() -> None:
    raw = [1000] * 10
    cheap = ec.reward_scale(raw, "medium", (10000, 12000, 14000))
    dear = ec.reward_scale(raw, "medium", (60000, 80000, 90000))
    assert dear > cheap
    assert ec.reward_scale(raw, "medium", (10**9,)) == ec.economy_rules()["rewards"]["max_scale"]
    assert ec.reward_scale([], "medium", LOCK_HAVEN) == ec.economy_rules()["rewards"]["min_scale"]


def test_prices_from_layer_drop_the_starter(tmp_path) -> None:  # type: ignore[no-untyped-def]
    doc = {"houses": [{"price": 0, "starter": True}, {"price": 30000}, {"price": 12000}]}
    assert ec.prices_from_layer(doc) == (12000, 30000)
    p = tmp_path / "safehouses.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    assert ec.prices_from_file(p) == (12000, 30000)
    assert ec.prices_from_file(tmp_path / "missing.json") == ()


def test_rule_prices_stand_in() -> None:
    prices = ec.rule_prices()
    assert prices == tuple(sorted(prices)) and len(prices) >= 3


def test_income_by_rule() -> None:
    house = ec.house_income(25000)
    assert house.per_day == 1000 and house.limit >= house.per_day
    assert ec.house_income(0).per_day == 0
    district = ec.district_income(LOCK_HAVEN)
    assert district.per_day == 5000 and district.limit == 10000
    assert ec.house_income(10**8).per_day == ec.MAX_MONEY_PER_DAY
