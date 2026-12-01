"""The sea: where it is on a height grid, the datum it sets, and the scenic ring under it
(docs/spikes/81).

The game has two kinds of water. Inside the +/-3000 box it draws only what the map's
``water.dat`` defines; outside, it always draws its own ocean at Z 0 (with a seabed at
-70), drawn as far as the view reaches. So:

- a map with the sea in view takes the datum 0: real sea level is the game's Z 0, the
  game's ocean outside the box is the real sea, and the map's own sea inside the box is
  water at level 0 (``saearth.generate.water``, kind ``sea``);
- in the scenic ring, ground under the sea is lowered well below 0, so the game's ocean
  shows there without fighting the ground for the same height (the elevation data reads
  the open sea as exactly 0), and land below 0 outside the sea (a polder, a dry lake
  bed, an error in the data) is lifted just above 0, or the game's ocean would flood it;
- a map with no sea in view keeps the old rule: the lowest terrain minus 20 m, which
  hides the game's ocean under the ground everywhere.

Pure functions of the rings and the grids; no place and no network.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from saearth.generate.water import Lattice, rasterise_rings

F64 = NDArray[np.float64]

SEA_LEVEL_M = 0.0
"""Real elevation of the sea (Copernicus heights are above the EGM2008 geoid, which is
close to mean sea level), and so the game's Z 0 under the sea datum."""
RING_SEA_DEPTH_M = 12.0
"""Own choice: scenic-ring ground under the sea is lowered at least this far below sea
level, clear of the game's ocean surface at any distance (depth precision is coarse far
away), and above its seabed at -70."""
RING_LAND_MIN_M = 0.5
"""Own choice: scenic-ring land outside the sea stays at least this far above sea level
on a map with the sea in view."""


def node_mask(
    rings: Sequence[F64], extent: tuple[float, float], spacing: float
) -> NDArray[np.bool_]:
    """Nodes of a height grid over ``extent`` (``lo + i * spacing``, both ends, row 0 the
    south row, as ``heightgrid``) that lie in the sea: an even-odd fill of all the rings
    by node position."""
    lo, hi = extent
    lattice = Lattice(lo - spacing / 2.0, hi + spacing / 2.0, spacing)
    if not rings:
        return np.zeros((lattice.n, lattice.n), dtype=bool)
    return rasterise_rings(rings, lattice)


def in_view(rings: Sequence[F64], extent: tuple[float, float], spacing: float) -> bool:
    """Whether any node of the grid over ``extent`` (the widest the map shows: the
    scenic ring's, else the core's) is sea."""
    return bool(rings) and bool(node_mask(rings, extent, spacing).any())


@dataclass(frozen=True)
class RingSea:
    heights: NDArray[np.float32]
    sea_nodes: int
    lowered: int
    lifted: int

    def note(self) -> str:
        return (
            f"ring under the sea: {self.sea_nodes} nodes are sea ({self.lowered} lowered to "
            f"{-RING_SEA_DEPTH_M:g} m or below), {self.lifted} land nodes below "
            f"{RING_LAND_MIN_M:g} m lifted to it"
        )


def ring_under_sea(
    heights: NDArray[np.floating],
    rings: Sequence[F64],
    extent: tuple[float, float],
    spacing: float,
) -> RingSea:
    """The scenic ring's real heights with the sea lowered and the land kept above it
    (see the module docstring). Call only for a map whose datum is the sea's."""
    h = np.asarray(heights, dtype=np.float64)
    sea = node_mask(rings, extent, spacing)
    if sea.shape != h.shape:
        raise ValueError(f"the ring grid {h.shape} does not match its extent ({sea.shape})")
    low = sea & (h > SEA_LEVEL_M - RING_SEA_DEPTH_M)
    lift = ~sea & (h < SEA_LEVEL_M + RING_LAND_MIN_M)
    out = h.copy()
    out[low] = SEA_LEVEL_M - RING_SEA_DEPTH_M
    out[lift] = SEA_LEVEL_M + RING_LAND_MIN_M
    return RingSea(out.astype(np.float32), int(sea.sum()), int(low.sum()), int(lift.sum()))
