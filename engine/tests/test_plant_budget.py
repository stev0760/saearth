"""Plant slots, slivers and the map's procobj.dat (saearth.generate.plantbudget)."""

from __future__ import annotations

import math

import numpy as np

from saearth.generate import plantbudget as pb


def test_disc_count_matches_brute_force() -> None:
    rng = np.random.default_rng(3)
    mask = rng.random((40, 37)) < 0.6
    spacing, radius = 12.5, 50.0
    got = pb.disc_count(mask, spacing, radius)
    rows, cols = mask.shape
    for r in (0, 5, 20, 39):
        for c in (0, 7, 18, 36):
            want = 0
            for rr in range(rows):
                for cc in range(cols):
                    if mask[rr, cc] and math.hypot(rr - r, cc - c) * spacing <= radius + 1e-9:
                        want += 1
            assert got[r, c] == want


def test_budget_keeps_every_disc_near_the_budget_and_is_deterministic() -> None:
    ids = np.full((160, 160), 10, dtype=np.uint8)  # all GRASS_MEDIUM_LUSH
    ids[:, :20] = 1  # some tarmac
    ids[70:75, 70:75] = 35  # a rock outcrop
    a = pb.apply_budget(ids, 12.5)
    b = pb.apply_budget(ids, 12.5)
    assert np.array_equal(a.ids, b.ids)
    assert a.before_max > 380
    assert a.after_max <= pb.BUDGET * 1.25
    assert a.after_max < pb.SLOTS
    # Thinned cells take the grass twin; tarmac untouched; rock got its clutter surface.
    assert set(np.unique(a.ids[:, 20:]).tolist()) <= {10, pb.MEADOW, pb.P_MOUNTAIN, 35}
    assert (a.ids[:, :20] == 1).all()
    assert a.ids[72, 72] in (pb.P_MOUNTAIN, pb.TWIN[pb.P_MOUNTAIN])
    assert a.cluttered == 25
    faces = a.tile_materials(0, 0, 4)
    assert len(faces) == 2 * 16 and faces[0] == faces[1]


def test_sparse_grass_is_left_alone() -> None:
    ids = np.full((80, 80), 1, dtype=np.uint8)
    ids[::4, ::4] = 9
    out = pb.apply_budget(ids, 12.5, clutter=False)
    assert out.thinned == 0
    assert np.array_equal(out.ids, ids)


def test_slivers_on_scatter_surfaces_take_their_twin() -> None:
    pos = np.array([[0, 0, 0], [10, 0, 0], [0, 10, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
    tri = np.array([[0, 1, 2], [0, 3, 4], [0, 3, 4]])
    assert pb.sliver_ids([11, 11, 1], pos, tri) == [11, pb.MEADOW, 1]


def test_procobj_replaces_the_rows_of_our_surfaces_only() -> None:
    stock = "\n".join(
        [
            "# header",
            "P_SAND\t\tsand_combush02\t12.0\t60.0\t0\t360\t1\t1\t1\t1\t0\t0\t1\t0",
            "P_FORESTSTUMPS\tCedar1_PO\t30.0\t50.0\t0\t360\t1\t1\t1\t1\t-0.1\t-0.1\t0\t0",
            "P_FORESTSTUMPS\tAsh_PO\t30.0\t50.0\t0\t360\t1\t1\t1\t1\t-0.1\t-0.1\t0\t0",
            "P_MOUNTAIN\tsand_combush1\t21.0\t50.0\t0\t360\t1\t1\t1\t1\t-0.3\t-0.3\t1\t0",
            "P_WASTEGROUND\tp_rubble\t4.0\t50.0\t0\t360\t0.1\t2\t0.1\t2\t0\t0\t1\t0",
        ]
    )
    text, rows = pb.procobj_text(stock)
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("#")]
    assert rows == len(lines) == 2 + sum(len(v) for v in pb.PROCOBJ_ROWS.values())
    assert not any("_PO" in ln or "sand_combush1" in ln for ln in lines)
    assert any(ln.startswith("P_SAND") for ln in lines)
    assert any(ln.startswith("P_WASTEGROUND") for ln in lines)
    for ln in lines:
        assert len(ln.split()) == 14
    # Only static models of the stock procobj.ide, nothing climate-specific.
    assert not {m for m in pb.PROCOBJ_MODELS if "_po" in m or "sand_" in m or "cact" in m}
    assert text.endswith("\r\n")
