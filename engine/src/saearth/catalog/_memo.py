"""One build's memo of catalogue work (``build.hash_once``): the install's hash and the
loaded catalogue, each made once per build. Outside a build there is none and every
call does its work again, so a changed install or catalogue is seen by the next build.
A context variable: threads started inside the build do not share it."""

from __future__ import annotations

import contextvars
from typing import Any

BUILD_MEMO: contextvars.ContextVar[dict[Any, Any] | None] = contextvars.ContextVar(
    "saearth_catalog_build_memo", default=None
)


def current() -> dict[Any, Any] | None:
    """The memo of the build running in this context, or None."""
    return BUILD_MEMO.get()
