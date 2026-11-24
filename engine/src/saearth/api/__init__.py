"""Engine functions shared by every front door (UI, CLI, MCP).

Importing this package registers the functions. Front doors look them up in the
registry and must not carry logic of their own.
"""

from saearth.api import maps as _maps  # registers the library functions
from saearth.api.registry import (
    REGISTRY,
    EngineContext,
    EngineError,
    EngineFunction,
    ProgressCallback,
    engine_function,
)

del _maps

__all__ = [
    "REGISTRY",
    "EngineContext",
    "EngineError",
    "EngineFunction",
    "ProgressCallback",
    "engine_function",
]
