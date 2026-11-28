"""A heartbeat for long loops: lets a build be stopped inside a stage.

Generation code calls ``beat()`` once per unit of work (a building, an edge, a tile). It
does nothing unless a build has set a hook (``hooked``); then the hook is called at most
every ``INTERVAL_S`` seconds. The hook may raise to stop the build. Only the timing of
the calls depends on the clock, never what is built (rule 8).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

INTERVAL_S = 1.0

_hook: Callable[[], None] | None = None
_last = 0.0


def beat() -> None:
    global _last
    if _hook is None:
        return
    now = time.monotonic()
    if now - _last >= INTERVAL_S:
        _last = now
        _hook()


@contextmanager
def hooked(hook: Callable[[], None]) -> Iterator[None]:
    """Call ``hook`` from ``beat()`` while the block runs (not re-entrant: the outer
    hook is restored after)."""
    global _hook, _last
    before = _hook
    _hook, _last = hook, time.monotonic()
    try:
        yield
    finally:
        _hook = before
