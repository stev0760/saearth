from __future__ import annotations

import math
import re

import numpy as np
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


def _checked_loop_fields(**kwargs: object) -> tuple[object, ...]:
    """The fields the element-by-element checks store, rebuilt here by hand."""
    pos = tuple(tuple(float(c) for c in p) for p in kwargs["positions"])  # type: ignore[attr-defined]
    tris = tuple(tuple(int(i) for i in t) for t in kwargs["triangles"])  # type: ignore[attr-defined]
    cols = kwargs.get("colors")
    cols = None if cols is None else tuple(tuple(int(c) for c in v) for v in cols)  # type: ignore[attr-defined]
    return pos, tris, cols


@pytest.mark.parametrize(
    "kwargs",
    [
        # lists, tuples, numpy scalars and rows, float32 arrays: the fast checks
        {"positions": [[0, 0, 0], [2, 0, 1], [0, 3, -1]], "triangles": [[0, 1, 2]]},
        {
            "positions": ((0.5, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            "triangles": ((0, 1, 2),),
        },
        {
            "positions": [np.array([0.1, 0.2, 0.3]), (1, 0, 0), (0, 1, 0)],
            "triangles": [(np.int64(0), 1, 2.0)],
            "colors": [(np.uint8(9), 2.0, True, 255)] * 3,
        },
        {"positions": np.full((3, 3), 0.1, dtype=np.float32), "triangles": [(0, 1, 2)]},
        {"positions": [(1e308, 1e308, 1e308)] * 3, "triangles": [(0, 1, 2)]},
        {"positions": [(0.0, 0.0, 0.0)] * 3, "triangles": [(0.7, 1.2, 1.9)]},
    ],
)
def test_checks_store_what_the_loop_would(kwargs: dict[str, object]) -> None:
    mesh = TriMesh(**kwargs)  # type: ignore[arg-type]
    pos, tris, cols = _checked_loop_fields(**kwargs)
    assert mesh.positions == pos and all(type(c) is float for p in mesh.positions for c in p)
    assert mesh.triangles == tris and all(type(i) is int for t in mesh.triangles for i in t)
    assert mesh.colors == cols
    if cols is not None:
        assert all(type(c) is int for v in mesh.colors for c in v)  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"colors": [(1, 2, 3, 2.5)] * 3}, "colors[0] components must be integers 0..255"),
        ({"colors": [(1, 2, 3, 4), (1, 2, 3, 256), (1, 2, 3, 4)]}, "colors[1] components"),
        ({"colors": [(1, 2, 3, 4), (1, 2, 3)]}, "colors[1] must have 4 components"),
        ({"positions": [(0, 0, 0), (0, math.inf, 0), (0, 0, 0)]}, "positions[1] is not finite"),
        ({"positions": [(0, 0, 0), (0, 0, 0), (0, 0, math.nan)]}, "positions[2] is not finite"),
        ({"positions": np.array([[0, 0, 0], [0, 0, np.nan], [0, 0, 0]])}, "positions[1]"),
        ({"uvs": [(0, 0), (0, 0, 0), (0, 0)]}, "uvs[1] must have 2 components"),
        ({"triangles": [(0, 1, 2), (0, 1, 3)]}, "triangles[1] = (0, 1, 3) indexes outside"),
        ({"triangles": [(0, 1)]}, "triangles[0] must have 3 indices"),
        ({"materials": [Material()], "face_materials": [0, 1]}, "face_materials has 2 entries"),
        (
            {
                "triangles": [(0, 1, 2), (0, 2, 1)],
                "materials": [Material()],
                "face_materials": [0, 1],
            },
            "face_materials index outside 0..0",
        ),
    ],
)
def test_bad_input_raises_the_same_errors(kwargs: dict[str, object], message: str) -> None:
    base: dict[str, object] = {"positions": [(0, 0, 0)] * 3, "triangles": [(0, 1, 2)]}
    with pytest.raises(ValueError, match=re.escape(message)):
        TriMesh(**{**base, **kwargs})  # type: ignore[arg-type]


def test_merges_equal_meshes_made_by_the_constructor() -> None:
    from saearth.build.terrain import merge_meshes as merge_coloured
    from saearth.writers.mesh import merge_meshes

    tri = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)]
    a = TriMesh(tri, [(0, 1, 2)], colors=[(1, 2, 3, 4)] * 3, normals=[(0, 0, 1)] * 3)
    b = TriMesh(tri, [(0, 2, 1)], uvs=[(0.5, 1)] * 3, normals=[(0, 0, 1)] * 3)
    c = TriMesh(
        tri,
        [(0, 1, 2), (1, 2, 0)],
        materials=[Material(texture="x"), Material()],
        face_materials=[0, 1],
        normals=[(0, 0, 1)] * 3,
    )
    for merged in (merge_meshes([a, b, c]), merge_meshes([a]), merge_coloured([a, a])):
        fields = {f: getattr(merged, f) for f in TriMesh.__dataclass_fields__}
        again = TriMesh(**fields)
        assert merged == again and hash(merged) == hash(again)
        assert all(getattr(merged, f) == getattr(again, f) for f in fields)
    with pytest.raises(ValueError, match="colors has 3 entries for 6 vertices"):
        merge_coloured([a, b])


def test_group_rows_matches_unique() -> None:
    from saearth.writers.mesh import group_rows

    rng = np.random.default_rng(7)
    big = np.iinfo(np.int64)
    for case in range(200):
        n, k = int(rng.integers(1, 120)), int(rng.integers(1, 9))
        key = rng.integers(-3, 3, (n, k)) * 10 ** int(rng.integers(0, 18))
        if case % 5 == 0:
            key[:, 0] = rng.choice([big.min, big.max, 0], n)  # a range past int64
        _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
        got_first, got_inverse = group_rows(key)
        # The same groups with the same first rows (group numbers may differ).
        assert (first[inverse.reshape(-1)] == got_first[got_inverse]).all()
        assert sorted(first.tolist()) == sorted(got_first.tolist())
