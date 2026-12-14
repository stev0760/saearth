"""``zones._rectangles`` on Python lists against the array rule it replaced (the same
boxes, in the same order)."""

from __future__ import annotations

import numpy as np

from saearth.generate import zones


def _rectangles_reference(labels: np.ndarray) -> list[tuple[int, int, int, int, int]]:
    """The cut as it was, cell by cell on the arrays."""
    n_rows, n_cols = labels.shape
    done = np.zeros(labels.shape, dtype=bool)
    out: list[tuple[int, int, int, int, int]] = []
    for r in range(n_rows):
        for c in range(n_cols):
            if done[r, c]:
                continue
            lab = labels[r, c]
            c1 = c
            while c1 + 1 < n_cols and not done[r, c1 + 1] and labels[r, c1 + 1] == lab:
                c1 += 1
            r1 = r
            while r1 + 1 < n_rows:
                seg = labels[r1 + 1, c : c1 + 1]
                if (seg == lab).all() and not done[r1 + 1, c : c1 + 1].any():
                    r1 += 1
                else:
                    break
            done[r : r1 + 1, c : c1 + 1] = True
            out.append((int(lab), r, c, r1, c1))
    return out


def test_rectangles_match_the_array_rule() -> None:
    rng = np.random.default_rng(3)
    for _ in range(60):
        rows, cols = (int(v) for v in rng.integers(1, 30, size=2))
        labels = rng.integers(-1, int(rng.integers(1, 5)), size=(rows, cols)).astype(np.int32)
        if rng.random() < 0.5:  # blocky patches, as zone grids are
            labels = np.repeat(np.repeat(labels[::3, ::3], 3, 0), 3, 1)[:rows, :cols].copy()
        assert zones._rectangles(labels) == _rectangles_reference(labels)
        assert zones._rectangles(labels.T) == _rectangles_reference(labels.T)
