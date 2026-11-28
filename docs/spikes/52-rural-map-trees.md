# Spike 52: Rural Test's missing trees and floating water

Date: 2026-11-27, night. **Offline only.** No game was launched, nothing was built, and
nothing in `local/work-copy` or `local/library` was changed (both read only; the cache
manifests' times were checked before and after). Scripts and outputs are in
`local/spikes/t52/`.

Words used:
- **measured**: counted from the map data, the build's files or the build log;
- **inferred**: my reading of those numbers, not checked in game.

Sources:
- the owner's F8 reports 113-117 and 135-139 (Rural Test), 118-121 (Bellefonte; 120-121
  are in Boggs Township on the Bellefonte map), read-only copies of the pictures in
  `local/spikes/t52/pics/`;
- the library entries `rural-test` (built 16:44) and `bellefonte-pa`
  (built 17:37): build logs, `build/out`, and the cached map data they list in
  `build/manifest.json`;
- the cached Copernicus GLO-30 elevation, which is a surface model: it records the
  tops of trees and roofs, not the ground under them.

## Answer in short

**It is missing data, not our rule.** The map data marks 1.2 % of the Rural Test core
as wood (0.43 km2 in 9 areas, all in the southern third). Bellefonte's marks 44 %
(15.8 km2 in 198 areas). The build planted what was mapped at the same rate on both
maps (84 % and 87 % of the candidates). The cached elevation sees roughly 3 to 9 km2 of
tall cover in the open land of Rural Test that the map data does not have. So the
map data holds about 5 to 14 % of the real tree cover here, and the rest is missing.
None of the tree reports (135-139) has a mapped wood within 1.4 km.

**The floating water is our rule.** The river level rule averages a dip and a bump in
the elevation profile into one level. That level stands 4 to 6 m above the ground for
hundreds of metres. Bellefonte's floating water by Spring Creek, near the map's north
edge, is the same family of fault.

## 1. Trees

### What the map data has in the 6 x 6 km core (measured, `osmcover.py`)

| | Rural Test | Bellefonte |
|---|---|---|
| wood (`natural=wood`, `landuse=forest`) | 0.433 km2 (1.2 %), 9 areas | 15.785 km2 (43.9 %), 198 areas |
| scrub / heath | 0.005 km2 | 0.109 km2 |
| orchard | 0 | 0 |
| tree rows | 8 ways, 1,151 m | 71 ways, 10,172 m |
| hedges (`barrier=hedge`) | 1, 131 m | 1, 30 m |
| single trees (`natural=tree`) | 0 | 20 |
| farmland / meadow | 1.07 km2 | 1.99 km2 |
| any land-use or cover area at all | 18 % of the core | 66 % of the core |
| ring land cover (20 km, areas over 400 m round) | 19 % of the ring mapped | 81 % mapped |

There is no Overture land cover, ESA WorldCover or other land-cover raster in the cache.
Overture holds buildings and places only. The ring fetch is the same OSM data, so it is
not an independent check.

### What the build planted (measured, build log and `props*.ipl`)

| | Rural Test | Bellefonte |
|---|---|---|
| stand candidates at 6 m | 12,164 | 441,489 |
| thinned (edge, slope, rock) / keep-outs | 1,553 / 398 | 42,983 / 15,181 (+646 near props) |
| stand trees planted | 10,213 (84 %) | 382,679 (87 %) |
| edge thicket | 796 trees on 725 m of wooded edge | 11,305 on 8,562 m |
| in the forest models | 11,009 (none left out) | 393,984 (none left out) |
| stock prop trees | 5,376 (6,130 before the plant budget) | 5,046 (no budget cut) |
| trees per km2 (stands + props) | about 455 | about 11,080 |
| tree rows built (mapped rows at 9 m) | about 130 trees on 1,151 m | about 1,130 trees on 10,172 m |
| hedges built | 0 (131 m mapped, not built) | 0 (30 m mapped) |
| far crowns in the ring belt | 619 | 13,237 |
| ring wooded | 15 % | 70 % |

`12,164 x 36 m2 = 0.44 km2`: the candidates are exactly the mapped wood plus scrub.
- There is no minimum stand size: every mapped wood gets candidates.
- The forest switch was normal (6 m spacing) on both maps.
- Slope and edge thinning took the same share on both.
Every stand tree reaches a model ("none left out"). Report 138 shows trees drawn: they
are stock street trees, the nearest 73 m away. So case (c), planted but not drawn, does
not apply.

### At the report spots (measured, `spots.py`, `picture.py`)

| Report | Place | Nearest mapped wood | Nearest tree row / hedge | Prop trees within 100 / 250 m | Stand trees within 250 m | Tall cover (elevation) within 250 m |
|---|---|---|---|---|---|---|
| 135 | (415, -57) | 1,814 m | 1,320 / 1,414 m | 10 / 74 | 0 | 5 % of open land |
| 136 | (302, -381) | 1,471 m | 1,117 / 1,722 m | 3 / 40 | 0 | 32 % |
| 137 | (-575, 562) | 1,678 m | 2,405 / 1,025 m | 8 / 34 | 0 | 15 % |
| 138 | (-613, 614) | 1,709 m | 2,469 / 1,011 m | 6 / 35 | 0 | 11 % |
| 139 | (-576, 501) | 1,622 m | 2,361 / 1,074 m | 9 / 32 | 0 | 14 % |
| 113 | (239, 1323) | 1,906 m | 2,666 / 62 m | 0 / 24 | 0 | 1 % |
| 115 | (979, 2746) | 318 m | 3,968 / 1,598 m | 2 / 11 | 0 | 5 % |

None of the tree reports is near mapped wood. The data does not say anything about
trees there, so no rule had anything to plant. The few trees in view are the stock
street and park trees.

### How much is missing: an in-cache reference (measured; the share is inferred)

The cached GLO-30 elevation is a surface model, so woods stand 10 to 25 m above the
fields around them. `dsmcanopy.py` measures height above a local lower envelope (a grey
opening over 150 m, on a 10 m grid). Cells 5 m or more above it count as tall cover.
Buildings (Overture footprints plus about 20 m) and mapped residential land are left
out.

| | Rural Test | Bellefonte |
|---|---|---|
| open land checked | 24.6 km2 | 25.2 km2 |
| tall cells inside mapped wood (detection rate) | 35 % | 19 % |
| tall cells inside mapped farmland (false alarms) | 1.9 % | 2.3 % |
| tall cells on open land outside mapped wood | **13.3 %, 3.2 km2** | **2.4 %, 0.26 km2** |

- Bellefonte's open land outside its mapped woods is as bare as its farmland: OSM there
  holds nearly all of the woods.
- Rural Test's open land outside mapped woods has 7 times that share, 3.2 km2 against
  0.43 km2 mapped.
- In the picture (`local/spikes/t52/nf_cover.png`), red is tall and unmapped, green is
  mapped wood. The red shapes are woodlots and long, branching strips along valleys and
  field edges.
- Inside large woods the opening flattens the interior (35 % detection), and narrow
  strips are caught nearly whole. The real cover therefore lies between about 2.7 km2
  (minus false alarms) and about 9 km2 (corrected for detection): **8 to 25 % of the
  core**.
- The map data has 0.43 km2 of it, **about 5 to 14 %**.

Where the unmapped tall cover lies (measured):
- 5 % is within 30 m of a mapped stream or river;
- 16 % is within 20 m of a mapped road;
- 81 % is near neither.

So a rule that plants along mapped streams and roads would not reproduce it. The 14.4 km
of mapped streams in the core are hardly more wooded than open land on average (14 %
against 13 %).

Side effect (inferred): the terrain is built from the same surface model. Unmapped woods
therefore stand in the game as bare grassy humps 5 to 15 m high where the trees should
be.

### Would a satellite land-cover source fill it? (inferred, not fetched)

- **ESA WorldCover** (10 m, CC BY 4.0). One window read of the public tile
  `ESA_WorldCover_10m_2021_v200_N39W078_Map.tif` covers both maps; that follow-up is the
  coordinator's to authorise.
  - At 10 m it would show woodlots and the wooded strips seen above, most of which are
    20 to 60 m wide.
  - Tree lines 10 to 20 m wide would show broken into pieces.
  - Single-row hedges and lone field-edge trees mostly would not.
- **Overture land cover** is derived from WorldCover and simplified into polygons by
  zoom level. Whether its finest level keeps strips this narrow is not checked.
- Free alternative already in the cache: the surface model itself, used as above. It is
  coarser (30 m) and needs the building mask, but it covers the core and the ring with
  nothing new to download or license.

### Rule losses that do exist (measured; all small next to the data gap)

- **Plant budget.** Prop trees cut from 6,130 to 5,376 (754) to fit the 7,000-object
  cap. Bellefonte lost none.
- **Hedges.** Mapped hedges are skipped ("mapped lines not built yet", `kit.py`). That
  is 131 m here.
- **Orchards** are classed as farmland, so they get no trees. There are none here.
- **Edge thicket.** Only at the map-edge fence: 725 m here.
- **The ring amplifies the gap.** 81 % of the ring is unmapped. Unmapped ring ground
  takes the core's wood share, 0.02 (decision 0013's fallback), so the ring is 15 %
  wooded against 70 % at Bellefonte. The far horizon is as bare as the core.

## 2. The water patches

### What they are (measured, `water.py`, `wateredge.py`, `levels.py`)

- Reports 137, 138 and 139 stand 2 to 80 m from the water of `a map feature`.
  - It is tagged `waterway=river` with no name and no width.
  - The build buffers it to 20 m (the default for an untagged river) and gives it
    reaches of flat water.
  - Its downstream continuation is `a map feature`.
  - Neither has a mapped water area.
- The reach by the report spots is level 192.47 (real 246.3 m). It runs 40 rectangles
  over the first 900 m of the line.
  - Along it the built ground is 186 to 190: the sheet is up to 6.2 m above the ground.
  - Ground just outside its edges is lower than the sheet for 1,022 m of edge.
- At report 138 the player stands 2 m outside the sheet's rectangles, with the camera
  (z 191.5) about 1 m below its level. The picture shows bare ground and no water,
  although Bellefonte's report 121 shows a sheet seen from just below as a grey band.
  - Why 138 shows none is **not explained**.
  - The owner's "random water patches" are inferred to be this sheet and its
    neighbours, seen from above on the jetpack in 137-139.
- Across the map, 3,740 m of rectangle edge hangs over dry ground, mostly 2 to 9 m up,
  on 105 rectangles.
  - About 3,400 m of it is on the 8 drawn reaches of the two "river" lines.
  - About 340 m is on two mapped ponds (levels 199.3 and 205.04, up to 6 m).
- Where the ground rises above a reach level, the water is hidden. That leaves the creek
  as disconnected patches.

### Why (measured: the engine's level step rerun on the cached data)

`estimate_levels` bins the line by 150 m. It takes the 25th percentile of the elevation
in each bin, makes the profile fall downstream (isotonic regression) and gives each reach
the lowest level of its fitted profile. The data for this creek does not fall:

    chainage  75  data 241.6  fitted 246.3   (sheet 4.7 m above the data)
    chainage 225  data 240.3  fitted 246.3   (6.0 m above)
    chainage 525  data 256.1  fitted 246.3   (a 15 m bump)
    chainage 975  data 240.4  fitted 240.4

- The isotonic fit averages a dip and the bump after it into one level. That level is
  above the dip, so the rule's promise that "water never stands above the surface the
  data recorded" fails.
- The bumps sit where the surface model has tall cover within 30 m (inferred: wooded
  stretches of the creek, read as canopy), plus a culvert road crossing
  (`a map feature`).
- `a map feature` shows the same: 5.2, 2.7, 4.4 and 5.0 m above the data in four
  bins.
- The current code (after commit 75102a8) gives the same 246.31 m reach. **Rebuilding
  alone does not fix Rural Test.**
- The water budget adds gaps but is not the cause of the floating sheets. The build
  dropped 3 reaches for the budget. The log calls them "small pieces", but they are
  budget drops. The a39b988 rerun against the drawn levels names them: all three are on
  `a map feature`.
  - Reach 0 at (-1650, 1797), level 176.1;
  - reach 2 at (-2062, 2311), level 166.8;
  - reach 5 at (-2913, 2977), level 150.2.
  - Each leaves a dry stretch of the creek between drawn reaches, which adds to the
    "patches" downstream. All five reaches of `a map feature` are drawn.
- Two mapped ponds also hang over lower ground:
  - `a map feature` at (-1184, -1982), level 205.04: 148 m of edge, up to 6.1 m;
  - `a map feature` at (-2756, -1731), level 199.3: 180 m of edge, up to 2.9 m.
  - These are a pond level above ground beside it (a pond on a slope). They are not at
    any report spot.

### Bellefonte (reports 120-121, measured)

- At (-1033, 2665), 335 m from the north edge, the water is Spring Creek
  (`a map feature`, a mapped river area). One reach at level 66.48 (real 219.4)
  runs 152 rectangles from y 600 to the edge.
- From y 1,800 northwards the data under it is 61.6 to 63.8 (p10 to p50), so the sheet
  stands about 3 to 5 m high. 2,642 m of edge hangs over dry ground, up to 6.2 m.
- Same family of fault: one flat reach over a falling river. The cause differs in
  detail:
  - The Bellefonte build reproduces exactly with the level code of a39b988 (40 levels,
    first six 249.8, 248.2, 237.0, 235.4, 225.0, 219.4). The Spring Creek profile then
    had too few bins and one reach over 2.85 km.
  - The current code splits it (reaches at 217.9 and 214.3), which should fix this spot
    on a rebuild. It still averages a 4.5 m dip upstream at chainage 7,454.
- Inferred: the Bellefonte build ran with the engine from before 75102a8, although it
  was built 36 minutes after that commit. The app's engine process was probably started
  earlier. Worth knowing for any "rebuilt with the fix" claim.
- Reports 118-119 (Bellefonte) are the church on a slope, not water.

## 3. Other faults in the Rural Test pictures

| Report | What is seen | State |
|---|---|---|
| 113, 114 | Huge blank brick wall with the Ammu-Nation front, a black slot, a black strip in the air | Stock `cunts_ammun` stand-in on a slope; spike 50 section 3, not diagnosed |
| 115-117 | Rows of business name boards floating in the sky over a shopping area, no building | The strip-mall footprint (21,653 m2) replaced by the Pay 'n' Spray set; fixed uncommitted in spike 50, needs a rebuild |
| 135, 136 | Distant houses read as pale boxes; open lawn to the horizon; no field look | Building stand-ins at range (spike 49 noted it); farmland not mapped (18 % of the core has any land-use area) and farmland look deferred |
| 137 | A large beige patch at the upper left; a pair of grated ramps at the top | Not identified. The camera looks east-north-east and down, away from the creek rectangles (15-40 m to the north-west, out of view). The rail line's two dead ends at (-526, 592) and (-534, 584) are straight ahead; the ramps may be one of them (inferred) |
| 138 | Bare dirt underfoot, no water visible though the radar shows the creek | The creek sheet stands about 1 m above the camera 2 m away; why it is not seen is not explained (section 2) |
| 139 | A wide asphalt area with a hump at a junction | Findings at that junction: grade break 16 % on `a map feature`, junction lip 0.16 m at `a map feature` (both low) |
| all | Missing structures | 376 buildings dropped by the building stage without a per-building reason (STATUS); not looked at here |

## 4. What to change

**Before any rebuild:** restart the app's engine. The Bellefonte build at 17:37 matches
the a39b988 code, so the engine process predates 75102a8 (inferred). A rebuild meant to
pick up a fix (75102a8, or spike 50's uncommitted ones) may otherwise change nothing.

**Rules (ours):**
1. **Water level.** A reach must never stand above the data at any bin. Take the reach
   level from the running minimum downstream (the lower envelope), not from the
   isotonic mean. Where the data rises again, leave dry ground or a culvert. In addition,
   no sheet may stand more than `LIP_RANGE_M` above the ground just outside its edge:
   split the reach there or lower it.
2. **Untagged river width.** 20 m is too wide for a line tagged `waterway=river` with no
   width that crosses farmland. Take the width from the valley floor in the terrain.
   Treating it as a stream would drop it: streams are 3 m, under the 6 m minimum, so the
   creek would vanish like the 14.4 km of mapped streams already do. This is a smaller
   point.
3. **Ring fallback.** Fill unmapped ring ground from a land-cover source (the surface
   model or WorldCover) instead of the core's mapped share. With thin OSM, the core's
   share is itself the gap.
4. **Small ones.** Build mapped hedges. Give orchards trees. Let the plant budget keep
   field-edge trees ahead of street trees in the country. None of these changes Rural
   Test much.

**Only data or hand edits can fix (or a new source):**
- About 3 to 9 km2 of woods, woodlots and wooded strips in the core are not in OSM.
  No rule from roads or streams reproduces their pattern: 81 % lie away from both. The
  choices are:
  - add a land-cover source (WorldCover 10 m, Overture land cover, or the cached surface
    model) as a wood layer under the mapped woods, with hand edits on top;
  - or hand or agent edits that add wood areas, tree rows and hedges.
  - Single-row hedges and lone field trees would still need edits even with WorldCover.
- Farmland: only 1.07 km2 is mapped. The same land-cover source would give crop and
  grass classes.

## Files

`local/spikes/t52/`:
- `osmcover.py`: map-data cover and lines;
- `spots.py`: per-report numbers;
- `dsmcanopy.py` and `picture.py`: surface-model tall cover, `nf_cover.png`,
  `bf_cover.png`;
- `water.py` and `wateredge.py`: rectangles against the built terrain collision;
- `levels.py` and `levels_old.py`: the level step rerun with the current and the a39b988
  code (`levels.txt`, `levels_old.txt`);
- `pics/`: report pictures as PNG copies.
