# Gap register

The counts here are historical. For the 2026-12-26 changes to gameplay setup, story
progression, economy and rebuilds see [Story and continuity](story-continuity.md).
Keep runtime findings open until the playtest.
On 2026-12-26 rows TD-3 to TD-9, TD-12 and TD-13 were built and unit-tested, not
run in game (`spikes/114`): they read "partly" until seen.
Later on 2026-12-26 rows TD-1 and TD-2 (the mod garages, after the owner's "yes do the
mod garage patch") were built and unit-tested (`research/mod-shop-script.md`, "What was
built"). The same day's in-game test (val2) showed the doors and types working and the
loose-file delivery failing; the copy is now carried in main.scm, not yet run in game:
they read "partly" until seen.
In the evening the third in-game run (`spikes/115`) saw the carried copy work at all
three kinds (door, marker, shop, a part bought, out again), and saw the shop rooms, the
vending machine, the food cart, both gym instructors, the bike and the bench: TD-1,
TD-2, TD-5, TD-7 to TD-9, TD-12 and TD-13 are seen in game. They stay "partly" where
something named in the row or in the spike's "Not tested in game" list is still open
(save and load with the copy running; the third gym room; a lesson fought to the end).

Date: 2026-12-15 (version 0.9.0, generator 39 released; generator 40 merged, not
released).

This is the one list of what is still missing or unverified in SAndbox Earth, one row
per gap, merged from four read-only audits of that day. It was compiled by reading the
records (STATUS, PLAN, KNOWN_ISSUES, the spikes, the decisions), the code and the
user's own game files; nothing was built and nothing was run in game. "Seen in game"
anywhere below repeats what a spike records. Items the audits found closed are left
out; stale records that still call them open are in "Records to correct".

How to read a row. Status: open (no sign it was done), partly (some built or seen, the
rest not), unclear (the records disagree or could not be read; the source says what was
looked at). Size: S (a rule, data or a few hours), M (a stage changes, a day or two, one
map to rebuild and look at), L (new generator part, plugin work, new research or
several days). Where an audit gave a range the larger is used; "(est.)" marks a size
the audit did not give and this register estimates; "?" means it cannot be sized yet.
Owner decision: the question, or "no". In game: whether a look in game is needed to
call it done.

Sources name the audit and its item id:

- world = `gaps-world-generation.md` (items TE, WA, RO, JU, BR, RA, TR, BU, SF, SG, VE,
  FA, ED, LO, LW, BL, RM, PF)
- story = `gaps-story-and-play.md` (items A to J)
- tool = `gaps-tool-and-engine.md` (items A, M, B, T, R, D)
- stock = `stock-features-inventory.md` (by section), checked afterwards by
  verify = `stock-features-verification.md` (by section), which read the game's scripts
  and, through Ghidra, the exe. Where the two differ the verification wins. Rows it
  covers carry "[verified by reading the game's scripts and exe; not tested in game]";
  the rest of the inventory's rows say "not part of the verification".

The audits are in `docs/research/gap-audits-2026-12-15/`; they hold the evidence and
the long text behind each row. They are a record of that day and are not kept up to
date: this register is.

Counts, computed from the tables below (222 rows):

| Area | Rows | Open | Partly | Unclear | S | M | L | Unsized |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Things to do (stock-game features and activities) | 21 | 19 | 2 | 0 | 7 | 7 | 7 | 0 |
| Story and missions | 31 | 19 | 8 | 4 | 15 | 13 | 3 | 0 |
| Economy, saves and progression | 20 | 13 | 4 | 3 | 10 | 8 | 2 | 0 |
| World generation | 101 | 73 | 13 | 15 | 43 | 34 | 23 | 1 |
| The app and the modder path | 18 | 17 | 0 | 1 | 6 | 8 | 4 | 0 |
| Build system | 7 | 2 | 3 | 2 | 3 | 2 | 2 | 0 |
| Engineering and release | 17 | 14 | 2 | 1 | 6 | 9 | 2 | 0 |
| Documentation | 7 | 7 | 0 | 0 | 6 | 1 | 0 | 0 |
| **All** | **222** | **164** | **32** | **26** | **96** | **82** | **43** | **1** |

Test maps are named as in `docs/test-places.md`; "the dense city test map" is the
largest one built. American spelling throughout.

## 1. Things to do (stock-game features and activities)

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| TD-1 | Mod garages: built 2026-12-26; in game (val2) the doors open for the right cars and the types are right, the shop itself not yet seen at our garages. Three kinds as garage lines (TransFender 38, Loco Low Co 36, Wheel Arch Angels 37), up to 5 picks, default kinds in pick order TF, LL, WAA, TF, TF; the stock San Fierro TransFender set stands in for all three (own doors swapped in); the patched copy serves at most 3 + 1 + 1, picks beyond are named by check_build; later TransFenders facing another way get their car turned by our own thread. Open: the in-game test. | partly | L | the default kind order and the one building for all three kinds | yes | stock sec. 1; verify sec. 1.2, 1.5; research/mod-shop-script.md [built and unit-tested; not tested in game] |
| TD-2 | Mod-garage patch: built 2026-12-26 (owner: "yes do the mod garage patch"). The build copies the user's own CARMOD1, refuses any other shape and rewrites only the 13 points and 3 headings in place. Delivery as a loose data/script/carmod1.scm was tested in game (val2) and failed: ModLoader gave it to its main-script handler and the game ran the stock CARMOD1 (it even opened the stock shop at a stock point lying on the map). Now the copy is carried inside main.scm as an ordinary thread (jumps made absolute, a running flag cleared before each of its ends), started by our SAEMODS thread; nothing streams or starts the stock CARMOD1. Open: the in-game test of the carried copy, and whether a type 36 to 38 grge line works without CHANGE_GARAGE_TYPE (the build uses type 1 plus the change, as stock). | partly | L | no | yes | stock sec. 1.4, 1.6; verify sec. 1.1, 1.5; research/mod-shop-script.md [loose file: tested in game, failed; carried copy: built and unit-tested, not tested in game] |
| TD-3 | Mod-garage blocker: the mod-shop script's globals (40328 to 41948) overlap the tool's economy block (41000 to 41552); the block must move first, and global 9328 must stay 0. | partly | S | no | yes | verify sec. 1.4 [verified by reading the game's scripts and exe; not tested in game] |
| TD-4 | Gyms do nothing: no GYM thread and no fighting-style missions (blocks 114 to 116, which need opcode 07CB the walker lacks). A shop line would not help (the inventory's cause was wrong). Owner: "gyms are currently not working at all yet". | partly | M | no | yes | stock sec. 2; verify sec. 2 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-5 | Gym machines (bike, bench, treadmill, mat) do nothing: four object brains not registered. Two of them write globals 16, 24, 28, 36, where the tool keeps other handles; those need reserving. | partly | S | no | yes | stock sec. 2, 6; verify sec. 2 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-6 | Only the first gym interior is used; the other two (other trainers, kung fu and kick boxing) are never reached. | partly | S | how gyms are spread over one map (with TD-7) | yes | stock sec. 2; verify sec. 2 [verified by reading the game's scripts and exe; not tested in game] |
| TD-7 | Barber variety: every barber door links to one marker, so all barbers on a map are the same shop. The marker alone picks styles, worker and room; door lines are data, but a spread by feature id needs a small engine change (variants come only from a rule's variant=), and the plain door line must come last. | partly | S | how variants are spread over one map | yes | stock sec. 3; verify sec. 3 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-8 | Tattoo variety: the same as TD-7 for the three tattoo parlors (one worker model in all three; the base room is TATTO2). | partly | S | with TD-7 | yes | stock sec. 3; verify sec. 3 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-9 | Ammu-Nation: only the first of five interiors has a door; the five lists are identical, the marker moves only the clerk and counter. | partly | S | no | yes | stock sec. 4; verify sec. 5 [verified by reading the game's scripts and exe; not tested in game] |
| TD-10 | Ammu-Nation shooting range: not carried (one thread and one mission block of 17 KB to lift); "next" in spike 58 (2026-11-27). | open | M | no | yes | stock sec. 4 [from the stock-script read; not part of the verification]; story J5 |
| TD-11 | 24/7 stores: one interior used; stock 24/7s have no shop list, so nothing can be bought; inside are only machines. Counter buying is the owner's idea of 2026-11-28 (off by default, his confirm first). | open | M | what "working convenience stores" means | yes | stock sec. 5; verify sec. 5 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-12 | Vending machines (Sprunk, candy): one registration makes them work, the kit's vending prop included; whether the can model is loaded when needed is unknown. | partly | S | no | yes | stock sec. 6; verify sec. 4 [verified by reading the game's scripts and exe; not tested in game]; story J5; KI |
| TD-13 | Food carts and hot-dog stands: one registration makes them work (vendor ped, animations); none are placed, so a placing rule is needed. | partly | M | no | yes | stock sec. 6; verify sec. 4 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-14 | Arcade cabinets (in 24/7s and bars): brain plus four mission blocks to lift (not three), answered the way the betting shop is. | open | M | with TD-11 | yes | stock sec. 6; verify sec. 2 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-15 | Pool tables: none placed; brain plus one 63 KB mission block to lift, through the same request as the betting shop. | open | M | no | yes | stock sec. 6; verify sec. 2 [verified by reading the game's scripts and exe; not tested in game]; story J5 |
| TD-16 | Basketball: courts are picked, no hoops, no brain; the stock script starts main-script threads at fixed offsets. | partly | L | no | yes | stock sec. 6, 8; verify sec. 4 [verified by reading the game's scripts and exe; not tested in game] |
| TD-17 | Casino: not started (betting shop built). Slots, blackjack and the wheel start a stock main routine by absolute address. Owner: a per-map choice, placeable by hand, dice icon. | open | L | per-map details, and when | yes | story D4; stock sec. 6, 8; verify sec. 4 [verified by reading the game's scripts and exe; not tested in game] |
| TD-18 | Bars have no use (owner 2026-11-27: "give them one"); dancing and the lowrider contest call main threads by absolute address. | open | L | what bars offer | yes | story J4; stock sec. 6, 8 [from the stock-script read; not part of the verification] |
| TD-19 | Stock side activities not lifted: burglary, freight, courier, trucking, quarry, pimping, valet, bike races, BMX, stadium events, import/export. | open | L | which are wanted at all | yes | story A12; stock sec. 8 [from the stock-script read; not part of the verification] |
| TD-20 | Driving, boat and flight schools: the services pick a building; no lesson is carried. | partly | L | with TD-19 | yes | stock sec. 8 [from the stock-script read; not part of the verification]; story A12 |
| TD-21 | District variety: 6 of the 20 stock population types are used; ped and car groups follow the stock rows. | open | M (est.) | no | yes | stock sec. 7 [from the stock-script read; not part of the verification] |

## 2. Story and missions

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| ST-1 | Terrain mission kinds (woods hunt, hillside bike chase, crash recovery, woods stronghold): approved 2026-11-27, no code. | open | L | order of the four | yes | story A1 |
| ST-2 | Steal a car and bring it to a garage: proposed, not built. | open | M | yes (only proposed) | yes | story A2 |
| ST-3 | Stronghold assault as its own kind; the finale holds a yard but there is no assault on a large site. | partly | M | is the finale enough | yes | story A3 |
| ST-4 | Races are time trials; opponents driving the checkpoints not tried. | open | M | opponents or time trial (story question 16; its table says no) | yes | story A4 |
| ST-5 | Mission kinds never run in game: ambush, destroy with several vehicles, the finale in one mission, a mid-mission takeover, the briefing, a war with the gang killed outside the box. | open | S | no | yes | story A6 |
| ST-6 | No whole story chain played start to finish on any map (PLAN B.7's done-when). | partly | M | no | yes | story A7 |
| ST-7 | Defend attackers start 140 to 160 m out at a yard far from roads. | open | M | no | yes | story A8 |
| ST-8 | Mission points inside props and walls are not checked (buildings are). | open | S | no | yes | story A9 |
| ST-9 | Leftovers of the first generator: contact always the male ped, a double contact ped, a closed business or a canyon picked as a place. | unclear | S | no | yes | story A10 |
| ST-10 | The red "MISSION FAILED!" for time-outs, a lost target or an escaped chase was not run. | partly | S | no | yes | story A11 |
| ST-11 | Difficulty not tuned (KI: missions are easy); six rows, same on every map. | open | M | when to tune | yes | story B1 |
| ST-12 | When the next contact opens (one_left is the assistant's choice). | open | S | which rule | yes | story B2 |
| ST-13 | Opening boxes 4 and 5 never seen in game (the idle camera took over); text rewritten since. | open | S | no | yes | story B3 |
| ST-14 | The "Respect - Lost" help box shows at every new game and can cover the first opening box; cause unknown. | open | M | no | yes | story B4 |
| ST-15 | The opening's saving box is shown whatever the house switches are. | unclear | S | no | no | story B5 |
| ST-16 | Recruiting is not taught by the early missions, as the design says. | open | S | no | no | story B6 |
| ST-17 | Contact letter icons: settled on stock letters plus mission-kind icons; new letters are "the later option". | partly | M | is the settled table enough | yes | story B7 |
| ST-18 | Icons for the generator-5 kinds (finale, sabotage, ambush, tour) were not chosen by the owner. | open | S | yes | yes | story B8 |
| ST-19 | Pause-map legend shows stock words for mission and contact icons; fixing needs stock text keys overridden. World sizes it S, story M. | open | M | yes | yes | story B9; world RM-1 |
| ST-20 | No owner verdict on the story text rewritten 2026-12-14; he means to revise by hand. | open | S | his pass | yes | story C1 |
| ST-21 | One base-game line kept on purpose in the first opening box; his acceptance not recorded. | partly | S | confirm | no | story C2 |
| ST-22 | American spelling in engine messages shown in the app and in game text files not re-checked. | unclear | S | no | no | story C3 |
| ST-23 | Plugin guard for the stock gang-war crash stays in by default "until he says otherwise". | open | S | confirm | no | story E2 |
| ST-24 | Rural and spare gang slots (bikers, backwoods) proposed, not built. | open | M | yes | yes | story E3 |
| ST-25 | Gang wars and takeover seen only on Lock Haven; maps with few zone boxes not recorded. | unclear | S | no | yes | story E5 |
| ST-26 | No ending beat: no credits joke, nothing changes after the finale. | partly | M | what the ending is | yes | story I1 |
| ST-27 | Nothing rewards finishing the chain; a new story is made only in the app. | partly | M | yes | yes | story I2 |
| ST-28 | Police by zone (city and countryside levels) not seen on a rural zone. | partly | S | no | yes | story H2 |
| ST-29 | Custom police lettering from the user's own files: a possible later extra. | open | M | yes | yes | story H3 |
| ST-30 | Girlfriends: deferred by the owner. | open | L | yes | yes | story J1 |
| ST-31 | Co-op: last; design constraints recorded. | open | L | yes | yes | story J2 |

## 3. Economy, saves and progression

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| EC-1 | Save upgrader: a rebuilt or updated map starts a new game, older saves cannot be loaded. Nothing designed; the named first step is a list of what a save holds that a rebuild moves. Deferred "after the speed work", which shipped in 0.9.0. | open | L | go ahead, and how much instability is acceptable | yes | story F1; tool B5, R7 |
| EC-2 | Saves carry over when only pins, reviewed findings or the weather mix change (SAVE_NEUTRAL), and maybe when a build changes only models, collision or textures; should a shop pick, a building look or a text edit keep them too? Tool D3 says a script-only edit can keep saves; the code says no. | partly | M | which edits keep saves | yes | story F2; tool D3 |
| EC-3 | Generator-5 reward and wanted-level changes are "his to keep or change". | open | S | yes | yes | story D1 |
| EC-4 | Errands pay a full mission's reward. | open | S | yes | no | story D2 |
| EC-5 | Income rates (about 26,000 an hour from houses on Lock Haven), starter house pays nothing. | open | M | yes | yes | story D3 |
| EC-6 | A work job played to the end and paid, and the district pickup collected, never seen. | open | S | no | yes | story D5 |
| EC-7 | Betting shop and job board share stock icons with other uses. | open | S | yes | no | story D6 |
| EC-8 | Reward weapons for completed collectible sets: proposed, not built. | open | M | yes | yes | story G1 |
| EC-9 | Collectibles in the completion percentage: owner said yes; no progress call found in the pickup writer. | unclear | S | no (he said yes) | yes | story G2 |
| EC-10 | Few stunt jumps survive (Lock Haven 6 of 36); the world map shows jumps the game does not have. | unclear | M | replace or keep identical | yes | story G3 |
| EC-11 | Hidden vehicles take only what parked cars leave. | open | S | hidden vehicles first? | no | story G4 |
| EC-12 | Spray tags all easy; 13 under-bridge tags have no wall; the stunt ramp is a plank. | open | S | no | yes | story G5 |
| EC-13 | Pickups seen in game only on Lock Haven. | unclear | S | no | yes | story G6 |
| EC-14 | Built garages are tinted concrete with a flat roof. World says open; story says partly (owner accepted it for now, 2026-11-29). | partly | M | no | yes | story F3; world BU-19 |
| EC-15 | Garage doors little tested: stored car coming back out, city and country rooms, removing a house. | partly | S | no | yes | story F4 |
| EC-16 | A yard hut can cost a house its garage (3 of 7 on a savanna map). Story: PT-7 unreproduced, not closed; world: covered by the garage rules. | open | M | no | yes | story F5; world sec. 4 (PT list) |
| EC-17 | Cars left on an open pad garage can vanish; mitigated by avoiding pads. | open | M | no | yes | story F6 |
| EC-18 | Most safe-house rooms matched by rule without being seen in game. | partly | S | no | yes | story F7 |
| EC-19 | Mansion room as a top tier: deferred by the owner. | open | M | no | yes | story F8 |
| EC-20 | Driveways for other houses: deferred ("too complicated for not a lot of gain"). | open | L | no | yes | story F9 |

## 4. World generation

### Terrain

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-1 | Car parks and big lots follow the raw hill; cars spawn in slopes. Built 2026-12-27 on the owner's ruling ("graded lots, flush aisles, cars only on level bays, markings on some"): graded lots with terraces, flush aisles, cars only on level bays, none on lots too steep to grade, bay lines on large lots (`spikes/119`). Replayed offline on Lock Haven and Durango, unit-tested; not run in game. | partly | L | resumed by the owner ("Car parks now."); defaults to confirm in `spikes/119` | yes | world TE-1; tool T9 |
| WG-2 | Ground rises up to 2 m toward big buildings (roof bump in the elevation data). | open | M | filter roofs for every map | yes | world TE-2 |
| WG-3 | Bare plinths and walk-out foundations on slopes; generator 34 limits the walk-out to one floor. | partly | M | concrete foundations on US maps | yes | world TE-3 |
| WG-4 | Steep ground in dense cities: mounds, wedges, thousands of findings on the first dense test; not looked at since. | unclear | L | no | yes | world TE-4 |
| WG-5 | Map box is 6 x 6 km only: larger is "research first", smaller is refused at build. | open | L | when to research larger; are smaller boxes wanted | yes | world TE-5; tool B6 |

### Water and coasts

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-6 | Stock water limits: a long diagonal creek alternates water and dry bed. | open | L | wider handover or a water-limit plugin | yes | world WA-1 |
| WG-7 | Creek joins, mouths, perched reaches and trenches look wrong. | open | M | no | yes | world WA-2 |
| WG-8 | Dry creek beds from the air and on the pause map: changed at generator 39, played only on Bellefonte. | partly | S | no | yes | world WA-3 |
| WG-9 | Channels beyond 300 m are not drawn as water; York still zigzags from far off. | partly | M | no | yes | world WA-4 |
| WG-10 | Wading and driving across channels never checked by a person. | unclear | S | no | yes | world WA-5 |
| WG-11 | Walled city quays come out as earth banks (Cork). | open | L | are quays ever in scope | yes | world WA-6 |
| WG-12 | Ponds with odd islands and odd outlines; not looked at after generator 39 on a small Pennsylvania town from the dev library. | unclear | S | no | yes | world WA-7 |
| WG-13 | Life on the water: dams, weirs, docks, jetties, boat rental, ambient boats with people, boat races; design note only. | open | L | start the staged plan; ambient boats on by default | yes | world WA-8, WA-9; story A5 |
| WG-14 | Boats and slipways (generator 35) never seen by the owner; a slipway into dropped water keeps its ramp. | partly | S | no | yes | world WA-10 |
| WG-15 | Sea quads can crowd out inland water on a long shore. | open | M | yes | no | world WA-11 |
| WG-16 | Open sea far out reads olive past the box. | open | M | yes | yes | world WA-12 |
| WG-17 | A riverside promenade 6.7 m above water reads as a bank (Cochem). | open | S | no | yes | world WA-13 |

### Roads

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-18 | Buildings in the street: roads drawn at least 8.2 m wide eat old plots; traffic spawns through walls. Owner: "There must be a middle ground somewhere"; deleting buildings and one-way conversion rejected. | open | L | parked by the owner until he has surveyed more maps | yes | world RO-1 |
| WG-19 | Interchanges and stacked roads on dense cities; partly improved, report places not looked at since. | unclear | L | no | yes | world RO-2 |
| WG-20 | Every two-way road is written 1 + 1 lanes; the 2 + 2 test was never run. | open | L | no | yes | world RO-3 |
| WG-21 | Road tunnels are left out or built as cuttings. | open | L | in scope or not | yes | world RO-4 |
| WG-22 | Roads only a commercial source has are left out. | open | S | yes | no | world RO-5 |
| WG-23 | Highway-speed rule numbers go past the wording agreed. | open | S | yes | no | world RO-6 |
| WG-24 | Pass-through node joining is used by no build. | open | S | yes | no | world RO-7 |
| WG-25 | Rough-road and step findings: no counts recorded after generator 36. | unclear | M | no | no | world RO-8 |

### Junctions

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-26 | Cars cut corners at narrow junctions and stop on the name-sign post or curb. | open | M | parked by the owner until he has surveyed more maps | yes | world JU-1 |
| WG-27 | Crowded junctions come out mangled on big dense maps. | open | L | no | yes | world JU-2 |
| WG-28 | Grass patch where a wide sidewalk meets a narrow one. | open | S | no | yes | world JU-3 |
| WG-29 | Sidewalk over the end of a level crossing; shallow curbs not counted. | open | S | no | yes | world JU-4 |
| WG-30 | About 20 name signs lost on one test map. | open | S | no | no | world JU-5 |
| WG-31 | Generator 40 curb fix not run in game on Cochem, Lock Haven and the dense city test map. | partly | S | no | yes | world JU-6 |
| WG-32 | A queue at one timed four-way; stop-junction timing only offline. | unclear | S | no | yes | world JU-7 |

### Bridges

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-33 | Long bridges over water are flat causeways (Astoria). | open | L | no | yes | world BR-1 |
| WG-34 | Footbridges and stairs mapped as bridges are carried flat. | open | M | no | yes | world BR-2 |
| WG-35 | Bridge edges without a parapet where decks overlap. | open | S | no | yes | world BR-3 |
| WG-36 | The Astoria bridge's spiral ramp never driven. | open | S | no | yes | world BR-4 |
| WG-37 | Rail bridges as buildings not tested for. | unclear | S | no | no | world BR-5 |

### Railways

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-38 | Railway findings are listed, never counted on the test maps. | unclear | M | no | yes | world RA-1 |
| WG-39 | Road against a rail embankment: the stage exists, the report places not looked at again. | unclear | S | no | yes | world RA-2 |

### Traffic and pedestrian paths

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-40 | Streets and paths in tight alleys: the owner's reports of 2026-12-15 are to come. | unclear | ? | no | yes | world TR-2 |
| WG-41 | Left-hand traffic: police road blocks, a long drive by a person and curbside parking not tried; far car lights on the right. | open | M | no | yes | world TR-3; story H1 |
| WG-42 | A traffic-speed setting was proposed, not built. | open | S | yes | yes | world TR-4 |
| WG-43 | Ped and traffic paths along stream beds not checked. | unclear | S | no | yes | world TR-5 |

### Buildings and their looks

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-44 | Teleport places land on bad spots on every map (facing a wall, on a river bed, white screen). | open | M | no | yes | world BU-1 |
| WG-45 | Downtowns read as flat blocks; no tower class in the dense city. | open | L | no | yes | world BU-2 |
| WG-46 | Large industrial and institutional buildings are blank slabs. | open | M | no | yes | world BU-3 |
| WG-47 | Stadiums, malls and landmarks are plain; custom models are the route. | partly | L | no | yes | world BU-4 |
| WG-48 | Shopping-center class only in the four US presets. | open | M | which locale first | yes | world BU-5 |
| WG-49 | Big-store details (garden center, cart corrals, canopy, two store signs unseen). | open | M | no | yes | world BU-6 |
| WG-50 | L-shaped houses get a flat roof. | open | M | no | yes | world BU-7 |
| WG-51 | British and Irish terraces step their ridges; near-touching rows keep a gable each. | open | M | no | yes | world BU-8 |
| WG-52 | Mediterranean look lacks balconies, awnings, domes; Greek building names not read. | open | M | no | yes | world BU-9 |
| WG-53 | Southern and East African looks lack gables, lacework, walls, round houses. | open | M | no | yes | world BU-10 |
| WG-54 | Sparsely mapped towns come out bare; a rule could put houses on empty residential land. | open | L | yes | yes | world BU-11 |
| WG-55 | A large village building typed as a four-floor apartment block. | open | S | no | yes | world BU-12 |
| WG-56 | Name boards: doubled spellings, z-fighting unchecked, signs on roofs, some brand boards missing (Ammu-Nation on York, gyms on two maps), fuel stations without signs. | open | S | no | yes | world BU-13 |
| WG-57 | Safe houses, forecourts and spray sets still on the old door finder. | open | S | no | yes | world BU-14 |
| WG-58 | Kit items in front of shop and gym doors. | open | S | no | yes | world BU-15 |
| WG-59 | Cemeteries: gravestones only; the pool guard thins them first. | open | S | the guard order | yes | world BU-16 |
| WG-60 | Dropped buildings: how many are real losses is open. | unclear | M | no | no | world BU-18 |

### Sidewalks and street furniture

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-61 | Street furniture thinned hard on dense maps (budget 7,000). | open | M | how far to raise | yes | world SF-1 |
| WG-62 | Power lines: towers pop in at 300 m, sparse substations, wires through trees. | open | M | no | yes | world SF-2 |
| WG-63 | Poles, signs, kit, cars and people are American everywhere; a US map looks the same from Maine to Texas. | open | L | a "local mix" setting (BL-20) | yes | world SF-3, BL-J, BL-H (BL-20 part) |
| WG-64 | Yard objects for the desert style not built. | open | S | no | yes | world SF-4 |
| WG-65 | Fuel stations without room get no sign or nothing. | partly | S | default sign | yes | world SF-5 |

### Signs

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-66 | Road signs per locale: Irish and British warning signs not built. | partly | M | split the British Isles locale | yes | world SG-1 |
| WG-67 | Road-marking colors: Norway and Finland drawn white. | partly | S | yes | yes | world SG-2 |
| WG-68 | Scripts the game cannot draw; zone names lose letters such as o-slash and sharp s. | open | L | the zone-name fold table | no | world SG-3 |
| WG-69 | A dead-end sign that does not come back after streaming. | unclear | S | no | yes | world SG-5 |

### Vegetation and forest

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-70 | Forest is one tall tree type, no undergrowth; leafy trees in subarctic towns. | open | M | no | yes | world VE-1 |
| WG-71 | Plants from the wrong region (cacti in the Karoo, no palms or olives). | open | M | no | yes | world VE-2 |
| WG-72 | Trees from land cover are solid since 0.8.7: not seen by the owner, frame rate before and after never measured. | partly | S | no | yes | world VE-3, PF-2 |
| WG-73 | Far tree crowns darker than near; the 360 m hand-over shows. | open | S | no | yes | world VE-4 |

### Farmland and land cover

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-74 | Vineyards and farmyards not fetched. | open | M | no | yes | world FA-1 |
| WG-75 | Crop rows all run north-south; corn unseen. | open | M | no | yes | world FA-2 |
| WG-76 | Rice paddies and terraces not built. | open | L | no | yes | world FA-3 |
| WG-77 | Small pastures beside roads left as open ground. | open | S | no | yes | world FA-4 |
| WG-78 | Fields on the radar: records and code disagree. | unclear | S | no | yes | world FA-5 |

### Scenic ring and map edge

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-79 | The north-west corner stand-in crashes the game; the build leaves it out. | open | M | no | yes | world ED-1 |
| WG-80 | Map edge guards: only the wooded thicket edge is confirmed; flat and open edges untested; owner wants several selectable ways. | partly | M | which guards | yes | world ED-2, VE-5 |

### Far-distance stand-ins

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-81 | Far buildings are flat untextured boxes beyond about 200 m; cause not traced. | open | L | no | yes | world LO-1 |
| WG-82 | Stand-ins carry no parapets or piers. | open | S | no | yes | world LO-2 |

### Lighting and weather

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-83 | Bottom-cloud sheet seen from a plane above about 150 m. | open | M | acceptable from a plane | yes | world LW-1 |
| WG-84 | White cloud puffs at ground level in high views; cause unknown. | open | M | no | yes | world LW-2 |
| WG-85 | Light and time cycle per biome not built. | open | L | no | yes | world LW-3 |
| WG-86 | Snow and winter; the tundra biome waits on it. | open | L | no | yes | world LW-4 |
| WG-87 | A wet Pacific coast gets the mediterranean weather. | open | S | change the weather table | yes | world LW-5 |

### Biomes and locales

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-88 | 23 planned locale rows not built; each takes the default look. | open | L | which row next | yes | world BL-A |
| WG-89 | Biomes not built: tropical-wet, subtropical, tundra; no snow. | open | L | no | yes | world BL-B |
| WG-90 | Test places still to pick for six rows. | open | S | yes | no | world BL-C |
| WG-91 | Fourteen country placements never seen. | unclear | S | no | yes | world BL-D |
| WG-92 | The app labels biomes "not tested in game yet" though each was seen. World names three biomes, tool four; the data file has four at tested=no. | open | S | what tested= means | no | world BL-E; tool A10, D3 |
| WG-93 | Zone names for maps downloaded before the naming work are not made again. | open | S | yes | no | world BL-F |
| WG-94 | The wet-coast tree-share split rests on one sample. | open | S | no | no | world BL-G |
| WG-95 | Garage and bay looks per locale (BL-17) not started. | open | M | no | yes | world BL-H (BL-17 part) |
| WG-96 | Aland, Faroes, Greenland, Svalbard on the default look. | open | S | yes | no | world BL-I |

### Radar and pause map

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-97 | Pause map with the generator-39 beds never looked at in game. | partly | S | no | yes | world RM-2 |

### Performance in game

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| WG-98 | Frame rate 9 to 12 % lower along channels; a coarser collision would close it. | partly | S | accept the cost or the coarser collision | yes | world PF-1 |
| WG-99 | Dense-city frame rate not measured; pools near their ceilings. | open | M | no | yes | world PF-3 |
| WG-100 | Benchmarks taken without SilentPatch; re-run before comparing. | open | S | no | yes | world PF-4 |
| WG-101 | Severe hitching after a long session; parked unless it comes back. | open | M | no | yes | world PF-5 |

## 5. The app and the modder path

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| AP-1 | The Build panel says every new build starts a new game; the engine already returns whether saves carry over, but the app never reads it. | open | S | no | no | tool A1, B4(d), D3 |
| AP-2 | Stored work size (about 2.5 GB a map) not shown; no way to free it. | open | M | offer to free stored work | no | tool A2, B4(e) |
| AP-3 | The app cannot edit buildings or roads, set models, add name boards, add hand missions or review findings; only MCP and CLI can. | open | L | which edits belong in the app | no | tool A3 |
| AP-4 | Zone names cannot be hand-edited anywhere (agreed in principle). | open | M | no | yes | tool A4, M7 |
| AP-5 | Start money, weapon tiers, streaming memory and far clip have no switch; recipe edited by hand. | open | S | no | no | tool A5, M7 |
| AP-6 | The gang editor is folded away; the owner did not know it was there. | open | S | easier to find | no | tool A6; story E1 |
| AP-7 | The app's content security policy is still null. | open | M | no | no | tool A7 |
| AP-8 | Edits made by an assistant do not show in an open panel. | open | M | no | no | tool A8 |
| AP-9 | The Library screen is a stand-in for the designed card grid with thumbnails. | unclear | L | still wanted | no | tool A9 |
| AP-10 | "How well will this place play" report: parked; analyze and preflight packages are empty and the analyze command is a stub. | open | M | build it or drop the stubs | no | story I3; tool A9, T3 |
| AP-11 | The recipe file is written without a lock or an atomic rename; two writers can lose one change. | open | S | no | no | tool A11 |
| AP-12 | The isolated modder test (an agent with only a 3D program and the released MCP) never ran; its blocker is gone. | open | M | when, and on which map | yes | tool M1 |
| AP-13 | A modder cannot add a building, road, prop or kit item, or place a model freely. | open | L | how far custom placement goes | yes | tool M2 |
| AP-14 | Own textures and ready-made game-format models are not taken. | open | L | decisions 0007 and 0017 | yes | tool M3 |
| AP-15 | Withheld tools a modder may need (compare builds, free space). | open | S | compare builds for assistants | no | tool M5 |
| AP-16 | The assistant instruction text is at 3,993 of 4,000 characters. | open | S | no | no | tool M6 |
| AP-17 | No function to share a recipe plus its edits and model assets (rule 3). | open | M | bundle format | no | tool M8 |
| AP-18 | Custom-model rough edges: doors, stairs and collision never walked; two height conventions; export box 1 km; no shop front on a model. | open | M | no | yes | tool M4; world BU-17 |

## 6. Build system

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| BS-1 | Incremental step 3: typed stage boundaries, an unchanged stage ends the rebuild. Agreed, not started. | open | L | no (agreed) | no | tool B1 |
| BS-2 | Builds per region or per building, and road, junction, rail and bank edits as local work; still full builds. | open | L | no: deferred by the owner, 2026-12-14 | no | tool B2, B3 |
| BS-3 | Side items: stable model ids per tile (unclear), fixed atlas per preset (at step 3). | partly | M | no | no | tool B4(a), B4(b) |
| BS-4 | Disk use of stored work may pass the stated 1 to 3.5 GB; the space check counts only the built map. | unclear | S | no | no | tool B8 |
| BS-5 | Output-hash gates of the native module run by hand only. | partly | M | no | no | tool B9 |
| BS-6 | A build surviving a real sleep and wake not tested. | unclear | S | no | no | tool B10 |
| BS-7 | A build stopped from the app while worker processes run: unit test only. | partly | S | no | no | tool R4 |

## 7. Engineering and release

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| ER-1 | Build glue (about 14,500 lines), pipeline.py and terrain.py skipped by the type checker; computing and writing mixed in places. | open | L | no | no | tool T1 |
| ER-2 | build/pipeline.py is 4,386 lines. | open | L | no | no | tool T2 |
| ER-3 | Network and game-file tests never run in CI. | open | M | a scheduled network job | no | tool T4 |
| ER-4 | No end-to-end build test; regressions show only at the next hand build. | open | M | a synthetic-world build in CI | no | tool T5 |
| ER-5 | The app and the plugin have no tests; the Rust shell is compiled only at release. | open | M | no | no | tool T6 |
| ER-6 | 37 worktrees and 33 branches left; the car-park one must stay. | open | S | when to clean | no | tool T9 |
| ER-7 | Two local history bundles: delete or keep. | open | S | yes | no | tool T10 |
| ER-8 | Command-line gaps (safe houses, build status, stop, shapes, credits) and the analyze stub. | open | S | no | no | tool A12 |
| ER-9 | The release workflow from a tag since the Rust step has not run clean. | open | S | no | no | tool R1 |
| ER-10 | The 0.9.0 zip never downloaded and started. | open | S | no | no | tool R2 |
| ER-11 | The frozen engine running a pooled build not checked. | partly | S | no | no | tool R3 |
| ER-12 | Linux: no map built with the native module, no desktop app. | partly | M | is the app on Linux a goal | no | tool R5 |
| ER-13 | First-run setup never clicked through on a clean computer. | open | M | no | no | tool R6 |
| ER-14 | Updating: the assistant connection must be set again each version; no update notice. | open | M | stable path and update check | no | tool R7 |
| ER-15 | Recipes have no format version. | open | M | how recipes are versioned | no | tool R8 |
| ER-16 | Licenses and notices: elevation license not re-read, JavaScript notices maybe missing (unclear), app unsigned. | open | M | license note; code signing | no | tool R9 |
| ER-17 | Memory need with worker pools not measured; no RAM or CPU figure stated. | unclear | M | a stated minimum | no | tool B7, R10 |

## 8. Documentation

| Id | Gap | Status | Size | Owner decision | In game | Source |
|---|---|---|---|---|---|---|
| DO-1 | CLAUDE.md out of date: dev tasks, the native module, data folders, CLI groups. | open | S | no | no | tool D1 |
| DO-2 | Spike index has 50 rows for 110 spike files. | open | S | no | no | tool D2 |
| DO-3 | Release doc differs from what was done for 0.9.0; old timings. | open | S | no | no | tool D5 |
| DO-4 | PLAN "Decisions waiting" (2026-12-05) is stale and mixes done items. | open | S | no | no | tool D6 |
| DO-5 | PLAN "Now" reads as a changelog; about three quarters of STATUS and much of PLAN are dated record. | open | M | archive (see housekeeping) | no | tool D7, sec. 5 |
| DO-6 | Decisions still marked proposed or with open items (0017, 0007, 0003, 0005, 0011, 0016). | open | S | confirm or amend; retire 0003 | no | tool T8, D9 |
| DO-7 | Spike 60 has no results from the owner; the MCP test with him is open. | open | S | his to schedule | no | tool D10 |

## Left out on purpose

By design or known limits, not gaps: story text is English on every map (story C4); a
line that overruns loses a name (story C5); old stories pay by the old rules until made
again (story D8); stock "Wasted" without a failure box on death (story H5); a map
scanned before 0.7 needs a rescan for its betting shop (story D7); a garage on a lot
with no garage building (story F10, rejected by the owner); no stock stop-sign model,
the bottom clouds on high ground, bridge finding classes and pool ceilings (world,
"Limits and by-design").

Owner rulings that are not gaps but sit near them: the gang holder rule (story E4),
mundane errands first (story B10), weapon economy (story D10), restart points (story
H4).

## Records to correct

Documentation work: each line is a record that says something the code or a later
record contradicts.

1. Corrected on 2026-12-15 (KNOWN_ISSUES.md).
2. Corrected on 2026-12-15 (KNOWN_ISSUES.md).
3. App text: `BuildPanel.svelte` (lines 609 and 885) and `WorldMap.svelte` (line 138)
   say every new build starts a new game; the fix is AP-1. (tool A1)
4. App biome label "not tested in game yet" (four biomes at `tested=no` in
   `data/biomes/biomes.txt`) against `KNOWN_ISSUES.md` "has been seen in game"; the
   wording waits on WG-92. World BL-E names three biomes; the file has four.
5. Corrected on 2026-12-15 (docs/PLAN.md): BL-6, 7, 8, 11, 15, 19 ticked; BL-1 and BL-2 left, they do not say seen in game.
6. Corrected on 2026-12-15 (docs/PLAN.md).
7. Corrected on 2026-12-15 (docs/spikes/107-all-dev-maps-at-generator-36.md).
8. The rule against tests on the dense city test map was lifted by the owner for the
   night of 2026-12-13; `docs/test-places.md` and PLAN carry only the rule. Record
   whether the lift was for that night only. (world sec. 4)
9. Corrected on 2026-12-15 (docs/STATUS.md).
10. Corrected on 2026-12-15 (docs/STATUS.md and BUILDING.md).
11. Corrected on 2026-12-15 (engine/native/Cargo.toml).
12. PLAN "Now" and STATUS "Not verified" lists use different words for the same items.
    (tool D7)
13. Older notes give the MCP tool count as 98; it is 102. (tool sec. 4)
14. PLAN's Cork play-test list leaves PT-7 open; world calls it covered by the garage
    rules, story calls it unreproduced, not closed (EC-16). Settle before ticking.
15. Corrected on 2026-12-15 (engine/src/saearth/scm/layout.py and economy.py).
16. Corrected on 2026-12-15 (docs/spikes/44 and 45).

## Disagreements between the audits

Stated in the rows, not settled here:

- Built garages: world BU-19 open, story F3 partly (EC-14).
- The car-park commit 20280b0: world calls it step 1, tool T9 step 2 (WG-1). Settled
  2026-12-27: it was step 1 (cars only on level bays), ported by hand with the rest
  (`spikes/119`).
- Which edits keep saves: tool D3 against story F2 and the code (EC-2).
- Biomes at `tested=no`: world three, tool four, the data file four (WG-92).
- Mod garages: story J5 reads them as near, the inventory and its verification as
  large with blockers (TD-1 to TD-3). The verification also corrects the inventory on
  the garage types, the gym cause, the tattoo rooms and the arcade count (rows follow
  the verification).
- PT-7, the garage cost by a yard hut: covered (world) or unreproduced (story) (EC-16).
- Pause-map legend size: world S, story M (ST-19).

## Possibly missing from the audits

Not rows: no audit lists them, so they are leads, not gaps.

- Variety inside the food chains. Burger Shot, Cluckin' Bell and Well Stacked Pizza are
  wired (one marker each in `stock-doors.txt`); no audit checked whether the stock game
  has other rooms or menus per chain. The bomb shop was not covered either. The owner's
  "the entire game has things like this" reaches them.
- Ped attractors and 2D effects in generated buildings (people sitting, queuing, using
  counters): the inventory lists them under "Not checked".
- Whether a village-class map with few story places gets a usable story, and whether
  the story works on non-US maps: story "Not checked" found no record.
- Radio and audio: story J3 found nothing planned in the records; whether that is a
  gap is the owner's call.
- Strip clubs, the flight school's mission: the inventory did not search them.

## Spot checks

Checked by reading the code and data on 2026-12-15 (commit d098460):

1. `data/services/stock-doors.txt`: one door each, `door barber BARBERS`, `door tattoo
   TATTOO`, `door gym GYM1`, `door ammu_nation AMMUN1`, `door twenty_four_seven
   X7_11S`, while the `shop` lines list every variant (AMMUN1 to 5, BARBERS to BARBER3,
   TATTOO to TATTO3) and no `shop` line names a gym. Confirms TD-6 to TD-9, TD-11.
2. `mod_garage`: a service line, twelve pick rules and a forecourt
   (`stock-services.txt`, `stock-fronts.txt:75`), no `garage` line. Confirms TD-1.
3. Object brains (opcode 0929): used only in `scm/economy.py` (the betting machine).
   Confirms TD-5, TD-12.
4. `app/src-tauri/tauri.conf.json:25`: `"csp": null`. Confirms AP-7.
5. `library/recipe.py:89`: a plain `write_text`, no lock, no atomic rename (it does
   write LF). Confirms AP-11.
6. `cli/main.py:79-81` registers `analyze` with a not-implemented handler (message at
   line 744). Confirms AP-10, ER-8.
7. `generate/props.py:617`: `total: int = 7000`. Confirms WG-61.
8. `BuildPanel.svelte` lines 609 and 885 say the new build starts from a new game;
   `types.ts` has no `saves` field on the rebuild plan. Confirms AP-1.
9. `data/biomes/biomes.txt`: arid, boreal, mediterranean and tropical-savanna at
   `tested=no`. Four, as tool A10 says (world BL-E says three). WG-92.
10. `LAND_COVER_COLLIDE_M`: no match in the engine. Confirms the stale known issue
    (records item 1).
11. `docs/PLAN.md` lines 1112 to 1394: BL-1, 2, 6, 7, 8, 11, 15, 19 still `[ ]`.
    Confirms records item 5.
12. `KNOWN_ISSUES.md` lines 35 and 82: both stale entries still there.
13. `mcp/server.py:81` `INSTRUCTIONS_MAX = 4000`, enforced in
    `tests/test_mcp_tools.py:97`. Confirms AP-16 (the 3,993 count itself not
    re-measured).
14. `docs/spikes/README.md`: 50 rows; 110 numbered spike files. Confirms DO-2 (spike 112
    has a row; the audit's list of missing ones stands).
15. `build/rebuildplan.py`: `SAVE_NEUTRAL` (line 57) = pins, reviewed findings,
    weather; `save_outlook` (line 219) answers "yes" for those, "no" for any other
    script-mode change, "maybe" otherwise (only looks changed). Settles EC-2: story F2 is
    right, tool D3's "script-only edits can keep saves" is not.
16. `data/services/stock-doors.txt` lines 38 to 40 and 63 to 65: the three food chains
    have doors and shop lines (one marker each). Used to reword a lead under "Possibly
    missing".

Script offsets and stock object counts were not re-checked here; the verification
file covers five of the inventory's claims, the rest stand as the inventory says.
