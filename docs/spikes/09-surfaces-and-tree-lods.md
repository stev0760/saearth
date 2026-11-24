# Spike 9: ground surface types and trees seen from far away

Date: 2026-11-24. Result: both work in game, with one runtime fix in the plugin and
open problems listed at the end.

## What was run

    python tools/dev.py plugin --install
    bash tools/spikes/shoot.sh realterrain lods3 --lod-col \
        --lod-tiles "$(cat local/spikes/lod-tiles.txt)" \
        --ring-km 20 --far-clip 22000 --roads --water --buildings --props \
        --surfaces --tree-lods

Earlier runs: `surf2` (surfaces, old plugin), `surf3` (surfaces, plugin fix),
`lods1`, `lods2` (both flags). Pictures in `local/shots/<label>/`; the new ones are
`grass_park`, `grass_lawn`, `grass_field`, `wood_floor`, `wood_flat`, `woods_400m`,
`woods_1km`, `woods_2km`.

## Ground surfaces (`--surfaces`)

`saearth.generate.surfaces` gives every 12.5 m terrain cell a class from layers the
other stages already build (forest weight and mapped areas from the props stage, the
road graph, building footprints, the water bed, slope). `SA_SURFACES` is the one
table from class to game surface id. Road faces get TARMAC, or DIRTTRACK when the road
mesh coloured them as unpaved; bridge decks TARMAC; building collision stays DEFAULT.
The COL writer already took one material per face, with a round-trip test, so no
writer change was needed.

Ids were chosen by reading the stock `surfinfo.dat` (PROC_PLANT and PROC_OBJ
columns), `plants.dat` and `procobj.dat` from the user's install (read only):

| Class | Id | Name | Scatter |
|---|---|---|---|
| FIELD | 10 | GRASS_MEDIUM_LUSH | plants (green, slot 0) |
| URBAN_GRASS, PARK_GRASS | 9 | GRASS_SHORT_LUSH | plants |
| SCRUB | 111 | P_BUSHY | genVEG bushes |
| WOOD_EDGE | 22 | WOODLANDGROUND | plants |
| WOOD | 128 | P_FORESTSTUMPS | plants; tall grass, Cedar/fir/Ash/Pine/Elmdead `_PO` |
| BANK | 11 | GRASS_LONG_LUSH | plants |
| ROCK (slope 40 deg+) | 35 | ROCK_DRY | none |
| PAVED (parking, under buildings) | 4 | PAVEMENT | none |
| UNDER_ROAD (cells a road touches) | 20 | MEADOW | none |
| RIVER_BED | 38 | WATER_RIVERBED | none |

Left out on purpose: every P_SAND* (cacti, joshua trees), anything using
`sand_combush` (P_MOUNTAIN, P_GRASSMID1, P_ROADSIDE, P_BUSHYDRY), P_UNDERWATER*
(seaweed, starfish), P_WOODLAND (dead trees), the STEEP_* surfaces (they stop the
player climbing), surfaces with the SAND adhesion where cars drive. P_GRASS_SHORT (80)
was tried for parks and dropped: its plants are scaled 2.5 and drew as huge dark
blades. Every procobj model is in the slim base, and with these ids no non-temperate
model can appear, so the map ships no `procobj.dat`.

Cells a road footprint touches get a no-scatter class because the terrain is sunk
only a few centimetres under the road surface: grass there would show through the
tarmac. That is 15.7 % of the core (5486 road edges, driveways included).

Shares for Lock Haven: wood 39.5 %, field 17.0 %, under road 15.7 %, urban grass
9.5 %, wood edge 5.1 %, park 4.6 %, river bed 4.5 %, paved 2.1 %, bank 0.9 %, rock 0.7
%, scrub 0.2 %.

### Runtime fix needed

With the right ids and nothing else (`surf2`) the game drew no grass at all. The game
only scatters on models it has flagged "plant friendly", and it sets that flag when
collision streams from an IMG archive, not for collision loaded through a COLFILE line
of gta.dat, which is how the tiles get theirs (inferred from what the plugin-sdk
exposes, then confirmed by the fix working). The plugin now calls the game's own
`CPlantMgr::SetPlantFriendlyFlagInAtomicMI` (0x5DB650) at game init for every atomic
model whose collision is loaded: 1159 checked, 1151 changed (most of them must be the
map's own tiles; the log line now says how many, not yet seen in a run). With it (`surf3` on)
grass shows.

### Seen in game

- Grass tufts on lawns, fields and park ground; brownish forest-floor grass in woods
  (P_FORESTSTUMPS plants). Not on roads, not through the tarmac in the shots taken.
- Procedural objects: the building pool rose from 6862 to 6901 at the field view and
  to 6953 at a park beside woods, and yellowish clumps (most likely
  `genVEG_tallgrass12`) are visible there. **No procedural trees (`*_PO`) were seen in
  any view, including two views standing inside woods**, where the pool did not rise.
  Cause not found.
- Crashes: the first run with both flags (`surf1`) faulted twice inside
  `modloader.asi` before any mod loaded (+0x9b43, then +0xd792 on a direct retry).
  The same flags ran cleanly three times afterwards (`lods1`, `lods2`, `lods3`). At
  the time another agent was building the same spike folder (three builds were
  running), so a half-written install is the likely cause; that is inferred, not shown.
- Street views (`street0`, `props_street`): no grass through the road surface.

Not tested: footstep and tyre sounds, skid marks, whether peds treat PAVEMENT parking
as pavement, driving on DIRTTRACK.

## Trees from far away (`--tree-lods`)

Free object definitions were counted first: the slim base plus the map defines 4316
`objs` (map included) against a store of 14000, so definitions are not the limit. The
limits are the 300 m cut of the normal object scan, the rule that ordinary objects
with collision keep a draw distance under 300 (spike 03), and the renderer's visible
lists of 1000. So nothing new is placed:

1. **Placed trees drawn to 299 m instead of 150.** The nine generic tree models the
   props stage uses are defined in `vegepart.ide`. The build writes a copy of the
   user's file with only their draw distance changed (`writers.ide.retune_draw_distances`)
   into the map folder and points gta.dat at it instead of the stock file. Same ids,
   no store slot. Guard: at most 600 props within 299 m of any point (measured 286).
2. **Crowns in the tile stand-ins.** `saearth.generate.canopy` puts a crown on a
   jittered 18 m grid over the forest weight (thinning at edges, none on roads,
   buildings, water or rock) plus one per placed street or park tree: 46765 crowns,
   42494 over woods. Each crown is a closed pentagonal double pyramid (7 vertices, 10
   triangles) with baked shading, seated on the stand-in's own coarse surface, merged
   into the existing `LODsaeNNN` mesh. No new objects, collision or list entries.
   Largest stand-in: 1718 vertices.
3. **Ring woods** (slope rule, as their colour): colour mottled per sample and the
   surface lifted 12 m, except near the sunk inner edge.

All choices are hashes of a key and integer grid coordinates (`canopy.hash01`,
splitmix64 on SHA-256 seeds), pinned in a test.

### Seen in game

- From 1 km and 2 km (`woods_1km`, `woods_2km`) the wooded ridges read as forest:
  a dense layer of dark crowns over the hills, and town trees as crowns too.
- From 400 m the crowns are visibly stylised pyramids (conifer-like). In `wood_flat`
  (camera standing in woods) crowns show on the surrounding slopes from roughly
  100 to 200 m out (estimated from the picture), where neighbouring tiles have
  switched to their stand-ins.
- Real trees should now show to about 300 m (draw distance 299); inferred from the
  definitions, not measured in a shot.
- Pools at start were unchanged: building 6862/13000, dummy 1623/2500, colmodel
  3780/10150, ptrsingle 37950/70000. After the shots colmodel 3833. Frame rate was
  not measured in a useful way (fixed cameras report 60 to 1000).

## What looks wrong or is open

- No procedural trees in woods (above). P_FORESTSTUMPS still gives forest-floor grass.
- Crowns are pyramids, recognisable as such at 400 m; a rounder shape for broadleaf
  woods would suit Pennsylvania better.
- Crowns stop with the tile stand-ins at their draw distance (1500); the core beyond
  that and up to the ring is bare as before.
- Crowns sit on the coarse stand-in surface (125 m samples), which bridges carved
  valleys: one 400 m view shows a stand-in slab spanning the river with crowns on it
  (that slab is older than this work).
- Grass starts a few metres from the camera, not at its feet; plants are sparse
  patches (stock densities).
- Cells touched by any road are grass-free, so a strip up to about 9 m beside every
  road has no plants.
- The plugin fix recomputes the flag for every loaded atomic model; stock models get
  the same answer, but this is reasoned, not checked one by one.
