from __future__ import annotations

import itertools
import re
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


def test_bounds_cover_what_the_model_draws() -> None:
    """A tile that draws a building reaching past its collision: the box takes it in,
    so the game files the tile into the sectors it draws in (spike 22)."""
    from saearth.writers.col import build_col_model

    pos, tris = grid()
    plain = build_col_model(TriMesh(positions=pos, triangles=tris), model_name="t")
    drawn = [(150.0, -20.0, 70.0), (-10.0, 180.0, 30.0)]
    covered = build_col_model(TriMesh(positions=pos, triangles=tris), model_name="t", cover=drawn)
    assert plain.bounds.max[0] < 150.0
    assert covered.bounds.max[0] >= 150.0 and covered.bounds.max[1] >= 180.0
    assert covered.bounds.min[2] <= 30.0 and covered.bounds.max[2] >= 70.0
    assert len(covered.faces) == len(plain.faces)
    for p in drawn:
        c = covered.bounds.center
        d = ((p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2) ** 0.5
        assert d <= covered.bounds.radius


def test_boxes_round_trip() -> None:
    """Trunk boxes are written in order with their surface and widen the bounds."""
    from saearth.writers.col import build_col_model

    pos, tris = grid()
    boxes = [
        ((-1.0, 2.0, 30.0), (-0.5, 2.5, 34.0), 50),
        ((90.0, 99.0, 70.0), (90.4, 99.6, 80.0), 51),
    ]
    model = build_col_model(TriMesh(pos, tris), model_name="sae_t001", boxes=boxes)
    col = Col()
    col.models = [model]
    (back,) = Col.from_bytes(col.to_bytes()).models
    assert len(back.boxes) == 2
    for got, (lo, hi, m) in zip(back.boxes, boxes, strict=True):
        assert got.min == pytest.approx(lo)
        assert got.max == pytest.approx(hi)
        assert got.surface.material == m
    assert back.bounds.max[2] >= 80.0
    assert len(back.faces) == len(tris)


def test_bad_boxes() -> None:
    from saearth.writers.col import build_col_model

    pos, tris = grid()
    with pytest.raises(ValueError, match="min < max"):
        build_col_model(TriMesh(pos, tris), model_name="x", boxes=[((0, 0, 0), (0, 1, 1), 1)])
    with pytest.raises(ValueError, match="outside"):
        build_col_model(TriMesh(pos, tris), model_name="x", boxes=[((0, 0, 0), (1, 1, 300), 1)])


def test_face_groups_for_large_models() -> None:
    """docs/spikes/28: models with more than 80 faces carry face groups of at most 50
    faces, covering every face once, each box holding its faces; small models none."""
    from saearth.writers.col import FACE_GROUP_MAX, FACE_GROUP_MIN, build_col_model

    pos, tris = grid(n=12)
    model = build_col_model(TriMesh(pos, tris), model_name="big")
    assert len(model.faces) > FACE_GROUP_MIN
    groups = model.face_groups
    assert groups and groups[0].start_face == 0
    assert groups[-1].end_face == len(model.faces) - 1
    for g0, g1 in itertools.pairwise(groups):
        assert g1.start_face == g0.end_face + 1
    for g in groups:
        assert 1 <= g.end_face - g.start_face + 1 <= FACE_GROUP_MAX
        for f in model.faces[g.start_face : g.end_face + 1]:
            for i in (f.a, f.b, f.c):
                v = model.vertices[i]
                assert all(g.min[k] <= v[k] <= g.max[k] for k in range(3))
    # Same faces as without grouping, in another order.
    key = sorted((min(f.a, f.b, f.c), f.material) for f in model.faces)
    assert len(key) == len(tris)
    # Round trip through the file keeps the groups.
    col = Col()
    col.models = [model]
    back = Col.from_bytes(col.to_bytes()).models[0]
    assert [(g.start_face, g.end_face) for g in back.face_groups] == [
        (g.start_face, g.end_face) for g in groups
    ]
    assert back.faces == model.faces
    small = build_col_model(TriMesh(*grid(n=4)), model_name="small")
    assert len(small.faces) <= FACE_GROUP_MIN and not small.face_groups
    # Deterministic.
    again = build_col_model(TriMesh(pos, tris), model_name="big")
    assert again.faces == model.faces and again.face_groups == model.face_groups


def test_spheres_round_trip_and_bounds() -> None:
    """Spheres (the posts of knock-over signs, docs/spikes/44) are written with their
    surface, read back, and inside the bounds."""
    from saearth.writers.col import build_col_model

    model = build_col_model(
        None,
        model_name="post",
        boxes=[((-0.06, -0.06, 0.0), (0.06, 0.06, 2.6), 53)],
        spheres=[((0.0, 0.0, 0.37), 0.2, 53), ((0.1, 0.05, 2.1), 0.3, 53)],
    )
    col = Col()
    col.models = [model]
    back = Col.from_bytes(col.to_bytes()).models[0]
    assert [(s.center, s.radius, s.surface.material) for s in back.spheres] == [
        (pytest.approx((0.0, 0.0, 0.37)), pytest.approx(0.2), 53),
        (pytest.approx((0.1, 0.05, 2.1)), pytest.approx(0.3), 53),
    ]
    assert len(back.boxes) == 1
    lo, hi = back.bounds.min, back.bounds.max
    assert lo[2] <= 0.37 - 0.2 and hi[2] >= 2.6 and hi[0] >= 0.4
    with pytest.raises(ValueError):
        build_col_model(None, model_name="post", spheres=[((0.0, 0.0, 0.0), 0.0, 53)])


def test_array_path_gives_the_per_face_result(monkeypatch: pytest.MonkeyPatch) -> None:
    """The array path of build_col_model and the per-face loop it stands in for make the
    same model, byte for byte: tiny coordinates that round to -0, zero-area faces,
    unused vertices, face groups, cover points and boxes."""
    from saearth.writers import col as wcol

    pos, tris = grid(12, 180.0)
    pos = [(x + 0.0013, y - 0.0021, z) for x, y, z in pos]
    pos[3] = (-0.001, 0.002, -0.0039)
    pos.append(pos[5])  # a duplicate corner: a zero-area face
    pos.append((500.0, 0.0, 0.0))  # unused, outside the range: ignored
    tris = [*tris, (5, len(pos) - 2, 6)]
    mats = [(i * 7) % 200 for i in range(len(tris))]
    kwargs = {
        "model_name": "sae_t001",
        "materials": mats,
        "cover": [(-120.0, -0.0, -3.0), (120.5, 99.0, 70.0)],
        "boxes": [((1.0, 2.0, 3.0), (2.0, 3.0, 4.0), 5)],
    }
    mesh = TriMesh(pos, tris)

    def encoded() -> bytes:
        col = Col()
        col.models = [wcol.build_col_model(mesh, **kwargs)]  # type: ignore[arg-type]
        return bytes(col.to_bytes())

    fast = encoded()
    monkeypatch.setattr(wcol, "_faces_fast", lambda *a: None)
    assert encoded() == fast


def test_bad_faces_raise_the_per_face_errors() -> None:
    from saearth.writers.col import build_col_model

    pos, tris = grid(2)
    with pytest.raises(ValueError, match=re.escape("face 3 material must be 0..255, got 256")):
        build_col_model(TriMesh(pos, tris), model_name="m", materials=[0, 1, 2, 256, 0, 0, 0, 0])
    far = list(pos)
    far[4] = (far[4][0], 300.0, far[4][2])
    with pytest.raises(ValueError, match=re.escape("vertex 4 y=300.000 m is outside")):
        build_col_model(TriMesh(far, tris), model_name="m")
