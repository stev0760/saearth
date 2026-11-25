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

Plain tuples, no NumPy: writers walk the data once, so this is not a hot loop yet.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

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


def _vecs(values: Sequence[Sequence[float]], n: int, what: str) -> tuple[tuple[float, ...], ...]:
    out = []
    for i, v in enumerate(values):
        if len(v) != n:
            raise ValueError(f"{what}[{i}] must have {n} components, got {len(v)}")
        t = tuple(float(c) for c in v)
        if not all(math.isfinite(c) for c in t):
            raise ValueError(f"{what}[{i}] is not finite: {t}")
        out.append(t)
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Material:
    """Surface colour (RGBA 0..255) and an optional texture name (no extension)."""

    color: Rgba = (255, 255, 255, 255)
    texture: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "color", _rgba(self.color, "material color"))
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
        tris = []
        for i, t in enumerate(self.triangles):
            if len(t) != 3:
                raise ValueError(f"triangles[{i}] must have 3 indices, got {len(t)}")
            a, b, c = (int(x) for x in t)
            if not (0 <= a < n and 0 <= b < n and 0 <= c < n):
                raise ValueError(f"triangles[{i}] = {tuple(t)} indexes outside 0..{n - 1}")
            tris.append((a, b, c))
        if not tris:
            raise ValueError("mesh has no triangles")
        object.__setattr__(self, "positions", positions)
        object.__setattr__(self, "triangles", tuple(tris))
        for name, size in (("normals", 3), ("uvs", 2)):
            values = getattr(self, name)
            if values is not None:
                vecs = _vecs(values, size, name)
                if len(vecs) != n:
                    raise ValueError(f"{name} has {len(vecs)} entries for {n} vertices")
                object.__setattr__(self, name, vecs)
        if self.colors is not None:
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
            faces = tuple(int(i) for i in self.face_materials)
            if len(faces) != len(tris):
                raise ValueError(
                    f"face_materials has {len(faces)} entries for {len(tris)} triangles"
                )
            if any(not 0 <= i < len(mats) for i in faces):
                raise ValueError(f"face_materials index outside 0..{len(mats) - 1}")
            object.__setattr__(self, "materials", mats)
            object.__setattr__(self, "face_materials", faces)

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
        triangles.extend((a + base, b + base, c + base) for a, b, c in part.triangles)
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
