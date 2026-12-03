"""Which roads get the game's highway bit (PT-2). Needs no game files.

The game reads a vehicle node's highway bit as 2.3 times the cruise speed of the
traffic on it, from the moment a car is created there; the stock files set it on
freeways only. A trunk road through a town must not get it."""

from __future__ import annotations

from typing import Any

import pytest

from saearth.build.terrain import TOWN_SPEED_KMH, highway_bit
from saearth.generate import _pathformat as fmt
from saearth.generate.pathnodes import (
    CompileOptions,
    GraphNode,
    PathGraph,
    RoadClass,
    RoadGraph,
    VehicleEdge,
    compile_paths,
)
from saearth.model.roadgraph import CLASS_DEFAULTS, RoadEdge


def _edge(highway: str, speed_kmh: float | None = None, **kw: Any) -> RoadEdge:
    base: dict[str, Any] = {
        "highway": highway,
        "mode": "vehicle",
        "lanes_forward": 1,
        "lanes_backward": 1,
        "width_m": 8.0,
        "width_source": "default",
        "oneway": False,
        "speed_kmh": CLASS_DEFAULTS[highway].speed_kmh if speed_kmh is None else speed_kmh,
    }
    base.update(kw)
    return RoadEdge(id="e", start="a", end="b", points=((0.0, 0.0), (100.0, 0.0)), **base)


@pytest.mark.parametrize(
    ("highway", "speed", "expected"),
    [
        # motorways and their slip roads: always, whatever the limit (urban freeways
        # carry the bit in the stock files too)
        ("motorway", None, True),
        ("motorway", 50.0, True),
        ("motorway_link", None, True),
        ("motorway_link", 40.0, True),
        # a trunk road: by its speed limit; unmapped it is the class default (88)
        ("trunk", None, True),
        ("trunk", 100.0, True),
        ("trunk", 80.0, True),
        ("trunk", 72.0, True),  # 45 mph, a country trunk road
        ("trunk", 60.0, False),
        ("trunk", 50.0, False),  # a national road through a city centre
        ("trunk", 48.0, False),  # 30 mph
        ("trunk", TOWN_SPEED_KMH, False),
        ("trunk", TOWN_SPEED_KMH + 1.0, True),
        # a trunk slip road: unmapped keeps the bit, a mapped town limit drops it
        ("trunk_link", None, True),
        ("trunk_link", 100.0, True),
        ("trunk_link", 50.0, False),
        # everything else never
        ("primary", None, False),
        ("primary", 100.0, False),
        ("secondary", None, False),
        ("residential", None, False),
    ],
)
def test_highway_bit_by_class_and_speed(highway: str, speed: float | None, expected: bool) -> None:
    assert highway_bit(_edge(highway, speed)) is expected


def _compile(highway: bool | None) -> tuple[int, int]:
    nodes = {1: GraphNode(-500.0, 10.0, 10.0), 2: GraphNode(500.0, 10.0, 10.0)}
    edge = VehicleEdge(1, 2, road_class=RoadClass.HIGHWAY, highway=highway)
    c = compile_paths(PathGraph(vehicle=RoadGraph(nodes, [edge])), CompileOptions(thin=False))
    flags = [n.flags for a in c.areas for i, n in enumerate(a.nodes) if a.is_vehicle(i)]
    count = len(flags)
    bits = {f & (fmt.FLAG_HIGHWAY | fmt.FLAG_NOT_HIGHWAY) for f in flags}
    assert len(bits) == 1
    return count, bits.pop()


def test_highway_class_without_the_bit_keeps_its_spacing() -> None:
    """A trunk road through a town loses only the bit: its nodes stay where they were,
    so the change adds no path nodes (Cork's busiest file is near the game's limit)."""
    count_default, bit_default = _compile(None)
    count_town, bit_town = _compile(False)
    assert bit_default == fmt.FLAG_HIGHWAY
    assert bit_town == fmt.FLAG_NOT_HIGHWAY
    assert count_town == count_default


def test_plain_road_spacing_unchanged() -> None:
    """The spacing of a road that never had the bit does not move either."""
    nodes = {1: GraphNode(-500.0, 10.0, 10.0), 2: GraphNode(500.0, 10.0, 10.0)}
    plain = VehicleEdge(1, 2, road_class=RoadClass.MINOR)
    c = compile_paths(PathGraph(vehicle=RoadGraph(nodes, [plain])), CompileOptions(thin=False))
    count_plain = sum(1 for a in c.areas for i, _ in enumerate(a.nodes) if a.is_vehicle(i))
    count_highway, _ = _compile(None)
    assert count_plain > count_highway  # 40 m against 60 m spacing
