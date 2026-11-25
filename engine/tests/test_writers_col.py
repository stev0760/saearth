from __future__ import annotations

import struct
from pathlib import Path

import pytest
from rwfury import Col

from saearth.writers.col import BOUNDS_PAD_M, DEFAULT_FACE_LIGHT, degenerate_faces, write_col
from saearth.writers.mesh import Tri, TriMesh, Vec3


def grid(n: int = 4, size: float = 200.0, z0: float = 40.0) -> tuple[list[Vec3], list[Tri]]:
    pos: list[Vec3] = []
    for j in range(n + 1):
        for i in range(n + 1):
            pos.append((i * size / n - size / 2, j * size / n - size / 2, z0 + 1.3 * i - 0.7 * j))
    tris: list[Tri] = []
    for j in range(n):
        for i in range(n):
            a = j * (n + 1) + i
            b, c, d = a + 1, a + n + 1, a + n + 2
            tris += [(a, b, d), (a, d, c)]
    return pos, tris


def normal_z(v: list[tuple[float, float, float]], a: int, b: int, c: int) -> float:
    return (v[b][0] - v[a][0]) * (v[c][1] - v[a][1]) - (v[b][1] - v[a][1]) * (v[c][0] - v[a][0])


def test_round_trip(tmp_path: Path) -> None:
    pos, tris = grid()
    mesh = TriMesh(pos, tris)
    materials = [i % 7 for i in range(len(tris))]
    out = tmp_path / "tile.col"
    write_col(mesh, out, model_name="sae_tile_3_4", materials=materials)
    data = out.read_bytes()

    assert data[:4] == b"COL3"
    assert struct.unpack_from("<I", data, 4)[0] == len(data) - 8
    n_sph, n_box, n_face = struct.unpack_from("<HHH", data, 72)
    assert (n_sph, n_box, n_face) == (0, 0, len(tris))

    (model,) = Col.from_file(str(out)).models
    assert model.version == 3
    assert model.name == "sae_tile_3_4"
    assert model.spheres == [] and model.boxes == [] and model.face_groups == []
    assert len(model.vertices) == len(pos)
    assert len(model.faces) == len(tris)
    assert [f.material for f in model.faces] == materials
    assert {f.light for f in model.faces} == {DEFAULT_FACE_LIGHT}
    for got, want in zip(model.vertices, pos, strict=True):  # all used: input order kept
        assert got == pytest.approx(want, abs=1 / 256)
    # Faces keep the triangle's vertices; order is (a, c, b), see the next test.
    assert [(f.a, f.c, f.b) for f in model.faces] == tris

    b = model.bounds
    lo, hi = mesh.bounds()
    # The box is padded so a line exactly on its face still counts as inside.
    assert b.min == pytest.approx(tuple(v - BOUNDS_PAD_M for v in lo), abs=1 / 256)
    assert b.max == pytest.approx(tuple(v + BOUNDS_PAD_M for v in hi), abs=1 / 256)
    for v in model.vertices:
        assert all(b.min[k] <= v[k] <= b.max[k] for k in range(3))
        assert sum((v[k] - b.center[k]) ** 2 for k in range(3)) ** 0.5 <= b.radius


def test_face_order_matches_stock_convention(tmp_path: Path) -> None:
    # Upward-facing CCW input; stock SA COL3 ground faces have (b-a)x(c-a) pointing down.
    out = tmp_path / "f.col"
    write_col(TriMesh([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)]), out, model_name="f")
    (model,) = Col.from_file(str(out)).models
    f = model.faces[0]
    assert normal_z(model.vertices, f.a, f.b, f.c) < 0


def test_unused_vertices_dropped(tmp_path: Path) -> None:
    mesh = TriMesh([(9, 9, 9), (0, 0, 0), (1, 0, 0), (0, 1, 0)], [(1, 2, 3)])
    out = tmp_path / "u.col"
    write_col(mesh, out, model_name="u")
    (model,) = Col.from_file(str(out)).models
    assert len(model.vertices) == 3
    assert model.bounds.max == pytest.approx((1 + BOUNDS_PAD_M, 1 + BOUNDS_PAD_M, BOUNDS_PAD_M))


@pytest.mark.parametrize("z", [256.0, -300.0])
def test_out_of_range_raises(tmp_path: Path, z: float) -> None:
    mesh = TriMesh([(0, 0, z), (1, 0, z), (0, 1, z)], [(0, 1, 2)])
    with pytest.raises(ValueError, match="local origin"):
        write_col(mesh, tmp_path / "x.col", model_name="x")


def test_bad_arguments(tmp_path: Path) -> None:
    pos, tris = grid(1)
    mesh = TriMesh(pos, tris)
    with pytest.raises(ValueError):
        write_col(mesh, tmp_path / "x.col", model_name="x", materials=[0])
    with pytest.raises(ValueError):
        write_col(mesh, tmp_path / "x.col", model_name="x", materials=[0, 256])
    with pytest.raises(ValueError):
        write_col(mesh, tmp_path / "x.col", model_name="x", light=300)
    with pytest.raises(ValueError):
        write_col(mesh, tmp_path / "x.col", model_name="a" * 20)


def test_deterministic(tmp_path: Path) -> None:
    pos, tris = grid(8)
    mesh = TriMesh(pos, tris)
    write_col(mesh, tmp_path / "a.col", model_name="same")
    write_col(TriMesh(list(pos), list(tris)), tmp_path / "b.col", model_name="same")
    assert (tmp_path / "a.col").read_bytes() == (tmp_path / "b.col").read_bytes()


def test_zero_area_faces_dropped(tmp_path: Path) -> None:
    # A face whose corners share y and z (the game turns it into an endless x = const
    # wall), one whose corners collapse to a point, one collinear along y, and one made
    # degenerate only by quantisation; the good face and its material survive.
    pos: list[Vec3] = [
        (0.0, 0.0, 0.0),
        (1.0, 0.0, 0.0),
        (0.0, 1.0, 0.0),
        (5.0, 7.0, 3.0),
        (9.0, 7.0, 3.0),
        (12.0, 7.0, 3.0),
        (20.0, 20.0, 1.0),
        (20.0, 25.0, 1.0),
        (20.0, 30.0, 1.0),
        (30.0, 30.0, 2.0),
        (30.001, 30.0, 2.0),
        (30.0, 30.001, 2.0),
    ]
    tris = [(3, 4, 5), (0, 1, 2), (6, 6, 6), (6, 7, 8), (9, 10, 11)]
    mesh = TriMesh(pos, tris)
    assert degenerate_faces(mesh) == [0, 2, 3, 4]
    out = tmp_path / "d.col"
    write_col(mesh, out, model_name="d", materials=[5, 9, 5, 5, 5])
    (model,) = Col.from_file(str(out)).models
    assert len(model.faces) == 1
    assert model.faces[0].material == 9
    assert len(model.vertices) == 3  # vertices only of the kept face
    for f in model.faces:
        a, b, c = (model.vertices[i] for i in (f.a, f.b, f.c))
        cross = [
            (b[1] - a[1]) * (c[2] - a[2]) - (b[2] - a[2]) * (c[1] - a[1]),
            (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2]),
            (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]),
        ]
        assert any(v != 0 for v in cross)


def test_only_zero_area_faces_raises(tmp_path: Path) -> None:
    mesh = TriMesh([(0, 0, 0), (1, 0, 0), (2, 0, 0)], [(0, 1, 2)])
    with pytest.raises(ValueError, match="zero area"):
        write_col(mesh, tmp_path / "z.col", model_name="z")
