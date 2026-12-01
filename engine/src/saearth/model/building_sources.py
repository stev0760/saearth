"""Building sources: OpenStreetMap (Overpass) or Overture, into one raw form.

``saearth.model.buildings.build_buildings`` reads ``RawBuildings`` (nodes, ways and
relations with OSM-style tags). Overpass gives that form directly. ``overture_raw``
turns Overture buildings into it, so every later rule runs unchanged:

- each Overture feature becomes a closed way (one polygon, no holes) or a multipolygon
  relation (holes or several polygons) whose ID is the stable GERS ID ``gers:<uuid>``
  (``saearth.model.ids``: GERS first, then OSM);
- vertices become nodes keyed by their coordinates at 1e-7 degrees (OSM's own
  precision), so footprints drawn from OpenStreetMap that share a corner share a node,
  as they do in OSM, and the attached-wall rule keeps working;
- tags: when the footprint is an OpenStreetMap element and the Overpass data for the
  box is given, that element's tags are used as they are (``building=roof`` canopies,
  amenity and shop uses, addresses, names); otherwise they are made from Overture's
  fields (``class`` as the building value, ``names.primary``, ``num_floors``, mapped
  ``height``, ``roof_shape``, ``roof_height``, ``min_height``, ``min_floor``,
  ``is_underground``). Campus outlines (``amenity=university|college``) are copied from
  the Overpass data; Overture-only builds have none until the tag files of decision 0008
  exist;
- a height that came from a machine-learning dataset (Overture records the source per
  property) is never written as a ``height`` tag; it goes to
  ``BuildingProvenance.estimated_height_m`` and is used by rule in
  ``saearth.generate.buildings.decide_heights``.

``credits_for`` gives the attribution lines for the datasets a map actually uses, worded
as on https://docs.overturemaps.org/attribution/ (page "Last updated on May 15, 2026",
read 2026-11-24).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from saearth.fetch.buildings import (
    BUILDING_TAG_KEYS,
    BuildingProvenance,
    RawBuildingRelation,
    RawBuildings,
    RawBuildingWay,
    RawMember,
    buildings_bbox,
    fetch_buildings,
)
from saearth.fetch.overture_buildings import (
    DEFAULT_RELEASE,
    OvertureBuilding,
    OvertureBuildings,
    RangeGetter,
    fetch_overture_buildings,
    http_get,
)
from saearth.model.coords import CORE_HALF_M, LocalFrame
from saearth.model.ids import gers_id, osm_id

if TYPE_CHECKING:
    from saearth.model.buildings import BuildingSet

__all__ = [
    "BUILDING_SOURCES",
    "DATASET_CREDITS",
    "MACHINE_DATASETS",
    "OSM_DATASET",
    "BuildingInputs",
    "BuildingSource",
    "SourceCredit",
    "building_inputs",
    "credits_for",
    "datasets_used",
    "overture_raw",
]

BuildingSource = Literal["osm", "overture"]
BUILDING_SOURCES: tuple[BuildingSource, ...] = ("osm", "overture")

OSM_DATASET = "OpenStreetMap"
MACHINE_DATASETS = frozenset({"Microsoft ML Buildings", "Google Open Buildings"})
"""Overture datasets whose footprints and heights come from machine learning on
imagery (Overture buildings guide). Any dataset not named here or in
``MAPPED_DATASETS`` is also treated as machine-derived, to be safe."""
MAPPED_DATASETS = frozenset({OSM_DATASET, "Esri Community Maps"})
"""Footprints drawn by people (OSM mappers, Esri community contributors: local
governments and organisations)."""

COORD_DECIMALS = 7


@dataclass(frozen=True)
class SourceCredit:
    dataset: str
    licence: str
    text: str


DATASET_CREDITS: Mapping[str, SourceCredit] = {
    OSM_DATASET: SourceCredit(
        OSM_DATASET,
        "ODbL-1.0",
        "© OpenStreetMap contributors. Available under the Open Database License "
        "(https://www.openstreetmap.org/copyright).",
    ),
    "Microsoft ML Buildings": SourceCredit(
        "Microsoft ML Buildings",
        "ODbL-1.0",
        "Global ML Building Footprints. Licensed by Microsoft under the Open Database License.",
    ),
    "Google Open Buildings": SourceCredit(
        "Google Open Buildings", "CC-BY-4.0", "Google Open Buildings. Available under CC BY 4.0."
    ),
    "Esri Community Maps": SourceCredit(
        "Esri Community Maps",
        "CC-BY-4.0",
        "Esri Community Maps contributors. Available under CC BY 4.0.",
    ),
}
"""Exact wording from Overture's attribution page, buildings theme (the OSM line also
links the copyright page, as the OSM attribution guidelines ask)."""

OVERTURE_CREDIT = "Overture Maps Foundation, overturemaps.org"


def datasets_used(raw: RawBuildings) -> tuple[str, ...]:
    """Datasets behind the buildings of a raw set (Overpass: OpenStreetMap only)."""
    if not raw.provenance:
        return (OSM_DATASET,)
    return tuple(
        sorted(
            {d for p in raw.provenance.values() for d in p.datasets}
            | {
                p.estimated_height_dataset
                for p in raw.provenance.values()
                if p.estimated_height_dataset
            }
        )
    )


def credits_for(
    datasets: Iterable[str],
    *,
    overture_release: str | None = None,
    licences: Mapping[str, str] | None = None,
) -> tuple[str, ...]:
    """Attribution lines for the datasets actually used, OpenStreetMap first. A dataset
    this table does not know is credited by name with the licence its rows gave
    (``licences``), and listed for review rather than dropped."""
    used = sorted(set(datasets), key=lambda d: (d != OSM_DATASET, d))
    lines: list[str] = []
    for d in used:
        credit = DATASET_CREDITS.get(d)
        if credit is not None:
            lines.append(credit.text)
        else:
            lic = (licences or {}).get(d, "licence not stated")
            lines.append(f"{d} (via Overture Maps). Licence: {lic}.")
    if overture_release is not None:
        lines.append(f"Buildings from {OVERTURE_CREDIT}, release {overture_release}.")
    return tuple(lines)


def _node_key(lon: float, lat: float) -> str:
    return f"pt:{lat:.{COORD_DECIMALS}f},{lon:.{COORD_DECIMALS}f}"


def _num(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _machine(datasets: Iterable[str]) -> bool:
    return any(d not in MAPPED_DATASETS for d in datasets)


def _tags_from_overture(b: OvertureBuilding) -> dict[str, str]:
    key = "building" if b.kind == "building" else "building:part"
    tags: dict[str, str] = {key: b.building_class or "yes"}
    if b.name:
        tags["name"] = b.name
    if b.is_underground:
        tags["location"] = "underground"
    return tags


def _mapped(b: OvertureBuilding, prop: str) -> bool:
    """The property's value comes from a mapped (not machine-derived) dataset."""
    ds = b.property_dataset(prop)
    return ds is not None and not _machine((ds,))


def overture_raw(data: OvertureBuildings, osm: RawBuildings | None = None) -> RawBuildings:
    """Overture buildings in the raw form ``build_buildings`` reads (see the module
    docstring). ``osm``: the Overpass building data for the same box, for full OSM tags
    on OSM-derived footprints and for campus outlines."""
    osm_ways = {w.feature_id: w for w in osm.ways} if osm is not None else {}
    osm_rels = {r.feature_id: r for r in osm.relations} if osm is not None else {}
    nodes: dict[str, tuple[float, float]] = {}
    ways: list[RawBuildingWay] = []
    relations: list[RawBuildingRelation] = []
    provenance: dict[str, BuildingProvenance] = {}

    def ring_refs(ring: tuple[tuple[float, float], ...]) -> tuple[str, ...]:
        refs = []
        for lon, lat in ring:
            k = _node_key(lon, lat)
            nodes.setdefault(k, (round(lat, COORD_DECIMALS), round(lon, COORD_DECIMALS)))
            refs.append(k)
        if refs and refs[0] != refs[-1]:
            refs.append(refs[0])
        return tuple(refs)

    for b in data.buildings:
        fid = gers_id(b.id)
        element = b.osm_element()
        ref = osm_id(*element) if element is not None else None
        joined = osm_ways.get(ref) if ref else None
        joined_rel = osm_rels.get(ref) if ref else None
        if joined is not None:
            tags = joined.tag_map()
        elif joined_rel is not None:
            tags = joined_rel.tag_map()
        else:
            tags = _tags_from_overture(b)
        tags.pop("type", None)
        key = "building" if b.kind == "building" else "building:part"
        tags.setdefault(key, b.building_class or "yes")
        if b.building_class == "bridge_structure" and tags.get(key) == "yes":
            # Overture knows the outline is part of a bridge where OpenStreetMap's own
            # tags say only "yes" (Astoria's truss, docs/spikes/81).
            tags[key] = b.building_class
        if b.name and "name" not in tags:
            tags["name"] = b.name
        if b.height is not None and "height" not in tags and _mapped(b, "height"):
            tags["height"] = _num(b.height)
        if b.min_height is not None and "min_height" not in tags and _mapped(b, "min_height"):
            tags["min_height"] = _num(b.min_height)
        if b.num_floors is not None and "building:levels" not in tags and _mapped(b, "num_floors"):
            tags["building:levels"] = str(b.num_floors)
        if b.min_floor is not None and "building:min_level" not in tags:
            tags["building:min_level"] = str(b.min_floor)
        if b.roof_shape and "roof:shape" not in tags:
            tags["roof:shape"] = b.roof_shape
        if b.roof_height is not None and "roof:height" not in tags and _mapped(b, "roof_height"):
            tags["roof:height"] = _num(b.roof_height)
        if b.is_underground:
            tags.setdefault("location", "underground")
        kept = tuple(sorted((k, v) for k, v in tags.items() if k in BUILDING_TAG_KEYS))
        height_ds = b.property_dataset("height") if b.height is not None else None
        estimated = height_ds is not None and _machine((height_ds,))
        provenance[fid] = BuildingProvenance(
            datasets=b.datasets(),
            machine=_machine(b.datasets()),
            osm_ref=ref,
            estimated_height_m=b.height if estimated else None,
            estimated_height_dataset=height_ds if estimated else None,
            subtype=b.subtype,
            release=data.release,
        )
        polys = [tuple(ring_refs(r) for r in poly if len(r) >= 4) for poly in b.polygons]
        polys = [p for p in polys if p]
        if len(polys) == 1 and len(polys[0]) == 1:
            ways.append(RawBuildingWay(fid, polys[0][0], kept))
            continue
        members: list[RawMember] = []
        for pi, poly in enumerate(polys):
            for ri, refs in enumerate(poly):
                wid = f"{fid}/{pi}.{ri}"
                ways.append(RawBuildingWay(wid, refs, ()))
                members.append(RawMember("way", wid, "outer" if ri == 0 else "inner"))
        relations.append(
            RawBuildingRelation(fid, tuple(members), (*kept, ("type", "multipolygon")))
        )

    if osm is not None:
        _copy_campuses(osm, nodes, ways, relations)
    ways.sort(key=lambda w: w.feature_id)
    relations.sort(key=lambda r: r.feature_id)
    return RawBuildings(
        dict(sorted(nodes.items())), tuple(ways), tuple(relations), dict(sorted(provenance.items()))
    )


def _copy_campuses(
    osm: RawBuildings,
    nodes: dict[str, tuple[float, float]],
    ways: list[RawBuildingWay],
    relations: list[RawBuildingRelation],
) -> None:
    """Campus outlines (not buildings) from the Overpass data, with their nodes."""

    def is_campus(tags: Mapping[str, str]) -> bool:
        return (
            tags.get("amenity") in ("university", "college")
            and "building" not in tags
            and "building:part" not in tags
        )

    by_id = {w.feature_id: w for w in osm.ways}
    wanted: dict[str, RawBuildingWay] = {}
    for rel in osm.relations:
        if is_campus(rel.tag_map()):
            relations.append(rel)
            for m in rel.members:
                if m.kind == "way" and m.ref in by_id:
                    wanted[m.ref] = RawBuildingWay(m.ref, by_id[m.ref].node_refs, ())
    for w in osm.ways:
        if is_campus(w.tag_map()):
            wanted[w.feature_id] = w
    for w in wanted.values():
        ways.append(w)
        for r in w.node_refs:
            if r in osm.nodes:
                nodes[r] = osm.nodes[r]


@dataclass(frozen=True)
class BuildingInputs:
    """The raw buildings for a box from the chosen source, with what a build should
    record about its inputs."""

    source: BuildingSource
    raw: RawBuildings
    release: str | None
    """Overture release id (None for Overpass)."""
    snapshots: tuple[tuple[str, str], ...]
    """(input, SHA-256 of the cached object), e.g. ("overture buildings 2026-11-18.0",
    ...), ("osm buildings 2026-11-20T10:00:00Z", ...)."""
    licences: Mapping[str, str] = field(default_factory=dict)
    """Dataset -> licence as given in the Overture rows."""

    def credits(self, buildings: BuildingSet | None = None) -> tuple[str, ...]:
        """Attribution for the datasets of the buildings actually kept (or of every raw
        building when no set is given)."""
        if buildings is None:
            used: set[str] = set(datasets_used(self.raw))
        else:
            used = {d for b in buildings.buildings for d in b.datasets}
            used |= {
                b.estimated_height_dataset
                for b in buildings.buildings
                if b.estimated_height_dataset
            }
        return credits_for(used, overture_release=self.release, licences=self.licences)

    def describe(self) -> str:
        parts = [f"buildings from {self.source}"]
        if self.release:
            parts.append(f"Overture release {self.release}")
        parts += [f"{what} sha256 {digest[:12]}" for what, digest in self.snapshots]
        return ", ".join(parts)


def building_inputs(
    cache_dir: Path,
    frame: LocalFrame,
    extent: tuple[float, float] = (-CORE_HALF_M, CORE_HALF_M),
    source: BuildingSource = "osm",
    *,
    release: str = DEFAULT_RELEASE,
    osm_tags: bool = True,
    get: RangeGetter = http_get,
) -> BuildingInputs:
    """Fetch (or read from the cache) the buildings of the box from ``source``.

    ``overture`` with ``osm_tags``: the Overpass building data for the box is read too,
    for the OSM tags of OSM-derived footprints and the campus outlines (a development
    aid until the tag files of decision 0008 exist)."""
    box = buildings_bbox(frame, extent)
    if source == "osm":
        fetched = fetch_buildings(cache_dir, *box)
        return BuildingInputs(
            "osm", fetched.raw, None, ((f"osm buildings {fetched.osm_base}", fetched.sha256),)
        )
    if source != "overture":
        raise ValueError(f"unknown building source {source!r}; use one of {BUILDING_SOURCES}")
    ov = fetch_overture_buildings(cache_dir, *box, release=release, get=get)
    snapshots = [(f"overture buildings {ov.release}", ov.sha256)]
    osm_raw = None
    if osm_tags:
        osm = fetch_buildings(cache_dir, *box)
        osm_raw = osm.raw
        snapshots.append((f"osm building tags {osm.osm_base}", osm.sha256))
    licences: dict[str, str] = {}
    for b in ov.data.buildings:
        for s in b.sources:
            if s.license and s.dataset not in licences:
                licences[s.dataset] = s.license
    return BuildingInputs(
        "overture",
        overture_raw(ov.data, osm_raw),
        ov.release,
        tuple(snapshots),
        dict(sorted(licences.items())),
    )
