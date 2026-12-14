"""The streetscape's kerb chains and door walks shared out among worker processes give
the streetscape one process makes, to the bit (saearth.build.streetwork)."""

from __future__ import annotations

import dataclasses
import functools
import pickle
from pathlib import Path
from typing import Any

import numpy as np

from saearth.build import statedigest, streetwork
from saearth.generate import streetscape as gss
from saearth.generate._facademesh import DoorSpot
from saearth.generate._roadgrade import GridSpec
from test_streetscape import EXTENT, SPACING, STYLE, TILE, built, edge, graph, ground

DOORS = [
    DoorSpot("b2", -30.0, 25.0, 0.0, -1.0, 104.0, 104.3, 1.0, 1.6, "stoop"),
    DoorSpot("b4", -30.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop"),
    DoorSpot("b1", -33.0, 9.0, 0.0, -1.0, 100.0, 100.0, 0.0, 1.2, "none"),
    DoorSpot("b5", 40.0, 9.0, 0.0, -1.0, 102.5, 102.8, 1.0, 1.6, "stoop"),
    DoorSpot("b6", 70.0, 12.0, 0.0, -1.0, 100.4, 100.6, 0.5, 1.2, "porch"),
    DoorSpot("b3", 60.0, 14.0, 0.0, 1.0, 100.0, 100.0, 0.0, 1.2, "none"),
    DoorSpot("b7", -100.0, -12.0, 0.0, 1.0, 100.2, 100.4, 0.5, 1.2, "porch"),
    DoorSpot("b8", 120.0, -10.0, 0.0, 1.0, 100.0, 100.0, 0.0, 1.2, "none"),
]


def _scene() -> tuple[Any, Any, Any, tuple[float, float]]:
    n = {
        "w": (-190.0, 0.0),
        "e": (190.0, 0.0),
        "s": (0.0, -190.0),
        "c": (0.0, 0.0),
        "n2": (100.0, 190.0),
    }
    edges = [
        edge("st", "w", "c", [n["w"], n["c"]]),
        edge("st2", "c", "e", [n["c"], n["e"]]),
        edge("cr", "s", "c", [n["s"], n["c"]]),
        edge("nn", "c", "n2", [n["c"], (60.0, 90.0), n["n2"]], highway="tertiary"),
        edge("fw", "w", "n2", [(-150.0, 30.0), (-60.0, 60.0)], highway="footway", mode="foot"),
    ]
    g = graph({**n}, edges)
    h, origin = ground(slope_y=0.02)
    res, meshes = built(g, h, origin)
    return g, meshes, res.heights, origin


def _streetscape(runner: Any) -> gss.Streetscape:
    g, meshes, heights, origin = _scene()
    style = dataclasses.replace(STYLE, door_long_rise_m=8.0)
    kinds = {"st": "residential", "st2": "commercial", "cr": "residential", "nn": "rural"}
    base = gss.prepare_streetscape(
        g,
        meshes,
        heights,
        SPACING,
        origin,
        style,
        kinds=kinds,
        extent=EXTENT,
        tile_m=TILE,
        chain_runner=runner,
    )
    return gss.finish_streetscape(base, DOORS, frozenset({"b5"}), door_runner=runner)


def _tiles(scape: gss.Streetscape) -> list[bytes]:
    out = []
    st = scape.structures
    for k in sorted(st.tiles):
        t = st.tiles[k]
        out += [t.positions.tobytes(), t.triangles.tobytes(), t.uvs.tobytes()]
        out.append(t.face_looks.tobytes())
    for k in sorted(st.collision):
        c = st.collision[k]
        out += [c.positions.tobytes(), c.triangles.tobytes(), c.surfaces.tobytes()]
    return out


def test_pool_and_one_process_give_the_same_streetscape(tmp_path: Path) -> None:
    one = _streetscape(None)
    calls: list[int] = []

    def pooled(fn: Any, ctx: Any, items: Any) -> list[Any]:
        calls.append(len(items))
        return streetwork.run(
            fn, ctx, items, scratch=tmp_path, name="ctx.pickle", least=1, what="x", workers=2
        )

    many = _streetscape(pooled)
    assert len(calls) == 2 and min(calls) >= 2  # the chains and the doors went to the pool
    assert one.counts == many.counts and one.counts["door_walks"] > 0
    assert one.counts["door_long_stairs"] > 0 and one.counts["sidewalk_m"] > 0
    assert _tiles(one) == _tiles(many)
    a, _ = statedigest.digests({"s": one}, [])
    b, _ = statedigest.digests({"s": many}, [])
    assert a == b
    assert not list(tmp_path.iterdir())  # the context file is removed


def test_runs_in_one_process_fold_as_one_run() -> None:
    """Runs made here one item at a time fold to the streetscape of a single run."""

    def single_items(fn: Any, ctx: Any, items: Any) -> list[Any]:
        return [fn(ctx, [item]) for item in items]

    one = _streetscape(None)
    split = _streetscape(single_items)
    assert _tiles(one) == _tiles(split) and one.counts == split.counts
    assert statedigest.digests({"s": one}, [])[0] == statedigest.digests({"s": split}, [])[0]


def test_a_pickled_ground_makes_its_carriageways_again_to_the_bit() -> None:
    _g, meshes, heights, origin = _scene()
    carriage, top, of_top = gss._road_samplers_of_top(meshes)
    plain_carriage, plain_top = gss._road_samplers(meshes)
    spec = GridSpec(SPACING, origin[0], origin[1], heights.shape[0], heights.shape[1])
    ground = gss._Ground(np.asarray(heights), spec, carriage, top, of_top)
    raw = pickle.dumps(ground)
    assert len(raw) < len(pickle.dumps((ground.h, top, carriage)))
    again = pickle.loads(raw)
    for a, b in ((again.carriage, plain_carriage), (again.top_all, plain_top)):
        assert a.tris.tobytes() == b.tris.tobytes()
        assert a.keys.tobytes() == b.keys.tobytes() and a.owner.tobytes() == b.owner.tobytes()
        assert (a.bin_m, a.x0, a.y0, a.cols) == (b.bin_m, b.x0, b.y0, b.cols)


def test_few_items_stay_in_this_process(tmp_path: Path) -> None:
    run = functools.partial(
        streetwork.run, scratch=tmp_path, name="c.pickle", least=10, what="x", workers=4
    )
    assert run(lambda ctx, items: (ctx, list(items)), "c", [1, 2, 3]) == [("c", [1, 2, 3])]
