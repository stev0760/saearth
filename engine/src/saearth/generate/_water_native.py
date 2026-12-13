"""Which trap check core ``waterexit`` uses: the switch point.

The compiled module ``saearth_native`` (Rust, ``engine/native/src/water.rs``) is used
when it is installed, its ``WATER_API_VERSION`` is the one expected here and it gives
the Python reference's results on a fixed case; otherwise the numpy reference
``waterexit._trap_core_py``. Both give the same report, field for field (the gate is
``tests/test_native_water.py``), so the choice changes speed, never output.

``SAEARTH_NATIVE=0`` in the environment forces the Python path; it is read at each call.
"""

from __future__ import annotations

import importlib
import logging
import os
from types import ModuleType
from typing import TYPE_CHECKING, Any, Protocol, cast

import numpy as np
from numpy.typing import NDArray

if TYPE_CHECKING:
    from saearth.generate.waterexit import TrapReport, WaterField

WATER_API_VERSION = 1

_log = logging.getLogger(__name__)

F64 = NDArray[np.float64]
B = NDArray[np.bool_]

# (body, first cell, cells, shore edges, deepest cell) per trapped group
GroupRow = tuple[int, int, int, int, int]
# swim (u8 per cell), exits (u8 per cell), distance (f64 per cell, native order),
# the eight counts, the group rows
CoreResult = tuple[bytearray, bytearray, bytearray, tuple[int, ...], list[GroupRow]]


class NativeWater(Protocol):
    WATER_API_VERSION: int

    def trap_core(
        self,
        rows: int,
        cols: int,
        level: Any,
        g: Any,
        slope: Any,
        tops: Any,
        edge_rows: Any,
        edge_cols: Any,
        m: float,
        climb_m: float,
        walk_deg: float,
        reach_m: float,
        wade_m: float,
    ) -> CoreResult: ...


def _load() -> NativeWater | None:
    try:
        module: ModuleType = importlib.import_module("saearth_native")
    except ImportError:
        return None
    if getattr(module, "WATER_API_VERSION", None) != WATER_API_VERSION:
        return None  # built from other sources: its results are not vouched for
    checked = cast(NativeWater, module)
    if not _self_check(checked):
        _log.warning(
            "The compiled trap check (saearth_native) gives other results than the "
            "Python reference, so it looks stale or damaged; using the Python check. "
            "Rebuild it with: python tools/dev.py native"
        )
        return None
    return checked


def check_case() -> tuple[WaterField, F64, F64, F64, tuple[float, float]]:
    """A small fixed field that reaches every branch of the core: swimming and wading
    water, dry ground under a plane, banks too high, too steep and behind a wall, a body
    with no way out, trapped shore, the map edge, ties for the deepest cell."""
    from saearth.generate.waterexit import WaterField

    rows, cols = 23, 31
    rr, cc = np.mgrid[0:rows, 0:cols]
    level = np.where((rr * 7 + cc * 3) % 11 < 8, 10.0, np.nan)
    level[2:20, 3:28] = 10.0
    level[0, :] = np.nan
    g = 10.0 + np.sin(rr * 0.7) * 2.5 + np.cos(cc * 0.45) * 2.0 - 2.0
    g[5:17, 6:25] = 7.0 - ((rr[5:17, 6:25] + cc[5:17, 6:25]) % 3)
    g[11, :] = 8.6  # waded, not swum
    g[:, 15] = np.inf
    slope = (rr * 13 + cc * 29) % 60 + 0.5
    slope[3, :] = 35.0
    tops = np.full((rows, cols), -np.inf)
    tops[:, 26] = 12.0
    tops[4, 4] = np.nan
    field_ = WaterField(-31.0, -23.0, 2.0, level)
    return field_, g, slope.astype(np.float64), tops, (29.0, 8.0)


def _self_check(module: NativeWater) -> bool:
    """True when ``module`` gives the Python reference's report on ``check_case``, with
    and without walls and the edge. Run once, when the module is first chosen."""
    from saearth.generate import waterexit

    try:
        field_, g, slope, tops, edge = check_case()
        for t in (tops, None):
            for e in (edge, None):
                a = waterexit._trap_core_on(None, field_, g, slope, t, e)
                b = waterexit._trap_core_on(module, field_, g, slope, t, e)
                if not same_report(a, b):
                    return False
        return True
    except Exception:  # a broken build may fail in any way
        return False


def same_report(a: TrapReport, b: TrapReport) -> bool:
    """Field for field: scalars, the groups, and the arrays with their dtypes."""
    scalars = (
        "swim_cells",
        "shore_m",
        "exit_shore_m",
        "trapped_cells",
        "trapped_shore_m",
        "far_cells",
        "bodies",
        "bodies_without_exit",
        "groups",
    )
    if any(getattr(a, k) != getattr(b, k) for k in scalars):
        return False
    for k in ("distance", "exits", "swim"):
        x, y = getattr(a, k), getattr(b, k)
        if x.dtype != y.dtype or x.shape != y.shape:
            return False
        if not np.array_equal(x.view(np.uint8), y.view(np.uint8)):
            return False
    return True


def installed_native() -> NativeWater | None:
    """The native module when it is installed and current, whatever SAEARTH_NATIVE says."""
    return _NATIVE


def native() -> NativeWater | None:
    """The native module the check should use now, or None for the Python core."""
    if os.environ.get("SAEARTH_NATIVE", "").strip() == "0":
        return None
    return _NATIVE


def trap_core(
    module: NativeWater,
    field_: WaterField,
    g: F64,
    slope: F64,
    tops: F64 | None,
    *,
    climb_m: float,
    walk_deg: float,
    reach_m: float,
    wade_m: float,
    at_edge_rows: B | None,
    at_edge_cols: B | None,
) -> TrapReport:
    """``waterexit._trap_core_py`` by the compiled module."""
    from saearth.generate.waterexit import _assemble

    rows, cols = field_.level.shape

    def f64(a: F64) -> F64:
        return np.ascontiguousarray(a, dtype=np.float64)

    def u8(a: B | None) -> NDArray[np.uint8] | None:
        return None if a is None else np.ascontiguousarray(a, dtype=np.uint8)

    swim_b, exits_b, dist_b, counts, group_rows = module.trap_core(
        rows,
        cols,
        f64(field_.level),
        f64(g),
        f64(slope),
        None if tops is None else f64(tops),
        u8(at_edge_rows),
        u8(at_edge_cols),
        float(field_.m),
        float(climb_m),
        float(walk_deg),
        float(reach_m),
        float(wade_m),
    )
    swim = np.frombuffer(swim_b, dtype=np.bool_).reshape(rows, cols)
    exits = np.frombuffer(exits_b, dtype=np.bool_).reshape(rows, cols)
    dist = np.frombuffer(dist_b, dtype=np.float64).reshape(rows, cols)
    c = tuple(int(v) for v in counts)
    return _assemble(
        field_,
        dist=dist,
        exits=exits,
        swim=swim,
        counts=(c[0], c[1], c[2], c[3], c[4], c[5], c[6], c[7]),
        group_rows=group_rows,
    )


_NATIVE: NativeWater | None = None
_NATIVE = _load()
