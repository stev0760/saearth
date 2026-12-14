"""The streetscape's kerb chains and door walks on all cores.

``saearth.generate.streetscape`` works out the sidewalks of a run of kerb chains
(``sidewalk_chains``) and the walks of a run of doors (``door_walk_run``) from a context
shared by all of them and the run alone, and folds the runs' results in their order.
The runners here share the runs out among worker processes (``saearth.build.workpool``):
the context goes once to each worker through a file in the build's folder, the runs go
in their order and come back in it, so the fold and every byte after it are the same as
in one process (rule 8; docs/decisions/0018). The workers open no file but the context
file. With one worker (``SAEARTH_BUILD_WORKERS=1``), or few items, the runs are made in
this process.
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from saearth.build import workpool

CHAINS_CONTEXT_FILE = "streetscape-chains-context.pickle"
DOORS_CONTEXT_FILE = "streetscape-doors-context.pickle"
"""The files (in the build's folder, beside the output) the workers read the context
from."""

LEAST_CHAINS = 64
LEAST_DOORS = 400
"""Fewer items than these are done in this process: starting the workers would take
longer than the work."""

MOST_WORKERS = 6
"""At most this many worker processes (fewer with ``SAEARTH_BUILD_WORKERS``): each holds
the ground, the road surfaces and the street indexes, about 0.3 GB on the Lock Haven
test map, and six keep the build's peak memory under the tiles stage's while the
longest kerb chains, not the worker count, bound the time."""

RUNS_PER_WORKER = 8
"""Runs per worker: the kerb chains differ much in length, so many short runs keep the
workers busy to the end."""


def chain_runner(scratch: Path, workers: int | None = None) -> Callable[..., list[Any]]:
    """The kerb chains' runner of a build (``streetscape.ChainRunner``)."""
    return functools.partial(
        run,
        scratch=scratch,
        name=CHAINS_CONTEXT_FILE,
        least=LEAST_CHAINS,
        workers=workers,
        what="kerb chain",
    )


def door_runner(scratch: Path, workers: int | None = None) -> Callable[..., list[Any]]:
    """The door walks' runner of a build (``streetscape.DoorRunner``)."""
    return functools.partial(
        run,
        scratch=scratch,
        name=DOORS_CONTEXT_FILE,
        least=LEAST_DOORS,
        workers=workers,
        what="door walk",
    )


def run(
    fn: Callable[[Any, Sequence[Any]], Any],
    ctx: Any,
    items: Sequence[Any],
    *,
    scratch: Path,
    name: str,
    least: int,
    what: str,
    workers: int | None = None,
) -> list[Any]:
    """``fn(ctx, run)`` for consecutive runs of ``items``, in their order: in worker
    processes, or as one run here."""
    count = min(workpool.worker_count(len(items)), MOST_WORKERS) if workers is None else workers
    if count <= 1 or len(items) < least:
        return [fn(ctx, items)]
    runs = workpool.batches(items, count, per_worker=RUNS_PER_WORKER)
    return workpool.map_ordered(
        fn,
        ctx,
        runs,
        workers=min(count, len(runs)),
        context_file=scratch / name,
        broken=lambda index, exc: RuntimeError(
            f"a worker process of the streetscape stage ended unexpectedly (at {what} run "
            f"{index}; out of memory, or stopped from outside); the build stopped. "
            f"{workpool.WORKERS_ENV}=1 builds the streetscape in one process."
        ),
    )
