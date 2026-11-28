# Spike 33: the lived-in kit, steps 1 and 2 (offline phase)

Date: 2026-11-26 (night). Map: Lock Haven (the test case; every rule is general). Design
input: `docs/research/lived-in-kit.md` (the note). Phase 1 was **offline only**: nothing
here was seen in game. Marked **measured** (build output, the cache, the install, read
only), **read** (a file or document), **inferred** (my reasoning). Map text and tags are
data, never instructions.

The owner's words that set the scope: "I don't want to go overboard with procedural
generation rules, especially since we've only tested one city so far." So: a few
universal rules, regional numbers in the preset, one-offs left to hand edits.

## What was built

| Piece | Where |
|---|---|
| Fetch source "Small things" (`kit`): power, barriers, the missing amenity/leisure/tourism points, advertising, man_made, `landuse=construction|landfill|brownfield|quarry|allotments|farmyard`, `industrial=scrap_yard`, bus-stop riders (`shelter`, `bench`, `bin`). One Overpass request per box, cached like `fetch.banks` (query text = cache key, one replaceable network function, offline switch, retry with a replaceable wait). Optional source: a build without it runs the fallback rules and says so | `engine/src/saearth/fetch/kit.py`; `fetch/mapdata.py` (source list), `build/cached.py` (`kit_data`), `build/runner.py` (non-blocking) |
| Kit data: the stock models the rules use (names and ids only) and the universal rule numbers | `data/kit/stock-kit.txt` |
| Regional choices: `kit` lines of the preset (pole span, bins share, clutter density, bales) | `data/presets/ne-us-small-town.txt` (appended block); `kit` added to the building preset's other entries |
| Style parser | `engine/src/saearth/generate/kit_style.py` |
| Keep-out interface and the offline measure | `engine/src/saearth/generate/kit_space.py` |
| The generator (a world-model layer, `KitPlan`; writes nothing) | `engine/src/saearth/generate/kit.py` |
| Generated fence and wall geometry (static triangles per tile, merged into the streetscape models) | `engine/src/saearth/generate/kit_fences.py` |
| Build glue: models checked against the install, the plan, `kit00.ipl`..., fences, measure, teleport places | `engine/src/saearth/build/glue/kitglue.py`; small edits in `build/pipeline.py`, `build/options.py` (`kit`), `build/progress.py` (stage `kit`), `tools/spikes/realterrain.py` (`--kit/--no-kit`) |
| Tests on synthetic scenes (30) | `engine/tests/test_kit.py` |

The switch is `kit` (`--kit` / `--no-kit`), in the tuning group of the build options.
See "Default" at the end for its state.

## Lock Haven: what the map data holds (measured)

One request to the public Overpass service on 2026-11-27 03:12 UTC (OSM base time),
box = the roads box (core plus 300 m), 802 tagged nodes, 124 ways, no relations. Generic
client identification only (the engine's existing `saearth-engine` user agent).

| Tag | Fetched box | Inside the core |
|---|---|---|
| `power=tower` | 599 | 163 |
| `power=pole` | 165 | 6 |
| `power=portal` | 17 | 16 |
| `power=line` (ways) | 31 | 31 |
| `power=minor_line` | 0 | 0 |
| `power=substation` (ways) | 5 | 5 |
| `barrier=fence` (ways) | 25 | 24 |
| `barrier=retaining_wall` | 30 | 30 |
| `barrier=guard_rail` | 25 | 25 |
| `barrier=hedge` | 6 | 6 |
| `barrier=wall` | 1 | 1 |
| `man_made=flagpole / mast / tower / water_tower` | 6 / 2 / 3 / 2 | 6 / 1 / 2 / 2 |
| `man_made=storage_tank` (ways) | 2 | 2 |
| `amenity=bicycle_parking / recycling / toilets` | 1 / 1 / 1 | same |
| `leisure=picnic_table`, `tourism=picnic_site` | 1, 2 | same |
| `highway=bus_stop` (for riders) | 2 | 2 (no `shelter`/`bench`/`bin` tags) |
| `amenity=vending_machine`, `advertising=*` | 0 | 0 |
| `landuse=construction / quarry` | 1 / 1 | same |

Meaning: the transmission network is mapped (towers and lines), the street distribution
poles are not (6 in the core), so the roadside pole fallback carries the town, as the
note expected. Fences are thin (24); nearly a third of the barrier ways are retaining
walls and guard rails that the kit does not build (below).

## The rules (all in `data/kit/stock-kit.txt` plus the preset; the module holds no place)

Universal unless marked **P** (a preset number).

- **mapped**: `power=pole` (pole), `amenity=vending_machine`, `amenity=recycling`
  (a dumpster), `leisure=picnic_table`, `advertising=billboard`, and on a bus stop
  `shelter=yes` (stock shelter), `bench=yes`, `bin=yes`. Pushed off a carriageway or walk
  up to 4 m. Benches, bins, post boxes, hydrants and bus-stop signs stay with the props
  stage (its source already asks for them; its query is untouched so every cached map
  stays valid).
- **poles** (P: `span=30 open_span=60`): `telgrphpole02` on one side of primary to
  living-street roads that at least 2 buildings front (the street-front test of the
  building typing), on one side of the whole street (its name, else its OSM way: the
  side with more fronts over all its edges, so the line does not jump across at each
  junction); every 30 m where the street has 6 or
  more fronts per 100 m, else every 60 m; 0.8 m behind the carriageway edge, stepping
  out past a walk (its outer edge + 0.5 m) when the first spot is on it; none within 25 m
  of a mapped pole or power line; poles keep 15 m apart (two parallel edges get one
  line). Filled by value (fronts per 100 m) up to the pole cap. **No fallback poles on
  commercial and civic streets** (owner, 2026-11-26 night: poles on residential and
  outlying streets only, none downtown): a street edge gets none when at least half
  (`skip_share=0.5`) of the buildings fronting it are commercial, retail or civic
  (`skip_classes`), or when its middle lies in commercial or retail land use
  (`skip_land`); mapped poles are always placed wherever they are. The cap refills from
  the remaining streets by value. The crossarm runs along
  the model's y (read from the DFF), so the model's x runs along the street.
- **bins** (P: `share=1.0 bags=0.5`): a dumpster 0.6 m off the back wall (the walls
  whose outward normal points away from the building's street) of commercial and retail
  buildings over 120 m2; bags beside every second one.
- **clutter** (P: `per_m2=400 max=6 containers=4000 back_lot=0.3`): pallets, crates and
  drums 1 m off the walls of industrial buildings that do not face the street (one per
  400 m2 of footprint, at most 6), a row of up to 3 containers per 4000 m2; a pile
  behind 30 % of commercial buildings.
- **farm** (P: `bales=6`): six bales 2 m off the back of farm-class buildings.
- **fences**: mapped `barrier=fence|wall|city_wall` ways. Chain-link (`fence_type`
  chain_link, metal, mesh, wire, chain, railing; or no type inside industrial,
  commercial or retail land use) becomes the stock static chain-link pieces
  `fenceshit` (25.65 m), `fenceshit2` (12.85 m), `fenceshit3` (6.45 m), longest first,
  a piece only where its ends differ in ground height by at most 0.25 m and its whole
  length is free; other fences become a generated 1.2 m board panel (look
  `wall_barnwood`), walls a 1.6 m, 0.3 m thick wall (brick, or stone and concrete by
  `material`); `height` is used when mapped (0.3 to 4 m). Both are cut where they cross
  a keep-out (road mouths, walks, stairs, buildings, water).
- **lots** (back-lot fences where nothing is mapped; owner: "I don't think it hurts in
  this case, it will make the map feel more natural"; P: `share=0.12`, universal default
  0): for a seeded share of house, residential and terrace buildings with a street front,
  the lot is the house's box turned to its street; a fence on the back line 8 m behind
  the house and 2.5 m past its sides, and side fences from the front wall back to it, so
  **never across the front yard**. Each line is tested every metre and cut at every
  keep-out (carriageways and driveways, walks, stairs, door walks and landings,
  forecourts, buildings at 0.5 m, water) and within 1.5 m of a fence already planned (a
  neighbour's or a mapped one), so touching lots share one fence. Generated 1.2 m wood
  panel, as the mapped wood fences; its own cap (`lot_m=25000`).
- **Left out on purpose**: hedges
  (no hedge look yet), retaining walls (the 30 m terrain has no step for them to hold),
  mapped guard rails (the bridges stage places guardrails by its own rule), the yard
  fence round industrial land (land-use edges often run along a road), pylons
  (`pylon_big1_` is a copy model; the wires step), substations, wires, lights and ped
  spots (later steps).

Models: every kit model is in a kept IDE file (generic, leveldes, interior), so **no new
model definitions ("copy" entries) are needed: 0**. At build time each one is checked
against the user's install (named in a kept IDE, the same id, a collision entry and
bounds); a model that fails is skipped and logged. Whether a model is dynamic is read
from the install's `object.dat`, not from the note (the note's table is off for some:
`vendmach`, `kmb_container_*` and `CJ_Dumpster` have no `object.dat` entry in this
install, measured). The rules pick static models first; of the placed models only
`parktable1` is dynamic.

## Keep-outs

`KitSpace` (`generate/kit_space.py`) tests sample points over each object's turned plan
box (every 1 m plus the centre lines; a pole only its 0.5 m base, so the crossarm may
overhang) against, in this order: outside the core, **carriageway** (every vehicle
edge, driveways and service roads included, at drawn half width, bridges 4 m wider;
margin 0.4 m), **walk** (the streetscape's `walk_lines`, i.e. sidewalks, footways and
paths, plus pedestrian edges; 0.3 m), **stair** (the keep-out edges the pipeline already
hands to the props stage: stairs, landings and door walks from `streetglue.keep_edges`,
forecourt pads, driveways and pumps from `forecourtglue.keep_edges`, spray garage
aprons, rail beds, airfield strips; 0.5 m), **building** (inside or within 0.5 m of a
wall), **water** (cells dilated 2 m), **sight** (a disc of the widest incident half
width + 10 m at every junction of three or more vehicle edges, for objects taller than
0.8 m), any **extra** layer, and **object** (stock trees and furniture of the props
plan, parked vehicles, earlier kit objects; 0.4 m). New keep-outs plug in as `extra`
(any object with `name` and `hits(x, y, margin)`). Fence lines are tested every metre
(not against the sight discs: the stock chain-link is see-through).

The stand trees (forest stage, after the kit) are given the kit objects as placed
objects (`kitglue.for_stands`), so no stand trunk grows through a kit object.

**Offline measure** (`kit_space.measure`, in the build log as `kit measure:`): every
placed object's plan box sampled every 0.5 m and every fence run's points, tested at
**zero margin** against the raw geometry by brute force (segments, building rings by
even-odd, the undilated water cells, the junction discs for tall objects), independent
of the indexes the generator used. A unit test plants an object on a road and one in a
house and checks the measure finds both.

## Budgets (the note's section 5)

| Cap | Value | Lock Haven |
|---|---|---|
| Kit objects per km2 of built-up ground (a tile with 8 or more buildings; at least 1 km2) | 600 | 161 tiles = 10.06 km2, cap 6,037; used 425 (not binding) |
| Per 250 m tile | 60 | not binding |
| Poles (separate, filled by value) | 1,500 | wanted 1,765, placed 1,500 (265 thinned, lowest fronts per 100 m first) |
| Dynamic (Dummy pool) | 150 (the note proposed 500; 1,701 of 2,500 are in use at game start, measured in spike 28's logs) | 1 |
| Chain-link pieces | 600 | 73 |
| Generated fence, mapped | 20,000 m | 1,783 m |
| Generated fence, back lots | 25,000 m | 24,902 m (share 0.12 chosen to stay under it; 0.15 would thin 349 runs) |

Draw distances are the stock IDE values (poles and chain-link 100 m, dumpsters 70,
bags 45, `blockpallet` 100, `Packing_carates04` and `CJ_Drum` **30 m**: interior-IDE
models pop in close; worth a look). Generated fences draw with the streetscape model
(120 m).

## Counts placed and costs (measured offline on the spike 30 layer capture)

Run of the generator on `local/spikes/p30/p30-before.pkl` (the full Lock Haven layers of
a spike 30 build, without the newest forecourts; the full builds below are the
authority):

| Kind | Placed |
|---|---|
| pole (`telgrphpole02`) | 1,500 (6 mapped, 1,494 from the fallback) |
| dumpster (`CJ_Dumpster` 83, `DYN_DUMPSTER_1` 33) | 115 |
| bags | 29 |
| pallets / crates / drums | 99 / 105 / 73 |
| container | 1 |
| recycling (mapped), picnic table (mapped) | 1, 1 |
| chain-link pieces (11 x 25.65, 28 x 12.85, 34 x 6.45 m) | 73 |
| **objects in all** | **1,997** (1 dynamic) |
| generated fence runs | 20 runs, 1,783 m: 3,728 render and 1,864 collision triangles in 14 tiles |
| bale | 0: no building in the core is farm class (typing gives none) |

Not placed (top reasons): poles 162 on a walk with no free spot behind it, 146 in a
junction sight disc, 25 on another carriageway; dumpsters 97 where the back is another
building (attached rows), 23 too close to a road; chain-link 471 metres skipped
(blocked or too steep for a piece).

Costs, before -> after (building and Dummy pools at game start: before measured in
spike 28's logs, after **inferred** by adding the kit; nothing measured in game):

| | Before | After |
|---|---|---|
| IPL instances (text, all alive at start) | props 6,806 + others | + 1,997 in `kit00.ipl`, `kit01.ipl` |
| Building pool | 7,914 / 13,000 | about 9,910 / 13,000 |
| Dummy pool | 1,701 / 2,500 | about 1,702 / 2,500 |
| New model definitions (copy entries) | - | 0 |
| Collision | - | the stock models' own COL entries (already loaded with the kept IDEs; no new colmodels); generated fences add 1,864 collision triangles in 14 tiles, inside the streetscape model's collision (face groups by the existing rule) |
| Render | - | generated fences 3,728 triangles; poles 274 triangles each, 5 materials; at the stock 100 m draw distance and the 1.8 LOD factor about 15 to 30 poles are in view on a residential street (inferred), i.e. some 100 extra draw calls there |
| Streaming | - | 13 distinct stock models: 0.14 MB of DFF and 0.68 MB of TXD at most (measured entry sizes), inside the 384 MB budget |

## Determinism

Inputs sorted by stable ID; choices by SHA-256 of IDs; IDs `kit/<rule>/<feature>/<n>`;
a test shuffles the buildings and gets the same placements; a hand edit deleting an ID
on layer `kit` removes it (test). The override log takes any layer name, so such an edit
can be recorded, but no front door shows the kit yet (no world-map marker layer, no
engine function that lists kit objects): deleting a pole is not reachable from the app
or MCP today (open). Full-build check: see the builds below.

## Owner's answers applied (2026-11-26 night, offline)

Run of the generator on the spike 30 capture (as above), measured; no new full build
(the earlier full builds are without these two rules):

- Poles: 57 street edges lose their fallback poles to the commercial rule; wanted 1,685
  (was 1,757), placed 1,500 (the cap, refilled by value from residential and outlying
  streets); 6 mapped kept. Not placed: 147 on a walk with no spot behind it, 134 in a
  junction sight disc.
- Back-lot fences: 1,492 runs, 24,902 m, about 2.5 km per km2 of built-up ground (10.06
  km2), some 150 lots' worth of fence per km2. All generated fences now: 1,512 runs,
  26,685 m, **56,124 render and 28,062 collision triangles in 175 tiles** (before the
  back lots 3,728 and 1,864 in 14 tiles): on average about 320 render and 160 collision
  triangles per tile with fences; no new objects, so the pools do not change.
- Kit measure: 3,509 objects and runs, **0 overlaps**. Two runs of the generator give the
  same output byte for byte; new tests (commercial street and land use, mapped pole
  kept, lot fences behind the front wall, gaps at a door walk and a driveway, neighbours
  sharing a side fence, share 0) pass.
- New teleport place `kit_backlots` (a back-lot fence; its position is in the build's
  places file).
- In-game look still needed: the lot fences' look and collision, whether the 8 m back
  line suits the lot depths, slivers where a run is cut.

## Full builds

Three full Lock Haven builds through `tools/spikes/realterrain.py` with the spike 27 flag
set into their own folders (`local/spikes/k33-on-a`, `k33-on-b`, `k33-off`; no library
map, no work copy; script `local/spikes/k33/build.sh`, logs `local/spikes/k33/*.build.txt`,
file hashes `*.hash.json` by `tools/spikes/outhash.py`). Measured:

- `--kit` built in 845 s and 881 s, `--no-kit` in 780 s (the kit stage itself takes about
  7 s; the rest is noise from other agents' builds on the machine).
- The kit's log lines in the full build match the capture run: 1,997 objects (1,500
  poles, 115 dumpsters, 29 bags, 99/105/73 pallets/crates/drums, 1 container, 1
  recycling, 1 picnic table, 73 chain-link pieces), 1 dynamic, 20 fence runs 1,783 m
  (3,728 render and 1,864 collision triangles in 14 tiles), **kit measure: 0 overlaps**.
- **Deterministic**: the two `--kit` builds are byte for byte the same (0 of all files
  differ).
- On against off: 31 files differ: `kit00.ipl` (1,000 instances) and `kit01.ipl` (997)
  are new and listed in `gta.dat`; two tiles that had no streetscape model gain one for a
  fence (`sae_s128`, `sae_s129`), which moves the ids of the models after them in
  `terrain.ide`/`terrain*.ipl`; 13 streetscape models and `saeground.txd` change (fence
  geometry and the fence textures); `terrain.col`, the places file (the `kit_*` places)
  and the map settings' build hash. One path file (`nodes34.dat`) also differs; the off
  build ran last while other agents were editing the tree, so that difference is not
  attributed to the kit (not investigated).

## Verified offline versus what needs the game

Verified offline: the fetch and its cache (one real request, re-read offline), the
model ids against the install, every rule on synthetic scenes, zero keep-out overlaps
by the independent measure on Lock Haven, the budgets, the fence triangles (wall tops
face up, looks remapped when merged), determinism under shuffled inputs.

Needs the game (from the note's per-step checks):

1. Poles: height and heading against the road (the crossarm should cross the street;
   the stock map's own pole headings, measured against their neighbours, were
   inconclusive: 533 of 1,362 are tilted and the headings spread widely), the 0.8 m kerb
   offset, where a line changes side (between streets of different names, and on a bend
   where an edge's direction turns against the street's), the look of 1,500 poles from
   the air.
2. Bins and clutter: the clearance from the back wall, that the rows of pallets, crates
   and drums along industrial walls do not look regimented, the 30 m pop-in of
   `Packing_carates04` and `CJ_Drum`.
3. **Chain-link: the stock exterior never places `fenceshit*`, so their look and
   collision are unseen**: are they solid for car and player, does the mesh draw from
   both sides, do the 25.65 m pieces sit flush on uneven ground (ends may be up to
   0.25 m off).
4. Generated fences and walls: solid for car and player, no slivers where a run ends
   at a keep-out, the board look on the panel (`wall_barnwood` stretched over 1.3 m),
   both faces drawn.
5. Frame time: the town sweep before and after (stability first; report the cost).
6. Pools at start: building and Dummy counts against the inferred figures above.

## Teleport places for the in-game check

Written into `saearth-places.txt` by the build (the plugin's teleport keys); positions
from the Lock Haven capture, the build's own file is the authority:

| Place | x, y | What to look at |
|---|---|---|
| `kit_poles` | -835.7, -536.9 | a residential street with poles, 9 m from the densest pole cluster |
| `kit_industrial_yard` | -1469.1, -2535.1 | pallets, crates and drums along an industrial building |
| `kit_commercial_back` | 542.8, -146.7 | dumpsters and bags behind the downtown blocks |
| `kit_campus` | -693.8, 342.8 | the kit object nearest the middle of the university buildings (Lock Haven University) |
| `kit_chainlink` | -111.3, 321.4 | stock chain-link pieces along a mapped fence |
| `kit_fence` | 1458.2, -1960.0 | the longest mapped generated fence or wall run |
| `kit_backlots` | from the build | a back-lot fence of the fallback rule |
| `kit_farmyard` | - | not written: no farm-class building in the Lock Haven core; a farm map (or a hand edit of a barn's class) is needed to see bales |

## Open questions for the owner

- The kit switch's default (see below), and whether 1,500 poles (about 150 per km2 of
  built-up ground, a quarter of stock Idlewood's 560) is the density wanted.
- Downtown poles: Lock Haven's downtown may have buried lines; the rule puts poles on
  every fronted street of the listed classes. A preset could leave out the commercial
  street kind.
- (Answered 2026-11-26 night: 1,500 poles is right; none downtown; back-lot fences yes,
  applied above.)

## Default

**The `kit` switch now defaults on** (`BuildOptions.kit = True`, `realterrain.py
--kit/--no-kit` default on), after the builds above: clean offline (zero overlaps, tests,
deterministic), nothing seen in game. Every Lock Haven build from now on carries the kit;
`--no-kit` gives the earlier output. Turn it back off if the in-game check finds a
problem.

Generator version: `GENERATOR_VERSION` (2, `engine/src/saearth/__init__.py`) was not
bumped although the default flip changes the output for the same recipe and data; the
file is shared, so the bump is left to the coordinator.
