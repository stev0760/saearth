from __future__ import annotations

import math

import pytest

from saearth.writers.mesh import Material, TriMesh, bounding_sphere


def test_lists_become_tuples_and_bounds() -> None:
    # Nested lists are outside the declared types on purpose: they are coerced at run time.
    mesh = TriMesh(
        positions=[[0, 0, 0], [2, 0, 1], [0, 3, -1]],  # type: ignore[list-item]
        triangles=[[0, 1, 2]],  # type: ignore[list-item]
        colors=[[1, 2, 3, 4]] * 3,  # type: ignore[list-item]
    )
    assert mesh.positions == ((0.0, 0.0, 0.0), (2.0, 0.0, 1.0), (0.0, 3.0, -1.0))
    assert mesh.triangles == ((0, 1, 2),)
    assert mesh.colors == ((1, 2, 3, 4),) * 3
    assert mesh.bounds() == ((0.0, 0.0, -1.0), (2.0, 3.0, 1.0))
    assert hash(mesh) == hash(TriMesh(mesh.positions, mesh.triangles, colors=mesh.colors))


@pytest.mark.parametrize(
    "kwargs",
    [
        {"positions": [], "triangles": []},
        {"positions": [(0, 0, 0)], "triangles": []},
        {"positions": [(0, 0, 0)] * 3, "triangles": [(0, 1, 3)]},
        {"positions": [(0, 0)] * 3, "triangles": [(0, 1, 2)]},
        {"positions": [(0, 0, math.nan)] * 3, "triangles": [(0, 1, 2)]},
        {"positions": [(0, 0, 0)] * 3, "triangles": [(0, 1, 2)], "uvs": [(0, 0)] * 2},
        {"positions": [(0, 0, 0)] * 3, "triangles": [(0, 1, 2)], "colors": [(0, 0, 0, 256)] * 3},
        {"positions": [(0, 0, 0)] * 3, "triangles": [(0, 1, 2)], "normals": [(0, 0, 1)] * 4},
    ],
)
def test_invalid_meshes_raise(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        TriMesh(**kwargs)  # type: ignore[arg-type]


def test_material_validation() -> None:
    assert Material((10, 20, 30, 40), "grass").color == (10, 20, 30, 40)
    with pytest.raises(ValueError):
        Material((0, 0, 0))  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        Material(texture="")


def test_bounding_sphere_encloses() -> None:
    pts = [(-1.0, -2.0, 0.0), (3.0, 4.0, 5.0), (0.5, 0.5, 0.5)]
    centre, radius = bounding_sphere(pts)
    assert centre == (1.0, 1.0, 2.5)
    assert all(math.dist(centre, p) < radius for p in pts)


def test_merge_meshes_keeps_materials() -> None:
    from saearth.writers.mesh import Material, TriMesh, merge_meshes

    tri = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    a = TriMesh(tri, [(0, 1, 2)], uvs=[(0, 0), (1, 0), (0, 1)], material=Material(texture="ta"))
    b = TriMesh(tri, [(0, 1, 2)], colors=[(1, 2, 3, 255)] * 3)
    c = TriMesh(
        tri,
        [(0, 1, 2), (0, 2, 1)],
        uvs=[(0, 0)] * 3,
        materials=[Material(texture="tb"), Material(texture="ta")],
        face_materials=[0, 1],
    )
    m = merge_meshes([a, b, c])
    assert m.vertex_count == 9 and m.triangle_count == 4
    assert [x.texture for x in m.material_list()] == ["ta", None, "tb"]
    assert list(m.face_material_list()) == [0, 1, 2, 0]
    assert m.uvs is not None and m.uvs[3] == (0.0, 0.0)
    assert (
        m.colors is not None
        and m.colors[0] == (255, 255, 255, 255)
        and m.colors[3] == (1, 2, 3, 255)
    )
    assert m.triangles[3] == (6, 8, 7)
    single = merge_meshes([a, a])
    assert single.materials is None and single.material.texture == "ta"
