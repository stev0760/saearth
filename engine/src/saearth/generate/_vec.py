"""Small vector helpers with the same numbers as numpy's general functions, without
their overhead on the tiny arrays the mesh builders call them with millions of times
(docs/spikes/70: np.cross on 3-vectors was 8 % of a profiled build)."""

from __future__ import annotations

from typing import Any

import numpy as np


def cross3(a: Any, b: Any) -> Any:
    """``np.cross(a, b)``. For two float64 3-vectors it computes a1*b2 - a2*b1,
    a2*b0 - a0*b2, a0*b1 - a1*b0 in double precision, as np.cross does, so the result
    is the same to the bit; anything else goes to np.cross itself."""
    if (
        isinstance(a, np.ndarray)
        and isinstance(b, np.ndarray)
        and a.dtype == np.float64
        and b.dtype == np.float64
    ):
        if a.shape == (3,) and b.shape == (3,):
            a0, a1, a2 = a.tolist()
            b0, b1, b2 = b.tolist()
            return np.array([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0])
        if a.ndim == 2 and a.shape == b.shape and a.shape[1] == 3:
            a0, a1, a2 = a[:, 0], a[:, 1], a[:, 2]
            b0, b1, b2 = b[:, 0], b[:, 1], b[:, 2]
            return np.stack([a1 * b2 - a2 * b1, a2 * b0 - a0 * b2, a0 * b1 - a1 * b0], axis=1)
    return np.cross(a, b)


clip: Any = np._core.umath.clip  # type: ignore[attr-defined]
"""``np.clip`` without its Python wrappers: ``np.clip(a, lo, hi)`` with both bounds
given calls this ufunc (``numpy._core._methods._clip``), so the numbers are the same
(NaN and signed zeros included); its overhead was most of the cost on the small
arrays the streetscape and the segment index clip hundreds of thousands of times."""
