"""The loaded catalogue: index records plus the curated tags, merged.

    cat = Catalog.load(library.catalog_dir)            # curated tags from data/tags
    cat = Catalog.load(path, tags_dir=None)            # automatic only

Each record keeps the stored fields (store.py) and gains ``final``: the merged
classification {kind, subtype, confidence, attrs, tags, source, curated, note}.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from saearth.catalog import store
from saearth.catalog.tags import TagEntry, default_tags_dir, load_tag_files, merge

_DEFAULT = object()


@dataclass
class Catalog:
    models: list[dict[str, Any]]
    surfaces: list[str]
    builder_version: int
    rules_version: int
    #: curated names that are not in this install (a typo, or another game version)
    unmatched_tags: list[str] = field(default_factory=list)
    _by_name: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    _by_id: dict[int, dict[str, Any]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self._by_name = {str(m["name"]).lower(): m for m in self.models}
        self._by_id = {int(m["id"]): m for m in self.models}

    @classmethod
    def from_records(
        cls,
        records: list[dict[str, Any]],
        tags: dict[str, TagEntry] | None = None,
        surfaces: list[str] | None = None,
        builder_version: int = 0,
        rules_version: int = 0,
    ) -> Catalog:
        tags = tags or {}
        names = {str(r["name"]).lower() for r in records}
        for record in records:
            record["final"] = merge(record, tags.get(str(record["name"]).lower()))
        unmatched = sorted(name for name in tags if name not in names)
        return cls(records, surfaces or [], builder_version, rules_version, unmatched)

    @classmethod
    def load(cls, catalog_dir: Path, tags_dir: Path | object | None = _DEFAULT) -> Catalog:
        document = store.read_index(Path(catalog_dir))
        directory = default_tags_dir() if tags_dir is _DEFAULT else tags_dir
        tags = load_tag_files(directory if isinstance(directory, Path) else None)
        return cls.from_records(
            document["models"],
            tags,
            document.get("surfaces", []),
            int(document.get("builder_version", 0)),
            int(document.get("rules_version", 0)),
        )

    def __len__(self) -> int:
        return len(self.models)

    def __iter__(self) -> Iterator[dict[str, Any]]:
        return iter(self.models)

    def get(self, name: str) -> dict[str, Any] | None:
        return self._by_name.get(name.lower())

    def by_id(self, model_id: int) -> dict[str, Any] | None:
        return self._by_id.get(model_id)
