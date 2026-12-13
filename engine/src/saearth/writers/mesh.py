"""A small game-neutral triangle mesh, the input of the DFF and COL writers.

Conventions:

- Units are metres in the model's own frame: +X east, +Y north, +Z up (the SA frame).
- Triangles are wound counter-clockwise when seen from their front side (the side
  their normal points to), the usual right-handed convention. The writers convert to
  whatever order each SA format stores.
- Optional per-vertex arrays (normals, UVs, colours) have one entry per position.
- One material per mesh, or a material per triangle: ``materials`` lists them and
  ``face_materials`` gives each triangle's index into that list (``material`` is then
  ignored). Triangle order is kept as given; writers group by material themselves.

``TriMesh`` is plain tuples; ``MeshArrays`` holds the same data as NumPy arrays for
large models (``writers.dff.encode_dff`` writes either without per-vertex Python work).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import chain
from typing import Any

import numpy as np

Vec2 = tuple[float, float]
Vec3 = tuple[float, float, float]
Rgba = tuple[int, int, int, int]
Tri = tuple[int, int, int]


def _rgba(value: Sequence[int], what: str) -> Rgba:
    if len(value) != 4:
        raise ValueError(f"{what} must have 4 components (RGBA), got {len(value)}")
    out = tuple(int(c) for c in value)
    if any(c != v or not 0 <= c <= 255 for c, v in zip(out, value, strict=True)):
        raise ValueError(f"{what} components must be integers 0..255, got {tuple(value)}")
    return (out[0], out[1], out[2], out[3])


# Validation runs on every mesh a build makes, so each check has a fast path: whole-list
# operations in C that give exactly what the element-by-element loop gives, and that
# hand over to the loop (which raises the precise error) on anything they cannot vouch
# for. Only lists and tuples of rows (and float arrays) take the fast path.


def _rows_fast(values: Any, n: int, convert: Any) -> tuple[tuple[Any, ...], ...] | None:
    """``values`` (a list or tuple of rows of ``n`` items) with ``convert`` applied to
    every item, or None when that is not plainly so (the caller then checks one by one)."""
    if type(values) is not list and type(values) is not tuple:
        return None
    try:
        if set(map(len, values)) != {n}:
            return None
        out = tuple([tuple(map(convert, v)) for v in values])
    except Exception:
        return None
    if set(map(len, out)) != {n}:
        return None
    return out


def _vecs_fast(values: Any, n: int) -> tuple[tuple[float, ...], ...] | None:
    if type(values) is np.ndarray:
        if values.ndim != 2 or values.shape[1] != n or values.dtype.kind != "f":
            return None
        if values.dtype.itemsize > 8 or not np.isfinite(values).all():
            return None
        return tuple(map(tuple, values.astype(np.float64, copy=False).tolist()))
    out = _rows_fast(values, n, float)
    # The sum of all items is NaN or infinite when any item is (it may also overflow:
    # then the loop decides).
    if out is None or not math.isfinite(sum(map(sum, out))):
        return None
    return out


def _vecs(values: Sequence[Sequence[float]], n: int, what: str) -> tuple[tuple[float, ...], ...]:
    fast = _vecs_fast(values, n)
    if fast is not None:
        return fast
    out = []
    for i, v in enumerate(values):
        if len(v) != n:
            raise ValueError(f"{what}[{i}] must have {n} components, got {len(v)}")
        t = tuple(float(c) for c in v)
        if not all(math.isfinite(c) for c in t):
            raise ValueError(f"{what}[{i}] is not finite: {t}")
        out.append(t)
    return tuple(out)


def _colors_fast(values: Any) -> tuple[Rgba, ...] | None:
    out = _rows_fast(values, 4, int)
    if out is None:
        return None
    flat = list(chain.from_iterable(out))
    # Every component an integer already (int() changed nothing) and within 0..255.
    if flat != list(chain.from_iterable(values)) or min(flat) < 0 or max(flat) > 255:
        return None
    return out


def _triangles_fast(values: Any, n: int) -> tuple[Tri, ...] | None:
    out = _rows_fast(values, 3, int)
    if out is None:
        return None
    flat = list(chain.from_iterable(out))
    if min(flat) < 0 or max(flat) >= n:
        return None
    return out


@dataclass(frozen=True, slots=True)
class Material:
    """Surface colour (RGBA 0..255) and an optional texture name (no extension).

    ``ambient`` and ``diffuse``: the material's lighting coefficients when they differ
    from the writer's default for the model (None: the writer's value). Stock tree
    materials use 1.0 and 1.0 while the terrain tiles are written with 0.0 (prelit
    colours only), so a tree drawn inside a tile carries its own values."""

    color: Rgba = (255, 255, 255, 255)
    texture: str | None = None
    ambient: float | None = None
    diffuse: float | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "color", _rgba(self.color, "material color"))
        for name in ("ambient", "diffuse"):
            value = getattr(self, name)
            if value is not None and not (math.isfinite(value) and 0.0 <= value <= 1.0):
                raise ValueError(f"material {name} must be None or 0..1, got {value}")
        if self.texture is not None and not self.texture:
            raise ValueError("material texture must be None or a non-empty name")


@dataclass(frozen=True, slots=True)
class TriMesh:
    """Vertex positions, triangle indices and optional per-vertex attributes.

    Lists are accepted and stored as tuples, so a TriMesh is immutable and hashable.
    """

    positions: Sequence[Vec3]
    triangles: Sequence[Tri]
    normals: Sequence[Vec3] | None = None
    uvs: Sequence[Vec2] | None = None
    colors: Sequence[Rgba] | None = None
    material: Material = field(default_factory=Material)
    materials: Sequence[Material] | None = None
    face_materials: Sequence[int] | None = None

    def __post_init__(self) -> None:
        positions = _vecs(self.positions, 3, "positions")
        n = len(positions)
        if n == 0:
            raise ValueError("mesh has no vertices")
        tris = _triangles_fast(self.triangles, n)
        if tris is None:
            checked = []
            for i, t in enumerate(self.triangles):
                if len(t) != 3:
                    raise ValueError(f"triangles[{i}] must have 3 indices, got {len(t)}")
                a, b, c = (int(x) for x in t)
                if not (0 <= a < n and 0 <= b < n and 0 <= c < n):
                    raise ValueError(f"triangles[{i}] = {tuple(t)} indexes outside 0..{n - 1}")
                checked.append((a, b, c))
            if not checked:
                raise ValueError("mesh has no triangles")
            tris = tuple(checked)
        object.__setattr__(self, "positions", positions)
        object.__setattr__(self, "triangles", tris)
        for name, size in (("normals", 3), ("uvs", 2)):
            values = getattr(self, name)
            if values is not None:
                vecs = _vecs(values, size, name)
                if len(vecs) != n:
                    raise ValueError(f"{name} has {len(vecs)} entries for {n} vertices")
                object.__setattr__(self, name, vecs)
        if self.colors is not None:
            colors = _colors_fast(self.colors)
            if colors is None:
                colors = tuple(_rgba(c, f"colors[{i}]") for i, c in enumerate(self.colors))
            if len(colors) != n:
                raise ValueError(f"colors has {len(colors)} entries for {n} vertices")
            object.__setattr__(self, "colors", colors)
        if (self.materials is None) != (self.face_materials is None):
            raise ValueError("materials and face_materials go together")
        if self.materials is not None and self.face_materials is not None:
            mats = tuple(self.materials)
            if not mats or not all(isinstance(m, Material) for m in mats):
                raise ValueError("materials must be a non-empty list of Material")
            faces = tuple(map(int, self.face_materials))
            if len(faces) != len(tris):
                raise ValueError(
                    f"face_materials has {len(faces)} entries for {len(tris)} triangles"
                )
            if min(faces) < 0 or max(faces) >= len(mats):
                raise ValueError(f"face_materials index outside 0..{len(mats) - 1}")
            object.__setattr__(self, "materials", mats)
            object.__setattr__(self, "face_materials", faces)

    @classmethod
    def _trusted(
        cls,
        positions: tuple[Vec3, ...],
        triangles: tuple[Tri, ...],
        *,
        normals: tuple[Vec3, ...] | None = None,
        uvs: tuple[Vec2, ...] | None = None,
        colors: tuple[Rgba, ...] | None = None,
        material: Material | None = None,
        materials: tuple[Material, ...] | None = None,
        face_materials: tuple[int, ...] | None = None,
    ) -> TriMesh:
        """A mesh from fields already in the form ``__post_init__`` stores (tuples of
        floats, of ints in range, of RGBA ints; one entry per vertex or triangle), such
        as the fields of meshes that were checked when they were made: not checked
        again. For this module's own merges; outside input goes through the
        constructor."""
        self = object.__new__(cls)
        object.__setattr__(self, "positions", positions)
        object.__setattr__(self, "triangles", triangles)
        object.__setattr__(self, "normals", normals)
        object.__setattr__(self, "uvs", uvs)
        object.__setattr__(self, "colors", colors)
        object.__setattr__(self, "material", Material() if material is None else material)
        object.__setattr__(self, "materials", materials)
        object.__setattr__(self, "face_materials", face_materials)
        return self

    def material_list(self) -> tuple[Material, ...]:
        """Every material of the mesh (one, unless ``materials`` is given)."""
        return tuple(self.materials) if self.materials is not None else (self.material,)

    def face_material_list(self) -> tuple[int, ...]:
        """Each triangle's index into ``material_list()``."""
        if self.face_materials is not None:
            return tuple(self.face_materials)
        return (0,) * len(self.triangles)

    @property
    def vertex_count(self) -> int:
        return len(self.positions)

    @property
    def triangle_count(self) -> int:
        return len(self.triangles)

    def bounds(self) -> tuple[Vec3, Vec3]:
        """Axis-aligned (min, max) over all positions."""
        xs, ys, zs = zip(*self.positions, strict=True)
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def bounding_sphere(points: Sequence[Vec3]) -> tuple[Vec3, float]:
    """Centre of the AABB and the radius that encloses every point from it.

    Not the minimal sphere, but deterministic and always enclosing. The radius gets a
    1 mm margin so storing it as float32 cannot cut a vertex off.
    """
    xs, ys, zs = zip(*points, strict=True)
    centre = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, (min(zs) + max(zs)) / 2)
    radius = max(math.dist(centre, p) for p in points)
    return centre, radius + 0.001


def merge_meshes(parts: Sequence[TriMesh]) -> TriMesh:
    """One mesh from several, keeping each triangle's material.

    Materials are listed in first-seen order (equal materials are shared). A part
    without UVs gets (0, 0) and one without colours gets white, when any other part
    has them. Normals are kept only if every part has them. Triangle order is the
    parts' order.
    """
    if not parts:
        raise ValueError("nothing to merge")
    want_uvs = any(p.uvs is not None for p in parts)
    want_colors = any(p.colors is not None for p in parts)
    want_normals = all(p.normals is not None for p in parts)
    positions: list[Vec3] = []
    triangles: list[Tri] = []
    uvs: list[Vec2] = []
    colors: list[Rgba] = []
    normals: list[Vec3] = []
    materials: list[Material] = []
    faces: list[int] = []
    for part in parts:
        base = len(positions)
        positions.extend(part.positions)
        if base:
            triangles.extend((a + base, b + base, c + base) for a, b, c in part.triangles)
        else:
            triangles.extend(part.triangles)
        n = part.vertex_count
        if want_uvs:
            uvs.extend(part.uvs if part.uvs is not None else [(0.0, 0.0)] * n)
        if want_colors:
            colors.extend(part.colors if part.colors is not None else [(255, 255, 255, 255)] * n)
        if want_normals and part.normals is not None:
            normals.extend(part.normals)
        remap = []
        for material in part.material_list():
            if material not in materials:
                materials.append(material)
            remap.append(materials.index(material))
        faces.extend(remap[i] for i in part.face_material_list())
    single = len(materials) == 1
    if not all(type(p) is TriMesh for p in parts):
        return TriMesh(
            positions=positions,
            triangles=triangles,
            normals=normals if want_normals else None,
            uvs=uvs if want_uvs else None,
            colors=colors if want_colors else None,
            material=materials[0] if single else Material(),
            materials=None if single else materials,
            face_materials=None if single else faces,
        )
    # Every part was checked when it was made, so the merged fields are in checked form
    # already: indices shifted into range, (0, 0) and white as the checks store them.
    return TriMesh._trusted(
        tuple(positions),
        tuple(triangles),
        normals=tuple(normals) if want_normals else None,
        uvs=tuple(uvs) if want_uvs else None,
        colors=tuple(colors) if want_colors else None,
        material=materials[0] if single else Material(),
        materials=None if single else tuple(materials),
        face_materials=None if single else tuple(faces),
    )


@dataclass(frozen=True, eq=False)
class MeshArrays:
    """A mesh as NumPy arrays, for models too large for ``TriMesh`` tuples (forest
    stands: tens of thousands of vertices per tile). Same conventions as ``TriMesh``:
    counter-clockwise front faces, one entry per position in each optional array,
    ``face_materials`` indexes ``materials``. ``uvs`` and ``colors`` are both
    present or both absent per part when joined (``join_arrays`` fills a missing one
    with (0, 0) and white). Arrays are not copied; do not change them afterwards."""

    positions: Any
    """(n, 3) float64."""
    triangles: Any
    """(m, 3) int64."""
    face_materials: Any
    """(m,) int64."""
    materials: tuple[Material, ...]
    uvs: Any = None
    """(n, 2) float64 or None."""
    colors: Any = None
    """(n, 4) uint8 or None."""
    normals: Any = None
    """(n, 3) float64 or None."""

    def __post_init__(self) -> None:
        pos = np.asarray(self.positions, dtype=np.float64).reshape(-1, 3)
        tri = np.asarray(self.triangles, dtype=np.int64).reshape(-1, 3)
        faces = np.asarray(self.face_materials, dtype=np.int64).reshape(-1)
        n = len(pos)
        if n == 0 or len(tri) == 0:
            raise ValueError("mesh has no vertices or no triangles")
        if not np.isfinite(pos).all():
            raise ValueError("positions are not finite")
        if tri.min() < 0 or tri.max() >= n:
            raise ValueError(f"triangles index outside 0..{n - 1}")
        if len(faces) != len(tri):
            raise ValueError(f"face_materials has {len(faces)} entries for {len(tri)} triangles")
        mats = tuple(self.materials)
        if not mats or not all(isinstance(m, Material) for m in mats):
            raise ValueError("materials must be a non-empty list of Material")
        if faces.min() < 0 or faces.max() >= len(mats):
            raise ValueError(f"face_materials index outside 0..{len(mats) - 1}")
        object.__setattr__(self, "positions", pos)
        object.__setattr__(self, "triangles", tri)
        object.__setattr__(self, "face_materials", faces)
        object.__setattr__(self, "materials", mats)
        for name, size, kind in (("uvs", 2, np.float64), ("normals", 3, np.float64)):
            value = getattr(self, name)
            if value is not None:
                arr = np.asarray(value, dtype=kind).reshape(-1, size)
                if len(arr) != n or not np.isfinite(arr).all():
                    raise ValueError(f"{name} must be finite with one entry per vertex")
                object.__setattr__(self, name, arr)
        if self.colors is not None:
            raw = np.asarray(self.colors)
            if raw.size and (raw.min() < 0 or raw.max() > 255):
                raise ValueError("colors must be 0..255")
            arr = raw.astype(np.uint8).reshape(-1, 4)
            if len(arr) != n:
                raise ValueError("colors must have one entry per vertex")
            object.__setattr__(self, "colors", arr)

    @property
    def vertex_count(self) -> int:
        return len(self.positions)

    @property
    def triangle_count(self) -> int:
        return len(self.triangles)

    @staticmethod
    def from_trimesh(mesh: TriMesh) -> MeshArrays:
        return MeshArrays(
            positions=np.array(mesh.positions, dtype=np.float64),
            triangles=np.array(mesh.triangles, dtype=np.int64),
            face_materials=np.array(mesh.face_material_list(), dtype=np.int64),
            materials=mesh.material_list(),
            uvs=None if mesh.uvs is None else np.array(mesh.uvs, dtype=np.float64),
            colors=None if mesh.colors is None else np.array(mesh.colors, dtype=np.uint8),
            normals=None if mesh.normals is None else np.array(mesh.normals, dtype=np.float64),
        )


def join_arrays(parts: Sequence[MeshArrays]) -> MeshArrays:
    """One mesh from several, as ``merge_meshes`` does (materials in first-seen order,
    equal ones shared; missing UVs (0, 0), missing colours white, normals only if every
    part has them)."""
    if not parts:
        raise ValueError("nothing to join")
    want_uvs = any(p.uvs is not None for p in parts)
    want_colors = any(p.colors is not None for p in parts)
    want_normals = all(p.normals is not None for p in parts)
    materials: list[Material] = []
    pos, tri, faces, uvs, cols, nrm = [], [], [], [], [], []
    base = 0
    for part in parts:
        remap = []
        for m in part.materials:
            if m not in materials:
                materials.append(m)
            remap.append(materials.index(m))
        n = part.vertex_count
        pos.append(part.positions)
        tri.append(part.triangles + base)
        faces.append(np.asarray(remap, dtype=np.int64)[part.face_materials])
        if want_uvs:
            uvs.append(part.uvs if part.uvs is not None else np.zeros((n, 2)))
        if want_colors:
            cols.append(
                part.colors if part.colors is not None else np.full((n, 4), 255, dtype=np.uint8)
            )
        if want_normals:
            nrm.append(part.normals)
        base += n
    return MeshArrays(
        positions=np.concatenate(pos),
        triangles=np.concatenate(tri),
        face_materials=np.concatenate(faces),
        materials=tuple(materials),
        uvs=np.concatenate(uvs) if want_uvs else None,
        colors=np.concatenate(cols) if want_colors else None,
        normals=np.concatenate(nrm) if want_normals else None,
    )


def group_rows(key: Any) -> tuple[Any, Any]:
    """Equal rows of the (n, k) int64 array ``key``: (first, inverse), the smallest row
    index of each group and each row's group. The groups and their first rows are those
    of ``np.unique(key, axis=0, return_index=True, return_inverse=True)``; only the
    numbering of the groups may differ.

    Faster than that: each column is shifted to start at 0 and the columns are packed
    into as few 63-bit words as their ranges allow (each value keeps its own bits, so
    rows are equal exactly when their words are), then sorted stably, so the first row
    of each run of equal words is the group's smallest index."""
    key = np.asarray(key, dtype=np.int64)
    n, k = key.shape
    if n == 0 or k == 0 or ((key.max(axis=0) - key.min(axis=0)) < 0).any():
        # Nothing to pack, or a range past int64 (wrapped): the plain way.
        _, first, inverse = np.unique(key, axis=0, return_index=True, return_inverse=True)
        return first, inverse.reshape(-1)
    lo = key.min(axis=0)
    span = key.max(axis=0) - lo
    words: list[Any] = []
    word = None
    used = 0
    for c in range(k):
        bits = int(span[c]).bit_length()
        col = key[:, c] - lo[c]
        if word is None or used + bits > 63:
            if word is not None:
                words.append(word)
            word = col
            used = bits
        else:
            word = (word << bits) | col
            used += bits
    if word is not None:
        words.append(word)
    change = np.zeros(n, dtype=bool)
    change[:1] = True
    perm = np.argsort(words[0], kind="stable") if len(words) == 1 else np.lexsort(words[::-1])
    for w in words:
        sw = w[perm]
        change[1:] |= sw[1:] != sw[:-1]
    first = perm[change]
    inverse = np.empty(n, dtype=np.int64)
    inverse[perm] = np.cumsum(change) - 1
    return first, inverse


POSITION_STEP_M = 1.0e-4
"""Welding grid for positions: vertices closer than this are one (0.1 mm)."""
UV_STEP = 1.0e-5


def weld(mesh: TriMesh | MeshArrays) -> MeshArrays:
    """The same triangles with every set of vertices that agree in position (to 0.1 mm),
    UV (to 1e-5), colour and normal (to 1e-4) shared as one vertex. Generated pieces are
    written as separate triangles (three vertices each); a model holds at most 65,535
    vertices, so sharing them is the first saving and costs nothing in looks or
    collision. Triangles that collapse (two corners on one vertex) are dropped. The
    result does not depend on the input's vertex order beyond the triangle order,
    which is kept: vertices are numbered in order of first use."""
    arr = MeshArrays.from_trimesh(mesh) if isinstance(mesh, TriMesh) else mesh
    cols = [np.rint(arr.positions / POSITION_STEP_M).astype(np.int64)]
    if arr.uvs is not None:
        cols.append(np.rint(arr.uvs / UV_STEP).astype(np.int64))
    if arr.colors is not None:
        cols.append(arr.colors.astype(np.int64))
    if arr.normals is not None:
        cols.append(np.rint(arr.normals * 1.0e4).astype(np.int64))
    first, inverse = group_rows(np.concatenate(cols, axis=1))
    tri = inverse[arr.triangles]
    ok = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2])
    tri = tri[ok]
    faces = arr.face_materials[ok]
    # Number the kept vertices in order of first use by the triangles.
    flat = tri.reshape(-1)
    used, at = np.unique(flat, return_index=True)
    order = used[np.argsort(at, kind="stable")]
    remap = np.full(len(first), -1, dtype=np.int64)
    remap[order] = np.arange(len(order))
    src = first[order]
    return MeshArrays(
        positions=arr.positions[src],
        triangles=remap[tri],
        face_materials=faces,
        materials=arr.materials,
        uvs=None if arr.uvs is None else arr.uvs[src],
        colors=None if arr.colors is None else arr.colors[src],
        normals=None if arr.normals is None else arr.normals[src],
    )
