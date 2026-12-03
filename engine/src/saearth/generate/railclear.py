"""Rails, parapets and barriers kept out of the carriageway (PT-1, reports 176 and 182).

Everything the tool draws along a road edge or a bridge (guardrails, bridge parapets,
their end faces and their collision) stands beside the driven surface, never in it:
not in the road it belongs to, not in a road that joins or crosses it, not on a
junction's surface. One rule, used twice:

- ``saearth.generate.bridges`` asks ``blocked`` for every short piece of a parapet or
  guardrail before drawing it and leaves out the pieces it names, so a rail is cut
  back where it would run into a road, with ``CLEAR_M`` to spare;
- ``audit`` measures a built map's structure meshes (drawn and collision) against its
  road surface and lists every piece that breaks the rule (``tools/spikes/railaudit.py``
  runs it on a map's stored build state).

The driven surface is the drawn carriageway, junction fills and bridge decks
(``driven_sampler``): verges, retaining faces and deck sides are not driven on. A
surface is at a piece's level when it lies between the piece's top and ``LEVEL_M``
under its bottom (a parapet's bottom is the foot of its fascia); a road passing under
a deck is not.

A point of a piece breaks the rule when

- ``in``: it stands in a driven surface at its level, at least ``INSET_M`` inside the
  surface's edge (a parapet's inner face stands exactly on the deck's edge, which is
  allowed);
- ``between``: straight out from its road, driven surface lies within ``CLEAR_M`` of
  it (squeezed between two carriageways, as in a gore, or a side road joining a deck);
- ``across``: out from its road at 45 degrees, driven surface lies within ``CLEAR_M``
  of it (the piece wraps round a junction corner into a side road);
- ``ahead``: at an end of the piece, driven surface lies within ``CLEAR_M`` on beyond
  it, just off its own road's edge line (the rail running on into a junction mouth or
  a widened road). Only at ends: where a road's own edge turns, the piece follows it.

``audit`` also lists ``over``: a point less than ``ENVELOPE_M`` (a car's height) above
a driven surface lower than the piece's level, where two decks or a deck and a road
overlap in plan at different heights. The deck itself stands over that road there, so
leaving the parapet out would not clear it and would open the deck's edge: the
generator keeps those parapets, and the audit counts them apart.

Own choices: ``CLEAR_M`` is 1.0 m, a car door's width; the own road of a piece is the
side its face looks onto. Deterministic: no randomness, inputs walked in the order
given.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.generate.roadride import SurfaceSampler, surface_sampler

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

CLEAR_M = 1.0
"""Own choice: a rail or parapet keeps this far from any driven surface other than the
edge it runs along (along it and away from its road)."""
INSET_M = 0.1
"""A point stands in the driven surface when the surface covers it this far round."""
SIDE_RADII = (0.3, 0.6, 1.0)
"""How far round a piece its own road is looked for (``audit``)."""
NUDGE_M = 0.15
"""Probes along a piece are moved this far off its road, so that a parapet standing on
the deck's edge does not find its own deck along the edge line."""
LEVEL_M = 0.5
"""A driven surface is at a piece's level when it lies no lower than this under the
piece's bottom (and no higher than its top)."""
ENVELOPE_M = 2.5
"""``over``: a piece point at most this far above a driven surface lower than its level
(a car on it could hit the point)."""
ABOVE_M = 0.05
"""Surfaces up to this far above a piece's top count at its level."""
DROP_M = 1.0
"""``gap_drop``: ground this far under the road is a drop a piece guards."""
GAP_STEP_M = 0.2
GAP_BACK_M = 0.6
"""``gap_drop`` looks for the drop from this far behind a piece's point (its own road's
edge lies within it) out to the clearance, every ``GAP_STEP_M``."""
RISE_M = 0.1
"""``audit``: a face stands in a surface when it reaches at least this far above it."""
STEP_M = 0.5
"""Sample spacing along the edges of a structure's triangles (``audit``)."""
CAUSES = ("in", "between", "across", "ahead", "over")
"""In order of how bad they are."""
RAIL_ROLES = ("guardrail", "barrier", "steel", "concrete")
"""Structure look roles of bridge and roadside pieces (``bridges.ROLES``)."""


def driven_sampler(meshes: Any, *, decks: bool = True, ground: bool = True) -> SurfaceSampler:
    """The drawn carriageways, junction fills and (with ``decks``) bridge decks of a
    ``RoadMeshes``; verges, retaining faces and deck sides left out."""
    from saearth.generate.roadlook import SKIRT_LOOK, VERGE_LOOK

    names = meshes.look_names
    skip = {i for i, n in enumerate(names) if n in (SKIRT_LOOK, VERGE_LOOK)}
    parts: list[Any] = []
    if ground:
        parts += [meshes.tiles[k] for k in sorted(meshes.tiles)]
    if decks:
        parts += [meshes.decks[k] for k in sorted(meshes.decks)]
    blocks: list[F64] = []
    for part in parts:
        tri = part.positions[part.triangles]
        looks = part.face_looks()
        keep = np.array([int(k) not in skip for k in looks], dtype=bool)
        if keep.any():
            blocks.append(tri[keep])
    return surface_sampler(blocks)


def covered(sampler: SurfaceSampler, x: F64, y: F64, top: F64, floor: F64) -> B:
    """Whether a driven surface lies under each point with its height between ``floor``
    and ``top`` (plus ``ABOVE_M``): the highest surface under ``top`` is tested."""
    x = np.asarray(x, dtype=np.float64).ravel()
    y = np.asarray(y, dtype=np.float64).ravel()
    top = np.broadcast_to(np.asarray(top, dtype=np.float64).ravel(), x.shape)
    floor = np.broadcast_to(np.asarray(floor, dtype=np.float64).ravel(), x.shape)
    z = sampler.top(x, y, below=top + ABOVE_M)
    out: B = np.isfinite(z) & (z >= floor)
    return out


def inside(
    sampler: SurfaceSampler, x: F64, y: F64, top: F64, floor: F64, inset: float = INSET_M
) -> B:
    """``covered`` at the point and at ``inset`` from it in four directions: a point on the
    surface's edge line is not inside."""
    x = np.asarray(x, dtype=np.float64).ravel()
    y = np.asarray(y, dtype=np.float64).ravel()
    top = np.broadcast_to(np.asarray(top, dtype=np.float64).ravel(), x.shape)
    floor = np.broadcast_to(np.asarray(floor, dtype=np.float64).ravel(), x.shape)
    out = covered(sampler, x, y, top, floor)
    for dx, dy in ((inset, 0.0), (-inset, 0.0), (0.0, inset), (0.0, -inset)):
        if not out.any():
            break
        out &= covered(sampler, x + dx, y + dy, top, floor)
    return out


def across(
    sampler: SurfaceSampler,
    xy: F64,
    top: F64,
    floor: F64,
    inward: F64,
    *,
    clear_m: float = CLEAR_M,
) -> tuple[B, B]:
    """(straight out, at 45 degrees) for points ``xy`` (n, 2) of pieces reaching from
    ``floor`` to ``top`` whose own road lies towards ``inward`` (n, 2 unit vectors):
    driven surface ``inside`` within ``clear_m`` away from the road, straight out or
    out at 45 degrees either way (a road just beyond the piece, or one it would wrap
    round into at a junction corner)."""
    xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
    top = np.broadcast_to(np.asarray(top, dtype=np.float64).ravel(), (xy.shape[0],))
    floor = np.broadcast_to(np.asarray(floor, dtype=np.float64).ravel(), (xy.shape[0],))
    out = -np.asarray(inward, dtype=np.float64).reshape(-1, 2)
    t = np.column_stack([-out[:, 1], out[:, 0]])
    r2 = math.sqrt(0.5)
    straight = np.zeros(xy.shape[0], dtype=bool)
    slant = np.zeros(xy.shape[0], dtype=bool)
    if xy.shape[0] == 0:
        return straight, slant
    for k in (0.5, 1.0):
        q = xy + out * (clear_m * k)
        straight |= inside(sampler, q[:, 0], q[:, 1], top, floor)
        for d in ((t + out) * r2, (out - t) * r2):
            q = xy + d * (clear_m * k)
            slant |= inside(sampler, q[:, 0], q[:, 1], top, floor)
    return straight, slant


def ahead(
    sampler: SurfaceSampler,
    xy: F64,
    top: F64,
    floor: F64,
    forward: F64,
    outward: F64,
    *,
    clear_m: float = CLEAR_M,
    nudge_m: float = NUDGE_M,
) -> B:
    """For the end points of pieces (``forward``: on beyond the end, ``outward``: away
    from the road; (n, 2) unit vectors): driven surface ``inside`` within ``clear_m``
    beyond the end, ``nudge_m`` off the road (the piece would run on into it)."""
    xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
    top = np.broadcast_to(np.asarray(top, dtype=np.float64).ravel(), (xy.shape[0],))
    floor = np.broadcast_to(np.asarray(floor, dtype=np.float64).ravel(), (xy.shape[0],))
    fwd = np.asarray(forward, dtype=np.float64).reshape(-1, 2)
    out = np.asarray(outward, dtype=np.float64).reshape(-1, 2)
    hit = np.zeros(xy.shape[0], dtype=bool)
    for k in (0.5, 1.0):
        q = xy + fwd * (clear_m * k) + out * nudge_m
        hit |= inside(sampler, q[:, 0], q[:, 1], top, floor)
    return hit


GroundFn = Callable[[F64, F64], F64]


def gap_drop(
    sampler: SurfaceSampler,
    ground: GroundFn,
    xy: F64,
    base: F64,
    outward: F64,
    *,
    clear_m: float = CLEAR_M,
) -> B:
    """Whether a drop lies between each point's road and the next driven surface out
    from it: on the line from ``GAP_BACK_M`` behind the point to ``clear_m`` beyond it
    (``outward``), at least two neighbouring samples ``GAP_STEP_M`` apart that are on
    no driven surface near ``base`` and whose ground lies ``DROP_M`` or more under
    ``base`` (a slot between two decks, a step down to a lower road). A piece there
    guards the drop: it is kept within ``clear_m`` of the other carriageway, as long
    as it does not stand in it."""
    xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
    base = np.broadcast_to(np.asarray(base, dtype=np.float64).ravel(), (xy.shape[0],))
    out = np.asarray(outward, dtype=np.float64).reshape(-1, 2)
    found = np.zeros(xy.shape[0], dtype=bool)
    prev = np.zeros(xy.shape[0], dtype=bool)
    for r in np.arange(-GAP_BACK_M, clear_m + 1e-9, GAP_STEP_M):
        q = xy + out * float(r)
        road = covered(sampler, q[:, 0], q[:, 1], base + 1.0, base - 1.0)
        low = ~road & (np.asarray(ground(q[:, 0], q[:, 1])) <= base - DROP_M)
        found |= low & prev
        prev = low
    return found


def blocked(
    sampler: SurfaceSampler,
    xy: F64,
    top: F64,
    bottom: F64,
    inward: F64,
    *,
    clear_m: float = CLEAR_M,
    ground: GroundFn | None = None,
    base: F64 | None = None,
) -> B:
    """Points of a piece reaching from ``bottom`` to ``top``, whose own road lies
    towards ``inward``, that break the rule along its length: in a driven surface at
    the piece's level (between ``bottom`` less ``LEVEL_M`` and ``top``), or with one
    within ``clear_m`` away from the road (``across``) unless a drop lies between
    (``gap_drop``, with ``ground`` and the road's height ``base``). Its ends are tested
    apart (``ahead``)."""
    xy = np.asarray(xy, dtype=np.float64).reshape(-1, 2)
    top = np.broadcast_to(np.asarray(top, dtype=np.float64).ravel(), (xy.shape[0],))
    floor = np.broadcast_to(np.asarray(bottom, dtype=np.float64).ravel(), (xy.shape[0],)) - LEVEL_M
    if xy.shape[0] == 0:
        return np.zeros(0, dtype=bool)
    hit = inside(sampler, xy[:, 0], xy[:, 1], top, floor)
    straight, slant = across(sampler, xy, top, floor, inward, clear_m=clear_m)
    near = straight | slant
    if ground is not None and base is not None and near.any():
        k = np.flatnonzero(near)
        guard = gap_drop(
            sampler,
            ground,
            xy[k],
            np.broadcast_to(np.asarray(base, dtype=np.float64).ravel(), (xy.shape[0],))[k],
            -np.asarray(inward, dtype=np.float64).reshape(-1, 2)[k],
            clear_m=clear_m,
        )
        near[k[guard]] = False
    out: B = hit | near
    return out


# --------------------------------------------------------------------------------------
# The audit of a built map
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RailHit:
    """One triangle of a structure mesh that breaks the rule (its worst sample)."""

    mesh: str
    """``render`` or ``collision``."""
    tile: int
    index: int
    """Triangle index in the tile's mesh."""
    role: str
    """Look role (for collision: the role of the drawn triangle nearest it)."""
    cause: str
    x: float
    y: float
    z: float
    surface: str
    """Where the driven surface it meets is: ``deck`` or ``ground``."""
    kind: str = ""
    """What the triangle is part of: from the structures' own record
    (``bridges.PARTS``: ``parapet``, ``guardrail``, ``railing``, ``rail_deck``,
    ``pier``, ``abutment``, ``walkway``, ``portal``) where it has one, else guessed
    from the look: ``guardrail``; ``parapet`` (a parapet's face, or a concrete face
    within ``PART_OF_M`` of one: its end, fascia or underside); ``structure`` (another
    concrete part)."""


PART_OF_M = 1.0
"""A concrete face this near a parapet face (in plan, overlapping in height) is part of
that parapet."""


def _near_parapet(tile: Any, look_names: Sequence[str], pts: F64) -> B:
    """Whether each point (n, 3) lies within ``PART_OF_M`` in plan of a parapet face
    (``barrier`` or ``steel``) of the tile whose height range reaches the point's."""
    out = np.zeros(pts.shape[0], dtype=bool)
    if tile is None or pts.shape[0] == 0:
        return out
    par = [i for i, n in enumerate(look_names) if n in ("barrier", "steel")]
    sel = np.isin(tile.face_looks, par)
    if not sel.any():
        return out
    tri = tile.positions[tile.triangles[sel]]
    lo = tri[:, :, 2].min(axis=1) - PART_OF_M
    hi = tri[:, :, 2].max(axis=1) + PART_OF_M
    for k, p in enumerate(pts):
        near = (lo <= p[2]) & (hi >= p[2])
        near &= np.abs(tri[:, :, 0].mean(axis=1) - p[0]) < 60.0
        near &= np.abs(tri[:, :, 1].mean(axis=1) - p[1]) < 60.0
        if not near.any():
            continue
        t = tri[near][:, :, :2]
        best = np.inf
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = t[:, i], t[:, j]
            ab = b - a
            f = np.clip(
                ((p[:2] - a) * ab).sum(axis=1) / np.maximum((ab * ab).sum(axis=1), 1e-12), 0, 1
            )
            d = np.hypot(*(a + ab * f[:, None] - p[:2]).T)
            best = min(best, float(d.min()))
        out[k] = best <= PART_OF_M
    return out


RAIL_KINDS = ("parapet", "railing", "guardrail")
"""Kinds the rule is about: what stands along a road edge or a bridge's edge."""
KIND_ORDER = (
    "parapet",
    "railing",
    "guardrail",
    "rail_deck",
    "abutment",
    "pier",
    "walkway",
    "portal",
    "structure",
)


def _kind(role: str, near_parapet: bool) -> str:
    if role == "guardrail":
        return "guardrail"
    if role in ("barrier", "steel") or (role == "concrete" and near_parapet):
        return "parapet"
    return "structure" if role == "concrete" else role


def _kinds(
    structures: Any, key: int, index: Sequence[int], roles: Sequence[str], pts: F64
) -> list[str]:
    """Kind of each triangle ``index`` of tile ``key`` (render indices; ``roles`` its
    look roles, ``pts`` its hit points): the structures' own record where it covers
    the triangle, else the guess from the look."""
    parts = getattr(structures, "face_parts", None) or {}
    rec = parts.get(key)
    names = tuple(structures.look_names)
    near = _near_parapet(structures.tiles.get(key), names, pts)
    out: list[str] = []
    for k, (i, role) in enumerate(zip(index, roles, strict=True)):
        if rec is not None and 0 <= i < rec.shape[0] and int(rec[i]) > 0:
            from saearth.generate.bridges import PARTS

            out.append(PARTS[int(rec[i])])
        else:
            out.append(_kind(role, bool(near[k])))
    return out


def _samples(tri: F64, step: float) -> tuple[F64, NDArray[np.int64]]:
    """Points on the edges of triangles (every ``step``), their vertices and centroids,
    with the triangle of each."""
    pts: list[F64] = [tri.reshape(-1, 3), tri.mean(axis=1)]
    owner: list[NDArray[np.int64]] = [
        np.repeat(np.arange(tri.shape[0]), 3),
        np.arange(tri.shape[0]),
    ]
    for i, j in ((0, 1), (1, 2), (2, 0)):
        a, b = tri[:, i], tri[:, j]
        length = np.linalg.norm(b - a, axis=1)
        n = np.maximum(np.ceil(length / step).astype(np.int64) - 1, 0)
        total = int(n.sum())
        if total == 0:
            continue
        own = np.repeat(np.arange(tri.shape[0]), n)
        starts = np.concatenate([[0], np.cumsum(n)[:-1]])
        k = np.arange(total) - np.repeat(starts, n) + 1
        f = (k / (n[own] + 1))[:, None]
        pts.append(a[own] + (b[own] - a[own]) * f)
        owner.append(own)
    return np.concatenate(pts), np.concatenate(owner)


class _Continues:
    """Where the structure pieces are (their sample points, binned): does some piece go
    on from a point in a direction (an end of a piece has none on beyond it)?"""

    def __init__(self, points: F64) -> None:
        self.cell = CONT_R_M
        self.bins: dict[tuple[int, int], list[int]] = {}
        self.points = np.asarray(points, dtype=np.float64).reshape(-1, 3)
        keys = np.floor(self.points[:, :2] / self.cell).astype(np.int64)
        for i, (kx, ky) in enumerate(keys.tolist()):
            self.bins.setdefault((kx, ky), []).append(i)

    def onward(self, q: F64, d: F64, outward: F64) -> B:
        """Whether a sample lies within ``CONT_R_M`` of each point ``q`` (n, 3) and
        within 1.5 m of its height, at least ``CONT_MIN_M`` on in direction ``d`` (n,
        2), or that far out from the road (``outward``) and not behind: a piece that turns
        away from its road round a corner of the road's edge still goes on."""
        q = np.asarray(q, dtype=np.float64).reshape(-1, 3)
        d = np.asarray(d, dtype=np.float64).reshape(-1, 2)
        away = np.asarray(outward, dtype=np.float64).reshape(-1, 2)
        out = np.zeros(q.shape[0], dtype=bool)
        for m, p in enumerate(q):
            kx, ky = math.floor(p[0] / self.cell), math.floor(p[1] / self.cell)
            cand = [
                i
                for dx in (-1, 0, 1)
                for dy in (-1, 0, 1)
                for i in self.bins.get((kx + dx, ky + dy), ())
            ]
            if not cand:
                continue
            o = self.points[cand]
            rel = o[:, :2] - p[:2]
            on = rel @ d[m]
            ok = (
                (np.hypot(rel[:, 0], rel[:, 1]) <= self.cell)
                & ((on >= CONT_MIN_M) | ((rel @ away[m] >= CONT_MIN_M) & (on >= -CONT_MIN_M)))
                & (np.abs(o[:, 2] - p[2]) <= 1.5)
            )
            out[m] = bool(ok.any())
        return out


CONT_R_M = 0.6
"""A piece goes on from a point when a sample of some piece lies within this of it ..."""
CONT_MIN_M = 0.15
"""... at least this far on (samples are ``STEP_M`` apart along every edge)."""


def mesh_samples(
    positions: F64,
    triangles: NDArray[np.int64],
    keep: B | None = None,
    step: float = STEP_M,
) -> F64:
    """The sample points ``audit_mesh`` tests on a mesh's (kept) triangles."""
    tri = positions[triangles]
    if keep is not None:
        tri = tri[keep]
    if tri.shape[0] == 0:
        return np.zeros((0, 3))
    return _samples(tri, step)[0]


def audit_mesh(
    positions: F64,
    triangles: NDArray[np.int64],
    driven: SurfaceSampler,
    decks: SurfaceSampler,
    *,
    clear_m: float = CLEAR_M,
    step: float = STEP_M,
    keep: B | None = None,
    half_map: float | None = None,
    edge_band: float = 5.0,
    continues: _Continues | None = None,
    strips: B | None = None,
    ground: GroundFn | None = None,
) -> list[tuple[int, str, F64, str]]:
    """(triangle, cause, point, surface) for every triangle of a mesh (``keep``: those
    to test) that breaks the rule. Points within ``edge_band`` of the map edge
    (``half_map``) are left out: a road is closed there on purpose.

    Every sample is tested for ``in`` and ``over``. A sample on an upright face that
    looks onto its road (the nearest driven surface lies along the face's normal, not
    along the face, as it would for a parapet's end face) is tested for ``between``
    (``across`` straight out) and ``across`` (at 45 degrees); where no piece goes on
    past it (``continues``: the samples of all pieces), it is an end and is tested for
    ``ahead`` too. ``strips`` marks triangles of pieces with no end faces (guardrails):
    their own road always lies along their normal."""
    tri_all = positions[triangles]
    idx = np.arange(tri_all.shape[0]) if keep is None else np.flatnonzero(keep)
    if idx.size == 0:
        return []
    tri = tri_all[idx]
    strip = np.zeros(idx.size, dtype=bool) if strips is None else np.asarray(strips)[idx]
    pts, owner = _samples(tri, step)
    if half_map is not None:
        ok = np.maximum(np.abs(pts[:, 0]), np.abs(pts[:, 1])) < half_map - edge_band
        pts, owner = pts[ok], owner[ok]
    cause = np.full(pts.shape[0], len(CAUSES), dtype=np.int64)
    x, y, z = pts[:, 0], pts[:, 1], pts[:, 2]
    # At the triangle's level: from LEVEL_M under its bottom to RISE_M under its top (a
    # face whose top is flush with a surface, or under it, does not stand in it).
    t_lo = tri[:, :, 2].min(axis=1)[owner]
    floor = t_lo - LEVEL_M
    ceil = np.maximum(tri[:, :, 2].max(axis=1)[owner] - RISE_M, floor)
    hit_in = inside(driven, x, y, ceil, floor)
    cause[hit_in] = 0
    over = ~hit_in & inside(driven, x, y, floor - ABOVE_M - 1e-3, t_lo - ENVELOPE_M)
    cause[over] = CAUSES.index("over")
    # Upright triangles: their own road is the side their face looks onto.
    e1 = tri[:, 1] - tri[:, 0]
    e2 = tri[:, 2] - tri[:, 0]
    nrm = np.cross(e1, e2)
    hlen = np.hypot(nrm[:, 0], nrm[:, 1])
    upright = hlen > 0.7 * np.maximum(np.linalg.norm(nrm, axis=1), 1e-12)
    n2 = np.zeros((tri.shape[0], 2))
    n2[upright] = nrm[upright, :2] / hlen[upright, None]
    test = upright[owner] & ~hit_in
    if test.any():
        k = np.flatnonzero(test)
        n = n2[owner[k]]
        t = np.column_stack([-n[:, 1], n[:, 0]])
        p = pts[k, :2]
        zz, ff = ceil[k], floor[k]
        big = len(SIDE_RADII)
        r_n = np.full(k.size, big)
        r_t = np.full(k.size, big)
        sign_n = np.zeros(k.size)
        base = np.full(k.size, np.nan)
        for ri, r in reversed(list(enumerate(SIDE_RADII))):
            for sgn in (-1.0, 1.0):
                q = p + n * (r * sgn)
                hit = inside(driven, q[:, 0], q[:, 1], zz, ff)
                r_n = np.where(hit, ri, r_n)
                sign_n = np.where(hit, sgn, sign_n)
                top = driven.top(q[:, 0], q[:, 1], below=zz + ABOVE_M)
                base = np.where(hit, top, base)
                q = p + t * (r * sgn)
                hit = inside(driven, q[:, 0], q[:, 1], zz, ff)
                r_t = np.where(hit, ri, r_t)
        along = (r_n < big) & ((r_n < r_t) | strip[owner[k]])
        if along.any():
            j = k[along]
            inward = n[along] * sign_n[along][:, None]
            straight, slant = across(driven, pts[j, :2], ceil[j], floor[j], inward, clear_m=clear_m)
            if ground is not None:
                near = straight | slant
                if near.any():
                    m_ = np.flatnonzero(near)
                    guard = gap_drop(
                        driven,
                        ground,
                        pts[j[m_], :2],
                        base[along][m_],
                        -inward[m_],
                        clear_m=clear_m,
                    )
                    straight[m_[guard]] = False
                    slant[m_[guard]] = False
            cause[j[straight]] = np.minimum(cause[j[straight]], CAUSES.index("between"))
            cause[j[slant]] = np.minimum(cause[j[slant]], CAUSES.index("across"))
            if continues is not None:
                tt = t[along]
                for sgn in (-1.0, 1.0):
                    end = ~continues.onward(pts[j], tt * sgn, -inward)
                    if not end.any():
                        continue
                    je = j[end]
                    hit = ahead(
                        driven,
                        pts[je, :2],
                        ceil[je],
                        floor[je],
                        tt[end] * sgn,
                        -inward[end],
                        clear_m=clear_m,
                    )
                    cause[je[hit]] = np.minimum(cause[je[hit]], CAUSES.index("ahead"))
    bad = cause < len(CAUSES)
    if not bad.any():
        return []
    # worst sample per triangle (stable: lowest cause, then first sample)
    order = np.lexsort((np.arange(pts.shape[0])[bad], cause[bad], owner[bad]))
    b_idx = np.flatnonzero(bad)[order]
    seen: set[int] = set()
    out: list[tuple[int, str, F64, str]] = []
    on_deck = covered(decks, x[b_idx], y[b_idx], z[b_idx], z[b_idx] - ENVELOPE_M)
    for m, s_ in enumerate(b_idx):
        o = int(owner[s_])
        if o in seen:
            continue
        seen.add(o)
        out.append(
            (
                int(idx[o]),
                CAUSES[int(cause[s_])],
                pts[s_].copy(),
                "deck" if on_deck[m] else "ground",
            )
        )
    return out


def _nearest_render(render: Any, coll_tri: F64) -> list[int]:
    """Index of the drawn triangle whose centroid is nearest each collision triangle's
    (searched within 2 m; -1 beyond). A collision face is a drawn face's twin."""
    if render is None:
        return [-1] * coll_tri.shape[0]
    rtri = render.positions[render.triangles]
    rc = rtri.mean(axis=1)
    cell = 1.0
    bins: dict[tuple[int, int], list[int]] = {}
    keys = np.floor(rc[:, :2] / cell).astype(np.int64)
    for i, (kx, ky) in enumerate(keys.tolist()):
        bins.setdefault((kx, ky), []).append(i)
    out: list[int] = []
    for c in coll_tri.mean(axis=1):
        kx, ky = math.floor(c[0] / cell), math.floor(c[1] / cell)
        best, best_d = -1, 4.0
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for i in bins.get((kx + dx, ky + dy), ()):
                    d = float(np.sum((rc[i] - c) ** 2))
                    if d < best_d:
                        best, best_d = i, d
        out.append(best)
    return out


def _twins(render: Any, coll_tri: F64) -> NDArray[np.int64]:
    """``_nearest_render`` for every collision triangle: the drawn triangle with the same
    centroid (to 1 cm), else the nearest one."""
    out = np.full(coll_tri.shape[0], -1, dtype=np.int64)
    if render is None or coll_tri.shape[0] == 0:
        return out
    rc = render.positions[render.triangles].mean(axis=1)
    index: dict[tuple[int, int, int], int] = {}
    for i, key in enumerate(np.round(rc * 100).astype(np.int64).tolist()):
        index.setdefault(tuple(key), i)
    keys = np.round(coll_tri.mean(axis=1) * 100).astype(np.int64).tolist()
    for m, key in enumerate(keys):
        out[m] = index.get(tuple(key), -1)
    miss = np.flatnonzero(out < 0)
    if miss.size:
        out[miss] = _nearest_render(render, coll_tri[miss])
    return out


def audit(
    structures: Any,
    meshes: Any,
    *,
    roles: Iterable[str] = RAIL_ROLES,
    clear_m: float = CLEAR_M,
    half_map: float | None = None,
    collision: bool = True,
    ground: GroundFn | None = None,
) -> list[RailHit]:
    """Every triangle of ``structures`` (drawn, and with ``collision`` the collision
    mesh) of the ``roles`` that breaks the rule against the driven surface of
    ``meshes``, in tile and triangle order."""
    driven = driven_sampler(meshes)
    decks = driven_sampler(meshes, ground=False)
    names = tuple(structures.look_names)
    wanted = {i for i, n in enumerate(names) if n in set(roles)}
    hits: list[RailHit] = []
    cont = _Continues(
        np.concatenate(
            [np.zeros((0, 3))]
            + [
                mesh_samples(t.positions, t.triangles, np.isin(t.face_looks, sorted(wanted)))
                for _, t in sorted(structures.tiles.items())
            ]
        )
    )
    for key in sorted(structures.tiles):
        t = structures.tiles[key]
        keep = np.isin(t.face_looks, sorted(wanted))
        found = audit_mesh(
            t.positions,
            t.triangles,
            driven,
            decks,
            clear_m=clear_m,
            keep=keep,
            half_map=half_map,
            continues=cont,
            strips=np.array([names[int(k)] == "guardrail" for k in t.face_looks], dtype=bool),
            ground=ground,
        )
        if not found:
            continue
        idx = [i for i, *_ in found]
        roles_of = [names[int(t.face_looks[i])] for i in idx]
        kinds = _kinds(structures, key, idx, roles_of, np.array([p for _, _, p, _ in found]))
        for (i, cause, p, surf), role, kind in zip(found, roles_of, kinds, strict=True):
            hits.append(
                RailHit(
                    "render",
                    key,
                    i,
                    role,
                    cause,
                    float(p[0]),
                    float(p[1]),
                    float(p[2]),
                    surf,
                    kind,
                )
            )
    if collision:
        for key in sorted(structures.collision):
            c = structures.collision[key]
            render = structures.tiles.get(key)
            twin_all = _twins(render, c.positions[c.triangles])
            strips = np.array(
                [j >= 0 and names[int(render.face_looks[j])] == "guardrail" for j in twin_all],
                dtype=bool,
            )
            found = audit_mesh(
                c.positions,
                c.triangles,
                driven,
                decks,
                clear_m=clear_m,
                half_map=half_map,
                continues=cont,
                strips=strips,
                ground=ground,
            )
            if not found:
                continue
            twin = [int(twin_all[i]) for i, *_ in found]
            roles_of = [names[int(render.face_looks[j])] if j >= 0 else "unknown" for j in twin]
            kinds = _kinds(structures, key, twin, roles_of, np.array([p for _, _, p, _ in found]))
            for (i, cause, p, surf), role, kind in zip(found, roles_of, kinds, strict=True):
                if role not in set(roles):
                    continue
                hits.append(
                    RailHit(
                        "collision",
                        key,
                        i,
                        role,
                        cause,
                        float(p[0]),
                        float(p[1]),
                        float(p[2]),
                        surf,
                        kind,
                    )
                )
    return hits


@dataclass(frozen=True)
class RailPiece:
    """Hits within ``JOIN_M`` of each other: one piece standing into the road."""

    kind: str
    """``parapet`` (any parapet face in it), else ``guardrail``, else ``structure``
    (``RailHit.kind``)."""
    cause: str
    """The worst cause of its hits."""
    surface: str
    x: float
    y: float
    z: float
    """Its worst hit."""
    hits: int
    render: int
    collision: int
    length_m: float
    """Largest distance between two of its hits (at least the sample step)."""


JOIN_M = 2.0


def pieces(hits: Sequence[RailHit], join_m: float = JOIN_M) -> list[RailPiece]:
    """Hits of the same kind grouped into pieces (single linkage within ``join_m``),
    worst first, then by position."""
    if not hits:
        return []
    xyz = np.array([[h.x, h.y, h.z] for h in hits])
    parent = list(range(len(hits)))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    cell = join_m
    bins: dict[tuple[int, int], list[int]] = {}
    for i, (kx, ky) in enumerate(np.floor(xyz[:, :2] / cell).astype(np.int64).tolist()):
        bins.setdefault((kx, ky), []).append(i)
    for (kx, ky), members in sorted(bins.items()):
        near = [
            j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in bins.get((kx + dx, ky + dy), ())
        ]
        for i in members:
            for j in near:
                if j <= i:
                    continue
                if hits[i].kind != hits[j].kind:
                    continue
                if float(np.sum((xyz[i] - xyz[j]) ** 2)) <= join_m * join_m:
                    ri, rj = find(i), find(j)
                    if ri != rj:
                        parent[max(ri, rj)] = min(ri, rj)
    groups: dict[int, list[int]] = {}
    for i in range(len(hits)):
        groups.setdefault(find(i), []).append(i)
    out: list[RailPiece] = []
    for members in groups.values():
        hs = [hits[i] for i in members]
        kinds = {h.kind for h in hs}
        kind = next((k for k in KIND_ORDER if k in kinds), sorted(kinds)[0])
        worst = min(hs, key=lambda h: (CAUSES.index(h.cause), h.x, h.y))
        pts = xyz[members, :2]
        span = 0.0
        if len(members) > 1:
            lo, hi = pts.min(axis=0), pts.max(axis=0)
            span = float(np.hypot(*(hi - lo)))
        out.append(
            RailPiece(
                kind,
                worst.cause,
                worst.surface,
                round(worst.x, 2),
                round(worst.y, 2),
                round(worst.z, 2),
                len(hs),
                sum(1 for h in hs if h.mesh == "render"),
                sum(1 for h in hs if h.mesh == "collision"),
                round(max(span, STEP_M), 1),
            )
        )
    out.sort(key=lambda p: (CAUSES.index(p.cause), -p.length_m, p.x, p.y))
    return out
