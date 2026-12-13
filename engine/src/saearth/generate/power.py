"""Power lines (docs/spikes/76-power-lines.md): the supports of the mapped lines for the
lived-in kit, and the wires strung between the supports the kit placed, as drawn-only
tile geometry. This module writes no file.

Supports (``line_supports``, run inside the kit's ``decide_kit`` as its ``power`` rule):

- every mapped ``power=line`` or ``power=minor_line`` way is followed through the core;
  its mapped ``power=tower`` nodes become the stock lattice pylon, its ``power=pole``
  nodes stay the kit's mapped poles (``kit/mapped/...``), ``power=portal`` nodes end
  the line (no model);
- where a stretch of the line between two supports (or between a support and the core
  edge) is longer than ``max_span``, it is filled: a support at every bend of more than
  ``bend`` degrees, then evenly so no span is longer than ``span``. The filled support
  is the line's own kind (the most common mapped support kind on it, else a pylon for
  ``power=line`` and a pole for ``power=minor_line``);
- a pylon that would stand on a carriageway, a walk or in a building is moved along the
  line, up to ``snap`` metres each way, else left out (a finding).

Wires (``plan_wires``), one rule with a fallback:

- mapped lines: consecutive placed supports of the way, in the way's order;
- the kit's other poles (the street poles): each pole links to the nearest placed pole
  ahead and behind along its own crossarm-normal axis (within ``turn`` degrees of both
  poles' axes and ``max_span`` metres), when that pole picks it back;
- a span is strung only when every point of the wire is at least ``clear`` metres above
  the ground (and above a bridge deck it crosses), it crosses no building, and it passes
  through no tree mass (``trees`` or more trees within ``tree_reach`` metres of the line
  where the wire is lower than ``tree_top`` metres above the ground).

Each wire is a ribbon carrying the stock wire texture across it, sagging as a parabola,
drawn on both faces, with no collision (the stock wire models have none: their
collision entries are bounds only). The kit style gives each support role its attach
points, the ribbon width, the texture's u range and whether the ribbon stands upright
(as the stock wire models draw theirs) or lies flat. Spans are cut into
``min_segments`` to ``max_segments`` straight pieces, filed into the tile of each
piece's middle.

Determinism: inputs sorted by stable ID; no random numbers. Span IDs are
``kit/wires/<support a>~<support b>`` (a hand edit deleting one, layer ``kit``, removes
it, rule 7).
"""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate.bridges import Structures, StructureTile
from saearth.model.coords import in_core_box, tile_index_or_none

__all__ = [
    "SEGMENT_M",
    "Attach",
    "PowerLine",
    "Span",
    "SupportCand",
    "WirePlan",
    "WireStyle",
    "line_supports",
    "parse_attach",
    "plan_wires",
    "wire_structures",
]

F64 = NDArray[np.float64]
GroundFn = Callable[[F64, F64], F64]
SEGMENT_M = 25.0
"""Longest straight piece of a drawn wire (a span is cut into at least ``min_segments``)."""
SUPPORT_SNAP_M = 1.0
"""A mapped support node lies on its line within this many metres."""


# --------------------------------------------------------------------------------------
# Supports for the kit
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SupportCand:
    """A support the kit is asked to place (``role`` ``pylon`` or ``pole``)."""

    id: str
    role: str
    options: tuple[tuple[float, float, float, float], ...]
    """(x, y, tangent x, tangent y) tried in order: the spot, then along the line."""
    source: str


@dataclass(frozen=True)
class PowerLine:
    """A mapped line through the core: its supports' kit IDs in the way's order."""

    id: str
    kind: str
    """``line`` or ``minor_line``."""
    supports: tuple[str, ...]


def _cum(pts: F64) -> F64:
    seg = np.diff(pts, axis=0)
    return np.concatenate([[0.0], np.cumsum(np.hypot(seg[:, 0], seg[:, 1]))])


def _at(pts: F64, cum: F64, s: float) -> tuple[float, float, float, float]:
    """Point and unit tangent at distance ``s`` along the polyline."""
    s = min(max(s, 0.0), float(cum[-1]))
    i = min(int(np.searchsorted(cum, s, side="right")) - 1, len(pts) - 2)
    i = max(i, 0)
    d = pts[i + 1] - pts[i]
    n = float(math.hypot(*d)) or 1.0
    t = (s - cum[i]) / n
    p = pts[i] + d * t
    return float(p[0]), float(p[1]), float(d[0] / n), float(d[1] / n)


def _tangent(pts: F64, cum: F64, s: float, reach: float = 10.0) -> tuple[float, float]:
    """The line's direction at ``s``: from ``reach`` metres behind to ``reach`` ahead
    (the bisector at a bend)."""
    ax, ay, _, _ = _at(pts, cum, s - reach)
    bx, by, _, _ = _at(pts, cum, s + reach)
    dx, dy = bx - ax, by - ay
    n = math.hypot(dx, dy)
    if n < 1e-6:
        _, _, tx, ty = _at(pts, cum, s)
        return tx, ty
    return dx / n, dy / n


def _fill(pts: F64, cum: F64, s0: float, s1: float, span: float, bend: float) -> list[float]:
    """Distances of filled supports strictly inside (s0, s1): every vertex bending more
    than ``bend`` degrees, then evenly so no piece is longer than ``span``."""
    keys = [s0]
    for i in range(1, len(pts) - 1):
        if not s0 + 1.0 < cum[i] < s1 - 1.0:
            continue
        a = pts[i] - pts[i - 1]
        b = pts[i + 1] - pts[i]
        na, nb = float(math.hypot(*a)), float(math.hypot(*b))
        if na < 1e-6 or nb < 1e-6:
            continue
        cos = float(np.dot(a, b) / (na * nb))
        if math.degrees(math.acos(max(-1.0, min(1.0, cos)))) > bend:
            keys.append(float(cum[i]))
    keys.append(s1)
    out: list[float] = []
    for a, b in itertools.pairwise(keys):
        n = max(1, math.ceil((b - a) / span - 1e-9))
        out += [a + (b - a) * k / n for k in range(1, n)]
        if b != s1:
            out.append(b)
    return out


def line_supports(
    points: Sequence[tuple[str, str, float, float]],
    lines: Sequence[tuple[str, str, F64]],
    *,
    span: Mapping[str, float],
    max_span: Mapping[str, float],
    bend: float,
    snap: float,
    step: float = 2.0,
) -> tuple[list[SupportCand], list[PowerLine]]:
    """Supports and line order for the mapped power lines (module notes).

    ``points``: (feature ID, kind, x, y) of the mapped support nodes (``tower``,
    ``pole``, ``portal``); ``lines``: (feature ID, ``line``|``minor_line``, points);
    ``span`` and ``max_span`` by line kind. Mapped poles are not returned as candidates
    (the kit's mapped rule places them as ``kit/mapped/<node>``); towers are
    ``kit/power/<node>``, filled supports ``kit/power/<line>/<n>``."""
    sup = sorted(points)
    sxy = np.array([(p[2], p[3]) for p in sup], dtype=np.float64).reshape(-1, 2)
    cands: dict[str, SupportCand] = {}
    out_lines: list[PowerLine] = []
    for lid, kind, raw in sorted(lines, key=lambda q: q[0]):
        pts = np.asarray(raw, dtype=np.float64)[:, :2]
        if pts.shape[0] < 2:
            continue
        cum = _cum(pts)
        if cum[-1] < 1.0:
            continue
        # Mapped supports on the line (a node of the way: within SUPPORT_SNAP_M of a vertex).
        on: list[tuple[float, str, str]] = []
        if sxy.shape[0]:
            for i, v in enumerate(pts):
                d = np.hypot(sxy[:, 0] - v[0], sxy[:, 1] - v[1])
                j = int(np.argmin(d))
                if d[j] <= SUPPORT_SNAP_M:
                    on.append((float(cum[i]), sup[j][0], sup[j][1]))
        kinds = Counter(k for _, _, k in on if k in ("tower", "pole"))
        own = (
            ("pylon" if kinds.most_common(1)[0][0] == "tower" else "pole")
            if kinds
            else ("pylon" if kind == "line" else "pole")
        )
        # The stretch inside the core.
        inside = np.array([in_core_box(float(x), float(y)) for x, y in pts])
        if not inside.any():
            continue
        s_in = float(cum[int(np.argmax(inside))])
        s_out = float(cum[len(inside) - 1 - int(np.argmax(inside[::-1]))])
        stops = sorted({(s, fid, k) for s, fid, k in on if s_in - 1e-6 <= s <= s_out + 1e-6})
        marks = [s_in] + [s for s, _, _ in stops] + [s_out]
        filled: list[float] = []
        for a, b in itertools.pairwise(marks):
            if b - a > max_span.get(kind, 350.0):
                filled += _fill(pts, cum, a, b, span.get(kind, 100.0), bend)
        seq: list[tuple[float, str, str]] = []
        for s, fid, k in stops:
            if k == "tower":
                seq.append((s, f"kit/power/{fid}", "pylon"))
            elif k == "pole":
                seq.append((s, f"kit/mapped/{fid}", "pole"))
            # a portal ends the line at a gantry: no model of its own
        for n, s in enumerate(sorted(filled)):
            seq.append((s, f"kit/power/{lid}/{n}", own))
        seq.sort()
        for s, cid, role in seq:
            if cid.startswith("kit/mapped/") or cid in cands:
                continue
            opts: list[tuple[float, float, float, float]] = []
            offsets = [0.0]
            nth = 1
            while nth * step <= snap:
                offsets += [nth * step, -nth * step]
                nth += 1
            for off in offsets:
                x, y, _, _ = _at(pts, cum, s + off)
                if not s_in <= s + off <= s_out:
                    continue
                tx, ty = _tangent(pts, cum, s + off)
                opts.append((round(x, 3), round(y, 3), tx, ty))
            cands[cid] = SupportCand(cid, role, tuple(opts), lid)
        out_lines.append(PowerLine(lid, kind, tuple(cid for _, cid, _ in seq)))
    return [cands[k] for k in sorted(cands)], out_lines


# --------------------------------------------------------------------------------------
# Wires
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Attach:
    """Where a support's wires attach, in model space: the middle of each ribbon's end
    (x, y, z) and the ribbon's width. ``upright``: the ribbon stands on edge (as the
    stock wire models draw theirs), else it lies flat across the line. The ribbon
    carries the look's texture from ``u0`` (its top, or left edge) to ``u1``."""

    points: tuple[tuple[float, float, float], ...]
    width: float
    look: str
    u0: float = 0.0
    u1: float = 1.0
    upright: bool = True


def parse_attach(
    text: str,
    width: float,
    look: str,
    *,
    u0: float = 0.0,
    u1: float = 1.0,
    upright: bool = True,
) -> Attach:
    """``x:y:z,x:y:z,...`` (model space metres) as an ``Attach``."""
    pts = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        x, y, z = (float(v) for v in part.split(":"))
        pts.append((x, y, z))
    if not pts:
        raise ValueError(f"no attach points in {text!r}")
    return Attach(tuple(pts), width, look, u0, u1, upright)


@dataclass(frozen=True)
class WireStyle:
    attach: Mapping[str, Attach]
    """Support role (``pole``, ``pylon``) -> its attach points."""
    max_span: float = 75.0
    """Street poles: the longest span."""
    line_span: float = 450.0
    """Mapped lines: the longest span between two placed supports."""
    turn: float = 30.0
    sag: float = 0.015
    line_sag: float = 0.03
    clear: float = 5.5
    tree_reach: float = 2.5
    tree_top: float = 15.0
    trees: int = 2
    min_segments: int = 3
    max_segments: int = 8


@dataclass(frozen=True)
class Support:
    id: str
    role: str
    x: float
    y: float
    z: float
    """The model's origin height (as the placement file has it)."""
    heading: float


@dataclass(frozen=True)
class Span:
    id: str
    a: str
    b: str
    kind: str
    """``street`` or ``line``."""
    length: float


@dataclass(frozen=True, eq=False)
class WirePlan:
    spans: tuple[Span, ...]
    supports: Mapping[str, Support]
    skipped: Mapping[str, int]
    """Spans not strung, by reason."""
    carried: frozenset[str] = field(default_factory=frozenset)
    """IDs of the supports that carry a wire (never thinned later)."""

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for s in self.spans:
            out[s.kind] = out.get(s.kind, 0) + 1
        return dict(sorted(out.items()))


def _axis(heading: float) -> tuple[float, float]:
    r = math.radians(heading)
    return math.cos(r), math.sin(r)


def _street_pairs(poles: Sequence[Support], max_span: float, turn: float) -> list[tuple[str, str]]:
    """Mutual nearest neighbours ahead and behind along each pole's model x axis (the
    wire direction of a pole whose crossarm runs along its y)."""
    if len(poles) < 2:
        return []
    xy = np.array([(p.x, p.y) for p in poles], dtype=np.float64)
    axes = np.array([_axis(p.heading) for p in poles], dtype=np.float64)
    cell = max(max_span, 1.0)
    grid: dict[tuple[int, int], list[int]] = {}
    for i, (x, y) in enumerate(xy):
        grid.setdefault((math.floor(x / cell), math.floor(y / cell)), []).append(i)
    cos_turn = math.cos(math.radians(turn))
    best: dict[tuple[int, int], int] = {}
    for i, (x, y) in enumerate(xy):
        cx, cy = math.floor(x / cell), math.floor(y / cell)
        near = sorted(
            j
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for j in grid.get((cx + dx, cy + dy), ())
            if j != i
        )
        for sign in (1, -1):
            pick = None
            pick_d = max_span
            for j in near:
                d = xy[j] - xy[i]
                dist = float(math.hypot(*d))
                if dist < 1e-3 or dist > pick_d:
                    continue
                u = d / dist
                if float(np.dot(u, axes[i])) * sign < cos_turn:
                    continue
                if abs(float(np.dot(u, axes[j]))) < cos_turn:
                    continue
                if pick is None or dist < pick_d:
                    pick, pick_d = j, dist
            if pick is not None:
                best[(i, sign)] = pick
    pairs: set[tuple[str, str]] = set()
    for (i, _sign), j in sorted(best.items()):
        d = xy[i] - xy[j]
        back = 1 if float(np.dot(d, axes[j])) > 0 else -1
        if best.get((j, back)) == i:
            a, b = sorted((poles[i].id, poles[j].id))
            pairs.add((a, b))
    return sorted(pairs)


def _ends(sa: Support, sb: Support, attach: Mapping[str, Attach]) -> list[tuple[F64, F64, Attach]]:
    """Ribbon ends paired by side: (end at a, end at b, the attach whose look the
    ribbon takes) per ribbon."""
    d = np.array([sb.x - sa.x, sb.y - sa.y])
    n = float(math.hypot(*d)) or 1.0
    left = np.array([-d[1], d[0]]) / n

    def world(s: Support, at: Attach) -> list[F64]:
        c, si = _axis(s.heading)
        out = []
        for x, y, z in at.points:
            out.append(np.array([s.x + x * c - y * si, s.y + x * si + y * c, s.z + z]))
        return sorted(
            out, key=lambda p: (round(float(np.dot(p[:2], left)), 3), round(float(p[2]), 3))
        )

    aa, ab = attach[sa.role], attach[sb.role]
    pa, pb = world(sa, aa), world(sb, ab)
    if len(pa) != len(pb):
        # Different supports on one line: the fewer ribbons, from each side's middle.
        k = min(len(pa), len(pb))
        pa = pa[(len(pa) - k) // 2 :][:k]
        pb = pb[(len(pb) - k) // 2 :][:k]
    look = aa if aa.width >= ab.width else ab
    return [(p, q, look) for p, q in zip(pa, pb, strict=True)]


def _wire_z(za: float, zb: float, t: F64, sag: float) -> F64:
    out: F64 = za + (zb - za) * t - 4.0 * sag * t * (1.0 - t)
    return out


def _seg_dist(px: F64, py: F64, ax: float, ay: float, bx: float, by: float) -> tuple[F64, F64]:
    """Distance of points to segment ab and the parameter of the nearest point."""
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / ll, 0.0, 1.0) if ll > 0 else np.zeros_like(px)
    return np.hypot(px - (ax + t * dx), py - (ay + t * dy)), t


def _crossing(
    ax: float, ay: float, bx: float, by: float, cx: float, cy: float, dx: float, dy: float
) -> tuple[float, float] | None:
    """Parameters (t on ab, u on cd) where the segments cross, else None."""
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((cx - ax) * sy - (cy - ay) * sx) / den
    u = ((cx - ax) * ry - (cy - ay) * rx) / den
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return t, u
    return None


class _Points:
    """Grid lookup of 2D points."""

    CELL = 10.0

    def __init__(self, xy: F64) -> None:
        self.xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
        self.cells: dict[tuple[int, int], list[int]] = {}
        for i, (x, y) in enumerate(self.xy):
            key = (math.floor(x / self.CELL), math.floor(y / self.CELL))
            self.cells.setdefault(key, []).append(i)

    def near_segment(self, ax: float, ay: float, bx: float, by: float, reach: float) -> F64:
        x0, x1 = sorted((ax, bx))
        y0, y1 = sorted((ay, by))
        c0, c1 = math.floor((x0 - reach) / self.CELL), math.floor((x1 + reach) / self.CELL)
        r0, r1 = math.floor((y0 - reach) / self.CELL), math.floor((y1 + reach) / self.CELL)
        idx: list[int] = []
        for c in range(c0, c1 + 1):
            for r in range(r0, r1 + 1):
                idx += self.cells.get((c, r), ())
        if not idx:
            return np.zeros((0, 2))
        return self.xy[sorted(set(idx))]


class RingIndex:
    """Grid lookup of areas (each one or more rings, even-odd): which of many points lie
    inside any area."""

    CELL = 50.0

    def __init__(self, areas: Sequence[Sequence[F64]]) -> None:
        self.areas = [
            [np.asarray(r, dtype=np.float64)[:, :2] for r in rings if len(r) >= 3]
            for rings in areas
        ]
        self.cells: dict[tuple[int, int], list[int]] = {}
        self.boxes: dict[int, tuple[float, float, float, float, float]] = {}
        self.edges = [sum(len(r) for r in rings) for rings in self.areas]
        for i, rings in enumerate(self.areas):
            if not rings:
                continue
            pts = np.concatenate(rings)
            (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
            if np.isfinite(pts).all():
                scale = float(np.abs(pts).max())
                self.boxes[i] = (float(x0), float(y0), float(x1), float(y1), scale)
            for c in range(math.floor(x0 / self.CELL), math.floor(x1 / self.CELL) + 1):
                for k in range(math.floor(y0 / self.CELL), math.floor(y1 / self.CELL) + 1):
                    self.cells.setdefault((c, k), []).append(i)

    def inside(self, x: F64, y: F64) -> NDArray[np.bool_]:
        from saearth.generate._propfeatures import points_inside, points_inside_sorted

        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        out = np.zeros(x.shape, dtype=bool)
        if x.size == 0:
            return out
        cx = np.floor(x / self.CELL).astype(np.int64).reshape(-1)
        cy = np.floor(y / self.CELL).astype(np.int64).reshape(-1)
        found: set[int] = set()
        for c, k in sorted(set(zip(cx.tolist(), cy.tolist(), strict=True))):
            found.update(self.cells.get((c, k), ()))
        plain = x.ndim != 1 or not (np.isfinite(x).all() and np.isfinite(y).all())
        for i in sorted(found):
            box = self.boxes.get(i)
            if box is None or plain:
                out |= points_inside(self.areas[i], x, y)
                continue
            # Only points that can be inside: no edge counts a point outside the rings'
            # rows [y0, y1), and a point clear of their columns crosses an even number
            # of edges (a closed ring crosses any row an even number of times), the
            # margin far above the rounding of a crossing.
            x0, y0, x1, y1, scale = box
            margin = 1e-6 * (1.0 + max(scale, float(np.abs(x).max())))
            sel = np.flatnonzero((y >= y0) & (y < y1) & (x >= x0 - margin) & (x <= x1 + margin))
            if sel.size:
                test = points_inside_sorted if self.edges[i] >= 32 else points_inside
                out[sel] |= test(self.areas[i], x[sel], y[sel])
        return out


def plan_wires(
    supports: Sequence[Support],
    lines: Sequence[tuple[str, str, tuple[str, ...]]],
    style: WireStyle,
    *,
    ground: GroundFn,
    blocked: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
    woods: Callable[[F64, F64], NDArray[np.bool_]] | None = None,
    bridges: Sequence[tuple[F64, float, float]] = (),
    trees: F64 | None = None,
    deleted: frozenset[str] = frozenset(),
) -> WirePlan:
    """The spans to string (module notes). ``supports``: every placed pole and pylon;
    ``lines``: (line ID, kind, support IDs in order) of the mapped lines; ``ground``:
    terrain height; ``blocked``: True where a point is inside a building; ``woods``:
    True where a point is inside a mapped wood; ``bridges``: (centre line, deck height
    at its start, at its end) of the bridge decks; ``trees``: (n, 2) tree trunks."""
    by_id = {s.id: s for s in sorted(supports, key=lambda q: q.id)}
    cand: list[tuple[str, str, str]] = []
    on_line: set[str] = set()
    for _lid, _kind, ids in sorted(lines):
        placed = [i for i in ids if i in by_id]
        on_line.update(placed)
        for a, b in itertools.pairwise(placed):
            sa, sb = by_id[a], by_id[b]
            if math.hypot(sb.x - sa.x, sb.y - sa.y) > style.line_span:
                continue
            cand.append((a, b, "line"))
    poles = [s for s in by_id.values() if s.role == "pole" and s.id not in on_line]
    for a, b in _street_pairs(poles, style.max_span, style.turn):
        cand.append((a, b, "street"))
    tree_index = _Points(trees) if trees is not None and len(trees) else None
    seen: set[str] = set()
    spans: list[Span] = []
    skipped: dict[str, int] = {}
    for a, b, kind in cand:
        sid = f"kit/wires/{a}~{b}"
        if sid in seen:
            continue
        seen.add(sid)
        if sid in deleted:
            skipped["deleted by hand"] = skipped.get("deleted by hand", 0) + 1
            continue
        sa, sb = by_id[a], by_id[b]
        why = _span_problem(sa, sb, kind, style, ground, blocked, woods, bridges, tree_index)
        if why is not None:
            skipped[why] = skipped.get(why, 0) + 1
            continue
        spans.append(Span(sid, a, b, kind, round(math.hypot(sb.x - sa.x, sb.y - sa.y), 3)))
    spans.sort(key=lambda s: s.id)
    carried = frozenset(i for s in spans for i in (s.a, s.b))
    return WirePlan(tuple(spans), by_id, dict(sorted(skipped.items())), carried=carried)


def _span_problem(
    sa: Support,
    sb: Support,
    kind: str,
    style: WireStyle,
    ground: GroundFn,
    blocked: Callable[[F64, F64], NDArray[np.bool_]] | None,
    woods: Callable[[F64, F64], NDArray[np.bool_]] | None,
    bridges: Sequence[tuple[F64, float, float]],
    tree_index: _Points | None,
) -> str | None:
    sag_ratio = style.line_sag if kind == "line" else style.sag
    length = math.hypot(sb.x - sa.x, sb.y - sa.y)
    if length < 2.0:
        return "supports too close"
    sag = sag_ratio * length
    # The lowest edge of the lowest ribbon stands for all of them.
    ends = _ends(sa, sb, style.attach)
    drop = max(at.width / 2 if at.upright else 0.0 for _, _, at in ends)
    za = min(float(p[2]) for p, _, _ in ends) - drop
    zb = min(float(q[2]) for _, q, _ in ends) - drop
    n = max(8, math.ceil(length / 2.0))
    t = np.linspace(0.0, 1.0, n + 1)
    x = sa.x + (sb.x - sa.x) * t
    y = sa.y + (sb.y - sa.y) * t
    wz = _wire_z(za, zb, t, sag)
    gz = np.asarray(ground(x, y), dtype=np.float64)
    # The ends stand on their own supports: test the open span only.
    inner = (t * length > 1.5) & ((1.0 - t) * length > 1.5)
    if bool((wz - gz < style.clear)[inner].any()):
        return "too low over the ground"
    if blocked is not None and bool(np.asarray(blocked(x[inner], y[inner])).any()):
        return "crosses a building"
    for line, z0, z1 in bridges:
        pts = np.asarray(line, dtype=np.float64)[:, :2]
        if pts.shape[0] < 2:
            continue
        cum = _cum(pts)
        total = float(cum[-1]) or 1.0
        for k in range(len(pts) - 1):
            hit = _crossing(sa.x, sa.y, sb.x, sb.y, *pts[k], *pts[k + 1])
            if hit is None:
                continue
            tt, uu = hit
            along = (float(cum[k]) + uu * (float(cum[k + 1]) - float(cum[k]))) / total
            deck = z0 + (z1 - z0) * along
            if float(_wire_z(za, zb, np.array([tt]), sag)[0]) - deck < style.clear:
                return "too low over a bridge deck"
    if woods is not None:
        low = inner & (wz - gz < style.tree_top)
        if low.any() and bool(np.asarray(woods(x[low], y[low])).any()):
            return "through a tree mass"
    if tree_index is not None and style.trees > 0:
        near = tree_index.near_segment(sa.x, sa.y, sb.x, sb.y, style.tree_reach)
        if near.shape[0]:
            dist, along_t = _seg_dist(near[:, 0], near[:, 1], sa.x, sa.y, sb.x, sb.y)
            close = dist < style.tree_reach
            if close.any():
                tz = _wire_z(za, zb, along_t[close], sag)
                g = np.asarray(ground(near[close, 0], near[close, 1]), dtype=np.float64)
                if int((tz - g < style.tree_top).sum()) >= style.trees:
                    return "through a tree mass"
    return None


def wire_structures(
    plan: WirePlan, style: WireStyle, kinds: frozenset[str] = frozenset({"street", "line"})
) -> tuple[Structures, dict[str, int]]:
    """The spans of these kinds as render-only triangles per 250 m tile (no collision:
    the stock wire models have none), and counts: triangles by span kind and tiles."""
    roles = sorted({at.look for at in style.attach.values()})
    index = {r: i for i, r in enumerate(roles)}
    render: dict[int, tuple[list[F64], list[F64], list[int]]] = {}
    tris_by: dict[str, int] = {}
    for span in plan.spans:
        if span.kind not in kinds:
            continue
        sa, sb = plan.supports[span.a], plan.supports[span.b]
        sag = (style.line_sag if span.kind == "line" else style.sag) * span.length
        nseg = min(style.max_segments, max(style.min_segments, math.ceil(span.length / SEGMENT_M)))
        t = np.linspace(0.0, 1.0, nseg + 1)
        for pa, pb, at in _ends(sa, sb, style.attach):
            d = pb[:2] - pa[:2]
            n = float(math.hypot(*d)) or 1.0
            if at.upright:
                half = np.array([0.0, 0.0, at.width / 2])
            else:
                half = np.array([-d[1] / n, d[0] / n, 0.0]) * (at.width / 2)
            centre = np.stack(
                [
                    pa[0] + d[0] * t,
                    pa[1] + d[1] * t,
                    _wire_z(float(pa[2]), float(pb[2]), t, sag),
                ],
                axis=1,
            )
            along = t * n
            look = index[at.look]
            for k in range(nseg):
                mid_x = float((centre[k, 0] + centre[k + 1, 0]) / 2)
                mid_y = float((centre[k, 1] + centre[k + 1, 1]) / 2)
                tile = tile_index_or_none(mid_x, mid_y)
                if tile is None:
                    continue
                c = np.array(
                    [
                        centre[k] + half,
                        centre[k] - half,
                        centre[k + 1] - half,
                        centre[k + 1] + half,
                    ]
                )
                # u across the ribbon (u0 at its top or left edge), v along the span.
                uv = np.array(
                    [
                        [at.u0, along[k]],
                        [at.u1, along[k]],
                        [at.u1, along[k + 1]],
                        [at.u0, along[k + 1]],
                    ]
                )
                tri = np.array([c[[0, 1, 2]], c[[0, 2, 3]]])
                tuv = np.array([uv[[0, 1, 2]], uv[[0, 2, 3]]])
                pos, uvs, lk = render.setdefault(tile, ([], [], []))
                # Both faces: the ribbon is seen from either side.
                pos.append(tri.reshape(-1, 3))
                uvs.append(tuv.reshape(-1, 2))
                pos.append(tri[:, [0, 2, 1]].reshape(-1, 3))
                uvs.append(tuv[:, [0, 2, 1]].reshape(-1, 2))
                lk.extend([look] * 4)
                tris_by[span.kind] = tris_by.get(span.kind, 0) + 4
    tiles: dict[int, StructureTile] = {}
    for key in sorted(render):
        pos_l, uv_l, lk = render[key]
        tile_pos = np.concatenate(pos_l)
        m = tile_pos.shape[0] // 3
        tiles[key] = StructureTile(
            key,
            tile_pos,
            np.arange(m * 3, dtype=np.int64).reshape(-1, 3),
            np.concatenate(uv_l),
            np.array(lk, dtype=np.uint8),
        )
    counts = {f"triangles {k}": v for k, v in sorted(tris_by.items())}
    counts["tiles"] = len(tiles)
    return Structures(tiles, {}, tuple(roles), {r: r for r in roles}), counts
