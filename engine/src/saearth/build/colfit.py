"""Collision triangles that fit their tile model's coordinate range.

A COL3 collision model stores vertices as 16-bit fixed point, so every vertex must lie
within about 256 m of the model's origin (the tile centre). Collision assigned to a
tile whole (a building by its centroid, a structure primitive by its middle) can reach
past that: York's largest mapped buildings are 400 m long (docs/spikes/59). Before the
tile models are written, ``refit`` moves every triangle that reaches past ``REACH_M``
of its tile's centre to the tile holding its centroid, after cutting it into pieces of
at most ``PIECE_M`` (so a piece always fits its new tile). Nothing is clamped or
dropped. ``check_part`` is the writer's guard: it names the tile, the model and the
features at the offending vertex.

Deterministic: tiles in index order, triangles in their stored order, pieces in a fixed
split order.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.model import coords

F64 = NDArray[np.float64]

REACH_M = 240.0
"""A collision vertex may lie this far from its tile's centre (COL3: 255.99 m; margin
for the model's own bounds)."""
PIECE_M = 100.0
"""Moved triangles are cut until no plan edge is longer than this: a piece whose
centroid lies in a tile (at most 125 m from its centre on each axis) then reaches at
most 125 + 100 m < ``REACH_M`` on each axis."""


def tile_centre(index: int) -> tuple[float, float]:
    b = coords.tile_bounds(index)
    return (b.min_x + b.max_x) / 2.0, (b.min_y + b.max_y) / 2.0


def subdivide(tris: F64, max_len: float = PIECE_M) -> tuple[F64, NDArray[np.int64]]:
    """Triangles (n, 3, 3) cut at the midpoint of their longest plan edge until no plan
    edge is longer than ``max_len``: (pieces (m, 3, 3), source index per piece)."""
    out: list[F64] = []
    src: list[int] = []
    stack = [(i, t) for i, t in reversed(list(enumerate(np.asarray(tris, dtype=np.float64))))]
    while stack:
        i, t = stack.pop()
        e = [float(np.hypot(*(t[(k + 1) % 3, :2] - t[k, :2]))) for k in range(3)]
        k = int(np.argmax(e))
        if e[k] <= max_len:
            out.append(t)
            src.append(i)
            continue
        a, b, c = t[k], t[(k + 1) % 3], t[(k + 2) % 3]
        m = (a + b) / 2.0
        # Same winding as the source triangle.
        stack.append((i, np.array([m, b, c])))
        stack.append((i, np.array([a, m, c])))
    if not out:
        return np.zeros((0, 3, 3)), np.zeros(0, dtype=np.int64)
    return np.stack(out), np.asarray(src, dtype=np.int64)


def _too_far(tris: F64, centre: tuple[float, float], reach: float) -> NDArray[np.bool_]:
    d = np.abs(tris[:, :, :2] - np.asarray(centre)[None, None, :])
    out: NDArray[np.bool_] = (d > reach).any(axis=(1, 2))
    return out


def refit_triangles(
    tiles: Mapping[int, tuple[F64, NDArray[Any] | None]], reach: float = REACH_M
) -> tuple[dict[int, tuple[F64, NDArray[Any] | None]], int]:
    """``tiles``: tile -> (triangles (n, 3, 3) in local metres, per-triangle values or
    None). Returns the same with far triangles cut and moved (module notes), and how
    many source triangles moved."""
    kept: dict[int, list[tuple[F64, NDArray[Any] | None]]] = {}
    moved = 0
    for t in sorted(tiles):
        tris, attr = tiles[t]
        tris = np.asarray(tris, dtype=np.float64).reshape(-1, 3, 3)
        far = _too_far(tris, tile_centre(t), reach) if tris.shape[0] else np.zeros(0, bool)
        kept.setdefault(t, []).append((tris[~far], None if attr is None else attr[~far]))
        if not far.any():
            continue
        moved += int(far.sum())
        pieces, src = subdivide(tris[far])
        pattr = None if attr is None else attr[far][src]
        cen = pieces[:, :, :2].mean(axis=1)
        dest = np.array(
            [coords.tile_index(*coords.clamp_to_core(float(x), float(y))) for x, y in cen],
            dtype=np.int64,
        )
        for d in sorted(set(int(v) for v in dest)):
            sel = dest == d
            kept.setdefault(d, []).append((pieces[sel], None if pattr is None else pattr[sel]))
    out: dict[int, tuple[F64, NDArray[Any] | None]] = {}
    for t in sorted(kept):
        parts = [p for p in kept[t] if p[0].shape[0]]
        if not parts:
            continue
        tris = np.concatenate([p[0] for p in parts])
        attrs = [p[1] for p in parts]
        attr = None if any(a is None for a in attrs) else np.concatenate(attrs)  # type: ignore[arg-type]
        out[t] = (tris, attr)
    return out, moved


def refit_building_tiles[T](tiles: Mapping[int, T]) -> tuple[dict[int, T], int]:
    """``BuildingTileMesh`` collision tiles (indexed positions, no colours or UVs)."""
    raw: dict[int, tuple[F64, NDArray[Any] | None]] = {}
    proto: dict[int, Any] = {}
    for t, m in tiles.items():
        pos = np.asarray(m.positions, dtype=np.float64)  # type: ignore[attr-defined]
        tri = np.asarray(m.triangles, dtype=np.int64)  # type: ignore[attr-defined]
        raw[t] = (pos[tri], None)
        proto[t] = m
    fitted, moved = refit_triangles(raw)
    if moved == 0:
        return dict(tiles), 0
    template = next(iter(proto.values()))
    out: dict[int, T] = {}
    for t, (tris, _) in fitted.items():
        n = tris.shape[0]
        out[t] = dataclasses.replace(
            proto.get(t, template),
            tile=t,
            positions=tris.reshape(-1, 3),
            triangles=np.arange(3 * n, dtype=np.int64).reshape(-1, 3),
            colors=None,
            uvs=None,
            face_looks=None,
        )
    return out, moved


def refit_collision_tiles[T](tiles: Mapping[int, T]) -> tuple[dict[int, T], int]:
    """``bridges.CollisionTile`` tiles (triangle soup with a surface per triangle)."""
    raw: dict[int, tuple[F64, NDArray[Any] | None]] = {}
    proto: dict[int, Any] = {}
    for t, c in tiles.items():
        pos = np.asarray(c.positions, dtype=np.float64)  # type: ignore[attr-defined]
        tri = np.asarray(c.triangles, dtype=np.int64)  # type: ignore[attr-defined]
        raw[t] = (pos[tri], np.asarray(c.surfaces))  # type: ignore[attr-defined]
        proto[t] = c
    fitted, moved = refit_triangles(raw)
    if moved == 0:
        return dict(tiles), 0
    template = next(iter(proto.values()))
    out: dict[int, T] = {}
    for t, (tris, attr) in fitted.items():
        n = tris.shape[0]
        out[t] = dataclasses.replace(
            proto.get(t, template),
            tile=t,
            positions=tris.reshape(-1, 3),
            triangles=np.arange(3 * n, dtype=np.int64).reshape(-1, 3),
            surfaces=np.asarray(attr, dtype=np.uint8),
        )
    return out, moved


def outside_point(
    positions: Sequence[Sequence[float]] | F64, limit: float = 255.99
) -> tuple[float, float, float] | None:
    """The collision vertex farthest outside the COL3 range around the model origin
    (the first such when several are as far), or None when all are inside."""
    p = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    if p.size == 0:
        return None
    bad = np.flatnonzero((np.abs(p) > limit).any(axis=1))
    if bad.size == 0:
        return None
    k = int(bad[np.argmax(np.abs(p[bad]).max(axis=1))])
    return (float(p[k, 0]), float(p[k, 1]), float(p[k, 2]))


def check_part(
    positions: Sequence[Sequence[float]] | F64,
    origin: Sequence[float],
    name: str,
    features_at: Callable[[float, float], Iterable[str]] | None = None,
    limit: float = 255.99,
) -> None:
    """Raise ValueError naming the model, the world point and the features there when a
    collision vertex lies outside the COL3 range around the model origin."""
    point = outside_point(positions, limit)
    if point is None:
        return
    p = np.asarray([point], dtype=np.float64)
    k = 0
    wx, wy = float(p[k, 0] + origin[0]), float(p[k, 1] + origin[1])
    feats = sorted(set(features_at(wx, wy))) if features_at is not None else []
    raise ValueError(
        f"collision of model {name} reaches ({p[k, 0]:.1f}, {p[k, 1]:.1f}, {p[k, 2]:.1f}) m from "
        f"its origin, outside the COL3 range of +-{limit} m, at world ({wx:.1f}, {wy:.1f}); "
        f"features there: {', '.join(feats[:8]) or 'none found'}"
    )
