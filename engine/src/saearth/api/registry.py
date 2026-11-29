"""The single registry of engine functions.

An engine function is a plain function whose first parameter is the EngineContext and
whose remaining parameters and return value are JSON-compatible. The JSON-RPC server,
the CLI and the MCP server all call through this registry.
"""

from __future__ import annotations

import inspect
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, get_type_hints

from pydantic import TypeAdapter, ValidationError

from saearth.config import Config
from saearth.library import Library, MapNotFoundError, RecipeError

ProgressCallback = Callable[[float, str], None]

# JSON-RPC 2.0 error codes, reused by every front door.
INVALID_PARAMS = -32602
METHOD_NOT_FOUND = -32601
NOT_FOUND = -32001
INVALID_INPUT = -32002
CANCELLED = -32800
"""The caller stopped the call (the code LSP uses for a cancelled request)."""


class EngineError(Exception):
    """An error meant to be shown to the caller as is.

    ``message`` says what went wrong. The optional parts are for people: ``why`` it
    happened and what they can do (``fix``), in plain words; ``detail`` is the
    technical text (shown behind a "details" disclosure); ``retryable`` says whether
    trying the same call again later can work (a busy server, for example). Front
    doors pass them on: JSON-RPC as the error's ``data``.
    """

    def __init__(
        self,
        code: int,
        message: str,
        *,
        why: str = "",
        fix: str = "",
        detail: str = "",
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.why = why
        self.fix = fix
        self.detail = detail
        self.retryable = retryable

    def data(self) -> dict[str, Any] | None:
        """The people-facing parts, or None when there are none."""
        out: dict[str, Any] = {
            k: v for k, v in (("why", self.why), ("fix", self.fix), ("detail", self.detail)) if v
        }
        if self.retryable:
            out["retryable"] = True
        return out or None


class Cancelled(EngineError):
    """The caller asked a running call to stop. Raised at the next progress report
    (or ``EngineContext.check_cancelled``), so a function stops at a point where its
    files are consistent."""

    def __init__(self) -> None:
        super().__init__(
            CANCELLED,
            "Stopped",
            why="You stopped it before it was finished.",
            fix="What was already finished is kept. Start it again to go on.",
        )


def _no_progress(fraction: float, message: str) -> None:
    del fraction, message


@dataclass(frozen=True)
class EngineContext:
    config: Config
    # Tags override-log entries with who made them, for example "ui" or "mcp:<client>".
    client: str = ""
    progress: ProgressCallback = field(default=_no_progress)
    # Set by a front door when the caller asks the running call to stop.
    stop: threading.Event | None = None

    @property
    def library(self) -> Library:
        # The folder chosen in the app's Setup wins over the default; see library_dir.
        from saearth.settings import library_dir

        return Library(library_dir(self.config)[0])

    def with_progress(
        self, progress: ProgressCallback, stop: threading.Event | None = None
    ) -> EngineContext:
        """A context that reports progress to ``progress``. When ``stop`` is given and
        gets set, the next progress report raises ``Cancelled``."""
        if stop is None:
            return EngineContext(self.config, self.client, progress, self.stop)

        def report(fraction: float, message: str) -> None:
            if stop.is_set():
                raise Cancelled()
            progress(fraction, message)

        return EngineContext(self.config, self.client, report, stop)

    def cancelled(self) -> bool:
        return self.stop is not None and self.stop.is_set()

    def check_cancelled(self) -> None:
        """Raise ``Cancelled`` if the caller asked to stop."""
        if self.cancelled():
            raise Cancelled()


@dataclass(frozen=True)
class EngineFunction:
    name: str
    fn: Callable[..., Any]
    description: str
    read_only: bool
    destructive: bool
    idempotent: bool
    open_world: bool
    """It talks to services on the internet (MCP's open-world hint)."""
    keeps_running: bool
    """Long work (a build, a download, a scan, an install) that carries on when the
    connection that started it closes: a sleeping computer or a reloaded app page must
    not throw it away. Only an explicit stop, or the engine shutting down, stops it."""
    # Parameter name -> validator, in declaration order, without the context.
    params: Mapping[str, TypeAdapter[Any]]
    signature: inspect.Signature
    annotations: Mapping[str, Any]

    def call(self, ctx: EngineContext, arguments: Mapping[str, Any] | None = None) -> Any:
        """Validate arguments against the type hints, then call the function."""
        arguments = dict(arguments or {})
        unknown = sorted(set(arguments) - set(self.params))
        if unknown:
            raise EngineError(INVALID_PARAMS, f"{self.name}: unknown parameter(s) {unknown}")
        validated: dict[str, Any] = {}
        for name, adapter in self.params.items():
            if name not in arguments:
                if self.signature.parameters[name].default is inspect.Parameter.empty:
                    raise EngineError(INVALID_PARAMS, f"{self.name}: missing parameter {name!r}")
                continue
            try:
                validated[name] = adapter.validate_python(arguments[name], strict=False)
            except ValidationError as exc:
                detail = exc.errors()[0]["msg"]
                raise EngineError(INVALID_PARAMS, f"{self.name}: {name}: {detail}") from exc
        try:
            return self.fn(ctx, **validated)
        except MapNotFoundError as exc:
            raise EngineError(
                NOT_FOUND,
                str(exc),
                why="The map is not in the library (it may have been removed or renamed).",
                fix="Pick a map from the library list.",
            ) from exc
        except RecipeError as exc:
            raise EngineError(
                INVALID_INPUT,
                str(exc),
                why="The map's settings are not valid.",
                fix="Check the values you entered.",
            ) from exc

    def bind(self, ctx: EngineContext) -> Callable[..., Any]:
        """A callable without the context parameter, with an honest signature so
        that tools which introspect it (the MCP SDK) see only the real parameters."""

        def bound(**kwargs: Any) -> Any:
            return self.call(ctx, kwargs)

        bound.__name__ = self.name
        bound.__qualname__ = self.name
        bound.__doc__ = self.description
        bound.__signature__ = self.signature  # type: ignore[attr-defined]
        bound.__annotations__ = dict(self.annotations)
        return bound


class Registry:
    def __init__(self) -> None:
        self._functions: dict[str, EngineFunction] = {}

    def add(self, function: EngineFunction) -> None:
        if function.name in self._functions:
            raise ValueError(f"engine function registered twice: {function.name}")
        self._functions[function.name] = function

    def get(self, name: str) -> EngineFunction:
        try:
            return self._functions[name]
        except KeyError:
            raise EngineError(METHOD_NOT_FOUND, f"unknown engine function: {name}") from None

    def names(self) -> list[str]:
        return sorted(self._functions)

    def all(self) -> list[EngineFunction]:
        return [self._functions[name] for name in self.names()]

    def call(
        self, ctx: EngineContext, name: str, arguments: Mapping[str, Any] | None = None
    ) -> Any:
        return self.get(name).call(ctx, arguments)


REGISTRY = Registry()


def engine_function(
    *,
    read_only: bool = False,
    destructive: bool = False,
    idempotent: bool = False,
    open_world: bool = False,
    keeps_running: bool = False,
    registry: Registry = REGISTRY,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Register a function. Its docstring becomes the description shown to callers."""
    if read_only and destructive:
        raise ValueError("a function cannot be both read-only and destructive")

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        hints = get_type_hints(fn)
        full = inspect.signature(fn)
        names = list(full.parameters)
        if not names or hints.get(names[0]) is not EngineContext:
            raise TypeError(f"{fn.__name__}: first parameter must be the EngineContext")
        parameters = [
            parameter.replace(annotation=hints[name], kind=inspect.Parameter.KEYWORD_ONLY)
            for name, parameter in list(full.parameters.items())[1:]
        ]
        return_hint = hints.get("return", Any)
        annotations = {p.name: p.annotation for p in parameters} | {"return": return_hint}
        registry.add(
            EngineFunction(
                name=fn.__name__,
                fn=fn,
                description=inspect.cleandoc(fn.__doc__ or ""),
                read_only=read_only,
                destructive=destructive,
                idempotent=idempotent or read_only,
                open_world=open_world,
                keeps_running=keeps_running,
                params={p.name: TypeAdapter(p.annotation) for p in parameters},
                signature=inspect.Signature(parameters, return_annotation=return_hint),
                annotations=annotations,
            )
        )
        return fn

    return decorate
