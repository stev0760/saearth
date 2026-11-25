# Spike 18: facades, building classes, shapes and stock stand-ins

Date: 2026-11-25 (night, unattended). Result: generated buildings are textured from the
user's own install (walls in bays and storeys, shopfronts, doors, garage and loading
doors, shingled, slate, metal and tar roofs), untyped footprints take a class from the
land use around them through a regional preset, and the cheap shape upgrades are in
(eaves with soffits, gable ends, porches, stoops, chimneys, parapets, steeples, loading
docks, walk-out storeys on hillsides). Two small churches are a stock country church.
Seen in game in unattended runs; what was only inferred is marked as such.

The owner's words that started it: "after the initial novelty wears off, the world is
not nice to look at... Nothing is textured yet, and thus makes landmarks and areas
somewhat hard to distinguish"; "World assets, buildings, and general feel still feel
extremely generic and empty"; "the lamps with 2 globes... feels very rural PA small
town-like"; "I'm very curious to see what can be done with the structures... where we
see what can be leveraged from the original assets."

## What was run

All runs build the Lock Haven map with the full layer set and the railway options of
the build the owner plays:

    bash tools/spikes/shoot.sh realterrain <label> --lod-col \
        --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000 \
        --roads --water --buildings --props --surfaces --tree-lods --zones --parked \
        --airfield --rail-freight-only --rail-boxcars --rail-max-speed 12 [options]

| Label | Options | What it is |
|---|---|---|
| `fac-before` | `--shots looks` (facades did not exist yet) | the map as it was, with the new building views |
| `fac1` | `--facades --shots facades` | first textured build |
| `fac2` | `--facades --standins --shots looks` | tar roof and shopfront fixes, stand-ins, sweeps |
| `fac3` | `--facades --standins --shots facades` | walk-out storeys, plain flat roofs, stand-in views, town sweep |
| `fac-before2` | `--shots facades` (facades still off by default then; today `--no-facades`) | the town sweep without facades |
| `fac-best` | `--shots looks` (facades and stand-ins now default) | stoop and porch fix on slopes |
| `fac-before3` | `--no-facades --shots facades` | before pictures for the new cameras (second neighbourhood, row of houses, industry and church backed off) |
| `fac-final` | `--shots looks` | the same build with the new cameras and views of a dock, a porch and a parapet block; left installed with the places file |

Pictures are in `local/shots/<label>/`; before/after pairs side by side in
`local/shots/compare-18/`.

The new `facades` shot group (also part of `looks`, `tools/spikes/looks.py`
`building_views`) is picked from the layers, never from coordinates: the street in
front of the town hall and a low view over it, the largest row of attached buildings,
the residential street with the most machine-mapped footprints within 60 m (this finds
the new neighbourhoods south of North Fairview Street), the largest industrial area,
the campus, the largest church, a high view over the town, each stock stand-in, and a
low camera sweep through downtown (25 m over the ground, west to east, 1400 m in 24 s)
for the frame rate where the buildings are densest.

## 1. Facades and roofs

### How

- **Looks from the install, names only in the repo.** `data/textures/stock-looks.txt`
  has a new buildings section: plain walls, *sheets* (stock textures that already show
  one bay of one storey with its windows), *pieces* (windows and doors, with their
  real width and height, new `height=` field) and roofs, each with its size in metres.
  The build reads them from the user's `gta3.img` (`saearth.catalog.looks`), copies
  the stock ones byte for byte and composes the rest in memory
  (`saearth.generate.facades`): a bay is the plain wall tiled a whole number of times
  with a piece pasted in (a window at sill height, a door, two shop windows, a garage
  or loading door at the bottom). Everything goes into the map's one TXD,
  `saeground.txd`, in the build folder only.
- **Bays and storeys** (`saearth.generate._facademesh`). Every wall edge gets a whole
  number of bays (`round(length / bay)`, at least one), so no window is cut at a
  corner. Each wall is split into bands: a foundation strip below the floor, the ground
  floor (on the street side: door, shopfront, garage or loading doors), the upper
  storeys repeating one texture per storey (V runs downwards, as the texture rows do),
  and a parapet strip on flat roofs. Party walls (an edge along an attached neighbour,
  sampled at three points), edges under 1.6 m and gable triangles get the plain wall.
- **Street side.** `building_class.road_fronts` finds each building's nearest street
  (not a motorway, driveway or track) within 60 m: the direction, the setback from the
  outline to the street's edge and the side. The wall edge facing it best gets the
  door (middle bay), the shopfront (every bay, the middle one a shop door, only when
  the street edge is within 8 m), the garage doors or loading doors (every other bay).
- **Colour.** Vertex colour stays as paint and shading: `128 * paint / wall mean *
  sun shade`, so the wall pixels show at the paint colour on average and windows and
  doors keep their own relative brightness. The paint is one of the facade's tints
  (white, cream, pale yellow, grey, pale blue, sage, tan for clapboard; four brick
  reds), picked per building, with a 5 % brightness variation.
- **Consistency.** The wall set and roof look are seeded by the building's attached
  row (union-find over outlines within 0.7 m; 48 rows in Lock Haven), so a row or a
  main-street block shares its brick and roof; the paint is seeded by the building's
  own ID, so the row still varies a little. Every choice is SHA-256 of a stable ID.
- **Roofs** by roof shape and class: pitched roofs pick from asphalt shingles (four),
  slate and metal; flat roofs from a light and a dark (tar) version of one smooth roof
  texture.

### Stock textures used, by name (all read from the user's `gta3.img`)

| Look | Texture (TXD) | Size |
|---|---|---|
| clapboard sheet (one window per bay) | des_geywin1 (des_geyser) | 3 x 3 m |
| brick house sheet (two windows) | sw_brick05b (cunte_cop) | 4 x 3.2 m |
| brick main street, arched windows | sf_windos_14b (chinatownsfe) | 4.4 x 3.8 m |
| brown brick, arched window | des_roswin4 (des_stownmain1) | 2.4 x 3.4 m |
| stone, two tall windows | sf_windos_13a (chinatownsfe) | 4 x 3.8 m |
| plain clapboard grey / tan / white | des_greyboards (des_ntown), tanboard1 (ce_burbhouse), ws_vic_wood1 (ce_pizza) | 2 to 2.5 m |
| plain brick red / old / white | sw_brick05 (cunte_cop), ws_oldredbrick (junkpiles), sw_brick04 (ce_bankalley2) | 2.4 to 4 m |
| stone, stucco, concrete | sw_wallbrick_06 (cw2_photoblockcs_t), sun_plasterwall (eastls4_lae2), concretewall22_256 (cunteroads3) | 2.5 to 3 m |
| metal, ribbed metal | ws_corrugated2 (des_bigearstuff), corr_2_plaintiledblue (des_factory) | 2 m |
| barn boards red / weathered | darkplanks1 (cunte_house1), sw_barnwood1 (sw_farm1) | 2.5 m |
| windows | des_whitewin1 (des_nstuff), des_ntwnwin3 (des_ntown), des_ntwnwin2 (des_nstuff) | 0.85 x 1.6 m, 1.3 x 1.4 m |
| shopfront, shop door | des_creamshopwin (des_ntown), des_creamshopdoor (des_damquay) | 1.7 x 3.3 m |
| house doors | sw_door13 (cunte_blockammo), des_greendoor (des_nwtown), des_ntwndoor1 (des_ntown) | about 1 x 2.1 m, 1.3 x 2.7 m |
| church door, garage door, loading door, barn door | ws_wood_doors2 (sw_church), ws_garagedoor3_white (counte_b2), LoadingDoorClean (des_factory), sw_barndoor2 (cw2_photoblockcs_t) | 1.9 x 2.6, 2.6 x 2.1, 3 x 3, 2 x 3.2 m |
| roofs: shingles dark / grey / blended / brown, slate | shingles1 (des_geyser), shingles2 (des_stownmots1), shingles5 (cw_truckstopcs_t), comptroof4 (ganghouse1_lax), hc_roofslates (countryclub_sfs) | 1.5 to 3 m |
| roofs: metal, flat (light and tar) | sw_corrugtile (des_byoffice), corr_2_plaintiledblue, sw_flatroof01 (desn2_stud) | 2 to 6 m |

Chosen from contact sheets of the install's textures (decoded into the scratch folder
only: walls, windows, doors, shopfronts, roofs, glass) and the seam test of spike 16
(mean difference between opposite edges of a tiling texture). Tried and dropped:
`ws_rooftarmac1` for tar roofs (read as camouflage from the air, `fac1/bld_row_air`),
`ws_rooftarmac2` (a blue crackle, `fac2/bld_row_air`), `des_woodshopwin1` for
shopfronts (bright orange, `fac1/bld_row_street`), `concreteblock_256` (its top and
bottom edges differ by 205 grey levels).

### Seen in game

- Main street reads as a brick downtown: two-storey blocks with arched upper windows,
  cream shopfronts along the pavement, a stucco building beside them
  (`fac1/bld_row_street`, `fac-best/bld_row_street`).
- Houses read as clapboard houses in several paints and as red brick houses, with
  shingled and slate roofs, chimneys and porches; garage blocks with roll-up doors
  (`bld_houses_street`, `bld_houses_air`).
- The campus reads as brick and stone halls (`bld_campus_street`).
- Flat roofs read as plain grey roofs from the air after the second change
  (`fac3/bld_downtown_low`).
- No crash, no missing texture (no white or black surfaces) in any run.

## 2. Building classes

`saearth.generate.building_class.classify_buildings`, rules from the preset, first
match wins, the rule recorded on the building (`Building.inferred_class`,
`class_reason`; the mapped `type_class` is never changed, so an edit can replace the
inferred class later):

1. a name with a phrase of the preset's list (church, school, fire company, ...);
2. an outbuilding: under 60 m2, within 12 m of a house-sized footprint at least 1.8
   times larger: a garage (from 18 m2) or a shed;
3. the smallest land-use area holding the centroid (campuses count as `campus`), by
   footprint area: residential land gives shed, garage, house, then apartments above
   400 m2 (the owner's choice: unknown types follow the land use);
4. outside land use, a footprint of 100 m2 or more within 10 m of a main road with at
   least two commercial neighbours within 60 m: a main-street block;
5. outside land use, the land use most typed neighbours within 80 m vote for (at least
   three votes and half of them);
6. else the earlier rule by footprint area.

Lock Haven (5109 untyped footprints): residential land 3830, outbuilding 432,
neighbours residential 136 and commercial 25, industrial land 42, park 14, commercial
land 11, main street 8, cemetery 2, size 480. Classes before and after:

| Class | Before (size rule) | After |
|---|---|---|
| house | 4229 | 4283 |
| garage | 506 | 579 |
| commercial | 390 | 221 |
| apartments | 48 | 131 |
| shed | 117 | 40 |
| industrial | 40 | 67 |
| civic | 12 | 21 |

The 129 "commercial" boxes in residential land of spike 15 are now apartments (above
400 m2) or houses. The class drives the height rule too, so heights changed with it.
Mapped buildings (OSM classes, 449) are unchanged.

## 3. The regional preset

`data/presets/ne-us-small-town.txt` (names only; parser `saearth.generate.
building_preset`, format in its docstring). Another region is another file with the
same entries (`--building-preset <name>`).

| Class | Wall sets (weight) | Roofs | Street side | Extras |
|---|---|---|---|---|
| house, residential | clapboard 6, white clapboard 2, tan clapboard 1, brick 2 | shingles dark 3, grey 3, blended 2, brown 1, slate 1 | door | porch 55 % (45 %), chimney 50 %, eaves 0.4 m |
| terrace | brick 3, brown brick 1, clapboard 1 | tar 2, light 1 | door | parapet 0.5 m |
| apartments | brick 3, brown brick 1, clapboard 2, white brick 1 | light 2, tar 1 | door | parapet 0.6 m |
| garage | clapboard (three paints) | shingles; pitched up to 8 m span | garage doors | eaves 0.25 m |
| shed | barn boards 2, clapboard 1 | metal, shingles; pitched | none | |
| commercial, retail | arched brick 3, brown brick 2, brick, stone, stucco, white brick | light 2, tar 1 | shopfront within 8 m, else door | parapet 0.9 m |
| industrial, hangar | metal 3, ribbed metal 2, concrete, brick mill | light, tar, metal | loading doors | loading dock, parapet 0.3 m |
| church | stone 2, brick 2, white clapboard 1 | slate 2, shingles 1; pitched 45 degrees up to 24 m span | church door | steeple |
| school, university, civic, hospital | brick, arched brick, stone, white brick, concrete | light, tar | door | parapet 0.8 to 0.9 m |
| farm | red barn 3, weathered barn 1 | metal, shingles; pitched 35 degrees | barn door | |

Plus land-use rows per kind, the classes that vote for a land use, the outbuilding,
neighbour and main-street rules, the name phrases and the stand-in models.

## 4. Shapes

Generated per building from its style, collision kept simple (walls and a flat top as
before; only the church tower and the loading dock add boxes):

- pitched roofs overhang by 0.4 m (houses) at the same pitch, with soffits underneath;
  gable ends are wall triangles in the plain wall;
- porches on houses with a pitched roof and at least 3.2 m of setback: a deck on the
  street side at the door, a sloping roof in the house's roof look on two or three
  posts;
- stoops (a concrete step at the door) on other houses with a door;
- chimneys on pitched roofs (brick);
- parapets round flat roofs, with inner faces;
- church towers on the end of the nave facing the street (outside the nave when the
  setback allows), with a slate spire;
- loading docks along the street side of industrial buildings;
- walk-out storeys: where the ground under a building falls more than 1.8 m, the wall
  below the floor is drawn as more storeys of the facade instead of a concrete plinth,
  which read as a grey wedge on steep streets (`fac2/residential_air`); stoops are left
  out where it falls more than 1.2 m and porches beyond 1.8 m (tall concrete pillars,
  `fac2/bld_houses_street`).

Triangles added, from the build that is installed (`fac-final`):

| Part | Triangles |
|---|---|
| walls (bays, gables, plain walls) | 114,156 |
| porches (deck, roof, posts) | 42,692 |
| foundation strips | 35,248 |
| roofs | 26,705 |
| walk-out storeys | 19,494 |
| eaves (soffits) | 18,414 |
| chimneys | 17,370 |
| parapets (both faces) | 15,680 |
| stoops | 11,560 |
| door, shop, garage and dock bays | 10,136 |
| canopies and posts | 4,336 |
| steeples | 204 |
| loading docks | 170 |
| **all buildings** | **316,165** (89,642 before: 3.5 times) |

Largest tile model: 14,112 vertices, 9,170 faces (tile 225; before 6,849 and 7,855 in
tile 274), far inside the 65,535 limit. Collision: 74,155 triangles (74,009 before:
steeples and docks added, the two stand-in churches removed). Distant boxes: 61,466
(61,559). Model triangles per tile stay under 10,000, so no tile limit from spike 15 is
near.

Seen in game: porches with posts and roofs on houses near their street
(`fac-final/bld_houses2_street`, `bld_porch_air`), stoops and doors
(`bld_porch_street`, `bld_houserow_street`), chimneys, a loading dock beside a metal
warehouse with its doors (`bld_dock_street`, `bld_dock_air`), the parapet rim round a
flat roof from above (`bld_parapet_air`), steeples (`fac1/bld_church_air`), walk-out
storeys (`fac3/bld_houses_street`), and the tall stoop pillar gone after the slope rule
(`fac-best/bld_houses_street`). Not looked at closely: soffits under the eaves (only
seen as the eave line from the street).

## 5. Stock stand-ins

`saearth.generate.standins.choose_standins`: per class, the preset lists stock models
by name (`standin` lines); a model is used when the footprint's oriented rectangle
fits its footprint from the catalogue within the rule's size error (0.3, log ratio of
the sides) and an aspect error of 0.35, best fit first; of the two headings that line
up the long sides, the one whose model front (its -Y side, an assumption) faces the
street. The ground under it is raised to the highest point under the footprint
(nodes within about 6 m of a carriageway are left alone, the roads are already
draped), the extrusion and its collision are left out, the distant box stays.

The slim base archive drops the exterior model files and collision archives but keeps
every texture dictionary. A stand-in therefore costs: one object definition in the
map's own IDE (with the tile's 299 m draw distance, since the stock church's own 100 m
would leave a hole between the stock model and the distant box), its model file copied
loose from the user's `gta3.img` into the build folder, its collision entry copied
into the map's collision file, and one placed object per building. IDs follow the
ring's (19793 for the first; the store ends at 19999).

Lock Haven: 2 of the 19 churches fit the country church `cuntw_weechurch_` (size
errors 0.14 and 0.15); the other 17 are too big; no footprint is a farm building; no
canopy is tagged `amenity=fuel` (the fuel station is usually mapped as a separate
point or area, not on the canopy). Cost: 1 definition, 1 model file, 1 collision entry,
2 objects; 3 ground nodes levelled. Seen in game (`fac3/bld_standin0_street`,
`bld_standin1_street`, again in `fac-final`): both stand level beside their street with
their spire; one reads much darker than the other (the stock model's own baked light;
not explained). Their collision was not tested: nobody walked or drove into them.
The preset also lists barns (`cw_bigbarn02`, `cw_tempbarn01`, `cw_barnie`,
`sjmoldbarn03`, `CE_logbarn02`, `truth_barn02`, `des_weebarn1_`, `cw_combbarn`), a
stone chapel (`chapel_SFN`) and fuel canopies (`cw_tscanopy`, `cw2_garagecanopy`);
none was placed here, so they are untested in game.

Not done: water towers, silos, storage tanks and billboards are not buildings in the
map data (`man_made=water_tower`, `silo`, `storage_tank`, billboards as points), and
the fetch does not read them; the stand-in rule would work for them once they are
fetched as footprints or points.

## 6. Distant view and radar

- The distant stand-in boxes take the colour the textures read as: the wall paint (or
  the wall texture's colour) and the roof look's colour (its tint, else the texture
  mean) with the building's shade (`BuildingMeshes.colours`). Seen in the high views
  (`fac3/bld_standin0_air`, `fac-best/town_air`): the boxes beyond the tiles carry the
  brick reds, clapboard paints and dark roofs of the textured buildings near them.
- The radar fills each building with its roof colour (`MapLayers.building_colours`).
  Checked in the preview (`radar-preview.png` in the map folder, dark tar roofs read as
  dark blocks); on the HUD radar only at the size of the shot (`radar_downtown`).

## Numbers

Before: `fac-before` (west-east, south-north and low sweeps) and `fac-before2`,
`fac-before3` (the downtown sweep, which did not exist in the first run). After:
`fac-final`. Frame rate over wall-clock time during each 25 s sweep, pictures included;
streaming memory at the end of each sweep (the end-of-run figure depends on the length
of the shot list).

| | before | after |
|---|---|---|
| fps, sweep west-east | 130.2 | 130.3 |
| fps, sweep south-north | 118.0 | 115.8 |
| fps, sweep low | 120.1 | 118.8 |
| fps, downtown sweep 25 m over the ground | 78.8, 78.1 (two runs) | 79.7 (75.5 and 79.0 in `fac3`, `fac-best`) |
| streaming memory at sweep end, west-east / south-north / low / downtown | 72.3 / 64.9 / 68.3 / 63.3 MB | 88.5 / 72.1 / 75.5 / 75.1 MB (of 256) |
| texture dictionary store | 3607 at start, 3610 after | the same (the facades go into the one map TXD) |
| map TXD `saeground.txd` | 2.30 MB, 32 textures | 5.75 MB, 110 textures (78 for buildings: 53 composed, 25 stock) |
| building / colmodel pool at start | 6863 / 3780 | 6865 / 3781 (the two stand-ins and their one collision model) |
| dummy / ptrsingle at start | 1658 / 44932 | 1658 / 44938 |
| building triangles | 89,642 | 316,165 |
| building stages | | typing 1.2 s, styles and textures 0.6 s, meshes not timed separately |

The frame rate is the same within run-to-run noise (the downtown sweep varied by 5 %
between three runs of the same build). No crash and no fault in any of the seven runs.

## What still looks wrong

- Downtown still has gaps and grass between buildings where the map has none; shops are
  only on the side facing the nearest street (corner buildings show one shopfront).
- Large footprints (the campus halls, a 5000 m2 church outline, warehouses) are
  repeated bays over long walls; the 12 m church nave walls of the class rule are tall.
- One stock church is much darker than the other.
- Windows are flat texture: no recess, no glass at night; no awnings, signs or
  cornices.
- Porches have no railings or steps; roofs have no dormers; all pitched roofs are plain
  gables or hips (no gambrel or cross-gables).
- Sloping lots still show a concrete strip up to 1.8 m tall.
- The door side is the side facing the nearest street, which picks the wrong side for
  some corner houses.
- The industrial street view still lands against a blank warehouse wall
  (`bld_industrial_street`): large sheds are plain metal on every side.
- The house cameras pick the residential streets with most new footprints; they land
  about 200 m south-west of North Fairview Street (`bld_houses_*`) and south of
  downtown (`bld_houses2_*`), not on Fairview Street itself.
