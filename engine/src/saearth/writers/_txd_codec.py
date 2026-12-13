"""Which DXT encoder the TXD writer uses: the switch point.

The compiled module ``saearth_native`` (Rust, ``engine/native/``) is used when it is
installed and its ``API_VERSION`` is the one expected here; otherwise the pure-Python
reference in ``_txd_dxt.py``. Both give the same bytes (the gate is
``tests/test_native_dxt.py``), so the choice changes speed, never output.

``SAEARTH_NATIVE=0`` in the environment forces the Python path; it is read at each call.
"""

from __future__ import annotations

import importlib
import logging
import os
from types import ModuleType
from typing import Protocol, cast

from . import _txd_dxt

NATIVE_API_VERSION = 1

_log = logging.getLogger(__name__)

# (pixels, width, height, compression "dxt1" or "dxt5", has_alpha, mipmaps)
Job = tuple[bytes, int, int, str, bool, bool]
Vec3 = tuple[float, float, float]


class NativeModule(Protocol):
    API_VERSION: int

    def downsample(self, pixels: bytes, width: int, height: int) -> bytes: ...
    def mip_chain(self, pixels: bytes, width: int, height: int) -> list[bytes]: ...
    def encode_dxt1(self, pixels: bytes, width: int, height: int, alpha: bool) -> bytes: ...
    def encode_dxt5(self, pixels: bytes, width: int, height: int) -> bytes: ...
    def encode_textures(self, jobs: list[Job], threads: int | None = None) -> list[list[bytes]]: ...
    def _pow_half(self, x: float) -> float: ...
    def _quantise(self, r: float, g: float, b: float) -> int: ...
    def _principal_endpoints(self, pts: list[tuple[int, int, int]]) -> tuple[Vec3, Vec3]: ...
    def _refit(
        self, pts: list[tuple[int, int, int]], idx: list[int], four: bool
    ) -> tuple[Vec3, Vec3] | None: ...


def _load() -> NativeModule | None:
    try:
        module: ModuleType = importlib.import_module("saearth_native")
    except ImportError:
        return None
    if getattr(module, "API_VERSION", None) != NATIVE_API_VERSION:
        return None  # built from other sources: its bytes are not vouched for
    checked = cast(NativeModule, module)
    if not _self_check(checked):
        _log.warning(
            "The compiled texture encoder (saearth_native) gives different bytes than the "
            "Python reference, so it looks stale or damaged; using the Python encoder. "
            "Rebuild it with: python tools/dev.py native"
        )
        return None
    return checked


def _check_jobs() -> list[Job]:
    """A few small fixed textures that reach every encoder path: DXT1, DXT1 with alpha
    and DXT5, with mipmaps and a size that is not a multiple of four."""
    jobs: list[Job] = []
    for width, height, compression, alpha in (
        (16, 8, "dxt1", False),
        (12, 12, "dxt1", True),
        (8, 16, "dxt5", True),
    ):
        pixels = bytearray()
        for y in range(height):
            for x in range(width):
                a = 255 if (not alpha or (x + y) % 5) else 0
                pixels += bytes(
                    ((x * 37 + y * 11) % 256, (x * y * 5 + 40) % 256, (x ^ y) * 13 % 256, a)
                )
        jobs.append((bytes(pixels), width, height, compression, alpha, True))
    return jobs


def _self_check(module: NativeModule) -> bool:
    """True when ``module`` encodes the fixed textures to the Python reference's bytes.

    Run once, when the module is first chosen: it catches a compiled module that is
    older or newer than the Python sources although its API_VERSION is the same.
    """
    jobs = _check_jobs()
    try:
        return module.encode_textures(jobs) == [python_encode(job) for job in jobs]
    except Exception:  # a broken build may fail in any way
        return False


def installed_native() -> NativeModule | None:
    """The native module when it is installed and current, whatever SAEARTH_NATIVE says."""
    return _NATIVE


def native() -> NativeModule | None:
    """The native module the writer should use now, or None for the Python encoder."""
    if os.environ.get("SAEARTH_NATIVE", "").strip() == "0":
        return None
    return _NATIVE


def backend() -> str:
    """'native' or 'python': the encoder ``encode_textures`` uses now."""
    return "python" if native() is None else "native"


def python_encode(job: Job) -> list[bytes]:
    """The stored levels of one compressed texture, by the Python reference encoder."""
    pixels, width, height, compression, has_alpha, mipmaps = job
    levels = _txd_dxt.mip_chain(pixels, width, height) if mipmaps else [pixels]
    dims = _txd_dxt.mip_dimensions(width, height)
    out = []
    for data, (w, h) in zip(levels, dims, strict=False):
        if compression == "dxt1":
            out.append(_txd_dxt.encode_dxt1(data, w, h, alpha=has_alpha))
        elif compression == "dxt5":
            out.append(_txd_dxt.encode_dxt5(data, w, h))
        else:
            raise ValueError(f"compression {compression!r} must be 'dxt1' or 'dxt5'")
    return out


def mip_chain(pixels: bytes, width: int, height: int) -> list[bytes]:
    """Level 0 and every box-filtered level down to 1 x 1."""
    module = native()
    if module is not None:
        return module.mip_chain(pixels, width, height)
    return _txd_dxt.mip_chain(pixels, width, height)


def encode_textures(jobs: list[Job]) -> list[list[bytes]]:
    """The stored levels of each compressed texture, in input order.

    With the native module the textures are encoded together across all cores.
    """
    module = native()
    if module is not None:
        return module.encode_textures(jobs)
    return [python_encode(job) for job in jobs]


_NATIVE = _load()
