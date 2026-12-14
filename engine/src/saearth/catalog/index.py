"""The loaded catalogue: index records plus the curated tags, merged.

    cat = Catalog.load(library.catalog_dir)            # curated tags from data/tags
    cat = Catalog.load(path, tags_dir=None)            # automatic only

Each record keeps the stored fields (store.py) and gains ``final``: the merged
classification {kind, subtype, confidence, attrs, tags, source, curated, note}.
"""

from __future__ import annotations

import pickle
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from saearth.catalog import _memo, store
from saearth.catalog.tags import TAG_SUFFIX, TagEntry, default_tags_dir, load_tag_files, merge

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
        """The catalogue in ``catalog_dir`` merged with the curated tags. Inside a build
        (``build.hash_once``) it is read once per index file and tag files as found on
        disk, and every caller gets its own copy (a pickle of the first), the same
        records as reading it again."""
        directory = default_tags_dir() if tags_dir is _DEFAULT else tags_dir
        tags_path = directory if isinstance(directory, Path) else None
        memo = _memo.current()
        key = None if memo is None else _load_key(Path(catalog_dir), tags_path)
        if memo is not None and key is not None:
            blob = memo.get(key)
            if blob is None:
                blob = pickle.dumps(cls._load(Path(catalog_dir), tags_path), protocol=5)
                memo[key] = blob
            loaded = pickle.loads(blob)
            if isinstance(loaded, cls):
                return loaded
        return cls._load(Path(catalog_dir), tags_path)

    @classmethod
    def _load(cls, catalog_dir: Path, tags_path: Path | None) -> Catalog:
        document = store.read_index(Path(catalog_dir))
        tags = load_tag_files(tags_path)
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


def _load_key(catalog_dir: Path, tags_dir: Path | None) -> tuple[Any, ...] | None:
    """What a loaded catalogue depends on, as found on disk now: the index file and the
    tag files (path, size, modification time); None when that cannot be read."""
    try:
        index = (catalog_dir / store.INDEX_FILE).resolve()
        stat = index.stat()
        parts: list[Any] = ["catalogue", str(index), stat.st_size, stat.st_mtime_ns]
        if tags_dir is not None and tags_dir.is_dir():
            for path in sorted(tags_dir.glob(f"*{TAG_SUFFIX}"), key=lambda p: p.name):
                st = path.stat()
                parts.append((str(path.resolve()), st.st_size, st.st_mtime_ns))
        else:
            parts.append(None if tags_dir is None else str(tags_dir))
        return tuple(parts)
    except OSError:
        return None
