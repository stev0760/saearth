# Spike 31: night and ground, and the scenic ring

Date: 2026-11-26 (night). Map: Lock Haven (the full test build). Phase 1 of the job was
**offline only**: another agent had the game, so nothing here was seen in game. Every
claim is marked **measured** (build output, offline scripts on the built files),
**read** (gta-reversed as documentation, the research notes) or **inferred** (my
reasoning). What needs the game is listed at the end with the places and times to look.

The job (owner's top complaint of the evening, reports 86, 90, 91, 92 in
`local/reports/6`): "we need to deal with our distant scenery ring. Not only can we
sometimes see through it where our LOD and the distant ring don't match up evenly
depending on what is loaded but our distant scenery doesn't have the trees on it, it's
just blank green. So there is an obvious seam." Plus night colours, a 2dfx writer with
lights, and the plant budget with ground clutter (`research/stock-world-dressing.md`,
`research/stock-model-effects.md`).

## Builds (measured)

All built with the full flag set of spike 27 (`local/spikes/p27/flags.txt`) into folders
of my own through a wrapper of `tools/spikes/realterrain.py` that does not copy reports
into the library (`local/spikes/n31-*`, logs `local/spikes/n31/*.build.txt`); no library
lock was taken, the work copy was not touched. Each new part has a switch
(`--no-far-land`, `--no-far-forest`, `--no-night-colours`, `--no-lights`,
`--no-plant-budget`, `--no-procobj`; options `far_land`, `far_forest`, `night_colours`,
`lights`, `plant_budget`, `procobj`, tuning, default on), so the before build is the same
tree with all six off (other agents were changing the tree tonight).

| | Before (`n31-before`) | After (`n31-after`) |
|---|---|---|
| Ring rim above the core edge (seams.py) | up to 44.7 m, 3,700 m of edge open | -3.0 m everywhere, 0 m open |
| Far mesh under the core | none (a hole) | floor, 100 % covered, clearance at least 3.0 m |
| Ring models (always drawn) | 2, 6,192 vertices, 335 KB | 2, 26,010 vertices, 1.55 MB |
| Ridge crowns (always drawn) | none | 2 models, 6,150 crowns, 86,100 vertices |
| Belt crowns (draw distance 1,500) | none | 38 models, 16,357 crowns, 228,998 vertices, 14 MB |
| Far vertices drawn at the map centre (factor 1.0 / 1.8) | 6,192 | 112,110 / 112,110 |
| ... at report 92's spot by the north edge | 6,192 | 160,312 / 191,154 (7 / 11 belt models) |
| Stand-in dictionary `saelod.txd` | 6.38 MB | 6.38 MB (+ one 64 px canopy texture) |
| Models with night colours | none | all 2,386 (the 42 far models included) |
| Light effects | 0 | 2,948 on 228 tile models in `n31-after`; 2,045 in `n31-final` (the 12 m gap, below) |
| Scatter faces in any 100 m disc (plant slots 256) | up to 394 (p90 394) | up to 212 (p90 202) |
| Cells thinned to their no-scatter twin / to clutter | | 75,710 / 1,618 |
| `procobj.dat` | none (stock) | 85 rows, 7 of them ours |
| Model files (`models/*.dff`) | 638 MB | 715 MB (+12 %: the night set is 4 bytes a vertex; far crowns 19 MB) |
| Map folder | 693 MB | 770 MB |

Night luminance ratio of the written models (measured, mean night/day over vertices):
forest models 0.45, street models 0.38, ground tiles 0.40 (terrain, roads, buildings and
lit pieces together), ring 0.44 (half its faces canopy).

`n31-final` is the after build with the two last rules (the corona gap and clips, the
floor margin growing inward); its seam numbers are the same (rim -3.0 m, 0 m open, floor
clearance 3.0 m, 100 %), folder 774 MB.

Determinism: `n31-after` and `n31-after2` (built 28 minutes apart, `outhash.py`) differ
in three files only: `models/sae_s296.dff`, `nodes34.dat` and the map ini's build hash.
Another agent edited `generate/streetscape.py` at 23:13, between the two builds (file
times); every file of this job (ring, floor, crowns, night sets, lights, procobj) is
identical.

Cost: frame rate was not measured (no game). Stability: the far crowns are 42 more long-
range models kept loaded by the plugin (about 20 MB); the night sets add about 12 % to
every model file and so to the streaming memory (spike 28's peak was 294 MB of 384).
These are the numbers to watch in game.

## A. The see-through seam: what causes it (read, measured)

Three mechanisms, all in the far land as it was built before this job:

1. **Nothing is always drawn under the core.** The ring had a hole exactly the size of
   the core. The core's ground is drawn by the tile models (299 m times the
   draw-distance factor) and their stand-ins (1,500 m times the factor, measured from
   each stand-in's own tile centre; read: `CRenderer::SetupMapEntityVisibility`, the
   stand-in's radius is `LODDistMultiplier x draw distance`). The core is 6 km wide, so
   from anywhere in it some tiles are beyond their stand-in's reach and nothing draws
   there: the sky shows between the last drawn stand-in and the ring. Measured on the
   spike 28 build (`tools/spikes/seams.py`): from the map centre 81 % of the tiles are
   beyond the stand-ins' reach at factor 1.0 and 35 % at 1.8; from the middle of the
   south edge 90 % and 67 %. Hills in between hide most of it, so it shows only
   "sometimes". The same hole opens on the one tile with no stand-in
   (`options.BAD_STANDIN_TILES`, the north-west corner tile 552), and for a moment
   wherever a stand-in streams back in and fades up from transparent
   (`plugin/README.md`).
2. **The ring's rim stood above the core's edge.** The ring's inner rim ran on straight
   250 m chords between ring samples, sunk 6 m. Where a valley crosses the core edge
   between two samples the chord stands above the ground of the edge; seen from inside,
   the slot under the rim looks through to the ring's culled back faces (the sky).
   Measured on the spike 28 build and on this job's before build: the rim stands up to
   **44.7 m** above the core's edge (stand-in ground, sampled every 25 m, the tile without
   a stand-in left out), over **3,700 m** of the 24 km of edge.
3. The same chord rule at the joint of the ring's two bands at 9 km (1 km chords, 20 m
   sink); far away, so rarely seen, but the same fault.

### The rule (`saearth.ring.far`)

**The always-drawn far mesh has no hole, and every rim of a coarser surface lies on or
below the finer surface it meets.**

- Under the core the ring's inner band continues as a **floor** on a 50 m grid. Each
  floor vertex lies at the lowest core ground within 75 m of it (the tiles' 12.5 m
  ground and the stand-ins' coarser ground sunk 0.5 m both count: `lower_envelope`),
  minus a margin: 3 m within 250 m of the edge, growing to 12 m from 750 m inside
  (`floor_margin`). A flat triangle never rises above its highest corner, so the floor is
  under every drawn top surface of the core at every point and shows only where nothing
  else is drawn: beyond the stand-ins' reach, on tile 552, while a stand-in fades in.
- The floor's boundary vertices are the ring's inner rim, every 50 m along the core's
  edge, so the rim is below the edge everywhere. Ring cells next to the core are fans
  from that fine rim to the ring's own samples.
- The outer band's rim vertices lie at the lowest drawn height of the inner band's
  outer edge along both segments they start, minus 1 m.
- The 3 m floor margin: two depth steps of a 24-bit depth buffer at the farthest
  distance where a stand-in and the floor are both drawn on foot (stand-in 1,500 m x
  factor 1.8 = 2,700 m; near clip 0.3 m; one step 2,700^2 / (0.3 x 2^24) = 1.45 m).
  Some vehicle cameras use a nearer clip (0.05 m, read), with coarser steps: the floor
  could flicker through flat, far stand-ins there. And from high ground the stand-ins
  draw up to 2.2 times further (the game's altitude stretch for long-range models above
  world z 80, read): out to about 5.9 km, where one step is about 7 m. Deep inside the
  core the floor is seen only beyond the stand-ins' reach, so it goes 12 m down there;
  near the edge (the rim, the corner tile without a stand-in, both seen close by) it
  stays 3 m. In-game check from the ridge spots.

The offline measure (`far.seam_report`, run by every build and printed in its log, and
on any built folder by `tools/spikes/seams.py`): the far mesh's highest point just
outside the core edge minus the edge's ground, every 12.5 m along all four sides
(must be negative); the far mesh's clearance under the core's ground on a 25 m grid
(must be positive); and the share of the core it covers (must be 100 %). Tests:
`tests/test_ring_far.py` (a synthetic 40 m deep valley crossing the edge between two
ring samples: the old band leaves a 10 m+ slot, the new one none; the floor under the
coarser stand-in ground too; the band watertight in plan; the outer band's rim).

## A2. Report 92: the map-edge view (measured)

Report 92 stands at (-2152, 2962), 38 m from the north edge, looking north. The core
tiles there are wooded up to the edge in the build: the forest models of tiles 553 to
556 reach y = 3005, about 10,000 tree vertices in every 50 m band up to the edge; the
mapped woods (forest weight) are 1.0 west of x = -2250 along the edge (scratch script
on the cached map data). So the bare smooth hills in the picture lie **beyond the
edge**: what is in view past 38 m is the ring, which had no trees and a rim up to tens of
metres off the core's edge. Inferred: with the dev machine's factor the near forest model
draws to 360 m and its crown stand-in beyond; at the owner's factor (not known) the
forest model of the tile to the left may already be its crown stand-in at 240 m. The
belt of far crowns below is what fills this view.

## A3. The far forest (`saearth.ring.cover`, `saearth.build.glue.farland`)

**Where.** There is no land-cover data outside the core: the map data is fetched for the
core only. The ring's cover is **inferred** from the core's own mapped woods: the forest
share of the core's ring samples by slope class (7) and relative height (5 classes,
height above the mean within 1 km: valley floor to ridge), applied to every ring sample,
then turned into coherent woods and clearings by a smooth seeded noise whose threshold is
the share. A class with too few core samples falls back to its slope band, then to the
core's overall share; a core with no woods gives a treeless ring (a desert core, a
desert ring). The rim and the floor take the core's real cover. This replaces the old
slope rule (`groundcover.ring_canopy`: woods on every 5 to 32 degree slope, a Lock Haven
assumption). Fetching real land cover for the ring is an open question for the owner.

**How it is drawn**, all in the stand crowns' own colour and light (spike 28's
`crown_look`):

- **Canopy shell**: the ring's wooded faces lifted 0.55 of the trees' mean height and
  drawn on their own material: a speckled canopy texture (64 px, 40 m a repeat, round
  crowns lit from the baked sun's side on dark gaps) whose mean is exactly the crown
  texture's colour, with the crowns' lighting (ambient and diffuse 1.0, as the trees and
  the crowns since spike 28; the ground faces stay prelit only). Far off, where the
  texture's mips average out, it is the crowns' colour.
- **Belt**: lumpy crowns (the forest stand-ins' own shape) in a 600 m belt outside the
  core edge, at the forest stand-ins' own spacing and size within 200 m of the edge, at
  twice the spacing and 1.6 times the radius beyond; standing on the drawn ground, where
  the cover is. Cut into models per 750 m of edge, each placed 10 m inside the edge with
  its bounds stretched over its own position (the game draws nothing whose bounds miss
  the world box, spike 01), draw distance 1,500 (the forest stand-ins'), so they come and
  go with the forest stand-ins inside the core: the trees do not stop at the edge.
- **Ridge tops**: beyond the belt to 9 km, six clump crowns (twice the radius) around
  every wooded ring sample at least 4 m above its eight neighbours: the skyline gets the
  canopy's broken outline. Always drawn, like the ring.

Choice by cost (measured, below): a crown everywhere in the inner band would be about
1.75 million vertices (estimated from the inner band's wooded area at the forest
stand-ins' density); the belt plus the ridges are 315,000 vertices in all, of which
about 112,000 (ring and ridges) are always drawn and 50,000 to 80,000 more of belt near
an edge.

## B. Night

### Night colours (`saearth.generate.nightlook`, `writers.dff`)

The writer now writes the night set (chunk 0x253F2F9: a non-zero u32, then one RGBA per
vertex) after the bin mesh, as stock files order it. Every model the build makes gets
it: tile ground, street and forest models, their stand-ins, the ring, the floor, the
belt and ridge crowns. Stock models we place (lamps, trees, stand-in buildings) carry
their own.

Rule: night = day x the factor of the surface kind, in a tint. Factors are the stock
map's own night-to-day luminance by kind (measured in the research): terrain 26/89,
roads 30/80, street furniture and structures 28/74, trees 31/69, buildings 34/67;
ground and plants a little blue. Lit pieces (as first built): shopfront and shop-door
bays warm and brighter than by day (1.15); 35 % of front-door bays (seeded by place) kept
a warm porch light (0.9); business signs, fascias and name boards keep their day colour
(emissive). **Replaced in spike 47** (`docs/spikes/47-play-test-fixes.md`, reports
100-103): the lit bays glowed as flat orange walls and doors, so walls and doors now take
the building factor, and only window panes light, as quads of their own over the glass
(a seeded half of shop panes; a few panes on the street walls of houses and upper
storeys). The porch-light and shopfront coronas are unchanged.
The kind of a vertex is that of its first triangle, from its material's texture name:
the facades' looks and the business textures by name, the building atlas pages through
the atlas plan (the face's texture coordinates name its cell), the build's own ground,
road, structure and tree textures by prefix.

Not done here (measured cost first, as the brief asked): lit windows on upper storeys.
The upper storeys of a wall are one quad over all bays and storeys (`_facademesh.py`), so
a night colour there lights the whole wall, and since the drawn colour is texture times
vertex colour, a brighter vertex colour cannot make a dark window pane bright. Per-window
light needs window quads of their own: done in spike 47 (pane quads over the `glass=`
rectangles of `stock-looks.txt`).

### 2dfx (`saearth.writers.twodfx`)

A writer and reader for the effects chunk (0x253F2F8) with lights (type 0, 80 bytes),
particles (type 1, 24 bytes) and road-sign text (type 7, 88 bytes; world coordinates,
four lines of 16, the font's known characters checked), written after the night set.
Round-trip tests (`tests/test_writers_twodfx.py`): effects encode and decode to the same
values; the light layout at the stock offsets; the sign flags (line count 0 = four,
characters per line, colour) and padding; refusals (long or unknown characters, bad
sizes, non-finite positions); a DFF with night colours and effects read back by the
catalogue reader (`dffread` now returns the prelit, night and effect bytes); a DFF
without extras byte-identical to before. No sign is placed (the road-signs job will).

**Lights placed** (night only, steady, corona only, no point light: the game has 32
point-light slots and 64 coronas for the whole scene and silently skips a corona when
the table is full or it is beyond its far clip, read in `CCoronas::RegisterCorona`): one
over each business sign or fascia cluster (white, far clip 80 m), each lit shopfront
(warm, 60 m) and each porch-lit door (orange, 50 m), at most 48 a model, signs first.
None within 12 m of one kept before it. Stock lamp posts and traffic lights bring their
own and get none.

Corona budget (measured offline on the town, 10 m grid, every light whose far clip
reaches the point, stock lamps and traffic lights from the placement files counted at
their stock light counts with a 100 m clip): the first rule (far clips 80/60/50 m, only
the 48-a-model cap) put up to **43** of our coronas and **59** in all within reach of
one point, near the game's 64 shared with the stock traffic lights. With far clips of
60/40/30 m and the 12 m gap (kept within each model): **15** ours at most, **42** in all
at most (measured on `n31-final`, 2,045 lights). The final build uses the second rule.

## C. Plant budget and ground clutter (`saearth.generate.plantbudget`)

- **Budget**: the game tracks 256 ground triangles within 100 m for grass and objects
  together (read). Cells on a scatter surface are thinned by an ordered dither to their
  no-scatter twin so that no 100 m disc holds much more than 200 scatter faces; each cell's
  share comes from the busiest disc it belongs to. Twins keep the feel: grass to
  `MEADOW` (loose, grass sounds, already the surface under roads), forest floor and scrub
  to `VEGETATION`.
- **Slivers**: road-verge faces under 10 m2 on a scatter surface (they grow nothing at a
  density of 0.1 a m2 but take a slot) take their twin.
- **Clutter**: rock outcrops (`ROCK_DRY`) become `P_MOUNTAIN` with stones and rubble;
  woods keep tall grass and generic bushes and lose the stock's dynamic conifers and ash
  (`*_PO`: our stands are the trees, and dynamic objects use the 350-object pool). The
  map's `data/procobj.dat` is the user's own file with the rows of those two surfaces
  replaced, written at build time (never in the repo); only static models of the stock
  `procobj.ide`, and only climate-neutral families (no cacti, Joshua trees or desert
  bushes).
- Not done: the collision face light byte (night nibble, research A3) lives in
  `writers/col.py`, which another agent owns tonight; `build_col_model` takes no light
  value. Open item.

## Files

New: `engine/src/saearth/ring/far.py` (floor, bands, seam measure),
`ring/cover.py` (inferred cover, canopy texture, belt and ridge crowns),
`build/glue/farland.py` (the far land of a build), `generate/nightlook.py` (night
colours and lights), `generate/plantbudget.py` (plant slots, slivers, clutter, the
procobj file), `writers/twodfx.py` (2d effects), `tools/spikes/seams.py` (the seam
measure on a built folder). Tests: `test_ring_far.py`, `test_ring_cover.py`,
`test_nightlook.py`, `test_plant_budget.py`, `test_writers_twodfx.py`.

Changed (small exact edits): `writers/dff.py` (night set and effects after the bin mesh;
without them the bytes are unchanged), `catalog/dffread.py` (returns prelit, night and
effect bytes), `build/pipeline.py` (the far-land branch of the ring stage, night sets and
lights at every model write, the plant budget, procobj.dat), `build/options.py` (six
tuning switches), `build/glue/lodtex.py` (extra textures), `build/glue/groundcover.py`
(slivers), `tools/spikes/realterrain.py` (the six `--no-...` flags).

Checks: all 1,497 engine tests pass (`dev.py test`); mypy is clean on every file of this
job. `dev.py check` fails at lint and type-check in files of other agents only
(`tools/spikes/benchmark.py`, `tools/spikes/run_unattended.py` formatting; mypy stops on
`tests/test_kit.py` importing `tests.test_props_rules`).

Note: two builds of this job started while the benchmark agent's flag file was present
(a mistake in my wait loop, at about 23:00); I stopped both within a few minutes, and
built again after the flag was gone.

## What needs the game (phase 2)

Teleport places (x y z, game frame of this build) and times. About 40 minutes of
unattended runs, muted, through `run_unattended.py`, with `weather 14` for comparisons:

| Shot | Where | Times | What to look for |
|---|---|---|---|
| r86 | -1871.8 -1852.3 39.0 looking (-0.18, -0.97) | 12:00, 21:50 | far hills wooded; at 21:50 not glowing |
| r90 | 1475.2 -571.8 43.2 looking (0.89, -0.43) | 02:07, 12:00 | the ring's hill dark at night, wooded by day; floor never shows sky |
| r91 | -1173.3 1139.7 41.8 looking (-0.40, 0.90) | 06:23, 12:00 | the dawn ramp (06:00 to 07:00) on our models |
| r92 | -2151.3 2957.2 66.6 looking (-0.18, 0.93) | 07:33, 12:00, 00:00 | belt crowns continue the edge woods; no bare band at the edge |
| ridge_north | -2750 2950 265 looking north to -2750 3950 | 12:00, 00:00 | the corner tile without a stand-in (552): floor, not sky; floor flicker on flat ground far below |
| ridge_south | 1950 -2750 390 looking south | 12:00, 00:00 | core/ring joint along a ridge; belt to ridge crowns |
| ridge_east | 2950 -2225 373 looking east | 12:00, 20:30 | the evening ramp; canopy vs crowns colour |
| far_centre | 0 0 300, sweeping round | 12:00 | from the centre, the core beyond 2.7 km: floor and ring, no sky strips |
| ramp_sweep | the standard town sweep | 20:00 to 21:00 | frame times during the evening ramp: the game re-blends the prelit colours of every visible model with a night set as the balance changes (read); our tile models hold up to 64,000 vertices against stock pieces of a few hundred |
| main_street | -748.7 -631.5 71.2 looking (-679.4, -593.4) | 00:00, 22:00 | lit shopfronts, signs, porch lights; coronas; stock lamps still lit; no geometry glowing |
| vehicle | any edge view from a car, first person | 12:00 | floor flicker through flat stand-ins (near clip 0.05) |

Also from the log: the streaming peak and lowest free address space against spike 28,
the pools (42 more long-range models), frame rates of the standard sweeps, and the grass
and procedural objects in a wood and on a lawn walked into (spike 09's open items),
whether `p_rubble` stones appear on rock outcrops and no `_PO` trees in woods.

## Phase 2: in game (2026-11-27 morning)

Run: `n31-final` installed as a spike folder in the work copy (the app map `n32g` switched
off, kept), plugin as found (md5 70f41c58, not rebuilt), unattended and muted through
`run_unattended.py`, weather forced sunny. Shot lists `local/spikes/n31/look.shots.txt`
and `look2.shots.txt`; pictures and logs in `local/shots/n31-look/` and
`local/shots/n31-look2/`. Afterwards `n32g` was switched on again and checked against
`local/hold-n32/n32g.hash.json` (2,736 files, all equal, none extra); exe-side files,
`saearth-reports.txt` (94 lines, md5 71339d0e) and `saearth-reports/` (94 files) unchanged.
No fault in any run.

**Seen:**

- **No see-through.** In none of 66 pictures does sky show between the core and the ring
  or through the core, by day or at night, from the report spots, from 300 m over the
  centre in four directions (`far_*`), over the corner tile without a stand-in
  (`corner552_*`) or above the edge ridges (`ridge_*_hi_*`). Pass, for these views.
- **Far forest.** The ring's hills read as forest: speckled canopy, crowns on the
  skylines, the belt continuing the edge woods (`r92_day`, `far_n_day`, `ridge_*_hi_day`,
  `r86_h20` against report 86). Report 92's bare hills are now wooded. Pass, with faults:
  - the far canopy is bluer and darker than the near stands by day (`ridge_north_hi_day`,
    `ridge_south_hi_day`): a colour step at the stands' draw distance;
  - single ring triangles with no canopy among wooded ones show as flat pale-green
    triangles (`ridge_north_hi_day`, `r92_day`): the per-face cover rule makes geometric
    clearings; a softer edge (cover per vertex, blended) is needed;
  - belt clumps near the camera are large and angular, some nearly black
    (`corner552_day`, `r92_day`): the 1.6x clumps and the darkest tones are too strong
    close up;
  - the speckle repeats visibly over large flat stretches (`ridge_south_hi_day`).
- **Night.** No glowing ground or ring at 00:00 or 02:00 (`r90_night` against report 90,
  `ridge_north_hi_night`, `far_*_night`). Shopfronts lit warm, porch-lit doors visible,
  stock lamps lit (`signs_night`, `main_street_night`). Our coronas could not be told apart
  from the stock lamps' in these pictures (inconclusive). The street-tree crowns of the
  stand-ins stay rather pale at night (`town_oblique_night`).
- **Dusk ramp.** Town sweep at 20:00: 99.1 fps against 99.2 at 12:00 in the same run
  (pictures included); no hitch from the night re-blend measured.
- **Car view** (`car_edge_s`, `car_edge_e`, chase camera): no floor flicker seen; the
  first-person near clip was not reachable with the shot commands. Inconclusive.

**Timing** (`tools/spikes/benchmark.py`, 3 runs, `local/bench/n31-final/results.md`):

| Route | n31-final avg / 2-frame 1% low | Spike 29 baseline (LH) | Spread |
|---|---|---|---|
| downtown | 104.4 / 63.8 | 81.6 / 48.7 | 1.7 % |
| forest_road | 113.7 / 71.6 | 110.8 / 80.1 | 3.3 % |
| motorway | 105.8 / 65.3 | 104.8 / 64.4 | 5.6 % |

Triangles a frame 425k to 472k (spike 29: 250k to 295k), streaming 119 to 175 MB (83
to 154), no frame over 50 ms, no fault. Not like for like: the baseline was an older
build, and other agents' work since then (collision, streetscape) is in `n31-final` too;
there was no time for an `n31-before` run. The far land and night sets did not lower
the frame rate on these routes; they raised the triangles and the streaming memory.

Also seen, not mine: a large pale-blue box beside the houses at the rail yard
(`r90_night`, also in report 90); dark slabs beside the bridge approach (`r86_h20`, also
in report 86).
