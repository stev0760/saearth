"""Police by zone: the main town gets the city police, the rest of the map the country
police (the owner's decision of 2026-11-27; docs/spikes/40-signs-edges-follow-up.md).

The game picks its default police car and officer from the level of the map zone the
player is in (read in gta-reversed as documentation: ``CTheZones::Update`` sets
``m_CurrLevel`` from ``GetLevelFromPosition``, the first map zone after the built-in
``THEMAP`` that holds the player, else ``THEMAP``'s level; ``CStreaming::
GetDefaultCopCarModel`` indexes ``ms_aDefaultCopCarModel`` by it). In the 1.0 US exe
that table (0x8A5A8C, read from the user's own exe) holds 599 (the ranger) for level 0,
countryside, and 596, 597, 598 (the three city police cars) for levels 1 to 3; the
officers (0x8A5AA0) are the county sheriff for level 0 and the city police for 1 to 3.
So this needs data only: map zones at level 1 over the main town, written first, then
one map zone at level 0 over the whole core. No plugin change.

Level 0 also keeps the stock countryside habits: no ambulance or fire engine is
streamed for an accident or a fire there (``CStreaming::StreamAmbulanceAndMedic``,
``StreamFireEngineAndFireman``), as in the stock game's countryside.

The main town is read from the zone plan: the built-up kinds (``TOWN_KINDS``) on a
coarse grid, closed over small gaps (a river, a park), the connected patch holding the
most downtown (else the largest patch), then cut into at most ``max_boxes`` rectangles.
This stage writes no file (rule 6); deterministic.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.model.coords import CORE_HALF_M

TOWN_KINDS = frozenset({"residential", "industrial", "downtown", "campus"})
"""Zone kinds that make up a town (``generate.zones.KINDS``)."""
SAMPLE_M = 50.0
CELLS_M = (250.0, 500.0, 750.0, 1000.0, 1500.0)
"""Grid cells tried in order until the town fits the box budget."""
TOWN_SHARE = 0.4
"""A cell is town when at least this share of its samples is a town kind."""
MAX_TOWN_BOXES = 37
"""Map zones a file may add are 38 (``CTheZones`` holds 39, ``THEMAP`` takes one); one
is the whole core at level 0."""


@dataclass(frozen=True)
class TownBox:
    x1: int
    y1: int
    x2: int
    y2: int


def _kind_grid(zones: Sequence[Any], half: float) -> tuple[NDArray[np.bool_], NDArray[np.bool_]]:
    """(town, downtown) at every sample point, by the game's own rule: the smallest
    box holding the point wins, of two the same size the one listed first."""
    n = round(2 * half / SAMPLE_M)
    c = -half + (np.arange(n) + 0.5) * SAMPLE_M
    gx, gy = np.meshgrid(c, c, indexing="xy")
    kind = np.full((n, n), -1, dtype=np.int32)
    kinds = sorted({z.kind for z in zones})
    order = sorted(
        range(len(zones)),
        key=lambda i: (-(zones[i].x2 - zones[i].x1 + zones[i].y2 - zones[i].y1), -i),
    )
    for i in order:
        z = zones[i]
        inside = (gx >= z.x1) & (gx <= z.x2) & (gy >= z.y1) & (gy <= z.y2)
        kind[inside] = kinds.index(z.kind)
    town_ids = [kinds.index(k) for k in kinds if k in TOWN_KINDS]
    down_ids = [kinds.index(k) for k in kinds if k == "downtown"]
    return np.isin(kind, town_ids), np.isin(kind, down_ids)


def _components(mask: NDArray[np.bool_]) -> NDArray[np.int32]:
    lab = np.full(mask.shape, -1, dtype=np.int32)
    k = 0
    for r, c in zip(*np.nonzero(mask), strict=True):
        if lab[r, c] >= 0:
            continue
        stack = [(int(r), int(c))]
        lab[r, c] = k
        while stack:
            y, x = stack.pop()
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                yy, xx = y + dy, x + dx
                if (
                    0 <= yy < mask.shape[0]
                    and 0 <= xx < mask.shape[1]
                    and mask[yy, xx]
                    and lab[yy, xx] < 0
                ):
                    lab[yy, xx] = k
                    stack.append((yy, xx))
        k += 1
    return lab


def _close(mask: NDArray[np.bool_]) -> NDArray[np.bool_]:
    """One cell of dilation then erosion (fills gaps one cell wide)."""
    p = np.pad(mask, 1)
    grow = p.copy()
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        grow[1:-1, 1:-1] |= p[1 + dy : p.shape[0] - 1 + dy, 1 + dx : p.shape[1] - 1 + dx]
    shrink = grow.copy()
    for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        shrink[1:-1, 1:-1] &= grow[1 + dy : p.shape[0] - 1 + dy, 1 + dx : p.shape[1] - 1 + dx]
    return shrink[1:-1, 1:-1] | mask


def _rectangles(mask: NDArray[np.bool_]) -> list[tuple[int, int, int, int]]:
    """Rectangles (row0, col0, row1, col1 exclusive) covering ``mask``: runs per row,
    a run joined to the rectangle above with the same columns."""
    out: list[list[int]] = []
    open_: dict[tuple[int, int], int] = {}
    for r in range(mask.shape[0]):
        runs = []
        c = 0
        while c < mask.shape[1]:
            if not mask[r, c]:
                c += 1
                continue
            c0 = c
            while c < mask.shape[1] and mask[r, c]:
                c += 1
            runs.append((c0, c))
        nxt: dict[tuple[int, int], int] = {}
        for run in runs:
            if run in open_:
                k = open_[run]
                out[k][2] = r + 1
            else:
                out.append([r, run[0], r + 1, run[1]])
                k = len(out) - 1
            nxt[run] = k
        open_ = nxt
    return [(a, b, c, d) for a, b, c, d in out]


def town_boxes(
    zones: Sequence[Any], half: float = CORE_HALF_M, max_boxes: int = MAX_TOWN_BOXES
) -> tuple[list[TownBox], str]:
    """The main town as at most ``max_boxes`` boxes (whole metres), and a note."""
    town, down = _kind_grid(zones, half)
    n = town.shape[0]
    for cell in CELLS_M:
        f = round(cell / SAMPLE_M)
        m = n // f
        if m == 0:
            break
        t = town[: m * f, : m * f].reshape(m, f, m, f).mean(axis=(1, 3)) >= TOWN_SHARE
        d = down[: m * f, : m * f].reshape(m, f, m, f).sum(axis=(1, 3))
        t = _close(t)
        lab = _components(t)
        if lab.max() < 0:
            return [], "police by zone: no town in the zone plan, country police everywhere"
        sizes = np.bincount(lab[lab >= 0])
        downs = np.bincount(lab[lab >= 0], weights=d[lab >= 0], minlength=len(sizes))
        main = int(max(range(len(sizes)), key=lambda k: (downs[k], sizes[k], -k)))
        rects = _rectangles(lab == main)
        if len(rects) <= max_boxes:
            boxes = [
                TownBox(
                    int(-half + c0 * cell),
                    int(-half + r0 * cell),
                    int(-half + c1 * cell),
                    int(-half + r1 * cell),
                )
                for r0, c0, r1, c1 in rects
            ]
            area = int(sizes[main]) * cell * cell / 1e6
            note = (
                f"police by zone: main town {area:.1f} km2 in {len(boxes)} map zones at the "
                f"city level ({cell:g} m cells, {len(sizes) - 1} other built-up patches "
                f"left to the country police)"
            )
            return boxes, note
    return [], "police by zone: the town did not fit the map-zone budget, country police"
