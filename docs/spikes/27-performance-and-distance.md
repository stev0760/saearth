# Spike 27: performance and distance

Date: 2026-11-26. Map: Lock Haven (the full test build), Cochem as the second test
place. Game: stock 1.0 US exe, our ASI plugin, ModLoader, the slim base archive, the
engine's own main.scm. Every in-game result below was seen in unattended, muted runs
through `tools/spikes/run_unattended.py`; pictures and logs are in
`local/shots/<label>/`, before/after pairs in `local/shots/compare-27/`. Marked
**measured** (logs, build output, `meshstats.py`), **seen** (in a picture), **read**
(gta-reversed, the exe's bytes) or **inferred** (my reasoning). The research this job
carries out is `docs/research/stock-streaming-and-standins.md`.

## What was run

Full flag set of the brief (`local/spikes/p27/flags.txt`). Builds in `local/spikes/`,
build logs in `local/spikes/p27/<label>.build.txt`.

| Label | Build | Shots | What it is |
|---|---|---|---|
| `p27-before` | the code as found (identical to the installed spike-26 build: `outhash compare` SAME) | `perf,bizcost` | before |
| `p27-beforeair` | the same folder | aerial sweeps and lit-bridge views only | the before helicopter sweeps again (the first had the camera inside the helicopter) and the bridge views with the corrected target |
| `p27-s1` | step 1: welded vertices, walks laid on the ground with vertices only at bends and grade changes, fewer handrail pieces | `perf,bizcost` | step 1 |
| `v27b-nostreet`, `-nofacade`, `-nosigns`, `-nostands`, `-noprops` | step-1 code with one layer off (`--no-streetscape`, `--no-facades`, `--no-signs`, `--no-stands`, no `--props`) | `bizcost` | test (b): where the town frame time goes |
| `p27-s2` | step 2: ground, streetscape and forest as separate models per tile, the split rule, reused model ids, crowns in the forest's own stand-in | `perf,bizcost` | step 2; also tests (d) and (e) |
| `p27-s3` | step 3: textured stand-ins from a picture of the core, bridge decks in the stand-ins, crowns at the trees' own places, flat-ground simplification | `perf,bizcost` | step 3 (stand-in ground drew black: a bug, fixed in s5) |
| `p27-s4` | step 4: draw distance by kind (streetscape 120, forest 200) | `perf,bizcost` | step 4 |
| `p27-s5` | all steps, stand-in colour fixed, forest drawn last, fewer crowns | `perf,bizcost,biztest` | the after candidate |
| `p27-d45` | s5 with `--stand-spacing 4.5` | `perf` | step 5: the denser forest |
| `p27-cochem` | s5 code, Cochem recipe from the temporary library, the app's options (ring 25 km, sparse forest) | `core,perf,facades,water,roads` | the second test place, in the temporary game copy |
| `p27-final` | the engine path (`saearth build lock-haven-pa` on the temporary library, built twice, then `install`) | the s5 shot list plus the lit-bridge views | the build left installed |
| `p27-final-kerb` | the same | a vertical line profile across a town kerb | kerb collision in game |
| Kiruna | the engine path (`saearth build kiruna`, temporary library) | none | the app's build path still builds a second place: 389 s, 712 MB, 506 forest models |

New tools:

- `tools/spikes/meshstats.py`: reads a built folder's models and reports sizes,
  stand-ins, model ids and their ranges, and the working set at a point at the
  draw-distance factor 1.0 and 1.8, by texture kind, model kind and material count (the
  research's numbers for the old build come out the same: 187,394 triangles in the town
  at 1.8).
- `local/spikes/p27/table.py` (frame rates, streaming peak, address space, pools and
  render-list maxima from a run's log), `bridgecams.py`, `kerbspot.py`, `pngmean.py`:
  small scripts of this job, kept beside its builds.
- the `perf` shot group (`tools/spikes/perfshots.py`), cameras found by rule from the
  layers: the four standard sweeps; four street views in the tiles with the most
  buildings; the woods from town, from the motorway and from the air at three heights;
  the longest lit bridge and the two largest buildings from 300, 600 and 1500 m; a
  forest road from 2.5 and 40 m up and a sweep along it; aerial sweeps at 150 and 350 m
  on foot and in a helicopter; a line test at a stand tree; a kerb profile.
- the plugin logs the renderer's list counts with every sweep picture and camera shot
  and their largest values per sweep.

## The in-game tests first (research section 9)

**(a) The renderer's lists (measured).** Before any change, over all sweeps: visible
entities at most 65 of 1,000, visible stand-ins at most 292 of 1,000 (`sweep_we`), super
stand-ins 0, invisible list at most 65 of 150. After the split (s2 to s5): stand-ins at
most 507 (707 with the 4.5 m forest), visible entities at most 62. **Contradicts the
research's warning** that 576 resident stand-ins plus crown stand-ins could overflow the
1,000-entry list: the frustum holds about half of them at most. The plugin now moves
both lists to 4,000 entries anyway (below), because the game never checks the bound.

**(b) Where the town frame time goes (measured, one run each, spread about 2 fps).**

| Town sweep | fps |
|---|---|
| step 1, all on | 81.5 / 79.7 (two rounds) |
| no streetscape | 83.3 |
| no facades (vertex-colour boxes) | **86.9** |
| no name signs | 80.8 |
| no forest stands | 78.4 |
| no props (stock trees and street furniture) | 79.7 |

Only the facades move the town frame rate (+6 fps). The textured buildings bring the
town working set from 267 to 765 materials (measured: `materials` in meshstats), each a
draw call, while their triangles are 21 % of it. **Contradicts the research's ranking**
(it put sidewalks and kerbs first, "frame cost here is geometry rather than draw
calls"): steps 1 to 4 cut the town's triangles from 187,394 to 107,288 at factor 1.8
and the town sweep stayed at 76 to 82 fps throughout (table below). The cost is draw
calls, not triangles (inferred from the two measurements together).

**(c) The aerial check in a vehicle (measured, seen).** With the player in a
helicopter 125 m and more above the ground the log says `sky 1` on every frame
(`CRenderer::ms_bInTheSky`); on foot it is 0. The game then asks for no detailed
models: the map seen from the air is the stand-ins, which the pictures show
(`perf_air_heli*`). Frame rates alike (before: 124.8 on foot, 123.7 in the helicopter at
150 m). The first before run had the camera inside the helicopter (the sweep carried the
player 3 m under it); the plugin now carries a player in a vehicle 25 m under the
camera, and `p27-beforeair` repeats the before sweeps.

**(d) A model at a reused id (measured, seen).** From s2 on, 1,191 to 1,385 of the
map's models sit at ids the dropped stock exterior defined (3167 to 4637 in this
install). In game: the stair walks of `biztest` find "ground below ... (model 3457)",
a streetscape model at a reused id, and climb its stairs (heights rising 44 to 55 m);
the trunk line test hits "building model=3981 ... lod=3982 draw=200 collides=1", a
forest model and its crown stand-in at reused ids. No fault in any run.

**(e) A wooded tile split into ground and forest (seen).** Done for every wooded tile
at once in s2 rather than one tile. Seen in `perf_forestroad_*` and the aerial views:
no bald band and no doubled canopy at the hand-over; the crowns now belong to the
forest's own stand-in and hand over at the forest's own distance. Loading was not timed
separately.

## Step 1: slimmer town geometry

What changed (`generate.streetscape`, `writers.mesh.weld`, `generate._flatten`):

- every generated model's vertices are welded (pieces were written as separate
  triangles, three vertices each: walks and kerbs had exactly 3.0 vertices a triangle);
- walks are laid on the ground directly, with vertices only at the line's bends
  (0.05 m sideways) and where the ground's slope changes (1.5 cm), pieces up to 25 m,
  instead of being cut at every edge of the 12.5 m terrain grid; pads where walks meet
  are one flat polygon on flat ground;
- kerbs and sidewalk tops: long straight runs as long pieces (up to 25 m; the thinning
  cut a too-long straight run at its first vertex, which kept nearly every vertex);
- handrails: posts at most every 2.5 m (was 1.8), the rail bends only where the stair's
  ramp does (it was cut at every post);
- flat ground (`generate._flatten`): in the ground model, a vertex whose surrounding
  ground or road faces lie in one plane (1 cm), share one material, carry plane-mapped
  UVs and similar colours, and whose position no other piece shares (no T-junctions),
  is removed and the hole filled again; on straight outlines too. Drawn models only.

Collision: the step-1 build's `terrain.col` has the same faces, vertices and boxes as
before in all 1,160 entries (measured; only 48 bounds moved, because they cover the
drawn mesh). The final build's kerbs are fewer, longer collision pieces: sampled on a
0.25 m grid over three 40 x 40 m patches of town (25,921 points each, every collision
model covering the point), the highest collision surface differs from before by more
than 3 cm at 3, 5 and 3 points, all on the kerb faces themselves (largest 0.27 m: a
point that is now just in front of or behind the vertical face), median 0 (measured,
`local/spikes/p27/colheights.py`). The profile of `p27-final-kerb` (road 39.06, kerb
stone 39.30, sidewalk 39.17 m) is the kerb as it was built before too.

| Town, factor 1.8 (`meshstats`) | Before | Step 1 | After (final build) |
|---|---|---|---|
| Vertices | 424,687 | 245,729 | 162,126 |
| Triangles | 187,394 | 174,016 | 116,591 |
| walk + steps triangles | 48,189 | 38,293 | 10,727 |
| kerb | 17,294 | 17,294 | 3,782 |
| paved + lawn (ground, verges, car parks) | 40,779 | 40,767 | 37,435 |
| bridge steel and handrails | 10,982 | 7,152 | 1,492 |
| buildings + facades | 40,054 | 40,034 | 40,034 |
| roads | 16,414 | 16,413 | 14,083 |
| Materials (draw calls) | 765 | | 704 |
| Town, factor 1.0, triangles | 53,369 | 49,009 | **29,144** |

The stock town views of the research hold 28,185 to 29,094 triangles at factor 1.0 and
75,298 to 79,297 at 1.8: the town is now at the stock level at 1.0 and about 1.5 times
it at 1.8 (it was 1.9 and 2.4 times). Much of the cut at 1.8 comes from step 4 (the
streetscape's own draw distance), not from slimmer pieces. Map-wide the flat-ground
rule took the ground models from 1,397,182 to 1,332,105 triangles in the final build
(1,234,887 in s5, before the rule kept vertices on seams to other pieces). Steps and long stairs (209k triangles map-wide)
are the largest street item left: a tread and a riser per step cannot be fewer without
changing the look.

## Step 2: models by kind, never over the limit

What changed (`saearth.build.models`, `saearth.build.ids`, the tile loop):

- a tile gives up to three models, each only where its kind has geometry: **ground**
  (terrain, roads, car parks, rail bed, bridges and roadside structures, buildings,
  business fronts, name signs; its stand-in), **street** (walks, steps, sidewalks,
  kerbs, handrails and their collision; no stand-in) and **forest** (the stand trees,
  their trunk boxes as collision; its own crown stand-in, one to one);
- `split_to_limit`: any model whose drawn vertices, collision vertices or faces, or
  stand-in vertices would pass 64,000 is cut into 2 x 2 sub-tiles by triangle centroid,
  recursively, each part with its share of the stand-in and the collision: a build never
  fails on the limit. Each model's collision bounds cover what it draws (spike 22's
  rule), and are tight, so a model is filed only into the world cells it reaches;
- model ids: the first ground model of each tile and its stand-in keep the map's fixed
  ids (the plugin's sweep counters read them); every other model takes the next free id
  of a pool computed from the user's install at build time: ids a dropped stock exterior
  IDE defines that no IDE file the map's `gta.dat` or `default.dat` loads defines (the
  map's own `sae_vegepart.ide` redefines stock tree ids, for example), and not 0 to 614.
  11,265 were free in this install (the research counted 11,056). A finding when less
  than 10 % is left; the build checks that no id is defined twice;
- the terrain placement files hold at most 300 lines, each model with its stand-in in
  the same file.

| | Before | After |
|---|---|---|
| Lock Haven models (detailed / stand-ins) | 583 / 577 | 1,339 / 1,012 (576 ground, 312 street, 444 forest) |
| Largest model | 53,081 vertices (a wooded tile) | 52,320 (a forest model); ground at most 13,019 |
| Cochem | fails: tiles of 81,958 and 66,951 vertices | **builds**: largest ground model 20,794, street 29,927, forest 23,280; nothing needed splitting |
| 4.5 m forest (Lock Haven) | (would overflow) | 166 forest models split, 943 forest models, largest 63,630 |
| Model ids | 18,631 to 19,843 | 1,151 fixed + 1,191 reused (3,167 to 4,435) |
| Pointer nodes at game init | 44,722 of 70,000 | **72,000** (raised pool 140,000) |
| Colmodels / buildings at init | 3,787 / 6,723 | 4,543 / 7,914 of 10,150 / 13,000 |

The split needs more pointer nodes than the game has (measured: 72,015 at init in s2,
over the stock 70,000). The plugin now raises the pool (below). The build estimates the
nodes (its world cells plus 20,000 for the rest, calibrated on this run) and says in its
log when a map needs the raised pool; a finding near the raised one.

**The plugin's raised limits (read, then seen).** At load, before the game builds its
pools, the plugin patches the executable's code in memory as limit adjusters do: the
`push 70000` of `CPools::Initialise` (operand at 0x550F46) to 140,000, and the seven
absolute operands that address the visible-entity and visible-stand-in lists (found by
scanning the code section for the two base addresses; all inside
`AddEntityToRenderList`, `PreRender`, `RenderRoads`, `RenderEverythingBarRoads`) to the
plugin's own arrays of 4,000. Each operand is checked against the 1.0 US bytes first; my
first try had the pool operand one byte off, the check refused and patched nothing,
which is how it should fail. Seen in every run since: `limits: pointer node pool 140000
..., lists 4000 each`, no fault.

## Step 3: stand-ins

What changed (`generate.lodlook`, `build.glue.lodtex`, `build.glue.forest`):

- one picture of the core at 128 px per tile (about 2 m a pixel), drawn at build time
  from the layers: the ground's colour as the stand-ins always had it (the look colours
  shaded), with roads, car parks, rail beds and roofs over it; each ground stand-in takes
  its square (`saelod.txd`, 6.4 MB, DXT1 with mipmaps, 576 textures plus the crown
  texture). Vertex colour neutral;
- bridge decks join the ground stand-in (drawn as road in its picture); building masses
  stay in it in their own colours;
- the forest stand-in carries one crown for every seventh stand tree, chosen by the
  trees' own rank hash, at the tree's own place, as tall as the tree, wide enough to
  cover: no grid, no rows. Crowns carry a small light-and-shade texture;
- the forest model draws last (IDE flag 4, as stock trees): with the forest a model of
  its own the sky showed through round the leaves (seen in s2, cyan fringes; gone in s5).

| Stand-ins | Before | After |
|---|---|---|
| Ground stand-in vertices (median / max) | 1,737 / 4,800 (ground and crowns) | 197 / 2,379 (ground only) |
| Forest stand-ins | in the ground stand-in | 435, median 1,428, max 3,384 vertices |
| All stand-ins, median / p90 | 1,737 / 2,633 | 369 / 2,688 |
| Stand-ins in range from the town (factor 1.0, all within 1,500 m) | 112, 166,552 vertices | 165, 140,196 vertices |
| Stand-in model files | 42.0 MB | 49.5 MB plus 6.4 MB of pictures |
| Textured | none | every ground and forest stand-in |

Seen: from the air the stand-ins now show the roads, the car parks, the bridge decks
and the town's roofs (`perf_woods_air300`, `perf_air_*`); before they were green and
grey colour fields with crowns in visible rows. The crowns stand irregularly, as the
trees do. The lit bridge was not visible at 300 or 600 m before (its tile is not drawn
there and stand-ins had no bridges); after, its deck shows as a line across the river
at 600 m (`perf_litbridge_600m`). The first textured build drew the stand-in ground
black (the picture's colour came from a box filter of width zero); fixed in s5.

## Step 4: draw distance by kind

From the stock rule (street furniture 62 m median, trees 150, copses 299 with
stand-ins at 600, ground 230 to 299, stand-ins 400 to 1,500): ground 299 (538 m at the
dev machine's factor 1.8) and its stand-in 1,500; streetscape 120 (216 m); forest 200
(360 m) and its crowns 1,500. Tuning options `street_distance`, `forest_distance`,
`forest_lod_distance`. Effect on the working sets (factor 1.8, s3 to s4): town 170,110 to
121,238 triangles, the wood 480,265 to 295,733. By step, town / wood at 1.8: before
187,394 / 481,112; s1 174,016 / 480,691; s2 174,016 / 480,691 (the split moves geometry
between models, it removes none); s3 170,110 / 480,265; s4 121,238 / 295,733; s5
107,288 / 293,717; final 116,591 / 295,295 (the final flat-ground rule keeps seam
vertices). Frame rate: no gain measured (town 76.9 / 76.1
against 80.4 / 77.9 in s3; a possible small loss from models streaming in and out at the
shorter distances, inferred, not settled).

## Step 5: the denser forest (4.5 m)

| | 6 m (s5) | 4.5 m (`p27-d45`) |
|---|---|---|
| Trees | 385,172 | 684,964 |
| Forest models / stand-ins | 444 / 435 | 943 / 932 (166 tiles split) |
| Wood working set at 1.8 | 293,717 triangles | 501,707 (as the 6 m forest cost before this job: 481,112) |
| Sweeps (town / we / sn / low) | 82.2 / 123.9 / 115.1 / 114.0 | 80.3 / 122.1 / 113.5 / 113.9 |
| Streaming peak (budget 384) | 292.1 MB | **383.9 MB** (at the budget) |
| Free address space, lowest | 612 MB | 468 MB |
| Pointer nodes at init | 72,000 | 75,499 |
| Map folder | 687 MB | 1.15 GB |

Pictures: `compare-27/density/`. The frame rate holds; the cost is memory: the 4.5 m
forest fills the 384 MB streaming budget in the standard sweeps and leaves 468 MB of
address space. The default stays at 6 m (the owner's choice).

## Costs before and after

Before: `p27-before` (aerial sweeps from `p27-beforeair`). After: `p27-final`, the
engine-path build left installed, with the s5 shot list. One run each with two rounds of
the standard sweeps; the two rounds of one run differ by up to 7 fps in the town (final:
83.1 and 75.8), so differences of a few fps mean nothing.

| | Before | After |
|---|---|---|
| Town sweep (two rounds) | 82.4 / 79.3 fps | 83.1 / 75.8 |
| West to east | 129.8 / 126.9 | 123.6 / 126.7 |
| South to north | 116.8 / 112.7 | 112.5 / 117.1 |
| Low (woods) | 116.0 / 116.3 | 115.5 / 116.4 |
| Forest road sweep | 122.9 | 122.3 |
| Aerial, on foot 150 / 350 m | 124.8 / 134.4 | 124.6 / 135.3 |
| Aerial, helicopter 150 / 350 m (`sky 1`) | 123.7 / 126.9 | 121.9 / 128.4 |
| Town working set, factor 1.0 (triangles / vertices) | 53,369 / 122,473 | 29,144 / 40,329 |
| Town working set, factor 1.8 | 187,394 / 424,687 | 116,591 / 162,126 |
| Wooded tile spot, factor 1.0 | 171,143 / 173,463 | 73,327 / 72,897 |
| Wooded tile spot, factor 1.8 | 481,112 / 504,560 | 295,295 / 295,335 |
| One wooded tile (374): models, vertices | one model 47,425 (47,198 triangles), stand-in 2,585 | ground 988 (1,312 triangles), forest 45,870, ground stand-in 161, crown stand-in 2,880 |
| Largest model | 53,081 vertices | 52,320 (forest); ground 13,900 |
| Stand-in vertices (median / p90) | 1,737 / 2,633 | 369 / 2,688 |
| Stand-ins in range of the town (vertices) | 112 (166,552) | 165 (140,196) |
| Streaming peak (budget 384 MB) | 286.5 MB | 297.7 MB |
| Free address space, lowest | 611 MB | 611 MB |
| Pools at game init: colmodel / building / pointer nodes | 3,787 / 6,723 / 44,722 of 70,000 | 4,543 / 7,914 / 71,919 of 140,000 |
| Render lists, most seen: visible entities / stand-ins | 65 / 292 | 60 / 504 |
| Models: detailed / stand-ins | 583 / 577 | 1,339 / 1,012 |
| Model ids | 1,331, 18,631 to 19,843 | 2,522: 1,151 fixed, 1,191 reused 3,167 to 4,435, the rest as before |
| Build time (alone on the machine) | 7 min 30 s (spike 26) | 8 min 36 s (engine path) |
| Map folder | 754 MB | 714 MB |
| Two builds identical (`outhash compare`) | | SAME |

Collision after the split (seen and measured in `p27-s5` and `p27-final`): a line test
at a stand tree hits the forest model's trunk box at 3.7 m ("model=3981 ... collides=1",
a reused id); the stair walks of `biztest` climb three long stairs on street models
(heights rising to the door); doors of Ammu-Nation, the gym, Burger Shot and Cluckin'
Bell are entered and left; a vertical line profile across a town kerb of the final build
(`p27-final-kerb`) finds the road at 39.06, the kerb stone at 39.30 and the sidewalk at
39.17 m. Junction mouths, banks, bridges and level crossings were not re-tested: the ground model
keeps the terrain, road, bridge and building collision faces as before (the
streetscape's faces moved to the street models). Traffic, pedestrians, pickups and
signs were not tested one by one in this job. No fault in any run.

## Cochem, Germany (the second test place)

Built with the code of s5 from the temporary library (`local/tmp-e2e/library`, the
app's options: ring 25 km, sparse forest at 9 m, the Pennsylvania preset) and run once
in the temporary game copy (`local/tmp-e2e/work-copy`, the new plugin copied in),
`core,perf,facades,water,roads` shots, label `p27-cochem`.

**Builds (measured).** 679 s, 407 MB. Largest models: ground 20,794 vertices (the two
old-town tiles that were 81,958 and 66,951 as single models), street 29,927, forest
23,280; no model needed the split rule. 2,536 model ids (1,385 reused). Pointer nodes at
game init 76,181 of the raised 140,000; stand-ins in view at most 708.

**Runs (seen, measured).** Reached the game, every shot taken, no fault. Afterwards
Lock Haven was switched back on in the temporary game copy
(`SAEARTH_WORK_COPY=local/tmp-e2e/work-copy python tools/dev.py engine activate
lock-haven-pa` with the temporary library). Sweeps: town
82.1 / 94.3, west to east 114.5, south to north 115.4, low 113.8 fps; streaming peak
209 MB.

**Broken, not merely foreign** (findings from `findings.json`, 1,557 in all, against
189 for Lock Haven; pictures in `local/shots/p27-cochem/`):

- **Roads eat buildings.** 873 buildings stand on a carriageway (848 medium): 937 roads
  were widened to the game's lanes (8.2 m at least), and the old town's lanes are 4 to
  6 m between house fronts (measured from the findings, not looked at building by
  building in game). Seen (`main_street`): the riverside road is drawn as a wide
  two-lane US road with yellow centre lines and kerbed sidewalks.
- **Grading moves too much ground.** Up to +115 / -82.5 m for roads and up to -236 m
  for the railway beds (inferred: the line runs in tunnel and along the steep valley side,
  and tunnels are not modelled, so the bed is cut into the hill); the bed fits the
  final ground only within -0.06 .. +17.41 m; 43 buildings stand on a rail bed.
- **Rough roads and steps.** 241 rough-road findings (cross-fall, twist on the steep
  vineyard roads), 181 junction steps, 35 road-end steps, 62 grade breaks, 16 retaining
  walls: the steep hillside streets are where a player in a car would get stuck.
- **Water edges.** Seen in `in_river`: the Mosel's banks are natural slopes, steep on
  the outside of the bends, with no quay, steps or promenade at the built waterfront;
  getting out of the river needs a gentle stretch of bank. Four water bodies have no
  bridge where a road meets them (`water_without_bridge`).
- **Stock message at start** ("Respect lost, six man gang") on the first frames, as in
  Kiruna.
- **Steepness**: the steepest ground is at the map edge (-1225, -3000); the vineyard
  slopes are walkable with difficulty, not checked in game in detail.

**What a Central European preset would need** (inferred from the pictures; nothing
done): plastered and half-timbered facades with slate roofs, steep gable roofs facing the
street, buildings joined wall to wall along the street line, narrower lanes with no
centre line and no forced widening (a lane width rule from the preset, and the
lane-spacing fix in the plugin that the widening stands in for), cobbled squares and
lanes, no clapboard, no US yellow markings, mixed beech and oak forest with vineyards
as their own land cover (rows of vines on the slopes, not forest), European street
furniture.

**What a built-waterfront rule would need** (inferred): where buildings or a road run
within a few metres of mapped water, a quay wall (vertical, stone) instead of a graded
bank, a promenade walk along its top, steps or a ramp down to the water at intervals
so a swimmer can climb out (the owner's water rule: exits along built edges), mooring
places, and the water-trap check after the build.

## Hand-over and distance pictures in words

- **Forest road** (`perf_forestroad_low`, `_high`, pairs in `compare-27/handover/`):
  at road level nothing changed (the near trees are the same models). From 40 m up the
  stand-in crowns beyond the trees now stand at the trees' own places, irregular,
  instead of the old crowns in visible rows on an 18 m grid. Measured mean colour of a
  band of near trees and a band of far crowns in the same picture: before (166, 165,
  116) against (117, 129, 76); after (177, 170, 122) against (129, 139, 86): the far
  crowns are still about 40 levels darker than the near canopy as it reads through the
  haze, as before. With the 4.5 m forest the two match ((139, 136, 83) against (143, 149,
  96)): the denser near canopy is darker. The hand-over band still reads as a change of
  texture (cards to blobs) at about 360 m.
- **Wooded hills from the air** (`perf_woods_air*`, `perf_air_*`): before, flat green and
  grey colour fields with crowns in rows; after, the roads, car parks, bridge decks and
  roofs are drawn in the stand-ins, the crowns stand irregularly, the textured ground
  shows where the woods end. In a helicopter (`sky 1`) the map is entirely stand-ins and
  reads as the map, not as colour.
- **Bridge from 300, 600, 1500 m** (`perf_litbridge_*`): before, the longest lit bridge
  was not drawn at 300 m or 600 m; after, its deck is in the stand-in and shows as a thin
  line across the river at 600 m. Parapets, piers and lamps are not in the stand-in.
- **Largest buildings from 300, 600, 1500 m** (`perf_bld1_*`, `perf_bld2_*`): the
  building masses were in the stand-ins before and still are, now beside a textured
  ground; at 1500 m they read as boxes in the right colours.
- **Woods from town and motorway**: unchanged in shape; the crowns are smaller and
  irregular.

## Still wrong, not done

- **The town's frame rate did not improve.** Triangles in the town working set fell by
  38 % (factor 1.8, 45 % at 1.0) and vertices by 62 %, and the town sweep stayed at 76 to 82 fps. The
  cost is draw calls: about 700 materials in the town working set, most of them facade
  and roof textures (the vertex-colour buildings had 267 and ran 6 fps faster). The fix
  is fewer materials per model: facade atlases per building style or per tile. Not
  started.
- Steps and long stairs (209k triangles map-wide) are left as they were; a tread and a
  riser per step.
- The flat-ground rule removes only 5 % of the ground triangles once it keeps every
  vertex shared with another piece (no T-junctions); most verge and car-park cuts sit on
  such seams. Its own time was 213 s in the first version (s5, three builds at once);
  the vectorised version's share of the final build was not timed (the engine log
  leaves out times).
- The far crowns are still darker than the near canopy by about 40 levels (measured in
  one view); the hand-over still shows as a change from cards to blobs at 360 m.
- Stand-ins carry bridge decks but no parapets or piers; building masses are vertex
  coloured boxes, not textured.
- The stand-in files grew (49.5 MB plus 6.4 MB of pictures against 42 MB): the crown
  stand-ins hold one crown per seven trees.
- Step 4's shorter distances showed no gain and possibly a small loss in the town sweep
  (76.9 / 76.1 against about 80); not settled with one run.
- The map now needs the plugin's raised pointer-node pool (72,000 nodes at init against
  the stock 70,000). Without the plugin, or on an exe whose bytes differ, a split map
  may crash at load. The build log says so; the app does not yet warn.
- Model ids: 1,191 of the 11,265 free stock ids are used; the rule excludes 0 to 614 and
  everything a loaded IDE defines, but ids the exe or the stock scripts might use by
  number in the dropped ranges are not checked beyond what was seen (no fault in any
  run).
- Cochem: roads too wide for the old town (873 buildings on a carriageway), rail beds
  cut deep into the hill where the line runs in tunnel, rough steep roads, natural river
  banks along the built waterfront (see the Cochem section).

## Questions for the owner

1. **Forest density.** The 4.5 m forest costs no frame rate here but fills the 384 MB
   streaming budget in the standard sweeps and leaves 468 MB of address space (612 MB
   at 6 m); the map folder grows from 0.69 to 1.15 GB. Its near canopy also matches the
   far crowns' colour better. Keep 6 m as the default, make 4.5 m the "dense" choice
   (it is already: the app's "dense" setting), or move the default, perhaps with a
   larger streaming budget (512 MB filled left 333 MB in spike 26)?
2. **The town frame rate is draw calls, not triangles.** Is a facade atlas (fewer
   textures per building, some loss of texture variety and resolution) worth doing
   next, ahead of the night and ground work of the order of work?
3. **The plugin is now required to load a split map** (pointer nodes). Should the app
   refuse to install a map when the runtime plugin is missing or reports "nothing
   raised", or should the build fall back to fewer models when it detects no plugin?
4. **Draw distances by kind**: streetscape 120 and forest 200 (216 and 360 m at the
   factor 1.8) save geometry but showed no frame-rate gain. Keep them, or go back to
   299 for the street models so kerbs and steps never pop in?
5. **Crowns**: one crown per seven trees keeps the stand-ins light; one per four looks
   denser from the air and costs about 1,000 more vertices per wooded tile. Which?
