"""A small game-neutral triangle mesh, the input of the DFF and COL writers.

Conventions:

- Units are metres in the model's own frame: +X east, +Y north, +Z up (the SA frame).
- Triangles are wound counter-clockwise when seen from their front side (the side
  their normal points to), the usual right-handed convention. The writers convert to
  whatever order each SA format stores.
- Optional per-vertex arrays (normals, UVs, colours) have one entry per position.
- One material per mesh. Split a model into several meshes for several materials.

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
