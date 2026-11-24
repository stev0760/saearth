"""Shared synthetic water scenes for the water tests (no tests here).

A 800 x 800 m box (extent -400..400) on a 12.5 m grid: a river along x with an island,
a levee with a low field behind it, a pond, and optional roads and bridges.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from numpy.typing import NDArray

from saearth.fetch.water import RawMember, RawWater, RawWaterRelation, RawWaterWay
from saearth.model.coords import LocalFrame
from saearth.model.roadgraph import RoadEdge, RoadGraph, RoadNode

FRAME = LocalFrame(41.1378, -77.4508)
EXTENT = (-400.0, 400.0)
SPACING = 12.5
ORIGIN = (-400.0, -400.0)
LEVEL = 100.0
HALF_WIDTH = 30.0


class RawBuilder:
    def __init__(self) -> None:
        self.nodes: dict[str, tuple[float, float]] = {}
        self.ways: list[RawWaterWay] = []
        self.relations: list[RawWaterRelation] = []
        self._next = 1

    def ring(self, pts: list[tuple[float, float]]) -> tuple[str, ...]:
        refs = []
        for x, y in pts:
            ref = f"osm:node/{self._next}"
            self._next += 1
            self.nodes[ref] = FRAME.to_geodetic(x, y)
            refs.append(ref)
        return (*refs, refs[0])

    def line(self, pts: list[tuple[float, float]]) -> tuple[str, ...]:
        return self.ring(pts)[:-1]

    def way(self, wid: int, refs: tuple[str, ...], **tags: str) -> str:
        fid = f"osm:way/{wid}"
        self.ways.append(RawWaterWay(fid, refs, tuple(sorted(tags.items()))))
        return fid

    def relation(self, rid: int, members: list[tuple[str, str]], **tags: str) -> None:
        self.relations.append(
            RawWaterRelation(
                f"osm:relation/{rid}",
                tuple(RawMember("way", ref, role) for ref, role in members),
                tuple(sorted(tags.items())),
            )
        )

    def build(self) -> RawWater:
        return RawWater(
            dict(sorted(self.nodes.items())),
            tuple(sorted(self.ways, key=lambda w: w.feature_id)),
            tuple(sorted(self.relations, key=lambda r: r.feature_id)),
        )


def box(x0: float, y0: float, x1: float, y1: float) -> list[tuple[float, float]]:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def river_raw(*, step: bool = False, pond: bool = True) -> RawWater:
    """The river as a multipolygon: two outer halves joined end to end (so the ring
    has to be assembled) and an island as an inner ring, plus its centreline."""
    b = RawBuilder()
    h = HALF_WIDTH
    south = b.line([(-420.0, -h), (420.0, -h), (420.0, h)])
    north = b.line([(420.0, h), (-420.0, h), (-420.0, -h)])
    # Close the two halves on shared end nodes.
    north = (south[-1], *north[1:-1], south[0])
    w1 = b.way(1, south)
    w2 = b.way(2, north)
    island = b.way(3, b.ring(box(-50.0, -10.0, 50.0, 10.0)))
    b.relation(
        10,
        [(w1, "outer"), (w2, "outer"), (island, "inner")],
        type="multipolygon",
        natural="water",
        water="river",
        name="Test River",
    )
    b.way(4, b.line([(-420.0, 0.0), (0.0, 0.0), (420.0, 0.0)]), waterway="river", name="Test River")
    if pond:
        b.way(5, b.ring(box(200.0, -250.0, 260.0, -190.0)), natural="water", water="pond")
        b.way(6, b.ring(box(-300.0, -300.0, -290.0, -290.0)), natural="water", water="pond")
    del step
    return b.build()


def terrain(*, step: bool = False) -> NDArray[np.float32]:
    """Valley: water surface at LEVEL inside the river (DEM records the surface), banks
    rising 1:20 outside, an island 3 m high, a levee at y 50..60 and a low field behind
    it (98 m, below the water) at x 100..300, y 70..150, a pond at 103 m."""
    axis = np.arange(EXTENT[0], EXTENT[1] + SPACING / 2, SPACING)
    gx, gy = np.meshgrid(axis, axis)
    z = LEVEL + 0.05 * np.maximum(np.abs(gy) - HALF_WIDTH, 0.0) + 0.4
    z = np.where(np.abs(gy) <= HALF_WIDTH, LEVEL, z)
    if step:
        z = np.where((np.abs(gy) <= HALF_WIDTH) & (gx >= 0), LEVEL - 1.5, z)
    z = np.where((np.abs(gx) <= 50) & (np.abs(gy) <= 10), LEVEL + 3.0, z)
    levee = (gy >= 50) & (gy <= 60)
    z = np.where(levee, LEVEL + 2.5, z)
    field = (gx >= 100) & (gx <= 300) & (gy >= 70) & (gy <= 150)
    z = np.where(field, LEVEL - 2.0, z)
    pond = (gx >= 200) & (gx <= 260) & (gy >= -250) & (gy <= -190)
    z = np.where(pond, 103.0, z)
    out: NDArray[np.float32] = z.astype(np.float32)
    return out


def edge(eid: str, a: str, b: str, pts: list[tuple[float, float]], **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": "residential",
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 6.0,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": 40.0,
    }
    base.update(kw)
    return RoadEdge(id=eid, start=a, end=b, points=tuple(pts), **base)


def roads() -> RoadGraph:
    """A bridge over the river at x = 150 and a causeway (not a bridge) at x = -200."""
    n = {
        "bs": (150.0, -150.0),
        "ba": (150.0, -45.0),
        "bb": (150.0, 45.0),
        "bn": (150.0, 150.0),
        "cs": (-200.0, -150.0),
        "cn": (-200.0, 150.0),
    }
    es = [
        edge("approach_s", "bs", "ba", [n["bs"], n["ba"]]),
        edge("bridge", "ba", "bb", [n["ba"], n["bb"]], bridge=True, layer=1),
        edge("approach_n", "bb", "bn", [n["bb"], n["bn"]]),
        edge("causeway", "cs", "cn", [n["cs"], n["cn"]]),
    ]
    return RoadGraph(tuple(RoadNode(k, x, y) for k, (x, y) in n.items()), tuple(es))
