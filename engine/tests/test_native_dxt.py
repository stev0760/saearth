"""The gate for the native DXT encoder (``engine/native``, module ``saearth_native``).

The native encoder must give exactly the bytes of the Python reference
(``saearth.writers._txd_dxt``) for every input. These tests compare the two directly,
never through the switch in ``_txd_codec``, on synthetic data only (no game textures):
random textures of many sizes, flat colours, two-colour blocks, gradients, alpha edge
cases, and some hundreds of thousands of single blocks aimed at ties and rounding edges.

They skip when the native module is not built (``python tools/dev.py native``). The
tests at the end check the switch itself and run either way.
"""

from __future__ import annotations

import functools
import importlib
import math
import os
import random
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from rwfury import Txd

from saearth.writers import _txd_codec, _txd_dxt
from saearth.writers.txd import Texture, build_txd, write_txd

NATIVE = _txd_codec.installed_native()
needs_native = pytest.mark.skipif(
    NATIVE is None, reason="saearth_native is not built (python tools/dev.py native)"
)

# Adversarial single blocks: BLOCK_TEXTURES textures of 64 x 64 blocks each, every block
# encoded as DXT1, DXT1 with alpha and DXT5.
BLOCKS_PER_SIDE = 64
BLOCK_TEXTURES = 80  # 80 * 4096 = 327,680 blocks per mode


def native() -> _txd_codec.NativeModule:
    assert NATIVE is not None
    return NATIVE


# ---------------------------------------------------------------------------
# Synthetic data
# ---------------------------------------------------------------------------


def random_pixels(rng: random.Random, w: int, h: int, alpha: str) -> bytes:
    out = bytearray(rng.randbytes(w * h * 4))
    for i in range(3, len(out), 4):
        if alpha == "opaque":
            out[i] = 255
        elif alpha == "edge":
            out[i] = rng.choice((0, 1, 126, 127, 128, 129, 254, 255))
        elif alpha == "binary":
            out[i] = rng.choice((0, 255))
    return bytes(out)


def gradient(w: int, h: int) -> bytes:
    out = bytearray()
    for y in range(h):
        for x in range(w):
            out += bytes(
                (
                    x * 255 // max(1, w - 1),
                    y * 255 // max(1, h - 1),
                    (x + y) * 255 // max(1, w + h - 2),
                    255 - x * 255 // max(1, w - 1) // 2,
                )
            )
    return bytes(out)


def _edges(bits: int) -> list[int]:
    """Pixel values next to the 565 quantisation boundaries ((k - 0.5) * 255 / top)."""
    top = (1 << bits) - 1
    out = set()
    for k in range(1, top + 1):
        edge = (k - 0.5) * 255 / top
        for v in (math.floor(edge) - 1, math.floor(edge), math.ceil(edge), math.ceil(edge) + 1):
            if 0 <= v <= 255:
                out.add(v)
    return sorted(out)


EDGE5 = _edges(5)
EDGE6 = _edges(6)
EXP5 = [(v << 3) | (v >> 2) for v in range(32)]
EXP6 = [(v << 2) | (v >> 4) for v in range(64)]


def _clamp(v: int) -> int:
    return 0 if v < 0 else 255 if v > 255 else v


Colour = tuple[int, ...]


def _edge_colour(rng: random.Random) -> Colour:
    return rng.choice(EDGE5), rng.choice(EDGE6), rng.choice(EDGE5)


def _exp_colour(rng: random.Random) -> Colour:
    return EXP5[rng.randrange(32)], EXP6[rng.randrange(64)], EXP5[rng.randrange(32)]


def _mix(a: Colour, b: Colour, f: Callable[[int, int], int]) -> Colour:
    return tuple(f(x, y) for x, y in zip(a, b, strict=True))


def adversarial_colours(rng: random.Random) -> list[Colour]:
    """16 colours for one block, of a kind chosen to hit ties and rounding edges."""
    kind = rng.randrange(12)
    out: list[Colour] = []
    if kind == 0:  # flat, on a quantisation edge
        return [_edge_colour(rng)] * 16
    if kind == 1:  # two edge colours
        a, b = _edge_colour(rng), _edge_colour(rng)
        return [rng.choice((a, b)) for _ in range(16)]
    if kind == 2:  # the 4-colour palette of two expanded endpoints, some pixels jittered
        a, b = _exp_colour(rng), _exp_colour(rng)
        pal = [
            a,
            b,
            _mix(a, b, lambda x, y: (2 * x + y) // 3),
            _mix(a, b, lambda x, y: (x + 2 * y) // 3),
        ]
        for _ in range(16):
            c = rng.choice(pal)
            if rng.random() < 0.25:
                c = tuple(_clamp(v + rng.choice((-1, 1))) for v in c)
            out.append(c)
        return out
    if kind == 3:  # greys: equal variances in every channel
        base = rng.randrange(256)
        spread = rng.choice((1, 2, 8, 40))
        return [(v, v, v) for v in (_clamp(base + rng.randint(-spread, spread)) for _ in range(16))]
    if kind == 4:  # one outlier
        a, b = _edge_colour(rng), _edge_colour(rng)
        out = [a] * 16
        out[rng.randrange(16)] = b
        return out
    if kind == 5:  # tiny noise around one colour
        a = _edge_colour(rng)
        return [tuple(_clamp(v + rng.randint(-1, 1)) for v in a) for _ in range(16)]
    if kind == 6:  # mirrored pairs around a centre: ties between lo and hi projections
        centre = (rng.randrange(40, 216), rng.randrange(40, 216), rng.randrange(40, 216))
        for _ in range(8):
            d = (rng.randint(-40, 40), rng.randint(-40, 40), rng.randint(-40, 40))
            out.append(_mix(centre, d, lambda x, y: x + y))
            out.append(_mix(centre, d, lambda x, y: x - y))
        rng.shuffle(out)
        return out
    if kind == 7:  # midpoints between expanded palette entries (equidistant pixels)
        a, b = _exp_colour(rng), _exp_colour(rng)
        mid = _mix(a, b, lambda x, y: (x + y) // 2)
        return [rng.choice((a, b, mid)) for _ in range(16)]
    if kind == 8:  # one channel varies, the others fixed (zero covariance terms)
        a = _edge_colour(rng)
        ch = rng.randrange(3)
        for _ in range(16):
            v = rng.choice(EDGE6 if ch == 1 else EDGE5)
            out.append(tuple(v if i == ch else a[i] for i in range(3)))
        return out
    if kind == 9:  # a two-point line with both points used once, the rest in between
        a, b = _exp_colour(rng), _exp_colour(rng)
        out = [a, b]
        for _ in range(14):
            t = rng.choice((0.25, 0.5, 0.75, 1 / 3, 2 / 3))
            out.append(tuple(int(x + (y - x) * t) for x, y in zip(a, b, strict=True)))
        return out
    if kind == 10:  # clusters whose mean is exactly on a 565 rounding boundary
        return boundary_clusters(rng)
    return [(rng.randrange(256), rng.randrange(256), rng.randrange(256)) for _ in range(16)]


# Channel values whose pairwise mean v + 0.5 lies exactly on a rounding boundary of the
# 565 quantiser: x * 31 / 255 + 0.5 is an integer for x = 127.5, and x * 63 / 255 + 0.5
# for x = 42.5, 127.5 and 212.5. The least-squares refit returns such cluster means
# (up to the last bit), so these blocks test that the float steps happen in the same order.
HALF5 = (127,)
HALF6 = (42, 127, 212)


def boundary_clusters(rng: random.Random) -> list[Colour]:
    lo_r, lo_g, lo_b = rng.choice(HALF5), rng.choice(HALF6), rng.choice(HALF5)
    pair: list[Colour] = [(lo_r, lo_g, lo_b), (lo_r + 1, lo_g + 1, lo_b + 1)]
    if rng.random() < 0.5:  # only some channels on the boundary
        keep = rng.randrange(3)
        pair = [tuple(c[i] if i == keep else pair[0][i] for i in range(3)) for c in pair]
    size = rng.choice((2, 4, 6, 8, 10))
    cluster = [pair[i % 2] for i in range(size)]
    far = _exp_colour(rng) if rng.random() < 0.5 else _edge_colour(rng)
    rest: list[Colour] = [far] * (16 - size)
    if rng.random() < 0.5 and 16 - size >= 2:  # a third value between the two clusters
        rest[0] = _mix(far, pair[0], lambda x, y: (x + 2 * y) // 3)
    out = cluster + rest
    rng.shuffle(out)
    return out


def adversarial_alphas(rng: random.Random) -> list[int]:
    kind = rng.randrange(9)
    if kind == 0:
        return [255] * 16
    if kind == 1:
        return [0] * 16
    if kind == 2:  # around the DXT1 threshold
        return [rng.choice((126, 127, 128, 129)) for _ in range(16)]
    if kind == 3:  # 0 / 255 mixed with inner values (6-value mode candidates)
        inner = [rng.randrange(1, 255) for _ in range(rng.randint(1, 3))]
        return [rng.choice((0, 255, *inner)) for _ in range(16)]
    if kind == 4:  # two values
        a, b = rng.randrange(256), rng.randrange(256)
        return [rng.choice((a, b)) for _ in range(16)]
    if kind == 5:  # values halfway between 8-value palette entries
        lo, hi = sorted((rng.randrange(256), rng.randrange(256)))
        pal = [lo, hi] + [((7 - i) * hi + i * lo) // 7 for i in range(1, 7)]
        return [_clamp(rng.choice(pal) + rng.choice((-1, 0, 0, 1))) for _ in range(16)]
    if kind == 6:  # only 0 and 255
        return [rng.choice((0, 255)) for _ in range(16)]
    if kind == 7:  # near the ends
        return [rng.choice((0, 1, 2, 253, 254, 255)) for _ in range(16)]
    return [rng.randrange(256) for _ in range(16)]


def adversarial_texture(seed: int) -> bytes:
    """BLOCKS_PER_SIDE x BLOCKS_PER_SIDE adversarial blocks as one RGBA texture."""
    rng = random.Random(seed)
    side = BLOCKS_PER_SIDE * 4
    out = bytearray(side * side * 4)
    for by in range(BLOCKS_PER_SIDE):
        for bx in range(BLOCKS_PER_SIDE):
            colours = adversarial_colours(rng)
            alphas = adversarial_alphas(rng)
            for s in range(16):
                p = ((by * 4 + s // 4) * side + bx * 4 + s % 4) * 4
                out[p : p + 3] = bytes(colours[s])
                out[p + 3] = alphas[s]
    return bytes(out)


Encoder = Callable[[bytes, int, int], bytes]

PY_ENCODERS: dict[str, Encoder] = {
    "dxt1": functools.partial(_txd_dxt.encode_dxt1, alpha=False),
    "dxt1a": functools.partial(_txd_dxt.encode_dxt1, alpha=True),
    "dxt5": _txd_dxt.encode_dxt5,
}


def native_encoders() -> dict[str, Encoder]:
    n = native()
    return {
        "dxt1": lambda p, w, h: n.encode_dxt1(p, w, h, False),
        "dxt1a": lambda p, w, h: n.encode_dxt1(p, w, h, True),
        "dxt5": n.encode_dxt5,
    }


def first_mismatch(got: bytes, want: bytes, block: int) -> str:
    for i in range(0, max(len(got), len(want)), block):
        a, b = got[i : i + block], want[i : i + block]
        if a != b:
            return f"block {i // block}: native {a.hex()} python {b.hex()}"
    return "lengths differ"


# ---------------------------------------------------------------------------
# Byte equality
# ---------------------------------------------------------------------------

SIZES = [
    (1, 1),
    (2, 2),
    (1, 2),
    (2, 1),
    (3, 3),
    (4, 4),
    (5, 7),
    (7, 5),
    (8, 8),
    (1, 13),
    (13, 1),
    (6, 10),
    (16, 16),
    (17, 9),
    (32, 8),
    (8, 32),
    (30, 30),
    (64, 64),
    (128, 32),
]


@needs_native
@pytest.mark.parametrize("alpha", ["opaque", "uniform", "edge", "binary"])
def test_random_textures_equal(alpha: str) -> None:
    rng = random.Random(f"random-{alpha}")
    nat = native_encoders()
    count = 0
    for w, h in SIZES:
        for _ in range(6):
            px = random_pixels(rng, w, h, alpha)
            for mode, py in PY_ENCODERS.items():
                got, want = nat[mode](px, w, h), py(px, w, h)
                block = 16 if mode == "dxt5" else 8
                assert got == want, f"{mode} {w}x{h}: {first_mismatch(got, want, block)}"
            count += 1
    assert count == len(SIZES) * 6


@needs_native
@pytest.mark.parametrize(("w", "h"), [(256, 256), (64, 32), (16, 64), (4, 4), (1, 8), (8, 1)])
def test_mip_chains_equal(w: int, h: int) -> None:
    rng = random.Random(f"mips-{w}x{h}")
    nat = native()
    for alpha in ("uniform", "edge"):
        px = random_pixels(rng, w, h, alpha)
        chain = _txd_dxt.mip_chain(px, w, h)
        assert nat.mip_chain(px, w, h) == chain
        dims = _txd_dxt.mip_dimensions(w, h)
        for (lw, lh), level in zip(dims, chain, strict=True):
            if (lw, lh) != (1, 1):
                assert nat.downsample(level, lw, lh) == _txd_dxt.downsample(level, lw, lh)
            for mode, py in PY_ENCODERS.items():
                assert native_encoders()[mode](level, lw, lh) == py(level, lw, lh)


@needs_native
def test_downsample_odd_sizes_equal() -> None:
    rng = random.Random("odd")
    for w, h in [(3, 3), (5, 2), (2, 5), (7, 1), (1, 7), (9, 6), (3, 1), (1, 3)]:
        px = random_pixels(rng, w, h, "uniform")
        assert native().downsample(px, w, h) == _txd_dxt.downsample(px, w, h)


def _structured() -> list[tuple[str, int, int, bytes]]:
    out: list[tuple[str, int, int, bytes]] = []
    for c in [(0, 0, 0, 255), (255, 255, 255, 255), (120, 64, 200, 255), (8, 4, 8, 0)]:
        out.append((f"flat {c}", 8, 8, bytes(c) * 64))
    for r, g, b in [(EDGE5[i], EDGE6[i], EDGE5[-i - 1]) for i in range(0, len(EDGE5), 7)]:
        out.append((f"flat edge {r},{g},{b}", 4, 4, bytes((r, g, b, 200)) * 16))
    ca, cb = (255, 0, 255, 255), (0, 255, 0, 0)
    out.append(
        (
            "two colour",
            32,
            16,
            b"".join(
                bytes(ca if (x * 3 + y * 5) % 7 < 3 else cb) for y in range(16) for x in range(32)
            ),
        )
    )
    out.append(
        (
            "halves",
            32,
            32,
            b"".join(bytes(ca if x < 16 else cb) for _y in range(32) for x in range(32)),
        )
    )
    for w, h in [(256, 256), (64, 16), (13, 7), (4, 4)]:
        out.append((f"gradient {w}x{h}", w, h, gradient(w, h)))
    clear = bytes((10, 20, 30, 0)) * 64
    out.append(("fully transparent", 8, 8, clear))
    mixed = bytearray(gradient(16, 16))
    for i in range(3, len(mixed), 4):
        mixed[i] = (0, 127, 128, 255)[(i // 4) % 4]
    out.append(("mixed alpha", 16, 16, bytes(mixed)))
    return out


@needs_native
@pytest.mark.parametrize(("label", "w", "h", "px"), _structured())
def test_structured_textures_equal(label: str, w: int, h: int, px: bytes) -> None:
    nat = native_encoders()
    for mode, py in PY_ENCODERS.items():
        got, want = nat[mode](px, w, h), py(px, w, h)
        assert got == want, (
            f"{label} {mode}: {first_mismatch(got, want, 16 if mode == 'dxt5' else 8)}"
        )
    assert native().mip_chain(px, w, h) == _txd_dxt.mip_chain(px, w, h)


def _python_reference(seed: int) -> dict[str, bytes]:
    px = adversarial_texture(seed)
    side = BLOCKS_PER_SIDE * 4
    return {mode: enc(px, side, side) for mode, enc in PY_ENCODERS.items()}


@needs_native
def test_adversarial_blocks_equal() -> None:
    """327,680 seeded blocks per mode, each mode compared block by block. The Python side
    runs in worker processes (it is about 50 microseconds a block)."""
    seeds = list(range(BLOCK_TEXTURES))
    side = BLOCKS_PER_SIDE * 4
    nat = native_encoders()
    workers = max(1, min(os.cpu_count() or 1, 16))
    compared = 0
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for seed, want in zip(seeds, pool.map(_python_reference, seeds), strict=True):
            px = adversarial_texture(seed)
            for mode, ref in want.items():
                got = nat[mode](px, side, side)
                block = 16 if mode == "dxt5" else 8
                assert got == ref, f"seed {seed} {mode}: {first_mismatch(got, ref, block)}"
                compared += len(ref) // block
    assert compared == 3 * BLOCK_TEXTURES * BLOCKS_PER_SIDE**2


@needs_native
def test_pow_half_is_the_c_library_pow() -> None:
    """Python's ``x ** 0.5`` calls the C library's pow, which is not always sqrt; the
    encoder's norm must be the same double."""
    rng = random.Random("pow")
    differs = 0
    for _ in range(300_000):
        x = rng.uniform(1.0, 3.0)
        want = x**0.5
        differs += want != math.sqrt(x)
        assert native()._pow_half(x) == want, x
    for x in (0.0, 1.0, 2.0, 3.0, 1e-300, 5e-324, 1e300):
        assert native()._pow_half(x) == x**0.5
    # On a platform whose pow(x, 0.5) is always sqrt, there is nothing more to check.
    print(f"pow(x, 0.5) != sqrt(x) for {differs} of 300000 values")


FLOAT_BLOCKS = 120_000


def _hex(pair: Any) -> Any:
    return None if pair is None else tuple(tuple(v.hex() for v in e) for e in pair)


@needs_native
def test_float_steps_bit_equal() -> None:
    """The float endpoints before quantising, bit for bit: principal axis for every
    block, and the least-squares refit for the indices the encoder picks (4- and
    3-colour mode) and for random indices. Differences of one bit in the last place
    rarely change a 565 value, so the byte comparisons above can miss them; this cannot.
    """
    rng = random.Random("float-steps")
    nat = native()
    for n_block in range(FLOAT_BLOCKS):
        pts = adversarial_colours(rng)
        if n_block % 4 == 1:  # fewer points, as in partial and 1-bit-alpha blocks
            pts = pts[: rng.randint(1, 15)]
        pts3 = [(c[0], c[1], c[2]) for c in pts]
        want = _txd_dxt._principal_endpoints(pts3)
        assert _hex(nat._principal_endpoints(pts3)) == _hex(want), pts3
        for four in (True, False):
            q0, q1 = _txd_dxt._quantise(*want[0]), _txd_dxt._quantise(*want[1])
            idx, _err = _txd_dxt._assign(pts3, _txd_dxt._palette(q0, q1, four))
            weights = _txd_dxt._W4 if four else _txd_dxt._W3
            assert _hex(nat._refit(pts3, idx, four)) == _hex(_txd_dxt._refit(pts3, idx, weights)), (
                pts3,
                idx,
                four,
            )
        idx = [rng.randrange(4) for _ in pts3]
        assert _hex(nat._refit(pts3, idx, True)) == _hex(
            _txd_dxt._refit(pts3, idx, _txd_dxt._W4)
        ), (pts3, idx)


@needs_native
def test_quantise_equal_at_every_boundary() -> None:
    """The 565 quantiser on the doubles around every rounding boundary of the 5- and
    6-bit channels (2000 steps of one unit in the last place each way), and on random
    values including ones the clamp cuts off. ``x * 31.0 / 255.0`` and
    ``x * (31.0 / 255.0)`` disagree on a few of these doubles only, which block data
    almost never reaches; this test does."""
    nat = native()
    checked = 0
    for top in (31, 63):
        for k in range(1, top + 1):
            x = (k - 0.5) * 255 / top
            for _ in range(2000):
                x = math.nextafter(x, -math.inf)
            for _ in range(4000):
                assert nat._quantise(x, x, x) == _txd_dxt._quantise(x, x, x), x.hex()
                x = math.nextafter(x, math.inf)
                checked += 1
    rng = random.Random("quantise")
    for _ in range(200_000):
        r, g, b = rng.uniform(-50, 300), rng.uniform(-50, 300), rng.uniform(-50, 300)
        assert nat._quantise(r, g, b) == _txd_dxt._quantise(r, g, b), (r, g, b)
    assert checked == (31 + 63) * 4000


# ---------------------------------------------------------------------------
# Batch call
# ---------------------------------------------------------------------------


def _batch_jobs() -> list[_txd_codec.Job]:
    rng = random.Random("batch")
    jobs: list[_txd_codec.Job] = []
    for i, (w, h) in enumerate(
        [(4, 4), (8, 8), (16, 16), (64, 64), (256, 256), (128, 32), (4, 64)]
    ):
        for comp, alpha in (("dxt1", False), ("dxt1", True), ("dxt5", True)):
            px = random_pixels(rng, w, h, "edge" if i % 2 else "uniform")
            jobs.append((px, w, h, comp, alpha, (i + len(jobs)) % 3 != 0))
    return jobs


@needs_native
@pytest.mark.parametrize("threads", [1, 2, 8, None])
def test_batch_equals_one_at_a_time(threads: int | None) -> None:
    jobs = _batch_jobs()
    want = [_txd_codec.python_encode(job) for job in jobs]
    one_by_one = [native().encode_textures([job], threads=1)[0] for job in jobs]
    assert one_by_one == want
    assert native().encode_textures(jobs, threads=threads) == want
    assert native().encode_textures(list(reversed(jobs)), threads=threads) == want[::-1]
    assert native().encode_textures([], threads=threads) == []


@needs_native
def test_batch_rejects_bad_jobs() -> None:
    with pytest.raises(ValueError, match="texture 1"):
        native().encode_textures(
            [(bytes(64), 4, 4, "dxt1", False, True), (bytes(60), 4, 4, "dxt1", False, True)]
        )
    with pytest.raises(ValueError, match="compression"):
        native().encode_textures([(bytes(64), 4, 4, "dxt3", False, True)])


# ---------------------------------------------------------------------------
# Through the TXD writer
# ---------------------------------------------------------------------------


def _writer_textures() -> list[Texture]:
    rng = random.Random("writer")
    return [
        Texture("grad", 64, 64, gradient(64, 64)),
        Texture("noise_a", 32, 16, random_pixels(rng, 32, 16, "edge"), has_alpha=True),
        Texture(
            "noise5",
            16,
            64,
            random_pixels(rng, 16, 64, "uniform"),
            has_alpha=True,
            compression="dxt5",
        ),
        Texture("flat", 4, 4, bytes((1, 2, 3, 255)) * 16, mipmaps=False),
        Texture(
            "raw", 8, 8, random_pixels(rng, 8, 8, "uniform"), has_alpha=True, compression="none"
        ),
        Texture("odd", 13, 7, gradient(13, 7), compression="none", mipmaps=False),
    ]


@needs_native
def test_txd_round_trip_native_equals_python(tmp_path: Path, monkeypatch: Any) -> None:
    textures = _writer_textures()
    monkeypatch.setenv("SAEARTH_NATIVE", "0")
    assert _txd_codec.backend() == "python"
    write_txd(textures, tmp_path / "python.txd")
    monkeypatch.delenv("SAEARTH_NATIVE")
    assert _txd_codec.backend() == "native"
    write_txd(textures, tmp_path / "native.txd")
    want = (tmp_path / "python.txd").read_bytes()
    assert (tmp_path / "native.txd").read_bytes() == want
    got = Txd.from_file(str(tmp_path / "native.txd"))
    assert sorted(t.name for t in got.textures) == sorted(t.name for t in textures)


# ---------------------------------------------------------------------------
# The switch (these run with or without the native module)
# ---------------------------------------------------------------------------


def test_switch_forced_to_python(monkeypatch: Any) -> None:
    monkeypatch.setenv("SAEARTH_NATIVE", "0")
    assert _txd_codec.native() is None
    assert _txd_codec.backend() == "python"


def test_python_fallback_when_module_missing(monkeypatch: Any) -> None:
    monkeypatch.setattr(_txd_codec, "_NATIVE", None)
    monkeypatch.delenv("SAEARTH_NATIVE", raising=False)
    assert _txd_codec.backend() == "python"
    textures = _writer_textures()
    data = build_txd(textures)
    assert [t.name for t in Txd.from_bytes(data).textures] == [
        "flat",
        "grad",
        "noise5",
        "noise_a",
        "odd",
        "raw",
    ]


class _WrongModule:
    """Stands in for a stale build: right API_VERSION, other bytes."""

    API_VERSION = _txd_codec.NATIVE_API_VERSION

    def encode_textures(self, jobs: list[Any], threads: int | None = None) -> list[list[bytes]]:
        return [[b"\0" * 8] for _ in jobs]


def test_self_check_rejects_a_module_with_other_bytes(
    monkeypatch: Any, caplog: pytest.LogCaptureFixture
) -> None:
    assert not _txd_codec._self_check(_WrongModule())  # type: ignore[arg-type]
    monkeypatch.setattr(importlib, "import_module", lambda name: _WrongModule())
    with caplog.at_level("WARNING"):
        assert _txd_codec._load() is None
    assert "Python encoder" in caplog.text


def test_self_check_rejects_a_module_that_raises() -> None:
    class Broken(_WrongModule):
        def encode_textures(self, jobs: list[Any], threads: int | None = None) -> Any:
            raise RuntimeError("boom")

    assert not _txd_codec._self_check(Broken())  # type: ignore[arg-type]


@needs_native
def test_self_check_accepts_the_built_module() -> None:
    assert _txd_codec._self_check(native())
