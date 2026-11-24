"""COL3 writer: one collision model with a face mesh (San Andreas PC).

The byte layout is rwfury's (``Col.to_bytes``), which reproduced most stock COL3
models byte for byte in the audit. This module adds what rwfury does not check or
compute: vertex range, counts, names, bounds, face order and unused vertices.

COL3 stores vertices as int16 in 1/128 m, so every vertex must lie within about
+-256 m of the model origin. Meshes must be built around a local origin (tile centre,
including a local Z); out-of-range input raises instead of being clamped.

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
    """The rwfury model ``write_col`` serialises. Exposed for tests and inspection."""
    check_model_name(model_name)
    _byte(light, "face light")
    if materials is None:
        materials = [0] * mesh.triangle_count
    if len(materials) != mesh.triangle_count:
        raise ValueError(f"{len(materials)} face materials for {mesh.triangle_count} triangles")
    if mesh.triangle_count > MAX_FACES:
        raise ValueError(f"{mesh.triangle_count} faces; a COL3 model holds at most 65535")

    # Keep only referenced vertices, in input order, so the file holds no unused
    # vertices (readers infer the vertex count from the highest face index).
    used = sorted({i for tri in mesh.triangles for i in tri})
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
            material=_byte(int(m), f"face {i} material"),
            light=light,
        )
        for i, ((a, b, c), m) in enumerate(zip(mesh.triangles, materials, strict=True))
    ]

    xs, ys, zs = zip(*vertices, strict=True)
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    centre = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
    radius = max(math.dist(centre, v) for v in vertices) + 0.001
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
