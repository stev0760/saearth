# Spike 40: road signs and map edges, follow-up of spike 36

Date: 2026-11-27. Map: Lock Haven. **Offline only**: no game was launched and nothing
was installed in the work copy (other agents had the game). Words used: **measured**
(build output, offline scripts on built files and layers), **read** (gta-reversed as
documentation, the user's own exe and install, read-only), **inferred** (my reasoning),
**untested** (needs the game).

Builds (the spike 36 harness command, `local/spikes/s40/build.sh <label>`, which also
pickles the layers): `s40a` (first pass, 1,236 s), `s40b` (failed: a stopped build's
process kept writing into its folder), `s40c` (the final code of tasks 1 to 5, 1,346 s;
task 6 came later and is in no build).
Scratch scripts in `local/spikes/s40/` (not committed): `paths.py`, `sinks.py`,
`edgeends.py` (path files read back), `turnaudit.py` (turn-rounds against the written
collision), `police.py` (map zones read back), `faces.py` (sign pictures), `exe.py`.

## Result in short

| Task | State | Numbers (Lock Haven) |
|---|---|---|
| 1 Motorway traffic at edge closures | **done offline**, untested in game | c36f: every turn-round hit the median guardrails (4, 11 and 8 probes), one crossed a 7 m gap between two bridge decks; s40c: 3 turn-rounds, 0 probes hit, 0 samples without a surface; the bridge pair's outbound stub (4 links) out of traffic; 0 nodes a car can reach and not leave |
| 2 Speed-limit boards | **done** | 28 boards (s40c) from 34 candidates; faces by region (US rectangle, neutral round), units as tagged |
| 3 Street-name cap | **done** | 300 posts (was 180), 81 left over the cap; most important junctions first, placed before speed boards |
| 4 Stock roadblock models | **not done, not usable** | 4504-4527 live in `seabed.ide`, which the slim base drops; 1662 is a 28 x 34 m composite |
| 5 Police by zone | **done by data, no plugin change** | main town 12.2 km2 in 27 map zones at the city level, the rest at the countryside level (no ambulances or fire engines there: owner to confirm) |
| 6 Names in scripts without a font | **done** (rule and tests) | no effect on Lock Haven (all Latin); not in a build |

## 1. Motorway traffic at the edge closures

### What was wrong (measured)

Spike 34 already cut vehicle paths 70 m inside the edge and joined each cut outbound
carriageway to the nearest inbound one with a one-way link (4 links on Lock Haven).
The path topology was fine: reading `c36f`'s 64 path files back, **0 nodes** have a
lane arriving and none leaving (`sinks.py`). The failure is physical: the link was a
straight 13 m line across the median, and spike 21 puts W-beam guardrails on both
median edges of a narrow motorway median. `turnaudit.py` tests every turn-round piece
against the written collision (the tiles' `terrain.col`, models placed as the IPLs
place them) with segments 0.5 and 1.0 m above the node line and above the ground:

| Site | c36f: probes hit | c36f: no surface under | s40a: hit | s40a: no surface |
|---|---|---|---|---|
| Throughway east (2930, -707) | 4 of 104 | 0 | **0 of 160** | 0 |
| South motorway (-1927, -2930) | 11 of 472 | 0 | **0 of 700** | 0 |
| South interchange links (-2319, -2930) | 8 of 104 | **5 of 26** | 6 of 160 | 4 of 40 |

So cars drove to the end of the carriageway, turned into a guardrail and stopped (the
queue and the drivers out of their cars in `local/shots/c36-best/05_*.png`). At the
third site the two carriageways are one-way motorway links on **two separate bridge
decks** (`osm:way/165215430`, `64719746`): the link crossed a 7 m drop between them.

### How the stock game encodes a dead end (measured, the user's `gta3.img`, read-only)

376 of 30,587 stock vehicle nodes are dead ends (one link). 215 of them are parking
spots (one lane in one direction). 129 are plain two-way roads (1 + 1 lanes); 26 are
one-way. 225 nodes are sinks (a lane arrives, none leaves): 215 parking, 10 others. A
two-way dead end is the stock encoding for "turn round here": the car picks the only
link, which leads back (inferred from `CCarCtrl::PickNextNodeRandomly`, not reversed in
gta-reversed; spike 36 saw two cars reverse heading at a minor-road closure). Ours: 85
+ 33 two-way dead ends, 1 one-way dead end that only leads out, 0 sinks.

### The rules (general, each in data or a constant)

- **Median open at the edge** (`generate/bridges.py`, `StructureStyle.median_edge_open_m`,
  default 90 m, preset key `bridge guardrail median_edge_open=`): no median or drop rail
  on the median side of a divided road within 90 m of the map edge. Median rail on Lock
  Haven 10,053 m -> 9,557 m (-496 m, the four carriageway ends). The bridges file is
  outside my lane; the change is one field, one preset key, eight lines in
  `_guardrails` and one test.
- **The turn-round is a U-turn** (`mapedge._turn_arc`): a half circle from the outbound
  end to the inbound start, bulging along the direction of travel (at most 15 m ahead,
  the block stands 40 m further on), 7 points, instead of two right angles.
- **Never between two bridge decks**: a cut piece on a bridge (`VehicleEdge.bridge`) is
  not joined.
- **No stub without a way back** (`mapedge._prune_sinks`): any vehicle link that leads
  only into a node no car can leave is taken out of the traffic paths, repeated back to
  the last node where traffic can go elsewhere (the road surface stays; two-way dead
  ends stay, cars turn on them). The neutral fallback of a turn onto a two-way road
  (first draft) was dropped: it would cross whatever lies between.
- The trim note is now in the build log's paths line.

On Lock Haven (s40c): 60 vehicle edges cut, **3 turn-round links** (the Throughway east;
the south motorway's main line and its link, both to the inbound main line), **4 stub
links taken out of traffic** (the outbound interchange link on its bridge deck, back to
its diverge), vehicle nodes 5,123. `turnaudit.py` on s40c: Throughway 0 of 160 probes
hit, south motorway 0 of 700, no sample without a surface, nodes 0.0 to 0.7 m over the
ground; the bridge site has no turn-round. `sinks.py`: 0. The perimeter audit is
unchanged: 24,000 of 24,000 probes blocked, 0 m open.

## 2. Speed-limit boards

Generated plates, as the owner approved (no stock speed-limit object or picture,
`docs/research/stock-road-signs.md`). Same machinery as stop, yield and one way.

- **Data**: the way's `maxspeed` tag, read from the cached road data with the other
  sign tags (`roadsignglue.WAY_KEYS`). `roadsigns.speed_limit` keeps the number **in
  the units tagged** ("25 mph" -> 25 mph, "50" -> 50 km/h); anything else ("none",
  "signals", zone codes, several values) gives no board. Values are data (rule 10).
- **Where**: `ahead` (40 m) past a node where traffic enters the way: (a) where the
  limit changes (the road it comes from, the same name else the only one, has another
  tagged limit), first; (b) after a junction with a road of the `after` classes
  (motorway, trunk, primary, secondary, the road's own continuation not counted), as a
  repeater; not within 80 m of the core edge (the traffic ends 70 m inside); no two
  boards of the same limit facing the same way within `gap` (300 m); placed after the
  street names (they share the per-tile cap); capped (`caps speed=80`).
- **Faces** (`roadsign face speed`, `{speed}` and `{unit}` in the label, `|` starts a
  line, a line of digits drawn twice as high): neutral default a white disc with a red
  ring and the number; the North American preset a white rectangle with a black border,
  "SPEED / LIMIT / 25". One model per value (`saers_speed_25mph`), from the face name
  `speed:25mph` (`RoadSignRules.face`). Pictures: `local/spikes/s40/faces/`.
- **Counts** (s40c): 34 candidates, 28 placed (25 mph 11, 35 mph 11, 40 mph 3, 65 mph 2,
  55 mph 1); not placed: 6 no spot off the carriageway, 14 road too short. Before the
  80 m rule (s40a) two 45 mph boards stood 45 m from the edge, past the closure's
  traffic; now the nearest is 133 m from the edge.

## 3. Street-name posts

`caps names=300` in `data/presets/road-signs.txt` (decision 14), `total` raised 700 ->
900 to leave room. Order unchanged: the sum of the two best class ranks at the
junction, so the main and downtown streets come first. s40a: **300 posts** of 397
candidates, 81 over the cap, 16 no spot (s40c the same). No name post was refused for
the per-tile cap.

Building pool: spike 36 logged 10,567 of 13,000 at game init. Road-sign placements went
from 853 (c36f) to 1,241 (s40c), models 176 -> 228; so about 10,950 expected
(inferred, not logged; other agents' changes come on top).

## 4. Stock roadblock barricades (not done)

The ids 4504-4527 of `stock-road-signs.md` are defined in `seabed.ide`, an exterior IDE
the slim base drops: none of them is a model name the build may place
(`stock.kept_model_names`, measured). They are also fixed island barricades 10 to 60 m
long ("ld" low-detail variants among them). The only kept relative, `nt_roadblockCI`
(1662, `multiobj.ide`), is a 28 x 34 x 4 m composite with the film-studio texture
dictionary `ci_studio1`. The current pieces (`helix_barrier`, `Gdyn_barrier17`, boards,
cones, all kept IDEs) stay. Using the island set would mean keeping `seabed.ide` (and
its archive entries) in the slim base: not simple, not done.

## 5. Police by zone

**How the game picks the police vehicle** (read, gta-reversed as documentation, and the
1.0 exe read-only):

- `CTheZones::Update` sets `m_CurrLevel` every 5 s from `GetLevelFromPosition`: the
  first **map zone** (map.zon, type 3) after the built-in `THEMAP` that holds the
  player, else `THEMAP`'s level (countryside).
- `CCarCtrl::ChoosePoliceCarModel` (wanted levels below SWAT/FBI/army) and the other
  callers use `CStreaming::GetDefaultCopCarModel`, which indexes
  `ms_aDefaultCopCarModel` at 0x8A5A8C by the level. Read from the work copy's exe:
  `599, 596, 597, 598, 523` (ranger, LS, SF, LV police cars, the bike); the officers at
  0x8A5AA0: `283, 280, 281, 282, 284` (county sheriff, LS, SF, LV police, bike cop).

So it is data only: **no plugin change**. `generate/policezones.py` reads the zone plan
(the built-up kinds residential, industrial, downtown, campus, with the game's own
smallest-box rule), marks 250 m cells at least 40 % built up, closes one-cell gaps (the
river through town), takes the connected patch holding the most downtown and cuts it
into at most 37 rectangles (coarser cells if needed). `mapextras.write_zone_files`
writes those at level 1 (Los Santos: city police car and officer) first, then the whole
core at level 0 (countryside: the ranger and the sheriff). Before, the whole core was
level 1.

Lock Haven (s40a and s40c the same, `police.py` on the written `map.zon`): main town 12.2 km2 in 27 map
zones, x -2250..3000, y -2250..2000. Inside: Lock Haven, Downtown, the university,
Castanea, Dunnstown, Flemington, the airport and the parks and cemeteries of the town
(the built-up area across the river is one town). Country police: Mill Hall, Lockport,
Draketown, Bald Eagle Township, Boom Island and the rest. 2 other built-up patches (Mill
Hall among them) are left to the ranger.

**Side effects the owner should know (read)**: level 0 is the stock countryside level,
not only a police choice. There, `StreamAmbulanceAndMedic` and
`StreamFireEngineAndFireman` do nothing, so **no ambulance or fire engine comes to an
accident or a fire outside the town boxes** (as in the stock countryside); cab drivers
keep the last city model. If the owner wants rangers in the country but ambulances
everywhere, that needs a plugin hook instead: keep level 1 everywhere in map.zon and
patch `CStreaming::GetDefaultCopCarModel` (0x407C50) and `GetDefaultCopModel`
(0x407C00) to return 599 / 283 when the player is outside the town boxes (the plugin
would read the boxes from `saearth-map.ini`). Not done; the data rule follows the
decision as given.

## 6. Names in a script no bundled font draws (task 6, added by the owner)

The bundled fonts draw Latin (with Greek and Cyrillic in Noto Sans), Arabic, Hebrew,
Devanagari and Thai; a character without a font used to be dropped silently (a CJK
name came out as nothing or a fragment). Rule (`generate/signtext.py`, `sign_name`):
the mapped name when every letter and digit has a glyph; else `name:en`, then
`int_name`, then a `name:<lang>` tag in Latin script (`-Latn` keys first, then any whose
value is Latin letters), then a built-in romanization where one is simple and needs no
new dependency: Hangul (Revised Romanization by syllable arithmetic, no assimilation
rules), hiragana and katakana (Hepburn table, small ya/yu/yo, doubled consonants), and
Georgian (the 2002 national system). Han characters have no simple romanization: the
sign is left off and counted. Applied to:

- name boards on buildings (`generate/signs.py`; the tags of the place record), counted
  in the build log's name-sign line ("names standing in for a script no font draws").
  **Known limit**: the POI fetch keeps only `OSM_TAG_KEYS` (`fetch/pois.py`), which has
  no `name:en`, `int_name` or `name:*`, so today these boards get only the romanization
  or are left off; adding those keys there (another agent's file, tags are filtered on
  parse, so a re-parse of the cache would do) makes the full order work;
- street-name blades and baked exit lines (`generate/roadsigns.py`, the way's `name:*`
  and `int_name` tags now kept by `roadsignglue.extra_tags`), counted in the road-sign
  line;
- real-name shop fronts (`build/glue/shopnames.py`): the scan's candidates carry no
  tags, so only the romanization applies there, else the service's own board (counted
  in the "real-name boards" line).

Lock Haven has only Latin names, so its output should not change (**inferred**, not
measured: the three builds were used before this task; the rule ran in no build). Tests:
`tests/test_signtext_names.py` (order of preference, romanizations, Han left off, the
bundled fonts), `tests/test_shop_names_scripts.py` (shop boards: romanized, Han falls
back to the service board) and a street-name case in `tests/test_road_signs.py`,
invented names.

## 7. Tests

New or changed: `tests/test_mapedge.py` (U-turn shape, no turn-round between decks,
stubs without a way back pruned), `tests/test_bridges.py` (median open near the edge),
`tests/test_road_signs.py` (`maxspeed` parse, change and repeater placement, gap and
cap, the stacked face), `tests/test_policezones.py` (main town at the city level, a far
village not, no town). `python tools/dev.py check` passes: 1,612 passed, 13 skipped.

## 8. The final build

`local/spikes/s40c` (layers `local/spikes/s40/s40c.pkl`, log `s40c.build.txt`), 1,346 s,
no warning. Not installed. Against `c36f` (`outhash.py`, s40a): about 510 files differ,
most of them tiles and textures changed by the other agents' work of the morning
(streetscape, kit, forecourts); mine are `nodes*.dat`, the edge tiles' guardrails,
`roadsigns.*`, `saerdsign.txd`, `data/map.zon`, the places file. Determinism of s40c was
not re-measured (one build of the final code).

## 9. In-game checks wanted

| Check | Place (x y, heading) | What to see |
|---|---|---|
| Throughway east turn-round | 2850 -720, facing east (270) | traffic reaches the end, U-turns across the open median, drives back; no queue |
| South motorway turn-round | -1900 -2900 | the same with the main line and its link |
| South interchange link bridges | -2330 -2880 | no traffic on the outbound link bridge; nothing stuck at its end |
| Speed board | `sign_speed` (places file) | the rectangle reads SPEED LIMIT 25, faces the traffic, not mirrored |
| Speed board on the motorway | -1704.5 -2803.6 (65 mph) and 686.3 -1408.0 | readable at speed |
| Police in town | 2 stars downtown, 142 -155 | the city police car and officer |
| Police in the country | 2 stars at 275 -2960 (woods, south edge) or in Mill Hall | the ranger and the sheriff |
| Ambulance | a wreck outside town | none comes (level 0 side effect) |

## 10. Files

New: `engine/src/saearth/generate/policezones.py`, `engine/tests/test_policezones.py`,
this note. Changed: `generate/mapedge.py` (turn arc, bridge rule, sink pruning, note),
`build/glue/edgeglue.py` (the trim note), `generate/bridges.py` (median open at the
edge), `generate/roadsigns.py` (speed kind, `speed_limit`), `generate/roadsign_rules.py`
(`RoadSignRules.face`), `build/glue/roadsignglue.py` (`maxspeed` tag, face variants,
stacked labels, larger lone numbers), `build/glue/mapextras.py` (map.zon by town),
`build/pipeline.py` (two small additive edits: the trim note and the police note),
`data/presets/road-signs.txt`, `data/presets/ne-us-small-town.txt`, `generate/signtext.py`
(task 6), `generate/signs.py` and `build/glue/shopnames.py` (task 6, small), tests above.
`GENERATOR_VERSION` not bumped (the coordinator's call, as before).
