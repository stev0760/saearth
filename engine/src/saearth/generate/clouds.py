"""The game's bottom clouds at the stock height over the map's roads (docs/spikes/94).

The exe draws flat cloud sheets every frame (``CClouds::RenderBottomFromHeight``,
0x7154B0, read in a copy of the 1.0 US exe): each sheet lies at one height in a band
from 160 to 190 m above the game's sea level while the camera is below 200 m, and the
band rises 0.3 m per metre of camera height above that. On the stock map the median car
path node lies at 17.2 m (28,408 nodes of the stock path files without boats and
interiors, read once from the install), so the band sits about 143 m over where the
roads mostly are, and only Mount Chiliad and a few high roads (2.2 % of the nodes) reach
it: fog on the mountain, clear streets. A generated map often has its roads far higher
(the datum rule puts its lowest ground 20 m up), so with the stock band the sheets lie
on its fields and streets as beige patches.

The rule (owner, 2026-12-04: the clouds high, but mountains reach them, as Chiliad
does): the band starts ``CLEARANCE_OVER_ROADS_M`` above the map's median road height,
and never below the stock 160 m. Hills, ridges and tall buildings that rise that far
over the roads reach into the clouds; towns and most roads stay clear. On a mountain
map whose roads climb hundreds of metres (Georgitsi: 450 to 1,430 m, a third of its
road length in that band) the band starts no lower than the height only
``STOCK_ROADS_IN_BAND`` of the road length reaches, the stock map's own share
(docs/spikes/100). The plugin moves
the band (``[clouds] bottom_base`` in ``saearth-map.ini``); it then rises with the
camera from the new height as the stock band does from 160 m.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.model.roadgraph import RoadGraph

STOCK_BASE_M = 160.0
"""The lowest sheet height while the camera is below 200 m (an immediate in the exe)."""
BAND_M = 30.0
"""From the lowest to the highest sheet (190 - 160 in the exe)."""
STOCK_MEDIAN_ROAD_M = 17.2
"""The median height of the stock map's car path nodes (boats and interiors left out)."""
CLEARANCE_OVER_ROADS_M = STOCK_BASE_M - STOCK_MEDIAN_ROAD_M
"""How far the band starts over the median road: the stock map's 142.8 m."""
STOCK_ROADS_IN_BAND = 0.022
"""The share of the stock map's car path nodes at or above its band (2.2 %: Mount
Chiliad and a few high roads; the same reading). A mountain map's roads climb far more
than the stock map's, so the band also starts no lower than the height only this share
of its road length reaches (docs/spikes/100)."""


@dataclass(frozen=True)
class BottomClouds:
    base_m: float
    """The lowest sheet height for the plugin, game Z; 0 keeps the stock band."""
    median_road_m: float
    """The length-weighted median height of the map's vehicle roads, game Z."""
    roads_in_band: float
    """The share of road length at or above the band's lowest sheet (0..1)."""

    def note(self) -> str:
        low = self.base_m if self.base_m > 0 else STOCK_BASE_M
        where = f"the median road at {self.median_road_m:.0f} m + {CLEARANCE_OVER_ROADS_M:.0f} m"
        if self.base_m > math.ceil(self.median_road_m + CLEARANCE_OVER_ROADS_M):
            where = (
                f"above all but {100 * STOCK_ROADS_IN_BAND:.1f} % of the road length; the "
                f"median road at {self.median_road_m:.0f} m"
            )
        share = f"{100 * self.roads_in_band:.1f} % of road length reaches the band"
        if self.base_m <= 0:
            band = f"{low:.0f} to {low + BAND_M:.0f} m"
            return f"bottom clouds: stock band ({band}; {where}); {share}"
        return f"bottom clouds: {low:.0f} to {low + BAND_M:.0f} m ({where}); {share}"


def bottom_clouds(
    road_heights: NDArray[np.floating], road_lengths: NDArray[np.floating]
) -> BottomClouds:
    """Where the bottom clouds go on this map, from the ground height (game Z) under
    pieces of the map's vehicle roads and the length of each piece."""
    z = np.asarray(road_heights, dtype=float)
    w = np.asarray(road_lengths, dtype=float)
    keep = np.isfinite(z) & np.isfinite(w) & (w > 0)
    z, w = z[keep], w[keep]
    if not z.size:
        return BottomClouds(0.0, math.nan, 0.0)
    order = np.argsort(z, kind="stable")
    z, w = z[order], w[order]
    cumulative = np.cumsum(w)
    median = float(z[int(np.searchsorted(cumulative, cumulative[-1] / 2.0))])
    high = float(
        z[
            min(
                int(np.searchsorted(cumulative, cumulative[-1] * (1.0 - STOCK_ROADS_IN_BAND))),
                z.size - 1,
            )
        ]
    )
    base = float(math.ceil(max(median + CLEARANCE_OVER_ROADS_M, high)))
    if base <= STOCK_BASE_M:
        base = 0.0
    low = base if base > 0 else STOCK_BASE_M
    in_band = float(w[z >= low].sum() / w.sum())
    return BottomClouds(base, median, in_band)


def road_samples(
    graph: RoadGraph,
    ground: Callable[[NDArray[np.float64], NDArray[np.float64]], NDArray[np.floating]],
    step_m: float = 10.0,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """The ground height under the map's vehicle roads, one sample per piece of at most
    ``step_m``, and each piece's length. ``ground(xs, ys)`` gives game Z."""
    xs: list[float] = []
    ys: list[float] = []
    lengths: list[float] = []
    for edge in graph.edges:
        if not edge.for_vehicles:
            continue
        points = np.asarray(edge.points, dtype=float)
        for a, b in itertools.pairwise(points):
            length = float(np.hypot(*(b - a)))
            if length <= 0:
                continue
            pieces = max(1, math.ceil(length / step_m))
            for k in range(pieces):
                t = (k + 0.5) / pieces
                xs.append(float(a[0] + (b[0] - a[0]) * t))
                ys.append(float(a[1] + (b[1] - a[1]) * t))
                lengths.append(length / pieces)
    if not xs:
        return np.zeros(0), np.zeros(0)
    heights = np.asarray(ground(np.array(xs), np.array(ys)), dtype=float)
    return heights, np.asarray(lengths, dtype=float)
