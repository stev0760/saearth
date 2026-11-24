"""The single registry of engine functions.

An engine function is a plain function whose first parameter is the EngineContext and
whose remaining parameters and return value are JSON-compatible. The JSON-RPC server,
the CLI and the MCP server all call through this registry.
"""

from __future__ import annotations

import inspect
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


class EngineError(Exception):
    """An error meant to be shown to the caller as is."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _no_progress(fraction: float, message: str) -> None:
    del fraction, message


@dataclass(frozen=True)
class EngineContext:
    config: Config
    # Tags override-log entries with who made them, for example "ui" or "mcp:<client>".
    client: str = ""
    progress: ProgressCallback = field(default=_no_progress)

    @property
    def library(self) -> Library:
        return Library(self.config.library)

    def with_progress(self, progress: ProgressCallback) -> EngineContext:
        return EngineContext(self.config, self.client, progress)


@dataclass(frozen=True)
class EngineFunction:
    name: str
    fn: Callable[..., Any]
    description: str
    read_only: bool
    destructive: bool
    idempotent: bool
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
            raise EngineError(NOT_FOUND, str(exc)) from exc
        except RecipeError as exc:
            raise EngineError(INVALID_INPUT, str(exc)) from exc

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
                params={p.name: TypeAdapter(p.annotation) for p in parameters},
                signature=inspect.Signature(parameters, return_annotation=return_hint),
                annotations=annotations,
            )
        )
        return fn

    return decorate
