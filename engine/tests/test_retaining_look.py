"""Retaining faces of a road on a rock cut take the rock's look (docs/spikes/116)."""

from __future__ import annotations

import numpy as np

from saearth.build.glue import texturing
from saearth.generate import groundlook as gl
from saearth.generate import roadlook as rl
from saearth.generate._roadmesh import RoadTileMesh


def _tex() -> texturing.Texturing:
    looks = gl.LookSet(
        ("grass_field", "rock"),
        np.array([[90.0, 120.0, 60.0], [110.0, 100.0, 90.0]]),
        np.array([10.0, 8.0]),
    )
    # Two cells of 12.5 m: grass at x 0..12.5, rock at 12.5..25.
    return texturing.Texturing(
        looks=looks,
        cell_looks=np.array([[0, 1]]),
        node_rgb=np.full((2, 3, 3), 100.0),
        shade=np.ones((2, 3)),
        cell_rgb=np.full((1, 2, 3), 100.0),
        ground_names={"grass_field": "tex_grass", "rock": "tex_rock"},
        road_names={"tarmac": "tex_tarmac", rl.SKIRT_LOOK: "tex_concrete"},
        road_look_names=("tarmac", rl.SKIRT_LOOK),
        spacing=12.5,
        origin=(0.0, 0.0),
    )


def _wall(x0: float, x1: float, look: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A vertical face 6 m tall along y = 6 from x0 to x1, as two triangles."""
    p = np.array([[x0, 6.0, 10.0], [x1, 6.0, 10.0], [x1, 6.0, 4.0], [x0, 6.0, 4.0]])
    return p, np.array([[0, 1, 2], [0, 2, 3]]), np.full(4, look, dtype=np.uint8)


def _part() -> RoadTileMesh:
    pa, ta, la = _wall(2.0, 8.0, 1)  # on grass
    pb, tb, lb = _wall(15.0, 21.0, 1)  # on the rock cell
    pos = np.vstack([pa, pb])
    tri = np.vstack([ta, tb + 4])
    return RoadTileMesh(
        0,
        pos,
        tri,
        np.full((8, 4), 128, dtype=np.uint8),
        np.zeros((8, 2)),
        looks=np.concatenate([la, lb]),
    )


def _face_textures(mesh) -> list[str]:  # type: ignore[no-untyped-def]
    return [mesh.materials[i].texture for i in mesh.face_materials]


def test_a_retaining_face_on_a_rock_cut_is_drawn_as_rock() -> None:
    mesh = texturing.road_mesh(_tex(), _part(), (0.0, 0.0, 0.0))
    faces = _face_textures(mesh)
    # Two faces on grass, two on rock, then their back faces in the same order.
    assert faces[:4] == ["tex_concrete", "tex_concrete", "tex_rock", "tex_rock"]
    assert faces[4:] == faces[:4]
    # The rock wall's texture runs up the wall (v from the height), not stretched.
    assert mesh.uvs is not None
    vs = {round(mesh.uvs[v][1], 6) for v in range(4, 8)}
    assert vs == {10.0 / 8.0, 4.0 / 8.0}


def test_deck_sides_stay_concrete() -> None:
    mesh = texturing.road_mesh(_tex(), _part(), (0.0, 0.0, 0.0), deck=True)
    assert set(_face_textures(mesh)) == {"tex_concrete"}
