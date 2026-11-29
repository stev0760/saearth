"""Catalogue functions: build the stock model index and search it."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

from saearth.api.registry import (
    INVALID_INPUT,
    NOT_FOUND,
    EngineContext,
    EngineError,
    engine_function,
)
from saearth.catalog import Catalog, ensure_index, find_models, store, summary
from saearth.catalog.sources import SourceError
from saearth.catalog.tags import TagFormatError, default_tags_dir
from saearth.settings import resolve

_cache_lock = threading.Lock()
_cache: dict[str, tuple[tuple[Any, ...], Catalog]] = {}


def _tags_signature(tags_dir: Path | None) -> tuple[Any, ...]:
    if tags_dir is None or not tags_dir.is_dir():
        return ()
    return tuple(
        (p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(tags_dir.glob("*.tags"))
    )


def load_catalog(ctx: EngineContext) -> Catalog:
    """The library's catalogue, cached until the index or a tag file changes."""
    directory = ctx.library.catalog_dir
    index = directory / store.INDEX_FILE
    if not index.is_file():
        raise EngineError(NOT_FOUND, "no stock model catalogue yet; run build_catalog first")
    tags_dir = default_tags_dir()
    stat = index.stat()
    key = (stat.st_mtime_ns, stat.st_size, _tags_signature(tags_dir))
    with _cache_lock:
        cached = _cache.get(str(directory))
        if cached is not None and cached[0] == key:
            return cached[1]
    try:
        catalog = Catalog.load(directory, tags_dir)
    except (store.CatalogFormatError, TagFormatError) as exc:
        raise EngineError(INVALID_INPUT, str(exc)) from exc
    with _cache_lock:
        _cache[str(directory)] = (key, catalog)
    return catalog


@engine_function(idempotent=True, keeps_running=True)
def build_catalog(ctx: EngineContext, force: bool = False) -> dict[str, Any]:
    """Build the index of stock models from the SA install into the library.

    Reads the install (never writes to it). Skips the work when the install, the
    builder and the rules are unchanged since the last build, unless force is true.
    Takes about a minute; progress is reported while it runs.
    """
    install = resolve(ctx.config).game_folder
    if install is None:
        raise EngineError(
            INVALID_INPUT,
            "no SA install configured (SAEARTH_SA_INSTALL)",
            why="The catalogue is read from your own game files.",
            fix="Choose your San Andreas folder in Setup first.",
        )
    started = time.perf_counter()
    try:
        report = ensure_index(install, ctx.library.catalog_dir, ctx.progress, force=force)
    except SourceError as exc:
        raise EngineError(INVALID_INPUT, str(exc)) from exc
    result = report.to_dict()
    result["catalog_dir"] = str(ctx.library.catalog_dir)
    result["seconds"] = round(time.perf_counter() - started, 1)
    return result


@engine_function(read_only=True)
def search_models(
    ctx: EngineContext,
    kind: str | None = None,
    subtype: str | None = None,
    style: str | None = None,
    use: str | None = None,
    size: str | None = None,
    name_contains: str | None = None,
    min_confidence: float = 0.5,
    limit: int = 50,
) -> dict[str, Any]:
    """Search the stock model catalogue (automatic tags merged with curated ones).

    kind: building, building_part, tree, bush, rock, street_furniture, vehicle,
    interior, land, road, lod, other or unknown. style: la, sf, vegas or country.
    use: residential, commercial, industrial or civic. size: tiny, small, medium,
    large or huge. Results are most confident first; total counts all matches.
    """
    if limit < 1 or limit > 1000:
        raise EngineError(INVALID_INPUT, "limit must be 1..1000")
    catalog = load_catalog(ctx)
    found = find_models(
        catalog,
        kind=kind,
        subtype=subtype,
        style=style,
        use=use,
        size=size,
        name_contains=name_contains,
        min_confidence=min_confidence,
    )
    return {"total": len(found), "models": [summary(r) for r in found[:limit]]}
