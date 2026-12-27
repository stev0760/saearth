"""Paved areas drawn as their own draped surface: car parks with crisp edges.

The ground classes are per 12.5 m cell, so a car park drawn only through the ground
texture has stepped edges and grass where a lot covers less than half a cell. This
stage drapes each lot polygon onto the terrain mesh the way roads are draped
(``_roaddrape``), split at tile lines, ``LOT_LIFT_M`` above the ground: below the road
surface (5 cm), so aisles drawn as service roads stay on top. Drawn only, not added to
collision (the ground under it carries the ``PAVED`` surface). On a graded car park
(``carparks``) the ground under it is the lot's plane, so the collision is the surface
drawn, ``LOT_LIFT_M`` under it; the flush aisles' road surface lies the road's own lift
over the same ground and joins the tile's collision as every road surface does.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _roaddrape, _roadmesh
from saearth.generate._buildgeom import triangulate
from saearth.generate._roadgrade import GridSpec
from saearth.generate._roadmesh import RoadTileMesh
from saearth.model.coords import CORE_HALF_M, TILE_M

F64 = NDArray[np.float64]

LOT_LIFT_M = 0.03
UV_M = 10.0
"""Metres per texture repeat; UVs are world metres over this."""
LOT_COLOR = (90, 90, 92, 255)


@dataclass(frozen=True, eq=False)
class PavedMeshes:
    tiles: dict[int, RoadTileMesh] = field(default_factory=dict)
    areas: int = 0
    triangles: int = 0
    skipped: tuple[tuple[str, str], ...] = ()


def _signed_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2


def _ccw(ring: F64) -> F64:
    r = np.asarray(ring, dtype=np.float64)
    out: F64 = r if _signed_area(r) > 0 else r[::-1]
    return out


def paved_area_meshes(
    areas: Sequence[tuple[str, Sequence[F64]]],
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    lift: float = LOT_LIFT_M,
    uv_m: float = UV_M,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
) -> PavedMeshes:
    """Draped meshes per tile for ``areas`` given as (id, rings): the largest ring is
    the outline, the others holes. Areas outside the grid or that cannot be
    triangulated are listed in ``skipped``."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h.shape[0], h.shape[1])
    none = np.zeros((0, 3))
    pieces: list[_roadmesh._Piece] = []
    skipped: list[tuple[str, str]] = []
    lo, hi = extent
    for area_id, rings in sorted(areas, key=lambda a: a[0]):
        rs = [np.asarray(r, dtype=np.float64)[:, :2] for r in rings if len(r) >= 3]
        if not rs:
            skipped.append((area_id, "no ring"))
            continue
        outer = max(rs, key=lambda r: abs(_signed_area(r)))
        if (
            outer[:, 0].min() < lo
            or outer[:, 0].max() > hi
            or outer[:, 1].min() < lo
            or outer[:, 1].max() > hi
        ):
            skipped.append((area_id, "outside the core"))
            continue
        holes = [_ccw(r)[::-1] for r in rs if r is not outer]
        result = triangulate(_ccw(outer), holes)
        if result is None:
            skipped.append((area_id, "could not triangulate"))
            continue
        pts, tris = result
        pos = np.column_stack([pts, np.full(len(pts), -1.0e6)])
        uvs = pts / uv_m
        d = _roaddrape.drape_piece(
            spec, h, pos, uvs, tris.astype(np.int64), none, lift=lift, hold=0.0
        )
        if d is None:
            skipped.append((area_id, "nothing inside the grid"))
            continue
        pieces.append(_roadmesh._Piece(d.positions, d.uvs, LOT_COLOR, d.triangles))
    stats = _roadmesh._Stats()
    tiles = _roadmesh._finish(_roadmesh._tile(pieces, tile_m, extent, stats))
    return PavedMeshes(
        tiles=tiles,
        areas=len(pieces),
        triangles=sum(int(m.triangles.shape[0]) for m in tiles.values()),
        skipped=tuple(skipped),
    )
