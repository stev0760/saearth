"""``parking._site_rings`` measures only buildings whose box is near the node; the pick is
the one measuring every building gives."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np

from saearth.generate import parking
from saearth.generate._propfeatures import distance_to_rings, points_inside


def _reference(buildings: Any, x: float, y: float) -> list[Any]:
    best: Any = None
    for b in buildings:
        d = float(distance_to_rings(b.rings, np.array([x]), np.array([y]))[0])
        if points_inside(b.rings, np.array([x]), np.array([y]))[0]:
            d = 0.0
        if d <= 15.0 and (best is None or (d, b.id) < best[:2]):
            best = (d, b.id, b.rings)
    return list(best[2]) if best is not None else []


def test_site_rings_pick_the_same_building() -> None:
    rng = np.random.default_rng(21)
    buildings = []
    for i in range(150):
        cx, cy = rng.uniform(-300.0, 300.0, 2)
        w, h = rng.uniform(4.0, 40.0, 2)
        ring = np.array([[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h]])
        if i % 7 == 0:
            ring = np.round(ring)  # shared edges and ties
        buildings.append(SimpleNamespace(id=f"b{i:03d}", rings=(ring,)))
    buildings.append(SimpleNamespace(id="empty", rings=()))
    ctx: Any = SimpleNamespace(building_list=tuple(buildings))
    for _ in range(120):
        x, y = (float(v) for v in rng.uniform(-330.0, 330.0, 2))
        got = parking._site_rings(ctx, x, y)
        want = _reference(ctx.building_list, x, y)
        assert len(got) == len(want)
        assert all(a is b for a, b in zip(got, want, strict=True))
