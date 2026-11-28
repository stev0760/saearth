# Stock world dressing: what San Andreas builds from data and rules

Research note, 2026-11-26. Topic: world detail the stock game produces from data files,
surface types and per-model tricks (plants and procedural objects, surface behaviour,
day and night, timed and breakable objects, textures, zone data), and which of it a
generated map could switch on cheaply.

Nothing here was run in the game (another agent had it). Every claim carries a mark:

- **[M] measured**: parsed from the user's install (read only) or from the repo's own
  build output, with a throwaway script in the scratch folder
  `scratchpad/research-dressing/` (not in the repo).
- **[R] read**: documentation or reverse-engineered source, file named. The reverse-
  engineered project is `local/reference/gta-reversed` (behaviour described in my own
  words, no code copied); `gta-reversed` pool sizes and distances are therefore [R], not
  [M]. ModLoader rules come from `local/tools/modloader/.../std.data.md`.
- **[I] inferred**: my reasoning from [M] and [R]. Needs a game test before relying on it.

Install measured: `F:\Program Files (x86)\Rockstar Games\GTA San Andreas` (v1.0 US).
Stock collision numbers cover the 216 `.col` archives in `gta3.img` (10155 collision
models, 1,058,484 faces) unless stated. No asset bytes or whole data files are quoted.

---

## Part A. Plain-language summary

### What the stock game does that we can use

The PS2 original could not afford to place every rock, blade of grass or lit window by
hand, so the game works from rules:

1. **Grass and objects appear by themselves on ground whose collision "surface type"
   says so.** The terrain triangle carries a surface number (grass, sand, forest floor
   and so on). A data file (`plants.dat`) says what grass grows on each surface; another
   (`procobj.dat`) says which real objects (bushes, cacti, dead trees, rubble, litter)
   are sprinkled on it. The Lock Haven build already switches on the grass part by
   giving ground cells stock surface numbers. It does not use the object part except by
   accident of the surface chosen.
2. **Every surface number also decides how things behave on it**: tyre grip, dust or mud
   or sand sprayed by wheels, skid mark type, footstep sounds, whether bullets throw
   sparks or dust, whether you can climb, whether a person can run up it. Our build uses
   a handful of these (tarmac, dirt track, pavement, stairs, rail track, river bed).
3. **Night is done with a second set of vertex colours on each model**, blended in by
   the game clock between about 20:00 and 07:00. 96% of stock exterior models carry it.
   Timed objects (things that exist only at certain hours) are a very small part of the
   stock map: 160 definitions, 161 placements of about 51,000. Our generated models
   carry no night colours at all.
4. **Zone rules** (population mix, fewer cars or peds, no rain, occlusion volumes,
   timecycle boxes) are small text files or IPL sections. We write zones and place
   names; we write none of the others.

### Ranked opportunities for a generated map

Benefit is the visible or play difference for a town like Lock Haven. Cost is engineer
time in this repo. Risk is the chance of a crash, a visual regression or a surprise.
Everything marked "needs game test" is untested in game.

| Rank | Opportunity | Benefit | Cost | Risk |
|---|---|---|---|---|
| 1 | **Night colours on generated models** (the second vertex-colour set, chunk `0x253F2F9`) plus a night value on terrain collision faces. Dark streets with lit windows and shopfronts instead of day-coloured walls under a dark sky. (sections 4.2, A3) | High: the whole map at night | Low to medium: one extra chunk in `writers/dff.py`; a rule that picks window bands and shop fronts | Low to medium: blend untested for our models |
| 2 | **Make the grass actually appear, then tune it.** The game keeps only 256 ground triangles for plants and objects at a time, and our 12.5 m cells put an estimated 460 plant triangles inside the 100 m radius. Fix by choosing surfaces more sparingly, and ship a small `plants.dat` override for density. (A1, A2) | Medium to high: grass is most of what one sees at foot level | Low (data) to medium (cell layout) | Medium: merge rules of `plants.dat` unproven |
| 3 | **Ship a `procobj.dat` that gives our own ground classes litter and small objects** (alley rubbish, building sites, rail ballast, yards, verges). 67 stock surfaces are flagged "creates objects" but have no rule; 84 flagged in all; a map file can add rules for any of them with any model the map keeps. (A1) | Medium: street-level clutter with no placements | Low: data only | Medium: object pools (150 temporary objects, 13,000 buildings shared) |
| 4 | **Use more of the stock surface palette on faces we already write.** Gravel, mud, beach sand, cracked tarmac, cracked pavement, golf grass. Dust from tracks, sound, wheel spray and skid marks follow for free. (C) | Medium for driving and walking feel | Low: the COL writer already takes a surface per face | Low |
| 5 | **Lit shop signs and street glow by 2dfx light entries on generated models** (corona and point light, read by the game from the model). Stock lamps already carry them. | Medium at night | Medium: a new chunk and format to write and verify | Medium |
| 6 | **Occlusion boxes for the town** (IPL `occl` lines): the stock map has 1012. Large generated buildings could occlude the ground and each other. | Medium for frame rate in dense areas | Low to medium | Medium: a bad box hides real scenery |
| 7 | **Zone rules**: a `popcycle.dat` of our own (replace only), a small `cull`-style attribute set, the IPL `tcyc` box. Owner decision for gameplay tone (see the "GTA first" memory). | Low to medium | Low to medium | Low |
| 8 | **Timed objects** (`tobj`): night-only overlay models. Only worth it if night colours (rank 1) cannot do what is wanted. | Low | Medium | Low |

Things that need no work: the texture formats we write already match the stock mix
(97% compressed, power of two), and street furniture from stock models behaves as it
does in the stock map (section 5).

### What to test in game first

1. **Grass pile-up and the procedural ring** (A1): stand 150 m outside a wood and walk
   in; compare pool counts (building pool) and look for `_PO` trees 80 to 100 m ahead.
   This should explain the open items of spike 09 (no procedural trees, sparse grass
   patches, grass starting a few metres out).
2. **Night colours** (B1): one tile model with a night set that differs strongly from
   day, at clock 0:00 and during the 20:00 to 21:00 ramp.
3. **Collision face light byte** (A3): our terrain faces carry `0x0F` (day 15, night 0);
   the stock mode on plant faces is `0x2F`. Check whether grass is black at night.
4. **A shipped `plants.dat` and `procobj.dat`** with one changed row each: does
   ModLoader's merge replace by surface name or append (std.data.md says merge exists
   and does not say how it keys).

---

## Part B. Reference sections

### B0. How the pieces connect (read)

[R] `PlantMgr.cpp`, `PlantSurfPropMgr.cpp`, `Plant/ProcObjectMan.cpp`,
`Plant/ProcSurfaceInfo.cpp`, `SurfaceInfos_c.cpp`.

Surface ids are the order of lines in `surfinfo.dat` (179 surfaces [M]); a collision
face stores one id. `surfinfo.dat` says per surface whether it creates plants
(`PROC_PLANT`) and objects (`PROC_OBJ`). The model-load step flags every static model
that has at least one face on such a surface as "plant friendly"; the plant manager
only looks at flagged models. The project already found that this flag is not set for
collision loaded through a `COLFILE` line and fixed it in the runtime plugin (spike 09).

---

## 1. Procedural objects: `data/procobj.dat`

**What it is.** [R] Real map objects (bushes, rocks, dead trees, cacti, rubble, flowers)
that the game creates on its own on triangles of a given surface type, close to the
camera, and deletes again.

**Format.** [M] 95 data lines, 17 surfaces, 56 distinct models. 14 whitespace fields:

    SURFACE  MODEL  SPACING MINDIST MINROT MAXROT MINSCL MAXSCL MINSCLZ MAXSCLZ ZOFFMIN ZOFFMAX ALIGN USEGRID

[R] The header comment says spacing is "one object every n square metres". The code
divides triangle area by spacing squared, so spacing behaves as a length in metres: one
object per spacing x spacing square metres. [I] The comment is wrong or loose. First
game test should count objects on a flat 100 m square of one surface to settle it.
Rotation is in whole degrees, scale and Z offset are floats, `ALIGN` follows the surface
normal on slopes, `USEGRID` places on a rigid grid instead of randomly (no stock row
uses it [M]). Scale is ignored for dynamic objects and "collision is not scaled"
(header [M]).

**How it is driven.** [R]
- A triangle becomes a candidate only if its centre or edge points come within 100 m
  of the camera (`PLANTS_MAX_DISTANCE`). The collision entity must be within 340 m
  (`PROC_OBJECTS_MAX_DISTANCE`) and be a static building flagged plant friendly. Dynamic
  objects, timed models and damage models are not scanned.
- For each candidate the game asks every procobj row of that surface for objects, but
  **skips the triangle if its centre is closer to the camera than the row's MINDIST,
  and MINDIST is raised to at least 80 m in code** (`ProcSurfaceInfo_c::Init`). Every
  stock row has 50 to 80 in the file [M]. So objects are created in the ring 80 to
  100 m ahead of the player, out of sight, and persist until the triangle drops out
  of the 100 m range. [I] A camera that is teleported next to a spot never gets objects
  on the triangles within 80 m of it; a player walking toward the spot does.
- Random mode: expected count per triangle = area / spacing squared; the whole part is
  created and the fraction is a coin toss. The seed is the sum of the vertex coordinates
  plus the model index, so the same triangle gives the same objects each time
  (deterministic placement, good for rule 8).
- Models are made as dynamic objects when they have an `object.dat` entry, otherwise
  as static buildings. 11 of the 56 stock models have an entry [M] (the cacti, the
  Joshua trees, `rockbrkq` and the eight `*_PO` trees: `Cedar1_PO`, `Cedar2_PO`,
  `Cedar3_PO`, `sm_fir_scabg_PO`, `Ash_PO`, `Pinebg_PO`, `Elmdead_PO`). Each
  dynamic one counts toward a cap of 150 temporary objects and uses a slot of the
  object pool (350 stock); each static one uses a slot of the building pool (13,000
  stock, shared with the whole map). [R] A sloped, aligned object needs a matrix and at
  most 200 of those exist at once.
- Pool of procobj entries: 512 items and 128 rows in total [R] (95 used [M]).

**Which surfaces trigger which objects** [M], per surface: object families, spacing
range in metres, rows.

| Surface | Families | Spacing | Rows |
|---|---|---|---|
| `P_SAND`, `P_SAND_DENSE`, `P_SAND_ARID`, `P_SAND_COMPACT` | cactus, prickly pear, desert bushes, Joshua trees, scrub rock | 10 to 23 | 4, 3, 4, 3 |
| `P_GRASS_SHORT`, `P_FLOWERBED` | flower and grass patches, scaled 0.05 to 0.5 | 21 to 22 | 3, 6 |
| `P_GRASS_DRY` | tall grass 12, flower patches 21 to 22, five rubble rocks 50 to 55, sunk 1.4 to 2.4 m | 12 to 55 | 9 |
| `P_GRASSMID1`, `P_ROADSIDE`, `P_GRASSBRNMIX` | bushes (sand bush, `genVEG_bush13/19`), `rockbrkq` | 20 to 52 | 4, 2, 1 |
| `P_BUSHY`, `P_BUSHYDRY` | `genVEG` bushes, three cedars (dry) | 8 to 31 | 5, 6 |
| `P_WOODLAND` | eight dead trees at 163, tall grass and bushes at 52 | 52 to 163 | 12 |
| `P_FORESTSTUMPS` | tall grass 15, five `_PO` conifers and ash at 30, dead elm 21 | 15 to 30 | 8 |
| `P_WASTEGROUND` | `p_rubble`, `p_rubble2`, scaled 0.1 to 2 | 4 to 5 | 2 |
| `P_MOUNTAIN` | rubble 24 to 25, four rock models sunk 3.4 m at 10 to 15, bushes | 10 to 25 | 9 |
| `P_UNDERWATERBARREN` | seaweed, starfish, six rocks sunk 4 to 12 m, rubble | 21 to 85 | 14 |

**How the stock map uses it.** [M] Faces on a surface that has procobj rows: 40,529 of
1,058,484 faces (3.8%): `P_SAND_ARID` 1.0%, `P_GRASSMID1` 0.95%, `P_FORESTSTUMPS` 0.43%,
`P_SAND_COMPACT` 0.39% and a few more. Surfaces flagged `PROC_OBJ` but with no
row: 67 of the 84 flagged (for example `P_CONCRETELITTER`, `P_ALLEYRUBISH`,
`P_JUNKYARDPILES`, `P_BUILDINGSITE`, `P_DUMP`, `P_INDUSTRIAL`, `P_RIVERBEDSTONE`).
Of the 17 surfaces with rows, `P_FLOWERBED`, `P_GRASS_DRY` and `P_WASTEGROUND` have
no face in the exterior collision of `gta3.img` [M]; `P_UNDERWATERBARREN` (14 rows) has
3,280 faces on the sea floor.

**Used today?** Partly. [M] The map ships no `procobj.dat` (spike 09). It places
`P_FORESTSTUMPS` (128) under woods and `P_BUSHY` (111) under scrub through
`saearth.generate.surfaces.SA_SURFACES`, so the stock rows apply unchanged. Spike 09
saw the building pool rise 6862 to 6953 near fields and woods, but no `_PO` trees.
[I] Likely causes, from the rules above: the 80 m minimum with a teleported camera,
the 256 triangle table (A2), the 150 temporary object cap shared with the rest of the
map, and the pool of 350 objects. Left out on purpose by spike 09: every `P_SAND*`
(cacti), `P_UNDERWATER*`, `P_WOODLAND` dead trees.

**What it would take.** A `procobj.dat` in the map folder; ModLoader lists it as
override and merge [R, std.data.md] but not how the merge keys rows [needs a test].
Rows may use any model that is defined and loaded: the map's slim base keeps the
generic IDE files that define these (`procobj.ide` is in the map's `gta.dat` [M]).
Using our own ground classes as triggers needs a surface id per class (section 3) and
the two flags in `surfinfo.dat` (already set for 84 ids, so no `surfinfo.dat` change
needed). Costs: one object-pool slot per dynamic object; keep rows to static models
where possible. [I]

---

## 2. Grass and plants: `plants.dat` and the plant manager

**What it is.** [R] A second system, separate from procedural objects: thousands of
small grass quads drawn in batches around the camera, not objects. Models are
`models/grass/grass0_1..4.dff` and `grass1_1..4.dff` with the texture archive
`models/grass/plant1.txd` (textures `txgrass0_*`, `txgrass1_*`, `gras07Si`) [M, files
exist; load list from `PlantMgr.cpp`]. The PC version loads two geometry and texture
sets; plant "slots" 2 and 3 alias sets 0 and 1 [R]. The PS2 original used four
(`plants.dat` header calls them SlotID 0..3 and describes a 64 x 1024 "big" texture)
[R, plants.dat header], so on PC slot choice is a choice between two looks. `grass2_*`
and `grass3_*` model files exist in the install and are not loaded [M, I]. Grass does
not draw at the low effects quality setting [R, `CPlantMgr::Render`]; that is the
player's video option.

**Format.** [M] 68 data lines, 42 surfaces, up to 3 plant definitions per surface
(`PCDid` 0..2), 18 fields:

    NAME PCDid SlotID ModelID UVoff R G B I VarI A SclXY SclZ SclVarXY SclVarZ WBendScl WBendVar Density

Colour is RGB times intensity (`I`, plus up to `VarI` random); the tint is further
multiplied by the triangle's collision "light" byte (see A3); the header says alpha is
129 to 255 but stock rows hold 16 to 155 [M], meaning unchecked. `SlotID` must be the
same for all definitions of a surface. Wind bend has a scale and variation. `Density`
is plants per square metre ("1.0 dense, 0.2 average, 0.1 sparse, 0 none").

**How it is driven.** [R]
- Only surfaces flagged `PROC_PLANT` are considered (42 [M], exactly the 42 surfaces of
  `plants.dat`, no mismatch [M]). The plant table holds at most 57 surfaces and surface
  ids above 177 cannot have plants (`MAX_SURFACE_PROPERTIES` 57,
  `MAX_SURFACE_PTR_PROPERTIES` 178). Stock uses 42 of 57, so 15 free rows.
- A triangle within 100 m of the camera takes one of **256 tracking slots** shared with
  procedural objects (`MAX_NUM_PLANT_TRIANGLES`). If no slot is free the triangle gets
  nothing, so grass depends on triangle count in the 100 m disc (A2).
- Plant count per definition is the integer part of area x density (a `uint16` cast).
  A definition with a count of zero draws nothing; with a count above zero the drawn
  number is rounded up to a multiple of 8, never below 8. So at density 0.1 a triangle
  needs at least 10 m2 to grow anything and then gets at least 8 plants; at 0.01 it needs
  100 m2. [I] from the rounding code; the rounding detail is worth one in-game count.
- Fade: plants fade in over 3 to 60 m from the camera (`PLANTS_ALPHA_MIN/MAX_DIST`),
  which is why grass seems to start a few metres out.
- Colour of the tuft follows the triangle's baked lighting and the clock (A3), wind
  bends tufts by weather wind, nothing is collidable.

**Which surfaces grow what.** [M] Density of the first definition, and the share of
stock collision faces on the surface:

| Surface (id) | Density (defs) | Colour family | Stock face share |
|---|---|---|---|
| `GRASS_MEDIUM_LUSH` 10 | 0.10, 0.08 | green-yellow | 1.24% |
| `GRASS_MEDIUM_DRY` 13 | 0.10, 0.08 | straw | 0.97% |
| `GRASS_SHORT_LUSH` 9 | 0.10, 0.08 | green | 0.78% |
| `GRASS_SHORT_DRY` 12, `GRASS_LONG_DRY` 14 | 0.10 / 0.08 | straw | 0.18%, 0.03% |
| `GRASS_LONG_LUSH` 11 | 0.16 | pink-white tint | 0.05% |
| `P_GRASSMID1` 149, `P_GRASSMID2` 150, `P_GRASSLIGHTER` 147 and similar `P_GRASS*` | 0.10, 0.08 | pale | 0.95%, 0.41%, 0.12% |
| `P_FORESTSTUMPS` 128, `P_WOODLAND` 83, `WOODLANDGROUND` 22 | 0.09 to 0.10 | brown, dark forest floor | 0.43%, 0.12%, 0.04% |
| `P_SAND_ARID` 76, `P_SAND_COMPACT` 77, `SAND_COMPACT` 30 | 0.04, 0.06, 0.18 | sand, orange | 1.0%, 0.39%, 0.23% |
| `CORNFIELD` 40 | 0.10, 0.08, scale Z 2.1 to 2.6 | tall | 0.03% |
| `TARMAC_REALLYFUCKED` 3 | 0.02 | weeds | 0% in gta3 exterior |

Stock faces on surfaces that create plants: 80,645 of 1,058,484 (7.6%) [M]. That
includes P_ rural surfaces in the desert and countryside; in the Lock Haven build the
same count is 533,882 of 1,135,980 faces (47%) [M, `terrain.col` in the work copy],
because most terrain, woods and road verges are plant ground.

**Relation to `tools/spikes/groundcover.py`.** [M repo] That file does not scatter
anything. It builds the ground surface classes and the long-range tree crowns. The
scatter is the game's, switched on by `saearth.generate.surfaces` (spike 09). The tool
has no plants or objects of its own, and no `plants.dat`.

**Used today?** Yes, through surface ids only (FIELD 10, URBAN_GRASS and PARK_GRASS 9,
WOOD_EDGE 22, WOOD 128, BANK 11, SCRUB 111). Plus the plugin fix for the plant-friendly
flag.

### A1/A2/A3. What the numbers imply for our build (the three findings)

**A1. The procedural ring** [R, I]: see section 1. Objects exist only for triangles
first seen 80 to 100 m from the camera.

**A2. The 256 slot table** [M, R, I]. Our terrain collision is 12.5 m cells split in two
triangles: the median plant face is 78.1 m2 (p90 78.1, max 141) [M]. The build has about
14,830 plant faces per km2, so a 100 m disc (0.0314 km2) contains about 465 plant faces
on average [M, rough, includes road-side slivers]. The table holds 256. [I] On average
the slots run out and plants appear on a patchy subset of the triangles, in the order
the game scans them, not nearest first. This matches the spike 09 notes ("plants are
sparse patches", "grass starts a few metres from the camera"). Also [M]: 38% of our
plant faces have an area under 10 m2 (probably the verge and edge slivers of roads and
buildings, [I]); at density 0.1 these grow nothing, but if their surface also creates
objects (`P_FORESTSTUMPS`) they still take a slot [R]. The stock map's collision is much coarser in places, so the table is not tight
there. Ways to relieve it (all [I]): fewer plant cells next to roads and under
buildings; larger flat plant cells (25 m) where the terrain allows; plant surfaces only
on cells where growth is wanted; no object-only surface under woods unless wanted.

**A3. The face light byte** [R, M]. Each collision face has a light byte: the low
nibble is day lighting 0 to 15, the high nibble night lighting 0 to 15; the plant tint
and some shadows use the clock-blended value (`tColLighting::GetCurrentLighting`). [M]
Stock modal values on plant surfaces: `0x2F` 13.9%, `0x3F` 9.0%, `0x1F` 7.4%, `0x0F`
5.8%, `0x4F` 4.4% (day 15, night 1 to 4); across all faces `0x0F` 6.6%, `0x2F` 5.6%.
Our COL writer writes `0x0F` on every face (`writers/col.py DEFAULT_FACE_LIGHT`,
comment "effect not verified in game"), i.e. night 0. [I] Grass tint goes to zero at
night. A one-line change to `0x3F` (the stock look) is the likely fix; test at 0:00.

**What it would take (section 2 overall).** (a) Ship a `plants.dat` override that
changes densities or adds the free surfaces (merge supported by ModLoader, key
unknown [R]); (b) re-plan surface classes under the 256 slot budget; (c) set the face
night nibble. All three are data or one-line writer changes.

---

## 3. Surface properties: `surfinfo.dat`, `surface.dat`, `surfaud.dat`

**What it is.** [R, M] The table that gives every collision surface type its gameplay
properties. 179 surfaces [M]. `surfinfo.dat` line, 37 tokens [M], in this order [R,
`SurfaceInfos_c.cpp` reader]:

    NAME ADHESION_GROUP TYRE_GRIP WET_GRIP SKIDMARK FRICTION_EFFECT
    SOFTLAND SEE_THRO SHOOT_T SAND  WATER S_WATER BEACH STEEP_SL
    GLASS STAIRS SKATEABLE PAVEMENT  ROUGHNESS FLAME SPARKS SPRINT
    FOOTSTEPS FOOTDUST CARDIRT CARCLEAN  W_GRASS W_GRAVEL W_MUD W_DUST
    W_SAND W_SPRAY PROC_PLANT PROC_OBJ  CLIMBABLE BULLET_FX  (repeat of NAME)

**Fields and what they do.**
- `ADHESION_GROUP` (RUBBER, HARD, ROAD, LOOSE, SAND, WET): picks a row and column in
  `surface.dat`, the grip matrix [R, header]. [M] Tyre-on-surface values: road 4.5,
  hard 3.6, loose 3.2, sand 3.0, wet 2.8 (rubber on rubber 6.0). Distribution of the
  179 surfaces: ROAD 73, LOOSE 60, HARD 29, SAND 12, RUBBER 3, WET 2.
- `TYRE_GRIP` is 1.0 on all 179 [M], so grip differs only through the group. `WET_GRIP`
  is a multiplier on grip when wet: 0 for 116 surfaces, -0.40 for 38 (grass and loose
  ground lose a lot), -0.25 for 18, +0.5 for six sand types, +0.4 for the steep
  slidy grass [M, units from header].
- `SKIDMARK`: DEFAULT (127), MUDDY (34), SANDY (18) [M].
- `FRICTION_EFFECT` and `BULLET_FX` (NONE, SPARKS, SAND, WOOD, DUST): bullet effects
  SPARKS 86, SAND 40, DUST 39, WOOD 14 surfaces [M].
- Flags, counts of surfaces with the flag on [M]: SOFTLAND 39, SEE_THRO 7, SHOOT_T 3,
  SAND (tyres sink, can bog) 16, WATER 7, S_WATER 1, BEACH 3, STEEP_SL 2 (the code
  stops the player running up it), GLASS 3, STAIRS 19 (peds are not tilted), SKATEABLE
  2, PAVEMENT 1 (peds know it is safe to stop or cross), SPRINT (cannot sprint) 16,
  FOOTSTEPS 12, FOOTDUST 7, CARDIRT 50, CARCLEAN 9, W_GRASS 23, W_GRAVEL 2, W_MUD 13,
  W_DUST 2, W_SAND 17, W_SPRAY 4, PROC_PLANT 42, PROC_OBJ 84, CLIMBABLE 161.
  ROUGHNESS (0 to 3, pad vibration) and FLAME (0 to 2) are two-bit values.
- `surfaud.dat`: nine yes/no columns (concrete, grass, sand, gravel, wood, water, metal,
  long grass, tile) that choose the footstep and tyre sound [M, R].

**Surfaces useful for a generated map** [M]:

| Surface (id) | Group, wet grip | What it gives |
|---|---|---|
| `TARMAC` 1, `PAVEMENT` 4 | road, -0.25 | sparks bullets, skateable, pavement flag on 4 |
| `TARMAC_FUCKED` 2, `TARMAC_REALLYFUCKED` 3, `PAVEMENT_FUCKED` 5 | road | rough pad vibration (1, 2); cracked-road weeds on 3 via `plants.dat` |
| `GRAVEL` 6 | loose, 0 | roughness 3, car dirt, wheel gravel, gravel sound |
| `DIRTTRACK` 27 (ours) | road, 0 | wheel dust, foot dust, gravel sound |
| `DIRT` 26, `WASTEGROUND` 21 | road, 0 | wheel dust (DIRT), roughness, `WASTEGROUND` also car dirt |
| `MUD_WET` 24, `MUD_DRY` 25 | sand / hard, -0.25 | muddy skid marks, wheel mud, car dirt |
| `SAND_BEACH` 33, `SAND_MEDIUM` 29 | sand, +0.5 | sandy skids, tyres sink (SAND flag), foot prints, wheel sand |
| `GRASS_*` 9 to 14 | loose, -0.40 | muddy skids, wheel grass, plants (not on golf grass 15, 16) |
| `GOLFGRASS_SMOOTH` 16 | loose, -0.40 | grass without plants |
| `WOODLANDGROUND` 22 | hard, 0 | forest floor plants, car dirt, grass-less sound |
| `ROCK_DRY` 35 | hard | sparks, foot dust |
| `WATER_RIVERBED` 38, `WATER_SHALLOW` 39 (ours: 38) | wet | water splash, car clean |
| `STAIRSSTONE` 161, `STAIRSWOOD` 73 | road | stairs flag |
| `RAILTRACK` 178 (ours) | road | roughness 3, stairs flag, gravel sound; id 178 cannot grow plants |

**How the stock map uses it.** [M] 58.8% of exterior faces use `DEFAULT`, 7.0% `TARMAC`,
5.9% `PAVEMENT`, 3.1% `ROCK_DRY`, 2.9% `DIRT`, 2.6% `RAILTRACK`, 1.5% `DIRTTRACK`,
1.4% `GOLFGRASS_SMOOTH`, and the plant surfaces of section 2. 69 of the 179 surfaces
are not used by any face in the `gta3.img` collision archives (they belong to props,
vehicle parts and interiors in other archives).

**Used today?** Partly. [M repo] `SA_SURFACES`: ROAD to `TARMAC` 1, TRACK to `DIRTTRACK`
27, RAIL 178, STAIRS 161, PAVED 4, RIVER_BED 38, UNDER_ROAD `MEADOW` 20, ROCK 35,
plus the plant grounds. Untested in game (spike 09): footstep and tyre sounds, skid
marks, whether peds treat our paved cells as pavement, driving on dirt track.

**What it would take.** Pure data per face: the COL writer already takes one material
per face with a round-trip test. Candidate rules, each a surface choice [I]: unpaved
parking and yards `GRAVEL`, riverbanks `MUD_WET` or `SAND_BEACH`, run-down sidewalks
`PAVEMENT_FUCKED`, lawns by land use `GOLFGRASS_SMOOTH` or `GRASS_*`. Steep faces: 40
degrees and up already use `ROCK_DRY`; the two `STEEP_*` surfaces stop the player
climbing and were left out on purpose (spike 09), which is right for a walkable map.
No change to `surfinfo.dat` is needed for any of the above.

**Adding a new surface.** [R] The reader keys on name; ids are file order. A
`surfinfo.dat` merge appends new names with new ids (limit: `uint8` ids and the 178
plant pointer table, so a new surface would not grow plants unless below 178).
[I] Not needed today.

---

## 4. Timed objects and day and night

### 4.1 `tobj` entries

**What it is.** [R] An IDE `tobj` line is an `objs` line plus an on-hour and an off-hour.
The renderer shows the entity only while the game clock hour is in range (wrapping past
midnight); a pair named `..._dy` and `..._nt` is linked by name so the game swaps one
for the other (`CTimeInfo::FindOtherTimeModel`, `Renderer.cpp`) with a fade.

**How the stock map uses it.** [M] 160 `tobj` definitions of 14,259 total, 161
placements of about 50,935 (0.3%). Windows of hours: 20 to 6 for 78, 6 to 21 for 16,
21 to 6 for 12, 22 to 5 for 12, 20 to 5 for 11 (the rest are one-offs). Day and night
pairs: 15 `_nt` models have a `_dy` twin. 85 names contain "lit", "light", "win" or
"neon" (`lanitewin*`, `nitelites_*`, `VgsNnitlit*`, `casinoblock41_nt`, `vrockneon`).
By kind: 93 other, 14 interior, 12 building parts, 11 buildings. So `tobj` is for
overlay panels (lit window sheets, neon signs, floodlight beams) on a few landmark
buildings, not the general lit-at-night mechanism.

**Used today?** No. `writers/ide.py` supports `tobj` (`IdeTimedObject`) with a
round-trip test; no generator emits one. [M repo]

### 4.2 Night vertex colours (the stock method)

**What it is.** [R, M] A geometry extension chunk `0x253F2F9` ("extra vertex colour")
holding a second RGBA per vertex. Layout [M] from sizes: a u32 marker (any non-zero
value; stock files hold leftover pointer values), then one RGBA per vertex, so chunk
size = 4 + 4 x vertices (checked on `Cedar1_hi` 350 vertices, 1404 bytes). The game
keeps the file's normal prelit colours as the day set and linearly interpolates each
vertex between day and night by a global balance computed from the clock. [R]
`Pipelines/CustomBuilding/CustomBuildingDNPipeline.cpp`. [R, uncertain] The ramp as
reconstructed in `CustomBuildingRenderer.cpp` (the live function is an unreversed
call, the reconstruction is commented out): full night before 06:00, falling to day by
07:00; day until 20:00, rising to night by 21:00. Needs one in-game check.

**How the stock map uses it.** [M] 12,920 of 14,258 models with a DFF (90.6%) carry the
chunk; 96.2% of 12,009 exterior models; 99.4% of exterior placements. Every vertex
differs in about 96 to 98% of geometries. Vertex-weighted means over placed exterior
geometries (luminance, 0 to 255) day / night: buildings 67 / 34, terrain pieces 89 /
26, roads 80 / 30, street furniture 74 / 28, trees 69 / 31. **For buildings 9.7% of
vertices are more than 40 brighter at night than by day** (and 36.7% more than 40
darker): this is how the stock map "lights" windows and signs without any extra model.
Only 262 models have data in the breakable plugin; 100% have the (empty) chunk.

**What our writer does.** [M repo] `engine/src/saearth/writers/dff.py` writes prelit
colours only. Its docstring lists the night chunk, 2dfx, breakable, material effects
and pipeline plugins as not written, "assumed not required, unverified". The geometry
extension is built by hand (`_chunk(_RW_EXTENSION, bin_mesh)`), so a night chunk goes
beside the bin mesh chunk. [I] `rwfury` has the chunk id constant (`RW_NIGHT_COLORS`)
and its audit [M repo] says it reads and rewrites the night plugin, so rwfury can carry
the data; our NumPy encoder would write it directly.

**What we saw.** The only true-night pictures are spike 21's, at clock 0:00
(`local/shots/bridges-after/night_br_lamp_deck.png`) [M, looked at]: the sky is dark
and the scene is dimmed but readable: terrain, facade boxes and the stock trees stay
visibly lit, lamp heads glow. I could not separate the game's own dimming from the
absence of night colours on our geometry, so "stays day-bright" is not established.
Spike 18 notes "no glass at night" for facades. [I] With only a day set our buildings
cannot be darker at night than the timecycle's ambient makes them, and cannot have lit
windows.

**What it would take.** [I]
1. Write the chunk for tile models: night colour = day colour scaled to the stock
   building ratio (night about 0.5 of day for walls, about 0.3 for ground), plus lit
   bands. Our facades are built in bays and storeys, one band quad per storey
   (`generate/_facademesh.py` header): window bands are separate vertices,
   so a warm, bright night colour on chosen storeys of chosen buildings makes lit
   windows per storey, not per window. Per-window light needs window quads or a
   second texture (the `_nt` model route of 4.1).
2. Set the collision face night nibble (A3).
3. Rules: which buildings (residential occupancy by time is a gameplay choice, owner
   decision), which storeys, flicker none.

### 4.3 2dfx lights, coronas, road signs

[M] 327 stock models carry 2,203 light entries (corona plus optional point light) and
43 carry particle effects; 489 road-sign entries (text drawn by the game on sign
models) and 916 ped-attractor entries exist; counts by type for the other entry types
are unreliable in my parse. The `2dfx` data is in the model (chunk `0x253F2F8`) or an IDE
`2dfx` section (97 lines in the stock IDEs); it is **not** in the IPL. Stock lamps
(`lamppost1`, `lamppost3`, `Streetlamp2`, the traffic lights, `parkbench1`,
`traincross1`) have it; the lamp heads were lit in spike 21's night pictures [M]. Generated models have none.
[R] The loader for the IDE `2dfx` section is not reversed in `gta-reversed`
(`Load2dEffect`), so its format must come from the gtamods wiki and a test.
**Road-sign entries** [I] are an alternative to our drawn atlas name boards (spike 26):
the game renders the text from a font on the sign. Not evaluated.
**Used today?** Only through stock props. A pole-mounted lit shop sign would need the
chunk (cost medium, benefit medium at night).

### 4.4 `timecyc.dat`, weather and zones

[M] 23 weather blocks (EXTRASUNNY_LA, SUNNY_LA, EXTRASUNNY_SMOG_LA, SUNNY_SMOG_LA,
CLOUDY_LA, SUNNY_SF, EXTRASUNNY_SF, CLOUDY_SF, RAINY_SF, FOGGY_SF, SUNNY_VEGAS,
EXTRASUNNY_VEGAS, CLOUDY_VEGAS, EXTRASUNNY_COUNTRYSIDE, SUNNY_COUNTRYSIDE,
CLOUDY_COUNTRYSIDE, RAINY_COUNTRYSIDE, EXTRASUNNY_DESERT, SUNNY_DESERT,
SANDSTORM_DESERT, UNDERWATER, EXTRACOLOURS_1, EXTRACOLOURS_2), each 8 rows (midnight,
5am, 6am, 7am, midday, 7pm, 8pm, 10pm), 184 rows of 51 numeric fields (one row 49) [M].
Per row [R, `TimeCycle.cpp` reader]: static ambient, dynamic (object) ambient, an unused
directional colour, sky top and bottom, sun core and corona, sun sizes, sprite
brightness, three shadow strengths, far clip offset, fog start, light on ground, cloud
colours, water colour and alpha, two colour-correction (post effect) sets with alpha,
cloud alpha, highlight intensity, water fog, directional multiplier. `timecycp.dat`
(437 lines [M]) is not read by the reverse-engineered loader, which opens
`TIMECYC.DAT` only [R]; I take it as unused on PC [I].
Weather region follows camera position boxes hard-coded in the exe (LV, desert, SF, LA,
else default; `Weather.cpp`, already documented in `zones-and-names.md`): not a data
file. A generated map at LA's longitude gets LA weather and peds in its default-region.
**Used today?** Partly: `tools/spikes/ring.py patch_timecyc` rewrites far clip and fog
start on every row; it is replace-only (ModLoader: timecyc override, no merge [R]).
The rest (sky and fog colours for the region, ambient levels, water colour) is stock.
[I] A regional timecycle (colour of sky, water, haze) is a data change with a large
visual effect; it is not in the ranked list because it is a tuning job once chosen.

### 4.5 IPL `tcyc` boxes

[M] 8 stock `tcyc` lines (`countrye.ipl` 4, `levelmap.ipl` 2, `countn2.ipl` 1,
`countryS.ipl` 1). [R, `LoadTimeCyclesModifier`] Box, far clip, extra colour set,
intensity, fall-off distance, LOD distance multiplier. An area-local far clip,
colour grade and LOD distance multiplier: one possible cheap tool for a town that
needs a longer LOD in one place. Not used. [I]

---

## 5. Breakable and dynamic objects: `object.dat`

**What it is.** [R, M] A line per model that makes placements of it dynamic objects (they
go in the Dummy pool of 2,500 when placed and become physical on contact). 996 entries
[M]. Fields in order (header [M]): name, mass, turn mass, air resistance, elasticity,
percent submerged, uproot limit, collision damage multiplier, collision damage effect,
special collision response, camera avoid, causes explosion, effect type, effect offset,
effect name, then for effect >= 200 smash multiplier, break velocity xyz and random,
gun break mode, sparks.

**Fields.**
- Collision damage effect [M, counts]: 0 none 680, 200 breakable 217, 20 smash
  completely 46, 1 change model 46, 202 breakable and removed 6. [R] ("21 change then
  smash" exists in code.) Breakable (200, 202) needs break data in the model's breakable
  chunk: only 262 stock models have data in it [M]. Change-model needs a damaged model
  variant (IDE `damageable` flag, 69 models [M]).
- Special collision response [M]: 4 fence part 450, 0 none 349, 1 lamp post 85, 2
  small box 59, 7 lock door 26, 9 pool ball 16, 6 swing door 6, 8 hanging 3.
- Uproot limit: the force at which a still object starts to move; 0 or tiny means
  anything moves it.
- Camera avoid 1 for 945 of 996 entries [M].
- Effects: 63 entries play an effect when destroyed (explosion_door 21, tree_hit_fir 21,
  explosion_medium 11, explosion_crate 8) [M]; a petrol pump has `explosion_medium`.

**Hydrant water jet.** [R] The jet is keyed on the model name `fire_hydrant`, not on a
data field: when a vehicle or explosion moves the hydrant the game triggers the
"water_hydrant" effect (several call sites in `Physical.cpp`, `World.cpp`). Breakable
glass and doors go through IDE flags 0x200, 0x400, 0x800 (glass 10, garage doors 56
models) [M].

**Our props, as placed in the installed Lock Haven build** [M] (the six IPL placement
files; 8,092 placements): trees are not in `object.dat`, so they are static solid
trunks (one box of surface `WOOD_SOLID`); bushes have no collision. Furniture rows
(mass kg, uproot, effect, special):

| Model | Mass | Uproot | Effect | Special | Notes |
|---|---|---|---|---|---|
| `lamppost1`, `lamppost3`, `Streetlamp2` | 600 to 700 | 240 | 200 breakable | 1 lamp post | topple and break when rammed; carry 2dfx light |
| `CJ_TRAFFIC_LIGHT4/5` | 700 | 240 | 200 | 1 | as above |
| `trafficlight1` | 1500 | 280 | 200 | 1 | |
| `fire_hydrant` | 150 | 100 | 1 change model | 0 | water jet by name |
| `wastebin` | 10 | 0 | 1 | 0 | moves at any touch |
| `bollard` | 150 | 100 | 0 | 0 | tips over, never breaks |
| `postbox1` | 200 | 100 | 1 | 0 | |
| `bussign1` | 30 | 100 | 200 | 1 | |
| `parkbench1` | 50 | 5 | 200 | 0 | breaks into pieces |
| `traincross1` (light post) | 600 | 240 | 200 | 1 | |
| `traincross2` (barrier arm) | 50 | **0.2** | 200 | 0 | any touch dislodges; breakable |
| `petrolpumpnew` | 99999 | 120 | 20 smash | 0 | explodes (causes explosion 1) |
| `CE_spraydoor1`, `ramp_bot` | 99999 | 0 | 0 | 4 | fixed |

No model without an entry is movable. **Accidentally fragile:** none beyond stock
behaviour [I]; but note that `traincross2` is built to be knocked loose (uproot 0.2,
breakable) and our script lowers and raises it from a plugin, so a car hit while
waiting at the crossing can detach or break the arm, as in the stock game. That is the
known level-crossing case; I measured the data, not the game. **Accidentally solid:**
none found in the model list; the solid things are our own boxes (tree trunks, porch
posts, stoops), which are by design.

**Stock street furniture that breaks** [M, R]: lamps, traffic lights, signs and
benches (200, break data present 2.5 to 18 KB), litter bins, hydrants and mailboxes
(change model or move), cones (smash), petrol pumps (explode).

**Used today?** Yes, by using stock models and placing them with the dummy-pool budget
(spike 07: a cap on placements of models with an `object.dat` entry). The 1,648 of the
8,092 placed items that have an entry [M] are the lamps, signals, hydrants, bins, boxes.
**What it would take.** Nothing for stock; a wanted change (a stiffer arm, a bin that
stays put) is an `object.dat` merge row for that model, data only [I].

---

## 6. Texture and material tricks

**Measured over all `.txd` in `gta3.img` and `gta_int.img`** [M]: 3,276 archives, 31,137
textures, all power-of-two sides, 667 MB stored.

| Property | Value |
|---|---|
| Format | DXT1 28,225 (90.6%), DXT3 2,045 (6.6%), raw 32-bit 867 (2.8%): 97.2% compressed; no DXT5, none palettised |
| Size | median 128 x 128 (16,384 px); 90th percentile 256 x 256; most common 128 x 128 (10,268), 256 x 256 (7,775), 64 x 64 (4,990), 32 x 32 (2,175); largest 1024 x 512 (`road1_zedcit`, zombie test) then 512 x 512 |
| Mip chain stored | 7,008 (22.5%); 77.5% store one level only. |
| Filter flags | low byte 6 (linear mip linear) 80.5%; wrap addressing |
| Alpha flag set | 7.9% |
| Textures per archive | median 5, maximum 165 |

**Texture sharing** [M]. 14,045 `objs` models name 2,430 distinct archives: median 2
models per archive, maximum 269 (`seabed`). Only 23 `txdp` (parent) lines exist in the
stock IDEs [M]: parents are used rarely; the sharing is by many models naming the same
archive, and by duplicating textures across archives. [R] A child archive falls back to
its parent for textures it lacks.

**Used today.** [M repo] `writers/txd.py` writes DXT1 (with 1-bit alpha), DXT5 and
uncompressed, with a mip chain by default, filter `0x1106`, and copies stored textures.
This is the stock mix; nothing to do. [I]

**Material effects.**
- *UV animation* [M]: 26 DFFs have the material UV-animation plugin (`0x135`) and 25
  the UV animation dictionary (`0x2B`): waterfalls (`sfw_waterfall`, `vegaswaterfall02`),
  casino and Triad neon (`casinoblock*_nt`, `triad_*`, `vgsn_scrollsgn01`),
  `chinafurn*`. Only 12 are exterior map models. Water itself is not a model: the
  game draws the water planes of `water.dat` with its own animation (inferred from
  the `water.dat` format, wave amplitude and frequency fields [R, writer docstring]).
  The IDE `anim` section (54 entries [M]) is about IFP animation of doors and props
  (`CJ_SUBURB_DOOR_2`, `BBALL_ingame`), not UV scrolling.
- *Reflection (environment map) and specular plugins* [M]: the reflection chunk
  (`0x253F2FC`) is on 545 of 12,009 exterior models (12.8% of exterior placements),
  mostly road, land and airport pieces; the specular chunk (`0x253F2F6`) on none of
  them (380 vehicle parts); material effects (`0x120`) on 27. **Presence of the chunk is
  not proof the effect is on**; my reading is the reflection chunk marks surfaces that
  catch wet-weather sheen [I]. We write none.
- *Pipeline set* (`0x253F2F3`) 14 exterior models (`casroyale*`, firs).
- *Flags in the IDE* [M] over 14,259 definitions: "draw last" (alpha sorted) 2,336
  (16.4%), no backface culling 1,533 (10.8%), no z-buffer write 250, additive 81,
  "is road" 775, "tree sways" 102, palm 10, no shadows received 5,093, glass types 10,
  garage doors 56, damageable 69, tags 9. "Dual pass" rendering: I found no source for it
  in `gta-reversed`, so I do not describe it [I].
- Tree and foliage models of the stock map use flags 0x200004 (draw last, two-sided)
  [M, matches spike 24]. Our IDE files write flag 0 for tile models (1,157 lines),
  2,176 for one, 128 for two [M]: tile geometry is opaque, one-sided, receives shadows.

**Stock model day/night note.** Spike 24 says stock trees have no night colours;
`Cedar1_hi`, `elmwee_hi` and `veg_tree3` do have the chunk [M]. The remark probably
means our stand trees.

---

## 7. Other data that shapes the world by rule

Each paragraph: what it is, whether we write it. Counts [M]. "Used" is by the repo.

**`water.dat` and `water1.dat`.** 307 water planes (triangles and quads) in `water.dat`,
267 in `water1.dat`; `water1.dat` is the alternate configuration the reverse-engineered
loader opens when the water configuration setting is 1 [R, `WaterLevel.cpp`]. Planes
carry corners (x, y, z), flow and wave amplitude and frequency, and a visibility flag
(1 visible, 3 other, 0 invisible [M repo]). **Used: yes** (`writers/water.py`, spike 05,
measured levels). ModLoader: override and merge.

**`popcycle.dat`, `cargrp.dat`, `pedgrp.dat`.** Population: 20 types by 24 two-hour
rows (weekday and weekend) of ped and car caps and group percentages; 34 car lines and
57 ped lines (three city variants per group) [M]. Already documented in
`docs/research/zones-and-names.md` (stock puts prostitutes and criminals on the street at
night; the file is replace-only in ModLoader, cargrp and pedgrp merge [R]). **Used:
the type per zone is set by script (`generate.zones`, scm 0767); the files are stock.**
Owner decision whether a small-town mix is wanted.

**`info.zon`, `map.zon`.** 377 named zones in `info.zon`, 6 level boxes in `map.zon` [M].
Zone name, box, level, text key; population type and gang strength come from script.
**Used: yes** (`writers/zon.py`, 340 boxes, 44 names, spike 12 and `--zones`).

**Audio zones `Audiozon.ipl`.** 155 `auzo` lines (name, sound id, box) [M]. Not used;
the map's `gta.dat` does not load it [M]. Stock zones inside the Lock Haven box would
play the wrong ambience if loaded.

**Cull zones `cull.ipl`, `tunnels.ipl`.** 1,230 attribute zones in `cull.ipl` (14-field
"mirror attribute" lines with an attribute word and a mirror direction) and 36 tunnel
boxes [M]. Attribute words in `cull.ipl` [M]: 8 for 1,109 zones, 1 for 64, 16384 for
29, 33792 for 15, 4096 for 6, plus a few others. Names per `CullZones.h` [R]: 1 camera
close in, 8 no rain, 16 no police, 4096 military zone (five stars), 16384 extra air
resistance, 0x8000 fewer cars, 0x400 fewer peds. **I did not confirm the mapping of 8
and 33792**: the header's comments look shifted by one entry relative to the enum
names, so check against the gtamods CULL page before using. **Not loaded by our map**
(its `gta.dat` loads only the interior IPLs and `occluint.ipl`); so none of the stock
cull attributes (including the 6 military boxes) apply in Lock Haven [M, checked the
installed `gta.dat`]. Used: no. A generated file could set "fewer peds" or "no police"
boxes; benefit low.

**Occlusion `occlu*.ipl`.** 1,012 occlusion boxes in the stock files (`occluLA` 492,
`occluveg` 249, `occlusf` 221, `occluint` 33, `occlu` 17) [M]; a line is centre, bottom
z, width, length, height, three rotations, flags [R, `LoadOcclusionVolume`]. Used: no.
[I] Boxes at large merged buildings could help frame rate in town; a box that is too
large would hide real scenery.

**`ar_stats.dat`.** 76 lines: stat increment amounts and reaction variables
(stamina, driving skill, cycling and so on) [M]. Player progression, no effect on the
world. Not used.

**`polydensity.dat`.** 288 KB, binary-looking, with no reference in `gta-reversed`
[R: grep found none]. Apparently unused on PC; not checked against the exe. Not used.

**IPL `tcyc`, `grge`, `enex`, `pick`, `jump`, `cars`.** Timecycle boxes (4.5), 52
garages, 376 entry and exit markers, 5 pickups (stock IPL lines) [M]. **Used: grge, enex
(shops and doors), pick, jump, cars** (spikes 20, 25, parked vehicles).

**Weather regions.** Hard-coded boxes (4.4). No data file. A runtime plugin hook could
fix one region; not evaluated.

---

## 8. Open questions and decisions for the owner

1. Night look (rank 1): how dark, and how many windows lit; also whether lit windows
   should depend on building use (a gameplay-tone choice).
2. Whether to ship `procobj.dat` and `plants.dat` overrides: it commits the map to a
   data file that ModLoader merges by a rule I could not find (needs one test).
3. Whether the stock tone (prostitutes and criminals at night) stays (see the "GTA
   first, not realism" memory).
4. `timecyc.dat`: a regional sky and water palette instead of LA's; not decided here.

## Method and limits

- Scripts and intermediate output: scratch folder
  `scratchpad/research-dressing/` (`s0` to `s12`), run through `tools/dev.py py`; none
  in the repo. They read the install, the catalogue (`local/library/catalog/index.json.gz`)
  and the installed Lock Haven build (`local/work-copy/.../saearth-spike-realterrain`)
  read only.
- No game launch. Plant and procedural-object behaviour is from the reverse-engineered
  source and the data; the grid count in A2 is a rough average over the whole map, not a
  per-view count.
- The 2dfx entry-type counts other than lights, particles, road signs and attractors
  are unreliable in my parse and are not quoted.
- `gta-reversed` distances and pool sizes (100 m plant radius, 340 m entity radius, 256
  triangle slots, 512 object entries, 150 temporary objects, 57 plant surfaces) are [R].
  The first in-game test list in Part A is what turns them into [M].
