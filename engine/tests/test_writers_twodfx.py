"""2d effects and night colours in the DFF writer: write, read back, compare."""

from __future__ import annotations

import struct

import numpy as np
import pytest

from saearth.catalog.dffread import read_dff
from saearth.writers import twodfx as fx
from saearth.writers.dff import encode_dff
from saearth.writers.mesh import TriMesh


def _mesh() -> TriMesh:
    return TriMesh(
        positions=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.5), (0.0, 1.0, 0.5)],
        triangles=[(0, 1, 2), (0, 2, 3)],
        colors=[(100, 110, 120, 255), (90, 90, 90, 255), (200, 10, 10, 255), (5, 6, 7, 255)],
    )


def _effects() -> list[fx.Effect]:
    return [
        fx.Light((0.5, 0.5, 4.0)),
        fx.Light(
            (1.0, -2.0, 3.25),
            colour=(255, 255, 255, 200),
            corona_far_clip=60.0,
            point_light_range=12.0,
            corona_size=2.5,
            shadow_size=3.0,
            flash=1,
            reflection=True,
            shadow_multiplier=60,
            flags1=fx.LIGHT_AT_DAY | fx.LIGHT_AT_NIGHT,
            flags2=fx.LIGHT_CHECK_DIRECTION,
            direction=(0, -100, 0),
        ),
        fx.Particle((0.0, 0.0, 9.0), "smoke30m"),
        fx.RoadSign(
            (1234.5, -987.25, 41.0),
            (5.0, 2.5),
            (90.0, 0.0, 180.0),
            ("Lock_Haven_^", "Exit_12"),
            colour="white",
        ),
        fx.RoadSign(
            (0.0, 0.0, 0.0), (2.25, 1.125), (0.0, -90.0, -90.0), ("A", "B", "C", "D"), 8, "red"
        ),
    ]


def test_effects_round_trip() -> None:
    effects = _effects()
    body = fx.encode_effects(effects)
    sizes = [fx.LIGHT_SIZE, fx.LIGHT_SIZE, fx.PARTICLE_SIZE, fx.ROADSIGN_SIZE, fx.ROADSIGN_SIZE]
    assert len(body) == 4 + sum(20 + s for s in sizes)
    back = fx.decode_effects(body)
    assert back == effects


def test_light_layout_matches_the_stock_offsets() -> None:
    data = fx.Light((0, 0, 0), colour=(1, 2, 3, 4), flags1=0x60).data()
    assert len(data) == 80
    assert data[:4] == bytes([1, 2, 3, 4])
    assert struct.unpack_from("<f", data, 4)[0] == 100.0
    assert data[24] == 0x60
    assert data[25:49].rstrip(b"\x00") == b"coronastar"
    assert data[49:73].rstrip(b"\x00") == b"shad_exp"
    assert struct.unpack_from("<3b", data, 75) == (0, 0, 100)
    assert data[78:80] == b"\x00\x00"


def test_road_sign_flags_and_text_padding() -> None:
    sign = fx.RoadSign((0, 0, 0), (2.0, 1.0), (0, 0, 0), ("AB", "C", "D"), 8, "grey")
    data = sign.data()
    flags = struct.unpack_from("<H", data, 20)[0]
    assert flags & 3 == 3  # three lines
    assert (flags >> 2) & 3 == 3  # 8 characters
    assert (flags >> 4) & 3 == 2  # grey
    assert data[22:38] == b"AB" + b"_" * 14
    assert data[70:86] == b"\x00" * 16  # the unused fourth line
    four = fx.RoadSign((0, 0, 0), (2.0, 1.0), (0, 0, 0), ("1", "2", "3", "4")).data()
    assert struct.unpack_from("<H", four, 20)[0] & 3 == 0  # 0 means four lines


@pytest.mark.parametrize(
    "bad",
    [
        lambda: fx.RoadSign((0, 0, 0), (1, 1), (0, 0, 0), ("x" * 17,)).data(),
        lambda: fx.RoadSign((0, 0, 0), (1, 1), (0, 0, 0), ("café",)).data(),
        lambda: fx.RoadSign((0, 0, 0), (1, 1), (0, 0, 0), ("a b",)).data(),
        lambda: fx.RoadSign((0, 0, 0), (1, 1), (0, 0, 0), ()).data(),
        lambda: fx.RoadSign((0, 0, 0), (1, 1), (0, 0, 0), ("a",), chars_per_line=5).data(),
        lambda: fx.Light((0, 0, 0), colour=(256, 0, 0, 0)).data(),
        lambda: fx.Light((0, 0, 0), corona_texture="x" * 24).data(),
        lambda: fx.Particle((0, 0, 0), "").data(),
        lambda: fx.encode_effects([fx.Light((float("nan"), 0, 0))]),
    ],
)
def test_invalid_effects_are_refused(bad) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises((ValueError, UnicodeEncodeError)):
        bad()


def test_dff_with_night_colours_and_effects_reads_back() -> None:
    mesh = _mesh()
    night = np.array([[10, 11, 12, 255], [1, 2, 3, 255], [200, 150, 90, 255], [0, 0, 0, 255]])
    raw = encode_dff(mesh, model_name="night_test", night_colors=night, effects=_effects())
    g = read_dff(raw).geometries[0]
    assert g.has_night_colours and g.has_2dfx
    assert g.prelit is not None and g.night is not None
    assert mesh.colors is not None
    assert g.prelit.tolist() == [list(c) for c in mesh.colors]
    assert g.night.tolist() == night.tolist()
    assert fx.decode_effects(g.effects_raw) == _effects()
    # Stock order in the extension: bin mesh, night colours, 2dfx.
    i_bin = raw.find(struct.pack("<I", 0x50E))
    i_night = raw.find(struct.pack("<I", 0x253F2F9))
    i_fx = raw.find(struct.pack("<I", 0x253F2F8))
    assert 0 < i_bin < i_night < i_fx


def test_without_extras_the_bytes_are_unchanged() -> None:
    mesh = _mesh()
    assert encode_dff(mesh, model_name="plain") == encode_dff(
        mesh, model_name="plain", night_colors=None, effects=()
    )
    g = read_dff(encode_dff(mesh, model_name="plain")).geometries[0]
    assert not g.has_night_colours and not g.has_2dfx and g.night is None


def test_night_colours_need_one_per_vertex_and_day_colours() -> None:
    mesh = _mesh()
    with pytest.raises(ValueError):
        encode_dff(mesh, model_name="bad", night_colors=np.zeros((3, 4)))
    bare = TriMesh(positions=mesh.positions, triangles=mesh.triangles)
    with pytest.raises(ValueError):
        encode_dff(bare, model_name="bad", night_colors=np.zeros((4, 4)))
