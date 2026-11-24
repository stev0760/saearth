"""The curated tag files in the repo (``data/tags/*.tags``) and how they merge.

Format (documented for people in data/tags/README.md): UTF-8 text, one model per
line, ``#`` starts a comment, blank lines are ignored::

    <model name>  key=value  key=value ...  [note="free text"]

Keys: ``kind`` (one of rules.KINDS), ``subtype``, ``use``, ``style``, ``whole``
(whole, part or block), ``size``, ``tags`` (comma-separated free tags such as
``pitched_roof,brick``), ``note``. Values with spaces are quoted (shell-style).
Model names are matched case-insensitively. Only names and tags: never game data.

Merge order: the automatic classification first, then every ``*.tags`` file in name
order; within the files a later line for the same model overrides an earlier one
field by field. A curated field always beats the automatic value and carries
confidence 1.0. ``tags`` accumulate.
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from saearth.catalog.rules import KINDS

ENV_TAGS_DIR = "SAEARTH_TAGS_DIR"
TAG_SUFFIX = ".tags"
FIELDS = ("kind", "subtype", "use", "style", "whole", "size", "tags", "note")
WHOLE_VALUES = ("whole", "part", "block")
USE_VALUES = ("residential", "commercial", "industrial", "civic", "mixed")
SIZE_VALUES = ("tiny", "small", "medium", "large", "huge")


class TagFormatError(ValueError):
    pass


@dataclass
class TagEntry:
    name: str
    values: dict[str, str] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


def default_tags_dir() -> Path | None:
    """``SAEARTH_TAGS_DIR`` if set, else ``data/tags`` of the source checkout (the repo
    layout: engine/src/saearth/catalog -> repo root), else None."""
    env = os.environ.get(ENV_TAGS_DIR)
    if env:
        return Path(env)
    repo = Path(__file__).resolve().parents[4] / "data" / "tags"
    return repo if repo.is_dir() else None


def parse_tag_line(line: str, where: str) -> TagEntry | None:
    try:
        parts = shlex.split(line, comments=True, posix=True)
    except ValueError as exc:
        raise TagFormatError(f"{where}: {exc}") from None
    if not parts:
        return None
    entry = TagEntry(parts[0], sources=[where])
    if "=" in parts[0]:
        raise TagFormatError(f"{where}: a line must start with the model name")
    for token in parts[1:]:
        key, sep, value = token.partition("=")
        key = key.strip().lower()
        if not sep or not value:
            raise TagFormatError(f"{where}: expected key=value, got {token!r}")
        if key not in FIELDS:
            raise TagFormatError(f"{where}: unknown key {key!r} (allowed: {', '.join(FIELDS)})")
        if key == "tags":
            entry.tags.extend(t.strip().lower() for t in value.split(",") if t.strip())
            continue
        if key != "note":
            value = value.lower()
        if key == "kind" and value not in KINDS:
            raise TagFormatError(f"{where}: unknown kind {value!r}")
        if key == "whole" and value not in WHOLE_VALUES:
            raise TagFormatError(f"{where}: whole must be one of {', '.join(WHOLE_VALUES)}")
        if key == "use" and value not in USE_VALUES:
            raise TagFormatError(f"{where}: use must be one of {', '.join(USE_VALUES)}")
        if key == "size" and value not in SIZE_VALUES:
            raise TagFormatError(f"{where}: size must be one of {', '.join(SIZE_VALUES)}")
        entry.values[key] = value
    return entry


def load_tag_files(tags_dir: Path | None) -> dict[str, TagEntry]:
    """All entries by lower-case model name, merged in file then line order."""
    merged: dict[str, TagEntry] = {}
    if tags_dir is None or not Path(tags_dir).is_dir():
        return merged
    for path in sorted(Path(tags_dir).glob(f"*{TAG_SUFFIX}"), key=lambda p: p.name):
        text = path.read_bytes().decode("utf-8")
        for number, line in enumerate(text.splitlines(), start=1):
            entry = parse_tag_line(line, f"{path.name}:{number}")
            if entry is None:
                continue
            key = entry.name.lower()
            current = merged.get(key)
            if current is None:
                merged[key] = entry
                continue
            current.values.update(entry.values)
            current.tags.extend(t for t in entry.tags if t not in current.tags)
            current.sources.extend(entry.sources)
    return merged


def merge(record: dict[str, Any], entry: TagEntry | None) -> dict[str, Any]:
    """The final classification of a record: automatic, overridden by ``entry``."""
    auto = record.get("auto") or {}
    attrs = dict(auto.get("attrs") or {})
    final: dict[str, Any] = {
        "kind": auto.get("kind", "unknown"),
        "subtype": auto.get("subtype"),
        "confidence": float(auto.get("confidence", 0.0)),
        "attrs": attrs,
        "tags": [],
        "source": "auto",
        "curated": [],
        "note": None,
    }
    if entry is None:
        return final
    values = entry.values
    if "kind" in values:
        if values["kind"] != final["kind"]:
            final["subtype"] = None
            for key in ("use", "use_confidence", "whole", "whole_confidence"):
                attrs.pop(key, None)
        final["kind"] = values["kind"]
        final["confidence"] = 1.0
    if "subtype" in values:
        final["subtype"] = values["subtype"]
    for key in ("use", "style", "whole", "size"):
        if key in values:
            attrs[key] = values[key]
            if f"{key}_confidence" in attrs:
                attrs[f"{key}_confidence"] = 1.0
    final["tags"] = sorted(set(entry.tags))
    final["note"] = values.get("note")
    final["source"] = "curated" if "kind" in values else "auto+curated"
    final["curated"] = sorted(k for k in values if k != "note") + (["tags"] if entry.tags else [])
    final["curated_from"] = list(entry.sources)
    return final
