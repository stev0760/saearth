"""The placement pools: an over-full map is thinned by rule, never past the budget, and
stops plainly when it cannot fit (docs/spikes/59)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest

from saearth.build import poolguard


def ipl(path: Path, rows: Sequence[tuple[str, float, float]]) -> None:
    lines = ["inst"]
    for k, (model, x, y) in enumerate(rows):
        lines.append(f"{1000 + k}, {model}, 0, {x:.3f}, {y:.3f}, 10.0, 0, 0, 0, 1, -1")
    lines.append("end")
    path.write_text("\n".join(lines) + "\n", encoding="latin-1")


def over_full(tmp: Path) -> Path:
    maps = tmp / "maps"
    maps.mkdir()
    ipl(maps / "terrain00.ipl", [("sae_t000", i, 0.0) for i in range(100)])
    ipl(
        maps / "kit00.ipl",
        [("CJ_Dumpster", i, 1.0) for i in range(30)]
        + [("telgrphpole02", i, 2.0) for i in range(10)],
    )
    ipl(
        maps / "props00.ipl",
        [("wastebin", i, 3.0) for i in range(20)] + [("lamppost3", i, 4.0) for i in range(20)],
    )
    ipl(maps / "shops.ipl", [("shopfront", i, 5.0) for i in range(5)])
    return maps


def test_an_over_full_map_is_thinned_in_order_down_to_the_budget(tmp_path: Path) -> None:
    maps = over_full(tmp_path)
    places = poolguard.read_placements(maps)
    total = len(places) + poolguard.BUILDING_OUTSIDE_MAP
    budget = total - 35  # kit has 40: 30 clutter first, then 5 poles
    drop, rep = poolguard.plan_thinning(places, frozenset(), building_budget=budget)
    assert rep.buildings == budget and rep.removed == {"kit objects": 35}
    dropped = [p for p in places if (p.file, p.line) in drop]
    assert sum(p.model == "CJ_Dumpster" for p in dropped) == 30
    assert all(p.file.startswith("kit") for p in dropped)
    # Deeper: kit gone, then the bins; lamps, terrain and shops never.
    drop2, rep2 = poolguard.plan_thinning(places, frozenset(), building_budget=total - 50)
    assert rep2.removed == {"kit objects": 40, "generic props": 10}
    kept = {p.model for p in places if (p.file, p.line) not in drop2}
    assert {"sae_t000", "lamppost3", "shopfront", "wastebin"} <= kept
    poolguard.apply_thinning(maps, drop2)
    assert len(poolguard.read_placements(maps)) == len(places) - 50
    # Thinned files keep LF on every platform (same bytes on Windows and Linux).
    assert all(b"\r" not in (maps / name).read_bytes() for name in {f for f, _ in drop2})


def test_dummies_are_thinned_from_dynamic_placements_only(tmp_path: Path) -> None:
    maps = over_full(tmp_path)
    places = poolguard.read_placements(maps)
    dyn = frozenset({"wastebin", "lamppost3"})
    d = 40 + poolguard.DUMMY_OUTSIDE_MAP
    drop, rep = poolguard.plan_thinning(places, dyn, dummy_budget=d - 15)
    assert rep.dummies == d - 15 and rep.removed == {"generic props": 15}
    assert all(p.model == "wastebin" for p in places if (p.file, p.line) in drop)


def test_a_map_that_cannot_fit_stops_with_a_plain_error(tmp_path: Path) -> None:
    maps = over_full(tmp_path)
    places = poolguard.read_placements(maps)
    with pytest.raises(ValueError, match="places too much for the game"):
        poolguard.plan_thinning(places, frozenset(), building_budget=150)


def test_field_fences_go_first_far_end_first(tmp_path: Path) -> None:
    """Field fence pieces (docs/spikes/63) are thinned before the lived-in kit, from the
    end of their files (the build writes them nearest roads first)."""
    maps = over_full(tmp_path)
    ipl(maps / "fieldfence00.ipl", [("DYN_F_R_WOOD_1b", float(i), 9.0) for i in range(12)])
    places = poolguard.read_placements(maps)
    dyn = frozenset({"dyn_f_r_wood_1b", "wastebin", "lamppost3"})
    d = 52 + poolguard.DUMMY_OUTSIDE_MAP
    drop, rep = poolguard.plan_thinning(places, dyn, dummy_budget=d - 5)
    assert rep.removed == {"field fences": 5}
    gone = sorted(p.x for p in places if (p.file, p.line) in drop)
    assert gone == [7.0, 8.0, 9.0, 10.0, 11.0]  # the last lines: farthest from roads
    _drop2, rep2 = poolguard.plan_thinning(places, dyn, dummy_budget=d - 20)
    assert rep2.removed == {"field fences": 12, "generic props": 8}
