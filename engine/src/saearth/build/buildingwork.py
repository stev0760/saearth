"""The buildings stage's per-building meshes on all cores.

``saearth.generate.buildings.build_building_meshes`` works each building out on its own
(``_building_piece``: the building and a context shared by the whole call) and merges
the pieces in building-ID order. ``runner`` gives it a ``PieceRunner`` that makes the
pieces in worker processes (``saearth.build.workpool``): the context goes once to each
worker, the buildings go in consecutive runs, and the pieces come back in the order of
the buildings, so the merge and every byte after it are the same as in one process
(rule 8; docs/decisions/0018). With one worker (``SAEARTH_BUILD_WORKERS=1``), or with
few buildings to do (the second pass for high doors), the pieces are made in this
process.
"""

from __future__ import annotations

import functools
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from saearth.build import workpool
from saearth.generate import buildings as gbuildings
from saearth.model.buildings import Building

CONTEXT_FILE = "buildings-context.pickle"
"""The file (in the build's folder, beside the output) the workers read the context from."""

LEAST_IN_POOL = 200
"""Fewer buildings than this are done in this process: starting the workers would take
longer than the buildings."""

LEAST_IN_RUN = 16
"""The fewest buildings sent to a worker at once."""


def runner(scratch: Path, workers: int | None = None) -> gbuildings.PieceRunner:
    """The ``PieceRunner`` of a build: worker processes as ``workpool.worker_count``
    gives them (or ``workers``), the context file in ``scratch``."""
    return functools.partial(make_pieces, scratch=scratch, workers=workers)


def make_pieces(
    ctx: Any,
    items: Sequence[tuple[Building, bool]],
    *,
    scratch: Path,
    workers: int | None = None,
    least_in_pool: int = LEAST_IN_POOL,
) -> list[Any]:
    """``piece_batch(ctx, items)``, shared out among worker processes."""
    count = workpool.worker_count(len(items)) if workers is None else workers
    if count <= 1 or len(items) < least_in_pool:
        return gbuildings.piece_batch(ctx, items)
    runs = workpool.batches(items, count, least=LEAST_IN_RUN)
    done = workpool.map_ordered(
        gbuildings.piece_batch,
        ctx,
        runs,
        workers=min(count, len(runs)),
        context_file=scratch / CONTEXT_FILE,
        broken=lambda index, exc: RuntimeError(
            "a worker process of the buildings stage ended unexpectedly (at building "
            f"{runs[index][0][0].id}; out of memory, or stopped from outside); the build "
            f"stopped. {workpool.WORKERS_ENV}=1 builds the buildings in one process."
        ),
    )
    return [piece for run in done for piece in run]
