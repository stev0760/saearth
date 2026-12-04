"""The game's bottom clouds kept off the map's ground (docs/spikes/94).

The exe draws flat cloud sheets every frame (``CClouds::RenderBottomFromHeight``,
0x7154B0, read in a copy of the 1.0 US exe): each sheet lies at one height between 160
and 190 m above the game's sea level while the camera is below 200 m, and the band
rises 0.3 m per metre of camera height above that. On the stock map only Mount
Chiliad's slopes reach the band, so there a sheet cuts through the ground and reads as
fog. A generated map often has its ground at that height (the datum rule puts the
lowest ground 20 m up), so the sheets lie on fields and streets as beige patches.

The rule: lift the band so its lowest sheet is a clearance above the highest ground the
sheets can reach, and leave the stock band where that ground is low enough. A sheet's
centre is within 256 m of the camera on each axis (a 512 m grid round it) and its half
size at most 160 m, so the sheets reach ``REACH_M`` past the camera; the camera stays
within the map's box plus the edge's aircraft margin. The plugin moves the band
(``[clouds] bottom_base`` in ``saearth-map.ini``); it then rises with the camera from
the new height as the stock band does from 160 m. Owner's choice, 2026-12-04 ("3 is a
good idea"): keep the clouds, seen from above, as over most of the stock map.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

STOCK_BASE_M = 160.0
"""The lowest sheet height while the camera is below 200 m (an immediate in the exe)."""
BAND_M = 30.0
"""From the lowest to the highest sheet (190 - 160 in the exe)."""
REACH_M = 420.0
"""How far past the camera a sheet can reach on each axis: 256 m to its centre (the
512 m grid) plus at most 160 m of half size (100 x a table value of at most 1, + 60)."""
CLEARANCE_M = 20.0
"""Own choice: the lowest sheet this far above the highest ground in reach."""


@dataclass(frozen=True)
class BottomClouds:
    base_m: float
    """The lowest sheet height for the plugin, game Z; 0 keeps the stock band."""
    highest_ground_m: float
    """The highest ground (game Z) within reach of the sheets."""

    def note(self) -> str:
        if self.base_m <= 0:
            return (
                f"bottom clouds: stock band ({STOCK_BASE_M:.0f} to "
                f"{STOCK_BASE_M + BAND_M:.0f} m); the highest ground in reach is "
                f"{self.highest_ground_m:.0f} m"
            )
        return (
            f"bottom clouds: lifted to {self.base_m:.0f} to {self.base_m + BAND_M:.0f} m "
            f"(the highest ground in reach is {self.highest_ground_m:.0f} m, "
            f"+{CLEARANCE_M:.0f} m)"
        )


def _grid_max_within(
    heights: NDArray[np.floating], extent: tuple[float, float], spacing: float, half: float
) -> float:
    """The highest value of a square height grid (row 0 at ``y = lo``, column 0 at
    ``x = lo``, ``lo + i * spacing``) among the samples within ``half`` of the centre on
    both axes; -inf when none is."""
    lo = extent[0]
    n_rows, n_cols = heights.shape
    xs = lo + np.arange(n_cols) * spacing
    ys = lo + np.arange(n_rows) * spacing
    cols = np.abs(xs) <= half
    rows = np.abs(ys) <= half
    if not cols.any() or not rows.any():
        return -math.inf
    window = heights[np.ix_(rows, cols)]
    finite = window[np.isfinite(window)]
    return float(finite.max()) if finite.size else -math.inf


def bottom_clouds(
    core_heights: NDArray[np.floating],
    core_extent: tuple[float, float],
    core_spacing: float,
    ring_heights: NDArray[np.floating] | None = None,
    ring_extent: tuple[float, float] | None = None,
    ring_spacing: float | None = None,
    air_margin_m: float = 150.0,
) -> BottomClouds:
    """Where the bottom clouds go on this map. Heights are game Z (above the datum).
    The core grid counts whole; the ring grid only within the reach of a camera inside
    the box plus ``air_margin_m``."""
    top = _grid_max_within(core_heights, core_extent, core_spacing, math.inf)
    if ring_heights is not None and ring_extent is not None and ring_spacing is not None:
        half = max(abs(core_extent[0]), abs(core_extent[1])) + air_margin_m + REACH_M
        top = max(top, _grid_max_within(ring_heights, ring_extent, ring_spacing, half))
    if not math.isfinite(top):
        return BottomClouds(0.0, top)
    base = float(math.ceil(top + CLEARANCE_M))
    return BottomClouds(base if base > STOCK_BASE_M else 0.0, top)
