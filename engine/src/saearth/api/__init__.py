"""Engine functions shared by every front door (UI, CLI, MCP).

Importing this package registers the functions. Front doors look them up in the
registry and must not carry logic of their own.
"""

from saearth.api import areas as _areas  # registers the area functions
from saearth.api import assistant as _assistant  # registers the assistant guide
from saearth.api import build as _build  # registers build, install and play
from saearth.api import catalog as _catalog  # registers the catalogue functions
from saearth.api import continuity as _continuity
from saearth.api import economy as _economy  # registers the money functions (spike 72)
from saearth.api import findings as _findings  # registers the findings functions
from saearth.api import gameplay as _gameplay  # registers the gameplay setup functions
from saearth.api import gangs as _gangs  # registers the gang territory functions
from saearth.api import groundmodel as _groundmodel  # registers the ground export
from saearth.api import houses as _houses  # registers the safe-house functions
from saearth.api import mapdata as _mapdata  # registers place search and data fetch
from saearth.api import mapedits as _mapedits  # registers building and road edits
from saearth.api import maps as _maps  # registers the library functions
from saearth.api import markers as _markers  # registers the map marker function
from saearth.api import pickups as _pickups  # registers the pickup functions
from saearth.api import pins as _pins  # registers the pinned-place functions
from saearth.api import polish as _polish  # registers boards, bulk building, prop edits
from saearth.api import services as _services  # registers the service-spot functions
from saearth.api import setup as _setup  # registers the first-run setup functions
from saearth.api import story as _story  # registers the mission document functions
from saearth.api import storygen as _storygen  # registers the story generator
from saearth.api import storyplaces as _storyplaces  # registers story places, contacts
from saearth.api import storyterrain as _storyterrain  # registers story terrain features
from saearth.api import weather as _weather  # registers the weather functions
from saearth.api import worldmap as _worldmap  # registers the map picture function
from saearth.api.registry import (
    REGISTRY,
    EngineContext,
    EngineError,
    EngineFunction,
    ProgressCallback,
    engine_function,
)

del _areas, _build, _catalog, _findings, _mapdata, _maps, _markers, _pickups, _services, _setup
del (
    _assistant,
    _gangs,
    _groundmodel,
    _houses,
    _mapedits,
    _pins,
    _polish,
    _story,
    _storyplaces,
    _weather,
    _worldmap,
)
del _storygen, _economy, _continuity, _gameplay, _storyterrain

__all__ = [
    "REGISTRY",
    "EngineContext",
    "EngineError",
    "EngineFunction",
    "ProgressCallback",
    "engine_function",
]
