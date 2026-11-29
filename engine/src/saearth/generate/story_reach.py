"""Mission points the player can reach: never inside a building (docs/spikes/69).

A mission point (a start marker, the contact beside it, a pickup, a drop, a defended
yard, a car to chase, the place a takeover starts) is only reachable when it is not
inside a building's footprint, which the map builds as a solid block. Story places give
points from doors and streets, and a door found on one outline can lie inside another
(a stadium's door 2.5 m out landed inside the stadium's own block on a dense city map).

``Blockers`` holds the map's building footprints (outer rings; a courtyard counts as
inside, as the player cannot be assumed to get into one) with a grid index. ``inside``
names the footprint holding a point; ``clear`` says whether a point keeps a clearance
from every wall; ``reach`` moves a blocked point the way a person would walk out: along
the line towards the nearest street until the point is clear of every wall (so a point
inside a building ends on the building's side that faces its nearest road), else the
street point itself, else the nearest clear point found on rings around it.

All of it is deterministic: sorted inputs, fixed steps, no randomness. Nothing here
writes SA files; the footprints are kept in the map's model folder
(``story_blockers.json``) so the mission check can use them without reloading the map
data.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

__all__ = [
    "PERSON_CLEAR_M",
    "VEHICLE_CLEAR_M",
    "Blockers",
]

PERSON_CLEAR_M = 1.5
"""A marker, a pickup or a person stands at least this far from every wall."""
VEHICLE_CLEAR_M = 3.5
"""A car or van made at a point keeps this far from every wall (half a van's length
plus a margin)."""
STEP_M = 1.0
RING_STEPS_M = tuple(float(r) for r in range(2, 62, 2))
RING_DIRECTIONS = 16
STREET_SEARCH_M = 400.0
CELL_M = 50.0
FORMAT = 1

Point = tuple[float, float]


def _in_ring(x: float, y: float, ring: Sequence[Point]) -> bool:
    inside = False
    n = len(ring)
    for k in range(n):
        ax, ay = ring[k]
        bx, by = ring[(k + 1) % n]
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def _seg_dist(x: float, y: float, a: Point, b: Point) -> float:
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 <= 0.0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / length2))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


class Blockers:
    """Building footprints with a grid index (see the module docstring)."""

    def __init__(self, rings: Iterable[tuple[str, Sequence[Sequence[float]]]]) -> None:
        self.rings: list[tuple[str, tuple[Point, ...], tuple[float, float, float, float]]] = []
        for fid, ring in sorted(rings, key=lambda r: str(r[0])):
            pts = tuple((float(p[0]), float(p[1])) for p in ring)
            if len(pts) > 1 and pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) < 3:
                continue
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            self.rings.append((str(fid), pts, (min(xs), min(ys), max(xs), max(ys))))
        self.cells: dict[tuple[int, int], list[int]] = {}
        for k, (_, _, (x1, y1, x2, y2)) in enumerate(self.rings):
            for i in range(int(x1 // CELL_M), int(x2 // CELL_M) + 1):
                for j in range(int(y1 // CELL_M), int(y2 // CELL_M) + 1):
                    self.cells.setdefault((i, j), []).append(k)

    def __len__(self) -> int:
        return len(self.rings)

    @classmethod
    def of_buildings(cls, buildings: Iterable[Any]) -> Blockers:
        """From model buildings (``saearth.model.buildings.Building``: ``id``, ``outer``)."""
        return cls((str(b.id), b.outer) for b in buildings)

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "kind": "story_blockers",
            "about": "Building footprints (outer rings, map metres) mission points must "
            "stay out of (saearth.generate.story_reach).",
            "footprints": [
                [fid, [[round(x, 1), round(y, 1)] for x, y in pts]] for fid, pts, _ in self.rings
            ],
        }

    @classmethod
    def from_json(cls, doc: Mapping[str, Any]) -> Blockers:
        if doc.get("kind") != "story_blockers" or doc.get("format") != FORMAT:
            raise ValueError("not a story_blockers document of this format")
        return cls((str(f[0]), f[1]) for f in doc.get("footprints", ()))

    def _near(self, x: float, y: float, reach: float) -> list[int]:
        out: set[int] = set()
        for i in range(int((x - reach) // CELL_M), int((x + reach) // CELL_M) + 1):
            for j in range(int((y - reach) // CELL_M), int((y + reach) // CELL_M) + 1):
                out.update(self.cells.get((i, j), ()))
        return sorted(out)

    def inside(self, x: float, y: float) -> str | None:
        """The id of the footprint holding (x, y), or None."""
        for k in self._near(x, y, 0.0):
            fid, pts, (x1, y1, x2, y2) = self.rings[k]
            if x1 <= x <= x2 and y1 <= y <= y2 and _in_ring(x, y, pts):
                return fid
        return None

    def clear(self, x: float, y: float, clearance: float = PERSON_CLEAR_M) -> bool:
        """Outside every footprint and at least ``clearance`` from every wall."""
        for k in self._near(x, y, clearance):
            _, pts, (x1, y1, x2, y2) = self.rings[k]
            if not (
                x1 - clearance <= x <= x2 + clearance and y1 - clearance <= y <= y2 + clearance
            ):
                continue
            if _in_ring(x, y, pts):
                return False
            n = len(pts)
            if any(_seg_dist(x, y, pts[i], pts[(i + 1) % n]) < clearance for i in range(n)):
                return False
        return True

    def reach(
        self,
        x: float,
        y: float,
        street: Callable[[float, float], Point | None] | None = None,
        clearance: float = PERSON_CLEAR_M,
        also: Callable[[float, float], bool] | None = None,
    ) -> Point | None:
        """(x, y) when it is clear, else the nearest clear point on the way out (see the
        module docstring); ``street`` gives the nearest street point to a point (or
        None), ``also`` is a further test a point must pass. None: nothing clear within
        reach."""

        def ok(px: float, py: float) -> bool:
            return self.clear(px, py, clearance) and (also is None or also(px, py))

        if ok(x, y):
            return (x, y)
        target = street(x, y) if street is not None else None
        if target is not None:
            tx, ty = target
            length = math.hypot(tx - x, ty - y)
            steps = int(length // STEP_M)
            for k in range(1, steps + 1):
                t = k * STEP_M / length
                px, py = round(x + t * (tx - x), 1), round(y + t * (ty - y), 1)
                if ok(px, py):
                    return (px, py)
            if ok(round(tx, 1), round(ty, 1)):
                return (round(tx, 1), round(ty, 1))
        for r in RING_STEPS_M:
            for d in range(RING_DIRECTIONS):
                a = 2.0 * math.pi * d / RING_DIRECTIONS
                px, py = round(x + r * math.cos(a), 1), round(y + r * math.sin(a), 1)
                if ok(px, py):
                    return (px, py)
        return None
