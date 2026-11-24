"""Recipe: the small shareable description of a map.

Users share recipes plus edits, never built maps (rule 3). Existing keys must not be
renamed; new keys may be added.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from saearth.model.coords import MAX_CORE_KM

MAX_RING_KM = 30.0


class RecipeError(ValueError):
    """A recipe file is missing, unreadable or invalid."""


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=120)
    # (lat, lon) in WGS84 degrees.
    center: tuple[float, float]
    # Side length of the playable box.
    core_km: float = Field(default=MAX_CORE_KM, gt=0, le=MAX_CORE_KM)
    # How far the scenic ring reaches from the centre. 0 disables it.
    ring_km: float = Field(default=25.0, ge=0, le=MAX_RING_KM)
    settings: dict[str, Any] = Field(default_factory=dict)
    # Generator version of the last build; None until the map is first built.
    generator_version: int | None = None
    # Content address of the frozen data snapshot; None until data is fetched.
    snapshot_id: str | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    @field_validator("center")
    @classmethod
    def _check_center(cls, value: tuple[float, float]) -> tuple[float, float]:
        lat, lon = value
        if not -85.0 <= lat <= 85.0:
            raise ValueError(f"latitude must be within -85..85: {lat}")
        if not -180.0 <= lon <= 180.0:
            raise ValueError(f"longitude must be within -180..180: {lon}")
        return value

    @model_validator(mode="after")
    def _check_ring(self) -> Self:
        if self.ring_km and self.ring_km * 2 < self.core_km:
            raise ValueError("ring_km must reach beyond the core box, or be 0")
        return self

    @classmethod
    def from_dict(cls, data: Any) -> Recipe:
        try:
            return cls.model_validate(data)
        except ValidationError as exc:
            raise RecipeError(str(exc)) from exc

    @classmethod
    def load(cls, path: Path) -> Recipe:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise RecipeError(f"cannot read recipe {path}: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise RecipeError(f"recipe {path} is not valid JSON: {exc}") from exc
        return cls.from_dict(data)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    def to_json(self) -> str:
        """Deterministic text form: fixed key order, LF, trailing newline."""
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n"

    def save(self, path: Path) -> None:
        path.write_text(self.to_json(), encoding="utf-8", newline="\n")
