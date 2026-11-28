"""Stand-in looks of spike 28 (docs/spikes/28-town-draw-calls.md): the far crowns' flat
texture and the trees' lighting, the building masses' bay texture, street-tree crowns
and bridge parts on its plain point. Synthetic input only."""

from __future__ import annotations

import numpy as np
import pytest

from saearth.build.glue import lodtex
from saearth.writers.mesh import Material, MeshArrays, TriMesh


def test_leaf_mean_counts_opaque_pixels_only() -> None:
    img = np.zeros((4, 4, 4), dtype=np.uint8)
    img[:2] = (40, 120, 30, 255)
    img[2:] = (250, 250, 250, 0)
    assert lodtex.leaf_mean(img) == pytest.approx((40.0, 120.0, 30.0))
    img[..., 3] = 0
    assert lodtex.leaf_mean(img)[0] == pytest.approx(145.0)


def test_crown_texture_is_flat_and_crowns_are_lit_like_trees() -> None:
    tex = lodtex.canopy_texture((90.4, 110.6, 70.0))
    px = np.frombuffer(tex.pixels, dtype=np.uint8).reshape(-1, 4)
    assert (px == px[0]).all() and tuple(px[0][:3]) == (90, 111, 70)
    mesh = TriMesh([(0, 0, 0), (5, 0, 10), (0, 5, 10)], [(0, 1, 2)], colors=[(60, 70, 40, 255)] * 3)
    out = lodtex.textured_crowns(mesh)
    assert out.materials[0].ambient == lodtex.TREE_LIGHT == out.materials[0].diffuse
    assert out.materials[0].texture == lodtex.CANOPY_TEXTURE
    # The colours are the trees' prelit colours as given: no texture-mean make-up.
    assert (out.colors[:, :3] == (60, 70, 40)).all()


def test_masses_get_bays_on_walls_and_plain_roofs() -> None:
    wall = [(0.0, 0.0, 0.0), (9.0, 0.0, 0.0), (9.0, 0.0, 6.0), (0.0, 0.0, 6.0)]
    roof = [(0.0, 0.0, 6.0), (9.0, 0.0, 6.0), (9.0, 5.0, 6.0)]
    mesh = TriMesh(
        wall + roof,
        [(0, 1, 2), (0, 2, 3), (4, 5, 6)],
        colors=[(100, 90, 80, 255)] * 4 + [(60, 50, 40, 255)] * 3,
    )
    out = lodtex.stand_in_masses(mesh)
    assert [m.texture for m in out.material_list()] == [lodtex.BAYS_TEXTURE]
    uv = np.array(out.uvs).reshape(-1, 3, 2)
    col = np.array(out.colors).reshape(-1, 3, 4)
    # Wall: three bays along, two storeys up; colour raised by the texture's mean.
    assert np.ptp(uv[0, :, 0]) == pytest.approx(3.0) or np.ptp(uv[1, :, 0]) == pytest.approx(3.0)
    assert np.ptp(uv[0, :, 1]) == pytest.approx(2.0)
    assert col[0, 0, 0] == round(100 / lodtex.bays_mean())
    # Roof: the plain point, colour unchanged.
    assert np.allclose(uv[2], lodtex.PLAIN_UV) and col[2, 0, 0] == 60
    # The texture's plain point is white, its mean as computed.
    tex = lodtex.bays_texture()
    px = np.frombuffer(tex.pixels, dtype=np.uint8).reshape(tex.height, tex.width, 4)
    u, v = lodtex.PLAIN_UV
    assert px[int(v * tex.height), int(u * tex.width), 0] == 255
    assert px[..., 0].mean() / 255.0 == pytest.approx(lodtex.bays_mean(), abs=0.01)
    plain = lodtex.stand_in_masses(mesh, plain=True)
    assert np.allclose(np.array(plain.uvs), lodtex.PLAIN_UV)


def test_untextured_pieces_join_the_bays_material() -> None:
    arr = MeshArrays(
        np.arange(18, dtype=float).reshape(6, 3),
        np.array([[0, 1, 2], [3, 4, 5]]),
        np.array([0, 1]),
        (Material(), Material(texture=lodtex.BAYS_TEXTURE)),
        uvs=np.zeros((6, 2)),
        colors=np.full((6, 4), 90, dtype=np.uint8),
    )
    out = lodtex.plain_on_bays(arr)
    assert [m.texture for m in out.materials] == [lodtex.BAYS_TEXTURE]
    assert np.allclose(out.uvs[:3], lodtex.PLAIN_UV) and np.allclose(out.uvs[3:], 0.0)
    textured = MeshArrays(arr.positions, arr.triangles, np.array([0, 0]), (arr.materials[1],))
    assert lodtex.plain_on_bays(textured) is textured
