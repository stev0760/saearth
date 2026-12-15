"""Props, kit and road signs keep off the road as it is drawn: at a junction the surface
reaches further than the widths of its streets (docs/spikes/112)."""

from __future__ import annotations

from typing import Any

import numpy as np

from saearth.generate import props as gprops
from saearth.generate import roadsigns as grs
from saearth.generate.kit_space import KitSpace, SurfaceLayer
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode


class Slab:
    """A drawn surface: the box x in 10..20, y in -5..5."""

    def top(self, x: Any, y: Any) -> Any:
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        return np.where((x > 10.0) & (x < 20.0) & (np.abs(y) < 5.0), 100.0, np.nan)


def graph() -> RoadGraph:
    edge = RoadEdge(
        id="st",
        start="a",
        end="b",
        points=((-100.0, 0.0), (0.0, 0.0)),
        highway="residential",
        mode="vehicle",
        lanes_forward=1,
        lanes_backward=1,
        width_m=8.0,
        width_source="default",
        oneway=False,
        speed_kmh=40.0,
    )
    return RoadGraph((RoadNode("a", -100.0, 0.0), RoadNode("b", 0.0, 0.0)), (edge,))


def test_surface_layer_is_the_surface_grown_by_the_margin() -> None:
    layer = SurfaceLayer("carriageway", Slab())
    x = np.array([15.0, 9.9, 9.9, 25.0])
    y = np.zeros(4)
    assert layer.hits(x, y, 0.0).tolist() == [True, False, False, False]
    assert layer.hits(x, y, 0.25).tolist() == [True, True, True, False]


def test_a_sign_post_keeps_off_the_drawn_road_surface() -> None:
    plain = KitSpace.build(graph=graph(), buildings=(), water=None, extent=(-3000.0, 3000.0))
    drawn = KitSpace.build(
        graph=graph(),
        buildings=(),
        water=None,
        extent=(-3000.0, 3000.0),
        extra=(SurfaceLayer("carriageway", Slab()),),
    )
    # Beyond the street's end, where only the drawn surface lies.
    assert grs.SignSpace(plain, 0.55, 0.25).reason(15.0, 0.0) is None
    assert grs.SignSpace(drawn, 0.55, 0.25).reason(15.0, 0.0) == "carriageway"
    # Within the sign's clearance of its edge too; clear of it beyond that.
    assert grs.SignSpace(drawn, 0.55, 0.25).reason(20.2, 0.0) == "carriageway"
    assert grs.SignSpace(drawn, 0.55, 0.25).reason(20.6, 0.0) is None


def test_props_keep_off_the_drawn_road_surface() -> None:
    slab = Slab()

    def on_road(x: Any, y: Any) -> Any:
        return np.isfinite(slab.top(x, y))

    x = np.array([15.0, 25.0])
    y = np.zeros(2)
    margins = np.array([gprops.MARGINS_M["furniture"]] * 2)
    extent = (-3000.0, 3000.0)
    plain = gprops._space(graph(), (), None, extent)
    drawn = gprops._space(graph(), (), None, extent, (), on_road)
    assert gprops._check(plain, x, y, margins).tolist() == [0, 0]
    assert gprops._check(drawn, x, y, margins).tolist() == [2, 0]
