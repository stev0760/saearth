"""Generated fence and wall geometry for the lived-in kit (docs/spikes/33-lived-in-kit.md):
the kit's ``FenceRun``s as static triangles per 250 m tile, in the same form as the
bridge and streetscape structures (``saearth.generate.bridges.Structures``), so the
build draws them inside the streetscape models and collides them with the tile.

- a fence (``panel``): one vertical strip along the run, from 0.1 m below the ground to
  the fence height, drawn on both faces and collided with one (as the stock guardrails);
- a wall: two faces ``thick`` apart and a cap, collided on both faces.

Heights come from the ground function at every run point (the run is sampled about
every 2 m), so a fence follows the terrain. UVs are in metres: u along the run, v down
from the top. Looks are roles (``fence_<look>``) mapped to look names of
``data/textures/stock-looks.txt`` by the kit style's ``fences`` line.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace

import numpy as np
from numpy.typing import NDArray

from saearth.generate.bridges import CollisionTile, Structures, StructureTile
from saearth.generate.kit import FenceRun
from saearth.generate.surfaces import Surface
from saearth.model.coords import tile_index_or_none

__all__ = ["SINK_M", "fence_structures", "merge_structures"]

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]
SINK_M = 0.1


def _role(run: FenceRun) -> str:
    return f"fence_{run.look}"


def fence_structures(
    runs: Sequence[FenceRun],
    looks: Mapping[str, str],
    ground: GroundFn,
    turned: frozenset[str] = frozenset(),
) -> Structures:
    """Render and collision triangles per tile for the runs. ``looks``: look role of
    a run (``wood``, ``wall``, ``stone``, ``concrete``, ``rails``) -> stock look name.
    ``turned``: look roles of panels whose picture is drawn turned a quarter (u up the
    fence, v along it: a picture of vertical slats between two rails becomes rails
    between posts; docs/spikes/57)."""
    roles = sorted({_role(r) for r in runs})
    index = {r: i for i, r in enumerate(roles)}
    render: dict[int, tuple[list[F64], list[F64], list[int]]] = {}
    coll: dict[int, list[F64]] = {}

    def add(tile: int, tris: F64, uv: F64, look: int, both: bool, collide: bool) -> None:
        pos, uvs, lk = render.setdefault(tile, ([], [], []))
        pos.append(tris.reshape(-1, 3))
        uvs.append(uv.reshape(-1, 2))
        lk.extend([look] * tris.shape[0])
        if both:
            pos.append(tris[:, [0, 2, 1]].reshape(-1, 3))
            uvs.append(uv[:, [0, 2, 1]].reshape(-1, 2))
            lk.extend([look] * tris.shape[0])
        if collide:
            coll.setdefault(tile, []).append(tris.reshape(-1, 3))

    def quad(c: F64, uv: F64) -> tuple[F64, F64]:
        return np.array([c[[0, 1, 2]], c[[0, 2, 3]]]), np.array([uv[[0, 1, 2]], uv[[0, 2, 3]]])

    for run in sorted(runs, key=lambda r: r.id):
        pts = np.asarray(run.points, dtype=np.float64)
        if pts.shape[0] < 2:
            continue
        z = np.asarray(ground(pts[:, 0], pts[:, 1]), dtype=np.float64)
        look = index[_role(run)]
        h = run.height_m
        u = 0.0
        for (a, za), (b, zb) in itertools.pairwise(zip(pts, z, strict=True)):
            d = b - a
            length = float(math.hypot(*d))
            if length < 1e-3:
                continue
            tile = tile_index_or_none(float((a[0] + b[0]) / 2), float((a[1] + b[1]) / 2))
            if tile is None:
                u += length  # past the box edge: not built, the texture run goes on
                continue
            lo_a, lo_b = za - SINK_M, zb - SINK_M
            uv = np.array([[u, h + SINK_M], [u + length, h + SINK_M], [u + length, 0.0], [u, 0.0]])
            if run.thick_m <= 0:
                c = np.array([[*a, lo_a], [*b, lo_b], [*b, zb + h], [*a, za + h]])
                tris, tuv = quad(c, uv[:, ::-1] if run.look in turned else uv)
                add(tile, tris, tuv, look, both=True, collide=True)
            else:
                n = np.array([d[1], -d[0]]) / length * (run.thick_m / 2)
                for sign in (1.0, -1.0):
                    o = n * sign
                    c = np.array(
                        [[*(a + o), lo_a], [*(b + o), lo_b], [*(b + o), zb + h], [*(a + o), za + h]]
                    )
                    if sign < 0:
                        c = c[[1, 0, 3, 2]]
                    tris, tuv = quad(c, uv)
                    add(tile, tris, tuv, look, both=False, collide=True)
                top = np.array(
                    [[*(a + n), za + h], [*(b + n), zb + h], [*(b - n), zb + h], [*(a - n), za + h]]
                )
                cap_uv = np.array(
                    [[u, 0.0], [u + length, 0.0], [u + length, run.thick_m], [u, run.thick_m]]
                )
                tris, tuv = quad(top, cap_uv)  # counter-clockwise from above: faces up
                add(tile, tris, tuv, look, both=False, collide=False)
            u += length
    tiles: dict[int, StructureTile] = {}
    for key in sorted(render):
        pos_l, uv_l, lk = render[key]
        pos = np.concatenate(pos_l)
        n = pos.shape[0] // 3
        tiles[key] = StructureTile(
            key,
            pos,
            np.arange(n * 3, dtype=np.int64).reshape(-1, 3),
            np.concatenate(uv_l),
            np.array(lk, dtype=np.uint8),
        )
    collision: dict[int, CollisionTile] = {}
    for key in sorted(coll):
        cpos = np.concatenate(coll[key])
        n = cpos.shape[0] // 3
        collision[key] = CollisionTile(
            key,
            cpos,
            np.arange(n * 3, dtype=np.int64).reshape(-1, 3),
            np.full(n, int(Surface.BUILDING), dtype=np.uint8),
        )
    role_looks = {r: looks[r.removeprefix("fence_")] for r in roles}
    return Structures(tiles, collision, tuple(roles), role_looks)


def merge_structures(a: Structures, b: Structures) -> Structures:
    """``a`` with ``b``'s tiles added (look indices of ``b`` moved past ``a``'s)."""
    if not b.tiles and not b.collision:
        return a
    names = list(a.look_names)
    remap = []
    for role in b.look_names:
        if role not in names:
            names.append(role)
        remap.append(names.index(role))
    rmap = np.array(remap, dtype=np.uint8)
    tiles = dict(a.tiles)
    for key, t in b.tiles.items():
        moved = rmap[t.face_looks]
        if key in tiles:
            o = tiles[key]
            off = o.positions.shape[0]
            tiles[key] = StructureTile(
                key,
                np.concatenate([o.positions, t.positions]),
                np.concatenate([o.triangles, t.triangles + off]),
                np.concatenate([o.uvs, t.uvs]),
                np.concatenate([o.face_looks, moved]),
            )
        else:
            tiles[key] = StructureTile(key, t.positions, t.triangles, t.uvs, moved)
    coll = dict(a.collision)
    for key, c in b.collision.items():
        if key in coll:
            oc = coll[key]
            off = oc.positions.shape[0]
            coll[key] = CollisionTile(
                key,
                np.concatenate([oc.positions, c.positions]),
                np.concatenate([oc.triangles, c.triangles + off]),
                np.concatenate([oc.surfaces, c.surfaces]),
            )
        else:
            coll[key] = c
    all_looks = dict(a.looks)
    all_looks.update(b.looks)
    return replace(
        a,
        tiles=dict(sorted(tiles.items())),
        collision=dict(sorted(coll.items())),
        look_names=tuple(names),
        looks=all_looks,
    )
