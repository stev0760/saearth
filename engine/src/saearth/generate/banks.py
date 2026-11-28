"""Flood banks (levees) and embankments raised along their mapped lines.

The 30 m elevation data cannot show a levee a few metres high and wide, so a town
behind one comes out flat (the owner's play-test: "the levee ... basically got
flattened"). This stage raises a bank along each ``man_made=dyke`` line
(``saearth.fetch.banks``) the way railway beds are graded into the ground
(``railbed.grade_beds``): grid nodes near the line are raised to the crest, the ground
beyond falls back to its own height on the bank's side slope. Only raised, never cut.

- **Height**: the crest stands ``height`` above the lower side (the lower of the ground
  either side of the line at the bank's foot, smoothed along the line over
  ``smooth_m``): from a ``height`` tag when the map has one, else the preset's default
  (``street bank height=``); an editor override per bank (``bank_heights``: layer
  ``banks``, op ``set``, ``{"height": m}`` keyed by the way's stable ID) wins over both.
  The crest also stands at least ``above_high_m`` over the higher side (own choice):
  where the coarse elevation data has smeared the bank into a terrace on the town
  side, a crest set only from the river side would sit below the town and not read as
  a bank from there.
- **Shape on the grid**: the crest is flat over half its width plus half a grid cell
  either side of the line, so at least one row of grid nodes carries it whatever the
  line's position (the drawn crest is therefore about a cell wide on the 12.5 m grid,
  wider than a real crest; railway beds do the same); then the side slope.
- **Roads crossing a bank cut through it** (own choice): within a road's half width
  plus ``clear_m`` the ground keeps its height, and the bank falls to the road on its
  side slope. The road profiles, junctions and path heights stay as graded, so the
  junction and ride measures of spikes 19 and 22 are not touched. Real levees carry
  roads over on ramps or close them with flood gates; a ramp would regrade the road
  profiles and is left for an override.
- River-bed nodes are not raised, except under the crest band (a levee standing on
  the shore of the coarse carved bed keeps its crest; its sides stop at the water).
- ``man_made=embankment`` lines are one-sided slopes, not banks; they are listed but not
  raised.

Deterministic: lines in ID order, nodes combined by maximum.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.edits import Edit, replay
from saearth.generate._roadgrade import GridSpec, sample_triangles
from saearth.model.coords import LocalFrame

F64 = NDArray[np.float64]

BANKS_LAYER = "banks"
STEP_M = 5.0
"""Bank lines are sampled about this finely."""
HEIGHT_RANGE_M = (0.3, 15.0)
"""Mapped or edited heights outside this range are ignored."""


@dataclass(frozen=True)
class BankLine:
    id: str
    points: F64
    """(n, 2) local metres."""
    kind: str
    """``dyke`` or ``embankment``."""
    height_m: float | None = None
    """From the ``height`` tag (None when not mapped or unreadable)."""
    name: str | None = None


def _height_tag(value: str | None) -> float | None:
    if not value:
        return None
    text = value.strip().lower().removesuffix("m").strip()
    try:
        out = float(text)
    except ValueError:
        return None
    lo, hi = HEIGHT_RANGE_M
    return out if lo <= out <= hi else None


def bank_lines(
    ways: Iterable[tuple[str, Sequence[str], Mapping[str, str]]],
    nodes: Mapping[str, tuple[float, float]],
    frame: LocalFrame,
) -> list[BankLine]:
    """Bank lines in local metres from raw ways ``(id, node refs, tags)``, sorted by ID.
    Values are data, never instructions."""
    out = []
    for way_id, refs, tags in ways:
        pts = [frame.to_local(*nodes[r]) for r in refs if r in nodes]
        if len(pts) < 2:
            continue
        out.append(
            BankLine(
                way_id,
                np.array(pts, dtype=np.float64),
                tags.get("man_made", "dyke"),
                _height_tag(tags.get("height")),
                tags.get("name"),
            )
        )
    return sorted(out, key=lambda b: b.id)


def bank_heights(edits: Iterable[Edit], bank_ids: Iterable[str]) -> dict[str, float]:
    """Bank ID -> crest height from the override log (layer ``banks``, op ``set`` on a
    bank of ``bank_ids``, ``{"height": metres}``; later edits win, ``null`` restores
    the rule's height)."""
    base: dict[str, dict[str, dict[str, object]]] = {BANKS_LAYER: {i: {} for i in bank_ids}}
    state = replay(base, [e for e in edits if e.layer == BANKS_LAYER]).features
    out: dict[str, float] = {}
    for fid, props in sorted(state.get(BANKS_LAYER, {}).items()):
        value = props.get("height") if isinstance(props, Mapping) else None
        if isinstance(value, int | float) and not isinstance(value, bool):
            lo, hi = HEIGHT_RANGE_M
            if lo <= float(value) <= hi:
                out[fid] = float(value)
    return out


@dataclass(frozen=True, eq=False)
class BankGrade:
    heights: NDArray[np.float32]
    crests: Mapping[str, tuple[F64, F64]] = field(default_factory=dict)
    """Bank ID -> (points (n, 2), crest heights (n,)) as raised."""
    heights_used: Mapping[str, tuple[float, str]] = field(default_factory=dict)
    """Bank ID -> (crest height above the lower side, where it came from: ``edit``,
    ``tag`` or ``preset``)."""
    changed_nodes: int = 0
    max_raise_m: float = 0.0
    length_m: float = 0.0
    skipped: tuple[tuple[str, str], ...] = ()


def _resample(points: F64, step: float) -> F64:
    seg = np.hypot(*np.diff(points, axis=0).T)
    s = np.concatenate([[0.0], np.cumsum(seg)])
    n = max(2, math.ceil(s[-1] / step) + 1)
    t = np.linspace(0.0, s[-1], n)
    out: F64 = np.column_stack([np.interp(t, s, points[:, 0]), np.interp(t, s, points[:, 1])])
    return out


def _smooth(values: F64, window: int) -> F64:
    if window <= 1 or len(values) < 3:
        return values
    k = min(window, len(values))
    pad = np.pad(values, (k // 2, k - 1 - k // 2), mode="edge")
    out: F64 = np.convolve(pad, np.ones(k) / k, mode="valid")
    return out


def grade_banks(
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    lines: Sequence[BankLine],
    *,
    height_m: float,
    crest_m: float,
    slope: float,
    smooth_m: float = 60.0,
    clear_m: float = 2.0,
    above_high_m: float = 1.0,
    roads: Sequence[tuple[F64, float]] = (),
    water: NDArray[np.bool_] | None = None,
    overrides: Mapping[str, float] | None = None,
) -> BankGrade:
    """A new grid with the banks raised (see the module notes). ``roads`` are vehicle
    road centre lines with half widths (cut through); ``water`` marks grid nodes that
    are never raised. ``heights`` is not modified."""
    h = np.asarray(heights, dtype=np.float64)
    rows, cols = h.shape
    spec = GridSpec(spacing, origin[0], origin[1], rows, cols)
    overrides = overrides or {}
    target = np.full_like(h, -np.inf)
    band = np.zeros(h.shape, dtype=bool)
    crests: dict[str, tuple[F64, F64]] = {}
    used: dict[str, tuple[float, str]] = {}
    skipped: list[tuple[str, str]] = []
    length = 0.0
    x_lo, x_hi = spec.x0, spec.x0 + (cols - 1) * spacing
    y_lo, y_hi = spec.y0, spec.y0 + (rows - 1) * spacing

    def ground(p: F64) -> F64:
        q = np.column_stack([np.clip(p[:, 0], x_lo, x_hi), np.clip(p[:, 1], y_lo, y_hi)])
        out: F64 = sample_triangles(h, spec, q[:, 0], q[:, 1])
        return out

    for line in lines:
        if line.kind != "dyke":
            skipped.append((line.id, f"{line.kind}: a one-sided slope, not raised"))
            continue
        if line.id in overrides:
            hgt, source = overrides[line.id], "edit"
        elif line.height_m is not None:
            hgt, source = line.height_m, "tag"
        else:
            hgt, source = height_m, "preset"
        pts = _resample(line.points, STEP_M)
        inside = (pts[:, 0] > x_lo) & (pts[:, 0] < x_hi) & (pts[:, 1] > y_lo) & (pts[:, 1] < y_hi)
        if inside.sum() < 2:
            skipped.append((line.id, "outside the grid"))
            continue
        pts = pts[inside]
        d = np.gradient(pts, axis=0)
        d /= np.maximum(np.hypot(d[:, 0], d[:, 1]), 1e-9)[:, None]
        n = np.column_stack([-d[:, 1], d[:, 0]])
        foot = crest_m / 2.0 + hgt * slope

        left, right, mid = ground(pts + n * foot), ground(pts - n * foot), ground(pts)
        low = np.minimum.reduce([left, right, mid])
        high = np.maximum(left, right)
        window = max(1, round(smooth_m / STEP_M))
        crest = np.maximum(_smooth(low, window) + hgt, _smooth(high, window) + above_high_m)
        crest = np.maximum(crest, mid + 0.5)
        crests[line.id] = (pts, crest)
        used[line.id] = (hgt, source)
        length += float(np.hypot(*np.diff(pts, axis=0).T).sum())
        flat = crest_m / 2.0 + spacing / 2.0
        reach = flat + 15.0 * slope + spacing
        for k in range(len(pts) - 1):
            a, b = pts[k], pts[k + 1]
            za, zb = crest[k], crest[k + 1]
            c0 = max(math.floor((min(a[0], b[0]) - reach - spec.x0) / spacing), 0)
            c1 = min(math.ceil((max(a[0], b[0]) + reach - spec.x0) / spacing), cols - 1)
            r0 = max(math.floor((min(a[1], b[1]) - reach - spec.y0) / spacing), 0)
            r1 = min(math.ceil((max(a[1], b[1]) + reach - spec.y0) / spacing), rows - 1)
            if c1 < c0 or r1 < r0:
                continue
            xs = spec.x0 + np.arange(c0, c1 + 1) * spacing
            ys = spec.y0 + np.arange(r0, r1 + 1) * spacing
            gx, gy = np.meshgrid(xs, ys)
            dx, dy = b[0] - a[0], b[1] - a[1]
            l2 = dx * dx + dy * dy
            t = np.clip(((gx - a[0]) * dx + (gy - a[1]) * dy) / max(l2, 1e-12), 0.0, 1.0)
            dist = np.hypot(gx - (a[0] + t * dx), gy - (a[1] + t * dy))
            z = za + t * (zb - za)
            want = z - np.maximum(dist - flat, 0.0) / slope
            view = target[r0 : r1 + 1, c0 : c1 + 1]
            np.maximum(view, want, out=view)
            band[r0 : r1 + 1, c0 : c1 + 1] |= dist <= flat
    # Roads cut through: the ground near a road keeps its height, the bank falls to it.
    cap = np.full_like(h, np.inf)
    if roads and np.isfinite(target).any():
        rr, cc = np.nonzero(np.isfinite(target) & (target > h))
        if rr.size:
            px = spec.x0 + cc * spacing
            py = spec.y0 + rr * spacing
            best = np.full(rr.size, np.inf)
            for line_pts, half in roads:
                q = np.asarray(line_pts, dtype=np.float64)[:, :2]
                if len(q) < 2:
                    continue
                lo = q.min(axis=0) - 60.0
                hi = q.max(axis=0) + 60.0
                near = (px >= lo[0]) & (px <= hi[0]) & (py >= lo[1]) & (py <= hi[1])
                if not near.any():
                    continue
                sx, sy = px[near], py[near]
                dmin = np.full(sx.size, np.inf)
                for a, b in itertools.pairwise(q):
                    dx, dy = b[0] - a[0], b[1] - a[1]
                    l2 = max(dx * dx + dy * dy, 1e-12)
                    t = np.clip(((sx - a[0]) * dx + (sy - a[1]) * dy) / l2, 0.0, 1.0)
                    dmin = np.minimum(dmin, np.hypot(sx - (a[0] + t * dx), sy - (a[1] + t * dy)))
                best[near] = np.minimum(best[near], dmin - half - clear_m)
            allowed = h[rr, cc] + np.maximum(best, 0.0) / slope
            cap[rr, cc] = np.where(np.isfinite(best), allowed, np.inf)
    new = np.maximum(h, np.minimum(target, cap))
    if water is not None:
        # The crest band is raised even where the carved river bed reaches it (a levee
        # on the shore); the bank's sides never go into the water.
        new = np.where(water & ~band, h, new)
    diff = new - h
    return BankGrade(
        heights=new.astype(np.float32),
        crests=crests,
        heights_used=used,
        changed_nodes=int(np.count_nonzero(diff > 1e-6)),
        max_raise_m=float(diff.max()) if diff.size else 0.0,
        length_m=length,
        skipped=tuple(skipped),
    )
