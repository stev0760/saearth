"""The tiles stage's pool and merge (saearth.build.tilework): results folded in tile
order whatever order the workers finish in, the first failing tile in tile order,
worker crashes and stops. The tile function here is a stand-in; the real tiles are
checked by the output hash of full builds (docs/decisions/0018)."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from saearth import _platform
from saearth.build import colfit, tilework
from saearth.build.options import BuildOptions
from saearth.generate import nightlook
from saearth.generate.canopy import CanopyPoints, points_in_box
from saearth.generate.stands import Stands
from saearth.model import coords

COUNT = 12


def context(plan: dict[int, str]) -> tilework.TileContext:
    """A context whose ``shells`` carry what each stand-in tile should do."""
    return tilework.TileContext(
        opts=BuildOptions(),
        models=Path(),
        heights=np.zeros((1, 1)),
        colours=None,
        lod_full=None,
        lod_heights=np.zeros((1, 1)),
        datum=0.0,
        core_origin=(0.0, 0.0),
        tex=None,
        shells={"plan": plan},
        stands=False,
        stand_kit=None,
        crown_prelit=None,
        crowns=False,
        surface_grid=None,
        plant_budget=None,
        looks=None,
        atlas_plan=None,
        night_rules=nightlook.NightRules(),
        lod_img=False,
        lod_tiles=frozenset(),
    )


def inputs(index: int) -> tilework.TileInputs:
    return tilework.TileInputs(index, {}, {}, {}, None, None)


def fake_tile(ctx: tilework.TileContext, given: tilework.TileInputs) -> tilework.TileResult:
    """Stand-in for ``build_tile``: later tiles finish first; the plan can make a tile
    fail, fail slowly, reach out of the collision range or kill its worker."""
    i = given.index
    action = ctx.shells["plan"].get(i, "")
    time.sleep(0.01 * ((COUNT - i) % 5) + (0.8 if action == "slow-fail" else 0.0))
    if action in ("fail", "slow-fail"):
        raise ValueError(f"tile {i} failed")
    if action == "reach":
        raise tilework.CollisionReach(f"sae_t{i:03d}", (300.25, -1.5, 2.0), (100.0, 200.0, 7.0))
    if action == "crash":
        os._exit(3)
    result = tilework.TileResult(i)
    result.col_models += [f"col {i}a", f"col {i}b"]
    result.records.append({"name": f"sae_t{i:03d}", "tile": i})
    result.notes.append(f"note {i}")
    result.largest["ground model"] = (i % 4, i, f"sae_t{i:03d}")
    result.largest[f"kind{i % 3} model"] = (1, i, f"sae_t{i:03d}")
    result.zero_area_faces = i
    result.night["models"] = 2
    result.stand["trees"] = i
    result.flat["removed"] = 1
    return result


def totals() -> tilework.TileTotals:
    return tilework.TileTotals(
        col_models=[],
        records=[],
        notes=[],
        largest=dict(tilework.LARGEST_START),
        night={"models": 0, "night": 0, "lights": 0},
        stand={"trees": 0, "dropped": 0, "boxes": 0, "tiles": 0},
        flat={"removed": 0, "before": 0, "after": 0, "seconds": 0.0},
    )


def run(
    plan: dict[int, str],
    workers: int,
    tmp_path: Path,
    within: Any = None,
    features: tuple[str, ...] = (),
) -> tilework.TileTotals:
    merged = totals()
    tilework.run_tiles(
        context(plan),
        inputs,
        COUNT,
        within=within or (lambda done, total, detail: None),
        features_at=lambda x, y: list(features),
        fold=merged.fold,
        workers=workers,
        check_every=4,
        scratch=tmp_path,
        make=fake_tile,
    )
    return merged


def test_the_pool_merges_in_tile_order_as_one_process_does(tmp_path: Path) -> None:
    serial = run({}, 1, tmp_path)
    pooled = run({}, 3, tmp_path)
    assert pooled == serial
    assert serial.notes == [f"note {i}" for i in range(COUNT)]
    assert serial.col_models[:4] == ["col 0a", "col 0b", "col 1a", "col 1b"]
    assert list(serial.largest)[:5] == [
        "model",
        "collision",
        "stand-in",
        "ground model",
        "kind0 model",
    ]
    assert serial.largest["ground model"] == (3, 11, "sae_t011")
    assert serial.zero_area_faces == sum(range(COUNT))
    assert serial.stand == {"trees": sum(range(COUNT)), "dropped": 0, "boxes": 0, "tiles": 0}
    assert not (tmp_path / tilework.CONTEXT_FILE).exists()


def test_the_first_failing_tile_in_tile_order_fails_the_build(tmp_path: Path) -> None:
    plan = {3: "slow-fail", 9: "fail"}
    for workers in (1, 4):
        with pytest.raises(ValueError, match="tile 3 failed"):
            run(plan, workers, tmp_path)
    assert not (tmp_path / tilework.CONTEXT_FILE).exists()


def test_collision_out_of_range_names_the_features_as_the_serial_loop_did(
    tmp_path: Path,
) -> None:
    positions = np.array([[1.0, 2.0, 3.0], [300.25, -1.5, 2.0], [-10.0, 0.0, 0.0]])
    with pytest.raises(ValueError) as direct:
        colfit.check_part(positions, (100.0, 200.0, 7.0), "sae_t005", lambda x, y: ["b:7"])
    for workers in (1, 2):
        with pytest.raises(ValueError) as pooled:
            run({5: "reach"}, workers, tmp_path, features=("b:7",))
        assert str(pooled.value) == str(direct.value)
    assert "features there: b:7" in str(direct.value)


def test_a_crashed_worker_fails_the_build_with_a_message(tmp_path: Path) -> None:
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="ended unexpectedly"):
        run({6: "crash"}, 2, tmp_path)
    assert time.monotonic() - started < 60
    assert not (tmp_path / tilework.CONTEXT_FILE).exists()


class Stop(Exception):
    pass


def test_a_stop_request_stops_the_pool(tmp_path: Path) -> None:
    seen: list[int] = []

    def within(done: int, total: int, detail: str) -> None:
        seen.append(done)
        if done >= 8:
            raise Stop

    with pytest.raises(Stop):
        run({}, 2, tmp_path, within=within)
    assert seen == [0, 4, 8]
    assert not (tmp_path / tilework.CONTEXT_FILE).exists()


def test_fold_refuses_a_tile_out_of_order() -> None:
    merged = totals()
    merged.fold(tilework.TileResult(0))
    with pytest.raises(RuntimeError, match="out of order"):
        merged.fold(tilework.TileResult(2))


def test_each_tile_gets_its_own_trees_in_their_order() -> None:
    rng = np.random.default_rng(7)
    n = 500
    tile = rng.integers(0, coords.TILE_COUNT, n)
    stands = Stands(
        x=rng.random(n),
        y=rng.random(n),
        z=rng.random(n),
        scale=rng.random(n),
        heading=rng.random(n),
        lean=rng.random(n),
        kind=rng.integers(0, 2, n),
        variant=rng.integers(0, 3, n),
        lean_dir=rng.random(n),
        tone=rng.random(n),
        collide=rng.random(n) < 0.5,
        tile=tile,
        rank=rng.random(n),
        kinds=("oak", "pine"),
    )
    by_tile = tilework.stands_by_tile(stands, coords.TILE_COUNT)
    for i in (0, int(tile[0]), int(tile[-1]), coords.TILE_COUNT - 1):
        want = stands.select(np.flatnonzero(stands.tile == i))
        got = by_tile[i]
        assert got.kinds == want.kinds
        for f in ("x", "y", "z", "kind", "variant", "collide", "tile", "rank", "tone"):
            assert np.array_equal(getattr(got, f), getattr(want, f))


def test_each_tile_gets_the_crowns_in_its_square() -> None:
    rng = np.random.default_rng(3)
    n = 400
    xy = rng.uniform(-coords.CORE_HALF_M, coords.CORE_HALF_M, (2, n))
    crowns = CanopyPoints(xy[0], xy[1], rng.random(n), rng.random(n), rng.random(n), rng.random(n))
    by_tile = tilework.crowns_by_tile(crowns, coords.TILE_COUNT)
    assert sum(len(c) for c in by_tile) == n
    for i in (0, 300, coords.TILE_COUNT - 1):
        b = coords.tile_bounds(i)
        again = points_in_box(by_tile[i], b.min_x, b.min_y, b.max_x, b.max_y)
        assert np.array_equal(again.x, by_tile[i].x)


def test_worker_count_comes_from_the_environment_or_the_cores() -> None:
    env = _platform.BUILD_WORKERS_ENV
    assert _platform.build_workers({env: "1"}) == 1
    assert _platform.build_workers({env: " 5 "}) == 5
    assert 1 <= _platform.build_workers({}) <= _platform.BUILD_WORKERS_CAP
    assert _platform.build_workers({env: "100"}) == (61 if sys.platform == "win32" else 100)
    for bad in ("0", "-2", "many"):
        with pytest.raises(ValueError, match=env):
            _platform.build_workers({env: bad})


def test_work_items_go_to_the_workers_in_consecutive_runs() -> None:
    from saearth.build import workpool

    items = list(range(103))
    runs = workpool.batches(items, 4, least=5)
    assert [x for run in runs for x in run] == items
    assert len(runs) == 15 and all(len(run) == 7 for run in runs[:-1])
    assert workpool.batches(items, 12, least=16)[0] == items[:16]
    assert workpool.batches([], 4) == []


def _pts(pos: np.ndarray) -> list[tuple[float, float, float]]:
    return [(float(a), float(b), float(c)) for a, b, c in pos.tolist()]


def _bed_tile() -> tuple[np.ndarray, tuple[float, float, float]]:
    """A 250 m ground tile placed at game Z 40 whose middle dips 6 m (a river bed)."""
    xs = np.linspace(-125.0, 125.0, 5)
    gx, gy = np.meshgrid(xs, xs)
    z = np.where((np.abs(gx) < 60.0), -6.0, 2.0)
    return np.column_stack([gx.ravel(), gy.ravel(), z.ravel()]), (125.0, -375.0, 40.0)


def test_a_model_under_drawn_water_reaches_under_game_zero() -> None:
    from saearth.writers.col import build_col_model
    from saearth.writers.mesh import TriMesh

    pos, origin = _bed_tile()
    # The river's water plane at game Z 37 (3 m under the tile origin) over the bed.
    planes = ((60.0, -600.0, 190.0, 0.0, 37.0),)
    extra = tilework.below_water_cover(pos, origin, planes)
    assert len(extra) == 1
    assert extra[0][2] + origin[2] == pytest.approx(-tilework.UNDER_ZERO_M)
    mesh = TriMesh(positions=[tuple(p) for p in pos.tolist()], triangles=[(0, 1, 5), (1, 6, 5)])
    col = build_col_model(mesh, model_name="sae_t252", cover=[*_pts(pos), *extra])
    assert col.bounds.min[2] + origin[2] < 0.0  # the game flags it underwater
    dry = build_col_model(mesh, model_name="sae_t252", cover=_pts(pos))
    assert col.bounds.max == dry.bounds.max
    # The same answer every time (rule 8).
    assert tilework.below_water_cover(pos, origin, planes) == extra


def test_a_model_clear_of_drawn_water_keeps_its_collision_entry() -> None:
    from saearth.writers.col import build_col_model
    from saearth.writers.mesh import TriMesh

    pos, origin = _bed_tile()
    elsewhere = ((1000.0, 1000.0, 1200.0, 1200.0, 37.0),)  # does not overlap the tile
    below = ((60.0, -600.0, 190.0, 0.0, 30.0),)  # overlaps; the tile stays above it
    for planes in ((), elsewhere, below):
        assert tilework.below_water_cover(pos, origin, planes) == ()
    # Already under game Z 0 (a coast at sea level): the game flags it as it is.
    sea = ((-500.0, -500.0, 500.0, 500.0, 0.0),)
    assert tilework.below_water_cover(pos, (0.0, 0.0, 3.0), sea) == ()
    mesh = TriMesh(positions=[tuple(p) for p in pos.tolist()], triangles=[(0, 1, 5)])
    plain = build_col_model(mesh, model_name="sae_t001", cover=_pts(pos))
    again = build_col_model(mesh, model_name="sae_t001", cover=list(_pts(pos)))
    assert again.bounds == plain.bounds
