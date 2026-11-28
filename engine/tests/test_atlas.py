"""The building atlas (docs/spikes/28-town-draw-calls.md): packing, page pixels, and
cutting tiled faces to their cells. Synthetic input only."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.generate.atlas import (
    ALIGN_PX,
    GUTTER_PX,
    apply_atlas,
    clip_to_cells,
    compose_page,
    page_fill,
    plan_atlas,
    repeats,
)
from saearth.writers.mesh import Material, MeshArrays, weld

SIZES = {f"t{i:02d}": (256, 256 if i % 3 else 512) for i in range(30)} | {
    "small": (64, 64),
    "wide": (512, 128),
}


def test_repeats_power_of_two() -> None:
    assert repeats(256, 256) == 1
    assert repeats(64, 256) == 4
    assert repeats(128, 200) == 2
    with pytest.raises(ValueError):
        repeats(0)


def test_packing_is_deterministic_and_cells_do_not_overlap() -> None:
    uses = {n: (i * 7) % 5 for i, n in enumerate(sorted(SIZES))}
    a = plan_atlas(SIZES, uses)
    b = plan_atlas(dict(reversed(list(SIZES.items()))), uses)
    assert a == b
    assert set(a.cells) == set(SIZES)
    for page, (pw, ph) in enumerate(a.page_sizes):
        assert pw & (pw - 1) == 0 and ph & (ph - 1) == 0 and pw <= 2048 and ph <= 2048
        rects = [
            (c.x, c.y, c.x + c.outer[0], c.y + c.outer[1])
            for c in a.cells.values()
            if c.page == page
        ]
        for i, r in enumerate(rects):
            assert r[0] % ALIGN_PX == 0 and r[1] % ALIGN_PX == 0
            assert r[2] <= pw and r[3] <= ph
            for s in rects[i + 1 :]:
                assert r[2] <= s[0] or s[2] <= r[0] or r[3] <= s[1] or s[3] <= r[1]
    assert all(0 < f <= 1 for f in page_fill(a))
    # The most used looks come first: on page 0.
    top = max(uses, key=lambda n: (uses[n], -sorted(SIZES).index(n)))
    assert a.cells[top].page == 0


def test_bad_sizes_refused() -> None:
    with pytest.raises(ValueError):
        plan_atlas({"x": (100, 64)})


def test_page_pixels_wrap_into_the_gutter() -> None:
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, size=(64, 128, 4), dtype=np.uint8)
    plan = plan_atlas({"a": (128, 64)}, min_px=1)
    page = compose_page(plan, 0, {"a": img})
    c = plan.cells["a"]
    x0, y0 = c.x + GUTTER_PX, c.y + GUTTER_PX
    assert np.array_equal(page[y0 : y0 + 64, x0 : x0 + 128, :3], img[..., :3])
    # The gutter holds the look's opposite edges (wrapped).
    assert np.array_equal(page[y0 - 1, x0 : x0 + 128, :3], img[63, :, :3])
    assert np.array_equal(page[y0 : y0 + 64, x0 - 1, :3], img[:, 127, :3])
    assert (page[..., 3] == 255).all()


def _area(pos: np.ndarray, tri: np.ndarray) -> float:
    a = pos[tri[:, 1]] - pos[tri[:, 0]]
    b = pos[tri[:, 2]] - pos[tri[:, 0]]
    return float(0.5 * np.linalg.norm(np.cross(a, b), axis=1).sum())


def test_clip_keeps_area_winding_and_cells() -> None:
    pos = np.array([[[0, 0, 0], [7, 0, 0], [0, 0, 5]]], dtype=float)
    uv = np.array([[[0.2, 0.1], [3.7, 0.1], [0.2, -2.4]]], dtype=float)
    col = np.full((1, 3, 4), 200.0)
    p, t, a, origin = clip_to_cells(pos, uv, col, np.array([1.0]), np.array([1.0]))
    assert (origin == 0).all()
    tri = np.arange(3 * len(p)).reshape(-1, 3)
    assert _area(p.reshape(-1, 3), tri) == pytest.approx(17.5)
    n0 = np.cross(pos[0, 1] - pos[0, 0], pos[0, 2] - pos[0, 0])
    for q in p:
        n = np.cross(q[1] - q[0], q[2] - q[0])
        assert n @ n0 >= -1e-9
    for q in t:
        cell = np.floor(q.mean(axis=0))
        assert (q >= cell - 1e-6).all() and (q <= cell + 1 + 1e-6).all()
    assert np.allclose(a, 200.0)


def test_apply_atlas_maps_only_atlased_faces_and_bounds_materials() -> None:
    # A wall of 3 bays by 2 storeys on look "door", a roof triangle on "roof" (kept).
    pos = np.array([[0, 0, 0], [9, 0, 0], [9, 0, 6], [0, 0, 6], [0, 1, 7], [9, 1, 7], [0, 5, 7]])
    uv = np.array([[0, 0], [3, 0], [3, -2], [0, -2], [0, 0], [4, 0], [0, 2.5]], dtype=float)
    tri = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6]])
    mesh = MeshArrays(
        pos,
        tri,
        np.array([0, 0, 1]),
        (Material(texture="door"), Material(texture="roof")),
        uvs=uv,
        colors=np.full((7, 4), 128, dtype=np.uint8),
    )
    plan = plan_atlas({"door": (256, 256), "door2": (256, 512)}, min_px=1)
    out = weld(apply_atlas(mesh, plan))
    names = [m.texture for m in out.materials]
    assert names == ["roof", "sae_a0"]
    assert _area(out.positions, out.triangles) == pytest.approx(_area(pos.astype(float), tri))
    on_page = out.face_materials == 1
    c = plan.cells["door"]
    pw, ph = plan.page_sizes[0]
    uvp = out.uvs[np.unique(out.triangles[on_page])]
    assert (uvp[:, 0] >= (c.x + GUTTER_PX) / pw - 1e-9).all()
    assert (uvp[:, 0] <= (c.x + GUTTER_PX + 256) / pw + 1e-9).all()
    assert (uvp[:, 1] >= (c.y + GUTTER_PX) / ph - 1e-9).all()
    # Six cells, a few triangles each; the kept face is untouched.
    assert 12 <= int(on_page.sum()) <= 40
    assert int((~on_page).sum()) == 1
    # Without atlased looks the mesh comes back as it was.
    plain = MeshArrays(pos, tri[2:], np.array([0]), (Material(texture="roof"),), uvs=uv)
    assert apply_atlas(plain, plan) is plain
