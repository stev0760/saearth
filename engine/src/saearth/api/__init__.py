"""Engine functions shared by every front door (UI, CLI, MCP).

Importing this package registers the functions. Front doors look them up in the
registry and must not carry logic of their own.
"""

from saearth.api import areas as _areas  # registers the area functions
from saearth.api import catalog as _catalog  # registers the catalogue functions
from saearth.api import findings as _findings  # registers the findings functions
from saearth.api import maps as _maps  # registers the library functions
from saearth.api import markers as _markers  # registers the map marker function
from saearth.api import services as _services  # registers the service-spot functions
from saearth.api import worldmap as _worldmap  # registers the map picture function
from saearth.api.registry import (
    REGISTRY,
    EngineContext,
    EngineError,
    EngineFunction,
    ProgressCallback,
    engine_function,
)

del _areas, _catalog, _findings, _maps, _markers, _services, _worldmap

__all__ = [
    "REGISTRY",
    "EngineContext",
    "EngineError",
    "EngineFunction",
    "ProgressCallback",
    "engine_function",
]
