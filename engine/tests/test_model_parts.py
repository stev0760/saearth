"""Models by kind within the game's limits, vertex welding, model ids
(docs/spikes/27-performance-and-distance.md)."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest

from saearth.build import ids, models
from saearth.writers.mesh import Material, MeshArrays, TriMesh, weld


def grid_soup(n: int, size: float = 250.0) -> MeshArrays:
    """An n x n grid of quads over a 250 m tile centred on the origin, written as
    separate triangles (three vertices each), as generated pieces are."""
    step = size / n
    tris = []
    for i in range(n):
        for j in range(n):
            x0, y0 = -size / 2 + i * step, -size / 2 + j * step
            a = (x0, y0, 0.0)
            b = (x0 + step, y0, 0.0)
            c = (x0 + step, y0 + step, 0.0)
            d = (x0, y0 + step, 0.0)
            tris += [(a, b, c), (a, c, d)]
    pos = np.asarray(tris, dtype=np.float64).reshape(-1, 3)
    return MeshArrays(
        positions=pos,
        triangles=np.arange(len(pos)).reshape(-1, 3),
        face_materials=np.zeros(len(pos) // 3, dtype=np.int64),
        materials=(Material(texture="t"),),
        uvs=pos[:, :2] / 10.0,
        colors=np.full((len(pos), 4), 128, dtype=np.uint8),
    )


def test_weld_shares_corners_and_keeps_triangles() -> None:
    soup = grid_soup(10)
    w = weld(soup)
    assert w.triangle_count == soup.triangle_count
    assert w.vertex_count == 11 * 11  # every shared corner one vertex
    assert np.allclose(w.positions[w.triangles], soup.positions[soup.triangles])
    w2 = weld(soup)
    assert np.array_equal(w.positions, w2.positions) and np.array_equal(w.triangles, w2.triangles)


def test_weld_keeps_corners_apart_where_uv_differs() -> None:
    soup = grid_soup(2)
    uvs = soup.uvs.copy()
    uvs[:6] += 0.5  # the first quad has its own mapping
    w = weld(
        MeshArrays(
            soup.positions, soup.triangles, soup.face_materials, soup.materials, uvs, soup.colors
        )
    )
    assert w.vertex_count > 9


def test_weld_drops_collapsed_triangles() -> None:
    m = TriMesh(
        positions=[(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 0, 0.00001)],
        triangles=[(0, 1, 2), (0, 1, 3)],
    )
    assert weld(m).triangle_count == 1


def part_of(mesh: MeshArrays, lod: MeshArrays | None = None) -> models.ModelPart:
    return models.ModelPart(
        name="sae_t001",
        kind="ground",
        tile=1,
        origin=(0.0, 0.0, 0.0),
        mesh=mesh,
        collision=models.Collision.from_trimesh(
            TriMesh(
                positions=[tuple(p) for p in mesh.positions[:3].tolist()], triangles=[(0, 1, 2)]
            ),
            [5],
        ),
        lod=lod,
        bounds=(-125.0, -125.0, 125.0, 125.0),
    )


def test_model_that_fits_is_not_split() -> None:
    p = part_of(weld(grid_soup(20)))
    assert models.split_to_limit(p) == [p]


def test_overflowing_model_is_split_never_an_error() -> None:
    soup = grid_soup(160)  # 51,200 triangles, 153,600 vertices as soup
    lod = weld(grid_soup(10))
    p = part_of(soup, lod)
    assert p.over_limit()
    parts = models.split_to_limit(p, cap=20000)
    assert len(parts) > 1
    assert all(not q.over_limit(20000) for q in parts)
    # Every triangle kept exactly once; every part has its own share of the stand-in.
    assert sum(q.mesh.triangle_count for q in parts) == soup.triangle_count
    assert sum(q.lod.triangle_count for q in parts if q.lod is not None) == lod.triangle_count
    assert all(q.lod is not None for q in parts)
    assert len({q.part for q in parts}) == len(parts)
    assert sum(q.collision.face_count for q in parts) == 1
    for q in parts:
        cen = q.mesh.positions[q.mesh.triangles].mean(axis=1)
        x0, y0, x1, y1 = q.bounds
        assert (cen[:, 0] >= x0 - 1e-9).all() and (cen[:, 0] <= x1 + 1e-9).all()
        assert (cen[:, 1] >= y0 - 1e-9).all() and (cen[:, 1] <= y1 + 1e-9).all()


def test_split_parts_carry_boxes_by_cell() -> None:
    boxes = (
        ((-100.0, -100.0, 0.0), (-99.0, -99.0, 5.0), 1),
        ((100.0, 100.0, 0.0), (101.0, 101.0, 5.0), 1),
    )
    p = part_of(grid_soup(40))
    col = dataclasses.replace(p.collision, boxes=boxes)
    parts = models.split_to_limit(dataclasses.replace(p, collision=col), cap=2000)
    got = [b for q in parts for b in q.collision.boxes]
    assert sorted(got) == sorted(boxes)


def test_cells_touched_counts_world_sectors() -> None:
    assert models.cells_touched((0.0, 0.0), (49.0, 49.0)) == 1
    assert models.cells_touched((-125.05, -125.05), (125.05, 125.05)) == 6 * 6
    assert models.cells_touched((-3100.0, -3100.0), (-2990.0, -2990.0)) == 1


def test_ide_ids_reads_sections() -> None:
    text = "objs\n700, a, b, 100, 0\nend\ntobj\n701, c, d, 100, 0, 6, 20\nend\ntxdp\nx, y\nend\n"
    assert ids.ide_ids(text) == {700, 701}


def test_pool_skips_taken_and_reserved_ids_in_order() -> None:
    pool = ids.free_pool(
        dropped_ids={5, 615, 616, 617, 900},
        loaded_ids={616},  # a kept or own IDE file (sae_vegepart) defines it
        own_block=range(19990, 20000),
        own_taken={617, 19990},
    )
    assert pool.take(3) == [615, 900, 19991]
    assert 5 not in pool.free  # peds, vehicles and weapons stay out
    pool.take(pool.left)
    with pytest.raises(ids.IdsShort):
        pool.take(1)


def test_flat_grid_keeps_only_its_corners() -> None:
    from saearth.generate import _flatten

    w = weld(grid_soup(12))
    tri, _mats, removed = _flatten.flatten(
        w.positions,
        w.triangles,
        w.face_materials,
        w.uvs,
        w.colors,
        np.ones(w.triangle_count, dtype=bool),
    )
    assert removed > 0 and len(tri) < w.triangle_count / 3
    # Same area covered, every face counter-clockwise.
    p = w.positions
    a = p[tri[:, 1], :2] - p[tri[:, 0], :2]
    b = p[tri[:, 2], :2] - p[tri[:, 0], :2]
    cross = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    assert (cross > 0).all()
    assert cross.sum() / 2 == pytest.approx(250.0 * 250.0)
    # The outline's corners stay (straight runs between them need no vertex).
    corner = np.flatnonzero(np.isclose(np.abs(p[:, :2]), 125.0).all(axis=1))
    assert len(corner) == 4
    assert set(corner.tolist()) <= set(np.unique(tri).tolist())


def test_bent_surface_keeps_its_bend() -> None:
    from saearth.generate import _flatten

    soup = grid_soup(8)
    pos = soup.positions.copy()
    pos[:, 2] = np.where(pos[:, 0] > 0, pos[:, 0] * 0.2, 0.0)  # a crease along x = 0
    w = weld(
        MeshArrays(pos, soup.triangles, soup.face_materials, soup.materials, soup.uvs, soup.colors)
    )
    tri, _, _ = _flatten.flatten(
        w.positions,
        w.triangles,
        w.face_materials,
        w.uvs,
        w.colors,
        np.ones(w.triangle_count, dtype=bool),
    )
    crease = np.flatnonzero(np.isclose(w.positions[:, 0], 0.0))
    assert set(crease.tolist()) <= set(np.unique(tri).tolist())


def test_stand_in_picture_squares_and_uvs_line_up() -> None:
    from saearth.generate import lodlook
    from saearth.model import coords

    rows = int(2 * coords.CORE_HALF_M / 12.5) + 1
    node = np.zeros((rows, rows, 3))
    node[..., 0] = np.linspace(0, 255, rows)[None, :]  # red grows east
    node[..., 1] = np.linspace(0, 255, rows)[:, None]  # green grows north
    img = lodlook.ground_picture(node, 12.5, px_per_tile=8)
    south_west = coords.tile_index(-coords.CORE_HALF_M + 1, -coords.CORE_HALF_M + 1)
    north_east = coords.tile_index(coords.CORE_HALF_M - 1, coords.CORE_HALF_M - 1)
    sw = lodlook.tile_square(img, south_west, 8)
    ne = lodlook.tile_square(img, north_east, 8)
    assert sw[..., 0].mean() < 20 and sw[..., 1].mean() < 20
    assert ne[..., 0].mean() > 235 and ne[..., 1].mean() > 235
    # North is the top row of a square, V grows southwards.
    assert sw[0, :, 1].mean() > sw[-1, :, 1].mean()
    uv = lodlook.tile_uvs(np.array([[-125.0, 125.0], [125.0, -125.0]]), 8)
    assert np.allclose(uv, [[1 / 16, 1 / 16], [15 / 16, 15 / 16]])


def test_overlay_draws_roads_and_roofs() -> None:
    from saearth.generate import lodlook
    from saearth.model import coords

    rows = int(2 * coords.CORE_HALF_M / 12.5) + 1
    img = lodlook.ground_picture(np.full((rows, rows, 3), 100.0), 12.5, px_per_tile=8)
    ov = lodlook.Overlay(
        roads=[(np.array([[-500.0, 0.0], [500.0, 0.0]]), 10.0, (10, 10, 10))],
        buildings=[
            (
                [
                    np.array(
                        [[1000.0, 1000.0], [1100.0, 1000.0], [1100.0, 1100.0], [1000.0, 1100.0]]
                    )
                ],
                (200, 0, 0),
            )
        ],
    )
    out = lodlook.draw_overlay(img, ov)
    assert (out[..., 0] == 10).any() and (out[..., 0] == 200).any()


def test_straight_strip_keeps_only_its_corners() -> None:
    from saearth.generate import _flatten

    # A 100 m strip 2 m wide cut into 20 pieces, as a drape cuts a verge.
    xs = np.linspace(0.0, 100.0, 21)
    left = np.column_stack([xs, np.zeros(21), np.zeros(21)])
    right = np.column_stack([xs, np.full(21, 2.0), np.zeros(21)])
    pos = np.vstack([left, right])
    tris = []
    for k in range(20):
        a, b, c, d = k, k + 1, 21 + k + 1, 21 + k
        tris += [(a, b, c), (a, c, d)]
    tri = np.asarray(tris)
    out, _, removed = _flatten.flatten(
        pos,
        tri,
        np.zeros(len(tri), dtype=np.int64),
        pos[:, :2] / 5.0,
        np.full((len(pos), 4), 128, dtype=np.uint8),
        np.ones(len(tri), dtype=bool),
    )
    assert len(out) <= 16 and removed >= 12
    corners = {0, 20, 21, 41}
    assert corners <= set(np.unique(out).tolist())


def test_vertex_on_a_seam_to_another_piece_stays() -> None:
    from saearth.generate import _flatten

    xs = np.linspace(0.0, 100.0, 21)
    left = np.column_stack([xs, np.zeros(21), np.zeros(21)])
    right = np.column_stack([xs, np.full(21, 2.0), np.zeros(21)])
    # A second piece (another look, so its corners are separate vertices) along y = 0.
    other = np.column_stack([xs, np.zeros(21), np.zeros(21)])
    pos = np.vstack([left, right, other])
    tris = []
    for k in range(20):
        a, b, c, d = k, k + 1, 21 + k + 1, 21 + k
        tris += [(a, b, c), (a, c, d)]
    tri = np.asarray(tris)
    out, _, _ = _flatten.flatten(
        pos,
        tri,
        np.zeros(len(tri), dtype=np.int64),
        pos[:, :2] / 5.0,
        np.full((len(pos), 4), 128, dtype=np.uint8),
        np.ones(len(tri), dtype=bool),
    )
    assert set(range(21)) <= set(np.unique(out).tolist())  # the shared edge keeps all


def _fake_install(root) -> None:  # type: ignore[no-untyped-def]
    data = root / "data"
    (data / "maps" / "LA").mkdir(parents=True)
    (data / "maps" / "generic").mkdir(parents=True)
    (data / "default.dat").write_text("IDE DATA\\DEFAULT.IDE\n", encoding="latin-1")
    (data / "DEFAULT.IDE").write_text("objs\n100, a, b, 10, 0\nend\n", encoding="latin-1")
    (data / "gta.dat").write_text(
        "IDE DATA\\MAPS\\LA\\LAn.IDE\nIDE DATA\\MAPS\\generic\\dynamic.IDE\n", encoding="latin-1"
    )
    (data / "maps" / "LA" / "LAn.IDE").write_text(
        "objs\n" + "".join(f"{i}, la{i}, t, 100, 0\n" for i in range(4000, 4100)) + "end\n",
        encoding="latin-1",
    )
    (data / "maps" / "generic" / "dynamic.IDE").write_text(
        "objs\n4005, keep, t, 100, 0\nend\n", encoding="latin-1"
    )


def test_tile_files_link_each_stand_in_to_one_model_in_its_file(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from saearth.build import pipeline
    from saearth.build.options import BuildOptions
    from saearth.build.terrain import FIRST_ID

    install = tmp_path / "game"
    _fake_install(install)
    out = tmp_path / "out"
    maps = out / "data" / "maps" / "saearth"
    maps.mkdir(parents=True)
    records = []
    for tile in range(200):
        base = {"tile": tile, "origin": (float(tile), 0.0, 0.0), "txd": "t", "distance": 299.0}
        records.append(
            {
                **base,
                "name": f"sae_t{tile:03d}",
                "kind": "ground",
                "lod": f"LODsae{tile:03d}",
                "lod_txd": "l",
                "lod_distance": 1500.0,
                "cells": 36,
            }
        )
        records.append(
            {**base, "name": f"sae_s{tile:03d}", "kind": "street", "lod": None, "cells": 36}
        )
        records.append(
            {
                **base,
                "name": f"sae_f{tile:03d}",
                "kind": "forest",
                "lod": f"LODsaf{tile:03d}",
                "lod_txd": "l",
                "lod_distance": 1500.0,
                "cells": 36,
            }
        )
    stock = [r"IDE DATA\MAPS\generic\dynamic.IDE"]
    note, names, findings = pipeline.write_tile_files(
        records, ["objs", "end"], stock, install, out, maps, BuildOptions()
    )
    ide = {}
    for line in (maps / "terrain.ide").read_text().splitlines():
        f = [x.strip() for x in line.split(",")]
        if len(f) == 5 and f[0].isdigit():
            ide[f[1]] = int(f[0])
    assert ide["sae_t007"] == FIRST_ID + 7  # the fixed ids stay
    assert ide["LODsae007"] == FIRST_ID + 576 + 7
    reused = sorted(i for i in ide.values() if i < FIRST_ID)
    assert reused[0] == 4000 and 4005 not in reused  # a kept IDE's id is never reused
    assert len(set(ide.values())) == len(ide)
    children = 0
    for name in names:
        lines = [x for x in (maps / name).read_text().splitlines() if x.count(",") >= 10]
        assert len(lines) <= pipeline.IPL_LINES
        rows = [[v.strip() for v in x.split(",")] for x in lines]
        lods = [r[1] for r in rows if r[1].startswith("LOD")]
        pointed: dict[int, list[str]] = {}
        for r in rows:
            if not r[1].startswith("LOD") and int(r[10]) >= 0:
                pointed.setdefault(int(r[10]), []).append(r[1])
        # One child per stand-in, in the same file, and the child is its own model.
        assert sorted(pointed) == list(range(len(lods)))
        for k, kids in pointed.items():
            assert len(kids) == 1
            assert lods[k][6:9] == kids[0][5:8]
        children += len(pointed)
    assert children == 400
    assert findings == []
    assert "needs the runtime plugin's raised pool" not in note  # 20,000 + 600 x 36 nodes


def test_ids_running_short_is_a_finding(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from saearth.build import pipeline
    from saearth.build.options import BuildOptions

    install = tmp_path / "game"
    _fake_install(install)
    out = tmp_path / "out"
    maps = out / "data" / "maps" / "saearth"
    maps.mkdir(parents=True)
    # 95 street models take 95 of the 99 free stock ids (4000..4099 minus the kept
    # 4005), and the top block is full of the map's own fixed lines.
    own = ["objs"] + [f"{i}, own{i}, t, 100, 0" for i in range(18631, 20000)] + ["end"]
    records = [
        {
            "name": f"sae_s{t:03d}",
            "kind": "street",
            "tile": t,
            "origin": (0.0, 0.0, 0.0),
            "txd": "t",
            "distance": 120.0,
            "lod": None,
            "cells": 1,
        }
        for t in range(95)
    ]
    _, _, findings = pipeline.write_tile_files(
        records,
        own,
        [r"IDE DATA\MAPS\generic\dynamic.IDE"],
        install,
        out,
        maps,
        BuildOptions(),
    )
    assert any("model ids are running short" in f for f in findings)
