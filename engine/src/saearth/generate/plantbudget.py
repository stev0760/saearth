"""Plant budget and ground clutter: which collision faces may grow grass and objects
(docs/spikes/31-night-ground-ring.md, docs/research/stock-world-dressing.md A1 to A3).

The game keeps at most 256 ground triangles within 100 m of the camera for its grass
and its procedural objects together (``CPlantMgr``, read). A triangle whose surface
grows nothing can still take a slot if its surface is flagged for either. Our 12.5 m
terrain cells put about 400 such faces in a 100 m disc where the land is all grass, so
the slots run out and the grass appears in patches in the game's scan order. And a
road verge sliver under 10 m2 grows nothing at a density of 0.1 a m2 but takes a slot.

Rules, all from the surface classes (``saearth.generate.surfaces``), climate-neutral:

1. **Slivers**: a road-mesh face on a scatter surface whose area is under
   ``MIN_PLANT_FACE_M2`` takes the class's no-scatter twin (``TWIN``).
2. **Budget**: a cell on a scatter surface is kept where an ordered-dither threshold
   (``bayer``) is under ``min(1, BUDGET / faces within 100 m)``, and otherwise takes
   its no-scatter twin, so no 100 m disc holds much more than
   ``BUDGET`` scatter faces (``BUDGET`` leaves room under 256 for verges, the
   procedural objects' own faces and the scan's luck).
3. **Clutter** (``CLUTTER``): classes that the stock surface table gives no objects get a
   stock surface that does, with rows of ``PROCOBJ_ROWS`` in a ``procobj.dat`` the build
   writes from the user's own file (``procobj_text``): rock outcrops get stones and
   rubble; woods keep tall grass and bushes but lose the stock's dynamic conifers and
   ash (our stands are the trees, and dynamic objects take slots of the 350-object
   pool). Only static models of the stock ``procobj.ide``, and only families that suit
   any climate (stones, rubble, tall grass, generic bushes; no cacti, Joshua trees or
   desert bushes).

The twins keep the class's feel (grip group, sounds): grass to ``MEADOW`` (loose,
grass sounds, already the surface under roads), forest floor and scrub to
``VEGETATION`` (loose, no scatter).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

U8 = NDArray[np.uint8]

SLOTS = 256
RADIUS_M = 100.0
BUDGET = 200
"""Scatter faces of the terrain allowed in a 100 m disc."""
MIN_PLANT_FACE_M2 = 10.0
"""At a plant density of 0.1 a m2 a smaller face grows nothing (``plants.dat``: the count
is the integer part of area times density)."""

# SA surface ids (``surfaces.SA_SURFACES`` and stock ``surfinfo.dat``) and their scatter
# flags (plant, object), read from the stock file (names checked at build time by
# ``surfaces.check_surface_names``).
SCATTER: Mapping[int, tuple[bool, bool]] = {
    3: (True, False),  # TARMAC_REALLYFUCKED
    9: (True, False),  # GRASS_SHORT_LUSH
    10: (True, False),  # GRASS_MEDIUM_LUSH
    11: (True, False),  # GRASS_LONG_LUSH
    12: (True, False),
    13: (True, False),
    14: (True, False),
    22: (True, False),  # WOODLANDGROUND
    40: (True, False),  # CORNFIELD (farmland crop rows, docs/spikes/57)
    74: (True, True),  # P_SAND (arid biome: cacti, bushes; docs/spikes/63)
    82: (True, True),  # P_GRASS_DRY (arid biome dry grass)
    113: (True, True),  # P_BUSHYDRY (arid biome: junipers, dry bushes)
    76: (True, True),  # P_SAND_ARID (arid biome open ground, not tested in game)
    109: (False, True),  # P_MOUNTAIN
    111: (False, True),  # P_BUSHY
    128: (True, True),  # P_FORESTSTUMPS
}
"""Scatter flags of the surfaces this map writes (every other id scatters nothing)."""
MEADOW = 20
VEGETATION = 23
TWIN: Mapping[int, int] = {
    9: MEADOW,
    10: MEADOW,
    11: MEADOW,
    12: MEADOW,
    13: MEADOW,
    14: MEADOW,
    22: VEGETATION,
    40: MEADOW,
    74: 26,  # DIRT
    82: MEADOW,
    113: VEGETATION,
    76: 21,  # WASTEGROUND
    128: VEGETATION,
    111: VEGETATION,
    109: 35,  # back to ROCK_DRY
}
"""No-scatter twin of each scatter surface."""

ROCK_DRY = 35
P_MOUNTAIN = 109
P_FORESTSTUMPS = 128
CLUTTER: Mapping[int, int] = {ROCK_DRY: P_MOUNTAIN}
"""Surface -> surface with clutter rows (rock outcrops: stones and rubble)."""

PROCOBJ_ROWS: Mapping[str, tuple[str, ...]] = {
    # SURFACE MODEL SPACING MINDIST MINROT MAXROT MINSCL MAXSCL MINSCLZ MAXSCLZ
    # ZOFFMIN ZOFFMAX ALIGN USEGRID (the stock file's 14 columns)
    "P_MOUNTAIN": (
        "P_MOUNTAIN p_rubble 24.0 80.0 0 360 0.2 1.0 0.2 1.0 0.0 0.0 1 0",
        "P_MOUNTAIN p_rubble2 25.0 80.0 0 360 0.2 1.0 0.2 1.0 0.0 0.0 1 0",
        "P_MOUNTAIN p_rubble04col 14.0 80.0 0 360 1.0 1.0 1.0 1.0 -3.4 -3.4 1 0",
        "P_MOUNTAIN p_rubble05col 14.0 80.0 0 360 1.0 1.0 1.0 1.0 -3.4 -3.4 1 0",
    ),
    "P_FORESTSTUMPS": (
        "P_FORESTSTUMPS genVEG_tallgrass12 15.0 50.0 0 360 0.3 0.6 0.3 0.6 -0.4 -0.4 1 0",
        "P_FORESTSTUMPS genVEG_bush01 40.0 50.0 0 360 0.8 1.1 0.8 1.1 -0.2 -0.2 1 0",
        "P_FORESTSTUMPS genVEG_bush13 45.0 50.0 0 360 0.8 1.1 0.8 1.1 -0.2 -0.2 1 0",
    ),
}
"""Our rows by surface; the stock rows of these surfaces are dropped. Spacing is metres
between objects (one per spacing squared; the stock header's "square metres" is loose,
docs/research/stock-world-dressing.md section 1); the game raises MINDIST to 80 m."""
PROCOBJ_ROWS_NOTE = ", ".join(f"{k} {len(v)}" for k, v in sorted(PROCOBJ_ROWS.items()))
PROCOBJ_MODELS = frozenset(row.split()[1].lower() for rows in PROCOBJ_ROWS.values() for row in rows)


def bayer(n: int) -> NDArray[np.float64]:
    """An ordered-dither threshold matrix (n a power of two), values in (0, 1): kept
    cells spread evenly, so every disc holds close to its share (a hash would let
    some discs run over)."""
    m = np.zeros((1, 1), dtype=np.int64)
    while m.shape[0] < n:
        m = np.block([[4 * m, 4 * m + 2], [4 * m + 3, 4 * m + 1]])
    out: NDArray[np.float64] = (m + 0.5) / m.size
    return out


def _running_max(a: NDArray[np.int64], radius: int, axis: int) -> NDArray[np.int64]:
    out = a.copy()
    n = a.shape[axis]
    for k in range(1, min(radius, n - 1) + 1):
        lo = [slice(None)] * a.ndim
        hi = [slice(None)] * a.ndim
        lo[axis] = slice(0, n - k)
        hi[axis] = slice(k, n)
        out[tuple(lo)] = np.maximum(out[tuple(lo)], a[tuple(hi)])
        out[tuple(hi)] = np.maximum(out[tuple(hi)], a[tuple(lo)])
    return out


def scatters(ids: NDArray[np.integer]) -> NDArray[np.bool_]:
    table = np.zeros(256, dtype=bool)
    for i, (p, o) in SCATTER.items():
        table[i] = p or o
    out: NDArray[np.bool_] = table[np.asarray(ids, dtype=np.int64)]
    return out


def twin_of(ids: NDArray[np.integer]) -> U8:
    table = np.arange(256, dtype=np.uint8)
    for a, b in TWIN.items():
        table[a] = b
    out: U8 = table[np.asarray(ids, dtype=np.int64)]
    return out


def disc_count(
    mask: NDArray[np.bool_], spacing: float, radius_m: float = RADIUS_M
) -> NDArray[np.int64]:
    """Cells of ``mask`` whose centre lies within ``radius_m`` of each cell's centre
    (a disc as a sum of row runs over running sums)."""
    k = math.floor(radius_m / spacing)
    m = np.pad(mask.astype(np.int64), k)
    rows, cols = mask.shape
    cs = np.zeros((m.shape[0], m.shape[1] + 1), dtype=np.int64)
    cs[:, 1:] = np.cumsum(m, axis=1)
    out = np.zeros((rows, cols), dtype=np.int64)
    base = np.arange(cols) + k
    for dr in range(-k, k + 1):
        w = math.floor(math.sqrt(max(radius_m**2 - (dr * spacing) ** 2, 0.0)) / spacing)
        block = cs[k + dr : k + dr + rows]
        out += block[:, base + w + 1] - block[:, base - w]
    return out


@dataclass(frozen=True)
class PlantBudget:
    ids: U8
    """SA surface id per terrain cell after the rules."""
    before_max: int
    after_max: int
    before_p90: float
    after_p90: float
    thinned: int
    cluttered: int

    def tile_materials(self, row0: int, col0: int, steps: int) -> list[int]:
        """As ``SurfaceGrid.tile_materials``: two faces per cell, row-major."""
        block = self.ids[row0 : row0 + steps, col0 : col0 + steps]
        return [int(v) for v in np.repeat(block.ravel(), 2)]

    def note(self) -> str:
        return (
            f"plant budget: scatter faces in a 100 m disc at most {self.before_max} -> "
            f"{self.after_max} (p90 {self.before_p90:.0f} -> {self.after_p90:.0f}; "
            f"{SLOTS} slots); {self.thinned} cells to their no-scatter twin, "
            f"{self.cluttered} cells to clutter surfaces"
        )


def apply_budget(
    ids: NDArray[np.integer], spacing: float, *, budget: int = BUDGET, clutter: bool = True
) -> PlantBudget:
    """The rules of the module docstring on a grid of SA ids (two faces per cell)."""
    out = np.asarray(ids, dtype=np.uint8).copy()
    cluttered = 0
    if clutter:
        for a, b in CLUTTER.items():
            sel = out == a
            out[sel] = b
            cluttered += int(sel.sum())
    sc = scatters(out)
    before = 2 * disc_count(sc, spacing)
    # Each cell's share from the busiest disc it belongs to (the most within reach),
    # so every disc keeps at most about the budget, also next to sparse ground.
    k = math.floor(RADIUS_M / spacing)
    busiest = _running_max(_running_max(before, k, 0), k, 1)
    keep_p = np.minimum(1.0, budget / np.maximum(busiest, 1))
    rows, cols = out.shape
    r, c = np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij")
    drop = sc & (bayer(8)[r % 8, c % 8] >= keep_p)
    out[drop] = twin_of(out[drop])
    after = 2 * disc_count(scatters(out), spacing)
    return PlantBudget(
        ids=out,
        before_max=int(before.max()) if before.size else 0,
        after_max=int(after.max()) if after.size else 0,
        before_p90=float(np.percentile(before[sc], 90)) if sc.any() else 0.0,
        after_p90=float(np.percentile(after[scatters(out)], 90)) if scatters(out).any() else 0.0,
        thinned=int(drop.sum()),
        cluttered=cluttered,
    )


def sliver_ids(
    ids: list[int], positions: NDArray[np.floating], triangles: NDArray[np.integer]
) -> list[int]:
    """Road-mesh face ids with slivers on scatter surfaces turned to their twin."""
    if not ids:
        return ids
    p = np.asarray(positions, dtype=np.float64)
    t = np.asarray(triangles, dtype=np.int64)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    arr = np.asarray(ids, dtype=np.int64)
    small = scatters(arr) & (area < MIN_PLANT_FACE_M2)
    arr[small] = twin_of(arr[small])
    return [int(v) for v in arr]


def procobj_text(stock: str) -> tuple[str, int]:
    """The map's ``procobj.dat``: the user's stock file with the rows of the surfaces
    in ``PROCOBJ_ROWS`` replaced by ours. Returns (text, data rows)."""
    lines = stock.splitlines()
    out = []
    ours = set(PROCOBJ_ROWS)
    inserted = False
    rows = 0
    for line in lines:
        parts = line.split()
        if parts and not line.lstrip().startswith("#") and parts[0] in ours and len(parts) >= 14:
            if not inserted:
                out.append("# saearth: rows of the map's own (docs/spikes/31-night-ground-ring.md)")
                for surface in sorted(PROCOBJ_ROWS):
                    out.extend(PROCOBJ_ROWS[surface])
                    rows += len(PROCOBJ_ROWS[surface])
                inserted = True
            continue
        if parts and not line.lstrip().startswith("#") and len(parts) >= 14:
            rows += 1
        out.append(line)
    if not inserted:
        out.append("# saearth: rows of the map's own (docs/spikes/31-night-ground-ring.md)")
        for surface in sorted(PROCOBJ_ROWS):
            out.extend(PROCOBJ_ROWS[surface])
            rows += len(PROCOBJ_ROWS[surface])
    return "\r\n".join(out) + "\r\n", rows
