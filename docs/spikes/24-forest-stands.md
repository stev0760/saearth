# Spike 24: forest stands

Date: 2026-11-26 (unattended, muted harness). Lock Haven test map, stock 1.0 US exe,
runtime plugin unchanged.

Result: mapped woods are now filled with real 3D trees: a trunk and leaf cards built
by rule from the stock bark and leaf textures of the user's install, merged into the
terrain tile models, with a box round every trunk in the tile's collision. A car
launched at a trunk stops at it and a walking player is held by it, then slides round
it. The trees cost no object, pool slot or model id; the whole map's object budget of
7,000 now goes to street trees, park planting, street furniture and stock trees along
forest roads. Four densities were built on a wooded hillside and filmed for the owner
(`local/shots/compare-24/density/`); the build left installed uses a mean spacing of
6 m. Frame rate in the forest stayed within the run-to-run noise at every density
tested (about 120 to 125 fps against 127 to 131 before, pictures included).

Evidence words as in the other write-ups: **seen** (a picture or the plugin log of a
run named here), **measured** (offline on the build, the same triangles that ship),
**inferred** (read, not watched).

## The owner's words

"The mountains need to have DENSE foliage, and we need to figure out how to deal with
this biome. In other rural locations we might have more farmland, but Lock Haven is
more logging and trees. Again, procedurally." And: "I was thinking it would be
possible to populate these forests with actual trees... It doesn't need to be as dense
as reality, but we are in the mountains of central PA for this location. The state
literally named after woods."

## What the stock trees are (measured, the owner's install)

Read at build time from `models/gta3.img` (names only in the repo):

| Model | Vertices | Triangles | Leaf cards | Card lift (median) | Collision |
|---|---|---|---|---|---|
| `Elmtreegrn_hi` | 453 | 222 | 59 | 49 degrees | one box 0.8 x 0.8 x 6.4 m |
| `Elmwee_hi` | 393 | 180 | 45 | 39 | one box 0.5 x 0.5 x 5.4 m |
| `Pinebg_hi` | 307 | 154 | 50 | 15 | one box 0.4 x 0.4 x 8.8 m |
| `sprucetree_hi` | 772 | 386 | 179 | -22 (drooping) | one box 0.8 x 0.8 x 32.8 m |
| `Cedar1_hi` | 350 | 170 | 60 | 41 | one box 0.45 x 0.47 x 12.7 m |
| `sm_bevhiltree` | 123 | 64 | 18 | | one box 0.5 x 0.5 x 5.5 m |

- Every stock tree is a trunk with a bark texture plus flat leaf cards: quads whose
  texture is a branch sprite with its stem on the left edge (u = 0 at the trunk, u = 1
  at the tip), set about halfway between upright and flat (median |normal z| 0.54).
  `sm_bevhiltree` instead uses a whole leaf mass (`newtreeleaves128`) on its cards.
- Prelit grey vertex colours (leaves 75 to 150 mean, bark about 105), no normals,
  material ambient and diffuse 1.0, no night colours.
- Collision is one axis-aligned box round the trunk, surface `WOOD_SOLID` (43).
- IDE flags 2097156 on the forest trees: backface culling off plus "draw last";
  `sm_bevhiltree` adds the tree (sway in wind) bit, `sprucetree_hi` the "does not
  collide with flyer" bit.
- Leaf textures are 63 to 93 % transparent (alpha under 140); the leaf masses of the
  Beverly Hills tree 36 to 54 %.

Instancing stock geometry was ruled out by size: 300 to 450 vertices a tree against a
tile model's 65,535, so a fully wooded 250 m tile could hold about 150 stock trees
(a 20 m spacing). So the trees are built by rule in the same way with fewer, larger
cards (`saearth.generate.treekit`): a three-sided tapering trunk (6 vertices) and, by
default, 6 leaf cards of 4 vertices each drawn from both sides (reversed triangles on
the same vertices, so the tile's backface culling stays on): 30 vertices and 18
triangles a tree. Two card forms: `branch` (the stock branch sprites running out from
the trunk in a spiral up the crown, lifted as the stock kind lifts them) and `clump`
(the stock leaf mass standing round the crown facing out). The last card is a cap
over the crown top, which hides the trunk's tip from above. Several shapes per kind
(`variants`, seeded), and per tree a seeded scale, heading, lean of up to 4 degrees
and tone. Materials carry the stock trees' lighting (ambient and diffuse 1.0) inside
the tile, whose own materials stay at 0 (`Material.ambient`/`diffuse`, new).

## Transparent leaves inside a merged model (read in gta-reversed, seen in game)

- The main pass (`CRenderer::RenderEverythingBarRoads`) sets the alpha test reference
  to 140 outside interiors, with Z-writes on. Entities flagged "draw last" go to the
  sorted alpha list instead and are drawn with a reference of 100
  (`CVisibilityPlugins::RenderEntity`). An entity fading in (first frames after it
  streams in) is drawn with a reference of 0 and blending.
- Neither path sorts triangles inside a model. Correct leaves therefore come from the
  alpha test plus Z-writes: texels under 140 are dropped whatever the order, so only
  edge texels between 140 and 255 can blend against whatever was drawn first. Tiles are
  not "draw last", so stand leaves are cut at 140 where stock trees are cut at 100;
  stand leaves are a little thinner at the edges than stock ones (inferred).
- Seen: no sorting holes or halos in any picture at noon or dusk; the leaf cards show
  pale blue-grey fringes against the sky in places, as stock trees do with the same
  textures.

## Where stands live: inside the tile models (measured, read)

- Model ids: the game holds 20,000 model infos (`CModelInfo::NUM_MODEL_INFOS`); the map
  uses ids 18,631 to 19,825 (tiles, stand-ins, stock stand-ins, Pay 'n' Spray). About
  170 ids are left, far fewer than the 400 to 1,000 patch models separate stands would
  need. Ids freed by the dropped stock exterior IDEs exist but would have to be proven
  unused first; not tried.
- Inside the tile, the trees appear and hand over with the tile. The tile's stand-in
  (with its crowns) draws exactly when the tile does not, so there is no band where
  both or neither draw. A separate patch would need the tile's draw distance, a LOD link
  to the tile's stand-in (multi-child LOD groups switch all or nothing; read in
  `CRenderer::ProcessLodRenderLists`), and a model id.
- The cap: tile models with stands are kept under 64,000 vertices; the trees of a tile
  over the cap are thinned by a seeded rank (reported).

## The stand rule (`saearth.generate.stands`, `forest` lines of the preset)

All numbers are lines of the regional preset (`data/presets/ne-us-small-town.txt`,
parsed by `saearth.generate.forest_style`); another biome is another table:

    forest kind oak    type=broadleaf form=clump  leaf=tree_leaf_oak bark=tree_bark_oak height=15-23 crown=0.65 spread=0.30 lift=40 trunk=0.34
    ... elm, ash, hazel (branch cards), pine, spruce (conifers, branch cards)
    forest mix broadleaved oak=3 elm=2 ash=1.5 hazel=1
    forest mix needleleaved pine=2 spruce=1.5
    forest mix mixed oak=3 elm=2 ash=1.5 hazel=1 pine=1 spruce=1
    forest default mixed
    forest stand spacing=6 jitter=0.9 edge=18 edge_keep=0.45 ragged=10
    forest stand steep=33 steep_keep=0.5 rock_keep=0.25 scale=0.8-1.15 lean=4 variants=4 cards=6
    forest area wood density=1.0
    forest area scrub density=0.3 scale=0.6
    forest clear road=2.5 path=1.5 building=3 water=2 prop=3
    forest collide half=0.3 height=6 reach=all

1. Candidates: a global jittered grid at the stand spacing, anchored at the map's
   south-west corner (tiles and woods meet without seams); each point moved by up to
   0.45 of a cell by a hash of its cell, so no grid shows. Points inside a mapped area
   of a listed kind (woods; scrub at 30 % density and 60 % size), first area by ID.
2. Keep: a hash of the cell under density x edge x slope x rock. The edge factor rises
   from 0.45 at the outline to 1 at 18 m in, and the outline itself is moved in and out
   by up to 10 m of smooth noise (30 m lattice), so the edge is ragged, not the mapped
   line. Steeper than 33 degrees: half; rock ground: a quarter.
3. Clear: not within 2.5 m of a carriageway edge (airfield, rail beds and spray-garage
   keep-outs included, as the props have them), 1.5 m of a walk, 3 m of a building, 2 m
   of water, the footprint of a flood bank, a cell the ground classes mark as road,
   paving, river bed, rail or stairs, nor within 3 m of a placed stock tree or piece of
   furniture (`props.keep_out_test`, new: the props' own spatial indexes).
4. Kind by weight from the wood's `leaf_type` mix (Lock Haven's woods are silent but one,
   so the `mixed` default applies), then a variant, scale, heading, lean and tone from
   hashes of the cell. Seat: the lowest of five ground samples round the trunk, on the
   tile's own triangle split; the trunk is sunk 0.3 m.
5. Tiles: a tree belongs to the tile of its trunk; its geometry joins that tile's model,
   its box that tile's collision. A tile over 64,000 vertices drops trees by a seeded
   rank (none at 6 m).

Deterministic: every choice is a hash of a key and the integer cell; the output is
sorted by tile, row and column; shuffling the input areas gives the same trees (test).
Tests on synthetic input in `engine/tests/test_forest_stands.py` (the table, the
template, fill and ragged edge, determinism, clearances, leaf types, steep ground,
scrub, tile limits and boxes, collision reach, crowns, spacing) and
`test_props_budget.py` (the road band, no floor, the keep-out test). The NumPy DFF
encoder is tested byte for byte against rwfury's writer (`test_writers_dff.py`), the
trunk boxes by a COL round trip (`test_writers_col.py`).

## Density test (seen, measured)

Runs `f24-f24d12`, `f24-f24d8`, `f24-f24d6`, `f24-f24d4_5`: the installed build
(spike 23) with stands built into the 25 tiles round the test hillside (the track
`osm:way/11870333`, 470 m through solid woods, 1 km north-east of downtown) by
`local/spikes/forest24/inject.py`, everything else unchanged; same cameras, 6 cards a
tree. Pictures: `local/shots/compare-24/density/<view>_<spacing>m.png`, the build
before as `<view>_none.png` (views: `inwood_foot`, `inwood_up`, `forest_road`,
`hills_near` from 220 m across the hollow, `canopy_low` 45 m over the crowns,
`hills_air`, `dusk_inwood_foot`, `dusk_forest_road`, `crash_car`, `walk_trunk` and
others).

| Mean spacing | Trees in the block | Whole map (planned) | Largest tile, vertices | Block tile models | fps in wood / forest road / over canopy | Streaming memory after the forest passes | Looks like |
|---|---|---|---|---|---|---|---|
| none (before) | 0 (1,051 stock trees on the map) | | 4,094 | 2.9 MB | 130.7 / 127.4 / - | 69.6 MB | bare forest floor near the camera, crowns beyond 300 m |
| 12 m | 5,666 | 98,874 | 14,940 | 10.4 MB | 120.7 / 120.2 / 121.7 | 74.5 MB | open woodland: single trees, sky between the crowns, a park on a hillside |
| 8 m | 12,763 | 222,534 | 30,150 | 19.8 MB | 123.4 / 122.4 / 123.0 | 80.3 MB | woods: crowns touch in places, you see 60 to 80 m in |
| 6 m | 22,663 | 395,216 | 52,440 | 32.9 MB | 120.5 / 119.5 / 120.9 | 89.6 MB | forest: a closed canopy from above and across the hollow, trunks close the view at about 50 m |
| 4.5 m | 31,865 (8,511 over the cap) | 702,743 | 60,000 (cap) | 45.0 MB | 123.2 / 118.8 / 120.5 | 96.2 MB | as 6 m inside full tiles (the vertex cap thins them), denser at edges and in part-wooded tiles |

- What these runs cover: only the 25 tiles of the block had trees, so the memory
  column is for the forest passes over the block, and the standard sweeps were not run
  per density (they would cross mostly treeless tiles). Map-wide numbers exist for 6 m
  only (the full build, below): there the fast sweeps filled the streaming memory to
  255.5 of 256 MB. Lighter trees or a lower density would leave more room.
- Beyond about 300 m every density looks the same: what shows there is the tile's
  long-range stand-in with its crowns. The views from town and the motorway across the
  valley (`hills_town`, `hills_motorway` at 1 to 2 km) do not change with the pick;
  `hills_near` (220 m) and the in-wood views do.
- Frame rate: every density measured 119 to 124 fps in the wood and along the forest
  road, against 127 to 131 before; the differences between densities are within the
  spread of repeated runs (two runs at 6 m: 124.1 and 120.5 in the wood). Measured over
  wall-clock time with pictures included, as in the other spikes.
- 4.5 m does not fit: at 30 vertices a tree a fully wooded tile holds about 2,100 trees
  (a 5.5 m spacing) before the 65,535-vertex limit; fewer cards (3: 18 vertices) would
  fit it at a thinner crown. Not tried.
- Map size grows by about 1.3 kB a tree (30 vertices, 18 triangles): about 130 MB at
  12 m, 290 MB at 8 m, 490 MB at 6 m (the full build: 185 to 678 MB).
- The look at 6 m is what was installed (below): the densest that fits the tiles with
  6 cards and reads as forest from inside, from the road and from across the hollow.
  The owner picks (questions).

What changed between the first and the second 6 m run (`f24-d6`, `f24-d6b`, then the
four above): the stock birch-like barks (`bzelka1`, `bfraxa1`, `bcorya0`) drew the
stands as white poles from above, so every broadleaf trunk takes the dark
`bark04S64` and pines `sm_redwood_bark`; the branch sprites alone left the crowns
see-through from above, so oaks take the stock leaf mass (`form=clump`) and every tree
a cap card; leaves are tinted (0.84, 0.96, 0.80) because the stock textures under the
game's ambient light read yellow in a closed canopy.

## Collision (seen, measured)

- Form: one axis-aligned box per trunk in the tile's own collision model (COL3 boxes,
  `writers.col.build_col_model(boxes=...)`, new), surface `WOOD_SOLID`, as the stock
  trees collide; half width the trunk's foot radius x 0.9 (at least 0.3 m), from 0.5 m
  under the seat to the trunk's top or 6 m. 28 bytes a box: 385,195 boxes add 10.8 MB
  to `terrain.col` (measured on the build). The collision file is loaded once at start
  (a gta.dat `COLFILE`), so it is not in the streaming memory.
- Cost per frame (read, `CCollision::ProcessColModels`): each moving entity near a tile
  tests its bounding sphere against every box of the tile, then up to 64 boxes in
  detail. A tile holds at most about 1,700 boxes at 6 m; at trunks 6 m apart a car's
  sphere touches 1 to 4. No measurable frame-rate cost was seen in the forest passes,
  which carry the player through the woods (inferred: only the player moved there;
  traffic on forest roads was not measured).
- So all trunks collide (`forest collide reach=all`); the preset can limit collision
  to trunks within a distance of a road or walk (`reach=<m>`, tested offline), which
  was not needed.
- Seen in game (`f24-d6`, `f24-d6b`, `f24-f24d6`, the after run below): a Landstalker
  launched at 14 m/s from the forest track at a trunk 9.2 m away stopped with its
  centre 2.6 m short of the trunk's centre (half its length plus the box) and stayed
  there (`push crash_car`, positions every 0.5 s; picture `crash_car`). The player
  walking at a trunk was held 0.6 m from its centre for 1.5 s, then slid round it
  (`walk walk_trunk`). In the 12, 8 and 4.5 m runs the car, launched uphill at a trunk
  13 to 15 m away, rolled to a stop 5 to 6 m short of it on the slope: no contact, so
  those runs are no evidence either way.

## Distance: crowns from the stands

- The stand trees are part of the tile model, so they draw exactly as far as the tile
  (299 m from the tile's centre) and the tile's long-range stand-in, which carries the
  crowns, draws exactly when the tile does not. No band with both, none with neither,
  no doubled trees (read: `CRenderer::SetupEntityVisibility` measures an entity with a
  LOD from the LOD's position; inferred for our tiles from that and seen: no doubled
  canopy in the after pictures).
- The crowns are now made from the stands (`stands.stand_crowns`): one crown per
  occupied 18 m cell, at the mean position of its trees, as tall as their mean
  height, as wide as the cell's cover; plus one per placed stock tree, as before. So
  the crowns cover the same woods with the same gaps (roads, clearings, buildings,
  rock), and there is no crown where no tree stands. Build: 55,012 crowns, 49,892 over
  stands (before: 46,328, 42,063 over woods on their own grid and mask).
- Crown colour over stands: the old crowns drew at about (49, 83, 45) beside a stand
  canopy of about (110, 118, 65) in `hills_near` (run `f24-f24d8`), a dark band where
  the hand-over happens; the crowns over stands now take (118, 128, 70) before the map
  brightness (`tools/spikes/forest.py` `CROWN_COLOUR`). The crown shapes are unchanged
  (the later stand-in pass reworks them).
- A tile still streams in as a whole; while a tile model is loading its stand-in draws
  with crowns, as before.

## Prop budget

With stands, the props stage plants stock forest trees only within 30 m of a road or
walk inside a wood (`PropRules.forest_reach_m`), takes for them only what the other
rules leave (no floor of 40 % of the budget), and the stands keep 3 m from every placed
prop. Full build (measured):

| | before (spike 23 build) | after |
|---|---|---|
| Stock forest trees (objects) | 1,051 (2,439 more dropped for the budget) | 353 (along forest roads) |
| Street trees | 2,825 (96 not placed for clearance) | 3,327 (every candidate; 96 for clearance) |
| Park planting | 552 | 552 (every candidate) |
| Mapped trees and rows | 1,006 (mapped rule, all kinds) | 1,006 |
| Lamps | 1,434 of 1,617 | 1,434 of 1,617 (the 1,500 limit on `object.dat` models, the Dummys pool, not the total) |
| Total objects | 7,000 (cap) | 6,804 of 7,000 |
| Trees in stands | 0 | 385,195 in 444 tiles |

So every street tree and park tree the rules make is placed; 196 objects of the budget
are free for the lived-in kit.

## Costs

| | Before (`f24-before`, spike 23 build) | After (`f24-after`, stands at 6 m) |
|---|---|---|
| Town sweep | 81.9 fps | 79.4 fps |
| West to east | 130.6 | 126.4 |
| South to north | 115.3 | 115.6 |
| Low | 122.8 | 117.5 |
| Standing in the wood (camera crawling 4 m in 15 s) | 130.7 | 124.9 |
| Along the forest track (ground-following, 1.5 m up) | 127.4 | 120.0 |
| Streaming memory, peak over the run | 112.8 MB | 255.5 MB (the plugin's limit is 256; see below) |
| Largest tile model (vertices, faces) | 37,830, 16,245 (tile 277) | 53,081, 53,280 (tile 482) |
| `terrain.col` | 18.9 MB | 29 MB (385,195 trunk boxes) |
| Map folder | 185 MB | 678 MB (tile models 648 MB) |
| Build time (full build) | 730 s (spike 23) | 360 to 399 s (three builds) |
| Objects (props) | 7,000 | 6,804 |

- Frame rate: one run each; the town sweep is within the 77.8 to 81.9 spread of spike
  23's runs; the woods sweeps and the forest passes are 4 to 6 % slower.
- Build time fell because tile models are now encoded with NumPy
  (`writers.dff.encode_dff`, the same bytes as rwfury's writer, tested); planning the
  stands takes 33 s, the rest of their cost is in the tile loop.
- Streaming memory: the game keeps every model it has streamed until it needs room,
  and the run's fast sweeps load 194 of the 576 tiles. With stands the tiles are 3 to
  4 times larger, so the sweeps filled the 256 MB the plugin sets, at the very end of
  the run; the stand-ins stayed loaded throughout (575 loaded, 26 fading, as before).
  What happens past the limit was checked in a second run, `f24-stress`: the four
  sweeps, then the same four again and the two forest passes, on the installed build.
  In the second round the memory sat at 246 MB with 189 tiles loaded (the streamer
  frees tiles as it needs room), all 575 stand-ins stayed loaded (40 counted as fading
  throughout, 26 in the first round; the large fading counts at the start of every
  run's first sweep are the same before and after), and the frame rates matched the
  first round (town 81.7, west to east 128.2, south to north 116.3, low 118.2; in the
  wood 131.7, forest track 123.4). No fault was logged. So filling the memory did not
  bring back the see-through hand-over of spike 16 in these runs; a long play session
  was not tried.

## Collision tests on the full build (seen)

Run `f24-after`, trunks read back from the built `terrain.col`
(`local/spikes/forest24/after_shots.py`):

- Car a: a Landstalker launched at 22 m/s from the forest track at a trunk 8.7 m
  away (584.2, 873.5); after 0.5 s it stood at (585.0, 876.4), 3.0 m from the trunk's
  centre (half its length plus the box), and stayed there to the end of the 5 s log.
- Car b: the other side of the track, downhill, trunk 9.4 m away (506.3, 875.2):
  stopped after 0.5 s at (505.3, 872.6), 2.8 m from the trunk's centre.
- Walking at each trunk, the player was held 0.6 to 0.7 m from its centre for about
  2 s, then slid round it (`walk walk_trunk_a`, `walk_trunk_b`).
- The plugin's "what is ahead" line test from both start points hit the trunk's box
  first (`first steep hit at 8.48 m ... normal=(0.00, 1.00, 0.00) ... model=19005`,
  the tile model), so the game's own line test sees the trunks too.

## Ground under the forest

Unchanged: since spike 16 the wood look is the stock `forestfloor256` (tinted) and the
collision surface `P_FORESTSTUMPS`, so the floor of the stands already reads as forest
floor, not lawn (seen in every in-wood picture).

## What was run in game

Every run was unattended and muted through `tools/spikes/run_unattended.py`; `tasklist`
showed no `gta_sa.exe` before each, and the next run waited for the last one's
pictures.

- `f24-before`: the installed spike 23 build (identical files to `local/spikes/
  realterrain` then), the compare cameras of `local/spikes/forest24/shots.py` (chosen
  from the data: the vehicle road with the longest run through solid woods within
  2.2 km of the centre, downtown, the nearest motorway point, a wood edge against open
  ground and one against houses), dusk views, the two forest passes and the four
  standard sweeps.
- `f24-d6`, `f24-d6b`: first and second look at 6 m (stand block injected by
  `local/spikes/forest24/inject.py` into a copy of the installed build).
- `f24-f24d12`, `f24-f24d8`, `f24-f24d6`, `f24-f24d4_5`: the density runs
  (`local/spikes/forest24/densities.sh`), cameras of `density_shots.py`.
- `f24-after`: the full build with stands (`realterrain.py` with the full flag set of
  the brief, defaults otherwise: stands at 6 m); the before cameras, two trunk
  collision tests on trunks read back from the built `terrain.col` (`after_shots.py`)
  and the four standard sweeps. `f24-stress` on the same build: the sweeps twice.
- The build left installed (`local/spikes/forest24/final.build.txt`) is the same as
  `f24-after` except that tiles without trees keep their own vertices as the cover of
  their collision bounds (the after build used the drawn box's corners for every tile,
  which widened the bounding sphere of treeless tiles a little). Run `f24-final` on it:
  loads, the forest views as in `f24-after`, 122.3 fps standing in the wood.
- Byte check of the NumPy DFF writer on the real map (measured): every tile model
  without trees outside the test block (130) and every other model of the map
  (stand-ins aside, whose crowns changed) is byte for byte the same file as in the
  rwfury-written build before.

Pictures in pairs from the same cameras: `local/shots/compare-24/<view>_before.png` and
`<view>_after.png`.

## Not broken (measured, inferred)

- Roads, junctions, walks, stairs, banks, bridges, crossings, shops: the stands only add
  geometry and boxes to the tile models, kept 2.5 m from carriageways (and the airfield,
  rail beds and garage keep-outs), 1.5 m from walks, 3 m from buildings, 2 m from water
  and off flood banks and cells the ground classes mark as road, paving, rail, river bed
  or stairs; everything else in the tiles is the same triangles as before (inferred;
  the junction, ride and shop tests of spike 23 were not re-run).
- Traffic and pedestrians: seen driving and walking in the town and motorway pictures
  of `f24-after`; path files unchanged.
- The owner's F8 reports: unchanged at the end (`saearth-reports.txt` and the folder's
  79 files, checksums as before the runs). The density and after runs used the plugin's
  `ahead` command, which files a report like F9 does: 16 reports (80 to 95) were
  appended during the runs and removed again; copies are in
  `local/spikes/forest24/stray-reports/`. Later runs left `ahead` out.

## Still wrong, not done

- Map size: 678 MB at 6 m (185 MB before), almost all tile models. A smaller vertex
  (no prelit colours on the cards, shared trunk tops) or fewer cards would shrink it;
  not tried.
- Streaming memory reaches the 256 MB the plugin sets after a few fast sweeps; the
  stock streamer copes (above), but there is little room left for later layers.
- Beyond 300 m the woods are still the stylised crown blobs of spike 16, now coloured
  like the stands; from the air the hand-over from real trees to blobs is plain
  (`hills_air_after`). The later stand-in pass should replace the blobs.
- Leaf cards show pale blue fringes against the sky in places (the stock textures'
  edge texels at the main pass's alpha reference).
- Conifers are thin: six branch cards on a tall trunk read as a pole with a few
  branches; spruces and pines would want more cards than the budget gives at 6 m.
- The same six cards on every tree of a kind and variant: at 4 variants a kind the
  repetition is not obvious in the pictures, but a closer look may find it.
- Scrub areas get small, sparse trees (30 % density, 60 % size); there are 6 scrub
  areas on this map, none looked at. Tree rows stay stock objects.
- Power lines: no power line data is fetched, so stands do not keep clear of them.
- The `edge_field` camera landed under the river (the open side of that edge is water);
  the wood edge against open ground is seen in `hills_motorway` instead.
- Collision cost with traffic driving forest roads was not measured.
- The seam between stand trees and the stock trees placed as objects was not checked
  in a picture: none of the after views has a stock tree beside stand trees in frame
  (the 353 stock forest trees stand along other roads). Inferred from the files: the
  stock elm-type trees keep their pale `bzelka1` bark and are cut at the alpha
  reference 100 ("draw last"), the stands have the dark bark and are cut at 140, so a
  stock tree among stand trees will likely read paler and a little fuller.
- No hand-edit hook yet: rule 7 wants edits keyed by stable feature ID; a per-wood
  override (no stands, density, `leaf_type`, kind mix) keyed by the wood's map ID, as
  the banks of spike 23 have, is not built. Stand trees themselves have no IDs (they
  are a seeded fill), which is intended: edits act on the wood.
- Night: dusk pictures only (`dusk_*`); full night was not filmed.

## Questions for the owner

- Density: 12, 8, 6 or 4.5 m (pictures in `local/shots/compare-24/density/`)? 6 m is
  installed. 4.5 m does not fit the tile models with six cards a tree; it would need
  fewer cards (thinner crowns). Each step also costs map size (about 130, 290, 490 MB of
  trees).
- The mix for central Pennsylvania (`forest mix mixed`: oak 3, elm 2, ash 1.5, hazel
  1, pine 1, spruce 1): more conifers (hemlock hollows) or fewer?
- Stock trees along forest roads (353 objects, the props' own forest rule within 30 m
  of a road): keep them as a seam-free fringe, or let the stands do the edges too and
  give those objects to the lived-in kit?
- Raise the plugin's streaming memory above 256 MB, or keep it and make trees lighter?
