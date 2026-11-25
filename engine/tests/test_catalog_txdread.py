"""TXD reader: round trips through the writer on synthetic images (no game files)."""

from __future__ import annotations

import numpy as np
import pytest
from rwfury import Txd

from saearth.catalog.txdread import TxdError, decode_rgba, mean_colour, read_txd
from saearth.writers.txd import EncodedTexture, Texture, build_txd


def noise(w: int, h: int, seed: int, alpha: bool = False) -> bytes:
    rng = np.random.default_rng(seed)
    px = rng.integers(0, 256, size=(h, w, 4), dtype=np.uint8)
    if not alpha:
        px[..., 3] = 255
    return px.tobytes()


def two_colour(w: int, h: int) -> bytes:
    y, x = np.mgrid[0:h, 0:w]
    a = np.array([255, 0, 255, 255], np.uint8)
    b = np.array([0, 255, 0, 255], np.uint8)
    px = np.where(((x * 3 + y * 5) % 7 < 3)[..., None], a, b)
    return px.astype(np.uint8).tobytes()


@pytest.mark.parametrize("alpha", [False, True])
def test_uncompressed_round_trip_exact(alpha: bool) -> None:
    pixels = noise(16, 8, 1, alpha)
    tex = Texture("plain", 16, 8, pixels, has_alpha=alpha, compression="none")
    (back,) = read_txd(build_txd([tex]))
    assert (back.name, back.width, back.height) == ("plain", 16, 8)
    assert len(back.levels) == 5
    got = decode_rgba(back, 0)
    want = np.frombuffer(pixels, np.uint8).reshape(8, 16, 4).copy()
    if not alpha:
        want[..., 3] = 255
    assert np.array_equal(got, want)


@pytest.mark.parametrize(
    ("compression", "alpha"), [("dxt1", False), ("dxt1", True), ("dxt5", True)]
)
def test_dxt_two_colour_exact(compression: str, alpha: bool) -> None:
    pixels = two_colour(32, 16)
    tex = Texture("two", 32, 16, pixels, has_alpha=alpha, compression=compression)  # type: ignore[arg-type]
    (back,) = read_txd(build_txd([tex]))
    got = decode_rgba(back, 0)
    assert np.array_equal(got, np.frombuffer(pixels, np.uint8).reshape(16, 32, 4))


def test_rewrite_of_read_texture_is_byte_identical() -> None:
    texs = [
        Texture("b_noise", 64, 64, noise(64, 64, 2)),
        Texture("a_alpha", 32, 32, noise(32, 32, 3, True), has_alpha=True, compression="dxt5"),
        Texture("c_raw", 8, 8, noise(8, 8, 4), compression="none", address_u="mirror"),
    ]
    data = build_txd(texs)
    back = read_txd(data)
    assert [t.name for t in back] == ["a_alpha", "b_noise", "c_raw"]
    assert build_txd(back) == data
    assert back[2].filter_flags == 0x1206


def test_decode_agrees_with_rwfury() -> None:
    tex = Texture("grad", 64, 32, noise(64, 32, 5))
    data = build_txd([tex])
    (ours,) = read_txd(data)
    theirs = Txd.from_bytes(data).textures[0]
    mips, _ = theirs.to_rgba()
    ref = np.frombuffer(mips[0], np.uint8).reshape(32, 64, 4).astype(int)
    # rwfury expands 565 with x * 255 // 31, Direct3D replicates bits: at most 8 apart.
    assert np.abs(decode_rgba(ours, 0).astype(int) - ref).max() <= 8
    for level in range(len(ours.levels)):
        h, w, _ = decode_rgba(ours, level).shape
        assert (w, h) == (max(1, 64 >> level), max(1, 32 >> level))


def test_renamed_and_addressing() -> None:
    (back,) = read_txd(build_txd([Texture("one", 8, 8, noise(8, 8, 6))]))
    other = back.renamed("two").with_addressing("mirror", "wrap")
    assert other.name == "two" and other.levels == back.levels
    assert other.filter_flags == 0x1206
    (again,) = read_txd(build_txd([other]))
    assert again == other


def test_mean_colour() -> None:
    px = np.zeros((8, 8, 4), np.uint8)
    px[..., 0] = 200
    px[..., 1] = 100
    px[..., 3] = 255
    (back,) = read_txd(build_txd([Texture("m", 8, 8, px.tobytes(), compression="none")]))
    assert mean_colour(back) == pytest.approx((200.0, 100.0, 0.0))


def test_not_a_dictionary() -> None:
    with pytest.raises(TxdError):
        read_txd(b"\x10\x00\x00\x00" + bytes(20))


def test_encoded_texture_validation() -> None:
    with pytest.raises(ValueError):
        EncodedTexture("x", 4, 4, 0x200, 0, 16, 8, ())
