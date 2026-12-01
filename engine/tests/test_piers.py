"""Piers over the water (docs/spikes/81, CO-4): decks only over water, at pier height
over the sea, piles to the bed and none on the shore, buildings on a deck stand on it."""

from __future__ import annotations

import numpy as np

from saearth.generate import piers
from saearth.generate.parking import SiteArea, SiteLine
from saearth.generate.water import SEA_LEVEL_M
from test_sea import run_sea

S, ORIGIN = 12.5, (-400.0, -400.0)


def area(fid: str, x0: float, y0: float, x1: float, y1: float) -> SiteArea:
    ring = np.array([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], dtype=np.float64)
    return SiteArea(fid, "pier", (ring,), (("man_made", "pier"),))


def line(fid: str, pts: list[tuple[float, float]], width: str | None) -> SiteLine:
    tags = (("man_made", "pier"),) + ((("width", width),) if width else ())
    return SiteLine(fid, "pier", np.array(pts, dtype=np.float64), tags)


def plan() -> tuple[piers.PierPlan, np.ndarray]:
    _, levels, _, cover = run_sea()
    p = piers.plan_piers(
        [area("osm:way/1", -20, 50, 20, 200)],
        [line("osm:way/2", [(100, 80), (100, 260)], "4")],
        levels,
    )
    return p, np.asarray(cover.grade.heights, dtype=np.float64)


def test_decks_only_over_the_water_at_pier_height() -> None:
    p, _ = plan()
    assert p.pier_count == 2 and p.rects
    assert all(r.z == SEA_LEVEL_M + piers.DECK_ABOVE_SEA_M for r in p.rects)
    # The sea starts at y = 100 in the scene: no deck south of it.
    assert min(r.y0 for r in p.rects) >= 98.0
    # The line pier is about its 4 m width.
    line_rects = [r for r in p.rects if r.x0 > 90]
    assert line_rects and all(3.0 <= r.x1 - r.x0 <= 6.0 for r in line_rects)


def test_meshes_have_collision_and_piles_reach_the_bed() -> None:
    p, h = plan()
    st = piers.pier_structures(p, h, S, ORIGIN)
    assert st.tiles and st.collision
    assert set(st.look_names) == set(piers.ROLES)
    z = np.concatenate([t.positions[:, 2] for t in st.tiles.values()])
    assert float(z.max()) == SEA_LEVEL_M + piers.DECK_ABOVE_SEA_M
    assert float(z.min()) < SEA_LEVEL_M - 1.0  # piles down to the carved bed


def test_a_building_on_a_deck_stands_on_it() -> None:
    p, _ = plan()
    floors = piers.building_floors(p, {"on_deck": (0.0, 150.0), "ashore": (0.0, 0.0)})
    assert floors == {"on_deck": SEA_LEVEL_M + piers.DECK_ABOVE_SEA_M}


def test_no_water_means_no_deck() -> None:
    _, levels, _, _ = run_sea()
    p = piers.plan_piers([area("osm:way/1", -300, -300, -250, -250)], [], levels)
    assert p.pier_count == 0 and not p.rects
