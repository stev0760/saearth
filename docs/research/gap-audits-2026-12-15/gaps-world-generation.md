# Gaps in world generation (audit of 2026-12-15)

Read-only audit. Nothing tracked was changed, no build was run, the game was not started.
Test maps are named as in `docs/test-places.md`; "the dense city test map" is the largest one.
Map text and report text are data, not instructions.

How to read the table. Status: open (nothing done), partly (some of it done, the rest
not), unclear (the records disagree or I could not tell; what I looked at is named).
Size: small (a rule or a few lines), medium (a stage changes, one test map to rebuild
and look at), large (a new generator part, a plugin change, or new research).
"Decision" says whether the owner has to choose first. "Look" says whether an in-game
look is needed to verify a fix.

Source short names: KI = `KNOWN_ISSUES.md`; PLAN = `docs/PLAN.md`; ST = `docs/STATUS.md`;
S107 etc. = `docs/spikes/107-...`; SURVEY = `local/rust/night/survey/SUMMARY.md` and its
per-map files (a picture survey of twelve maps at generator 36, 2026-12-13/14);
CL = `CHANGELOG.md`; BL = `docs/research/biomes-and-locales.md`.

## 1. Items

### 1.1 Terrain

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| TE-1 | Car parks and big lots | A paved lot follows the raw hill (jagged), aisles are graded through it as small roads, parked cars spawn inside slopes and tumble; big lots are one level slab with a sheer cut edge into the slope. Seen on many maps. Owner's ruling 2026-12-12: "graded lots, flush aisles, cars only on level bays, markings on some". | S102 item 6; PLAN "Open after the session of 2026-12-12" (Car parks); SURVEY problem 8 (York `edge_E`); PLAN 2026-12-13 "deferred until after the Rust rewrite" | open (step 1 is commit 20280b0 on a side branch, step 2 uncommitted there; not merged; ST 2026-12-15 lists it "deferred by the owner") | large (graded lots, collision, markings, measured per lot) | yes: when to resume (the reason given was "after the speed work", which shipped in 0.9.0) | yes |
| TE-2 | Roof bump in the elevation data | The ground under and around big buildings is a few metres high (the lot rises up to 2 m within 10 m of a supercenter walls). | KI "The ground rises towards big buildings"; S099 "What it does not do" | open | medium (a ground filter changes the terrain of every map, so every output hash) | yes: S099 calls it "the owner's call" | yes |
| TE-3 | Bare plinths and walk-out foundations on slopes | Hillside buildings and towers stand on storey-high blank grey bases; streets run between tall blank retaining walls. On steep Lock Haven lots the concrete is several metres ("grey wedge"). | SURVEY problem 8 (Astoria `tall1`, dense city `road_residential`); S100 "In game with the rules" (owner "will judge" the concrete foundations on US maps) | partly (generator 34 limits the walk-out to one storey; the bases remain) | medium | yes: does he accept concrete foundations on the US maps? | yes |
| TE-4 | Steep ground in dense cities | Grading moves ground up to 42 m, 1,529 rough-road findings, 674 junction steps, 8,438 findings in all on the first dense test. Mounds thrown up between stacked decks, wedges at abutments. | PLAN "Dense city test" (build half and game half, reports 147 to 163); KI "Big, dense cities are experimental" | unclear (every later map built clean; SURVEY lists "multi-level flyovers" among what looks good at generator 36; no later look at the mounds) | large | no | yes |
| TE-5 | World larger than 6 x 6 km | Not available; owner wants it "as an experiment, later", no scale shrinking, only by extending the engine's world grids in the plugin after research. | ST "Owner's play-test of 2026-11-27 afternoon"; PLAN "Parked", Tool ("research first") | open | large | yes: when | yes |

### 1.2 Water and coasts

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| WA-1 | Stock water limits (301 quads, 1,021 corners) against long diagonal channels | A long diagonal creek needs about 500 quads against the limit; the rule keeps the best reaches as water and draws the rest as stony bed, so a creek alternates water and dark bed along its length. Options: a wider handover (all bed, no water) or a water-limit plugin (all water). | S110 "What still looks wrong or is left" | open | large (plugin) or small (a constant) | yes: which of the two | yes |
| WA-2 | Creek joins, mouths, perched reaches, trenches | Grass strip and cyan slivers where a dry reach meets water; the broad river's shore at a creek mouth is stepped; ground beside a channel sits under its reach level (a dry flat at York); deep trenches where a reach runs down a slope; the channel reads as a zigzag from far off at York. | S110 "What still looks wrong, and what was not checked" (third list); S111 items 6, 7 | open (the owner on generator 39: "the dry creek beds are OK - not sure a better way to deal with this yet") | medium (a reach-splitting rule needs quads the maps do not have) | no | yes |
| WA-3 | Dry creek beds from the air and on the pause map | Black smears 20 to 40 m wide from the air (generator 38), stepped edge of look beside the shore. Generator 39 changed the beds to a stony look and ground-class beds on the radar. | S111 items 2, 3, 8; S110 follow-up; CL 0.9.0 | partly (changed at generator 39; seen in stills by the assistant, played only on Bellefonte by the owner) | small | no | yes |
| WA-4 | Channels drawn beyond 300 m | Beyond the tiles' draw distance a channel is not shown as water (the stand-in is plain terrain). Generator 39 says streams "stay in view from far off"; York from far still zigzags. | S110 (second follow-up); CL 0.9.0 | partly | medium (a line in the stand-in picture) | no | yes |
| WA-5 | Wading, driving across a channel or along a bed | Only tested by the assistant with forced movement; a car driven by a person, whether an engine dies in channel water, and the generator 39 collision were not checked by anyone. | S111 "Not verified"; S110 "The owner in game" | unclear (unverified) | small | no | yes |
| WA-6 | Quays and walled city channels | City river channels have earth banks and patchy water where the city has walled quays (Cork). Quays are "closed" with narrow streets. | SURVEY problem 1 (Cork `water_bank_far`); PLAN "Parked" ("Quays and road tunnels ... BL-13"); S108 section 3 ("Cork not checked") | open | large | yes: whether quays are ever in scope | yes |
| WA-7 | Water and ponds with odd shapes | Ponds with odd islands (a Pennsylvania dev-library town, A); irregular mapped outlines with grass islands at a mouth; a channel left out for the limits was a rectangle of grey gravel (generator 38; generator 39 says it is a stony bed). | SURVEY problem 1; S111 item 5; S110 | unclear (not looked at again after generator 39 on a Pennsylvania dev-library town A) | small | no | yes |
| WA-8 | Dams, weirs, docks, quays, jetties, boat rental, bandstands, amphitheatres | Two water levels meet at a mapped weir but no dam is drawn and the upper water ends in the air; the others are not read. | PLAN "Water (owner, 2026-12-12)"; `docs/research/water-life.md` | open (design note only) | large | yes: staged plan, first step proposed there | yes |
| WA-9 | Boats with people riding, boat races | Stock boats run on water-flagged path nodes; the path writer can write them, no stage makes them. | PLAN "Candidate: life on the water, and boat races" | open | large | yes | yes |
| WA-10 | Boats and slipways, unverified | Boats stand only on built water at least 1 m deep and slipways dip into it (generator 35), never seen in game by the owner. A slipway into a water body the build later drops keeps its lowered ramp. | PLAN "Open after the session of 2026-12-12" (Boats and slipways) | partly | small | no | yes |
| WA-11 | Sea quads crowd out inland water | On a long shore the sea can take the whole quad budget and lakes are dropped (offline, Astoria). | PLAN Coasts CO-8 | open | medium | yes: limits are the game's | no |
| WA-12 | Open sea far out reads olive (also a map-edge item) | Past the box a band near the horizon is the ring's lowered ground, not sea; the game draws a limited number of ocean blocks (70). | PLAN Coasts CO-10 | open | medium (plugin count or a water colour on the ring) | yes | yes |
| WA-13 | Riverside promenade carries hidden spill | At Cochem a promenade lies 6.7 m above the water with spill under it; reads as a bank. | S108 "Left over" | open (looked at no further) | small | no | yes |

### 1.3 Roads

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| RO-1 | Buildings in the street | Every street with traffic is drawn at least 8.2 m wide (the game's lanes are 5.4 m apart) so in old streets the drawn road eats the plots. Measured (S112): Bellefonte 79 sites, Lock Haven 51, Cochem 1,147, the dense city test map 3,512; three quarters of Cochem's sites have under 8.2 m wall to wall; no sideways shift helps there. Traffic spawns through these buildings or stops: cars stand half inside a wall and hold up the cars behind (KI "Traffic struggles in narrow streets", the same cause). Owner: "There must be a middle ground somewhere"; deleting buildings and one-way conversion are rejected. Nothing was changed. | S112 section 2 and "Not done, and open"; PLAN "Generator 40 and what the owner wants next"; KI | open | large (narrower lanes through the plugin is "its own later experiment"; shifting the road up to 1 m and clipping the building is the other idea) | yes: which middle ground | yes |
| RO-2 | Interchanges and stacked roads on dense cities | KI says they "come out broken"; the owner's first dense test: barriers across the carriageway, a road ending at a wall, a street into a rail embankment, mounds under decks, a very long building across a highway. Barrier and rail ends are fixed by rule (PT-1); the rail underpass finding exists. The picture survey at generator 36 found no road that stops mid-street and praises the dense city flyovers. | KI; PLAN "Dense city test"; SURVEY "Not seen" and the dense city note "What looks good" | unclear (partly improved; no look at the 2026-11-28 report places since) | large | no | yes |
| RO-3 | Two-way roads with more than one lane each way | The path compiler writes every two-way road as 1 + 1 (Cork 347 roads, 10.4 km, 136 of them 2 + 2; Lock Haven 12 roads). A 2 + 2 link needs about 19 m of drawn road. The test (BL-9f) was never run. | PLAN BL-9f; `docs/research/path-nodes-format.md` open test 4 | open (planned, not started) | large | no | yes |
| RO-4 | Road tunnels | A mapped road tunnel is left out (finding `tunnel_unsupported`, "the roads at its portals end there") or built as an open cutting (`cutting_built`). Railway tunnels are done. | `engine/src/saearth/generate/analysis.py`; PLAN "Parked" ("Quays and road tunnels"); KI "Road tunnels ... are weak" | open | large (`docs/research/stock-tunnels.md` is the research) | yes: in scope or not | yes |
| RO-5 | Roads only a commercial source has | Roads in Overture with no OSM id (TomTom-only) are left out. | PLAN "Next world-generation job", question 4 | open | small | yes | no |
| RO-6 | Highway-speed rule numbers | 150 m before a level junction and 45 degrees; the second goes past the wording the owner agreed. | PLAN "Decisions waiting" (2026-12-05) | open (built; the choice stands unanswered) | small | yes | no |
| RO-7 | Pass-through node joining | `merge_pass_through` (BL-9c) is used by no build. | PLAN "Decisions waiting"; BL-9c | open | small | yes | no |
| RO-8 | Rough road, junction step and road-end step findings | The build lists them (`rough_road`, `grade_break`, `junction_step`, `road_end_step`, `road_grade_extreme`, `road_grade_capped`) and leaves them; counts on towns after generator 36 not recorded here. | `api/findings.py` KIND_TITLES; PLAN dense-city table | unclear (no count after generator 36 in the records I read) | medium | no | no |

### 1.4 Junctions

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| JU-1 | Cars cut corners and stop on the sign post or curb | At junctions of narrow streets a turning car crosses the corner, hits the street-name post or the curb and stands (usually under half a minute, sometimes with a queue). Corners have no radius; the path starts the turn 4 to 5 m short where a crosswalk is mapped; the post stands 0.85 m behind the curbs. After generator 40 one of two watched junctions had 0 cars standing 30 s, the other 10 (three watches are too few). | S112 section 3 "Traffic: not cured" and "Not done, and open"; KI; PLAN "Generator 40 ..." | open | medium | yes: the owner "does not know if he wants to work on that yet"; candidates: name signs further back or knock-over, a corner radius, car paths through crosswalk nodes as one link | yes |
| JU-2 | Crowded junctions come out mangled | Traffic lights where no traffic can pass, sidewalks that wind around each other, zigzag guardrails where roads, a bridge, footpaths and a plaza meet; many on big dense maps. Owner: "I don't know if the generator will be able to fix them". | KI; PLAN PT-1 (report 182) | open | large | no (he tagged it known) | yes |
| JU-3 | Grass patch where a wide sidewalk meets a narrow one at a corner | The wide slab ends square and leaves a small patch of grass in the angle. (Generator 40 fixed the widths; the patch stays.) | S112 section 3; KI | open | small | no | yes |
| JU-4 | Sidewalk over the end of a level crossing; curbs under 0.3 m | A sidewalk still lies over the end of the track at a level crossing; curbs shallower than 0.3 m into a carriageway are below what the scan counts. The merged road outline (candidate fix 2) was not made. | S112 section 3 | open | small | no | yes |
| JU-5 | Name signs lost | "Where 20 name signs on one test map went" is named as open. | PLAN "Generator 40 ..." | open | small | no | no |
| JU-6 | Curb fix not run in game on three maps | Cochem, Lock Haven and the dense city test map were built and measured, not run in game (only Bellefonte was). | S112 "Not done, and open"; PLAN | partly | small | no | yes |
| JU-7 | Queue at one timed four-way | PLAN "Parked" lists "the queue at one timed four-way"; spike 62 found junction A on Lock Haven "flows". Stop-junction timing (spike 45) was done offline only. | PLAN "Parked"; S045, S062 | unclear (no look at which junction) | small | no | yes |

### 1.5 Bridges

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| BR-1 | Long bridges over water are flat | The 2.1 km Astoria bridge is a flat causeway at water level (the real one climbs to about 60 m in a truss over the shipping channel); long OSM bridges over navigable water get the land ends' level. | PLAN Coasts CO-6; SURVEY problem 8 | open | large | no | yes |
| BR-2 | Footbridges and stairs mapped as bridges carried flat | Thin slab across a steep hillside street at head height; a long deck hung high across a cutting, unsupported (Astoria). | SURVEY Astoria findings 2 | open | medium | no | yes |
| BR-3 | Bridge edges without a parapet | Where two decks run close side by side or overlap at slightly different heights. | KI | open | small | no | yes |
| BR-4 | Spiral ramp of the Astoria bridge not driven | The test tool's forced speed cannot follow it. | PLAN CO-7 | open | small | no | yes |
| BR-5 | Rail bridges as buildings | Bridge-structure buildings are left out only where a road bridge runs through them; rail bridges were "not tested for". | PLAN (Found 2026-12-01 on Astoria) | unclear (nothing later found) | small | no | no |

### 1.6 Railways

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| RA-1 | Railway faults the build lists | `rail_derail_risk`, `rail_tight_curve`, `rail_turn_in_view`, `rail_line_dead_end`, `rail_line_gap`, `rail_fragment_not_drawn`, `rail_track_file_invalid`, `rail_bridge_low`, `rail_building_on_bed`. The build reports them; none of the records says how often they occur on the test maps. | `api/findings.py` | unclear (no counts) | small to medium | no | yes |
| RA-2 | Road against a rail embankment | A street ran straight into a rail embankment where the real road passes under it; the finding `rail_underpass_cut` and the stage now exist. | PLAN "Dense city test" (146, 162); `api/findings.py` | unclear (the stage exists; reports 146 and 162 not looked at again) | small | no | yes |

### 1.7 Traffic and pedestrian paths

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| TR-2 | Streets and paths in tight alleys | The owner played generator 39: "small faults with streets and paths in tight alleys ... not a big deal"; his reports are to come, nothing recorded about where. | ST "State on 2026-12-15" | unclear (reports pending) | unknown | no | yes |
| TR-3 | Left-hand traffic, untried cases | Police road blocks, a long drive by a person and kerbside parking on the left not tried; Project2DFX draws far car lights on the right; Kenya, Tanzania, Uganda, Malta, Cyprus left-hand are unseen. | KI; PLAN BL-9a; spike 98 | open | medium | no | yes |
| TR-4 | Traffic speed setting | A map setting that scales traffic speed (one plugin hook) was proposed, not built. | PLAN PT-2 | open | small | yes | yes |
| TR-5 | Ped and traffic paths along stream beds | Not checked. | S111 "Not verified" | unclear | small | no | yes |

### 1.8 Buildings and their looks

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| BU-1 | Teleport places (F6/F7) on bad spots | On every map: facing a wall, camera inside the player, on a river or sea bed, swimming, "no ground found", a white screen, wedged between walls, the hospital between fuel pumps. Needs a rule that stands the player in the open, facing the thing. | SURVEY problem 3; S107 item 3 | open (no commit since the survey touches it) | medium | no | yes |
| BU-2 | Downtown and big-city look | Town centers read as flat-faced blocks with even window grids and few ground-floor shopfronts; the dense city has "no downtown or tower class" and tall buildings share one look. | SURVEY problem 7, Lock Haven finding 2; PLAN "Dense city test" (point 5, reports 155 to 158); KI "Landmarks are plain" | open | large | no | yes |
| BU-3 | Huge windowless slabs | Large industrial and institutional buildings are blank slabs (York, Cochem, a Pennsylvania dev-library town B, Kiruna airport). | SURVEY problem 7 | open | medium | no | yes |
| BU-4 | Stadiums, malls and landmarks | Stadiums are solid blocks; shopping centers are ordinary buildings in non-US looks; a stadium and its landmark cannot be re-shaped by a rule. A custom model path exists (decision 0017). | KI; PLAN candidate "landmark remodels" | partly (US looks have `bigbox` and `plaza`; custom models since 0.8.7) | large | no | yes |
| BU-5 | Shopping-center class in other locales | Only the four US presets have it; British Isles, central Europe, Nordic, Mediterranean, post-Soviet, southern Africa not. | PLAN "Candidate: a look for shopping centres" (owner 2026-12-06) | open | medium per locale | yes: order | yes |
| BU-6 | Big-store details | No garden center, cart corrals, pickup canopy; one outline one height; a store and its wing mapped as one; the covered walk roof reads striped from above; SubUrban and Didier Sachs signs not seen in game. | S099 "What it does not do" | open | small to medium | no | yes |
| BU-7 | L-shaped houses get a flat roof | In a town of ranch houses that is half of them. | KI | open | medium | no | yes |
| BU-8 | British and Irish terraces | Houses of different depth step their ridges up to 1.6 m; a row of small houses with outlines that do not quite touch keeps a gable each; 222 thin-majority roofs turn too. | KI; PLAN BL-15 | open | medium | no | yes |
| BU-9 | Mediterranean look gaps | No balconies, awnings, pergolas or domes; the white island town (Cycladic) looks like the mainland; Greek building names are not read; seen on one town. | S096 "What it does not do yet" | open | medium | no | yes |
| BU-10 | Southern and East African looks gaps | No Cape Dutch gable, iron lacework, boundary walls, shacks, round thatched houses, compound fences, painted shop fronts; large footprints stay flat-roofed; seen on two towns and one town. | S097, S098 | open | medium | no | yes |
| BU-11 | Sparse map data | A town with 1,585 buildings and hardly a house (Graaff-Reinet; township open ground) comes out bare. A rule that puts houses on residential land that has none mapped would help every sparsely mapped place. | PLAN "Decisions waiting"; S097 | open | large | yes: nothing planned | yes |
| BU-12 | Typing of a large village building | A 441 m2 building in a mountain village is typed a four-storey apartment block (it is more likely the old school or a mansion); no stone ground floor under plaster, no slate roofs. | S100 "Still tall"; PLAN Georgitsi list | open | small | no | yes |
| BU-13 | Name boards and fronts | A business spelled two ways gets two boards; boards 3 cm off a stock wall (z-fighting not checked); a shop sign on a hillside can end on the roof; some brand boards missing (Ammu-Nation on York, gyms on two maps); fuel stations get no sign when the lot has no room. | PLAN "Open after the session of 2026-12-12"; KI; SURVEY problem 10 | open | small | no | yes |
| BU-14 | Shop doors still on the old door finder | The candidate scan uses street fronts only; safe houses, forecourts and stock spray sets still use the older finder; one late change (room in front of a car-park door) has no test. | PLAN "Open after ..." (Shop doors) | open | small | no | yes |
| BU-15 | Kit items on doors | Hay bales in front of a shop door and a gym door (Nafplio); seen once. | SURVEY problem 9 | open | small (keep kit clear of door fronts) | no | yes |
| BU-16 | Cemeteries | Gravestones only: no wall, fence or gate where none is mapped, no larger tombs, mapped single graves not fetched; on slopes the plot model rarely fits; the pool guard thins gravestones first (a change nobody asked for). Not built into a look anyone saw. | S103; PLAN "Open after ..." (Cemeteries) | open | small | yes: the guard order | yes |
| BU-17 | Custom models | Doors, door walks, stairs and collision not walked in game; the build log gives the floor in map heights, the check in game heights; 8 ground triangles on each side differ outside the outlines; export box at most 1 km; no isolated test with a modder's agent on the released tool. | PLAN "Custom models (decision 0017)" | open | medium | no | yes |
| BU-18 | Dropped buildings | The build drops buildings it cannot read or that lie on a road or in water, each a finding (7 % on the dense test, 2,076); how many are real losses on small cities and northern maps is "open from play tests". | PLAN "Parked" (dropped-building counts); `building_dropped` | unclear | medium | no | no |
| BU-19 | Garages look plain (cross-area: safe houses) | Built garages are tinted concrete with a flat roof, not the house's walls and roof (safe houses are another agent's area; named here because the look is a building look). | KI; PLAN night of 2026-12-02 | open | medium | no | yes |

### 1.9 Sidewalks and street furniture

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| SF-1 | Street furniture thinned hard on dense maps | Budgets sized for towns: the dense test kept 7,000 of about 20,800 props (lamps 5,376 to 1,118, bins 905 to 55, hydrants 631 to 45), 450 of about 9,200 parked cars, 380 of 6,798 name boards; the 7,000 budget is still in `props.py`. | PLAN "Dense city test" table; KI; `generate/props.py:617` | open | medium (depends on pool limits and frame rate) | yes: how far to raise | yes (benchmark) |
| SF-2 | Power lines (also the far view: the stock pylon pops in at 299 m and has no stand-in) | Transmission towers appear at about 300 m, substations sparse and never pictured, a street wire can pass through a single tree; 249 spans not strung through tree masses. | KI; S076 "Not done" | open | medium | no | yes |
| SF-3 | Poles, signs and kit are American everywhere | North American wooden poles in Greek, German and Swedish towns; cars, people and street furniture are the game's American mix everywhere. | SURVEY problem 6; KI; BL-20 | open | large | yes (BL-20) | yes |
| SF-4 | Yard objects for the desert style | Not built. | PLAN "Parked" | open | small | no | yes |
| SF-5 | Fuel stations | Some get no sign or nothing at all when the lot has no room or a building stands between the station and the street; default fuel sign look still the owner's pick. | KI; PLAN "Queue" (fuel stations) | partly | small | yes: default sign | yes |

### 1.10 Signs

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| SG-1 | Road signs per locale | A plain European set in the European regions and American elsewhere; Irish yellow diamonds and British warning triangles not built; the speed unit per locale not clearly per locale. | KI; PLAN BL-15 ("Still to come"); BL "What a locale changes today" | partly | medium | yes: splitting a locale for signs | yes |
| SG-2 | Road-marking colors per locale | `us` and `white` only; Irish yellow edge lines and other locales' styles later; Norway and Finland drawn white though theirs are yellow. | BL-19; KI | partly | small | yes (Norway, Finland) | yes |
| SG-3 | Fonts for scripts the game cannot draw | Names in CJK, Ethiopic, Khmer, Lao, Myanmar and several Indic scripts are written in Latin letters or left out; zone names lose ø, æ and ß ("Tromsø" shows "Troms"); apostrophes in zone names were lost in the Cork reports. | BL-12; KI; PLAN (Biome and locale sessions, zone-name fold) | open | large | yes: the zone-name fold table (it changes Latin names on every map) | no |
| SG-5 | Dead-end sign that does not come back | After a car hit three posts and the area streamed out, the name post and stop sign stood again but the dead-end sign did not (0.8 m off). Listed in PLAN "Parked" as "a dead-end sign that returns out of place". | S062 "Knock-over signs"; PLAN "Parked" | unclear (no later note, no commit found by search for "dead-end") | small | no | yes |

### 1.11 Vegetation and forest

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| VE-1 | Forest is one tall tree type with no undergrowth | Dense, evenly spaced trunks with flat leaf cards; generated fir and pine look alike; leafy trees in subarctic Kiruna. | SURVEY Lock Haven finding 5, problem 6; S100 | open | medium | no | yes |
| VE-2 | Plants from the wrong region | American cacti and Joshua trees in the Karoo; no palms in the street props; no olive groves or plane tree; desert scrub hills without bushes; green far trees on the desert map. | SURVEY problem 6; S096; PLAN BL-11 and "Parked" | open | medium | no | yes |
| VE-3 | Trees not solid | KI still says trees added from land cover have no collision away from roads. The 30 m rule was removed in code on 2026-12-12 and is in 0.8.7. Not seen by the owner; the frame-rate benchmark before and after was never run (the rural test map goes from about 35,000 to about 188,000 trunk boxes). | KI; S102 item 2; PLAN "Open after ..." (Trees) | partly (closed in code; verification and KI entry owed) | small | no | yes |
| VE-4 | Far tree crowns | Far crowns are about 40 levels darker than near canopy; the hand-over from cards to blobs at 360 m shows; far crowns "seen close from the air". | S027 end; PLAN "Parked" | open | small | no | yes |
| VE-5 | Wooded-edge keeps; flat or open edges | The thicket edge is the owner's keep; flat and open places "are untested". | ST (owner's verdict in play) | unclear | small | yes | yes |

### 1.12 Farmland and land cover

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| FA-1 | Vineyards and farmyards not fetched | `landuse=vineyard` and `landuse=farmyard` are not in the props query; no vineyards on a wine river (Cochem). | S057 "Limits and open points"; SURVEY problem 6 | open | medium (changes cache keys) | no | yes |
| FA-2 | Crop rows and corn | Crop rows run north-south on every field (needs per-field UVs); CORNFIELD plants unseen; fence picture may read sideways. | S057 section 7 | open | medium | no | yes |
| FA-3 | Rice paddies and terraces | Not built (the stock game has no paddy texture). | PLAN BL-14 | open | large | no | yes |
| FA-4 | Small pastures beside roads | Land-cover grass near built-up cells is left as open ground, not pasture. | S057 section 7 | open | small | no | yes |
| FA-5 | Fields on the radar and pause map | S057 says the field classes have no color; `radar.py` has a color for the field surface. | S057; `generate/radar.py:61` | unclear | small | no | yes |

### 1.13 Scenic ring and map edge

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| ED-1 | North-west corner stand-in crashes the game | Cause unknown; the build leaves that one out (`build/options.py`). | ST "Known problems" | open | medium (needs debugging) | no | yes |
| ED-2 | How the map edge is guarded | Owner: "probably several user-selectable ways (solid ground past the edge, roadblocks, natural edge, soft turn-back, water)". Only the wooded thicket edge is confirmed; flat and open edges are untested. | ST "Notes from the owner (2026-11-25)"; spike 13 | partly | medium | yes | yes |

### 1.14 Far-distance stand-ins (LOD)

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| LO-1 | Far buildings are flat boxes | On the dense city test map every tower beyond about 200 m is a flat untextured slab; Cork's center shows loud flat dark red, teal and grey boxes from 400 m. Inferred, not verified, to be the far (LOD) models: spike 27 says "building masses are vertex coloured boxes, not textured", while `lodlook.py` draws roofs into the ground picture. Not late streaming (nothing popped in after 3 s waits). | SURVEY the dense city note finding 1, Cork finding 2; S027 end; `generate/lodlook.py` | open (cause not traced) | large | no | yes |
| LO-2 | Stand-ins carry no parapets or piers | Bridge decks join the ground stand-in; no parapets or piers. | S027 | open | small | no | yes |

### 1.15 Lighting and weather as they affect the look

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| LW-1 | Bottom-cloud sheet in every view above about 150 m | By design (spike 94: the stock map's clouds, set 142.8 m over the median road); a plane over any town sees beige fog. | SURVEY problem 5; S094 | open | small to medium (spike 94 lists options) | yes: acceptable from a plane? | yes |
| LW-2 | White cloud puffs at ground level | In high-camera views (240 m game Z or more) on Kiruna, Graaff-Reinet and two Pennsylvania dev-library towns (A, B; B has one filling a street); seen before spike 94 too (Astoria, Kiruna); cause unknown, "an effect the game draws". | SURVEY problem 4; S107 item 4; PLAN 2026-12-03 note | open (not traced) | medium | no | yes |
| LW-3 | Light and timecyc per biome | Not built (BL-16). | BL-16; ST "Not built yet" | open | large | no | yes |
| LW-4 | Snow and winter, tundra | Study of existing winter mods first; the tundra biome waits on it. | BL-18; BL biomes table | open | large | no | yes |
| LW-5 | Maritime weather at open sea | Astoria gets "mediterranean" (sunny 45 of 64 hours), wrong for a wet, foggy Pacific coast; only Cfb has a coastal profile. | PLAN CO-9 | open | small | yes: changing the weather table | yes |

### 1.16 Biomes and locales

Counts (BL summary, from `data/locales/coverage.txt`): 250 countries and territories; 71
with a locale of their own; 172 in an agreed row on the default look; 7 not planned;
locale rows 9 built, 23 planned; biomes 5 built of 8 with towns.

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| BL-A | 23 planned locale rows not built | US South and Gulf, Midwest and Plains, Mountain West, Canada, Mexico and the Caribbean, Andean South America, Southern Cone and Brazil, South Asia, Japan, China, Korea and Taiwan, Southeast Asia, North Africa, Arabian Peninsula and Levant, Turkey and Iran, West and central Africa, Australia and New Zealand, South-eastern Europe, Sahel and Horn, Madagascar, Pacific islands, Alaska, Hawaii. Each takes the default look. | BL locales table | open | large (each) | yes: which next; he is "weighing" biomes and locales against stock-game features | yes |
| BL-B | Biomes not built | Tropical-wet (planned: Af, Am), subtropical (later: Cfa, Cwa, i.e. most of Japan, southern China, US south-east, south Brazil), tundra (later, needs snow). Six climate classes take temperate. No snow. | BL biomes table; KI | open | large | no | yes |
| BL-C | Test places to pick | The six rows the gap check added have "to-pick" test places; Hilo and Hoi An etc. for tropical-wet. | PLAN "Decisions waiting" | open | small | yes | no |
| BL-D | Unseen country placements | Fourteen countries and territories took a locale line without being seen (Falklands, St Helena, Mongolia, Andorra, San Marino, Vatican, Gibraltar, Croatia, Montenegro, Albania, Lesotho, Eswatini, Malawi, Angola); each built locale was seen on one or two towns. | ST 2026-12-05; S096, S097 | unclear (unseen) | small | no | yes |
| BL-E | `tested=` flag | The app labels arid, boreal and mediterranean "not tested in game yet" though each was seen in game; what the flag means is the owner's call. | BL; PLAN BL-11 | open | small | yes | no |
| BL-F | Zone names for existing maps | Place names are made once when the area's data is first downloaded; an older area keeps its unnamed districts; making them again is undecided. | KI; PLAN "Decisions waiting" | open | small | yes | no |
| BL-G | Wet-Csb split rests on one sample | The 58 % tree share that keeps wet coasts temperate rests on one wet sample and holds only because every box is 6 km. | PLAN BL-11 | open | small | no | no |
| BL-H | Garage and bay looks, people and cars per locale | BL-17, BL-20 not started; BL-20 is "being considered, perhaps as a control in the app". | PLAN BL-17, BL-20 | open | medium to large | yes (BL-20) | yes |
| BL-I | Nordic leftovers | Aland, Faroes, Greenland and Svalbard left on the default look; Norway and Finland white center lines. | BL locales table; KI | open | small | yes | no |
| BL-J | Regional looks are few | Cars, people and street furniture are American everywhere; a US map looks the same from Maine to Texas outside the West Coast and California lines. | KI | open | large | no | yes |

### 1.17 Radar and pause map

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| RM-1 | Pause map legend uses the stock words (cross-area: missions and contacts icons) | Icons reused for missions and contacts keep stock legend text. | KI; PLAN "Decisions waiting" (recorded where they arise) | open | small | yes | yes |
| RM-2 | Pause map and radar with generator 39 beds | Only the radar preview picture was read; the pause map in game was never looked at; dry beds were drawn as light blue lines that read as water at generator 38, changed at 39. | S110 "Not verified"; S111 item 8 | partly | small | no | yes |

### 1.18 Performance in game

| ID | Item | What is wrong or missing | Source | Status | Size | Decision | Look |
|---|---|---|---|---|---|---|---|
| PF-1 | Frame rate along channels | Generator 39 is 9 to 12 % under generator 37 on Bellefonte's channel routes (was 41 %); a coarser collision would close it but lies up to 1.4 m off the bank. A fps drop is "a cost to report, not a target". | S110 second follow-up | partly | small | yes: accept the cost or the coarser collision | yes |
| PF-2 | Tree collision benchmark | Frame rate before and after the land-cover trunk change was never measured, on both the Lock Haven and rural maps; ride through reports 141, 143 and 195 to 197. | PLAN "Open after ..." (Trees) | open | small | no | yes |
| PF-3 | Dense-city frame rate | "Frame rate not measured" for the dense test; limits near their ceilings (placements 88 % of the pool, dummy objects 83 %, collision vertices per tile 85 %). The pool limits are raised by the plugin (buildings 18,000). | PLAN "Dense city test" | open | medium | no | yes |
| PF-4 | Benchmarks without SilentPatch and on old DXVK | Every baseline (spike 29, c36f, d41c) was taken without SilentPatch, which gave "a huge frame-rate increase"; re-run before comparing. | ST 2026-11-27 night | open | small | no | yes |
| PF-5 | Severe hitching after a long session | About 50 minutes in on the rural map; cause unknown (the game, the mod, the build running beside it, or his sound driver). The plugin logs pools and streaming memory; whether it logs on a timer or in each F8 report I did not confirm. Owner/PLAN: "do not spend work on it unless it comes back with the sound healthy". | PLAN "Queue ..." (Severe hitching) | open (parked by the plan) | medium | no | yes |

Limits and by-design, not counted as gaps: the stock game has no stop-sign model, so
stop, yield and speed signs are generated plates (ST "Known problems"); the bottom
clouds on high ground as on Mount Chiliad (KI; by design, spike 94; the plane view is
LW-1); the build's findings classes for bridges (`deck_too_short`, `deck_invented`,
`bridge_long_span`, `bridge_flattened`, `crossing_low_headroom`, `crossing_unresolved`,
98 unresolved on the dense city test) are listed by the build and left; the pool
ceilings on the dense city test (buildings 12,400 of 18,000, streaming memory 265 of
384 MB, collision vertices 85 % of the tile limit, load about 105 s) are risks as maps
grow, not faults today (S107, PLAN "Dense city test").

## 2. Counts per group

Counted from the status column of the tables above, after merging duplicates (a
repeat is a "see" note inside the first row, not a row). Limits and by-design items
are listed after the tables and not counted. Where a row mixes two states the first
named decides.

| Group | Open | Partly | Unclear | Total |
|---|---:|---:|---:|---:|
| Terrain | 3 | 1 | 1 | 5 |
| Water and coasts | 8 | 3 | 2 | 13 |
| Roads | 6 | 0 | 2 | 8 |
| Junctions | 5 | 1 | 1 | 7 |
| Bridges | 4 | 0 | 1 | 5 |
| Railways | 0 | 0 | 2 | 2 |
| Traffic and pedestrian paths | 2 | 0 | 2 | 4 |
| Buildings and their looks | 17 | 1 | 1 | 19 |
| Sidewalks and street furniture | 4 | 1 | 0 | 5 |
| Signs | 1 | 2 | 1 | 4 |
| Vegetation and forest | 3 | 1 | 1 | 5 |
| Farmland and land cover | 4 | 0 | 1 | 5 |
| Scenic ring and map edge | 1 | 1 | 0 | 2 |
| Far-distance stand-ins (LOD) | 2 | 0 | 0 | 2 |
| Lighting and weather | 5 | 0 | 0 | 5 |
| Biomes and locales | 9 | 0 | 1 | 10 |
| Radar and pause map | 1 | 1 | 0 | 2 |
| Performance in game | 4 | 1 | 0 | 5 |
| **All** | **79** | **13** | **16** | **108** |

## 3. Decisions waiting on the owner (world generation)

1. Buildings in the street (RO-1): which middle ground, given that deleting
   buildings and one-way conversion are rejected: shift the road up to 1 m and clip the
   building a little, or an experiment with narrower lanes through the plugin, or accept?
2. Cars at junction corners (JU-1): which of the untried ideas first (name signs further
   back or knock-over, a corner radius, car paths through crosswalk nodes as one link),
   or wait until he has surveyed more maps?
3. Car parks (TE-1): resume the graded-lot work now that the speed work has shipped
   (the reason for deferring)?
4. Water limits (WA-1): a wider handover (every long diagonal creek becomes a bed) or a
   water-limit plugin (more water quads), or leave as is?
5. Roof bump in the elevation data (TE-2): filter building roofs out of the ground for
   every map (changes all terrain)?
6. Concrete foundations on US maps (TE-3): keep, limit further, or change?
7. Bottom clouds seen from a plane (LW-1): acceptable, or one of spike 94's options?
8. Weather table (LW-5): change it so a wet Csb coast is not "mediterranean"?
9. Quays, road tunnels (WA-6, RO-4): ever in scope, given BL-13 closed narrow streets?
10. Water life (WA-8, WA-9): start the staged plan (one hand-made boat loop first)?
11. Which next: more locales and biomes (BL-A, BL-B) or more of the base game's things to
    do (he is weighing both, and asked for light work for now)? If locales, the order,
    and the test places still "to-pick" (BL-C).
12. Shopping-center class in other locales (BU-5): which first?
13. A rule that puts houses on residential land that has none mapped (BU-11)?
14. Street-furniture budgets on dense maps (SF-1): raise them, and how far, given pools
    and frame rate?
15. People and cars per locale (BL-20/SF-3): a "local mix" setting in the app, default
    the San Andreas mix?
16. Zone-name fold table (SG-3): fold ø, æ, ß and the like (changes Latin names on every
    map)? Making place names again for existing maps (BL-F)?
17. Road signs per locale (SG-1): split the British Isles locale for Irish and British
    signs? Norway and Finland center lines (SG-2)?
18. What `tested=` means (BL-E): seen in game, or played by the owner?
19. Map edge (ED-2): which user-selectable guards, and for flat open edges?
20. Larger than 6 x 6 km (TE-5): when to start the research?
21. Channel frame-rate cost (PF-1): accept 9 to 12 % or take the coarser collision that
    lies up to 1.4 m off the bank?
22. Highway-speed rule numbers (RO-6), joining pass-through nodes (RO-7), TomTom-only
    roads (RO-5), a traffic-speed setting (TR-4), the fuel-station default sign (SF-5),
    the pause map legend words (RM-1), cemetery guard order (BU-16).

## 4. Closed since it was noted

Older notes still call these open or "to do". Evidence in each line.

- **Bridge lamps hanging half below the deck.** Fixed in code 2026-12-13 (generator 36);
  ten lamps on five Lock Haven bridges photographed in game, bases on the parapet (S107;
  CL 0.9.0). PLAN "Dense city test" still lists it as a proposal.
- **Dry bed under inland rivers and lakes** (Cochem's Moselle). Generator 37, the ground
  under inland water is drawn before the water (S108; CL 0.9.0). SURVEY problem 1 and S107
  item 1 call it open; the later spikes closed it.
- **Zigzag creek on a slope.** Generators 38 and 39 (S110, S111; owner 2026-12-15:
  "the dry creek beds are OK").
- **Silent default locale.** A build downloads the country and region when missing and
  stops if it cannot (CL 0.9.0; commit 8e3fc47 for the preflight line). SURVEY problem 2
  and S107 item 2 are older.
- **"Some trees are not solid" in `KNOWN_ISSUES.md`.** Stale in code: the 30 m rule
  (`LAND_COVER_COLLIDE_M`) is gone (commit ad8a5bb, CL 0.8.7). Verification still owed
  (VE-3, PF-2), so the entry should be reworded, not just deleted.
- **Build time as the wall of dense cities.** PLAN "Dense city test" point 4 already
  notes 750 s at generator 39 (was 114 minutes); the dense city test map was 1,502 s at
  generator 36 and 839 s at 38 (S107, S111).
- **Sidewalk curbs jutting into junctions.** Generator 40, merged, seen in game on
  Bellefonte (S112 section 3; CL "Unreleased"). Streets' sign and lamp keep-off the
  junction asphalt also in generator 40.
- **PT-1 to PT-6 of the Cork play test** (rails in the carriageway, highway speed in
  towns, shop-entry crash, shop front only with an entrance, parked car in a spray bay,
  restart on steps): done in 0.8.1 and seen in game on Cork (PLAN PT list, S088). Only
  PT-7 carries an open box there; the garage rules since (S098) cover it, it is a safe
  house item.
- **Coasts CO-1 to CO-5.** Sea, piers, buildings on piers, Lunenburg, bridge trusses as
  buildings: done and seen (generators 19 to 21; S080, S081). CO-6 to CO-10 stand open.
- **BL-9, BL-9b, BL-9d, BL-9e, BL-13, BL-5, BL-3, BL-4, BL-10.** Left-hand traffic by
  the lane mirror, narrow-street decision, region palettes, the app's biome panel,
  East Africa: done (S093, S095, S098). **PLAN checkboxes stale:** BL-1, BL-2, BL-6,
  BL-7, BL-8, BL-11, BL-15 and BL-19 are still `[ ]` though the text under each says
  built and seen in game; the tracker is the true record.
- **Bottom clouds as haze over valleys.** Spike 94 found they are the stock clouds and
  moved them above the roads; the "beige haze" is not a fault, only LW-1's acceptability.
- **A new game starting inside a giant building** (Kiruna, 2026-11-27): the start is
  now outdoors (CL 0.6.0).
- **Mission points inside buildings, markers on dead enemies, the gang-war crash,
  safe-house interiors in a city** are closed in the same queue (S069, S074) but belong
  to another area.
- **Closed by a later record I read:** woodland too thin and farmland missing on the rural
  test map (spikes 52 and 57, built; the owner's later play of the rural map was "works
  well"); field fences solid (spikes 63 and 64, stock knock-over fences, seen in game
  on Lock Haven); fuel stations unlike stations (spike 75, seen in game on Lock Haven,
  6 of 7 built); wires between poles (spike 76, built); pale ground stand-ins after a
  camera jump (GL-1, closed the same day, no fix needed; PLAN Biome sessions).
- **Not closed, only done offline (moved out of "closed"):** knock-over road signs
  (spike 44, offline only; spike 62 later saw name post and stop sign standing again
  after streaming, the dead-end sign not: SG-5) and stop signs and timed all-way stops
  (spike 45, "done, untested in game"; a queue at one timed four-way is still listed in
  PLAN "Parked": JU-7). Unlit signals: the prop budget now keeps signals and stop signs
  first (PLAN BL-9e area, `props.BUDGET_FIRST`); not re-checked on a dense map.
- **Floating name boards at a Pay 'n' Spray, signs under awnings, a shop door behind
  its building, a stock restaurant replacing a whole strip mall, boats on land:** fixed
  in code at generator 35 (S102 rulings; CL 0.8.7). Not seen in game by the owner; they
  stay in the table only where a check is owed (BU-13, BU-14, WA-10).
- **"No tests on the dense city test map" rule vs spike 107:** the owner lifted it for the night of
  2026-12-13 ("his word that night"); `docs/test-places.md` and `docs/PLAN.md` still
  carry the older rule.

## 5. Not checked

- I did not look at any picture. The picture survey (twelve maps, about 970 pictures) is
  read only through its written summary and per-map notes; the "I saw it" lines in the
  spikes are the assistants' and the owner's, not mine.
- `local/reports/1` to `7` are the owner's F8 report files; they hold position lines
  with no text (reports up to 94), so their content reached me only through the play-test
  notes in STATUS, PLAN and the spikes. Reports 95 to 204 are known only through those
  notes.
- Spikes 1 to 99 were read only where a later note pointed to them (13, 27, 29, 47,
  57, 76, 81, 88, 94 to 100); research notes in `docs/research/` were not read in full
  (trains, stock tunnels, stock world dressing, parked vehicles, lived-in kit,
  stock road signs, left-hand traffic, path-node format were sampled by heading only).
- PLAN sections I did not read: "Toward an alpha", "Money without cheats", "Release 0.7.0 ...",
  "Patches from the owner's run", "Retest of 0.7.1", "Economy and difficulty", "Story
  structure", "Two new test areas staged", "Left-hand traffic: prior art ... Ghidra",
  "Next app job", "Next build job"; the old STATUS play-test sections of 2026-11-25 and
  2026-11-26 were read only by heading. Gameplay, shops, missions and app content in
  them belong to the other three audits.
- I did not run the tests, a build, or the engine, so counts such as the findings per
  map after generator 36 (RO-8, RA-1) are unknown, not zero. Whether a plugin logs pools
  on a timer (PF-5) was not confirmed.
- I did not confirm per item that nothing after 2026-12-15 (the last commit read,
  d098460) changed it; commits on `--all` side branches (the car park worktree) were
  noted from the plan, not inspected.
- The weight in each group's order is my reading of the records; the owner has not
  ranked them.
