# BeamNG.Earth: what it does for roads and buildings, and what we may reuse

Study of the checkout at `local/reference/BeamNG.Earth` (VERSION `1.10.1-beta`). Read-only; nothing was run.
All paths below are relative to that checkout. "Not determined" marks things I did not read or could not confirm.
Much of the heavy geometry lives in Rust kernels under `native/earthfast/src/` (149 `.rs` files) that I did not read;
the Python files only call them (`fast._ef.*`). For junctions, dashes, the carriageway solver and the bridge-junction
field I describe what the Python docstrings and docs say the kernels do.

## 1. Licence and reuse

- Code: MIT. `LICENSE` reads "MIT License / Copyright (c) 2026 TecnaGamer" with the standard grant ("to use, copy, modify,
  merge, publish, distribute, sublicense, and/or sell copies"). `README.md` (License section): "Code: MIT, see LICENSE".
  Condition: keep the copyright and permission notice in copies.
- Verdict for an MIT project: we MAY copy code, with the notice kept and a credit line. It is MIT, compatible with our core.
  Practical limits:
  - It is BeamNG-specific Python plus Rust (PyO3 `earthfast`) on private helper layers (`fast`, `dnp`, `dmath`, `netfetch`), so
    lifting a function out is rarely clean. Reading it and reimplementing is more realistic.
  - Some code came from outside contributors ("ported from PR #363 by cody196", `server/roadcorners.py`; PR #977 by
    Vabian124; Madderose PR #456). I found no CLA and no per-file licence header, so those parts rest on the repo's MIT.
  - Checked: no GPL code or GPL dependency. Licence files outside `LICENSE` are only font notices (`tools/fonts/town/COPYING.txt`,
    `tools/fonts/DejaVu-LICENSE.txt`, which mentions GPL-2+ only for Debian packaging files, not the font) and `NOTICE.md` data credits.
    `native/earthfast/Cargo.toml` depends on pyo3, numpy, wgpu, laz (laz-rs, Apache-2.0), zune-jpeg, zstd, blake2, clarabel (Apache-2.0,
    licence in `docs/licenses/Clarabel-LICENSE.txt`), fontdue, png, pulldown-cmark, flate2, serde_json: all permissive. `server/requirements.txt`:
    numpy, Pillow, duckdb (MIT), fsspec, certifi, truststore. `README.md` says BeamMP (AGPL-3.0) is downloaded and run unchanged, not
    bundled as source. A GPL-3.0 mod (RainMod) appears only as prior art in `docs/research/2026-10-09-prior-art-live-updates.md`. I did not
    read the lock files, so transitive licences are unchecked.
- Bundled data and models are NOT all MIT:
  - Original procedural meshes and textures (poles, delineators, signs, sidewalk kit): stated as MIT
    (`CREDITS.md` "Regional furniture experiment": "original and follow the repository MIT licence").
  - `server/data/country_bounds.zip`, `fr_*_signs.json.gz`, `server/oil_wells.npz`, `refineries.npz`, `wind_turbines.npz`:
    derived from OpenStreetMap or Overture, so ODbL 1.0 ("Database under ODbL-1.0, separate from the MIT code").
  - State welcome-board photos: CC0, CC BY, CC BY-SA, "keep their own licences (not MIT)" (`CREDITS.md`,
    `server/data/welcome/ATTRIBUTION.md`).
  - Fonts: DejaVu (Bitstream Vera licence), Roadgeek 2014 (MIT), Overpass, Fira Sans Condensed, D-DIN, DINish (OFL 1.1).
  - The mod loads BeamNG's own stock materials from the player's install (`server/roads.py` `LOOK`, e.g. `road_asphalt_2lane`);
    these are not redistributed and are useless for SA. `README.md`: "contains no BeamNG assets". The 554 `.dae` files in
    `mod/` were not audited one by one.
  - Rule for us: take algorithms and, if wanted, code. Do not take the bundled data files or photos.
- Data source terms as the project states them (`CREDITS.md`, `README.md` "Data sources and attribution"):
  - Overture, per theme (read from `docs.overturemaps.org/attribution/`): transportation "ODbL. (c) OpenStreetMap contributors
    ... Data from TomTom."; buildings ODbL (OSM), Esri Community Maps CC BY 4.0, Microsoft ML Footprints (ODbL), Google Open
    Buildings CC BY 4.0, USGS 3DEP. Any road or building database we ship is therefore ODbL-flavoured (share-alike on the
    database; credit "(c) OpenStreetMap contributors, Overture Maps Foundation").
  - OpenStreetMap and OSM US Layercake: ODbL 1.0, "(c) OpenStreetMap contributors".
  - Mapterhorn elevation: "per source, see mapterhorn.com/attribution"; storing and redistributing tiles with attribution is
    allowed (maintainer, mapterhorn/mapterhorn#317). AWS Terrain Tiles (Mapzen): per source (joerd attribution list).
  - Copernicus GLO-30: "free use and redistribution with the attribution" (WorldDEM-30 (c) DLR e.V. 2010-2014 and (c) Airbus
    Defence and Space GmbH 2014-2018, provided under COPERNICUS by the EU and ESA).
  - USGS 3DEP lidar, NAIP, The National Map: public domain (USGS credit line).
  - ESA WorldCover 2021 v200: CC BY 4.0 ("(c) ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021)
    processed by ESA WorldCover consortium"). Meta/WRI canopy height v2: CC BY 4.0.
  - Sentinel-2 cloudless (EOX): 2016 CC BY 4.0, 2023 CC BY-NC-SA 4.0 (non-commercial; a trap).
  - National building models: 3DBAG CC BY 4.0, German LoD2 DL-DE/CC BY (Bavaria marked "verify CC BY vs BY-ND"), Vienna CC BY 4.0,
    IGN BD TOPO Licence Ouverte/Etalab 2.0, NVDB NLOD 2.0, Canada and BC Open Government Licences. Many regional orthophoto
    services: "per the service ... re-verify before release".

## 2. Data sources (`SOURCES.md`, `server/mapdata.py`, `server/overture.py`, `server/dem.py`)

No API keys for map data. Everything is range-read from public buckets and cached on disk (`SOURCES.md` "Everything is kept on
disk"; `server/cache.py` size cap with LRU; per-host rate limits and circuit breakers in `server/netfetch.py`).

| Layer | Source | Notes |
|---|---|---|
| Roads, buildings, water, land use | Overture on S3 `overturemaps-us-west-2` (Azure mirror), file index from `stac.overturemaps.org` (a copy ships as `server/overture_stac_2026-10-21.0.json.gz`) | Default is Overture's own PMTiles (`tiles.overturemaps.org/<release>/<theme>.pmtiles`, z0-14 MVT, one ~0.1-1 MB range read per cell; `server/pmtiles.py`, `native/earthfast/src/pmtiles.rs`); GeoParquet through DuckDB is the alternative (`BNGE_MAP_SOURCE`). |
| Road tags beyond Overture | OSM US Layercake `data.openstreetmap.us` (`server/osmtags.py`) | Joined to Overture segments by way id: lanes, width, sidewalk, surface, maxspeed, lighting, smoothness. Described as "OSM US"; coverage outside the US not determined. Weekly OSM-planet shards (rail, signs, building years) come from the separate BeamNG.Earth-data repo (`tools/build_*_tags.py`). |
| Elevation | Mapterhorn: zooms 0-12 global, deeper only where national lidar exists (to ~1 m), via PMTiles range reads (`server/mtarchive.py`); fallback AWS Terrain Tiles z<=15; Copernicus GLO-30 only past 85 degrees latitude (`server/polardem.py`); NRCan HRDEM, LidarBC, Hong Kong LiDAR optional | Terrarium-encoded 512 px WebP tiles. Outside lidar areas "Mapterhorn is Copernicus GLO-30, a surface model" (`server/dem.py` docstring). |
| Land cover | ESA WorldCover 10 m COGs (`esa-worldcover` S3) | Ground materials, urban flag, tree decisions. |
| Trees | Meta/WRI CHMv2 canopy height, 1.2 m | Local maxima become trees (`server/vegetation.py`); LidarBC DSM minus DEM in British Columbia. |
| Imagery | USGS/NAIP (US, 30-60 cm), about 40 regional orthophoto services, Sentinel-2 cloudless 10 m | Not needed by us. |
| Measured bridge/tunnel heights | USGS 3DEP point clouds (LAZ, class 17 bridge deck; `server/roadz.py`, `native/earthfast/src/roadz.rs`); IGN BD TOPO (France, per-vertex Z); NVDB (Norway); Hong Kong Transport Dept + CEDD LiDAR | Only where a national source exists. |
| Measured roofs and heights | 3DBAG (NL, WFS), German state LoD2, swissBUILDINGS3D, Estonia, Vienna (reduced weekly to small point-record shards, `tools/build_lod2_roofs.py`, `server/lod2roofs.py`), IGN BD TOPO buildings, NYC 3-D Building Model | Records hold position, roof type, height; no geometry. |
| Bathymetry | NOAA NCEI (US coasts) | |

Sources not in our plan that look better than ours:
1. Mapterhorn as the DEM front end. It already merges national lidar with GLO-30 under one tile scheme; our plan of GLO-30 plus
   3DEP does this by hand. Check its coverage list (`download.mapterhorn.com`, per `SOURCES.md` fetched about weekly) first.
2. 3DEP lidar point clouds for real bridge deck heights, US only (`server/roadz.py`).
3. Overture PMTiles (vector tiles) for fast small-area reads. Same data as our plan, much less transfer than GeoParquet.
4. National roof and height datasets (3DBAG, German LoD2, Swiss, IGN) if our region is in Europe.
5. Meta/WRI canopy height for tree placement (we plan WorldCover only).
6. `server/dsmground.py` pre-processing for GLO-30 (see section 3.4).

## 3. Roads

Architecture note: BeamNG's terrain is a heightfield with painted materials plus placed meshes. The project first used BeamNG
DecalRoads, then dropped them (a decal re-clips whenever the terrain block moves: 140 ms frames; `docs/ARCHITECTURE.md`
"Why not DecalRoads"). Now at-grade carriageways are painted into the ground photo and material masks
(`BNGE_ROADS_IN_GROUND`, `server/roads.py` near l.250; `server/surface.py` `photo_roads`, `paint_roads`) and the physics ground
is graded under them. Markings, sidewalks, bridge decks and tunnel mouths are meshes (`server/roadmesh.py`). Overture is the
centreline source throughout.

### 3.1 Centrelines to surfaces
- Overture splits segments at every junction, so a junction is a shared end node (`server/junctions.py` docstring).
- Smoothing first: `server/roadsmooth.py` replaces each interior vertex turning by at least `MIN_DEFLECT_DEG` with a tangent arc
  of per-class radius, keeping line ends (the junction nodes) fixed. Reason: vertices every 15-17 m made visible corners
  (Vinnytsia). Applied once when a cell loads (`server/mapdata.py`).
- Each road is clipped to a 256 m tile, RDP-simplified to 0.25 m, given a node at least every 12 m, chunked to 100 nodes
  (`docs/ARCHITECTURE.md` "Roads", `roads.build_tile`).
- Width, in priority order (`server/roads.py`, `server/roadwidth.py`, `server/osmtags.py`):
  1. Mapped `width` (valid 2-40 m, `OSM_WIDTH_M`), else mapped lane count times lane width `LANE_W` (motorway 4.0, trunk 3.8,
     primary and secondary 3.3, tertiary 3.1, else 3.0 m).
  2. Else, in built-up streets, the measured right-of-way (below).
  3. Else the class default `STYLE` (`roads.py` l.79): motorway 11, trunk 9, primary 8, secondary 7.5, tertiary 6.5, residential
     6, living_street 5, unclassified 5.5, service 4, track 3.5, unknown 5, raceway 12, busway 7 m. These are later revised by
     region (`WIDTH_TABLE`, measured on aerials); urban trunks default to 4 lanes, 13.2 m (`URBAN_ARTERIAL`).
  - Slip roads (Overture subclass "link"): one lane plus shoulders, 8.3 m (1 lane) or 13.1 m (2 lanes), `LINK_M`.
  - Overture has a width on about 2 % of segments, so `roadwidth.py` measures one. Every 6 m along a street (10 m clear of each
    end) it casts a ray each way, up to 25 m, to the first building wall. If both rays hit in at least 60 % of cross-sections and
    the distances agree (IQR at most 30 % of the median), the median is the right-of-way. It is split into two sidewalks of 20 %
    each (1.8-4.5 m) and a carriageway of at least 5 m (`split()`), used only where the result is 0.6-3 times the class default.
    Footprints alone are enough.
  - Footways, paths and steps are not drawn as roads (`STYLE` omits them).
- Surface type: paved, cobble, gravel or dirt from OSM `surface` first (`PAVED`, `COBBLE`, `GRAVEL`, `UNPAVED`,
  `roads.py` l.96-115), else a "regional gravel" inference for untagged minor roads (`REGIONAL_MIN_ROADS`; built-up land beside
  a street keeps it paved).

### 3.2 Lanes, one-way, medians, markings
- Lane evidence: `server/roadlanes.py` (validated counts 1-12; highway counts only from the source way, a geometry match or
  agreeing connected approaches; "A nearby road's name alone is not evidence"). Highways with no count default to two lanes per
  carriageway (`PR_CHANGELOG.md`). Mixed lane counts along a merged highway become lane sections (`server/lanesections.py`);
  tapers at bridges in `server/bridgewidth.py`.
- One-way: Overture models a divided road as two one-way segments. Direction comes from `access_restrictions` by heading,
  turned into a `oneway` rule (`docs/ARCHITECTURE.md` "Raised sidewalks", roads cache layer v2). One-way carriageways use
  `ONEWAY_STYLE` (primary/secondary 6.5, tertiary 4.0, residential/service 3.5 m); before that a divided Broadway was drawn 14-15 m
  wide for a real 8-9 m. The median is just the gap between the two carriageways.
- Median barriers (`server/medians.py`, kernel `median_modules`): mapped barriers first, else a rule by median width and country
  practice; none within 4 m of another road's pavement (crossovers, ramps), none in tunnels.
- Markings (`server/markings.py`, `server/roadmarkings.py`; `roads.py` `CENTRE`, `EDGE_LINE`, `LANE_LINE`): by country from national
  manuals (`docs/research/2026-10-28-road-markings-standards.md`). Centre lines on primary to tertiary, trunk and busway; edge lines on
  those plus motorway; lane lines where the driving width holds 2+ lanes a direction. Dashes are cut into real geometry by a kernel
  (`earthfast.dash_pieces`) because the stock dashed decal restarted its cycle at every tile edge. Stop lines 1 m before crosswalks;
  give-way lines at roundabout entries (`server/roundabouts.py`, which also builds island aprons and planter curbs).

### 3.3 Junctions (the hard part)
There is no single "intersection polygon" step. At-grade junctions are handled in three layers.
1. Overlap, then round the corners (kernel `junctions_find` in `native/earthfast/src/`, glue in `server/junctions.py` and
   `server/roadcorners.py`):
   - Find nodes: centreline vertices of two or more roads within `NODE_TOL` 0.5 m form a node. Nodes within `MERGE_M` 3 m, or
     joined by a connector no longer than `CONNECTOR_WIDTHS` (1.0) times the wider road's width, are one junction. This fixed an
     offset junction and a five-way at Fells Point that was several nodes a few metres apart. A road with both ends in one junction
     is internal.
   - Sort branches: each road leaving the node is placed by the angle of its point `BRANCH_M` 10 m out, seen from the junction
     centre. A comment says direction alone interleaves branches wrongly at a merged junction.
   - Each pair of neighbouring branches whose angle lies within `CORNER_ANGLES` (15-150 degrees) gets an arc tangent to both
     carriageway edges. Radius by the larger road's class (`RADII`: residential, service 3; tertiary 4.5; secondary, primary 6;
     trunk 8 m; curbless rural `PAVE_RADIUS` 6, 12 where a major road meets). Acute corners (under `ACUTE_DEG` 50) shrink the radius
     so the tangent point stays within 9 m; the radius is retried at 100 %, 50 %, 25 % until it fits. Output: the arc, the asphalt
     fill polygon between arc and old square corner, sidewalk cut points, crosswalk and ramp positions.
   - Corners are only built when checks pass (branches longer than the tangent points, corner asphalt within 20 m of the node,
     nothing of the slab on another road). A 36-tile survey of odd junctions (skewed multiway, short connectors, roundabouts,
     one-way pairs) cut "corners on carriageways" from 50 to 4. When checks fail the sidewalk ends in a plain cut.
   - Curb extensions (bulb-outs) are coded but off since GitHub #208 (they appeared on streets with no parking).
2. Height agreement: roads near each other blend their graded targets by `1 / (1 + (d / BLEND_R)^2)`, `BLEND_R` 4 m, minimum
   transition 5 m (`server/grading.py`). Added after a car flipped where two close roads jumped heights at a core edge.
3. Bridge junction fields (`server/roadmesh.py` `_JunctionSurface`, `_junction_surfaces`, `JUNCTION_*` constants, kernel
   `junction_groups`). Where 3-8 short bridge parts (each at most 60 m) meet with matching endpoints they share one triangulated
   height surface on a 2 m lattice in a road-relative basis (so neighbouring tiles triangulate identically), arm ends pinned within
   1 cm to their approach heights. Joints a few metres apart are clustered into one field (up to 40 parts, 120 m). Reason: separately
   sloped slabs overlapped with a 0.36 m spread; after the fix 0 of 510 samples exceed 1 cm (`docs/BRIDGE_JUNCTION_VALIDATION.md`,
   Swiss fork at 46.66729 N 7.72157 E; "physical driving in BeamNG remains unverified").
Not determined: the Rust body of `junctions_find`; I read only its docstring summary (`junctions.py` l.70-110).

Note: `docs/ARCHITECTURE.md` says corners between 35 and 150 degrees; `junctions.py` `CORNER_ANGLES` is 15-150 (acute handling added later).
I followed the code.

### 3.4 Fitting roads to terrain (`server/grading.py`, `docs/ARCHITECTURE.md` "Ground graded under roads")
It edits the heightfield (cut and fill), not just draping. Entry points to read: `grading.Grader` (one per anchor, `apply()` grades points,
`plans()`), `_Planner` (one per planning region; `_plan`, `_make_cell`), `GradedDem` (drop-in for `dem.Dem` whose `sample()` is graded), and
the kernel `grade_points` (`native/earthfast`). Per road:
- Along: DEM every 2 m (`PROFILE_STEP`), median filter (`MEDIAN_M` 24 m), then Gaussian. Sigma by class: 12 m default (`SIGMA_M`);
  40 m for motorway, trunk, primary (`SIGMA_MAJOR_M`; 12 m kept every bump of a 30 m surface model, GitHub #266 and #335);
  secondary 25, tertiary 20, unclassified 16, residential 14 (`CLASS_SIGMA_M`); dirt 6-16 m.
- Across: flat over the core (carriageway as a city street would have it, parking included, plus `SHOULDER_M` 1 m, or sidewalk plus
  0.5 m on classes with sidewalks), then back to natural ground at 1:2 (`SLOPE_RUN` 2 times the height difference), clamped to
  2-12 m. Cuts deeper than 2 m (`WALL_CUT_M`) get a retaining wall at the core edge.
- Physics ground is raised 4 cm under roads (`ROAD_LIFT`) so the mesh sits where tyres touch; markings 1-2 mm above.
- Banking only on curves (`docs/I80_BANKING_FIX.md`): `e = 0.08 * min(1, r_min / R)`, `r_min = v^2 / (127 (0.08 + f))`, 110 km/h
  motorway design speed, f = 0.10, cap 8 %. First version used a 12 m curvature stencil on sparse 90-114 m map chords and produced
  0-to-8 % bank pulses every ~3 s at 70 mph. Fix: curvature over +/-100 m, 100 m runoff, 12 m Gaussian on the bank profile, fade to
  zero over 100 m at bridge ends. Max bank change fell from 0.445 to 0.035 percentage points per metre; centreline heights unchanged.
- Avoiding steps: plans are made per region in a fixed frame and cached (`server/geotiles.py`), so seams and anchors agree. Same-road
  pieces are welded over 20 m (`WELD_TAPER_M`), a plan is carried 4 m past an end (`EXTRAP_M`). Centreline second-difference p99
  went 0.17 to 0.027 m per metre. The block, the near mesh and the road mesh all sample the same graded function (agreement within
  0.01 mm).
- Side-by-side carriageways (`CORRIDOR_*`): a road within 6 m of another running within 45 degrees may differ by at most 0.4 m per
  metre of gap, up to 3 m; more is "two levels (or bad data)" and is left alone.
- Opt-in constrained solver (`BNE_CARRIAGEWAYS=on`, `server/carriageways.py`, `docs/CARRIAGEWAY_SOLVER.md`): per cluster of
  motorway/trunk chains, a quadratic program: minimise squared deviation from DEM targets plus a length term plus a curvature term,
  subject to maximum grade, vertical-curve K, clearance over lower roads, equal heights at branch points. Clarabel (Rust). Reason:
  mapped bridge ends sit on embankment slopes, so the road dived into a bridge and the deck dropped to meet it (Perth, 1-2.5 m).
  Still opt-in; "No BeamNG runtime validation was available for this contribution."
- Low-resolution elevation: on GLO-30 (surface model with buildings and trees) `server/dsmground.py` first runs a morphological
  opening (window 400 m, cut threshold 2 m, max cut 45 m, skipped over mountains by relief) to remove blocks and tree stands.
  Reason in its docstring: a Mexico City square read 9-20 m below the surrounding blocks and graded roads ran in trenches. Where
  only coarse DEM exists, measured road Z (`server/roadz.py`: France, Norway, Hong Kong) overrides road heights. The heavy smoothing
  above is the main defence against noise.

### 3.5 Bridges, tunnels, overpasses
- Level data: Overture marks bridges and tunnels as `between` ranges (fractions of the line) with level rules; OSM `layer` is read by
  `tag_level_ranges` (`server/roads.py` `level_ranges` l.393, `tag_level_ranges` l.1301). `level_ranges`, `ground_parts`, `bridge_parts`
  split each segment. Earlier, "the rule covering the largest share decided the whole segment, so a street with a few metres of bridge
  was dropped whole." Local level transitions are now kept (`docs/TAIWAN_BRIDGE_LEVELS.md`: the old code promoted a level-2 piece of
  a ramp to the mainlines' level 3, which removed the deck-over-deck clearance).
- Deck height: the abutments' ground heights weighted by 1/distance along the chain, never below ground + 5 cm, smoothed like a road
  profile. Over a road crossing under it the deck keeps 6 m usable headroom under the lowest girder (deck top 8.35 m above the lower
  road), held for 20 m each side, then tapered (`docs/BRIDGE_CLEARANCE.md`; first version was 6.5 m). Stacked decks are solved together
  with the higher level clearing the lower, iterated. Measured heights override where available.
- Missing bridges: `server/gradesep.py` can infer a bridge where two ground lines cross with no junction and the DEM shows one higher,
  but its default mode is now "tunnels" only (an underpass mapped as the lower road's short tunnel), because reading eight neighbour
  cells cost 7-12 s on the first road tile. Tunnel lids are put back over cut-and-cover trenches the bare-earth DEM leaves open
  (`server/tunnellids.py`, GitHub #1083). A short ground gap between a portal and a bridge becomes bridge (`_portal_decks`).
- Meshes: deck is an opaque concrete slab 1.2 m deep with girders (`roadmesh.deck`); tunnels are tubes with portal fitting
  (`server/portals.py`); tunnels under water are dropped (GitHub #128). Bridge and tunnel parts are not graded; streets under a deck are
  dipped to clear it (`_lower_underpasses`).

### 3.6 AI traffic metadata (`server/navgraph.py`, mod `navgraph.lua`, `docs/ARCHITECTURE.md` "Parked cars and traffic")
- Not decal roads. It builds BeamNG's own AI graph and injects it with `map.reset(customNodes)`. (DecalRoads were only visual here,
  drivability -1.)
- Nodes: Overture connector ids (`c<id>`, same in every window), plus simplified shape points and splits of edges over 80 m; built for
  roads within 1100 m, about 600 nodes per 512 m block.
- Edge fields: half width (the measured widths from `roadwidth.py`; class defaults made AI lanes run over kerbs in London), lanes per
  direction at 3.3 m, one-way direction, speed limit (mapped, else US class defaults, town arterials capped). Driveways, parking aisles,
  sidewalks and crossings are excluded. Nodes on bridges take deck heights.
- Junction controls come from the same rule as the signal and stop-sign props (`furniture.junction_controls`): per approach a stop point
  2 m before the junction's widest road edge, travel direction, phase, head transform. Fells Point: 51 junctions, 132 approaches.
- Lessons: offset streets split one intersection into connectors metres apart, so a car met the next stop line behind it and waited
  forever; fixed by `SHORT_APPROACH_M` 15 m (no stop on an approach from another connector under 15 m away). Cars stuck for 45 s are
  respawned. Road rules (left-hand traffic, turn on red) come from the nearest airport's country.
- For us: SA path nodes are the equivalent. Useful: node per connector, width and lane fields, the short-approach rule.

## 4. Buildings (`server/buildings.py`, 7796 lines; `docs/ARCHITECTURE.md` "Buildings")
- Input: Overture footprints (outer ring, counter-clockwise), `building_part` layer for podiums and towers, height, `num_floors`,
  `min_height`, `roof_shape`, `roof_height`, class, name. Rings are simplified to at most `MAX_VERTS` 64 vertices, vertices under 0.35 m
  off a line dropped, footprints under 12 m2 skipped (`MIN_AREA_M2`).
- Triangulation: ear clipping in Rust (`buildings.triangulate`, l.787); "fewer if the ring is not simple: the rest is left out".
  Checked: there is no self-intersection repair. `clean_ring` (l.774) calls the Rust `clean_ring_core` (simplify, dedupe, cap vertices, force
  counter-clockwise; Rust body not read), and a grep of `server/*.py` and `native/earthfast/src/` for `make_valid`, `is_simple`,
  `self_inter`, `buffer(0` found nothing for footprints. A bad ring just loses triangles. Courtyard holes are handled
  (`native/earthfast/src/roofs.rs`, `_holed_lid`).
- Height when absent (`plan`, l.995): `FLOOR_M` 3.0 m per storey, 4.2 m for a shop's ground floor. Storeys by class and footprint: sheds 1,
  row houses 2-4, houses 1-2, apartments 3-5, others 2-4; density and region adjust (`west_town`, `district_town`). A mapped height or
  floor count wins. A machine-learned height (Microsoft, Google) is "the footprint's average, not its top"; against mapped floors, one
  giving under 2.2 or over 6.0 m a floor (`ML_FLOOR_M`) is discarded and floors decide (research 2026-11-10: Manhattan came out at a
  median 1.57 m a floor). Special classes: churches, hangars 12 m, terminals 13 m, garages 4-5 floors, round tanks and silos by diameter,
  open canopies 4.5/2.6/2.8 m.
- Roofs: flat, gabled 32 degrees, hipped 26, half-hipped, pyramidal, skillion 12, mansard 68/18, gambrel 55/25, barrel, dome, and a
  straight-skeleton roof (`_skel_roof`). Pitched only for detached houses and small sheds whose oriented box fills at least 80 % of the
  footprint; flat when attached. Overhang 0.35 m. Measured roofs (3DBAG, LoD2, BD TOPO) replace predictions where available.
- Materials: stock window-sheet textures, one 256 px band per floor style, 12 m of wall per 1024 px, whole bays per wall so no window is
  cut at a corner; vertex colour tint and +/-6 % brightness per building; brick share by region; OSM colours and build year
  (`osmcolours.py`, `osmyears.py`). All choices are hashed from the feature id, so a building looks the same from any viewpoint.
- Extras on near tiles: cornices, roof clutter, front doors on the wall facing the nearest road, porches, stoops, shop sign bands,
  driveways.
- LOD and counts: one mesh per 256 m tile with one primitive per material, `MAX_MESH_VERTS` 60000, 5-13k triangles per tile in dense
  Fells Point, about 0.5 s per tile to plan. A "lite" mesh (no bays, cornices, porches) is used for far tiles out to 1600 m and as the
  engine's camera LOD below `BLD_LOD_PX` 2700. I found no hard building-count cap; the budget is per-tile vertices plus the mod's
  scheduler (`mod/beamng_earth/.../roads.lua`, not read in depth).
- Sloping ground: min and max ground under each footprint (`gmin`, `gmax`). Floors stand on the highest ground (`base_z`); walls reach
  `SKIRT_M` 3 m under the lowest ground (10 m for lite far tiles) so no gap shows where the drawn terrain is coarser than the heights used
  (user report "buildings floating", 2026-10-18). Exception: a building over a tunnel portal stands on the lowest ground. `shells.close`
  caps the bottom.
- Interaction with other layers: passages cut where roads or bridges run through (`_passages`, `_road_passages`), buildings on decks
  lifted (`on_deck`), twin footprints dropped (`_drop_twins`), ML false positives over water or bridges removed (`_ml_false`), buildings
  on rail beds dropped (`on_rail_bed`), mapped 3D landmarks (3dmr.eu) replace boxes.

## 5. Sidewalks, footpaths, vegetation, other
- Sidewalks (`server/sidewalks.py`): a profile swept along each road: 15 cm curb face, 2 cm batter, bevelled nose, 15 cm top band, slab
  rising 1.5 % away from the road. Cut at crossings; corners, crosswalks and 1:12 curb ramps with tactile pads from `junctions.py`; storm
  drain inlets every ~90 m. Only on town classes (`SIDEWALK_CLASSES`: residential, tertiary, secondary, primary, unclassified,
  living_street). Divided urban trunks get one on the curb side. Separate footpaths are not drawn as roads; walkway bridges are
  (`server/footbridges.py`); European walks in `server/europewalks.py`.
- Vegetation (`server/vegetation.py`): CHM local maxima become trees (crown about 0.12 h + 1 m), not on buildings, roads or water; bushes
  below tree height; Koppen climate zone picks species; street trees every 11 m on half of town streets (`server/furniture.py`).
- Street furniture: lamps every 30-40 m by class, wooden poles with sagging wires, hydrants every 120 m, signals, speed signs, highway exit
  and direction signs, mile markers, guard rails, delineators, rumble strips.
- Water: sea carve from bathymetry (`server/seacarve.py`); rivers and lakes from Overture water. Land use: parking lots become asphalt,
  built-up land the dirt layer, WorldCover to ground materials.

## 6. Tiling and streaming
- Road and building tiles: 256 m squares in an ENU frame around an anchor; the server keeps tiles within 640 m of the player and drops
  them beyond 960 m (`docs/ARCHITECTURE.md` "Roads"). Above 25 m/s tiles are built along the car's path up to 30 s ahead (max 5 km),
  160 m either side (`roads.py` `FAST_MS`, `LEAD_S`).
- Data cells: Web-Mercator z14 tiles (about 1.9 km at 39 N); each feature is built exactly once by an owner rule; content is a
  deterministic function of cell key and release (`server/mapcells.py`, `mapdata.py`).
- Ground: a 1 km physics TerrainBlock (1 m or 2 m lattice, `server/heightmap.py` `SQUARE`) that moves with the player; visible ground as
  a quadtree of render-only tiles (`server/farfield.py`): level L is 256 x 2^L m wide, L0 256 m to L9 131 km, 64 x 64 cells plus a skirt
  (max of 2 m, 2 % of size, 2.5 x error + 1 m) so neighbours at different levels never crack. Refine while the player is closer than
  K(L) times the size, 25 % hysteresis, the parent stays until its children are in, swaps by vertical crossover. Range 80 km square
  (optional line-of-sight horizon disc). The edge is hidden by distance, fog and atmosphere, not by a mask.
- Numbers: 64-cell tiles cut the tile count at 134 m/s from about 850 to about 305 (`docs/ARCHITECTURE.md` "v1.4 M1").
- What transfers to our 6 x 6 km box plus 20 km static ring: none of the streaming code (we build offline). Ideas that do: skirts on every
  tile edge, vertex spacing growing with distance, one shared height function for near and far meshes so they agree, hashed per-feature
  randomness, a cheaper "lite" building mesh beyond ~1.6 km. Their edge hiding (fog and distance) is weaker than our datum plus panorama
  plan.

## 7. Hard-won lessons (CHANGELOG.md, docs/, code comments)
- A DEM that is a surface model puts roads in trenches or on rooftops: filter first (`server/dsmground.py`; Mexico City, Botafogo).
- Sparse polylines break anything curvature-based: banking pulses at I-80 (`docs/I80_BANKING_FIX.md`) and visible bend corners
  (`roadsmooth.py`). Smooth first, measure curvature over 100 m or more.
- Mapped bridge ends sit down the embankment, so roads dive and decks drop (`carriageways.py` docstring; CHANGELOG "roads dug too deep
  under an overpass whose map line ends down its embankments", PR #736). Underpass dips plus a clearance floor beat following the DEM.
- A short bridge inside a long segment must not drop the whole segment, nor lift the whole piece to the highest level
  (`docs/ARCHITECTURE.md`, `docs/TAIWAN_BRIDGE_LEVELS.md`).
- Inferring missing bridges from the DEM works but was costly in neighbour-cell reads, so it is mostly off (`gradesep.py`).
- Overture default widths are wrong in towns (a 25-30 m square drawn 10.6 m): measure from footprints. NAIP colour failed because asphalt,
  concrete and roofs are the same grey (`roadwidth.py`).
- Divided roads are two one-way segments; drawing each at full width doubled them.
- One intersection is often several nodes metres apart (offset streets): merge by distance and connector length, and ignore stop lines on
  approaches shorter than 15 m (AI waited forever).
- Machine-learned building heights are footprint averages; mapped floors beat them (`buildings.py` `ML_*`). Overture mapped heights: 2 % in
  Fells Point, 50-80 % in towns.
- Buildings float on slopes and beside cuttings unless skirted (CHANGELOG l.312, 1557, 2010, 2110).
- Buildings over roads, bridges, rails, tunnel portals and on decks need special cases or they stand in carriageways.
- Heights that jump between close roads flip cars; blend them.
- Floating-point reproducibility across Windows, Linux and CPUs was a real bug source (FACTS_FORMAT 23, GitHub #1169; `math.fsum` in
  `docs/ARCHITECTURE.md` "Map data"): use exact sums wherever tiles must agree.
- Overlapping translucent surfaces draw in the wrong order inside one mesh; they made asphalt opaque (`roads.lua` `M.OPAQUE`) and use
  1-2 mm lifts for markings. A warning for SA about coplanar road overlays and z-fighting.

## 8. What this means for our generator

A = idea we can reimplement. B = needs their code or data.

Roads, in order of value:
1. A. Smooth each road along its length before grading: sample the DEM every 2 m, median then Gaussian with sigma by class (motorway,
   trunk, primary 40 m; secondary 25; tertiary 20; residential 14), then cut and fill flat across carriageway plus 1 m shoulder and ramp
   out at 1:2 over 2-12 m. Cheap in NumPy and rasterio; the most visible quality win; values are field-tested.
2. A. Merge junction nodes within 3 m (or joined by a short connector), sort branches by angle at 10 m out, and round corners with
   tangent arcs (radius 3 residential, 4.5 tertiary, 6 primary/secondary, 8 trunk; skip outside 15-150 degrees; shrink under 50 degrees).
   Shapely plus arc maths reproduces it. Use this as the junction-polygon stage we planned.
3. A. Blend heights where roads are close (`1/(1+(d/4)^2)`, minimum 5 m transition) and weld same-road pieces over 20 m so no steps appear at
   junctions or tile seams. Cheap; it fixed the only "car flipped" failure they logged.
4. A. Measure street width from building footprints when no tag gives it (ray every 6 m, 25 m reach, 60 % hit rate, IQR at most 30 %).
   Pure Shapely and NumPy; helps pick SA's road texture by lane count. Also use one-way widths for split carriageways.
5. A. Smooth map polylines with tangent arcs at vertices first; skip banking (SA has none).
6. A. Bridges: split segments by level range; deck height as 1/distance-weighted blend of abutment ground heights, never below ground +
   5 cm, with at least 6 m headroom over any lower road; stacked decks solved by level order. Simple SA deck objects fit; the clearance
   rule is the part to copy.
7. A. Path nodes: one node per Overture connector, with width, lane and one-way fields, and drop stop lines on approaches under about 15 m
   from the next connector.
8. B. Real bridge deck heights from 3DEP class-17 lidar (`server/roadz.py`, `native/earthfast/src/roadz.rs`, laz-rs Apache-2.0). US only. We
   can reimplement with laspy or PDAL. The carriageway QP solver (`server/carriageways.py`, Clarabel) is optional and unvalidated even in
   their game; skip for v1.

Buildings, in order of value:
1. A. Height rules: mapped height, else mapped floors times 3 m (4.2 m for a shop ground floor), else class and footprint heuristics; discard
   ML heights whose per-floor value is outside 2.2-6.0 m; hash all random choices from the feature id for reproducible output.
2. A. Pitched roof only for detached buildings whose oriented-box fill is at least 80 %; flat otherwise or when attached. SA's model budget
   will probably force flat roofs on generated boxes.
3. A. Slope placement: floors at the highest ground, walls skirted 3 m below the lowest ground.
4. A. Footprint hygiene: simplify at 0.35 m, cap 64 vertices, skip under 12 m2, drop twins, drop or notch buildings that cross roads, bridges,
   rails. Add `shapely.make_valid` ourselves, since their code only drops bad triangles.
5. A. Use Overture `building_part` for stepped or tall buildings.
6. B (data). Measured roofs and heights from 3DBAG, LoD2 shards, IGN BD TOPO if our region is in Europe (shards live in the separate
   BeamNG.Earth-data repo, not in this checkout; I did not check its licence).
7. B (code, MIT). `server/dsmground.py` to remove buildings and trees from GLO-30 inside a built-up box. `roadwidth.py`, `junctions.py`,
   `grading.py`, `buildings.py` are MIT too but sit on `fast`/`dnp` and Rust kernels; port by reading.

Data to adopt: Mapterhorn (check coverage before writing our own merge), Overture PMTiles for fast reads, 3DEP LAZ for bridges (US),
Meta/WRI canopy height for trees. Avoid Sentinel-2 cloudless 2023 (NC-SA). Treat anything derived from Overture or OSM as ODbL.

Not determined: Rust kernel contents; the separate BeamNG.Earth-data repo; contributor CLAs; in-game behaviour (several features, such as the
bridge junction fix and the carriageway solver, state they have only offline tests); the Lua mod in depth.
