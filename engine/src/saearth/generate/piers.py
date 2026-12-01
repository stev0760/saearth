"""Piers: mapped piers drawn as decks over the water, and the buildings that stand on
them (docs/spikes/81, task CO-4).

OpenStreetMap maps a pier as an area or a line (``man_made=pier``, with a ``width``).
Over the water such a pier is drawn as a wooden deck:

- the pier is laid onto the 2 m water lattice (areas filled, lines widened to their
  ``width``, else ``DEFAULT_WIDTH_M``) and kept only where it lies over the map's
  water, so a pier mapped onto the shore leaves the shore as it is;
- the deck stands ``DECK_ABOVE_SEA_M`` over the sea, or ``DECK_ABOVE_WATER_M`` over a
  river or lake; its cells are covered with rectangles (the water cover's greedy
  rule), each a top at deck height and four sides ``DECK_DEPTH_M`` deep, with
  collision a car can drive and a ped walk on;
- piles every ``PILE_SPACING_M`` along each rectangle's sides go down to the bed;
- a building that stands on a deck (its centre on deck cells) has its floor at the
  deck (``building_floors``), so its doors open onto the deck and not onto the water.

The water under a pier stays: boats pass between the piles. Looks are names of
``data/textures/stock-looks.txt`` (rule 1). Deterministic: fixed lattice, sorted
inputs.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate.bridges import Structures, _Builder
from saearth.generate.parking import SiteArea, SiteLine
from saearth.generate.roads import terrain_height
from saearth.generate.surfaces import Surface
from saearth.generate.water import (
    WaterLevels,
    _greedy,
    _region_lookup,
    rasterise_line,
    rasterise_rings,
)
from saearth.model import coords

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

DECK_ABOVE_SEA_M = 3.0
"""Own choice: a sea pier's deck over sea level (working piers stand a few metres
above high water)."""
DECK_ABOVE_WATER_M = 1.2
"""Own choice: a pier's deck over a river or lake."""
DECK_DEPTH_M = 0.6
DEFAULT_WIDTH_M = 3.0
"""A pier mapped as a line with no ``width``."""
PILE_SPACING_M = 8.0
PILE_HALF_M = 0.25
PILE_BELOW_BED_M = 0.5
ROLES = ("pier_deck", "pier_side", "pier_pile")
LOOKS: Mapping[str, str] = {
    "pier_deck": "wall_barnwood",
    "pier_side": "wall_barnwood",
    "pier_pile": "bridge_concrete",
}


@dataclass(frozen=True)
class PierRect:
    x0: float
    y0: float
    x1: float
    y1: float
    z: float
    """Deck top, real metres."""


@dataclass(frozen=True)
class PierPlan:
    rects: tuple[PierRect, ...]
    deck: NDArray[np.float64]
    """Deck top per water-lattice cell (real metres), NaN off the decks."""
    lattice_lo: float
    lattice_m: float
    pier_count: int
    """Mapped piers that put at least one cell over the water."""

    @property
    def area_m2(self) -> float:
        return float(np.isfinite(self.deck).sum()) * self.lattice_m * self.lattice_m

    def note(self) -> str:
        return (
            f"piers: {self.pier_count} mapped piers over the water, {len(self.rects)} deck "
            f"rectangles, {self.area_m2:.0f} m2 of deck"
        )


def _width(line: SiteLine) -> float:
    text = (line.tag("width") or "").split(";")[0].strip().removesuffix("m").strip()
    try:
        value = float(text) if text else DEFAULT_WIDTH_M
    except ValueError:
        value = DEFAULT_WIDTH_M
    return value if math.isfinite(value) and 1.0 <= value <= 80.0 else DEFAULT_WIDTH_M


def plan_piers(
    areas: Sequence[SiteArea], lines: Sequence[SiteLine], levels: WaterLevels
) -> PierPlan:
    """The decks of the mapped piers over the map's water (see the module docstring)."""
    lat = levels.build.lattice
    label, lvl = _region_lookup(levels)
    water = label >= 0
    above = np.array(
        [DECK_ABOVE_SEA_M if r.kind == "sea" else DECK_ABOVE_WATER_M for r in levels.regions]
    )
    deck = np.full((lat.n, lat.n), np.nan)
    count = 0
    masks: list[B] = [rasterise_rings(a.rings, lat) for a in sorted(areas, key=lambda a: a.id)]
    masks += [
        rasterise_line(ln.points, _width(ln), lat)
        for ln in sorted(lines, key=lambda ln: ln.id)
        if len(ln.points) >= 2
    ]
    for mask in masks:
        cells = mask & water
        if not cells.any():
            continue
        count += 1
        k = label[cells]
        z = lvl[k] + above[k]
        # Where piers overlap, the higher deck wins.
        deck[cells] = np.fmax(deck[cells], z)
    rects: list[PierRect] = []
    have = np.isfinite(deck)
    if have.any():
        levels_z = np.unique(np.round(deck[have], 2))
        for z in levels_z:
            mask = have & (np.round(np.where(have, deck, 0.0), 2) == z)
            for a0, a1, b0, b1 in _greedy(mask.copy(), mask.copy(), False, 0.0, 0):
                rects.append(
                    PierRect(
                        float(lat.lo + b0 * lat.m),
                        float(lat.lo + a0 * lat.m),
                        float(lat.lo + b1 * lat.m),
                        float(lat.lo + a1 * lat.m),
                        float(z),
                    )
                )
    rects.sort(key=lambda r: (r.y0, r.x0, r.z))
    return PierPlan(tuple(rects), deck, lat.lo, lat.m, count)


def pier_structures(
    plan: PierPlan,
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    datum: float = 0.0,
) -> Structures:
    """The decks, their sides and their piles as structure meshes with collision, in
    game Z (real minus ``datum``); piles reach the bed of ``heights`` (real metres)."""
    b = _Builder((-coords.CORE_HALF_M, coords.CORE_HALF_M), coords.TILE_M)
    deck_look, side_look, pile_look = 0, 1, 2
    piles: set[tuple[float, float, float]] = set()
    for r in plan.rects:
        z = r.z - datum
        bottom = z - DECK_DEPTH_M
        tile = b.tile_of((r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0)
        top = np.array([[r.x0, r.y0, z], [r.x1, r.y0, z], [r.x1, r.y1, z], [r.x0, r.y1, z]])
        b.quad(tile, top, top[:, :2].copy(), deck_look, (0.0, 0.0, 1.0), collide=Surface.PAVED)
        for (xa, ya), (xb, yb), normal in (
            ((r.x0, r.y0), (r.x1, r.y0), (0.0, -1.0, 0.0)),
            ((r.x1, r.y0), (r.x1, r.y1), (1.0, 0.0, 0.0)),
            ((r.x1, r.y1), (r.x0, r.y1), (0.0, 1.0, 0.0)),
            ((r.x0, r.y1), (r.x0, r.y0), (-1.0, 0.0, 0.0)),
        ):
            length = math.hypot(xb - xa, yb - ya)
            side = np.array([[xa, ya, z], [xb, yb, z], [xb, yb, bottom], [xa, ya, bottom]])
            uv = np.array([[0.0, 0.0], [length, 0.0], [length, DECK_DEPTH_M], [0.0, DECK_DEPTH_M]])
            b.quad(tile, side, uv, side_look, normal, collide=Surface.BUILDING)
            n = max(math.ceil(length / PILE_SPACING_M), 1)
            for i in range(n):
                t = i / n
                px, py = xa + (xb - xa) * t, ya + (yb - ya) * t
                piles.add((round(px, 1), round(py, 1), round(bottom, 2)))
    if piles:
        pts = sorted(piles)
        xs = np.array([p[0] for p in pts])
        ys = np.array([p[1] for p in pts])
        beds = terrain_height(heights, spacing, origin, xs, ys) - datum - PILE_BELOW_BED_M
        for (px, py, top_z), bed in zip(pts, beds, strict=True):
            if bed >= top_z - 0.2:
                continue  # on the shore: no pile
            tile = b.tile_of(px, py)
            h = PILE_HALF_M
            ring = [(px - h, py - h), (px + h, py - h), (px + h, py + h), (px - h, py + h)]
            for k in range(4):
                (xa, ya), (xb, yb) = ring[k], ring[(k + 1) % 4]
                normal = (yb - ya, -(xb - xa), 0.0)
                quad = np.array([[xa, ya, top_z], [xb, yb, top_z], [xb, yb, bed], [xa, ya, bed]])
                depth = float(top_z - bed)
                uv = np.array([[0.0, 0.0], [2 * h, 0.0], [2 * h, depth], [0.0, depth]])
                b.quad(tile, quad, uv, pile_look, normal, collide=Surface.BUILDING)
    tiles, collision = b.finish()
    return Structures(tiles, collision, ROLES, dict(LOOKS))


def building_floors(
    plan: PierPlan, centroids: Mapping[str, tuple[float, float]]
) -> dict[str, float]:
    """Buildings whose centre stands on a deck cell: building ID -> deck top (real
    metres), the floor they stand on."""
    out: dict[str, float] = {}
    n = plan.deck.shape[0]
    for bid in sorted(centroids):
        x, y = centroids[bid]
        c = math.floor((x - plan.lattice_lo) / plan.lattice_m)
        r = math.floor((y - plan.lattice_lo) / plan.lattice_m)
        if 0 <= r < n and 0 <= c < n and math.isfinite(plan.deck[r, c]):
            out[bid] = float(plan.deck[r, c])
    return out
