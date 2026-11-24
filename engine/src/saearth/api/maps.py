"""Library functions: ping, list, open and create maps."""

from __future__ import annotations

from typing import Any

from saearth import GENERATOR_VERSION, __version__
from saearth.api.registry import EngineContext, engine_function
from saearth.edits import EditLog
from saearth.library import MapEntry, Recipe
from saearth.model.coords import MAX_CORE_KM


@engine_function(read_only=True)
def ping(ctx: EngineContext) -> dict[str, Any]:
    """Check that the engine is alive. Returns its version and library path."""
    return {
        "pong": True,
        "version": __version__,
        "generator_version": GENERATOR_VERSION,
        "library": str(ctx.config.library),
    }


@engine_function(read_only=True)
def list_maps(ctx: EngineContext) -> dict[str, Any]:
    """List every map in the library with its recipe."""
    return {"maps": [_summary(entry) for entry in ctx.library.list_maps()]}


@engine_function(read_only=True)
def open_map(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Return one map: its recipe, folder and how many hand edits are in effect."""
    entry = ctx.library.open_map(map_id)
    log = EditLog(entry.edits_path)
    effective = log.effective()
    return _summary(entry) | {
        "path": str(entry.path),
        "edit_count": len(effective),
        "built": any(entry.build_dir.iterdir()),
    }


@engine_function()
def create_map(
    ctx: EngineContext,
    name: str,
    lat: float,
    lon: float,
    core_km: float = MAX_CORE_KM,
    ring_km: float = 25.0,
) -> dict[str, Any]:
    """Create a new, empty map centred on a WGS84 point. Nothing is fetched or built.

    core_km is the side of the playable box (at most 6). ring_km is how far the scenic
    ring reaches from the centre (0 to 30).
    """
    recipe = Recipe.from_dict(
        {"name": name, "center": [lat, lon], "core_km": core_km, "ring_km": ring_km}
    )
    return _summary(ctx.library.create_map(recipe))


def _summary(entry: MapEntry) -> dict[str, Any]:
    return {"map_id": entry.map_id, "recipe": entry.recipe.to_dict()}
