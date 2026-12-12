"""Flat wall faces of a model (``generate.model_walls``): where a name board can sit
flat on a stock model. Synthetic meshes only."""

from __future__ import annotations

import numpy as np
import pytest
from numpy.typing import NDArray

from saearth.generate.model_walls import (
    WallFace,
    merge_parts,
    placed_face,
    wall_faces,
)

F64 = NDArray[np.float64]
Mesh = tuple[F64, NDArray[np.int64]]


def quad(
    p0: tuple[float, ...], p1: tuple[float, ...], p2: tuple[float, ...], p3: tuple[float, ...]
) -> Mesh:
    """Two triangles p0 p1 p2 p3 (counter-clockwise seen from where the normal looks)."""
    return np.array([p0, p1, p2, p3], dtype=np.float64), np.array([[0, 1, 2], [0, 2, 3]])


def join(*meshes: Mesh) -> Mesh:
    pos, tri, _ = merge_parts([(p, t, 0.0, 0.0, 0.0, 0.0) for p, t in meshes])
    return pos, tri


def wall(x0: float, y0: float, x1: float, y1: float, z0: float, z1: float) -> Mesh:
    """A wall from (x0, y0) to (x1, y1) that looks to the right of that direction."""
    return quad((x0, y0, z0), (x1, y1, z0), (x1, y1, z1), (x0, y0, z1))


def box(w: float = 10.0, d: float = 16.0, h: float = 6.0) -> Mesh:
    """A closed shed with its corner at the origin: outward walls and a flat roof."""
    return join(
        wall(0, 0, w, 0, 0, h),  # looks -y
        wall(w, 0, w, d, 0, h),  # looks +x
        wall(w, d, 0, d, 0, h),  # looks +y
        wall(0, d, 0, 0, 0, h),  # looks -x
        quad((0, 0, h), (w, 0, h), (w, d, h), (0, d, h)),
    )


def facing(faces: tuple[WallFace, ...], nx: float, ny: float) -> list[WallFace]:
    return [f for f in faces if f.normal == pytest.approx((nx, ny), abs=1e-6)]


def test_a_box_has_four_outward_faces_and_a_board_sits_on_the_wall_plane() -> None:
    faces = wall_faces(*box())
    assert len(faces) == 4
    assert [round(f.area_m2) for f in faces] == [96, 96, 60, 60]
    (east,) = facing(faces, 1.0, 0.0)
    assert east.length == pytest.approx(16.0) and east.height == pytest.approx(6.0)
    spot = east.fit(3.2, 0.8, low_z=2.5, prefer_t=0.0, prefer_z=3.0)
    assert spot is not None
    t, z = spot
    # Nearest the preferred end, with its margin, at the preferred height.
    assert t == pytest.approx(1.7, abs=0.051) and z == pytest.approx(3.0, abs=0.051)
    x, y = east.point(t)
    assert x == pytest.approx(10.0, abs=1e-9) and 0.0 < y < 16.0
    assert east.point(t, 0.11)[0] == pytest.approx(10.11)
    # Too large for any wall: no place.
    assert east.fit(17.0, 1.0, low_z=0.0, prefer_t=8.0, prefer_z=3.0) is None
    # Deterministic.
    again = wall_faces(*box())
    assert [(f.origin, f.normal) for f in again] == [(f.origin, f.normal) for f in faces]
    assert all(np.array_equal(a.free, b.free) for a, b in zip(again, faces, strict=True))


def test_a_door_opening_is_not_free_wall() -> None:
    # A front wall 10 m wide and 6 m high with a door opening 4 m wide, 4 m high in
    # the middle: three quads around the hole.
    front = join(
        wall(0, 0, 3, 0, 0, 6),
        wall(7, 0, 10, 0, 0, 6),
        wall(3, 0, 7, 0, 4, 6),
    )
    (face,) = wall_faces(*front)
    assert face.normal == pytest.approx((0.0, -1.0))
    # A 3.2 m board has no room beside the door; over it there is.
    low = face.fit(3.2, 0.8, low_z=2.5, prefer_t=5.0, prefer_z=3.0)
    assert low is not None and low[1] - 0.4 >= 4.0
    assert face.fit(3.2, 0.8, low_z=0.0, prefer_t=1.5, prefer_z=1.0, taken=[(0, 10, 4, 6)]) is None


def test_what_stands_in_front_of_a_wall_blocks_it() -> None:
    plain = wall(0, 0, 12, 0, 0, 5)
    # An awning from the wall outward between x = 2 and 10 at 3 m.
    awning = quad((2, 0, 3.0), (2, -1.5, 2.8), (10, -1.5, 2.8), (10, 0, 3.0))
    (face,) = wall_faces(*join(plain, awning))
    spot = face.fit(3.0, 0.75, low_z=2.0, prefer_t=6.0, prefer_z=3.0)
    assert spot is not None
    # Clear of the awning's band, above it.
    assert spot[1] - 0.375 >= 3.0
    # The opposite wall of a room stands in front of a face that looks inward.
    room = join(wall(0, 0, 0, 8, 0, 4), wall(6, 8, 6, 0, 0, 4))
    faces = wall_faces(*room)
    assert len(faces) == 2
    assert all(not f.free.any() for f in faces)


def test_a_panel_on_a_wall_is_not_a_wall_and_a_moving_part_is_never_one() -> None:
    main = wall(0, 0, 12, 0, 0, 6)
    # The model's own sign: 5 x 2 m, 0.15 m proud of the wall.
    panel = wall(3, -0.15, 8, -0.15, 3, 5)
    faces = wall_faces(*join(main, panel))
    assert len(faces) == 1 and faces[0].area_m2 == pytest.approx(72.0)
    spot = faces[0].fit(3.2, 0.8, low_z=2.5, prefer_t=5.5, prefer_z=4.0)
    assert spot is not None
    t, z = spot
    clear_side = t + 1.6 <= 3.0 or t - 1.6 >= 8.0
    clear_up = z + 0.4 <= 3.0 or z - 0.4 >= 5.0
    assert clear_side or clear_up
    # A garage door lying in the wall's plane: not wall, and no board on it.
    hole = join(wall(0, 0, 3, 0, 0, 6), wall(7, 0, 10, 0, 0, 6), wall(3, 0, 7, 0, 4, 6))
    door = wall(3, 0, 7, 0, 0, 4)
    pos, tri, of = merge_parts([(hole[0], hole[1], 0, 0, 0, 0), (door[0], door[1], 0, 0, 0, 0)])
    (with_door,) = wall_faces(pos, tri)
    assert with_door.fit(3.2, 0.8, low_z=2.5, prefer_t=5.0, prefer_z=3.0) == pytest.approx(
        (5.0, 3.0), abs=0.051
    )
    (shut,) = wall_faces(pos, tri, moving=(of == 1))
    spot = shut.fit(3.2, 0.8, low_z=2.5, prefer_t=5.0, prefer_z=3.0)
    assert spot is not None and spot[1] - 0.4 >= 4.0


def test_a_placed_face_turns_and_moves_with_its_model() -> None:
    (east,) = facing(wall_faces(*box()), 1.0, 0.0)
    world = placed_face(east, 100.0, 50.0, 20.0, 90.0)
    assert world.normal == pytest.approx((0.0, 1.0), abs=1e-9)
    assert world.z0 == pytest.approx(20.0)
    # The wall x = 10 of the model is now the line y = 60.
    assert world.point(4.0)[1] == pytest.approx(60.0)
    assert world.along_of(world.point(4.0)) == pytest.approx(4.0)
    assert np.array_equal(world.free, east.free)
