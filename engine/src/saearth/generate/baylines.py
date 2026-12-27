"""Bay lines on some car parks: the white lines between parking bays, drawn on the lot.

The owner's ruling (docs/spikes/102, item 6): "graded lots, flush aisles, cars only on
level bays, markings on some". Which lots get lines (``marked_lots``) is a fixed rule
on the map data, no randomness: a lot that was graded (``carparks``), of at least
``MARK_MIN_M2`` (the striped car parks of shops, offices and stations; a small lot
behind a house or a corner shop is left plain), not mapped as unpaved, with at least
``MARK_MIN_BAYS`` level bays.

The lines are those of the same bay layout the parked cars use (``parking.ParkingPlan.
bays``: every bay that passed the footprint and slope tests, filled or not), so a car
stands between two lines: one line along each long side of a bay, ``LINE_W_M`` wide,
``parking.BAY_DEPTH_M`` long, a line shared by two neighbouring bays drawn once. A
line that does not lie wholly inside its lot is left out.

Drawn as their own thin pieces laid on the terrain like the paving under them
(``_roaddrape.drape_piece``), ``LINE_LIFT_M`` above it (over the paving's
``paved.LOT_LIFT_M``, under nothing: bays are off every carriageway), split at tile
lines. Drawn only: the ground under them is the collision. Textured with the stock
line decal ``dt_carpark_line_texture`` (the look ``bay_line``, read from the user's
install), whose colour is plain white; the build writes it without its alpha
(``texturing.prepare(opaque_looks=)``), as the line pieces cover only the line.

Output is plain data (``BayLines``); no game file is written here (rule 6).
"""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from saearth.generate import _roaddrape, _roadmesh
from saearth.generate._propfeatures import PropArea, points_inside
from saearth.generate._roadgrade import GridSpec
from saearth.generate._roadmesh import RoadTileMesh
from saearth.generate.roadlook import UNPAVED_SURFACES
from saearth.model.coords import CORE_HALF_M, TILE_M

__all__ = ["BayLines", "bay_line_meshes", "lines_of", "marked_lots"]

F64 = NDArray[np.float64]

LOOK = "bay_line"
"""The ground look of the lines (``data/textures/stock-looks.txt``)."""
MARK_MIN_M2 = 1000.0
"""Own choice: lots of at least this area (about 40 bays) get lines; smaller ones stay
plain paving."""
MARK_MIN_BAYS = 6
"""Own choice: a lot with fewer level bays than this gets no lines."""
LINE_W_M = 0.12
"""Own choice: a painted bay line is 10 to 15 cm wide."""
LINE_LIFT_M = 0.06
"""Above the paving (``paved.LOT_LIFT_M``, 3 cm) by as much again, so the two do not
fight in the depth buffer; bays are off the carriageways (road surface at 5 cm)."""
LINE_COLOR = (255, 255, 255, 255)


@dataclass(frozen=True, eq=False)
class BayLines:
    tiles: dict[int, RoadTileMesh] = field(default_factory=dict)
    lots: int = 0
    """Lots that got lines."""
    lines: int = 0
    triangles: int = 0
    left_out: int = 0
    """Lines dropped because they did not lie wholly inside their lot."""


def marked_lots(
    areas: Sequence[PropArea],
    graded: Collection[str],
    bays: Sequence[tuple[str, str, float, float, float]],
) -> frozenset[str]:
    """The IDs of the lots that get bay lines (module docstring): graded, of at least
    ``MARK_MIN_M2``, not mapped unpaved, with at least ``MARK_MIN_BAYS`` bays."""
    count: dict[str, int] = {}
    for lot_id, _rule, _x, _y, _h in bays:
        count[lot_id] = count.get(lot_id, 0) + 1
    out = set()
    for a in areas:
        if a.id not in graded or count.get(a.id, 0) < MARK_MIN_BAYS:
            continue
        if (a.tag("surface") or "") in UNPAVED_SURFACES:
            continue
        rings = [np.asarray(r, dtype=np.float64)[:, :2] for r in a.rings if len(r) >= 3]
        area = abs(
            sum(
                0.5
                * float(
                    np.dot(r[:, 0], np.roll(r[:, 1], -1)) - np.dot(np.roll(r[:, 0], -1), r[:, 1])
                )
                for r in rings
            )
        )
        if area >= MARK_MIN_M2:
            out.add(a.id)
    return frozenset(out)


def lines_of(
    bays: Sequence[tuple[str, str, float, float, float]],
    width_m: float,
    depth_m: float,
) -> dict[str, list[tuple[float, float, float, float]]]:
    """Lot ID -> its lines (x0, y0, x1, y1): the two long sides of every bay, a side
    two bays share once, in a stable order. A bay that overlaps one taken before it
    (``_apart``: bays laid along two crossing aisles) gets no lines."""
    out: dict[str, dict[tuple[int, int, int], tuple[float, float, float, float]]] = {}
    for lot_id, _rule, x, y, heading in _apart(sorted(bays), width_m):
        c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
        for side in (1.0, -1.0):
            # The side line: across the car by half a bay, along it for the bay's depth.
            mx = x - s * side * width_m / 2
            my = y + c * side * width_m / 2
            x0, y0 = mx - c * depth_m / 2, my - s * depth_m / 2
            x1, y1 = mx + c * depth_m / 2, my + s * depth_m / 2
            key = (
                round(mx / 0.25),
                round(my / 0.25),
                round((heading % 180.0) / 5.0) % 36,
            )
            out.setdefault(lot_id, {}).setdefault(key, (x0, y0, x1, y1))
    return {k: [v[q] for q in sorted(v)] for k, v in sorted(out.items())}


def _apart(
    bays: Sequence[tuple[str, str, float, float, float]], width_m: float
) -> list[tuple[str, str, float, float, float]]:
    """``bays`` (sorted) without any bay whose centre lies closer than ``width_m`` to a
    bay of the same lot taken before it, unless the two face the same way and stand side
    by side (a row)."""
    kept: list[tuple[str, str, float, float, float]] = []
    by_lot: dict[str, list[tuple[float, float, float]]] = {}
    for b in bays:
        lot_id, _rule, x, y, heading = b
        clash = False
        for ox, oy, oh in by_lot.get(lot_id, ()):
            d = math.hypot(x - ox, y - oy)
            if d >= width_m - 1e-6:
                continue
            turn = abs((heading - oh + 90.0) % 180.0 - 90.0)
            if turn > 10.0 or d < 0.5 * width_m:
                clash = True
                break
        if not clash:
            kept.append(b)
            by_lot.setdefault(lot_id, []).append((x, y, heading))
    return kept


def bay_line_meshes(
    lots: Sequence[PropArea],
    marked: Collection[str],
    bays: Sequence[tuple[str, str, float, float, float]],
    heights: NDArray[np.floating],
    spacing: float,
    origin: tuple[float, float],
    *,
    width_m: float,
    depth_m: float,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    tile_m: float = TILE_M,
) -> BayLines:
    """Draped line meshes per tile for the ``marked`` lots (``marked_lots``) from their
    ``bays`` (lot ID, rule, x, y, heading) of ``width_m`` by ``depth_m``."""
    h = np.asarray(heights, dtype=np.float64)
    spec = GridSpec(spacing, origin[0], origin[1], h.shape[0], h.shape[1])
    rings_of = {
        a.id: tuple(np.asarray(r, dtype=np.float64)[:, :2] for r in a.rings if len(r) >= 3)
        for a in lots
        if a.id in marked
    }
    wanted = [b for b in bays if b[0] in rings_of]
    pieces: list[_roadmesh._Piece] = []
    none = np.zeros((0, 3))
    n_lines = left_out = n_lots = 0
    lo, hi = extent
    for lot_id, lines in lines_of(wanted, width_m, depth_m).items():
        arr = np.array(lines, dtype=np.float64).reshape(-1, 4)
        # Wholly inside the lot: both ends and the middle.
        px = np.concatenate([arr[:, 0], arr[:, 2], (arr[:, 0] + arr[:, 2]) / 2])
        py = np.concatenate([arr[:, 1], arr[:, 3], (arr[:, 1] + arr[:, 3]) / 2])
        ok = points_inside(rings_of[lot_id], px, py).reshape(3, -1).all(axis=0)
        ok &= (arr[:, [0, 2]] > lo).all(axis=1) & (arr[:, [0, 2]] < hi).all(axis=1)
        ok &= (arr[:, [1, 3]] > lo).all(axis=1) & (arr[:, [1, 3]] < hi).all(axis=1)
        left_out += int((~ok).sum())
        arr = arr[ok]
        if arr.shape[0] == 0:
            continue
        d = arr[:, 2:] - arr[:, :2]
        length = np.hypot(d[:, 0], d[:, 1])
        nx, ny = -d[:, 1] / length * LINE_W_M / 2, d[:, 0] / length * LINE_W_M / 2
        quad = np.stack(
            [
                np.column_stack([arr[:, 0] - nx, arr[:, 1] - ny]),
                np.column_stack([arr[:, 2] - nx, arr[:, 3] - ny]),
                np.column_stack([arr[:, 2] + nx, arr[:, 3] + ny]),
                np.column_stack([arr[:, 0] + nx, arr[:, 1] + ny]),
            ],
            axis=1,
        ).reshape(-1, 2)
        k = np.arange(arr.shape[0], dtype=np.int64)[:, None] * 4
        tris = np.concatenate([k + np.array([0, 1, 2]), k + np.array([0, 2, 3])], axis=1).reshape(
            -1, 3
        )
        pos = np.column_stack([quad, np.full(len(quad), -1.0e6)])
        # Every line takes the middle of the texture's line (its colour is plain white).
        uvs = np.full((len(quad), 2), 0.03)
        draped = _roaddrape.drape_piece(spec, h, pos, uvs, tris, none, lift=LINE_LIFT_M, hold=0.0)
        if draped is None:
            continue
        pieces.append(_roadmesh._Piece(draped.positions, draped.uvs, LINE_COLOR, draped.triangles))
        n_lines += int(arr.shape[0])
        n_lots += 1
    stats = _roadmesh._Stats()
    tiles = _roadmesh._finish(_roadmesh._tile(pieces, tile_m, extent, stats))
    return BayLines(
        tiles=tiles,
        lots=n_lots,
        lines=n_lines,
        triangles=sum(int(m.triangles.shape[0]) for m in tiles.values()),
        left_out=left_out,
    )
