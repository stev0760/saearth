#!/usr/bin/env python3
"""Time the DXT texture encoder: the Python reference against the native module.

    python tools/dev.py py tools/spikes/dxt_bench.py [--repeat 3]

Synthetic textures only (a smooth pattern plus seeded noise, no game files), at the
sizes a map build encodes: road textures of 512 x 512 and 256 x 256 (DXT1, opaque, full
mip chain; the models stage), road-sign faces of 128 x 128 and name boards of 256 x 64
(the script stage), and one DXT1-alpha and one DXT5 texture for the other modes.
Single textures go through the one-at-a-time calls; the batch is the same set the
road-texture TXD holds, through the call the TXD writer makes. Every native result is
checked against the Python bytes before it is timed. Prints the core count.
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from collections.abc import Callable

from saearth.writers import _txd_codec

Job = _txd_codec.Job


def texture(seed: int, w: int, h: int) -> bytes:
    rng = random.Random(seed)  # noqa: S311 - seeded test data, not security
    out = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            p = (y * w + x) * 4
            n = rng.randrange(-24, 25)
            out[p] = max(0, min(255, (x * 255) // w + n))
            out[p + 1] = max(0, min(255, (y * 255) // h + n))
            out[p + 2] = max(0, min(255, ((x ^ y) & 0xFF) // 2 + 60 + n))
            out[p + 3] = 255 if (x // 8 + y // 8) % 5 else rng.randrange(256)
    return bytes(out)


def best_of(repeat: int, fn: Callable[[], object]) -> float:
    times = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        times.append(time.perf_counter() - t0)
    return min(times)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--repeat", type=int, default=3, help="runs per timing (best kept)")
    args = parser.parse_args()
    native = _txd_codec.installed_native()
    if native is None:
        sys.exit("saearth_native is not built: run python tools/dev.py native")
    print(f"cores: {os.cpu_count()}")

    singles: list[tuple[str, Job]] = [
        ("512x512 dxt1 + mips", (texture(1, 512, 512), 512, 512, "dxt1", False, True)),
        ("256x256 dxt1 + mips", (texture(2, 256, 256), 256, 256, "dxt1", False, True)),
        ("128x128 dxt1 + mips", (texture(3, 128, 128), 128, 128, "dxt1", False, True)),
        ("256x64 dxt1 + mips", (texture(4, 256, 64), 256, 64, "dxt1", False, True)),
        ("256x256 dxt1 alpha + mips", (texture(5, 256, 256), 256, 256, "dxt1", True, True)),
        ("256x256 dxt5 + mips", (texture(6, 256, 256), 256, 256, "dxt5", True, True)),
    ]
    print(f"{'texture':28} {'python s':>9} {'native s':>9} {'speedup':>8}")
    for label, job in singles:
        want = _txd_codec.python_encode(job)
        assert native.encode_textures([job]) == [want], label
        py = best_of(args.repeat, lambda job=job: _txd_codec.python_encode(job))
        nat = best_of(args.repeat, lambda job=job: native.encode_textures([job]))
        print(f"{label:28} {py:9.3f} {nat:9.4f} {py / nat:7.0f}x")

    # A road TXD: 8 composed 512 x 512 and 16 plain 256 x 256 textures.
    batch: list[Job] = [
        (texture(100 + i, 512, 512), 512, 512, "dxt1", False, True) for i in range(8)
    ] + [(texture(200 + i, 256, 256), 256, 256, "dxt1", False, True) for i in range(16)]
    want_batch = [_txd_codec.python_encode(job) for job in batch]
    assert native.encode_textures(batch) == want_batch
    assert native.encode_textures(batch, threads=1) == want_batch
    py = best_of(1, lambda: [_txd_codec.python_encode(job) for job in batch])
    one = best_of(args.repeat, lambda: native.encode_textures(batch, threads=1))
    many = best_of(args.repeat, lambda: native.encode_textures(batch))
    print(f"batch of {len(batch)} (8 x 512, 16 x 256), dxt1 + mips:")
    print(f"  python, one core      {py:8.3f} s")
    print(f"  native, 1 thread      {one:8.4f} s  ({py / one:.0f}x)")
    print(f"  native, all cores     {many:8.4f} s  ({py / many:.0f}x)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
