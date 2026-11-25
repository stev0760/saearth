from __future__ import annotations

import struct
import zlib

import numpy as np
import pytest

from saearth.writers.png import encode_png


@pytest.mark.parametrize("channels", [3, 4])
def test_round_trip(channels: int) -> None:
    rng = np.random.default_rng(3)
    px = rng.integers(0, 256, size=(5, 7, channels), dtype=np.uint8)
    data = encode_png(px)
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat = 8, b""
    while pos < len(data):
        (n,) = struct.unpack(">I", data[pos : pos + 4])
        kind = data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + n]
        assert struct.unpack(">I", data[pos + 8 + n : pos + 12 + n])[0] == zlib.crc32(kind + body)
        if kind == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
            assert (w, h) == (7, 5)
        if kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw = np.frombuffer(zlib.decompress(idat), np.uint8).reshape(5, 1 + 7 * channels)
    assert (raw[:, 0] == 0).all()
    assert np.array_equal(raw[:, 1:].reshape(5, 7, channels), px)


def test_bad_shape() -> None:
    with pytest.raises(ValueError):
        encode_png(np.zeros((4, 4), np.uint8))
