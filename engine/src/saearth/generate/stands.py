"""Forest stands: mapped woods filled with trees that are built into the terrain tiles.

Every tree used to be a separately placed stock object, and the map shares a budget of
about 7,000 objects (``props.PropBudget``); a wooded hillside got a few hundred. A
stand tree costs no object: the trees of a tile are merged into the tile's own model
(``sae_tNNN``), drawn with stock bark and leaf textures (``treekit``), and their trunks
are boxes in the tile's own collision. The tile and its trees therefore appear and
hand over to the tile's long-range stand-in (with its crowns, ``stand_crowns``) at the
same moment. Why inside the tile and not one model per patch: the game holds model ids
up to 19,999 and the map already uses them to 19,825; a tile costs no id, pool slot or
visible-list entry more (docs/spikes/24-forest-stands.md).

Rule (``plan_stands``), all numbers from the regional preset's ``forest`` lines
(``forest_style``):

1. Candidates: a global jittered grid of the stand spacing anchored at the map's
   south-west corner (so tiles and woods meet without seams), each point jittered
   within its cell by a hash of the cell; points inside a mapped area of a kind the
   preset lists (``forest area``), clipped to the map. A point is taken by the first
   area (by ID) that holds it.
2. Keep: a hash of the cell is below ``density x edge x slope x rock``:
   ``edge`` rises from ``edge_keep`` at the outline to 1 at ``edge`` metres in, the
   outline itself moved in and out by ``ragged`` metres of smooth noise (a ragged
   edge, not the mapped line); ``slope`` is ``steep_keep`` above ``steep`` degrees;
   ``rock`` is ``rock_keep`` on rock ground.
3. Clear: never on or near a carriageway, walk, building, water or other keep-out line
   (rail beds, flood banks), nor within ``prop`` metres of a placed stock tree or
   piece of furniture (the caller's ``free`` and ``occupied``).
4. The tree: a kind drawn by weight from the wood's ``leaf_type`` mix (the default
   mix when the wood is silent), a variant, a scale, a heading and a small lean, each
   from a hash of the cell. Its seat is the lowest ground under the trunk.
5. Collision: a box round the trunk (stock trees collide as one such box); with
   ``collide reach=`` only trunks that near a road or walk.

Every random choice is ``canopy.hash01`` of a key and the integer cell, so the same
recipe and data give the same stands, in the same order, on every run.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate._propfeatures import PropArea, distance_to_rings, points_inside
from saearth.generate.canopy import CanopyPoints, hash01
from saearth.generate.forest_style import ForestStyle
from saearth.generate.treekit import (
    TONE_SPREAD,
    TreeTemplate,
    instance,
    tree_materials,
    tree_template,
    vertices_per_tree,
)
from saearth.model.coords import core_mask, tile_index
from saearth.writers.mesh import Material, MeshArrays

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]
FreeFn = Callable[[F64, F64], NDArray[np.bool_]]

RAGGED_CELL_M = 30.0
"""Lattice of the noise that moves the thinned edge in and out."""
SLOPE_PROBE_M = 3.0
WOOD_SOLID = 43
"""SA surface id of stock tree trunks (``surfinfo.dat`` line WOOD_SOLID; stock tree
boxes carry it)."""


@dataclass(frozen=True, eq=False)
class Stands:
    """The trees of every stand, sorted by (tile, row, column): arrays of equal length."""

    x: F64
    y: F64
    z: F64
    """Seat: the lowest ground under the trunk."""
    kind: NDArray[np.int64]
    """Index into ``kinds``."""
    variant: NDArray[np.int64]
    scale: F64
    heading: F64
    lean: F64
    lean_dir: F64
    tone: F64
    collide: NDArray[np.bool_]
    tile: NDArray[np.int64]
    rank: F64
    """Which trees a full tile drops first (highest rank first)."""
    kinds: tuple[str, ...]
    notes: tuple[str, ...] = ()

    def __len__(self) -> int:
        return int(self.x.size)

    def select(self, keep: NDArray[Any]) -> Stands:
        """The trees picked by a mask or an index array (in its order)."""
        return replace(self, **{f: getattr(self, f)[keep] for f in _ARRAYS})

    def counts(self) -> dict[str, int]:
        out = {k: int((self.kind == i).sum()) for i, k in enumerate(self.kinds)}
        return {k: v for k, v in out.items() if v}


_ARRAYS = (
    "x",
    "y",
    "z",
    "kind",
    "variant",
    "scale",
    "heading",
    "lean",
    "lean_dir",
    "tone",
    "collide",
    "tile",
    "rank",
)


def _noise(key: str, x: F64, y: F64, cell: float) -> F64:
    """Smooth value noise in [0, 1): hashed lattice values, bilinear between them."""
    gx, gy = x / cell, y / cell
    i, j = np.floor(gx).astype(np.int64), np.floor(gy).astype(np.int64)
    fx, fy = gx - i, gy - j
    fx = fx * fx * (3 - 2 * fx)
    fy = fy * fy * (3 - 2 * fy)
    v00 = hash01(key, i, j)
    v10 = hash01(key, i + 1, j)
    v01 = hash01(key, i, j + 1)
    v11 = hash01(key, i + 1, j + 1)
    out: F64 = (v00 * (1 - fx) + v10 * fx) * (1 - fy) + (v01 * (1 - fx) + v11 * fx) * fy
    return out


def _occupied_clear(x: F64, y: F64, occupied: F64, radius: float) -> NDArray[np.bool_]:
    """True where no occupied point lies within ``radius``.

    The rule: a point is blocked by an occupied point in its own or a neighbouring cell
    of a ``max(radius, 1)`` grid with squared distance under ``radius ** 2``. The
    occupied points are sorted by cell, so each point looks up only the nine cells round
    it (``_occupied_clear_sorted``); the result is the same as testing every pair
    (``_occupied_clear_cells``, kept for input the sorted lookup does not take)."""
    ok = np.ones(x.shape, dtype=bool)
    if occupied.size == 0 or radius <= 0:
        return ok
    fast = _occupied_clear_sorted(x, y, occupied, radius)
    if fast is not None:
        return fast
    return _occupied_clear_cells(x, y, occupied, radius)


def _ranges(
    starts: NDArray[np.int64], counts: NDArray[np.int64]
) -> tuple[NDArray[np.int64], NDArray[np.int64]]:
    """(owner, position): owner ``i`` once for each of ``starts[i] .. starts[i] +
    counts[i] - 1``, in order."""
    counts = np.asarray(counts, dtype=np.int64)
    owner = np.repeat(np.arange(counts.size, dtype=np.int64), counts)
    first = np.cumsum(counts) - counts
    pos = np.asarray(starts, dtype=np.int64)[owner] + (
        np.arange(owner.size, dtype=np.int64) - first[owner]
    )
    return owner, pos


def _occupied_clear_sorted(
    x: F64, y: F64, occupied: F64, radius: float
) -> NDArray[np.bool_] | None:
    """``_occupied_clear`` by a sorted cell index (None: input it does not take, such as
    non-finite, huge or non-float64 coordinates or points not in one dimension)."""
    if not (
        isinstance(x, np.ndarray)
        and isinstance(y, np.ndarray)
        and isinstance(occupied, np.ndarray)
        and x.dtype == np.float64
        and y.dtype == np.float64
        and occupied.dtype == np.float64
        and x.ndim == 1
        and x.shape == y.shape
        and occupied.ndim == 2
        and occupied.shape[1] == 2
    ):
        return None
    cell = max(radius, 1.0)
    ox = np.ascontiguousarray(occupied[:, 0])
    oy = np.ascontiguousarray(occupied[:, 1])
    scaled = (x / cell, y / cell, ox / cell, oy / cell)
    if not all(np.isfinite(a).all() and bool((np.abs(a) < 2.0**52).all()) for a in scaled):
        return None
    # The same cells as the pairwise rule: floor of the same quotients.
    cx, cy, kx, ky = (np.floor(a).astype(np.int64) for a in scaled)
    ok = np.ones(x.shape, dtype=bool)
    if x.size == 0:
        return ok
    y0 = int(min(ky.min(), cy.min())) - 1
    span = int(max(ky.max(), cy.max())) - y0 + 2
    # Cell key in (column, row) order; rows lie in 1 .. span - 2, so the three cells of
    # a column next to a point are one run of keys.
    key = kx * span + (ky - y0)
    order = np.argsort(key, kind="stable")
    skey = key[order]
    r2 = radius * radius
    chunk = 1 << 18
    for a in range(0, x.size, chunk):
        b = min(x.size, a + chunk)
        ccx, ccy = cx[a:b], cy[a:b]
        for dx in (-1, 0, 1):
            base = (ccx + dx) * span
            lo = np.searchsorted(skey, base + (ccy - 1 - y0), side="left")
            hi = np.searchsorted(skey, base + (ccy + 1 - y0), side="right")
            cnt = hi - lo
            if not cnt.any():
                continue
            owner, pos = _ranges(lo, cnt)
            pi = owner + a
            oi = order[pos]
            # The pairwise rule's own expression, per pair.
            d2 = (x[pi] - ox[oi]) ** 2 + (y[pi] - oy[oi]) ** 2
            ok[pi[d2 < r2]] = False
    return ok


def _occupied_clear_cells(x: F64, y: F64, occupied: F64, radius: float) -> NDArray[np.bool_]:
    """``_occupied_clear`` cell by cell over every point (the reference rule)."""
    ok = np.ones(x.shape, dtype=bool)
    cell = max(radius, 1.0)
    keys: dict[tuple[int, int], list[int]] = {}
    for n, (ox, oy) in enumerate(occupied):
        keys.setdefault((math.floor(ox / cell), math.floor(oy / cell)), []).append(n)
    cx = np.floor(x / cell).astype(np.int64)
    cy = np.floor(y / cell).astype(np.int64)
    for (kx, ky), members in keys.items():
        near = (np.abs(cx - kx) <= 1) & (np.abs(cy - ky) <= 1)
        if not near.any():
            continue
        idx = np.flatnonzero(near)
        pts = occupied[members]
        d2 = (x[idx, None] - pts[None, :, 0]) ** 2 + (y[idx, None] - pts[None, :, 1]) ** 2
        ok[idx[(d2 < radius * radius).any(axis=1)]] = False
    return ok


_LEAF_CODE = {None: 0, "broadleaved": 1, "needleleaved": 2, "mixed": 3}
"""A wood's mapped leaf type as a number (0: not mapped, or not one the style has)."""


def _belt_kinds(
    pairs: tuple[tuple[str, float], ...], style: ForestStyle
) -> dict[int, tuple[tuple[str, float], ...]]:
    """A belt's kinds for each leaf code: all of them in a wood that does not say its
    leaf type; its broadleaf or conifer kinds in a wood mapped so (none: the wood keeps
    its own mix); all of them in a mixed wood when the belt has both types."""
    broad = tuple((k, w) for k, w in pairs if style.kinds[k].type == "broadleaf")
    conifer = tuple((k, w) for k, w in pairs if style.kinds[k].type == "conifer")
    return {
        0: pairs,
        1: broad,
        2: conifer,
        3: pairs if broad and conifer else (),
    }


def plan_stands(
    areas: Sequence[PropArea],
    style: ForestStyle,
    *,
    extent: tuple[float, float],
    ground: GroundFn,
    free: FreeFn,
    road_distance: Callable[[F64, F64], F64] | None = None,
    occupied: F64 | None = None,
    rock: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
    datum: float = 0.0,
) -> Stands:
    """The stand trees of the mapped areas (see the module docstring and
    ``plan_stands_by_area``)."""
    return plan_stands_by_area(
        areas,
        style,
        extent=extent,
        ground=ground,
        free=free,
        road_distance=road_distance,
        occupied=occupied,
        rock=rock,
        datum=datum,
    )[0]


def plan_stands_by_area(
    areas: Sequence[PropArea],
    style: ForestStyle,
    *,
    extent: tuple[float, float],
    ground: GroundFn,
    free: FreeFn,
    road_distance: Callable[[F64, F64], F64] | None = None,
    occupied: F64 | None = None,
    rock: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
    datum: float = 0.0,
) -> tuple[Stands, NDArray[np.int64]]:
    """The stand trees of the mapped areas (see the module docstring), and for each tree
    the index in ``areas`` of the area that holds it.

    ``free(x, y)``: True where a trunk may stand (roads, walks, buildings, water and
    keep-out lines with the preset's clearances, as the caller's spatial indexes have
    them). ``road_distance``: metres to the nearest road or walk (for ``collide
    reach``). ``occupied``: (n, 2) placed props to keep ``clear prop`` metres from.
    ``rock(x, y)``: True on rock ground. ``datum``: added to ``ground`` gives the height
    over the sea, for the style's vegetation belts (``forest zone``)."""
    kinds = tuple(sorted(style.kinds))
    if not kinds:
        empty = np.zeros(0)
        none = np.zeros(0, dtype=np.int64)
        return Stands(
            empty,
            empty,
            empty,
            none,
            none,
            empty,
            empty,
            empty,
            empty,
            empty,
            np.zeros(0, dtype=bool),
            none,
            empty,
            kinds,
            ("no forest kinds in the preset",),
        ), none
    rule = style.stand
    step = rule.spacing_m
    lo, hi = extent
    xs_all: list[F64] = []
    ys_all: list[F64] = []
    rows_all: list[NDArray[np.int64]] = []
    cols_all: list[NDArray[np.int64]] = []
    keep_all: list[F64] = []
    mix_all: list[NDArray[np.int64]] = []
    leaf_all: list[NDArray[np.int64]] = []
    scale_all: list[F64] = []
    mixes: list[tuple[tuple[int, float], ...]] = []
    mix_index: dict[str, int] = {}
    seen: set[tuple[int, int]] = set()
    from_all: list[NDArray[np.int64]] = []
    # The areas in ID order (a stable sort, as of the areas themselves).
    for area_no in sorted(range(len(areas)), key=lambda i: areas[i].id):
        area = areas[area_no]
        area_rule = style.areas.get(area.kind)
        if area_rule is None or area_rule.density <= 0:
            continue
        x0, y0, x1, y1 = area.bbox()
        x0, y0 = max(x0, lo), max(y0, lo)
        x1, y1 = min(x1, hi), min(y1, hi)
        if x1 <= x0 or y1 <= y0:
            continue
        c0, c1 = math.floor((x0 - lo) / step), math.floor((x1 - lo) / step)
        r0, r1 = math.floor((y0 - lo) / step), math.floor((y1 - lo) / step)
        grid_r, grid_c = np.meshgrid(np.arange(r0, r1 + 1), np.arange(c0, c1 + 1), indexing="ij")
        rr, cc = grid_r.ravel(), grid_c.ravel()
        jx = (hash01("stand/x", rr, cc) - 0.5) * rule.jitter
        jy = (hash01("stand/y", rr, cc) - 0.5) * rule.jitter
        px = lo + (cc + 0.5 + jx) * step
        py = lo + (rr + 0.5 + jy) * step
        inside = (px > lo + 1) & (px < hi - 1) & (py > lo + 1) & (py < hi - 1)
        idx = np.flatnonzero(inside)
        if idx.size:
            idx = idx[points_inside(area.rings, px[idx], py[idx])]
        fresh = [k for k in idx if (int(rr[k]), int(cc[k])) not in seen]
        if not fresh:
            continue
        sel = np.array(fresh, dtype=np.int64)
        for k in sel:
            seen.add((int(rr[k]), int(cc[k])))
        px, py, rr, cc = px[sel], py[sel], rr[sel], cc[sel]
        d_edge = distance_to_rings(area.rings, px, py)
        wander = rule.ragged_m * (2 * _noise("stand/ragged", px, py, RAGGED_CELL_M) - 1)
        depth = d_edge + wander
        edge = np.where(
            depth <= 0,
            0.0,
            rule.edge_keep + (1 - rule.edge_keep) * np.clip(depth / max(rule.edge_m, 1e-6), 0, 1),
        )
        keep = area_rule.density * edge
        leaf = area.tag("leaf_type")
        mix_name = leaf if leaf is not None and leaf in style.mixes else style.default
        if mix_name not in mix_index:
            mix_index[mix_name] = len(mixes)
            mixes.append(tuple((kinds.index(k), w) for k, w in style.mix(mix_name) if w > 0))
        xs_all.append(px)
        ys_all.append(py)
        rows_all.append(rr)
        cols_all.append(cc)
        keep_all.append(keep)
        mix_all.append(np.full(px.size, mix_index[mix_name], dtype=np.int64))
        leaf_all.append(np.full(px.size, _LEAF_CODE.get(leaf if mix_name == leaf else None, 0)))
        scale_all.append(np.full(px.size, area_rule.scale))
        from_all.append(np.full(px.size, area_no, dtype=np.int64))
    notes: list[str] = []
    if not xs_all:
        return plan_stands_by_area([], ForestStyle(), extent=extent, ground=ground, free=free)
    x = np.concatenate(xs_all)
    y = np.concatenate(ys_all)
    r = np.concatenate(rows_all)
    c = np.concatenate(cols_all)
    keep = np.concatenate(keep_all)
    mix = np.concatenate(mix_all)
    leaf_code = np.concatenate(leaf_all)
    area_scale = np.concatenate(scale_all)
    area_from = np.concatenate(from_all)
    candidates = x.size
    # Slope and rock.
    e = SLOPE_PROBE_M
    dzx = (ground(x + e, y) - ground(x - e, y)) / (2 * e)
    dzy = (ground(x, y + e) - ground(x, y - e)) / (2 * e)
    slope = np.degrees(np.arctan(np.hypot(dzx, dzy)))
    keep = np.where(slope > rule.steep_deg, keep * rule.steep_keep, keep)
    if rock is not None:
        keep = np.where(rock(x, y), keep * rule.rock_keep, keep)
    chosen = hash01("stand/keep", r, c) < keep
    thinned = int(candidates - chosen.sum())
    idx = np.flatnonzero(chosen)
    idx = idx[core_mask(x[idx], y[idx])]  # a stand past the box edge is not planted
    ok = free(x[idx], y[idx])
    blocked = int((~ok).sum())
    idx = idx[ok]
    if occupied is not None and len(occupied):
        props_xy = np.asarray(occupied, dtype=np.float64)
        ok2 = _occupied_clear(x[idx], y[idx], props_xy, style.clear.prop_m)
        near_props = int((~ok2).sum())
        idx = idx[ok2]
    else:
        near_props = 0
    x, y, r, c, mix, area_scale = x[idx], y[idx], r[idx], c[idx], mix[idx], area_scale[idx]
    area_from = area_from[idx]
    leaf_code = leaf_code[idx]
    n = x.size
    # Kind by weight from the area's mix.
    kind = np.zeros(n, dtype=np.int64)
    pick = hash01("stand/kind", r, c)
    for m, pairs in enumerate(mixes):
        sel = mix == m
        if not sel.any() or not pairs:
            continue
        weights = np.array([w for _, w in pairs], dtype=np.float64)
        bounds = np.cumsum(weights) / weights.sum()
        which = np.minimum(np.searchsorted(bounds, pick[sel], side="right"), len(pairs) - 1)
        kind[sel] = np.array([k for k, _ in pairs], dtype=np.int64)[which]
    # Vegetation belts (docs/spikes/100): a tree takes the kinds of the highest belt its
    # ground reaches over the sea; in a wood mapped with a leaf type, only the belt's
    # kinds of that type (a mixed wood: a belt with both), else it keeps its mix. The
    # same pick, so a tree keeps its place in the mix.
    if style.zones and n:
        over_sea = ground(x, y) + datum
        wander = 2 * hash01("stand/zone", r, c) - 1
        belt = np.full(n, -1, dtype=np.int64)
        for z_i, zone in enumerate(style.zones):
            belt[over_sea + zone.blend_m * wander >= zone.above_m] = z_i
        for z_i, zone in enumerate(style.zones):
            for code, belt_kinds in _belt_kinds(zone.kinds, style).items():
                sel = (belt == z_i) & (leaf_code == code)
                belt_pairs = [(kinds.index(k), w) for k, w in belt_kinds if w > 0]
                if not sel.any() or not belt_pairs:
                    continue
                weights = np.array([w for _, w in belt_pairs], dtype=np.float64)
                bounds = np.cumsum(weights) / weights.sum()
                which = np.minimum(
                    np.searchsorted(bounds, pick[sel], side="right"), len(belt_pairs) - 1
                )
                kind[sel] = np.array([k for k, _ in belt_pairs], dtype=np.int64)[which]
    variant = np.minimum(
        (hash01("stand/variant", r, c) * rule.variants).astype(np.int64), rule.variants - 1
    )
    s_lo, s_hi = rule.scale
    scale = (s_lo + (s_hi - s_lo) * hash01("stand/scale", r, c)) * area_scale
    heading = 2 * np.pi * hash01("stand/heading", r, c)
    lean = np.radians(rule.lean_deg) * hash01("stand/lean", r, c) ** 2
    lean_dir = 2 * np.pi * hash01("stand/lean_dir", r, c)
    tone = 1.0 + TONE_SPREAD * (2 * hash01("stand/tone", r, c) - 1)
    # Seat: the lowest ground under the trunk (centre and four points 0.6 m out).
    seat = ground(x, y)
    for dx, dy in ((0.6, 0), (-0.6, 0), (0, 0.6), (0, -0.6)):
        seat = np.minimum(seat, ground(x + dx, y + dy))
    reach = style.collide.reach_m
    if reach is None or road_distance is None:
        collide = np.ones(n, dtype=bool)
    else:
        collide = road_distance(x, y) <= reach
    tile = np.array(
        [tile_index(float(a), float(b)) for a, b in zip(x, y, strict=True)], dtype=np.int64
    )
    rank = hash01("stand/rank", r, c)
    order = np.lexsort((c, r, tile))
    notes.append(
        f"stands: {candidates} candidates at {step:g} m, {thinned} thinned (edge, slope, rock), "
        f"{blocked} on roads, walks, buildings or water, {near_props} near placed props; "
        f"{n} trees, {int(collide.sum())} with trunk collision"
    )
    out = Stands(
        x,
        y,
        seat,
        kind,
        variant,
        scale,
        heading,
        lean,
        lean_dir,
        tone,
        collide,
        tile,
        rank,
        kinds=kinds,
        notes=tuple(notes),
    )
    return out.select(order), area_from[order]


@dataclass(frozen=True, eq=False)
class TileStand:
    """The trees of one tile: drawn geometry and trunk boxes, in the tile's frame."""

    mesh: MeshArrays | None
    boxes: tuple[tuple[tuple[float, float, float], tuple[float, float, float], int], ...]
    trees: int
    dropped: int
    """Trees left out so the tile stays within its vertex cap."""


class StandKit:
    """Tree templates and materials for a style, made once per build."""

    def __init__(self, style: ForestStyle, texture_of: Mapping[str, str]) -> None:
        self.style = style
        self.kinds = tuple(sorted(style.kinds))
        cards = style.stand.cards
        self.templates: dict[tuple[int, int], TreeTemplate] = {}
        for k, name in enumerate(self.kinds):
            for v in range(style.stand.variants):
                self.templates[(k, v)] = tree_template(style.kinds[name], v, cards)
        self.materials: list[Material] = []
        self.part_material: dict[int, tuple[int, int]] = {}
        for k, name in enumerate(self.kinds):
            bark, leaf = tree_materials(style.kinds[name], dict(texture_of))
            ids = []
            for m in (bark, leaf):
                if m not in self.materials:
                    self.materials.append(m)
                ids.append(self.materials.index(m))
            self.part_material[k] = (ids[0], ids[1])
        self.per_tree = vertices_per_tree(cards)

    def tile(
        self,
        stands: Stands,
        tile: int,
        origin: tuple[float, float, float],
        max_vertices: int,
    ) -> TileStand:
        """Geometry and boxes of the trees of ``tile``; ``origin`` is the tile model's
        origin in map coordinates (game Z). Keeps at most ``max_vertices`` vertices,
        dropping trees of the highest rank first."""
        sel = np.flatnonzero(stands.tile == tile)
        dropped = 0
        room = max(0, max_vertices // self.per_tree)
        if sel.size > room:
            order = sel[np.argsort(stands.rank[sel], kind="stable")]
            keep = np.sort(order[:room])
            dropped = int(sel.size - room)
            sel = keep
        if sel.size == 0:
            return TileStand(None, (), 0, dropped)
        pos_parts, uv_parts, col_parts, tri_parts, mat_parts = [], [], [], [], []
        base = 0
        boxes = []
        half = self.style.collide.half_m
        tall = self.style.collide.height_m
        groups: dict[tuple[int, int], list[int]] = {}
        for i in sel:
            groups.setdefault((int(stands.kind[i]), int(stands.variant[i])), []).append(int(i))
        for key in sorted(groups):
            ids = np.array(groups[key], dtype=np.int64)
            tpl = self.templates[key]
            pos, uvs, cols, tris, parts = instance(
                tpl,
                stands.x[ids] - origin[0],
                stands.y[ids] - origin[1],
                stands.z[ids] - origin[2],
                stands.scale[ids],
                stands.heading[ids],
                stands.lean[ids],
                stands.lean_dir[ids],
                stands.tone[ids],
            )
            bark_m, leaf_m = self.part_material[key[0]]
            pos_parts.append(pos)
            uv_parts.append(uvs)
            col_parts.append(cols)
            tri_parts.append(tris + base)
            mat_parts.append(np.where(parts == 0, bark_m, leaf_m))
            base += len(pos)
        for i in sel:
            if not stands.collide[i]:
                continue
            k = int(stands.kind[i])
            tpl = self.templates[(k, int(stands.variant[i]))]
            w = max(half, tpl.trunk_radius_m * float(stands.scale[i]) * 0.9)
            top = min(tall, tpl.trunk_top_m * float(stands.scale[i]))
            cx = float(stands.x[i]) - origin[0]
            cy = float(stands.y[i]) - origin[1]
            cz = float(stands.z[i]) - origin[2]
            boxes.append(
                (
                    (round(cx - w, 3), round(cy - w, 3), round(cz - 0.5, 3)),
                    (round(cx + w, 3), round(cy + w, 3), round(cz + top, 3)),
                    WOOD_SOLID,
                )
            )
        mesh = MeshArrays(
            positions=np.concatenate(pos_parts),
            triangles=np.concatenate(tri_parts),
            face_materials=np.concatenate(mat_parts),
            materials=tuple(self.materials),
            uvs=np.concatenate(uv_parts),
            colors=np.concatenate(col_parts),
        )
        return TileStand(mesh, tuple(boxes), int(sel.size), dropped)


def stand_crowns(stands: Stands, kit: StandKit, cell_m: float = 18.0) -> CanopyPoints:
    """Long-range crowns that agree with the stands: one crown per occupied cell of a
    global ``cell_m`` grid, at the mean position of its trees, as tall as their mean
    height and as wide as the cell's cover allows. Same woods, same gaps (roads,
    clearings, buildings), no crown where no tree stands."""
    if len(stands) == 0:
        return CanopyPoints.join([])
    ci = np.floor(stands.x / cell_m).astype(np.int64) + 100_000
    cj = np.floor(stands.y / cell_m).astype(np.int64) + 100_000
    heights = (
        np.array(
            [
                kit.templates[(int(k), int(v))].height_m
                for k, v in zip(stands.kind, stands.variant, strict=True)
            ]
        )
        * stands.scale
    )
    keys = ci * 1_000_003 + cj
    uniq, inv, count = np.unique(keys, return_inverse=True, return_counts=True)
    sx = np.bincount(inv, stands.x) / count
    sy = np.bincount(inv, stands.y) / count
    sh = np.bincount(inv, heights) / count
    full = (cell_m / kit.style.stand.spacing_m) ** 2
    cover = np.clip(count / full, 0.15, 1.0)
    radius = 0.5 * cell_m * (0.55 + 0.5 * np.sqrt(cover))
    uc = uniq // 1_000_003
    uj = uniq - uc * 1_000_003
    tone = 1.0 + 0.25 * (2 * hash01("crown/tone", uc, uj) - 1)
    angle = 2 * np.pi * hash01("crown/angle", uc, uj)
    return CanopyPoints(sx, sy, radius, sh, tone, angle)


def leaf_prelit(kit: StandKit) -> dict[str, tuple[float, float, float]]:
    """The prelit colour a kind's canopy shows from outside, before the tree's tone: the
    mean of its templates' leaf vertex greys at or above their median (the outer half
    of the cards, which hides the darker inner half from a distance) times the leaf
    tint, as ``treekit.instance`` colours them (docs/spikes/28-town-draw-calls.md: the
    far crowns take this colour; with the plain mean they read about 20 levels darker
    than the near canopy at noon)."""
    from saearth.generate.treekit import LEAF_TINT, TRUNK_SIDES

    out: dict[str, tuple[float, float, float]] = {}
    for k, name in enumerate(kit.kinds):
        greys = []
        for (kk, _), t in sorted(kit.templates.items()):
            if kk != k:
                continue
            leaf = np.asarray(t.shade[2 * TRUNK_SIDES :], dtype=np.float64)
            greys.append(float(leaf[leaf >= np.median(leaf)].mean()))
        g = float(np.mean(greys)) if greys else 0.0
        out[name] = (g * LEAF_TINT[0], g * LEAF_TINT[1], g * LEAF_TINT[2])
    return out


def crown_look(
    stands: Stands,
    kit: StandKit,
    leaf_means: Mapping[str, tuple[float, float, float]],
) -> tuple[tuple[float, float, float], dict[str, tuple[float, float, float]]]:
    """The far crowns' colour by rule, so they read as the trees they stand for under
    every light (docs/spikes/28-town-draw-calls.md).

    The trees are drawn as ``(prelit + light) x leaf texture``. A crown is one flat
    texture for the whole map (the leaf textures' mean, weighted by how many trees of
    each kind stand) with the trees' own lighting, so its prelit colour per kind is the
    kind's leaf prelit (``leaf_prelit``) times its leaf texture's mean over the shared
    one. ``leaf_means``: kind name -> mean RGB of the kind's leaf texture over its
    opaque pixels (0..255). Returns (the shared texture colour, prelit by kind name)."""
    prelit = leaf_prelit(kit)
    counts = {name: int((stands.kind == i).sum()) for i, name in enumerate(stands.kinds)}
    total = sum(counts.get(n, 0) for n in kit.kinds)
    if total == 0:
        weights = {n: 1.0 / max(len(kit.kinds), 1) for n in kit.kinds}
    else:
        weights = {n: counts.get(n, 0) / total for n in kit.kinds}
    shared = tuple(float(sum(weights[n] * leaf_means[n][c] for n in kit.kinds)) for c in range(3))
    out: dict[str, tuple[float, float, float]] = {}
    for n in kit.kinds:
        out[n] = tuple(  # type: ignore[assignment]
            float(prelit[n][c] * leaf_means[n][c] / max(shared[c], 1.0)) for c in range(3)
        )
    return (shared[0], shared[1], shared[2]), out


def thin_unmapped(
    stands: Stands,
    mapped: NDArray[np.bool_],
    road_distance: Callable[[F64, F64], F64] | None,
    *,
    min_tile_trees: int,
    collide_reach_m: float | None,
) -> tuple[Stands, dict[str, int]]:
    """Keep woods the map data does not have (the land cover's, ``mapped`` False) cheap
    (docs/spikes/59): a tile whose only trees are such and fewer than ``min_tile_trees``
    loses them (no forest model and stand-in for a few trees of a small woodlot), and
    such trees collide only within ``collide_reach_m`` of a road or walk (None: as the
    preset says). Trees of mapped woods are never touched."""
    n = len(stands)
    unm = ~np.asarray(mapped, dtype=bool)
    keep = np.ones(n, dtype=bool)
    tiles = stands.tile
    dropped_tiles = 0
    for t in np.unique(tiles[unm]) if n else ():
        here = tiles == t
        if not (here & ~unm).any() and int((here & unm).sum()) < min_tile_trees:
            keep[here & unm] = False
            dropped_tiles += 1
    collide = stands.collide.copy()
    off = 0
    if collide_reach_m is not None and road_distance is not None and unm.any():
        sel = np.flatnonzero(unm & keep & collide)
        if sel.size:
            far = road_distance(stands.x[sel], stands.y[sel]) > collide_reach_m
            collide[sel[far]] = False
            off = int(far.sum())
    out = replace(stands, collide=collide).select(keep)
    return out, {
        "unmapped_trees": int(unm.sum()),
        "dropped_trees": int((~keep).sum()),
        "dropped_tiles": dropped_tiles,
        "collision_off": off,
    }
