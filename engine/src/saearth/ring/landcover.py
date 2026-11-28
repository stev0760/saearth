"""The scenic ring's land cover from coarse map data (docs/spikes/39-ring-land-cover.md).

``saearth.fetch.landcover`` brings the land-cover areas of the ring's box (OpenStreetMap
``landuse`` and ``natural`` areas). Here they become, per ring sample, the share of the
ground around it that is wooded, open, water or built up, and the share that the data
says nothing about (``CoverShares.known``):

1. Every area takes a class from its tags (``cover_class``; the general OSM meaning of
   the tag, not a regional choice).
2. The areas are painted onto a fine grid (``SUB_STEP_M``) in order of size, largest
   first, so a smaller area inside a larger one wins (fields cut out of a large forest
   relation, a wood inside a residential area); water is painted last and always wins.
   Each area is filled even-odd, so its inner rings stay out.
3. Each ring sample's shares are the mean of the fine grid over the sample's own
   ``ring_spacing`` square (a tent window), so a sample on a wood's edge is part wooded.

What a build makes of the shares (``ring_cover``): the wooded share where the data
knows the ground, and the inferred cover of ``saearth.ring.cover`` (from the core's own
mapped woods by slope and relative height) only where it does not. Unmapped land is not
assumed open: rural map data often has the woods but not the fields, or the reverse.
Single-sample holes inside woods are closed (a clearing under about two samples cannot
be drawn on the ring's grid). Every step is a pure function of the data (rule 8).
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.landcover import RawLandCover
from saearth.generate._propfeatures import fill_even_odd, join_rings
from saearth.model.coords import LocalFrame

F64 = NDArray[np.float64]
I8 = NDArray[np.int8]

UNKNOWN, WOOD, OPEN, WATER, BUILT = 0, 1, 2, 3, 4
CLASS_NAMES = ("unknown", "wood", "open", "water", "built")
SUB_STEP_M = 62.5
"""The fine grid the areas are painted on (a quarter of the ring's 250 m spacing)."""
HOLE_FILL_NEIGHBOURS = 0.75
"""A sample below half wooded whose four neighbours average at least this is a hole
in a wood the ring's grid cannot draw: it takes its eight neighbours' mean."""

LANDUSE_CLASS: Mapping[str, int] = {
    "forest": WOOD,
    "farmland": OPEN,
    "meadow": OPEN,
    "grass": OPEN,
    "orchard": OPEN,
    "vineyard": OPEN,
    "farmyard": OPEN,
    "cemetery": OPEN,
    "recreation_ground": OPEN,
    "quarry": OPEN,
    "residential": BUILT,
    "commercial": BUILT,
    "industrial": BUILT,
    "retail": BUILT,
    "reservoir": WATER,
    "basin": WATER,
}
NATURAL_CLASS: Mapping[str, int] = {
    "wood": WOOD,
    "scrub": OPEN,
    "heath": OPEN,
    "grassland": OPEN,
    "wetland": OPEN,
    "bare_rock": OPEN,
    "scree": OPEN,
    "sand": OPEN,
    "beach": OPEN,
    "glacier": OPEN,
    "water": WATER,
}
"""Scrub and heath count as open: the far canopy stands for tall woods. A wetland
tagged ``wetland=swamp`` (a wooded wetland) counts as wood."""


def cover_class(tags: Mapping[str, str]) -> int | None:
    """The cover class of an area's tags, or None when they say nothing about cover.
    ``natural`` wins over ``landuse`` (it says what is on the ground)."""
    if tags.get("waterway") == "riverbank":
        return WATER
    nat = tags.get("natural")
    if nat == "wetland" and tags.get("wetland") == "swamp":
        return WOOD
    if nat is not None and nat in NATURAL_CLASS:
        return NATURAL_CLASS[nat]
    lu = tags.get("landuse")
    if lu is not None and lu in LANDUSE_CLASS:
        return LANDUSE_CLASS[lu]
    return None


@dataclass(frozen=True)
class CoverArea:
    feature_id: str
    cls: int
    rings: tuple[F64, ...]
    area_m2: float


def _ring_area(ring: F64) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def cover_areas(raw: RawLandCover, frame: LocalFrame) -> list[CoverArea]:
    """Areas with a cover class, in the local frame: closed tagged ways and multipolygon
    relations (member ways joined into rings; even-odd area = outer minus inner)."""
    local: dict[str, tuple[float, float]] = {}

    def xy(ref: str) -> tuple[float, float] | None:
        p = local.get(ref)
        if p is None:
            ll = raw.nodes.get(ref)
            if ll is None:
                return None
            p = frame.to_local(ll[0], ll[1])
            local[ref] = p
        return p

    def ring_xy(refs: Sequence[str]) -> F64 | None:
        pts = [xy(r) for r in refs]
        if any(p is None for p in pts) or len(pts) < 4:
            return None
        return np.array(pts[:-1], dtype=np.float64)

    out: list[CoverArea] = []
    ways = {w.feature_id: w for w in raw.ways}
    for w in raw.ways:
        cls = cover_class(w.tag_map())
        if cls is None or len(w.node_refs) < 4 or w.node_refs[0] != w.node_refs[-1]:
            continue
        ring = ring_xy(w.node_refs)
        if ring is None:
            continue
        out.append(CoverArea(w.feature_id, cls, (ring,), _ring_area(ring)))
    for rel in raw.relations:
        tags = rel.tag_map()
        if tags.get("type") != "multipolygon":
            continue
        cls = cover_class(tags)
        if cls is None:
            continue
        outer = [
            ways[m.ref].node_refs
            for m in rel.members
            if m.kind == "way" and m.ref in ways and m.role != "inner"
        ]
        inner = [
            ways[m.ref].node_refs
            for m in rel.members
            if m.kind == "way" and m.ref in ways and m.role == "inner"
        ]
        rings_o = [r for r in (ring_xy(x) for x in join_rings(outer)) if r is not None]
        rings_i = [r for r in (ring_xy(x) for x in join_rings(inner)) if r is not None]
        if not rings_o:
            continue
        area = sum(_ring_area(r) for r in rings_o) - sum(_ring_area(r) for r in rings_i)
        out.append(CoverArea(rel.feature_id, cls, tuple(rings_o + rings_i), max(area, 0.0)))
    return out


def paint(areas: Sequence[CoverArea], half: float, step: float = SUB_STEP_M) -> I8:
    """Class per node of the fine grid over the square ``|x|, |y| <= half`` (node
    (r, c) at (-half + c * step, -half + r * step)): larger areas first, water last, so
    smaller areas and water win. ``UNKNOWN`` where no area lies."""
    n = round(2 * half / step) + 1
    out = np.zeros((n, n), dtype=np.int8)
    order = sorted(areas, key=lambda a: (a.cls == WATER, -a.area_m2, a.feature_id))
    for a in order:
        pts = np.vstack(a.rings)
        x0, y0 = pts.min(axis=0)
        x1, y1 = pts.max(axis=0)
        c0 = max(math.ceil((x0 + half) / step), 0)
        c1 = min(math.floor((x1 + half) / step), n - 1)
        r0 = max(math.ceil((y0 + half) / step), 0)
        r1 = min(math.floor((y1 + half) / step), n - 1)
        if c1 < c0 or r1 < r0:
            continue
        mask = fill_even_odd(
            a.rings, -half + c0 * step, -half + r0 * step, step, (r1 - r0 + 1, c1 - c0 + 1)
        )
        out[r0 : r1 + 1, c0 : c1 + 1][mask] = a.cls
    return out


@dataclass(frozen=True)
class CoverShares:
    """Per ring sample: the share of its square that is each class (``known`` = the
    sum of the four)."""

    wood: F64
    open: F64
    water: F64
    built: F64

    @property
    def known(self) -> F64:
        out: F64 = self.wood + self.open + self.water + self.built
        return out


def ring_shares(classes: I8, ring_n: int, ratio: int) -> CoverShares:
    """Shares at the ring's samples (every ``ratio``-th fine node, ``ring_n`` a side):
    the fine grid's mean over a tent window ``ratio`` nodes wide each way (each sample's
    own square, the edge nodes half weighted)."""
    w1 = np.ones(ratio + 1)
    w1[0] = w1[-1] = 0.5
    w1 /= w1.sum()
    h = ratio // 2

    def share(cls: int) -> F64:
        m = (classes == cls).astype(np.float64)
        m = np.pad(m, h, mode="edge")
        # Separable weighted window, then sample every ratio-th node.
        rows = sum(w1[k] * m[k : k + m.shape[0] - 2 * h, :] for k in range(ratio + 1))
        both = sum(w1[k] * rows[:, k : k + rows.shape[1] - 2 * h] for k in range(ratio + 1))
        out: F64 = np.asarray(both, dtype=np.float64)[::ratio, ::ratio][:ring_n, :ring_n]
        return out

    return CoverShares(share(WOOD), share(OPEN), share(WATER), share(BUILT))


def fill_holes(cover: F64, threshold: float = HOLE_FILL_NEIGHBOURS) -> F64:
    """Close single-sample holes in woods (see ``HOLE_FILL_NEIGHBOURS``)."""
    c = np.asarray(cover, dtype=np.float64)
    p = np.pad(c, 1, mode="edge")
    four = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4.0
    eight = (four * 4.0 + p[:-2, :-2] + p[:-2, 2:] + p[2:, :-2] + p[2:, 2:]) / 8.0
    hole = (c < 0.5) & (four >= threshold)
    out: F64 = np.where(hole, np.maximum(c, eight), c)
    return out


def blend_cover(shares: CoverShares, inferred: F64) -> F64:
    """The ring's forest cover per sample, 0..1: the wooded share of the ground the
    data knows, plus the inferred cover over the part it does not."""
    known = np.clip(shares.known, 0.0, 1.0)
    out: F64 = np.clip(shares.wood + (1.0 - known) * np.asarray(inferred), 0.0, 1.0)
    return out


def summary(shares: CoverShares, mask: NDArray[np.bool_]) -> str:
    """One line for the build log over the samples under ``mask`` (the ring outside the
    core)."""
    k = shares.known[mask]
    return (
        f"ring land cover from map data: {k.mean() * 100:.0f} % of the ring's ground "
        f"mapped ({(k >= 0.5).mean() * 100:.0f} % of samples mostly mapped); of the mapped "
        f"ground wood {shares.wood[mask].sum() / max(k.sum(), 1e-9) * 100:.0f} %, open "
        f"{shares.open[mask].sum() / max(k.sum(), 1e-9) * 100:.0f} %, water "
        f"{shares.water[mask].sum() / max(k.sum(), 1e-9) * 100:.0f} %, built "
        f"{shares.built[mask].sum() / max(k.sum(), 1e-9) * 100:.0f} %"
    )
