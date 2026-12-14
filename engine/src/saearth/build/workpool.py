"""Worker processes for the parallel stages of a build (the tiles, the buildings).

A stage hands a pool a frozen context, the same for every piece of work, and its work
items. The context goes to each worker once, through a file (``start_worker``); each
item goes with its task and comes back as its result. The stage takes the results in
the order of its items, never in the order the workers finish them, so its output does
not depend on scheduling (rule 8; docs/decisions/0018).

Workers are spawned on every OS (``_platform.process_context``) and end when the build's
process ends (``end_with_parent``). While a result is awaited the build's heartbeat runs
its stop check (``wait``).
"""

from __future__ import annotations

import math
import multiprocessing
import multiprocessing.connection
import os
import pickle
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from typing import Any, TypeVar

from saearth import _platform, heartbeat

WORKERS_ENV = _platform.BUILD_WORKERS_ENV
"""The environment variable that sets the number of worker processes (1: no pool)."""

WAIT_S = 0.25
"""Seconds between stop checks while the next result is awaited."""

T = TypeVar("T")
R = TypeVar("R")

_CONTEXT: Any = None
_HAS_CONTEXT = False


def worker_count(count: int) -> int:
    """Worker processes for ``count`` items: ``SAEARTH_BUILD_WORKERS`` when set, else
    the machine's cores up to a cap (``_platform.build_workers``)."""
    return max(1, min(count, _platform.build_workers(os.environ)))


def start_worker(context_file: str) -> None:
    """A worker's start: end with the build's process, read the stage's context."""
    global _CONTEXT, _HAS_CONTEXT
    end_with_parent()
    with Path(context_file).open("rb") as handle:
        _CONTEXT = pickle.load(handle)
    _HAS_CONTEXT = True


def context() -> Any:
    """The context this worker was started with."""
    assert _HAS_CONTEXT, "worker started without its context"
    return _CONTEXT


def end_with_parent() -> None:
    """End this worker when the build's process ends (killed, or its app closed): a
    worker waits for work from it and would otherwise wait for ever."""
    parent = multiprocessing.parent_process()
    if parent is None:
        return
    sentinel = parent.sentinel

    def watch() -> None:
        multiprocessing.connection.wait([sentinel])
        os._exit(1)

    threading.Thread(target=watch, name="saearth-build-parent", daemon=True).start()


def wait[R](future: Future[R], broken: Callable[[BaseException], Exception]) -> R:
    """The future's result, running the build's stop check while it is awaited; a
    worker that died fails with ``broken(error)``."""
    while True:
        try:
            return future.result(timeout=WAIT_S)
        except TimeoutError:
            heartbeat.beat()
        except BrokenProcessPool as exc:
            raise broken(exc) from exc


def write_context(ctx: Any, path: Path) -> None:
    """The context as the workers read it. By file, not by pipe: a new worker reads its
    start-up data from a pipe, and a large write there holds up starting the next
    worker (and would wait forever on a worker that died before reading it)."""
    path.write_bytes(pickle.dumps(ctx, protocol=pickle.HIGHEST_PROTOCOL))


def batches[T](
    items: Sequence[T], workers: int, per_worker: int = 4, least: int = 1
) -> list[list[T]]:
    """``items`` cut into consecutive runs, about ``per_worker`` runs per worker and at
    least ``least`` items in each (the last may hold fewer)."""
    if not items:
        return []
    size = max(least, math.ceil(len(items) / (max(workers, 1) * per_worker)))
    return [list(items[i : i + size]) for i in range(0, len(items), size)]


def map_ordered[T, R](
    fn: Callable[[Any, T], R],
    ctx: Any,
    items: Sequence[T],
    *,
    workers: int,
    context_file: Path,
    broken: Callable[[int, BaseException], Exception],
) -> list[R]:
    """``[fn(ctx, item) for item in items]``, the items shared out among ``workers``
    worker processes; the first failing item in their order fails the call. ``fn`` must
    be a module-level function (workers import it). The context goes through
    ``context_file`` (removed after). ``broken(index, error)``: the error for a worker
    that died while item ``index`` was awaited. Stopping the build lets the running
    items finish and cancels the rest."""
    write_context(ctx, context_file)
    try:
        pool = ProcessPoolExecutor(
            max_workers=workers,
            mp_context=_platform.process_context(),
            initializer=start_worker,
            initargs=(str(context_file),),
        )
        try:
            futures = [pool.submit(_in_worker, fn, item) for item in items]
            out = []
            for index, future in enumerate(futures):
                out.append(wait(future, lambda exc, i=index: broken(i, exc)))  # type: ignore[misc]
            return out
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    finally:
        context_file.unlink(missing_ok=True)


def _in_worker[T, R](fn: Callable[[Any, T], R], item: T) -> R:
    return fn(context(), item)
