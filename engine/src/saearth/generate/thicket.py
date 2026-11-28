"""The thicket at the map's edge: where woods meet the edge, a dense strip of young trees
inside the fence line hides the edge fence and wall behind leaves, as the owner decided
(decision 7 of 2026-11-27: "a dense tree thicket in woods, a fence in open land";
docs/spikes/39-ring-land-cover.md).

Input is the edge plan's own fence line (``saearth.generate.mapedge``, read only): the
runs of perimeter where the cover at the fence line is forest. Rule, numbers from the
regional preset's ``forest edge`` line (``forest_style.EdgeThicket``):

1. Candidates on a jittered grid of ``spacing`` metres in each side's own frame
   (distance along the side, distance in from the edge), from ``start`` metres inside
   the edge (past the fence and its keep-out) to ``start + depth``; a point belongs to
   the side it is nearest, so the corners are planted once.
2. Keep: a hash below ``keep``, falling to ``keep / 3`` over the inner third of the
   strip, whose inner line wanders by a third of the depth (smooth noise), and tapered
   over ``taper`` metres at the ends of each forest run (no square block ends).
3. Clear: the same keep-out test the stands use (roads, walks, buildings, water and
   other keep-out lines, the fence's own), ``clear`` metres from every stand tree, and
   the stands' own ``clear prop`` metres from every placed object the stands keep clear
   of (``occupied``: props such as the wood-edge trees, the kit, sign posts;
   docs/spikes/41 found young trees within 1 m of prop trees without it).
4. The tree: a kind by weight from the line's ``kinds``, a variant, a young tree's
   scale (``scale``, so the leaves come down to eye height), heading, lean and tone by
   hash; seated on the lowest ground under the trunk; every trunk collides. Rank 1:
   the trees carry no long-range crown (the strip is narrower than a crown's cell).

Every choice is ``canopy.hash01`` of a key and integer cell coordinates (rule 8).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.canopy import hash01
from saearth.generate.forest_style import EdgeThicket, ForestStyle
from saearth.generate.stands import Stands, _noise, _occupied_clear
from saearth.generate.treekit import TONE_SPREAD
from saearth.model.coords import core_mask, tile_index

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]
FreeFn = Callable[[F64, F64], NDArray[np.bool_]]

SIDES = ("south", "east", "north", "west")
INNER_WANDER_CELL_M = 40.0


def _to_xy(side: str, s: F64, d: F64, half: float) -> tuple[F64, F64]:
    """A point ``s`` along a side (anticlockwise from its start, as the edge plan
    measures) and ``d`` in from the edge."""
    a = -half + s
    h = half - d
    if side == "south":
        return a, -h
    if side == "east":
        return h, a
    if side == "north":
        return -a, h
    return -h, -a


def forest_runs(segments: Sequence[Any]) -> list[tuple[str, float, float]]:
    """(side, s0, s1) runs of consecutive edge-plan segments (``mapedge.Segment``) whose
    cover is forest."""
    out: list[tuple[str, float, float]] = []
    for seg in segments:
        if seg.cover != "forest":
            continue
        side, s0, s1 = str(seg.side), float(seg.s0), float(seg.s1)
        if out and out[-1][0] == side and abs(out[-1][2] - s0) < 1e-6:
            out[-1] = (side, out[-1][1], s1)
        else:
            out.append((side, s0, s1))
    return out


def plan_thicket(
    runs: Sequence[tuple[str, float, float]],
    style: ForestStyle,
    *,
    half: float,
    ground: GroundFn,
    free: FreeFn,
    stands: Stands,
    rule: EdgeThicket | None = None,
    occupied: F64 | None = None,
) -> Stands:
    """The thicket's trees (see the module docstring), as ``Stands`` with the same kinds
    as ``stands``, sorted by (tile, side, row, column)."""
    rule = rule or style.edge
    kinds = stands.kinds
    empty = stands.select(np.zeros(0, dtype=np.int64))
    if rule is None or not runs or not kinds:
        return empty
    pairs = [(kinds.index(k), w) for k, w in rule.kinds if k in kinds and w > 0]
    if not pairs:
        return empty
    step = rule.spacing_m
    d_lo, d_hi = rule.start_m, rule.start_m + rule.depth_m
    xs: list[F64] = []
    ys: list[F64] = []
    keys: list[tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]] = []
    for side_no, side in enumerate(SIDES):
        mine = [(a, b) for sd, a, b in runs if sd == side]
        if not mine:
            continue
        r = np.arange(math.floor(d_lo / step), math.ceil(d_hi / step) + 1)
        c = np.arange(0, math.ceil(2 * half / step) + 1)
        mr, mc = np.meshgrid(r, c, indexing="ij")
        gr, gc = mr.ravel(), mc.ravel()
        sid = np.full(gr.shape, side_no, dtype=np.int64)
        s = (gc + 0.5 + 0.9 * (hash01("thicket/s", sid, gr, gc) - 0.5)) * step
        d = (gr + 0.5 + 0.9 * (hash01("thicket/d", sid, gr, gc) - 0.5)) * step
        # The strip's inner line wanders; the keep falls over its inner third.
        inner = d_hi - rule.depth_m / 3.0 * _noise(
            f"thicket/inner/{side}", s, np.zeros_like(s), INNER_WANDER_CELL_M
        )
        fall = np.clip((inner - d) / max(rule.depth_m / 3.0, 1e-6), 0.0, 1.0)
        keep = rule.keep * (1.0 / 3.0 + (2.0 / 3.0) * fall)
        keep = np.where((d < d_lo) | (d > inner), 0.0, keep)
        # Only on the forest runs, tapered at their ends.
        run_w = np.zeros(s.shape)
        for a, b in mine:
            w = np.clip(np.minimum(s - a, b - s) / max(rule.taper_m, 1e-6), 0.0, 1.0)
            w = np.where((s >= a) & (s <= b), np.maximum(w, 0.0), 0.0)
            run_w = np.maximum(run_w, w)
        keep = keep * run_w
        chosen = hash01("thicket/keep", sid, gr, gc) < keep
        x, y = _to_xy(side, s[chosen], d[chosen], half)
        # The point belongs to the side it is nearest to (corners planted once; a tie
        # goes to the first side in ``SIDES``).
        dist = np.stack([y + half, half - x, half - y, x + half])
        own = np.argmin(dist, axis=0) == side_no
        sel = own & (np.abs(x) < half - 1.0) & (np.abs(y) < half - 1.0)
        xs.append(x[sel])
        ys.append(y[sel])
        keys.append((sid[chosen][sel], gr[chosen][sel], gc[chosen][sel]))
    if not xs:
        return empty
    x = np.concatenate(xs)
    y = np.concatenate(ys)
    sid = np.concatenate([k[0] for k in keys])
    gr = np.concatenate([k[1] for k in keys])
    gc = np.concatenate([k[2] for k in keys])
    ok = free(x, y) & core_mask(x, y)  # nothing past the box edge
    if len(stands):
        ok &= _occupied_clear(x, y, np.column_stack([stands.x, stands.y]), rule.clear_m)
    if occupied is not None and len(occupied):
        ok &= _occupied_clear(
            x, y, np.asarray(occupied, dtype=np.float64).reshape(-1, 2), style.clear.prop_m
        )
    x, y, sid, gr, gc = x[ok], y[ok], sid[ok], gr[ok], gc[ok]
    n = x.size
    weights = np.array([w for _, w in pairs], dtype=np.float64)
    bounds = np.cumsum(weights) / weights.sum()
    pick = hash01("thicket/kind", sid, gr, gc)
    which = np.minimum(np.searchsorted(bounds, pick, side="right"), len(pairs) - 1)
    kind = np.array([k for k, _ in pairs], dtype=np.int64)[which]
    variants = style.stand.variants
    variant = np.minimum(
        (hash01("thicket/variant", sid, gr, gc) * variants).astype(np.int64), variants - 1
    )
    s_lo, s_hi = rule.scale
    scale = s_lo + (s_hi - s_lo) * hash01("thicket/scale", sid, gr, gc)
    heading = 2 * np.pi * hash01("thicket/heading", sid, gr, gc)
    lean = np.radians(style.stand.lean_deg) * hash01("thicket/lean", sid, gr, gc) ** 2
    lean_dir = 2 * np.pi * hash01("thicket/lean_dir", sid, gr, gc)
    tone = 1.0 + TONE_SPREAD * (2 * hash01("thicket/tone", sid, gr, gc) - 1)
    seat = ground(x, y)
    for dx, dy in ((0.4, 0), (-0.4, 0), (0, 0.4), (0, -0.4)):
        seat = np.minimum(seat, ground(x + dx, y + dy))
    tile = np.array(
        [tile_index(float(a), float(b)) for a, b in zip(x, y, strict=True)], dtype=np.int64
    )
    order = np.lexsort((gc, gr, sid, tile))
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
        np.ones(n, dtype=bool),
        tile,
        np.ones(n),
        kinds=kinds,
        notes=(
            f"edge thicket: {n} young trees at {step:g} m in a {rule.depth_m:g} m strip from "
            f"{rule.start_m:g} m inside the edge, along "
            f"{sum(b - a for _, a, b in runs):.0f} m of wooded edge",
        ),
    )
    return out.select(order)


def merge(stands: Stands, thicket: Stands) -> Stands:
    """The stand trees with the thicket's after them in each tile (the stands keep their
    order; a tile's model gains the thicket's trees at its end)."""
    if len(thicket) == 0:
        return stands
    fields = (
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
    joined = {f: np.concatenate([getattr(stands, f), getattr(thicket, f)]) for f in fields}
    flag = np.concatenate([np.zeros(len(stands), np.int64), np.ones(len(thicket), np.int64)])
    order = np.lexsort((np.arange(flag.size), flag, joined["tile"]))
    merged = Stands(
        **{f: v[order] for f, v in joined.items()},
        kinds=stands.kinds,
        notes=stands.notes + thicket.notes,
    )
    return merged
