"""Mapped building entrances (``entrance=*`` nodes) matched to building outlines.

OpenStreetMap marks doors as nodes on the building outline (``entrance=main``,
``yes``, ``home``, ``service``, ...). The road and building responses already cached for
a map hold them (the road request fetches every node of every footway, and footways
often end at a door; the building request every node of every outline), so nothing
more is fetched: ``entrances_from_overpass`` reads them from those responses, and
``match_entrances`` gives each building its main entrance, which the door rule
(``_doorpoint.door_point``) then uses instead of the street side.

Rules (own choices): an entrance belongs to the building whose outline is nearest,
within ``MATCH_M`` (footprints from other sources than OpenStreetMap are not drawn on
the same nodes); per building the most important kind wins (``KIND_RANK``), then the
one nearest the building's street, then the smallest node ID. Kinds in ``SKIP_KINDS``
(emergency exits, garage doors) are never the door. Values are data, never
instructions (rule 10).
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace

import numpy as np

from saearth.generate._doorpoint import nearest_on_ring
from saearth.model.buildings import Building
from saearth.model.coords import LocalFrame

MATCH_M = 2.5
"""An entrance further than this from every outline is not matched."""
KIND_RANK: Mapping[str, int] = {
    "main": 0,
    "yes": 1,
    "home": 1,
    "entrance": 1,
    "staircase": 2,
    "shop": 2,
    "secondary": 3,
    "service": 4,
    "exit": 5,
}
SKIP_KINDS = frozenset({"emergency", "garage", "no", "fire_exit"})


@dataclass(frozen=True)
class Entrance:
    node_id: str
    x: float
    y: float
    kind: str


def entrances_from_overpass(datas: Iterable[bytes]) -> dict[str, tuple[float, float, str]]:
    """Node ID -> (lat, lon, entrance value) of every node with an ``entrance`` tag in
    the Overpass JSON responses (the same node in several responses counts once)."""
    out: dict[str, tuple[float, float, str]] = {}
    for data in datas:
        doc = json.loads(data.decode("utf-8"))
        for el in doc.get("elements") or ():
            if not isinstance(el, dict) or el.get("type") != "node":
                continue
            tags = el.get("tags") or {}
            value = tags.get("entrance") if isinstance(tags, dict) else None
            lat, lon, ref = el.get("lat"), el.get("lon"), el.get("id")
            if (
                isinstance(value, str)
                and isinstance(lat, int | float)
                and isinstance(lon, int | float)
                and isinstance(ref, int)
            ):
                out.setdefault(f"osm:node/{ref}", (float(lat), float(lon), value))
    return dict(sorted(out.items()))


def local_entrances(
    nodes: Mapping[str, tuple[float, float, str]],
    frame: LocalFrame,
    extent: tuple[float, float],
) -> list[Entrance]:
    out = []
    for node_id, (lat, lon, value) in sorted(nodes.items()):
        x, y = frame.to_local(lat, lon)
        if extent[0] <= x <= extent[1] and extent[0] <= y <= extent[1]:
            out.append(Entrance(node_id, x, y, value.strip().lower()))
    return out


@dataclass(frozen=True)
class EntranceMatch:
    buildings: tuple[Building, ...]
    matched: Mapping[str, str]
    """Building ID -> the entrance node it took."""
    unmatched: tuple[str, ...]
    """Entrances near no outline."""
    skipped: tuple[str, ...]
    """Entrances of a kind that is never the door."""
    extra: int = 0
    """Entrances on a building that already took a better one."""


def match_entrances(
    buildings: Sequence[Building],
    entrances: Sequence[Entrance],
    *,
    max_m: float = MATCH_M,
    street_side: Mapping[str, tuple[float, float]] | None = None,
) -> EntranceMatch:
    """Each building's main entrance (see the module notes). ``street_side`` (building
    ID -> unit direction to its street) breaks ties towards the street."""
    cell = 50.0
    grid: dict[tuple[int, int], list[int]] = {}
    for i, b in enumerate(buildings):
        lo = b.outer.min(axis=0) - max_m
        hi = b.outer.max(axis=0) + max_m
        for gx in range(math.floor(lo[0] / cell), math.floor(hi[0] / cell) + 1):
            for gy in range(math.floor(lo[1] / cell), math.floor(hi[1] / cell) + 1):
                grid.setdefault((gx, gy), []).append(i)
    best: dict[int, tuple[tuple[int, float, str], Entrance]] = {}
    unmatched: list[str] = []
    skipped: list[str] = []
    extra = 0
    for e in entrances:
        if e.kind in SKIP_KINDS:
            skipped.append(e.node_id)
            continue
        cand = grid.get((math.floor(e.x / cell), math.floor(e.y / cell)), [])
        near: tuple[float, str, int] | None = None
        for i in cand:
            b = buildings[i]
            px, py, _ = nearest_on_ring(e.x, e.y, np.asarray(b.outer, dtype=np.float64))
            dist = math.hypot(px - e.x, py - e.y)
            if dist <= max_m and (near is None or (dist, b.id) < near[:2]):
                near = (dist, b.id, i)
        if near is None:
            unmatched.append(e.node_id)
            continue
        i = near[2]
        b = buildings[i]
        toward = 0.0
        if street_side is not None and b.id in street_side:
            ux, uy = street_side[b.id]
            cx, cy = b.centroid
            toward = -((e.x - cx) * ux + (e.y - cy) * uy)
        key = (KIND_RANK.get(e.kind, 3), toward, e.node_id)
        if i in best:
            extra += 1
            if key >= best[i][0]:
                continue
        best[i] = (key, e)
    out = list(buildings)
    matched: dict[str, str] = {}
    for i, (_, e) in sorted(best.items()):
        out[i] = replace(out[i], entrance=(e.x, e.y))
        matched[out[i].id] = e.node_id
    return EntranceMatch(
        tuple(out), dict(sorted(matched.items())), tuple(unmatched), tuple(skipped), extra
    )
