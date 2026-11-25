"""COL3 writer: one collision model with a face mesh (San Andreas PC).

The byte layout is rwfury's (``Col.to_bytes``), which reproduced most stock COL3
models byte for byte in the audit. This module adds what rwfury does not check or
compute: vertex range, counts, names, bounds, face order and unused vertices.

COL3 stores vertices as int16 in 1/128 m, so every vertex must lie within about
+-256 m of the model origin. Meshes must be built around a local origin (tile centre,
including a local Z); out-of-range input raises instead of being clamped.

Faces of zero area (after quantisation) are left out. The game computes each face's
plane when it loads the model; for a zero-area face the normal comes out as the unit
x axis, and a face whose corners share y and z then passes the game's inside test
everywhere on the plane x = const: an invisible north-south wall across the whole model
(seen in game, docs/spikes/13-invisible-walls.md). Other zero-area faces act as thin
line segments. Neither is ever wanted, so ``build_col_model`` drops them all.

Not written: spheres, boxes, face groups and the shadow mesh. Stock models with more
than 80 faces always carry face groups (a lookup speed-up); see the audit.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

from rwfury import Col, ColBounds, ColFace, ColModel

from ._rwnames import check_model_name
from .mesh import TriMesh, Vec3

COL_SCALE = 128.0
COL_LIMIT_M = 32767 / COL_SCALE  # 255.99 m
MAX_FACES = 0xFFFF  # u16 face count in the header
MAX_VERTICES = 0xFFFF  # u16 vertex indices
# The bounding box is written this much larger than the vertices on every side. The game
# treats a model's box as open at its faces: a vertical line exactly on a tile seam
# (x or y a multiple of 250 m) missed both tiles, while lines 1 cm off the seam and on
# shared edges inside a tile hit (docs/spikes/13-invisible-walls.md).
BOUNDS_PAD_M = 0.05
# Most common face light byte in stock SA COL3 faces (sampled). Effect not verified in game.
DEFAULT_FACE_LIGHT = 15


def _quantise(v: float, axis: str, index: int) -> float:
    q = round(v * COL_SCALE)
    if not -32768 <= q <= 32767:
        raise ValueError(
            f"vertex {index} {axis}={v:.3f} m is outside the COL3 range of +-{COL_LIMIT_M:.2f} m "
            "around the model origin; build the mesh around a local origin"
        )
    return q / COL_SCALE


def _cross_is_zero(a: Vec3, b: Vec3, c: Vec3) -> bool:
    """True when the triangle has zero area. Exact for quantised corners: differences are
    multiples of 1/128 m, so the products are exact in floating point."""
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    return uy * vz - uz * vy == 0 and uz * vx - ux * vz == 0 and ux * vy - uy * vx == 0


def degenerate_faces(mesh: TriMesh) -> list[int]:
    """Indices of the triangles that have zero area once quantised to the COL3 grid (the
    faces ``build_col_model`` leaves out). Raises like ``build_col_model`` for corners out
    of range."""
    cache: dict[int, Vec3] = {}

    def q(i: int) -> Vec3:
        if i not in cache:
            x, y, z = mesh.positions[i]
            cache[i] = (_quantise(x, "x", i), _quantise(y, "y", i), _quantise(z, "z", i))
        return cache[i]

    return [k for k, (a, b, c) in enumerate(mesh.triangles) if _cross_is_zero(q(a), q(b), q(c))]


def _byte(value: int, what: str) -> int:
    if not 0 <= value <= 255:
        raise ValueError(f"{what} must be 0..255, got {value}")
    return value


def build_col_model(
    mesh: TriMesh,
    *,
    model_name: str,
    materials: Sequence[int] | None = None,
    light: int = DEFAULT_FACE_LIGHT,
) -> ColModel:
    """The rwfury model ``write_col`` serialises. Exposed for tests and inspection.

    Faces of zero area after quantisation are dropped (see the module notes); the result
    may therefore hold fewer faces than ``mesh`` has triangles. Raises if none is left."""
    check_model_name(model_name)
    _byte(light, "face light")
    if materials is None:
        materials = [0] * mesh.triangle_count
    if len(materials) != mesh.triangle_count:
        raise ValueError(f"{len(materials)} face materials for {mesh.triangle_count} triangles")
    if mesh.triangle_count > MAX_FACES:
        raise ValueError(f"{mesh.triangle_count} faces; a COL3 model holds at most 65535")

    for i, m in enumerate(materials):
        _byte(int(m), f"face {i} material")
    dropped = set(degenerate_faces(mesh))
    kept = [
        (tri, m)
        for k, (tri, m) in enumerate(zip(mesh.triangles, materials, strict=True))
        if k not in dropped
    ]
    if not kept:
        raise ValueError(f"{model_name}: every face has zero area")

    # Keep only referenced vertices, in input order, so the file holds no unused
    # vertices (readers infer the vertex count from the highest face index).
    used = sorted({i for tri, _ in kept for i in tri})
    remap = {old: new for new, old in enumerate(used)}
    if len(remap) > MAX_VERTICES:
        raise ValueError(f"{len(remap)} vertices; a COL3 model holds at most 65535")
    vertices: list[Vec3] = []
    for old in remap:
        x, y, z = mesh.positions[old]
        vertices.append((_quantise(x, "x", old), _quantise(y, "y", old), _quantise(z, "z", old)))

    # Stock SA COL3 faces are stored clockwise seen from the front (the cross product
    # (b - a) x (c - a) points into the surface), the opposite of the DFF order. A
    # counter-clockwise TriMesh triangle (a, b, c) is therefore stored as (a, c, b).
    faces = [
        ColFace(
            a=remap[a],
            b=remap[c],
            c=remap[b],
            material=int(m),
            light=light,
        )
        for (a, b, c), m in kept
    ]

    xs, ys, zs = zip(*vertices, strict=True)
    lo = (min(xs) - BOUNDS_PAD_M, min(ys) - BOUNDS_PAD_M, min(zs) - BOUNDS_PAD_M)
    hi = (max(xs) + BOUNDS_PAD_M, max(ys) + BOUNDS_PAD_M, max(zs) + BOUNDS_PAD_M)
    centre = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    radius = max(math.dist(centre, v) for v in vertices) + BOUNDS_PAD_M
    return ColModel(
        name=model_name,
        model_id=0,
        version=3,
        bounds=ColBounds(center=centre, radius=radius, min=lo, max=hi),
        vertices=vertices,
        faces=faces,
    )


def write_col(
    mesh: TriMesh,
    path: Path,
    *,
    model_name: str,
    materials: Sequence[int] | None = None,
    light: int = DEFAULT_FACE_LIGHT,
) -> None:
    """Write ``mesh`` as a one-model COL3 file.

    ``materials`` is one SA surface material id per triangle (default 0 for all);
    ``light`` is the face light byte used for every face.
    """
    col = Col()
    col.models = [build_col_model(mesh, model_name=model_name, materials=materials, light=light)]
    Path(path).write_bytes(col.to_bytes())
