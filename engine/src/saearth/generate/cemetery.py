"""The cemetery fill (docs/spikes/103-cemeteries.md): rows of stock gravestones inside
every mapped cemetery, as placements of the lived-in kit (rule ``cemetery``).

The rule's numbers and models are data (``data/kit/stock-cemetery.txt``, ``kit cemetery``
lines; a preset may change them). This module writes no file and holds no place.

How an area is filled
---------------------
1. Axis: the long side of the smallest rectangle round the area's outline.
2. Blocks: the rectangle is cut into blocks ``block`` metres along the axis and
   ``rows`` rows of ``row`` metres across it, with an ``aisle`` of lawn between blocks
   both ways. A block counts when its centre or one of its quarter points is inside the
   area.
3. Order: blocks nearer a road or a walk first (in steps of ``near`` metres), then by a
   hash of the block's id, so the stones a cap leaves stand where the player passes and
   are spread evenly otherwise.
4. A block on level ground takes one *plot* model (role ``graveplot``: some thirty
   stones in one placement) when its whole footprint is inside the area, free of every
   keep-out and the ground under it differs by at most ``plot_step`` metres. Every area
   first lays the plots it can, up to its quota.
5. What is left of the quota goes to single stones (role ``gravestone``) in the other
   blocks, in the same order: in each row a stone every ``stone`` metres (or the
   stone's own width plus 0.3 m when that is more), moved up to ``jitter`` metres along
   the row and turned up to ``turn`` degrees by a hash of its id, a ``gap`` share of the
   places left empty, the model picked by weight. A stone must be inside the area,
   ``edge`` metres from its outline, on ground no steeper than ``slope`` and free of
   every keep-out of the kit (carriageways, walks, buildings, water, trees and other
   objects: ``KitSpace.check``).

Caps: every stone and every plot is one static placement. A map gets at most
``budget graves`` of them, shared among its cemeteries by area: each at most
``cemetery max`` and at least ``cemetery min``, scaled down when the sum is over the cap.
A placement's ``value`` is 1 for the first of its area and falls to 0 for the last its
quota allows, so the writer can list every cemetery's first stones first and the pool
guard, when a map is over the game's limit, takes the last of each (``build.poolguard``).

IDs: ``kit/cemetery/<area id>/p<i>_<j>`` for a plot and
``kit/cemetery/<area id>/<i>_<j>/<row>_<n>`` for a stone, from the block's place in the
area's grid, so a hand edit deleting one (layer ``kit``) removes it and moves nothing
else: a deleted item still uses its place in the quota and on the ground (rule 7).
Deleting the area's own id leaves the whole cemetery empty.

Determinism: areas by ID; every choice from SHA-256 of an ID, never a random generator.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
from numpy.typing import NDArray

from saearth.generate._propfeatures import PropArea, distance_to_rings, points_inside
from saearth.generate.kit_space import KitSpace, footprint_points
from saearth.generate.kit_style import KitStyle
from saearth.generate.props import Placement
from saearth.model.coords import in_core_box, tile_index

if TYPE_CHECKING:
    from saearth.generate.kit import KitModelInfo

__all__ = [
    "GRAVE_ROLES",
    "PLOT_ROLE",
    "STONE_ROLE",
    "CemeteryFill",
    "CemeteryPlan",
    "long_axis",
    "plan_cemeteries",
    "quotas",
]

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]
Box = tuple[float, float, float, float]

STONE_ROLE = "gravestone"
PLOT_ROLE = "graveplot"
GRAVE_ROLES = (STONE_ROLE, PLOT_ROLE)
RULE = "cemetery"
STONE_GAP_M = 0.3
"""Least gap between two stones of a row (a stone wider than the spacing less this
sets its own spacing)."""
STONE_SINK_M = 0.05
STONE_DISC_M = 0.3
"""Radius of the disc a stone leaves in the kit's object layer."""
SLOPE_PROBE_M = 1.0
PLOT_SAMPLE_M = 1.5
"""Sample step over a plot's footprint (keep-outs and the ground under it)."""
STONE_TIER = 4


@dataclass(frozen=True)
class CemeteryFill:
    """What one cemetery got."""

    area: str
    area_m2: float
    blocks: int
    quota: int
    plots: int
    stones: int
    deleted: int
    refused: Mapping[str, int]


@dataclass(frozen=True)
class CemeteryPlan:
    placements: tuple[tuple[Placement, Box], ...]
    """(placement, the model's plan box), sorted by ID."""
    fills: tuple[CemeteryFill, ...]
    cap: int
    distances: Mapping[str, float] = field(default_factory=dict)
    """Model name -> the draw distance its table line asks for (models in use only)."""

    def note(self) -> str:
        if not self.fills:
            return ""
        plots = sum(f.plots for f in self.fills)
        stones = sum(f.stones for f in self.fills)
        refused: dict[str, int] = {}
        for f in self.fills:
            for why, n in f.refused.items():
                refused[why] = refused.get(why, 0) + n
        return (
            f"cemeteries: {len(self.fills)} areas, "
            f"{sum(f.area_m2 for f in self.fills) / 1e4:.1f} ha, "
            f"{plots} plots and {stones} single stones = {plots + stones} placements "
            f"(cap {self.cap}); refused {dict(sorted(refused.items()))}"
        )


def _h(*parts: object) -> float:
    digest = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") / 2**64


def _hull(points: F64) -> F64:
    """Convex hull, counter-clockwise (monotone chain)."""
    pts = sorted({(round(float(x), 3), round(float(y), 3)) for x, y in points})
    if len(pts) < 3:
        return np.array(pts, dtype=np.float64).reshape(-1, 2)

    def half(seq: list[tuple[float, float]]) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        for p in seq:
            while (
                len(out) >= 2
                and (out[-1][0] - out[-2][0]) * (p[1] - out[-2][1])
                - (out[-1][1] - out[-2][1]) * (p[0] - out[-2][0])
                <= 0
            ):
                out.pop()
            out.append(p)
        return out[:-1]

    return np.array(half(pts) + half(pts[::-1]), dtype=np.float64)


def long_axis(rings: Sequence[F64]) -> tuple[float, float, float, float, float, float]:
    """(tx, ty, cx, cy, length, width) of the smallest rectangle round the rings: the unit
    vector of its long side (pointing to +x, or +y when it runs north-south), its centre
    and its sides."""
    hull = _hull(np.concatenate([np.asarray(r, dtype=np.float64)[:, :2] for r in rings]))
    if hull.shape[0] < 3:
        c = hull.mean(axis=0) if hull.size else np.zeros(2)
        return (1.0, 0.0, float(c[0]), float(c[1]), 0.0, 0.0)
    best: tuple[float, float, float, float, float, float, float] | None = None
    for i in range(hull.shape[0]):
        d = hull[(i + 1) % hull.shape[0]] - hull[i]
        n = float(np.hypot(*d))
        if n < 1e-6:
            continue
        tx, ty = float(d[0] / n), float(d[1] / n)
        u = hull @ np.array([tx, ty])
        v = hull @ np.array([-ty, tx])
        du, dv = float(u.max() - u.min()), float(v.max() - v.min())
        area = round(du * dv, 3)
        mu, mv = float(u.max() + u.min()) / 2, float(v.max() + v.min()) / 2
        if dv > du:
            tx, ty, du, dv, mu, mv = -ty, tx, dv, du, mv, -mu
        if tx < -1e-9 or (abs(tx) <= 1e-9 and ty < 0):
            tx, ty, mu, mv = -tx, -ty, -mu, -mv
        cx, cy = mu * tx - mv * ty, mu * ty + mv * tx
        cand = (area, round(tx, 6), round(ty, 6), cx, cy, du, dv)
        if best is None or cand[:3] < best[:3]:
            best = cand
    assert best is not None
    return (best[1], best[2], round(best[3], 3), round(best[4], 3), best[5], best[6])


def quotas(areas_m2: Sequence[float], cap: int, most: int, least: int) -> list[int]:
    """Placements each cemetery may hold: its share of ``cap`` by area, at most ``most``
    and at least ``least``; all scaled down when the sum is over the cap."""
    total = sum(areas_m2)
    if total <= 0 or cap <= 0:
        return [0 for _ in areas_m2]
    out = [int(min(most, max(least, cap * a / total))) for a in areas_m2]
    if sum(out) > cap:
        scale = cap / sum(out)
        out = [int(q * scale) for q in out]
    return out


def _grid_points(x: float, y: float, heading: float, box: Box, step: float) -> F64:
    """Sample points over the whole plan box (not only its outline), turned and moved."""
    x0, y0, x1, y1 = box
    us = np.linspace(x0, x1, max(2, math.ceil((x1 - x0) / step) + 1))
    vs = np.linspace(y0, y1, max(2, math.ceil((y1 - y0) / step) + 1))
    uu, vv = np.meshgrid(us, vs)
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    return np.column_stack(
        [x + uu.ravel() * c - vv.ravel() * s, y + uu.ravel() * s + vv.ravel() * c]
    )


def _row_heading(model: KitModelInfo, tx: float, ty: float) -> float:
    """Heading that runs the model's ``facing`` axis along (tx, ty)."""
    deg = math.degrees(math.atan2(ty, tx))
    return (deg - 90.0) % 360.0 if model.facing == "along_y" else deg % 360.0


def _along(model: KitModelInfo) -> float:
    """The model's size along its row."""
    x0, y0, x1, y1 = model.box
    return (y1 - y0) if model.facing == "along_y" else (x1 - x0)


def _pick(models: Sequence[KitModelInfo], key: str) -> KitModelInfo:
    total = sum(max(m.weight, 0.0) for m in models)
    if total <= 0:
        return models[min(int(_h("model", key) * len(models)), len(models) - 1)]
    at = _h("model", key) * total
    for m in models:
        at -= max(m.weight, 0.0)
        if at < 0:
            return m
    return models[-1]


def _placement(
    pid: str,
    model: KitModelInfo,
    x: float,
    y: float,
    heading: float,
    area: str,
    foot: float,
    value: float,
) -> Placement:
    return Placement(
        id=pid,
        model=model.name,
        model_id=model.model_id,
        x=round(x, 3),
        y=round(y, 3),
        base_z=model.base_z,
        heading=round(heading % 360.0, 3),
        rule=RULE,
        category=model.role,
        tier=STONE_TIER,
        value=round(value, 6),
        source=area,
        tile=tile_index(x, y),
        foot_m=foot,
        sink_m=model.sink_m if model.sink_m > 0 else STONE_SINK_M,
        dynamic=model.dynamic,
    )


def plan_cemeteries(
    areas: Sequence[PropArea],
    style: KitStyle,
    models: Mapping[str, Sequence[KitModelInfo]],
    space: KitSpace,
    *,
    ground: GroundFn | None = None,
    deleted: frozenset[str] = frozenset(),
) -> CemeteryPlan:
    """The fill of every cemetery in ``areas`` (see the module docstring). Accepted
    stones and plots are added to ``space.objects``; refusals are counted in ``space``
    (``cemetery:<reason>``) and per area."""
    stones = tuple(models.get(STONE_ROLE, ()))
    plots = tuple(models.get(PLOT_ROLE, ()))
    cap = int(style.num("budget", "graves", 1500))
    row = style.num(RULE, "row", 3.2)
    pitch = style.num(RULE, "stone", 2.0)
    rows = max(1, int(style.num(RULE, "rows", 4)))
    block = style.num(RULE, "block", 21.5)
    aisle = style.num(RULE, "aisle", 3.0)
    edge = style.num(RULE, "edge", 2.5)
    jitter = style.num(RULE, "jitter", 0.25)
    turn = style.num(RULE, "turn", 3.0)
    gap = style.num(RULE, "gap", 0.15)
    slope_max = style.num(RULE, "slope", 0.3)
    plot_step = style.num(RULE, "plot_step", 0.4)
    near = max(style.num(RULE, "near", 10.0), 1.0)
    areas = sorted((a for a in areas if a.rings), key=lambda a: a.id)
    if not areas or cap <= 0 or row <= 0 or pitch <= 0 or block <= 0 or not (stones or plots):
        if areas and not (stones or plots):
            space.count(f"{RULE}:no model", len(areas))
        return CemeteryPlan((), (), cap)
    quota = quotas(
        [a.area_m2 for a in areas],
        cap,
        int(style.num(RULE, "max", 600)),
        int(style.num(RULE, "min", 40)),
    )
    sight = space.margins.sight_height
    width = rows * row
    out: list[tuple[Placement, Box]] = []
    fills: list[CemeteryFill] = []
    used_models: dict[str, float] = {}

    for area, most in zip(areas, quota, strict=True):
        rings = [np.asarray(r, dtype=np.float64) for r in area.rings]
        refused: dict[str, int] = {}

        def no(why: str, refused: dict[str, int] = refused) -> None:
            refused[why] = refused.get(why, 0) + 1
            space.count(f"{RULE}:{why}")

        if area.id in deleted:
            fills.append(CemeteryFill(area.id, area.area_m2, 0, most, 0, 0, 0, {}))
            continue
        tx, ty, cx, cy, length, across = long_axis(rings)
        nx, ny = -ty, tx
        pu, pv = block + aisle, width + aisle
        ni = math.ceil(length / 2 / pu)
        nj = math.ceil(across / 2 / pv)
        cells: list[tuple[int, float, int, int, float, float]] = []
        for i in range(-ni, ni + 1):
            for j in range(-nj, nj + 1):
                bx, by = cx + tx * i * pu + nx * j * pv, cy + ty * i * pu + ny * j * pv
                qx = np.array([0.0, -0.25, 0.25, 0.0, 0.0]) * block
                qy = np.array([0.0, 0.0, 0.0, -0.25, 0.25]) * width
                px, py = bx + tx * qx + nx * qy, by + ty * qx + ny * qy
                if not bool(points_inside(rings, px, py).any()):
                    continue
                c = np.array([bx]), np.array([by])
                d = min(
                    float(space.carriageway.clearance(*c)[0]), float(space.walk.clearance(*c)[0])
                )
                cells.append((int(max(d, 0.0) // near), _h("block", area.id, i, j), i, j, bx, by))
        cells.sort()
        left = most
        n_plots = n_stones = n_deleted = 0
        rest: list[tuple[int, int, float, float]] = []

        # Plots first: one placement for a whole block of stones, on level ground only.
        for _, _, i, j, bx, by in cells:
            if left <= 0 or not plots:
                rest.append((i, j, bx, by))
                continue
            pid = f"kit/{RULE}/{area.id}/p{i}_{j}"
            model = _pick(plots, pid)
            flip = 180.0 if _h("flip", pid) < 0.5 else 0.0
            heading = (_row_heading(model, tx, ty) + flip) % 360.0
            pts = _grid_points(bx, by, heading, model.box, PLOT_SAMPLE_M)
            why = None
            if not in_core_box(bx, by):
                why = "plot outside the core box"
            elif not bool(points_inside(rings, pts[:, 0], pts[:, 1]).all()):
                why = "plot over the outline"
            elif ground is not None:
                z = np.asarray(ground(pts[:, 0], pts[:, 1]), dtype=np.float64)
                if float(z.max() - z.min()) > plot_step:
                    why = "plot ground not level"
            if why is None:
                hit = space.check(pts, model.height > sight)
                why = f"plot {hit}" if hit is not None else None
            if why is not None:
                no(why)
                rest.append((i, j, bx, by))
                continue
            left -= 1
            x0, y0, x1, y1 = model.box
            half_w = min(x1 - x0, y1 - y0) / 2
            half_l = max(x1 - x0, y1 - y0) / 2
            lx, ly = (tx, ty) if _along(model) >= 2 * half_w else (nx, ny)
            for k in (-0.5, 0.0, 0.5):
                space.objects.add(bx + lx * k * half_l, by + ly * k * half_l, half_w)
            if pid in deleted:
                n_deleted += 1
                continue
            value = (left + 1) / most
            out.append((_placement(pid, model, bx, by, heading, area.id, half_w, value), model.box))
            used_models[model.name] = model.distance
            n_plots += 1

        # Single stones in the blocks that took no plot.
        step = max(pitch, max((_along(m) for m in stones), default=0.0) + STONE_GAP_M)
        count = max(1, int(block // step))
        for i, j, bx, by in rest:
            if left <= 0 or not stones:
                break
            for r in range(rows):
                v = (r - (rows - 1) / 2) * row
                for k in range(count):
                    if left <= 0:
                        break
                    pid = f"kit/{RULE}/{area.id}/{i}_{j}/{r}_{k}"
                    if _h("gap", pid) < gap:
                        continue
                    model = _pick(stones, pid)
                    u = (k - (count - 1) / 2) * step + (_h("along", pid) - 0.5) * 2 * jitter
                    x, y = bx + tx * u + nx * v, by + ty * u + ny * v
                    heading = _row_heading(model, tx, ty) + (_h("turn", pid) - 0.5) * 2 * turn
                    one = np.array([x]), np.array([y])
                    why = None
                    if not in_core_box(x, y):
                        why = "outside the core box"
                    elif not bool(points_inside(rings, *one)[0]):
                        why = "outside the area"
                    elif float(distance_to_rings(rings, *one)[0]) < edge:
                        why = "edge"
                    elif ground is not None and _slope(ground, x, y) > slope_max:
                        why = "steep"
                    else:
                        why = space.check(
                            footprint_points(x, y, heading, model.box), model.height > sight
                        )
                    if why is not None:
                        no(why)
                        continue
                    left -= 1
                    x0, y0, x1, y1 = model.box
                    radius = max(abs(x0), abs(x1), abs(y0), abs(y1))
                    # A small disc, so that the next stone of the row is not refused.
                    space.objects.add(x, y, min(radius * 0.7, STONE_DISC_M))
                    if pid in deleted:
                        n_deleted += 1
                        continue
                    out.append(
                        (
                            _placement(
                                pid,
                                model,
                                x,
                                y,
                                heading,
                                area.id,
                                min(radius, 2.0),
                                (left + 1) / most,
                            ),
                            model.box,
                        )
                    )
                    used_models[model.name] = model.distance
                    n_stones += 1
        fills.append(
            CemeteryFill(
                area.id,
                round(area.area_m2, 1),
                len(cells),
                most,
                n_plots,
                n_stones,
                n_deleted,
                dict(sorted(refused.items())),
            )
        )
    out.sort(key=lambda a: a[0].id)
    return CemeteryPlan(
        tuple(out),
        tuple(fills),
        cap,
        {name: d for name, d in sorted(used_models.items()) if d > 0},
    )


def _slope(ground: GroundFn, x: float, y: float) -> float:
    """Rise over run of the ground at a point."""
    d = SLOPE_PROBE_M
    z = np.asarray(
        ground(np.array([x + d, x - d, x, x]), np.array([y, y, y + d, y - d])), dtype=np.float64
    )
    return float(math.hypot(z[0] - z[1], z[2] - z[3]) / (2 * d))
