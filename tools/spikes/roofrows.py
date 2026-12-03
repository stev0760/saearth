"""Roofs along terrace rows (``ridge=along_row``, docs/spikes/90-terrace-ridges.md)
measured on a built map's stored build state.

    python tools/dev.py py tools/spikes/roofrows.py <library> <map id> [options]
    python tools/dev.py py tools/spikes/roofrows.py --state <state.pickle> [options]

Loads ``maps/<map id>/build/stages/world/state.pickle`` (the stored world a build keeps
for its quick stages) and decides heights and roofs again, as the pipeline does, from
the stored typed buildings (``building_set``) with the map's preset and the code in
this checkout: once with every class's ``ridge`` key off, once with the preset as it
is. ``--compare`` first checks that the keyless replay gives the stored roofs back
(form, eave and top of every building the build kept), so the counts are trusted only
when the rest of the roof code is the code that built the map.

Prints what the key changes (how many roofs turn, which branch of the rule each attached
roof took, how many turned roofs met the rise cap, how many mapped-height buildings had
their walls lowered by a larger roof) and, for each pair of neighbouring turned roofs,
how far their ridges step in height and lie apart in plan.

``--render X Y HALF`` (repeatable) draws the roofs of the square of side 2 HALF round
map point X, Y twice, before and after, as a hillshaded height field seen from above
and from a low oblique camera, into ``--out`` (PNG, geometry only: no game texture).
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import pickle
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from saearth.generate import buildings as gb
from saearth.generate.building_preset import load_building_preset
from saearth.generate.building_style import roof_rules, storey_caps
from saearth.model.buildings import Building, points_in_rings
from saearth.writers.png import write_png

GRID_M = 12.5
"""Spacing of the stored ground grid (``saearth.build.terrain.SPACING``)."""


def load_state(args: argparse.Namespace) -> dict[str, Any]:
    if args.state is not None:
        path = Path(args.state)
    else:
        path = Path(args.library) / "maps" / args.map_id / "build" / "stages" / "world"
        path = path / "state.pickle"
    with path.open("rb") as handle:
        state: dict[str, Any] = pickle.load(handle)
    return state


def replay(state: dict[str, Any]) -> tuple[list[Building], gb.RoofResult, gb.RoofResult]:
    """(decided buildings, roofs with every ridge key off, roofs with the preset as it
    is), from the stored typed buildings, as ``build.pipeline`` decides them."""
    preset = load_building_preset(state["preset_name"])
    decided = gb.decide_heights(
        state["building_set"].buildings, max_storeys=storey_caps(preset)
    ).buildings
    rules = roof_rules(preset)
    keyless = {c: dataclasses.replace(r, ridge_along_row=False) for c, r in rules.items()}
    return (
        list(decided),
        gb.decide_roofs(decided, rules=keyless),
        gb.decide_roofs(decided, rules=rules),
    )


def compare(stored: Sequence[Building], again: Sequence[Building]) -> dict[str, Any]:
    """The replayed roofs against the stored ones, by ID (business fronts made flat after
    the roofs are left out: the replay does not make them)."""
    by_id = {b.id: b for b in again}
    same = 0
    diffs: list[str] = []
    skipped = 0
    for b in stored:
        r = by_id.get(b.id)
        if r is None or b.roof_reason == "business front":
            skipped += 1
            continue
        if (b.roof, b.eave_m, b.height_m) == (r.roof, r.eave_m, r.height_m):
            same += 1
        else:
            diffs.append(
                f"{b.id}: {b.roof} {b.eave_m} {b.height_m} / {r.roof} {r.eave_m} {r.height_m}"
            )
    return {
        "compared": same + len(diffs),
        "same": same,
        "differ": len(diffs),
        "left_out": skipped,
        "first_differences": diffs[:10],
    }


def changes(old: Sequence[Building], new: Sequence[Building]) -> dict[str, Any]:
    out: Counter[str] = Counter()
    for a, b in zip(old, new, strict=True):
        if a.roof not in ("gabled", "hipped"):
            continue
        if b.ridge_across:
            out["turned"] += 1
        if a.roof != b.roof:
            out[f"{a.roof} -> {b.roof}"] += 1
        if a.height_m != b.height_m:
            out["top changed"] += 1
        if a.eave_m != b.eave_m:
            out["eave changed (mapped height)"] += 1
        if b.row_trim is not None:
            out["row roofs (gables on party walls)"] += 1
            if b.row_trim != (0.0, 0.0):
                out["row roofs cut back"] += 1
        if (a.roof, a.eave_m, a.height_m, a.ridge_across, a.row_trim) != (
            b.roof,
            b.eave_m,
            b.height_m,
            b.ridge_across,
            b.row_trim,
        ):
            out["roofs changed"] += 1
    return dict(sorted(out.items()))


def neighbours(buildings: Sequence[Building], gap: float = 0.6) -> list[tuple[str, str]]:
    """Pairs of attached buildings whose outlines run within ``gap`` of each other along
    an edge (the mid-point of an edge, 0.15 m outside, within ``gap`` of the other's
    outline), each pair once, sorted."""
    att = [b for b in sorted(buildings, key=lambda x: x.id) if b.attached]
    cell = 20.0
    grid: dict[tuple[int, int], list[int]] = {}
    seg_a: list[np.ndarray] = []
    seg_b: list[np.ndarray] = []
    owner: list[int] = []
    for i, b in enumerate(att):
        for k in range(len(b.outer)):
            a, c = b.outer[k], b.outer[(k + 1) % len(b.outer)]
            j = len(owner)
            seg_a.append(a)
            seg_b.append(c)
            owner.append(i)
            lo = np.minimum(a, c) - gap
            hi = np.maximum(a, c) + gap
            for cx in range(math.floor(lo[0] / cell), math.floor(hi[0] / cell) + 1):
                for cy in range(math.floor(lo[1] / cell), math.floor(hi[1] / cell) + 1):
                    grid.setdefault((cx, cy), []).append(j)
    sa, sb, own = np.array(seg_a), np.array(seg_b), np.array(owner)
    pairs: set[tuple[str, str]] = set()
    for j in range(len(own)):
        a, c = sa[j], sb[j]
        length = float(np.hypot(*(c - a)))
        if length < 1.0:
            continue
        d = (c - a) / length
        q = (a + c) / 2 + np.array([d[1], -d[0]]) * 0.15
        cand = np.array(
            [
                i
                for i in grid.get((math.floor(q[0] / cell), math.floor(q[1] / cell)), ())
                if own[i] != own[j]
            ],
            dtype=np.int64,
        )
        if cand.size == 0:
            continue
        ea, dd = sa[cand], sb[cand] - sa[cand]
        t = np.clip(((q - ea) * dd).sum(1) / np.maximum((dd * dd).sum(1), 1e-12), 0, 1)
        dist = np.hypot(*(q - ea - t[:, None] * dd).T)
        for i in cand[dist <= gap]:
            x, y = att[own[j]].id, att[own[i]].id
            pairs.add((min(x, y), max(x, y)))
    return sorted(pairs)


def ridge_steps(
    new: Sequence[Building], floors: Mapping[str, float], pairs: Sequence[tuple[str, str]]
) -> dict[str, Any]:
    """For neighbouring turned roofs: the step between their ridge tops and eaves (m),
    how far apart their ridge lines lie in plan (m) and the angle between them."""
    by_id = {b.id: b for b in new}
    dz: list[float] = []
    de: list[float] = []
    off: list[float] = []
    ang: list[float] = []
    mixed = 0
    for x, y in pairs:
        a, b = by_id.get(x), by_id.get(y)
        if a is None or b is None or x not in floors or y not in floors:
            continue
        if a.roof not in ("gabled", "hipped") or b.roof not in ("gabled", "hipped"):
            continue
        if a.ridge_across != b.ridge_across:
            mixed += 1
            continue
        if not a.ridge_across:
            continue
        assert a.height_m is not None and b.height_m is not None
        assert a.eave_m is not None and b.eave_m is not None
        ca, xa, _, _ = gb.roof_frame(a)
        cb, xb, _, _ = gb.roof_frame(b)
        dz.append(abs(floors[x] + a.height_m - floors[y] - b.height_m))
        de.append(abs(floors[x] + a.eave_m - floors[y] - b.eave_m))
        na = np.array([-xa[1], xa[0]])
        off.append(abs(float((cb - ca) @ na)))
        ang.append(math.degrees(math.acos(min(1.0, abs(float(xa @ xb))))))

    def pct(v: list[float]) -> dict[str, float]:
        if not v:
            return {}
        arr = np.array(v)
        return {f"p{q}": round(float(np.percentile(arr, q)), 2) for q in (25, 50, 75, 90)}

    one = sum(1 for z, o, g in zip(dz, off, ang, strict=True) if z <= 0.3 and o <= 0.5 and g <= 5)
    return {
        "pairs_both_turned": len(dz),
        "pairs_one_turned": mixed,
        "ridge_top_step_m": pct(dz),
        "eave_step_m": pct(de),
        "ridge_offset_in_plan_m": pct(off),
        "angle_deg": pct(ang),
        "one_ridge (step <= 0.3 m, offset <= 0.5 m, angle <= 5 deg)": one,
    }


# --------------------------------------------------------------------------------------
# Renders (geometry only)
# --------------------------------------------------------------------------------------


def _ground(
    real: np.ndarray, origin: tuple[float, float], x: np.ndarray, y: np.ndarray
) -> np.ndarray:
    fx = np.clip((x - origin[0]) / GRID_M, 0, real.shape[1] - 1.001)
    fy = np.clip((y - origin[1]) / GRID_M, 0, real.shape[0] - 1.001)
    ix, iy = fx.astype(int), fy.astype(int)
    tx, ty = fx - ix, fy - iy
    r = real.astype(np.float64)
    return (
        r[iy, ix] * (1 - tx) * (1 - ty)
        + r[iy, ix + 1] * tx * (1 - ty)
        + r[iy + 1, ix] * (1 - tx) * ty
        + r[iy + 1, ix + 1] * tx * ty
    )


def height_field(
    buildings: Sequence[Building],
    floors: Mapping[str, float],
    real: np.ndarray,
    origin: tuple[float, float],
    centre: tuple[float, float],
    half: float,
    px: float = 0.25,
) -> tuple[np.ndarray, np.ndarray]:
    """(height, is-building) on a square of side ``2 half`` round ``centre``: the ground,
    and each building's walls up to its roof (pitched roofs as their planes)."""
    n = round(2 * half / px)
    xs = centre[0] - half + (np.arange(n) + 0.5) * px
    ys = centre[1] + half - (np.arange(n) + 0.5) * px  # row 0 is north
    gx, gy = np.meshgrid(xs, ys)
    z = _ground(real, origin, gx, gy)
    mask = np.zeros_like(z, dtype=bool)
    for b in buildings:
        if b.id not in floors or b.roof is None or b.eave_m is None or b.height_m is None:
            continue
        lo, hi = b.outer.min(axis=0), b.outer.max(axis=0)
        if hi[0] < xs[0] or lo[0] > xs[-1] or hi[1] < ys[-1] or lo[1] > ys[0]:
            continue
        c0 = max(int((lo[0] - 1 - xs[0]) / px), 0)
        c1 = min(int((hi[0] + 1 - xs[0]) / px) + 1, n)
        r0 = max(int((ys[0] - hi[1] - 1) / px), 0)
        r1 = min(int((ys[0] - lo[1] + 1) / px) + 1, n)
        if c0 >= c1 or r0 >= r1:
            continue
        sx, sy = gx[r0:r1, c0:c1], gy[r0:r1, c0:c1]
        floor = floors[b.id]
        eave = floor + b.eave_m
        top = floor + b.height_m
        if b.roof in ("gabled", "hipped"):
            c, ax, hl, hw = gb.roof_frame(b)
            dx, dy = sx - c[0], sy - c[1]
            s = dx * ax[0] + dy * ax[1]
            t = -dx * ax[1] + dy * ax[0]
            inside = (np.abs(s) <= hl) & (np.abs(t) <= hw)
            run = hw - np.abs(t)
            if b.roof == "hipped":
                run = np.minimum(run, hl - np.abs(s))
            zz = eave + (top - eave) * np.clip(run / max(hw, 1e-6), 0, 1)
        else:
            inside = points_in_rings(sx, sy, b.rings)
            zz = np.full(sx.shape, eave if b.roof == "slab" else top)
        block = z[r0:r1, c0:c1]
        z[r0:r1, c0:c1] = np.where(inside, np.maximum(block, zz), block)
        mask[r0:r1, c0:c1] |= inside
    return z, mask


def _shade(z: np.ndarray, px: float) -> np.ndarray:
    gy, gx = np.gradient(z, px)
    nrm = np.dstack([-gx, gy, np.ones_like(z)])
    nrm /= np.linalg.norm(nrm, axis=2, keepdims=True)
    light = np.array([-0.5, 0.6, 0.62])
    light /= np.linalg.norm(light)
    out: np.ndarray = np.clip(nrm @ light, 0.0, 1.0)
    return out


def top_view(z: np.ndarray, mask: np.ndarray, px: float) -> np.ndarray:
    sh = _shade(z, px)
    rgb = np.empty((*z.shape, 3), dtype=np.float64)
    rgb[..., 0] = np.where(mask, 70 + 170 * sh, 60 + 90 * sh)
    rgb[..., 1] = np.where(mask, 70 + 170 * sh, 90 + 110 * sh)
    rgb[..., 2] = np.where(mask, 80 + 170 * sh, 50 + 70 * sh)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def oblique_view(
    z: np.ndarray,
    mask: np.ndarray,
    px: float,
    cam: tuple[float, float, float],
    look: tuple[float, float],
    size: tuple[int, int] = (960, 540),
    fov_deg: float = 70.0,
) -> np.ndarray:
    """A camera at ``cam`` (in the field's own metres: x east from the west edge, y
    north from the south edge, z absolute) looking towards ``look``, drawn by marching
    each screen column's ray over the height field front to back."""
    w, h = size
    n = z.shape[0]
    sh = _shade(z, px)
    yaw = math.atan2(look[1] - cam[1], look[0] - cam[0])
    focal = (w / 2) / math.tan(math.radians(fov_deg) / 2)
    horizon = h * 0.45
    ang = yaw - np.arctan((np.arange(w) - w / 2) / focal)  # screen right turns clockwise
    cosr = np.cos(ang - yaw)
    img = np.zeros((h, w, 3), dtype=np.float64)
    img[:] = (150, 190, 230)
    ybuf = np.full(w, float(h))
    rows = np.arange(h)[:, None]
    prev = None
    d = 1.0
    step = 0.05
    while d < 400.0:
        x = cam[0] + d * np.cos(ang)
        y = cam[1] + d * np.sin(ang)
        col = np.clip((x / px).astype(int), 0, n - 1)
        row = np.clip(((n * px - y) / px).astype(int), 0, n - 1)
        hz = z[row, col]
        out = (x < 0) | (y < 0) | (x >= n * px) | (y >= n * px)
        dist = d * cosr
        ytop = horizon - (hz - cam[2]) / dist * focal
        ytop = np.where(out, float(h), ytop)
        draw = (rows >= ytop[None, :]) & (rows < ybuf[None, :])
        s = sh[row, col]
        is_b = mask[row, col]
        roof = np.stack([70 + 170 * s, 70 + 170 * s, 80 + 170 * s], axis=1)
        ground = np.stack([60 + 90 * s, 90 + 110 * s, 50 + 70 * s], axis=1)
        colour = np.where(is_b[:, None], roof, ground)
        if prev is not None:
            # A span that rises steeply over the last sample along the ray is a wall
            # face (a roof at up to 60 degrees keeps the roof's shade).
            rising = (hz - prev) > max(0.3, 1.8 * step)
            colour = np.where((rising & is_b)[:, None], np.array([215.0, 200.0, 170.0]), colour)
        fog = min(d / 400.0, 1.0) ** 1.5
        colour = colour * (1 - fog) + np.array([150.0, 190.0, 230.0]) * fog
        img = np.where(draw[..., None], colour[None, :, :], img)
        ybuf = np.minimum(ybuf, np.maximum(ytop, 0))
        prev = hz
        step = 0.05 + d * 0.004
        d += step
    return np.clip(img, 0, 255).astype(np.uint8)


def render(
    state: dict[str, Any],
    variants: Mapping[str, Sequence[Building]],
    floors: Mapping[str, float],
    spots: Sequence[tuple[float, float, float]],
    cams: Sequence[tuple[float, float, float, float, float]],
    out: Path,
) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    real = np.asarray(state["real"])
    origin = tuple(state.get("core_origin") or (-3000.0, -3000.0))
    datum = float(state.get("datum") or 0.0)
    written: list[str] = []
    px = 0.25
    for k, (x, y, half) in enumerate(spots):
        for name, blds in variants.items():
            z, mask = height_field(blds, floors, real, (origin[0], origin[1]), (x, y), half, px)
            p = out / f"top{k}_{name}.png"
            write_png(top_view(z, mask, px), p)
            written.append(str(p))
            for j, (cx, cy, cz, lx, ly) in enumerate(cams):
                if abs(cx - x) > half or abs(cy - y) > half:
                    continue
                camf = (cx - (x - half), cy - (y - half), cz + datum)
                lookf = (lx - (x - half), ly - (y - half))
                p = out / f"cam{k}_{j}_{name}.png"
                write_png(oblique_view(z, mask, px, camf, lookf), p)
                written.append(str(p))
    return written


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("library", nargs="?")
    ap.add_argument("map_id", nargs="?")
    ap.add_argument("--state", help="a stored world state.pickle instead of library and map")
    ap.add_argument("--compare", action="store_true", help="check the keyless replay first")
    ap.add_argument(
        "--render", type=float, nargs=3, action="append", default=[], metavar=("X", "Y", "HALF")
    )
    ap.add_argument(
        "--camera",
        type=float,
        nargs=5,
        action="append",
        default=[],
        metavar=("X", "Y", "Z", "LOOKX", "LOOKY"),
        help="an oblique view from a map point inside a --render square",
    )
    ap.add_argument("--out", type=Path, default=Path("local/c90/renders"))
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    if args.state is None and (args.library is None or args.map_id is None):
        ap.error("give a library and a map id, or --state")
    t0 = time.time()
    state = load_state(args)
    decided, old, new = replay(state)
    out: dict[str, Any] = {"preset": state["preset_name"], "buildings": len(decided)}
    if args.compare:
        out["keyless replay against the stored roofs"] = compare(state["built"], old.buildings)
    out["rule branches (attached pitched roofs)"] = dict(new.rows)
    out["changes"] = changes(old.buildings, new.buildings)
    out["by form before"] = dict(old.by_form)
    out["by form after"] = dict(new.by_form)
    standing = state["building_meshes"].standing
    floors = {s.id: float(s.floor_z) for s in standing}
    kept = {b.id for b in state["built"]}
    new_kept = [b for b in new.buildings if b.id in kept]
    out["neighbours"] = ridge_steps(new_kept, floors, neighbours(new_kept))
    if args.render:
        old_kept = [b for b in old.buildings if b.id in kept]
        out["renders"] = render(
            state,
            {"before": old_kept, "after": new_kept},
            floors,
            [tuple(r) for r in args.render],
            [tuple(c) for c in args.camera],
            args.out,
        )
    out["seconds"] = round(time.time() - t0, 1)
    print(json.dumps(out, indent=1))
    if args.json is not None:
        args.json.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
