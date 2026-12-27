"""Story template builders added after the first ten, one module per family
(docs/research/terrain-missions.md). The first ten live in ``saearth.generate.story``.

To add a template:

1. its text and needs: one entry in ``data/story/templates.json`` (``id``,
   ``template``, ``titles``, ``lines``, ``needs`` in words, and ``terrain``,
   ``{kind: how many}`` of ``saearth.generate.story_terrain.KINDS``, when it needs the
   map's terrain), and its briefings under ``mission`` in ``data/story/personas.json``
   (at least the ``default`` persona's);
2. its builder: a function in a module of this package, registered with
   ``@register("<id>")``; a new module for a new family goes into ``FAMILIES`` (a test
   checks the list against the package's modules);
3. its icon in ``saearth.scm.storymissions.ICONS`` and its id in ``TEMPLATES``.

A builder is called as ``builder(ctx, t, home, blanks, key, step)`` and returns the
mission's fields (``objectives``, ``reward``, ``time_limit_s``, ``fail``, ...) with
``_blanks`` (the blanks its lines were filled with), or a reason in plain words when the
map cannot give it (the template is then skipped for that contact). ``kit`` holds the
generator's helpers a builder uses. Every choice goes by ``kit.pick`` / ``kit.hash_of``
on ``key`` (no randomness, rule 8).
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import Any

__all__ = ["FAMILIES", "Builder", "families", "register", "registered"]

FAMILIES = ("farmland", "highground", "offroad", "water", "woodland", "woods")
"""The modules of this package that hold builders, in name order. Named here, not
found with ``pkgutil.iter_modules``: the release is frozen with PyInstaller, which
collects every ``saearth`` module (``tools/package.py``, ``--collect-submodules``) but
whose importer lists a package's modules only through a runtime hook; an explicit list
does not depend on it (``tests/test_story_terrain.py`` checks it against the source)."""

Builder = Callable[..., Any]

_REGISTRY: dict[str, Builder] = {}
_loaded = [False]


def register(template_id: str) -> Callable[[Builder], Builder]:
    """Register a builder for a template id (one builder per id)."""

    def wrap(fn: Builder) -> Builder:
        if template_id in _REGISTRY and _REGISTRY[template_id] is not fn:
            raise ValueError(f"template {template_id} has a builder already")
        _REGISTRY[template_id] = fn
        return fn

    return wrap


def registered() -> dict[str, Builder]:
    """Every registered builder by template id."""
    if not _loaded[0]:
        for name in families():
            importlib.import_module(f"{__name__}.{name}")
        _loaded[0] = True
    return dict(_REGISTRY)


def families() -> list[str]:
    """The modules of this package that hold builders, in name order."""
    return sorted(FAMILIES)
