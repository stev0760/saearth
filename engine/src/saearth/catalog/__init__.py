"""Index of the user's stock SA models, built locally from their own install.

The index is derived from the user's game files and lives only in the library's
``catalog/`` folder; the repo ships only curated names and tags (``data/tags``).

- ``build``: read the install, write ``index.json.gz`` and ``manifest.json``.
- ``rules``: the automatic classification, as data.
- ``tags``: the curated tag file format and the merge (curated beats automatic).
- ``index``: ``Catalog``, the loaded and merged index.
- ``query``: ``find_models``, ``building_candidates``, ``required_assets``.
"""

from saearth.catalog.build import BuildReport, build_index, ensure_index, needs_rebuild
from saearth.catalog.index import Catalog
from saearth.catalog.query import building_candidates, find_models, required_assets, summary

__all__ = [
    "BuildReport",
    "Catalog",
    "build_index",
    "building_candidates",
    "ensure_index",
    "find_models",
    "needs_rebuild",
    "required_assets",
    "summary",
]
