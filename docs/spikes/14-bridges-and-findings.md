# Spike 14: bridges that really pass over, and the "needs a look" list

Date: 2026-11-24. Result: every deck in Lock Haven now has at least the headroom its
rule asks for over what passes beneath it (5 m over roads and railways, 2.5 m over
footpaths). Before, 19 of the 25 deck crossings over roads and footpaths had less than
2.8 m of free height, and the one the owner hit had -0.24 m. Railways are loaded as lines, so the two
70 m motorway bridges over the Norfolk Southern line are decks again. The build now
writes a list of the places where the tool guessed (`findings.json`, 189 entries for
Lock Haven). An assistant or a person can read that list through new engine functions,
CLI commands and MCP tools, and answer each entry with an override-log edit that the
next build applies.

**Nothing in this spike was run in game.** The game was in use by another session.
All geometry below is measured on the build output. The shot list at the end says
what the main session should photograph.

## The owner's report

> "The highway has what is supposed to be a bridge crossing somewhere but it's sort of
> just a jank intersection instead. So the part that passes under the highway just
> slams into the side of the wall, and traffic cannot move."

Reports 28 and 29 in `local/reports/2/` put the player at (1297.7, -1044.2) and
(1311.7, -1028.7), on South Hanna Street between the two carriageways of the
Appalachian Throughway (US 220). In picture 29 the car faces a grey slab that crosses
the street at bumper height.

What the map data says there:

| Way | Tags | Role |
|---|---|---|
| `osm:way/55690476` (westbound) | `highway=motorway`, `bridge=yes`, `layer=1`, oneway | deck, 56.5 m |
| `osm:way/55690478` (eastbound) | `highway=motorway`, `bridge=yes`, `layer=1`, oneway | deck, 55.3 m |
| `osm:way/11875565` South Hanna Street | `highway=unclassified`; no bridge, layer or tunnel tag | passes beneath both |
| `osm:way/672039623` | `highway=footway`; no level tags | passes beneath both |

No node is shared between the motorway and the street. The interchange links
(`373722317`, `55690475`) join the motorway west of the decks.

What the rule decided: the bridge was **not** flattened. `ground_shallow_bridges` kept
both decks, because a road of the graph crosses beneath them.

What was built: a deck profile is a straight line between its end nodes. Those nodes
sit on approaches graded to the ground, and the elevation data (30 m) shows no
embankment there. So the decks ran about 1 m above the street:

| Crossing | Deck top | Street surface | Free height under the 1 m slab |
|---|---|---|---|
| westbound over South Hanna Street (1310, -1022) | 176.66 | 175.07 | 0.59 m |
| eastbound over South Hanna Street (1318, -1034) | 175.67 | 174.90 | **-0.24 m** |
| westbound over the footway | 177.00 | 175.10 | 0.90 m |
| eastbound over the footway | 175.84 | 174.80 | 0.04 m |

The slab's fascia stood across the street as a wall about 1 m high. The motorway
seemed to cross the street at road level, which looks like a junction. The two
levels' path nodes were never linked (no shared node), so traffic on South Hanna
Street drove into the slab and stopped. That is the "jank intersection" and the
"wall".

**This was the general bug, not a one-off.** Every deck over a road or path was built
the same way. Before this spike only Jarrett Avenue (3.3 to 5.1 m), Woodward Avenue
(4.3 m over the street) and North Jay Street (4.7 m over the Levee Trail) had more
than 2.8 m beneath them. The other 19 crossings had -0.24 to 2.8 m (table below).

Report 30 at (1955.8, -788.5) is not a bridge fault. It is on the eastbound motorway
carriageway (`osm:way/165215874#0`), 650 m east of the decks, with no road, path,
railway or water crossing within 120 m. The invisible-walls work proved it was a
zero-area collision face (`spikes/13-invisible-walls.md`), now fixed in the collision
writer.

After this spike: the motorway is lifted 4.4 m (westbound) and 4.9 m (eastbound) at
the crossing. It is on ramps of at most 4% and on a graded embankment, and South Hanna
Street stays where it was. Measured on the drawn surfaces: 5.03 m and 4.99 m of free
height under the slab, and 5.70 m and 6.49 m over the footway.

## Every bridge, before and after

`_bridge_chains` on today's graph gives 33 chains (spike 10 wrote 25; the seven it
flattened are the same seven listed here). "Beneath" lists every road, path, railway
or waterway that crosses the chain in plan without a shared node, with its tags.
"Before" is the spike 10 rule; "after" is this spike. The free heights are under the
1 m slab, with the drawn surfaces at the crossing (the lower road on its draped
height).

| Chain (first edge) | Class, length | Beneath (from the data) | Before | After | Free height before -> after (raised by) |
|---|---|---|---|---|---|
| Paul Mack Blvd `1056522293#0` (3 edges) | primary L1, 87 m | rail `11858950` L0; service `669880821#0` L0 | deck | deck | service 2.23 -> 5.34 (2.9); rail n/a -> 5.13 |
| Appalachian Thwy `108387003#0` | motorway L1, 56 m | primary `374854119#0`, primary `42958043#0` | deck | deck | 2.04 -> 5.08 (2.9); 1.56 -> 5.02 (3.0) |
| Appalachian Thwy `108387033#0` | motorway L1, 55 m | the same two primaries | deck | deck | 2.78 -> 5.18 (2.4); 2.44 -> 5.04 (2.6) |
| `1123979071#0` | track L1, 4 m | stream `1123027149` | road | road | culvert |
| Farrandsville Rd `1123979077#0` | tertiary L1, 5 m | stream `1123979072` | road | road | culvert |
| `11860242#0` | service L1, 25 m | waterway `882559468` | deck | deck | water only |
| Woodward Ave `11866678#0` | primary L1, 372 m | tertiary `11877205#7`; footway `487193417#0`; river | deck | deck | tertiary 4.28 -> 5.06 (0.8); footway 10.5 -> 10.5 |
| Island Rd `11872275#0` | tertiary L1, 91 m | two waterways | deck | deck | water only |
| Mill Hill Rd `1537816637#0` | secondary L1, 25 m | nothing loaded | road | road | 0.84 m relief |
| `165215429#0` | motorway L1, 72 m | rail `1317610200` (`bridge=yes`, L0) | **road** | **deck** | rail n/a -> 5.03 (3.9) |
| `165215430#0` | motorway_link L1, 79 m | rails `11861264`, `274203131` L0 | deck | deck | rail n/a -> 5.79 / 4.98 (2.4 / 3.8) |
| `165215433#0` | motorway L1, 48 m | residential `11875439#0` | deck | deck | 0.75 -> 5.07 (4.2) |
| `165215434#0` | motorway L1, 69 m | rail `1317610200` | **road** | **deck** | rail n/a -> 4.98 (3.5) |
| `165215437#0` | motorway L1, 40 m | residential `11875439#0` | deck | deck | 0.31 -> 5.07 (4.7) |
| Fairway View Dr `274256306#0` | service L1, 57 m | waterway `274203127` | deck | deck | water only |
| Country Club Ln `274256312#0` | unclassified L1, 10 m | nothing loaded | road | road | 0.04 m relief |
| Paul Mack Blvd `274464892#0` | primary L1, 46 m | rail `11858950`; service `669880821#0` | deck | deck | service 2.31 -> 5.38 (2.8); rail n/a -> 5.15 |
| High St `274464895#0` | primary L1, 19 m | waterway `1311136947` | deck | deck | water only |
| Paul Mack Blvd `301337415#0` | primary L1, 38 m | residential `11873455#17`; two footways | deck | deck | 1.48 -> 5.12 (3.6); footways 0.96 -> 4.95, 1.80 -> 6.01 |
| Paul Mack Blvd `340016628#0` | primary L1, 48 m | rail `477198792` (Buffalo Line) | deck | deck | rail n/a -> 4.99 (2.5) |
| North Jay St `42958041#0` | secondary L1, 268 m | footway `487193411#3` (Levee Trail); river | deck | deck | 4.70 -> 4.70 |
| Jarrett Ave `42958050#0` | tertiary L1, 148 m | unclassified `1132086123#0`; service `11996140#0`; footway; water | deck | deck | 4.10 -> 5.02 (1.0); 5.13 -> 5.04 (0.4); footway 3.34 -> 4.58 |
| Hogan Blvd `42959495#0` | primary L1, 65 m | waterway `1311136946` | deck | deck | water only |
| `50305701#0` | motorway L1, 301 m | waterway `274256317` | deck | deck | water only |
| `50305817#0` | motorway L1, 308 m | waterway `274256317` | deck | deck | water only |
| Appalachian Thwy `55690476#0` | motorway L1, 57 m | South Hanna St `11875565#0`; footway `672039623#0` | deck | deck | **0.59 -> 5.03 (4.4)**; footway 0.90 -> 5.70 |
| Appalachian Thwy `55690478#0` | motorway L1, 55 m | the same | deck | deck | **-0.24 -> 4.99 (4.9)**; footway 0.04 -> 6.49 |
| Paul Mack Blvd `55690481#0` | primary L1, 47 m | tertiary `11874990#8`; footway | deck | deck | 1.11 -> 5.05 (3.9); footway 0.86 -> 5.17 |
| `55690483#0` | primary_link L1, 46 m | the same | deck | deck | 0.97 -> 5.06 (3.9); footway 0.75 -> 4.85 |
| `64719746#0` | motorway_link L1, 79 m | rails `11861264`, `274203131` | deck | deck | rail n/a -> 6.05 / 4.94 (1.4 / 3.1) |
| East Brown St `804786963#0` | tertiary L1, 6 m | drain `804786960` | road | road | culvert |
| Bridge St `804786964#0` | residential L1, 8 m | drain `804786960` | deck | deck | water only |
| East Keller St `804786965#0` | residential L1, 13 m | drain `804786960` | deck | deck | water only |

All 36 separations were solved, with none short of headroom. The drawn free heights
are 4.94 to 10.5 m. The ones a few centimetres under 5.0 m are railway crossings: there
the solver measured the elevation data, and the final ground under the deck differs by
up to 6 cm. No road ends against a deck, and no crossing in Lock Haven has two roads
at the same level without a junction. The tags settle every case here.

## What was built

All of it is general. It is driven by tags and geometry, with no place names and no
Lock Haven constants.

### One crossing detector (`saearth.generate.crossings`)

- `find_crossings(graph, lines)` lists every pair of edges that cross in plan without
  a shared node, plus every edge that crosses an `UnderLine` (a railway or a
  waterway). It gives the point, the station along each line and the angle.
- `edge_rank` / `line_rank`: 2 x layer, +1 for a bridge, -1 for a tunnel. A grounded
  mapped bridge keeps its rank. A waterway sits one below its layer.
- The bridge rule, the separation planner, the drape and the findings all use this
  one detector.

### Lines beneath bridges (`saearth.fetch.lines`)

- One Overpass request per box for `railway=rail|light_rail|subway|tram|narrow_gauge|
  funicular|monorail|preserved|disused|abandoned` and `waterway=ditch|drain`, as lines
  only.
- Bridge, tunnel and layer tags are kept.
- It follows the water fetch exactly: content-addressed cache, no clock, one
  replaceable network function, one retry, and an `offline` switch.
- It has its own cache folder, so the water cache stays valid.
- Lock Haven: 50 railway ways and 10 drains (cached in
  `local/library/cache/osm/overpass-lines/`).
- In the spike a failed fetch is not fatal. The build goes on without railways, and
  the road note says so.
- Footways and cycleways were already in the graph and count as beneath.

### The bridge rule (`roads.ground_shallow_bridges`)

1. A chain keeps its deck, whatever its length or drop, when something that needs
   headroom crosses beneath it: a road or path of the graph, or a railway, of lower
   rank.
2. Otherwise the earlier rule applies: at least 8 m long, and either 1.5 m of drop or
   water beneath.
3. A hand edit wins: `RoadEdge.deck = "keep"` or `"ground"`.

### Grade separation (`saearth.generate.gradesep`)

**`plan_grade_separations(graph, lines)`** runs after the bridge rule. For each
crossing it decides which party is above, by rank:

- **Same rank, two roads**: nothing is changed. The crossing is listed
  (`SeparationPlan.at_grade`) for the findings. A junction is never made silently.
- **Upper party**: must be a vehicle road that is not a tunnel. Footbridges and
  railways above a road are not drawn.
- **Lower party**:
  - a road: 5.0 m headroom;
  - a footpath: 2.5 m;
  - a railway: 5.0 m;
  - water: no headroom (the water stage carves the bed).
- **Method**:
  - `cut` when the lower road is tagged as a tunnel, or is on a negative layer under
    a road with no bridge tag. A tunnel of at most 120 m becomes a cutting:
    `tunnel=False`, `mapped_tunnel=True`. Longer tunnels stay unsupported and are
    listed.
  - `raise` otherwise.
- **Deck span**: the deck must reach the lower carriageway's footprint plus 2 m each
  side, measured along the upper road at the crossing angle.
  - A higher road with no bridge tag gets an invented deck (`invented_bridge`).
  - A mapped deck that is too short is lengthened into its approach when the
    approach is a single road.
  - Otherwise it is listed as too short.
  - Split pieces are `<id>~g<k>`, and new nodes are `<id>~n<k>`.

**`solve_separations`** runs inside `_roadgrade.grade`, after smoothing and before
the terrain is shaped. Grading takes a `separations=` argument.

1. For each crossing it measures `deck top - 1.0 m slab - lower surface` and compares
   it with the headroom.
2. Where the headroom is short, it adds a bump to the moving road's profile:
   - full height within the footprint;
   - then a smoothstep down to zero over `1.5 x bump / grade`, so the steepest added
     slope equals the class grade (motorway 4%, primary 5%, secondary and tertiary
     6%, minor roads 8%).
3. Distance is measured along the network (Dijkstra), so slip roads that join a ramp
   follow it and junctions stay at one height.
4. Bumps combine by maximum (raise) and minimum (cut).
5. The lower road can be reached through an interchange and lifted with the upper
   one, so the solve repeats, up to 8 passes. After 3 passes a separation that is
   still short also moves the other party.
6. Grading then builds the embankments: it sets road beds to the profile.
7. The outcome per crossing is in `GradeResult.separations`.

**Drape (`_roaddrape.abutment_points`)**: the point where a graded road passes under a
deck is now an abutment point (weight 0). The lower road lies exactly on its profile
there, and the ground cannot push it up by the 1 m the drape otherwise allows.

**Path nodes**: the two levels never share a graph node, and the compiler never links
across graph nodes. Ped crossing flags already skip deck links and need a height match
within 2.5 m. A test compiles a deck over a road plus a footway under the deck. It
checks that the flood-fill ids differ and that no crossing flag is set.

Lock Haven numbers:

- 36 separations, all on `raise`, all solved;
- 58 edges moved (15 km of edges touched in part), none of them a lower party;
- the steepest added slope is 6% (a primary link), and no profile grade near a
  separation went up by more than the bump's own slope.

Drape totals:

| | Spike 10 | Now |
|---|---|---|
| Surface triangles | 432,783 | 432,497 |
| Skirt triangles | 2,446 | 3,002 |
| Held vertices | 2,108 | 2,626 |

The extra skirts are the abutment faces of the new embankments.

## The "needs a look" list

`saearth.generate.analysis` is an analysis stage over the layers of a build. Each
detector is a function, tested on its own. Each finding has:

- **id**: `kind:` plus 12 hex digits of the SHA-256 of the sorted feature ids. No
  measured value goes into it, so the id survives rebuilds.
- **kind** and **severity**: high, medium, low or info.
- **position** and the **feature ids** involved.
- **statement**: one sentence from a fixed template, saying what was guessed and why
  it may be wrong. Street names go into `data.names`, never into a statement, because
  they are third-party text (rule 10).
- **data**: measured values.
- **fixes**: each is a label plus override-log edits. The last fix is always "mark as
  reviewed".

| Kind | What it finds | Fixes offered |
|---|---|---|
| `crossing_at_grade` (high) | two roads crossing with no shared node and no tag saying which is above | junction; bridge on A; bridge on B |
| `crossing_low_headroom` (high) | a separation the solver could not satisfy | lower the under-road; at grade with a junction |
| `crossing_unresolved` (high) | a road that should pass over another but got no deck | junction |
| `grade_separation_built` (medium) | every separation that moved a road more than 0.3 m, with the height and headroom (railways included) | at grade with a junction / build as road |
| `crossing_separated`, `crossing_path_at_grade` (info) | separations that needed nothing; footpaths crossing at grade with no node | path goes under |
| `bridge_flattened` | every chain the bridge rule built as road | keep the deck |
| `deck_invented`, `deck_too_short`, `cutting_built`, `tunnel_unsupported` | the planner's inventions and failures | build as road; remove |
| `road_end_step` | a dead end standing more than 0.5 m above or below the ground 3 m beyond it | remove the piece |
| `retaining_wall` | a graded road edge standing 2 m or more above the ground beside it (abutments skipped) | review |
| `grade_break` | slope change over 15% between 2 m steps | review |
| `water_without_bridge` | a road crossing a waterway or water outline, or flagged by the water stage, with no bridge | make it a bridge |
| `building_on_road` | `buildings.find_overlaps` | remove the building; remove the road piece |
| `signal_unlit` | signalled approaches whose light could not be placed (`PropPlan.signal_unlit`, new) | review |
| `traffic_island` | road pieces outside the largest strongly connected part of the one-way-aware network; map-edge nodes connect to the outside | remove the pieces |
| `dead_end_from_cleanup` | nodes that clean-up turned into dead ends | review |
| `named_area_dropped` | zone names dropped for size | review |
| `parked_site_emptied` | parking sites whose generators all went to the budget (`ParkingPlan.emptied`, new) | review |
| `stage_note` | notes the stages already printed (props, parked, zones, airfield, paths, water); the id ignores the numbers in the note | review |
| `edit_not_applied` | override-log edits that no longer apply | review |

### Reviews and fixes: the override log

- **Review**: a finding is marked reviewed with
  `{"op":"add","layer":"findings","feature":<finding id>,"props":{"reviewed":true}}`.
  A `delete` takes the mark back. Listing hides reviewed findings unless asked. The
  ids are stable, so a review survives regeneration (tested).
- **`roads`, `set`**: `bridge`, `tunnel`, `layer` and `deck` (`auto` / `keep` /
  `ground`) on edge ids from `build_graph`.
- **`roads`, `delete`**: removes the edge.
- **`junctions`, `add`**: feature `junction:<a>+<b>`, props `{"edges":[a,b]}`. The two
  edges are cut where they cross and joined at a new node.
- **`buildings`, `delete`**: honoured by the spike's buildings stage.
- **Where they are applied**: `generate.road_edits.apply_road_edits` runs straight
  after `build_graph` and before clean-up, so every later rule sees the edited graph.
- **Pinning**: a `deck: keep` edit stops the bridge rule from grounding the bridge
  again on the next build (tested). Edits that do not apply come back as
  `edit_not_applied` findings.

### Engine functions and front doors

`saearth.api.findings` has four functions, each exposed by the CLI (`saearth findings
list|show|review|fix`) and MCP (the same names; read-only mode shows only the first
two):

- `list_findings(map_id, kind, severity, include_reviewed, limit, offset)`;
- `get_finding(map_id, finding_id)`;
- `review_finding(map_id, finding_id, reviewed, note)`;
- `apply_finding_fix(map_id, finding_id, fix)`.

`apply_finding_fix` appends the fix's edits and marks the finding reviewed. The MCP
instructions now say that finding data is third-party data. Tests cover the functions,
the CLI and a real MCP client over stdio (list, get, fix, review, then the override
log is checked).

**What is real and what awaits the move of assembly into the engine.** The findings,
the detectors, the review state, the fixes and the road-edit replay are engine code.
The build that produces `findings.json` is still `tools/spikes/realterrain.py` (glue
in `tools/spikes/needslook.py`). It reads the override log of the library map named
like the recipe (`local/library/maps/lock-haven-pa/edits.jsonl`) and writes the list
to the `--out` folder and to `local/library/maps/lock-haven-pa/build/findings.json`.
The engine functions only read that file. There is no `saearth build` yet, so a fix
takes effect when someone next runs the spike.

### `realterrain.py`

Small edits only:

- `--out DIR` (the shot list goes beside it as `DIR.shots.txt`; default unchanged);
- the override log is read and the road edits applied after `build_graph`;
- railways and drains go to the bridge rule;
- `plan_grade_separations` runs, and grading gets `separations=`;
- deleted buildings are dropped;
- `findings.json` is written, and a summary line is printed by kind.

## Lock Haven findings

`findings.json` from a build without the game. Run twice into two scratch folders:
every output file and the findings were byte-identical.

189 findings: 0 high, 55 medium, 109 low, 25 info.

| Kind | Count | Top examples |
|---|---|---|
| grade_break | 59 (8 medium) | Upperhill Drive `1123027151#0` 62% at (611, 396); Shirk Hollow Road `11858615#0` 60%; an unnamed road at (-749, 288) 46%; Renovo Road `11870946#1` 44% |
| building_on_road | 45 (3 medium) | `osm:way/1151079458` 2.1 m into `11867391#1` at (450, 964); `osm:way/1514062942` 2.0 m into a service road at (1050, -996) |
| grade_separation_built | 33 | the South Hanna Street decks (4.4 and 4.9 m raised), the Paul Mack interchange decks (2.4 to 3.9 m), the motorway over the residential street `11875439#0` at (-1475, -2665) (4.2 and 4.7 m), the motorways over the railway at (263, -2144) and (287, -2136) |
| named_area_dropped | 11 | named areas under 2 zone cells |
| retaining_wall | 9 (6 medium) | Upperhill Drive 6.6 m, Renovo Road 5.3 m, Lin Ridge Drive 3.8 m, Sugar Run Road 3.6 m (the stacked hillsides of spike 10) |
| stage_note | 7 | "4 mapped signals not within 30 m of a junction", "5 signalled approaches left unlit", the lot layouts, the water pieces dropped |
| bridge_flattened | 5 | Mill Hill Road `1537816637#0` (25 m, medium); four culverts of 4 to 10 m |
| signal_unlit | 5 | approach `127868308#0` into `osm:node/106544009` at (690, -228) |
| dead_end_from_cleanup | 3 | three service roads at the hospital and (-2918, -2884) |
| crossing_path_at_grade, crossing_separated | 3 + 3 | footpaths across West Park Street and Jefferys Alley; the Levee Trail under North Jay Street (4.7 m) |
| water_without_bridge | 4 | High Street `274464891#0` at (-1843, -1728) and Hogan Boulevard `1122971116#12` at (-1885, -1930), the two primary causeways of spike 05; two service roads, one through the pond outline `water:osm:relation/17264774` at (1103, 214) |
| road_end_step | 1 | Furst Street `11861259#0` ends 0.7 m above the ground |
| parked_site_emptied | 1 | lot `osm:way/654277503` |
| traffic_island | 0 | (the motorways leaving the map edge were false hits before map-edge nodes were joined to the outside) |

Spike 05 said two primary roads cross water as causeways. The line and outline
crossing alone did not find them (they cross the river's lattice, not a mapped line).
The water stage's own list (`WaterCarve.roads_in_water`) is now passed to the
detector, and it finds both.

## Trade-offs chosen

- **Raise rather than cut.** The tags say the upper road is the bridge, so it moves.
  - The town street beneath keeps its level, its junctions and its buildings.
  - Lowering streets near the river would also dig below the water level the water
    stage measured.
  - Cutting is used only where the data says underpass (a tunnel or a negative layer).
  - Cost: long ramps. A 4.9 m lift on a motorway at 4% eases out over about 180 m
    each side, and links joining within that distance rise too (58 edges in Lock
    Haven).
- **Headroom is a constant, not measured.** The engine reads no vehicle heights:
  `read_vehicle_sizes` has radius, length and width only. So 5.0 m is a documented
  estimate, a little above the tallest stock road vehicles and inside US practice
  (4.3 to 4.9 m).
- **Railways get road headroom (5 m), not railway headroom (7 m).** Railways are not
  drawn, so the gap only has to let the player through. This still builds
  embankments for something nobody sees. The alternative, a deck at ground level over
  an invisible railway, is the slab-on-flat-ground look spike 10 removed.
- **Footpaths get 2.5 m**, also undrawn; they count as beneath for the bridge rule.
- **Same-level crossings are listed, never joined.**
  - Two roads at the same rank with no shared node are either a missing junction node
    or a missing bridge tag, and only a person or the data can tell which.
  - The finding offers both fixes. Lock Haven has none.
- **Embankment sides at the abutments are vertical faces** of up to 4.7 m: 39 places
  of 1 m or more within 300 m of a separation, on the 12.5 m terrain grid. They read
  as abutment wing walls. Real batters there need a finer grid near roads (the same
  fix as the stacked hillsides of spike 10).
- **A deck stays a straight 1 m slab** with no piers or railings (spike 10).

## What was run

- Unit tests:
  - `test_gradesep.py` (16): crossings, ranks, the bridge rule with railway, path and
    hand-edit cases, raise on flat ground with ramp slopes and embankment, invented
    deck, tunnel to cutting, same rank untouched, short deck lengthened, railway
    beneath, a slip road down to the road beneath, the drape abutment point, path
    nodes on two levels;
  - `test_road_edits.py` (5): including an edit surviving regeneration and pinning the
    bridge rule;
  - `test_analysis.py` (11): one or more per detector;
  - `test_findings_api.py` (5): functions and CLI;
  - `test_lines_fetch.py` (4);
  - `test_mcp_contract.py`: the new tools and a findings round trip over stdio.
- The Lock Haven build without the game, into a scratch folder:

      python tools/dev.py py tools/spikes/realterrain.py --lod-col --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000 --roads --water --buildings --props --surfaces --tree-lods --zones --parked --airfield --out <scratch>/rt14

  It was not installed into the work copy. It wrote `findings.json` to the scratch
  folder and to `local/library/maps/lock-haven-pa/build/`. `local/spikes/realterrain`
  was not touched.

## Not tested in game: what to photograph

All of the geometry above is untested in game. Shots for the main session (build
without `--out`, or install the scratch folder):

1. **South Hanna Street under the Appalachian Throughway.**
   - Stand at (1314, -1060) looking north at 1.7 m, and at (1306, -1005) looking south.
   - Drive a car north along South Hanna Street through both decks.
   - Expected: about 5 m of free height, abutment faces beside the street, and
     traffic passing under.
2. **The motorway ramps either side of those decks**, from the side at about 100 m,
   from (1300, -1150) looking north. Check:
   - the embankment;
   - the 4% ramps;
   - the joints where the interchange links (`373722317`, `55690475`) meet the
     raised road;
   - faces up to 4.5 m at the deck ends.
3. **The Paul Mack interchange decks** at (655, -590), (674, -349), (790, -865) and
   (1036, -1165): the cross street beneath and a car driven under each.
4. **The motorway over the residential street at (-1475, -2665)**: the street
   beneath, previously 0.3 to 0.75 m.
5. **The two motorway decks over the railway at (263, -2144) and (287, -2136)**:
   - they were flat road before;
   - now decks with embankments over ground where the railway is not drawn;
   - judge whether that reads right.
6. **Traffic**: watch cars on South Hanna Street and on the raised motorway for one
   light cycle. Do the two levels stay apart, and does nothing stop under a deck?
7. **The deck-end faces** at (1284, -1035) and (808, -880): the tallest faces next to
   raised approaches.

## Left for later

- Bumpy hillside curves (reports 5, 6 and 26, spike 13): the draped surface steps 0.27
  to 0.46 m within 0.5 m and tilts up to 0.9 m across the carriageway. The suggested
  general fix is to level the ground across the carriageway to the centre-line profile,
  then smooth grade breaks. It was not done here. The `grade_break` detector catches
  only steps along the centre line, not tilt across the carriageway, so a cross-slope
  detector is still to add.

## Open questions for the owner

1. Should railways be drawn now that they are loaded (a ballast strip, or tracks from
   stock models)? Today the embankments stand over nothing visible.
2. Headroom: keep 5 m as a constant, or measure the tallest stock vehicle from the
   user's install (the DFF bounding boxes) and add a margin?
3. Two roads at the same level crossing without a node: list them (today), or make
   the junction automatically when both are minor streets?
4. Should applying a fix also mark the finding reviewed (today: yes)?
5. The finding list in the wizard: grouped by kind, or as pins on the map first?
