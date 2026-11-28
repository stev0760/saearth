# Spike 21: bridges and motorways that look right

Date: 2026-11-25 (evening, unattended, muted harness). Lock Haven test map, stock 1.0 US
exe, runtime plugin from `plugin/src/main.cpp` (rebuilt in this spike: `clock` and a
launch mode for `push`).

Result: every road deck now stands on generated structure, built from rules with stock
textures: a concrete barrier parapet along each outer deck edge (outside the lanes), a
fascia down to the deck's underside, a concrete underside instead of road markings seen
from below, piers (one to three columns under a cap beam) that keep clear of every road,
path and railway bed beneath and stand in the river down to the carved bed, abutment
walls at deck ends, steel-girder decks under the railway beds on bridges, sidewalk slabs
with railings where a footway runs along a deck, stock cobra-head lamps on the parapets
of long town bridges, and W-beam guardrails on bridge approaches, high fills and both
edges of the motorway's narrow median. A fault in the road surface was found and fixed
on the way: where one piece was split at a grid line and its neighbour was not, the
shared edge counted as an outer edge, so a parapet stood across the motorway at a deck
end (a car at 29 m/s hit it and flipped) and a verge or retaining face hung from it.

Evidence words as in the other write-ups: **seen** (a picture or the plugin log of a
run named here), **measured** (offline on the build), **inferred** (read, not
watched).

## The owner's words

"We need to fix bridges and highways, make them look more correct as to how they
should. We can borrow San Andreas assets where they fit or procedurally generate this
based on rules. Whatever works." On the river bridge: "bridge feels correct, but it's
still flat with no decoration and no supports".

## Before (seen, run `bridges-before`, the code of this morning)

- Every deck a bare slab: no parapet, no supports, no abutment (`br_river_bank`,
  `br_river_below`, `br_over*_side`). From below, the slab's underside showed the road
  markings: the underside was a copy of the top with its look
  (`br_river_below`, `br_over2_under`).
- Motorway overpasses: about 5 m over the street (spike 14 worked), but the deck sat on
  nothing, and grey triangular faces stood beside the deck ends (`br_over0_side`).
- Motorway: two carriageways, centres 12.8 to 15.7 m apart (median 13.7 m), each
  8.2 m wide, so 4.6 to 7.5 m of grass between the edges, no barrier, no guardrail
  anywhere (`br_median_driver`, `br_mway_shoulder`). Heights of the two carriageways
  differ by up to 2.6 m (median 0.6 m). Measured on the build.
- Rail beds on bridges (a spur over the creek, the covered-bridge spur under the
  motorway): ballast and track strips in the air (`br_rail0_side`, `br_rail1_side`).
- Footways on bridges (the sidewalks of the Woodward Avenue, North Jay Street and
  Jarrett Avenue bridges, mapped as separate ways 6.4 to 6.9 m from the road's centre
  line): not drawn; the path compiler leaves footway bridges out.
- A car pushed (velocity held) at 18 m/s at 30 degrees towards the deck edge drove off
  the motorway overpass and fell (`bd_push`: z 60.3 to 57.8 in 4 s, the ground under it
  52 m); nothing stood at the edge.

The motorway "bridge that was a jank intersection" (spike 14) was checked in game for
the first time: a car drove South Hanna Street under both decks at 14 m/s with four
wheels down and at most 2.4 degrees of roll (`bd_under2`), and traffic passed under
(`br_over2_under`).

## What was built

All general, driven by the road graph, the graded profiles, the railway beds and a
regional style; no place names, no coordinates.

### `saearth.generate.bridges` (new engine module)

`build_structures(graph, grade, meshes, *, style, rail_bridges, rail_beds, right_hand,
guardrails)` runs after `roads.build_road_meshes` on the final ground and returns
`Structures`: per 250 m tile a render mesh (`StructureTile`: looks per face, UVs in
metres) and a separate collision mesh (`CollisionTile`: a surface per face), plus piers,
lamps, counts and notes. Each primitive goes whole to the tile holding its centre, so
nothing is clipped; triangles under 1e-6 m2 are left out (no zero-area collision
faces, spike 13).

- **Parapets** (`_parapet`): along `RoadMeshes.deck_outline` (new: the outer edges of the
  deck surface before tiling, the deck on the left of each segment), chained into
  polylines with mitred offsets. A barrier `height_m` tall and `width_m` wide stands
  outside the edge, so the 8.2 m carriageway keeps its width; its outer face runs down
  to the deck underside (`DECK_DEPTH_M`, 1 m) as the fascia, so nothing hangs lower than
  the slab the headroom solver measured. Inner face and top in the barrier look, outer
  face in concrete. Segments in the 5 m band at the map edge are skipped (no wall
  across a road cut at the edge). Size by road group from the style (motorway 1.07 m,
  main 0.9 m, minor 0.85 m, service and track 0.8 m).
- **Piers** (`_support`): per bridge edge with a profile, `ceil(length / span)` spans
  (span by group: motorway 36 m, main 32 m, rail 28 m, others 26 m). Each ideal pier
  station moves along the deck (up to a third of a span) to the nearest one where the
  whole bent line (deck width plus parapets, every 1 m, a disc of the cap's half width
  plus `clear_m` 1.5 m) misses every obstacle whose surface lies more than 1 m under
  the underside: vehicle roads on their profiles, footpaths on the ground, railway beds
  plus 1 m. Spans still longer than `max_span_m` (45 m) get extra piers where a station
  is clear; what stays too long over ground at least `min_height_m` down becomes a note
  and a `bridge_long_span` finding. A bent is a cap beam (1.4 m wide, 0.9 m deep, the
  deck width) on one column (at least 1.5 m across, a hammerhead) or a row of columns
  every 7 m, octagonal, from 0.5 m under the lowest ground at the foot (the carved river
  bed in water) to the cap. No pier where the underside is under 2 m over the ground.
- **Abutments**: at each deck end where the deck meets a road that is not a bridge, a
  1.2 m wall across the full width from the underside to 0.5 m under the lowest ground,
  when the end stands at least 0.4 m over it.
- **Rail decks** (`_rail_deck`): every railway bed on a bridge inside the map
  (`rail.BedLine.bridge`, via `rail_bridges_from_beds`): a deck 0.35 m wider than the
  bed each side, its top 5 cm under the ballast (colliding as `RAIL`, so a person can
  walk across), riveted plate girder sides 1.4 m deep, a steel parapet each side, piers
  and abutments by the rules above. Deck girders, not through girders: the covered-bridge
  spur passes 3.4 m under the motorway deck.
- **Walkways** (`_walkways`): a footway or cycleway bridge whose points mostly lie within
  4 m of a road deck's parapet is that deck's sidewalk: a slab from the parapet's outer
  face to the footway's outer edge at the deck's height (colliding as `PAVED`), 0.5 m
  deep, a steel railing outside. Any other footbridge is drawn straight between the
  ground at its ends, at least 0.3 m over the ground, with railings both sides. Path
  nodes still leave footway bridges out (unchanged), so pedestrians do not use them.
- **Lamps** (`_lamps`): a stock lamp (named in the style: `lamppost3`, the cobra head the
  props stage uses on main roads) on the parapet top of decks of the lamp groups (main,
  minor) at least 50 m long, every 36 m, sides alternating (a divided carriageway keeps
  them on its outer side, by the traffic side). Written by the spike to `bridges.ipl`.
- **Guardrails** (`_guardrails`, `_rail`): along `RoadMeshes.road_outline` (new: the
  outer edges of the ground road), 0.6 m outside the edge, 0.35 m below to 0.75 m above
  it, drawn on both sides (the stock texture has transparent gaps), colliding with one
  face. Where: within 24 m of a deck end on the same road (motorway, main, minor roads,
  so the rail leads into the parapet); where the ground 3 m out lies 2 m or more below
  the edge (motorway and main roads); and on a divided motorway's edge when the
  opposite carriageway's edge is at most 10 m away (`_Carriageways.median_side`). Never
  where another carriageway lies just outside the edge (a gore at a merge or split, two
  roads side by side: a road surface 0.9 to 1.8 m out within 1.5 m of the height), never
  at the map edge. Gaps up to 8 m are filled, runs under 12 m dropped (approach runs
  kept).
- **Style** (`StructureStyle`, `parse_structure_style`, `load_structure_style`): the
  `bridge` lines of the regional preset (`data/presets/ne-us-small-town.txt`), so another
  region can differ: parapets per group, spans, pier sizes, guardrail rules, lamps,
  and which stock look each role (concrete, barrier, guardrail, steel) uses. The
  building preset parser now skips `bridge` lines (`building_preset.OTHER_ENTRIES`).

### Road surface (`saearth.generate._roadmesh`)

- `RoadMeshes.deck_outline`, `deck_outline_looks`, `road_outline`, `road_outline_looks`
  (level sections).
- **Split shared edges** (`_split_shared`): an edge that one piece split at a grid line
  (pieces near a level crossing are clipped at the terrain grid, spike 19) and its
  neighbour did not was counted as two outer edges. Now an outer edge lying along an
  opposite outer edge (within 2 mm, ends inside its span) is shared, and the long edge
  is shared when the pieces along it cover it. This removed 4 parapets across the
  motorway at deck ends and the verges and retaining faces hung from those joints
  (skirt triangles 1,852 to 1,840).
- **Deck undersides** take the deck-side concrete look with world-metre UVs
  (`_TileBuilder.underside(depth, look)`), not a copy of the road markings.

### Findings (`saearth.generate.analysis.detect_structure_notes`)

`bridge_long_span` (low): one per deck, at its longest span that no pier could break;
the id comes from the deck edge id only. Lock Haven has none: every span over 45 m
found a clear station.

### Spike glue

- `tools/spikes/realterrain.py`: builds the structures after the road meshes
  (`--no-structures` and `--no-guardrails` turn them off), merges each tile's render part
  into the tile model and its collision part into the tile collision (structures before
  buildings, materials in the same order), writes `bridges.ipl` (lamps), adds the
  findings, and prints a `structures:` note in the road line.
- `tools/spikes/texturing.py`: the structure looks join the map TXD (`structure_mesh`
  scales metre UVs by each look's repeat and shades faces by a fixed sun);
  retaining faces and deck sides are drawn from both sides (render only; collision
  unchanged), so a face seen from behind is not see-through.
- `data/textures/stock-looks.txt`: `bridge_concrete` (concretewall22_256),
  `bridge_barrier` (ws_freeway2, a concrete freeway barrier face with its cap),
  `guardrail` (desbar, a double W-beam rail on posts with 1-bit alpha gaps),
  `bridge_steel` (girder2_grey_64HV, a riveted plate girder). Names only; read from the
  user's gta3.img at build time. Chosen from contact sheets of the install
  (`ws_crashbarrier2`, `sfn_crashbar`, `steelgirder_64V` and others tried on paper;
  `steelgirder_64V` was used in a first run and read as a busy dark pattern on the rail
  decks).
- `tools/spikes/bridgeshots.py` (new): the `bridges` and `bridgedrive` shot groups, all
  picked from the layers.
- Plugin: `clock <hour>` (the hour camera shots force from then on) and `push` with a
  negative speed (a launch: the speed is set for 250 ms, then the physics run free).
  The plugin in the work copy is this build.

## Numbers

Lock Haven, measured on the build (`structures:` and road notes of the build log;
`local/spikes/bridges/before.build.txt`, `after.build.txt`):

| What | Count |
|---|---|
| Piers (bents) | 62, under the road decks and the 2 rail decks; 1 or 2 columns each |
| Abutment walls | 46 |
| Parapet | 5,017 m |
| Guardrail | 13,673 m: 2,457 m on bridge approaches, 1,151 m on high fills, 10,057 m on the two edges of the motorway median |
| Rail decks | 2 (a spur over the creek, the covered-bridge spur under the motorway) |
| Walkways | 6 (3 sidewalks along road decks, 3 small footbridges) |
| Bridge lamps | 26 (`lamppost3`) |
| `bridge_long_span` findings | 0 |
| Build time of the structures | 2.5 s |

Cost, before (`bridges-before`, this morning's code) and after (`bridges-after`):

| Measure | Before | After |
|---|---|---|
| Structure triangles | 0 | 28,476 drawn + 22,634 collision in 70 tiles |
| Largest tile model (vertices / faces) | 16,398 / 8,770 (tile 277) | 16,398 / 8,782 (tile 277) |
| Largest tile collision (vertices / faces) | 7,814 / 4,665 (tile 277, 84 kB) | 9,679 / 4,168 (tile 308, 92 kB) |
| Zero-area collision faces left out by the writer | 976 | 992 (16 slivers from the structures, left out like the rest) |
| Skirt (retaining face) triangles | 1,852 | 1,840 |
| Map TXD | 32 textures | 36 textures, 5.8 MB |
| Frame rate, town sweep (fps, wall clock, pictures included) | 91.4 | 87.7 |
| Frame rate, west-east / south-north / low sweeps | 132.3 / 121.2 / 120.5 | 132.2 / 120.0 / 121.6 |
| Frame rate, motorway sweep 12 m up, 1 km (new) | 103.0 (`bridges-before2`) | 105.1 |
| Pools after the shots: colmodel / building / object | 3,867 / 6,873 / 2 | 3,873 / 6,954 / 48 |
| Streaming memory after the shots (of 256 MB) | 88.1 MB | 92.1 MB |

The runs did not take the same shots in the same order (the after run adds the `rail`
group), so the pool and memory figures are indicative; `bridges-before2` (no structures)
ended at 75.9 MB with building 6,954 too. The town sweep difference is within the
run-to-run spread of spikes 16 to 18.

Ride (offline detector of spike 19, every vehicle edge, 1 m stations):

| Measure | Before | After |
|---|---|---|
| Cross-fall over 5% | 0.05% | 0.05% |
| Grade change over 1%/m | 0.32% | 0.32% |
| Twist over 1%/m | 0.29% | 0.29% |
| Edge drop over 0.3 m | 0.31% | 0.30% |
| `rough_road` findings | 92 | 93 |
| All findings | 265 | 266 |

The one new `rough_road` is motorway `osm:way/165215438#0` at (240, -2172): one metre with
a 6.5 m edge drop near a deck end over the railway, where the split-edge fix removed a
verge piece hung from a joint. Cross-fall, grade change and twist are unchanged.

## What was run in game

All unattended and muted through `tools/spikes/run_unattended.py` via `shoot.sh`,
`tasklist` showing no `gta_sa.exe` before each, with the full flags of the owner's
build plus `--shots`. The owner's reports file was checked by md5 before and after
every run: unchanged (`b84764cb...`, 58 report pictures).

| Label | What |
|---|---|
| `bridges-before` | the code of this morning: groups `bridges,bridgedrive,looks` |
| `bridges-a1` | first structures; found the parapet across a deck end (car flipped at 29 m/s) and a guardrail in a gore |
| `bridges-a2` | split-edge fix, gore rule, launch tests, plate girder look, night views (at 22:00 the sky was still sunset; moved to 0:00) |
| `bridges-before2` | the final code with `--no-structures`: before pictures for cameras added after the first run (lamp close-ups, night). It already has the concrete underside, two-sided retaining faces and the split-edge fix |
| `bridges-after` | the final build, groups `bridges,bridgedrive,looks,rail`: the build left installed |

Measured from the runtime logs (`local/spikes/bridges/drives.py`; summaries in
`local/spikes/bridges/drives-*.txt`). Drives steer a Primo (547) along the right lane
through points every 3 m. In the after run player control was on during the drives
(`control 1`): with it off, as in the before run and a2, every drive crawled at about
14 m/s whatever was asked, so the before drives are slower.

| Drive | Before: speed, roll max, samples not on 4 wheels | After: speed, roll max, not on 4 wheels |
|---|---|---|
| Over the river bridge (Woodward Avenue, 372 m) | 14.2 m/s, 3.1 deg, 0% | 20.7 m/s, 4.0 deg, 0% |
| Under the motorway: residential street | 13.9, 3.9, 0% | 18.5, 3.6, 0% |
| Under the motorway: South Hanna Street | 14.1, 2.4, 0% | 18.5, 2.5, 0% |
| Under the motorway: primary road | 14.3, 3.8, 0% | 18.7, 1.9, 0% |
| Over the six motorway overpasses | 14.0 to 14.4, up to 3.2 deg, 0 to 30% | 28.9 to 29.4, up to 4.0 deg, 0% |

Every drive arrived, health 100. The 18 to 30% "not on four wheels" of three overpass
drives before (and in a2) was the slow forced drive lifting off the downgrade after the
deck (body height steady, roll and pitch smooth); at speed with control on, none.

In the first structures run (`bridges-a1`) the motorway drive at 29 m/s hit a parapet
standing across the carriageway at a deck end, flipped, and the player died; another hit
a guardrail standing in the gore of a merging slip road. Both are fixed (split shared
edges; no rail where another carriageway lies just outside the edge) and both drives
pass in a2 and the after run.

**Parapets and guardrails hold a car (seen, launch mode):**

- A car launched at 25 m/s, 30 degrees towards the edge of the motorway overpass over the
  residential street, stopped against the parapet within 7 m, turned along it and stayed
  on the deck (ground under it 59.6 m throughout, `bd_launch`).
- The same into the Woodward Avenue parapet (`bd_launch_river`): stopped after 5 m, on
  the deck.
- At 20 degrees into the median guardrail (`bd_launch_median`): stopped after 7 m on the
  carriageway.
- Before, a car driven at the same deck edge left the deck and fell.
- Line tests from the deck at 0.4, 1 and 2 m hit the parapet's inner and outer faces 4.3
  to 5.3 m out across the edge (`bd_rays`, 16 of 28 rays; the misses run along the deck
  or over the parapet at 2 m).
- Footnote: the forced push (velocity held at 18 m/s for 4 s) still carries the car up and
  over the parapet. Holding the velocity drives a car over any wall, so it is not
  evidence either way.

**Traffic (seen):** cars within 60 m of the crossing points during the drives: the
residential street under the motorway 7 before / 7 after, South Hanna Street 7 / 4, the
primary road 2 / 2 (`cars` lines); cars on and under the decks in the `br_over*`
pictures.

**Trains and level crossings (seen, `rail` group):** a freight passed downtown (8
pictures, `rail_downtown_*`); at all three watched crossings a train came (48 to 56
samples), the arms lowered and none fell (lowest arm z 37.9 to 39.8 m, road level), and
cars were held (stop flags in 14 to 65 samples). As in spike 19.

**Hillside roads:** the offline ride numbers are unchanged (table above). The spike 19
in-game drives were not rerun.

## Seen in game

Pairs in `local/shots/compare-21/` (before left, after right; the before side is
`bridges-before` unless the title says otherwise); single after pictures in
`local/shots/bridges-after/`.

- **River bridge** (Woodward Avenue, 372 m, up to 19 m over the Susquehanna;
  `br_river_bank`, `br_river_side`, `br_river_below`): a row of two-column bents with cap
  beams standing in the river, a concrete fascia and underside. From the deck
  (`br_river_deck`): cream concrete barriers both sides with their cap line, lamps on the
  parapets with their arms over the lanes (`br_lamp_deck`).
- **North Jay Street bridge** (`br_foot1`): bents in the river, the sidewalk slab and its
  steel railing outside the road parapet.
- **Motorway overpasses:**
  - From the road beneath (`br_over2_under`, South Hanna Street; `br_over4_under`): the
    twin decks stand on a bent beside the street and on abutment walls, and the street
    runs between them.
  - From the motorway (`br_over2_top`): the guardrail leads into the parapet at the deck
    end.
  - From the side (`br_over0_side`, `br_over2_side`): abutment walls close the deck ends;
    the grey triangles beside the deck ends are gone.
- **Interchange** (`br_interchange1_air`, before side from `bridges-before2`;
  `br_interchange1_low`): the overpass reads as a bridge from the air; the slip roads are
  unchanged.
- **Median and barriers** (`br_median_driver`, `br_median_air`, `br_mway_shoulder`): a
  W-beam guardrail on posts along both median edges. The gaps between the rails are
  transparent, so the stock 1-bit alpha works in a tile model. `br_sweep_mway_*` runs
  along 1 km of motorway.
- **Merge** (`br_merge_driver`): the slip road now has a guardrail on its left, between it
  and the motorway, ending before the merge.
- **Rail bridges** (`br_rail0_side`, `br_rail1_side`, `_along`): riveted grey plate
  girders under the ballast, steel parapets, piers.
- **Night** (clock 0:00; `night_br_river_deck` and `night_br_river_side` with the before
  side from `bridges-before2`, `night_br_lamp_deck`): the lamp heads are lit; the
  barriers and deck read in the dark.
- No crash, no fault, no missing (white or black) texture in any run.

## Inferred, not seen

- That traffic uses every deck: cars were seen on the motorway overpasses and under
  them, and counted near the decks (`cars` lines); path nodes were not changed by this
  spike (decks and their profiles are as before), so the rest is inferred.
- That walkways and footbridges hold a person on foot: their tops are in the collision
  (tested offline); nobody walked on one in game.
- The lamps' light at night: see below.

## Still wrong or open

- **A lamp pole that seems to reach below the deck** when seen from the side
  (`br_lamp_side`; `bridges-a2/br_foot1`). Seen from the deck, the lamps stand on the
  parapets. The plugin's object log has every logged lamp at the height it was placed
  (`lamppost3` is a breakable object; none moved in a2). Not explained; it may be the
  pole of a lamp on the far parapet seen past the deck. Lamps can be turned off by leaving
  the `bridge lamps` line out of the preset.
- **Motorway shoulders:** the carriageways are still the 8.2 m game minimum, with edge
  lines at the edge and no paved shoulders. Widening them changes `width_m`, which every
  later stage reads (keep-outs, buildings on the road, overlap counts), so it was not done
  here.
- **Gores and merges:** junction fills are plain tarmac with no gore markings or chevrons.
  The merge geometry is unchanged (spike 19's overlap rule).
- **Map edge:** the motorway still runs off the map, with no barrier across it (the
  owner's open choice, `spikes/13`). Parapets and guardrails stop 5 m from the edge.
- **Signs:** no gantries or signs. The slim base archive keeps no generic motorway sign
  set; this needs a decision.
- **Bridge types:** every bridge is a beam bridge. Lock Haven's data has no
  `bridge:structure` tag, so no truss or arch spans were built. Pier spacing is by road
  group, and the deck depth stays the 1 m slab the headroom solver assumes; neither
  grows with the span.
- **Stand-ins:** decks, piers and parapets are not in the long-range stand-ins (decks never
  were), so a bridge vanishes beyond the tile draw distance (299 m).
- **Abutment walls** are as wide as the deck and stand out sideways where the ground falls
  away beside a deck end (`br_over0_side`, left). No wing walls follow the embankment.
- **Culverts** (the five flattened short bridges) have no headwalls; they stay
  `bridge_flattened` findings.
- **Footbridges and sidewalks** are drawn, but pedestrians do not use them (path nodes
  leave footway bridges out, as before).
- **A guardrail between a slip road and its motorway** (`br_merge_driver`) stops a car
  crossing the grass gore before the merge. Real roads often have one there, but it is a
  rule choice.
- **Coverage:** the six motorway overpasses and the river bridge were driven. The other
  decks (main roads, links, service roads) were only looked at in pictures.

## Questions for the owner

1. Lamps on bridges: keep the stock cobra-head lamps on long town bridges (main and minor
   roads over 50 m), or none? Motorway bridges get none (US rural interstates are
   unlit).
2. Median: guardrail on both edges of a median under 10 m (today), a single concrete
   barrier in the middle, or something else? Over 10 m, grass only.
3. Motorway shoulders: widen the carriageways (paved shoulders, edge lines inset),
   knowing it moves every keep-out by a metre or two?
4. Signs and gantries: borrow stock sign models from the user's install where they fit,
   generate plain boards (no real-world marks), or leave them out for now?
5. Bridge type by tag (truss, arch) when the data has `bridge:structure`: build it now, or
   only when a test place needs it?
6. The map edge (spike 13's open question) still decides what the motorway does at the
   edge.
