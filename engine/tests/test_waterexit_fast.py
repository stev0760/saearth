"""The array versions of the trap check's labelling and distances give exactly what the
cell-by-cell versions they replaced gave (docs/spikes/81)."""

from __future__ import annotations

from collections import deque

import numpy as np

from saearth.generate import waterexit as we

STEPS = ((0, 1), (0, -1), (1, 0), (-1, 0))
STEPS8 = (*STEPS, (1, 1), (1, -1), (-1, 1), (-1, -1))


def old_label(mask: np.ndarray, diagonal: bool = False) -> tuple[np.ndarray, int]:
    steps = STEPS8 if diagonal else STEPS
    lab = np.full(mask.shape, -1, dtype=np.int64)
    rows, cols = mask.shape
    count = 0
    for r0, c0 in zip(*np.nonzero(mask), strict=True):
        if lab[r0, c0] >= 0:
            continue
        lab[r0, c0] = count
        queue = deque([(int(r0), int(c0))])
        while queue:
            r, c = queue.popleft()
            for dr, dc in steps:
                rr, cc = r + dr, c + dc
                if 0 <= rr < rows and 0 <= cc < cols and mask[rr, cc] and lab[rr, cc] < 0:
                    lab[rr, cc] = count
                    queue.append((rr, cc))
        count += 1
    return lab, count


def old_distances(exits: np.ndarray, wet: np.ndarray, m: float) -> np.ndarray:
    rows, cols = wet.shape
    dist = np.full((rows, cols), np.inf)
    queue: deque[tuple[int, int]] = deque()
    for r0, c0 in zip(*np.nonzero(exits), strict=True):
        dist[r0, c0] = 0.0
        queue.append((int(r0), int(c0)))
    while queue:
        r, c = queue.popleft()
        d = dist[r, c] + m
        for dr, dc in STEPS:
            rr, cc = r + dr, c + dc
            if 0 <= rr < rows and 0 <= cc < cols and wet[rr, cc] and dist[rr, cc] > d:
                dist[rr, cc] = d
                queue.append((rr, cc))
    return dist


def masks() -> list[np.ndarray]:
    rng = np.random.default_rng(81)
    out = [np.zeros((0, 0), dtype=bool), np.zeros((5, 7), dtype=bool), np.ones((6, 4), dtype=bool)]
    for shape, share in (((40, 55), 0.45), ((60, 30), 0.6), ((33, 71), 0.35), ((1, 50), 0.5)):
        out.append(rng.random(shape) < share)
    # A long snake and a ring with an island, as rivers and lakes are.
    snake = np.zeros((30, 30), dtype=bool)
    for r in range(0, 30, 4):
        snake[r, 1:29] = True
        snake[r : r + 4, 28 if (r // 4) % 2 == 0 else 1] = True
    out.append(snake)
    ring = np.ones((20, 20), dtype=bool)
    ring[6:14, 6:14] = False
    ring[9:11, 9:11] = True
    out.append(ring)
    return out


def test_labels_are_the_same() -> None:
    for mask in masks():
        for diagonal in (False, True):
            new, n_new = we._label(mask, diagonal)
            old, n_old = old_label(mask, diagonal)
            assert n_new == n_old
            assert np.array_equal(new, old)


def test_distances_are_the_same() -> None:
    rng = np.random.default_rng(34)
    for wet in masks():
        if wet.size == 0:
            continue
        exits = wet & (rng.random(wet.shape) < 0.03)
        for m in (2.0, 0.5):
            assert np.array_equal(we._distances(exits, wet, m), old_distances(exits, wet, m))
