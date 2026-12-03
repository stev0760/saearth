# Spike 90: one ridge along a British or Irish terrace (BL-15 follow-up, job C)

Seen on Cork in game (2026-12-02, camera shots `local/shots/cork-irish1/`, Douglas
Street and St Patrick's Hill): a row of narrow, deep attached houses got one gable per
house facing the street, a sawtooth, where a British or Irish terrace runs one ridge
along the street. The plan (BL-15) said: fix it with a preset key for attached rows.

Everything below was run in the job's own worktree on a private copy of the night's last
Cork library (`local/spikes/night1202/cork-library`, generator 25, built from 7b406a4).
Nothing was run in game: the coordinator runs every in-game check (shot list below).

## Why the sawtooth

`decide_roofs` (`generate/buildings.py`) draws a pitched roof on the footprint's oriented
rectangle with its ridge along the long side, always. A terraced house is narrow along
the street and deep, so its long side runs back from the street and each house shows a
gable to it. Spike 84's `attached=yes` gave attached rows pitched roofs (right for
Cochem, where gable-to-street houses are real on the Moselle); it never chose which way
the ridge runs.

## The rule (`ridge=along_row`)

A class line in a building preset may say `ridge=along_row` (the default is
`ridge=long_side`, the old behaviour). Only `data/presets/british-isles-town.txt` says
it, on `house`, `residential`, `terrace`, `apartments` and `commercial`; churches, civic
buildings, schools, universities and farms keep the ridge along their long side.
Cochem's `eu-central-town` and every US preset do not have the key.

For the pitched roof of an attached building in such a class (`_along_row`): the
outline's party walls (the same test the facades use to draw them plain, 0.6 m) are
summed by the side of the oriented rectangle they lie along, the long sides or the ends,
and the roof gets its gables on the side with more party wall:

| Case | What happens | Cork |
|---|---|---|
| more party wall on the long sides (a narrow, deep terraced house) | the ridge turns to run across the party walls (`Building.ridge_across`); gabled | 25,859 |
| more on the ends (a wide, shallow house in a row) | the ridge stays; already along the row | 1,141 |
| the same, but a near-square house's hip, which slopes down to its party walls | the hip becomes a gable | 1,472 |
| no party wall found (attached by a corner touch or a gap) | unchanged: the street side cannot be told | 804 |
| as much party wall on both axes (a corner house) | unchanged | 0 |
| a hip mapped as `roof:shape` | unchanged | 24 |

Whether a roof is pitched at all is decided exactly as before: the key never makes a
roof flat or a flat roof pitched.

What follows from the turn, each an own choice:

- **Rise.** A turned roof spans the house's depth (median 10.1 m on Cork, a tenth over
  14.3 m). At the terrace's 40 degrees a deep house would rise 6 m or more, so the rise
  is capped at `ROW_RIDGE_MAX_M` = 4.5 m (the module's cap for automatic roofs); every
  house deeper than about 10.7 m rises the same and their ridges stay level. 9,194 of
  the 25,859 turned roofs meet the cap. The walls keep their height. A building with a
  mapped height (1,047 of the turned ones on Cork) keeps its walls and its mapped top:
  its turned roof keeps the rise it had, at a lower pitch over its depth. (The first
  version kept the top and lowered the walls under the larger roof instead: 1,006
  buildings lost 0.6 to 1.9 m of wall, p10 to p90, nearly all mapped as two storeys
  in 6 m, which left them no upper storey at all. Measured offline on the stored
  state; that build was stopped after about 9 minutes and not used.) Those buildings
  were already squeezed before this work (their upper storey p50 about 0.5 m: two
  storeys mapped in 6 m); the change keeps them from getting worse, it does not mend
  the mapped heights. A mapped `roof:height` or `roof:levels` wins.
- **Gables flush on the party walls.** The eaves overhang stays front and back; past the
  gables it would lie in the neighbour's roof plane and flicker, so row roofs end flush
  (drawn roof and its collision).
- **Neighbours meet on one line.** Drawn rectangles of neighbours often overlap a little
  along the row (squaring the footprint): 9,226 of the turned neighbour pairs, median
  0.04 m, a tenth over 0.30 m; 1,451 of them with the two roof faces within 0.1 m and a
  slope of 0.03 of each other, which would flicker. Each row roof gives up half of any
  overlap with a parallel neighbour (`_row_trims`, at most a quarter of its half
  length), so the roofs meet on the overlap's middle line. The walls stay as drawn.
  After the cut 613 pairs still overlap (median 0.47 m: deeper overlaps and ridges
  more than 5 degrees apart, left alone) and 2 with faces in nearly one plane. (These
  overlap counts were measured before the mapped-height change below, which alters the
  rise of 1,047 roofs and none of the rectangles.)
- **Chimneys on the party walls.** A row roof's chimney (the preset's share, 0.7) stands
  at the + end of its ridge, just inside its own gable (0.05 m), so the houses of a row
  put their stacks on different party walls, as on a real terrace.
- **Corner houses and unclear street sides** fall back to the old roof (table above).
  Non-rectangular outlines are drawn flat as before (a pitched roof needs a footprint
  that fills 0.8 of its rectangle).
- **A thin majority still decides.** Any party wall at all on the deciding side turns
  the roof; there is no smallest share. Counted on Cork (`local/c90/weak.txt`): of the
  25,859 turned roofs, the party wall covers under a tenth of the deciding sides on 20
  and under a quarter on 222 (median a half: one whole long side); 123 turned roofs and
  23 hips made gables are attached only to a garage, shed or canopy (a house with a
  garage built against its long side). A small tail, left as it is; two of them are in
  the shot list (`garage_turn`, `weak_turn`) so the look covers this branch. A smallest
  share would be a small change but needs another full build.

`Building.row_trim` marks a row roof (its gables on party walls) and holds the cuts;
`roof_frame(b)` gives the roof's frame (turned, cut) to everything that draws a roof:
the textured roof and gables, the plain mesh, the roof collision and the stand-in box
height. The walls are drawn on the unturned rectangle as before. The pipeline logs the
branch counts (`attached pitched roofs under ridge=along_row: ...`).

## Offline on Cork's stored build state (measured)

`tools/spikes/roofrows.py` loads a build's stored world state, decides heights and roofs
again from the stored typed buildings with the preset, once with every `ridge` key off
and once as the preset is, and compares (`local/c90/roofrows-v3.json`, the final rule;
the counts of the overlap and the cap below are from scratch scripts on the same replay,
`local/c90/steps-v3.txt`).

- **The keyless replay is the code that built the map:** 48,250 of 48,250 stored roofs
  (form, eave, top) come back exactly (15 left out: business fronts made flat later, and
  footprints the build removed).
- **What the key changes:** 28,472 attached pitched roofs become row roofs, 25,859 of
  them turned; 5,422 hips become gables (the 1,472 above and turned hips); 23,016 tops
  change; no eave changes. Forms before: gabled 30,540, hipped 8,206, flat 9,369, slab
  146; after: gabled 35,962, hipped 2,784, flat and slab the same.
- **Do the ridges line up?** 17,265 pairs of neighbouring turned roofs. Their ridges
  are parallel (angle p90 0.66 degrees). Where the neighbours' eaves are level (10,313
  pairs, within 0.3 m), the ridge tops agree within 0.3 m for 88 % (p90 0.40 m) and 73 %
  read as one ridge (top within 0.3 m and ridge lines within 0.5 m in plan); the rest
  lie up to 1.6 m apart in plan (p90), from houses of different depth or set back from
  the street line. Over all pairs the ridge top steps p50 0.26 m, p75 0.76 m, p90
  2.98 m, almost all of it the eaves' own step (p75 0.56 m, p90 2.89 m): neighbours on
  a hill or of different storeys, which a real terrace has too.
- **Rise cap compared** (level-eave pairs): cap 4.5 m: ridge tops within 0.3 m 88 %,
  front slopes within 2 degrees 83 %; cap 5.5 m: 80 % and 91 %; no cap: 76 % and 98 %.
  4.5 m keeps the ridge line level at the cost of a gentler front slope on deep houses.

Is the simple rule enough? From the measures, yes for a first look in game: the
sawtooth is gone in every row the rule reaches, ridges are parallel and three quarters
of level neighbours read as one ridge. What is left are steps that follow the ground and
the storeys (real) and ridges up to about 1.5 m apart in plan where the houses differ in
depth. Joining a row into one roof (or anchoring every ridge at a set distance from the
street front) would remove the last kind; it needs the street side of each house and
uneven roofs, and is not done. Whether it shows from the street is for the in-game look.

**Renders (geometry only, no game texture):** the roofs as a hillshaded height field,
before and after, from above and from the camera positions of the earlier shots
(`local/c90/renders-v3/`, `top0_*` Douglas Street, `top1_*` St Patrick's Hill and the
streets round it; `cam*` low oblique views, coarse). From above the striped rows become
continuous ridges along the streets.

## Maps without the key are unchanged (measured)

- **Roofs:** the same replay on the owner's stored Cochem (5,145 of 5,145, generator
  23) and Lock Haven (5,555 of 5,555) builds gives every stored roof back exactly, and
  with the shipped presets no roof changes (no class has the key: `rows` empty, no
  change counted; `local/c90/roofrows-cochem.json`, `roofrows-lockhaven.json`).
- **Meshes:** every building of the stored Cochem (5,156) and Lock Haven (5,557) builds,
  with the map's own preset deciding the roofs, drawn as textured buildings (synthetic
  looks, no game data) once with the 0.8.1 engine source (`git archive 71dfd32`) and once
  with this branch: detailed, collision and stand-in meshes of every tile (Cochem 185,
  185 and 166 tiles, Lock Haven 333, 338 and 326), their looks, standing heights and
  doors are byte for byte the same. The same on a 440 m window of Cork round Douglas
  Street (708 buildings) with the key off. With the key on that window all 9 tiles
  differ; the wall triangles grow by exactly the 136 gable triangles of the 68 hips
  made gables, roof and eaves triangles fall by as many, chimneys and doors the same.
- **Tests:** a preset without the key, a key on another class and a detached house give
  the same roofs as before (`test_buildings_heights.py`); the shipped presets: only the
  British Isles row classes have the key (`test_building_preset.py`); a textured terrace
  with the key has one ridge line along the row, flush ends, a chimney on each party
  wall and the same walls, doors and windows as without it (`test_facades.py`).

## Full Cork build (measured)

Built from a frozen worktree at ee3fe06 into the job's private library
(`local/lib-c`, a copy of the night's last Cork library), `engine build cork-ireland
--full`: 6,283 s (the source build 6,034 s). A first build from c2e463d was stopped
after about 9 minutes when the mapped-height walls above were found; it left nothing
used.

The build's own log: `attached pitched roofs under ridge=along_row: {'already along the
row': 1141, 'hip made a gable on the party walls': 1472, 'mapped hip kept': 24, 'no
party wall found': 804, 'row roofs cut back to meet a neighbour': 25650, 'turned across
the party walls': 25859, 'turned, mapped height kept': 1047, 'turned, rise capped':
9194}`, the same counts as the offline replay. Building model triangles 2,350,564 ->
2,339,872 (hips made gables: fewer roof faces); collision triangles 976,128 the same;
stand-in triangles 434,506 the same; largest tile model 37,426 -> 37,321 vertices,
largest collision tile 20,148 -> 20,440 vertices (limit 65,535).

Against the source build (`tools/spikes/outhash.py`, 2,826 files each, none gone or
new): 1,946 the same, 880 differ, each from the roofs or from the one known change in
the code since 7b406a4:

- 450 tile models (`sae_t*.dff`): exactly the tiles that hold a changed roof (451
  tiles hold one; in one of them the changed roof draws the same);
- 425 stand-ins (`LODsae*.dff`), all in those tiles: a stand-in box rises to the middle
  of its roof;
- `terrain.col`: the roofs' collision (one file holds every tile's);
- `main.scm`: 22 pickups standing on roofs moved in height only (x and y the same), one
  unique stunt jump left out, and the mission-respect line of 7b406a4 that main no
  longer has (walked instruction by instruction: nothing else differs; the file 85
  bytes shorter, 80 for the jump and 5 for the respect line);
- `pickups.ipl`: that stunt jump's ramp left out. The jump (at -1286, 2412) flew over
  a row of turned houses whose ridges rose 1.6 to 2.3 m; the build now finds a building
  in its flight path. Stunt jumps 27 -> 26, the map's dummies 2,449 -> 2,448;
- `findings.json`: one new finding, that jump not written; the thinned-placements text
  with the new dummy count;
- `saearth-map.ini`: the build fingerprint.

No texture dictionary, path file, placement file other than the pickups, radar tile or
other model differs.

## Shot list for the in-game look (coordinator)

`local/c90/terraces.shots.txt` in the job's worktree, for `tools/spikes/run_unattended.py`
(map coordinates; the earlier Cork places plus three new views over Douglas Street; the
first view waits 20 s for the ground to stream in):

    hud 0
    clock 13
    douglas 305 -543 9.5 427 -587 9 20000
    douglas_back 427 -587 9 305 -543 9.5 8000
    douglas_above 290 -520 35 420 -600 12 8000
    douglas_close 340 -548 20 372 -566 12 8000
    hill_down_top 405 598 55 374 300 9 10000
    hill_down_mid 396 505 43 374 300 9 8000
    hill_up 374 296 13 396 520 40 8000
    bells_field 330 700 57 250 150 8 10000
    shandon_down -174 529 27 -216 417 16 8000
    barrack_up -54 -409 14 -129 -496 21 8000
    north_above -50 150 90 -150 550 25 10000
    garage_turn -5 725 40 -23.2 743.8 23 8000
    weak_turn -705 1920 105 -726.2 1939.7 89 8000

What to look for: no gable per house facing the street; ridges along the rows; where
neighbours meet, no flickering strip on the roofs; chimneys standing on the party walls;
the stepped ridges on St Patrick's Hill; walls, windows and doors as before. The last two
look at houses turned by a weak reason (one with a whole long side against a garage,
one with a 4 % contact, also with a garage): does the turned ridge look wrong there?

## Not done (said plainly)

- Not seen in game. The shot list above is for the coordinator; the built map is in
  the job's library (`local/lib-c/maps/cork-ireland`), not installed anywhere.
- The renders are of the height field only (no textures, no chimneys); they show the
  ridges, not how the roofs look in the game.
- A row is not joined into one roof; ridges of neighbours of different depth can lie up
  to about 1.5 m apart in plan.
- A mapped `roof:orientation` (`along`/`across`) is not read.
- An end-of-terrace house gets a gable at its free end (common in Ireland and Britain;
  some are hipped). The same goes for a pair of semis whose near-square halves had
  hips: they become gables.
- No smallest party-wall share (above): 222 turned roofs rest on under a quarter of a
  side, 146 roofs on a garage, shed or canopy alone.
