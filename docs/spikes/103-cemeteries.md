# Spike 103: cemeteries get gravestones (owner's item 8 of spike 102)

Date: 2026-12-12. Test place: Lock Haven (docs/test-places.md). Engine: a worktree on top
of ac5c938, generator 34 (not bumped here: one bump for the batch).

**Nothing in this note was seen in game.** No map was built, installed or run. What
follows is code, unit tests, facts read from the owner's install (read only) and one
offline run of the new rule on the stored state of an earlier Lock Haven build.

## The question

The owner (spike 102, item 8): cemeteries are missing from the maps; San Andreas has
stock gravestones; draw them.

## What the tool did before

Read in the code:

- `landuse=cemetery` and `amenity=grave_yard` areas are fetched (`fetch/props.py`,
  `fetch/landcover.py`) and become prop areas of kind `cemetery`
  (`generate/_propfeatures.py`).
- The ground under them is park grass: surface `PARK_GRASS` (`generate/surfaces.py`,
  `PARK_KINDS`), drawn with the `grass_park` look (the stock lawn texture) and the
  short-grass game surface. That is the mown grass asked for; nothing was changed.
- The props stage plants a few trees and bushes (rule `parks`: a 24 m grid, 30 % kept).
- A named cemetery becomes a zone name (`generate/zones.py`); pickups know the site
  kind `cemetery` (`data/pickups/stock-pickups.txt`); presets class a building standing
  in one as a shed or civic building.
- No gravestone, wall or gate was placed anywhere.

## The stock models (read from the install, read only)

Searched `data/maps/**/*.ide` and `data/object.dat`; sizes and collision from the
catalogue built from the owner's files.

| Model | Id | What it is (read from its geometry) | Use |
|---|---|---|---|
| `tombston01_LAwN` | 5777 | One broad headstone, 0.51 x 1.77 x 1.18 m, 30 triangles, solid (30 collision faces). The stock map never places it | the single stone |
| `sw_hedstones` | 12961 | The churchyard of the Red County church as one model: 29 headstones (about 0.26 x 0.5 to 0.65 x 1.0 to 1.14 m) in four rows 2.5 m apart either side of a 5.6 m gap, and one table tomb; 10.95 x 21.5 m; a collision box per stone; stone bases differ by 0.18 m; stock draw distance 30 m; carries 2dfx entries of type 3 (pedestrian attractors) | the plot |
| `desn2_graves` | 16410 | Five stones and a 2.8 m monument on a slope (4.3 m of height) | not used: made for one hillside |
| `gravecov01_LAwN` | 5778 | A flat 3.7 x 2.1 m grass quad | not used: would fight the ground |
| `grave01_law`, `grave03_law`, `grave08_law`, `Graveyard01_LAwN`, `graveyard_SFS`, `graveyardwall_SFS` | | Whole terrain pieces of the stock cemeteries (27 to 146 m) | not usable |
| `cem01_law`, `cem02_law` | 5710, 5711 | The Los Santos cemetery buildings (22 x 46 m and 13 x 29 m) | not used (see "Left out") |
| `casket_law`, `fun_flower_law`, `funtarp_law`, `funturf_law` | 2896, 2895, 2897, 2898 | Funeral props, movable (object.dat rows), in a kept IDE file | not used |

Neither model has an `object.dat` row, so both are static. Both are defined by stock IDE
files the slim base drops, so the build copies each from the user's `gta3.img` and
defines it itself, exactly as the field fence and the pylon (`kitglue.write_copies`);
their textures stay in the user's `gta3.img`. Nothing is in the repo but the names and ids.

## What was built

A new rule of the lived-in kit, `cemetery` (`engine/src/saearth/generate/cemetery.py`,
called last in `decide_kit`), with its table `data/kit/stock-cemetery.txt` (read after
`stock-kit.txt`; a preset can change it with `kit cemetery` lines).

- Axis: the long side of the smallest rectangle round the area.
- Blocks: 21.5 m long, 4 rows 3.2 m apart, 3 m of lawn between blocks both ways.
- Order: blocks nearer a road or a walk first (in steps of 10 m), then by a hash.
- A block on level ground (at most 0.4 m of height difference under it), wholly inside
  the area and free of every keep-out takes one plot model, set 0.25 m into the ground
  and defined with a draw distance of 150 m. One placement shows 29 stones.
- Other blocks take single stones: one every 2.07 m (the stone is 1.77 m wide; the
  table asks for 2 m), moved up to 0.25 m along the row and turned up to 3 degrees by a
  hash of the id, 15 % of the places left empty; inside the area and 2.5 m from its
  outline; not on ground steeper than 0.3; free of the kit's keep-outs (carriageways,
  walks, sidewalks, buildings, water, trees and every earlier object, fences, junction
  sight discs).
- Stones stand on the final ground (`ground_heights`: the lowest ground under the
  stone, 5 cm in).
- Caps: `kit budget graves=1500` per map, shared by area; `kit cemetery max=600 min=40`
  per cemetery.
- Ids: `kit/cemetery/<area id>/p<i>_<j>` (plot), `kit/cemetery/<area id>/<i>_<j>/<row>_<n>`
  (stone). `remove_kit_item` removes one; nothing else moves (the removed one keeps its
  place in the quota and on the ground).
- Files: `graves00.ipl` ..., every cemetery's first stones first.

### What the cap costs

Every stone and every plot is one static placement: one slot of the game's Buildings
pool (13,000; the build keeps 12,400). The stored Lock Haven build used 10,097, York
11,767 (spike 59). So 1,500 is 12 % of the budget. To keep that safe on a full map the
pool guard has a new first class: when the map is over, it takes gravestones first,
from the end of their files, that is the last of every cemetery (those furthest from
roads and walks), before field fences and kit objects. Two models, two textures
dictionaries and two collision models are added; no model id (the stock ids are used).

## Tests

`engine/tests/test_cemetery.py` (15): the table; the long axis; the quotas; rows inside
a synthetic rectangle, spacing, heading; off a road, a building and a tree through it
(and zero overlaps by the kit's independent measure); the same output whatever the
input order; the caps; steep ground; plots only on the level half; removal by id; the
rule inside `decide_kit`; the placement file's order; the pool guard's new class. One
test reads the install (the table's ids) and skips without `SAEARTH_SA_INSTALL`.
`python tools/dev.py check`: 2378 passed, 16 skipped.

## Offline measure on Lock Haven

Run on the stored world state of an earlier Lock Haven build (read only: its cemetery
areas, final ground heights and the kit's keep-out space with every prop and kit object
of that build in it), the models checked against the owner's install.

10 cemeteries, 37.1 ha together. 3 plots and 1,298 single stones = 1,301 placements
(cap 1,500), about 1,385 stones shown. With the build's 10,097 static placements that
comes to 11,398 of 12,400.

| Area | Blocks | Quota | Plots | Stones |
|---|---|---|---|---|
| 21.54 ha | 577 | 600 | 1 | 599 |
| 4.57 ha | 122 | 185 | 0 | 185 |
| 3.19 ha | 91 | 128 | 0 | 128 |
| 2.87 ha | 83 | 116 | 0 | 116 |
| 1.78 ha | 59 | 72 | 0 | 72 |
| 0.81 ha | 27 | 40 | 1 | 39 |
| 0.68 ha | 21 | 40 | 0 | 40 |
| 0.63 ha | 21 | 40 | 0 | 40 |
| 0.57 ha | 19 | 40 | 1 | 39 |
| 0.42 ha | 15 | 40 | 0 | 40 |

Refused: plot ground not level 797, plot over the outline 221, plot on a carriageway
14; single stones: steep 900 (876 of them in the 1.78 ha cemetery, which lies on a
slope), outside the area 560, carriageway 437, edge 239, junction sight 69, object 9,
sidewalk 9, fence 2, building 1. The kit's independent measure: 0 overlaps at zero
margin. Two runs gave the same output.

What the numbers say: Lock Haven's cemeteries are on sloping ground, so the cheap plot
model fits almost nowhere (3 of 1,035 blocks; 17 with a 0.8 m allowance), and the fill
is single stones. 1,298 single stones are about 38 full blocks (34 stones each): the largest cemetery gets
about 17 blocks of its 577, by its roads and walks, and lawn elsewhere. Filling 37 ha
at this spacing would take some 30,000 stones; the game holds 13,000 static objects in
all. On level ground the same cap would show up to 29 times as many stones.

## Left out, and why

- A boundary wall or fence with a gate: not built. Mapped walls and fences round a
  cemetery are already built by the kit's `fences` rule; inventing one where none is
  mapped needs a look in game first.
- Larger tombs and a chapel stand-in: the plot model has one table tomb. The stock
  cemetery buildings were not tried (large, made for one place).
- Mapped single graves (`historic=tomb`, `cemetery=grave`): not fetched today; adding
  them changes the download and its cache.
- Rows along the nearest path instead of the long axis: not built.

## To check in game (nothing below is known)

1. That both copied models draw with their textures and are solid, and the stone's
   size reads right beside the player.
2. The plot model out in the open: its look from 150 m, its stones against the ground
   on a 0.4 m difference, repetition where many plots stand together, and what its
   pedestrian attractors do (the game holds few active ones).
3. Whether stones in dense blocks by the roads with lawn behind read as a cemetery, or
   whether a thinner, wider spread is better (all numbers are in the table).
4. Frame rate beside the largest cemetery.
5. The first full build: counts will differ a little from the offline run (the kit's
   space is rebuilt, and gravestones now take space before the road signs).
