"""Library functions: ping, list, open, create, rename and delete maps."""

from __future__ import annotations

from typing import Any

from saearth import GENERATOR_VERSION, __version__
from saearth.api.registry import EngineContext, engine_function
from saearth.api.weather import weather_value
from saearth.edits import EditLog
from saearth.library import MapEntry, Recipe
from saearth.model.coords import MAX_CORE_KM
from saearth.model.weather import SETTING
from saearth.writers._txd_codec import backend as texture_encoder

DEFAULT_RING_KM = 20.0
"""The scenic ring of a new map: the reach tested in game (docs/STATUS.md)."""


@engine_function(read_only=True)
def ping(ctx: EngineContext) -> dict[str, Any]:
    """Check that the engine is alive. Returns its version and library path."""
    return {
        "pong": True,
        "version": __version__,
        "generator_version": GENERATOR_VERSION,
        "texture_encoder": texture_encoder(),
        "library": str(ctx.library.root),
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
        "built": entry.build_dir.is_dir() and any(entry.build_dir.iterdir()),
    }


@engine_function()
def create_map(
    ctx: EngineContext,
    name: str,
    lat: float,
    lon: float,
    core_km: float = MAX_CORE_KM,
    ring_km: float = DEFAULT_RING_KM,
    weather_profile: str | None = None,
    weather_mix: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Create a new, empty map centred on a WGS84 point. Nothing is fetched or built.

    core_km is the side of the playable box (6; smaller boxes are not built). ring_km is
    how far the scenic ring reaches from the centre (0 to 30; 20 is the tested reach).
    weather_profile and weather_mix set the map's weather as set_map_weather does;
    left out, the map uses the profile the climate rule picks for the place
    (suggest_weather).
    """
    doc: dict[str, Any] = {"name": name, "center": [lat, lon], "core_km": core_km}
    doc["ring_km"] = ring_km
    if weather_profile is not None or weather_mix is not None:
        doc["settings"] = {SETTING: weather_value(weather_profile, weather_mix)}
    recipe = Recipe.from_dict(doc)
    return _summary(ctx.library.create_map(recipe))


@engine_function(idempotent=True)
def rename_map(ctx: EngineContext, map_id: str, name: str) -> dict[str, Any]:
    """Give a map a new name (any language or script). Only the name changes: the map
    id, its folder, its edits and its downloaded data stay as they are."""
    return _summary(ctx.library.rename_map(map_id, name))


@engine_function(destructive=True)
def delete_map(ctx: EngineContext, map_id: str) -> dict[str, Any]:
    """Delete one map from the library: its folder with the recipe, hand edits and
    build output. Cannot be undone. Downloaded map data stays in the shared cache (other
    maps of the same area use it); nothing in the work copy or the game folder is
    touched."""
    entry = ctx.library.delete_map(map_id)
    return {"map_id": entry.map_id, "name": entry.recipe.name, "deleted": str(entry.path)}


def _summary(entry: MapEntry) -> dict[str, Any]:
    return {"map_id": entry.map_id, "recipe": entry.recipe.to_dict()}
