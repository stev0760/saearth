# Spike 58: all four side jobs, the stock side activities surveyed, missions as data, story places

Date: 2026-11-27, the same night as spike 56. Lane: `engine/src/saearth/scm/`, the
script glue, and new story modules. **Nothing here was run in the game.** No new build
was made in this part: the machine was busy, and the shot list of spike 56 (`q56c`) comes
first. Words used:

- **measured**: read from the user's own install, read only, with the walker or the
  local research disassembler; nothing kept;
- **read**: gta-reversed, used as documentation only;
- **inferred**: my reasoning, to be checked in game.

The owner's decisions for this part:

1. Side jobs and the completion goal keep the original game behaviour.
2. Lift taxi, vigilante and paramedic too, plus any other stock side mission that fits a
   generated map.
3. Our own missions use the shell from spike 56.
4. Missions are data, editable by hand and through MCP.

## Result in short

| Job | Liftable | Patches needed | Tested offline | Needs the game |
|---|---|---|---|---|
| Firefighter (`FIRETRU`, 123) | yes | 177 globals moved, 1 main jump | yes (spike 56 + gated real-script test) | the q56c proof |
| Vigilante (`COPCAR`, 124) | yes, as is | 439 globals moved; none of world data (its stock coordinates are the stat-181 city outlines, skipped at 4, as the firefighter's) | yes, synthetic launcher test + gated lift from the user's script | any police vehicle or the Hunter starts it; suspects on our roads |
| Paramedic (`AMBULAN`, 122) | yes, with map data | 62 globals moved, 1 main jump; 16 hospital distances, 9 hospital cases of 10 floats (drop-off, walk-to, patient box) from our hospital respawn picks | yes, synthetic block + gated lift | patients on our ped paths; the drop-off reachable by the ambulance |
| Taxi (`TAXIODD`, 121) | yes, with map data | 76 globals moved; 118 destination entries (key and x, y, z) with our own text, the "LA" zone test pointed at `SAN_AND`, 9 Pay 'n' Spray blips; needs the stock model table (entry 135) | yes, synthetic block + gated lift | that `SAN_AND` answers the zone test; fares on our roads |
| Others | see survey B | | | |

New code:

- `saearth.scm.jobpatch`: the paramedic and taxi patches, by structure with measured
  counts.
- `saearth.scm.lift`: four job specs.
- The launcher (`saearth.scm.missions`): any of model, taxi or police vehicle tests;
  titles chosen by model; the stock in-water check; values set after the launch; on-foot
  start markers for our own missions.
- The progress total.
- `saearth.scm.storymissions`: mission documents, validation and compiling.
- `saearth.api.story` and `saearth.api.storyplaces`.
- `saearth.generate.story_places`: story places and contacts.

Switch: `side_jobs` takes `firefighter,vigilante,paramedic,taxi,missions` (each its own
value; all off by default). `missions` compiles the map's own mission documents.

## A. The three new jobs

Measured from the user's script, as for the firefighter (block hash, a full walk, the
exact global set):

- **Vigilante.**
  - Its coordinates are the stat-181 city outlines and nothing else. Suspects are placed
    from the road nodes: `GET_CLOSEST_CAR_NODE_WITH_HEADING` and the straight-road
    lookup.
  - The stock trigger starts it in any police vehicle or the Hunter, with no "running"
    flag test.
  - The title depends on the vehicle: Hunter `COP_M3`, model 415 `COP_M2`, else
    `COP_M`. Our launcher now does the same.
  - Its scratch globals 192 and 276 to 288 move to a new shared scratch at 24072 (layout
    version 2).
- **Paramedic.**
  - Measured: the eight stock hospitals appear in 16 distance commands. They form three
    sets, by the "cities unlocked" stage; at stat 181 = 4 the last set, all eight, is
    used.
  - The nearest hospital becomes a number 1 to 8. A switch on that number sets ten
    floats:
    - the drop-off point (where the ambulance stops within 6 m, with its blip);
    - the point the patients walk to;
    - a box (min x, max x, min y, max y) that clamps where patients appear.
  - The switch's default case repeats hospital 1. The block also has twelve small stock
    "no patient here" boxes; on our map they only reject a rare candidate point, so they
    are left as they are (inferred harmless).
  - The patch:
    - our hospital respawn picks (the plan's real picks, not the player-start fallback)
      go into the slots, repeated in order when there are fewer than eight;
    - drop-off: the nearest ordinary street point within 80 m, at road height plus 1 m;
    - walk-to: the respawn point;
    - box: the whole map less 50 m.
  - A map with no hospital pick refuses: "paramedic needs at least one hospital".
- **Taxi.**
  - Measured: 118 destination entries with 113 text keys:
    - Los Santos 34, Las Venturas 45, San Fierro 27, Bone County 5, Tierra Robada 2;
    - each switch's default repeats an entry.
  - Which pool is used depends on `IS_CHAR_IN_ZONE` against eight stock labels (two
    tests each). The test returns false for a label the map lacks (gta-reversed
    `CTheZones::FindZone`), so on our map no pool would ever be chosen.
  - The patch:
    - points the "LA" test at `SAN_AND`, the whole-map navigation zone (inferred to
      exist on our maps), so the Los Santos pool is used;
    - fills all 118 entries from our destinations, repeating them; the 34 Los Santos
      entries are the ones in play;
    - replaces each entry's text key with our own key (`SAET000` and up), whose text is
      "Take me to <name>.";
    - the nine Pay 'n' Spray blips the job shows for a damaged taxi (health 400 or less)
      get our map's Pay 'n' Spray garages, repeated.
  - Destinations: the zone plan's mapped district names, largest first, with names made
    FXT-safe. Each is placed at the nearest ordinary street point to the centre of the
    district's largest box (no motorway, trunk, bridge or tunnel; within 80 m), at most
    34.
  - It needs the stock model table (entry 135, the roof sign), which the map carries
    when shops are on.
  - The launcher copies the stock trigger: `IS_CHAR_IN_TAXI`, not the shortcut taxi,
    and the "taxi started" flag set right after the launch.
  - Refuses with no destination, no Pay 'n' Spray, a map zone labelled like a stock taxi
    zone, or a short model table.

**Progress total** (owner: original behaviour, 100 % only from what exists on the map):

- Each stock job calls `PLAYER_MADE_PROGRESS 1` once, at level 12 or 50 fares (measured:
  one call each). The stock game counts it toward its total the same way.
- Our script now sets `SET_PROGRESS_TOTAL` to the sum of the progress points of the
  blocks on the map. Each lifted job is checked to have exactly its measured points. Our
  own compiled missions award 1 each.
- Lock Haven with all four jobs: 4.
- Not counted yet: the stock collectible completion rewards. The stock thread `COLLS`
  calls `PLAYER_MADE_PROGRESS`; our pickups use the exe's own counters (spike 25) and do
  not call it. Adding them is one line per kind once the owner confirms.

## B. Survey of the stock side activities

How each one starts and what it is tied to (measured unless marked). "World data" means
stock coordinates or stock zone labels that would have to come from our map.

| Activity | How it is in the stock game | Relevant on a generated map | Liftable | What it needs |
|---|---|---|---|---|
| Taxi, paramedic, firefighter, vigilante | mission blocks 121 to 124, vehicle trigger `R3` | yes | **lifted** | see A |
| Burglary (`BURGJB` 125) | night, in a Boxville (609); burglary houses flagged in stock enex lines, a streamed script `BURG_BRAINS` registered as the "HOUSE" brain | yes (houses at night) | not yet | generated burglary entrances (enex with the burglary flag) on house picks, 24 world floats, the brain registration |
| Freight train (`FREIGHT` 126) | in a freight train or Streak; one main jump (`FRTEXT`) | yes where the map has a railway | not yet | station positions from our rail plan (24 floats), our own `FRTEXT`, a train the player can drive |
| Pimping (`PIMP` 127) | in a Broadway (575); 149 stock zone tests, 205 floats | weak | no | stock zone labels and spots; a rewrite fits better |
| Trucking (117), quarry (118) | contact points, depots, quarry objects | no | no | stock depots and the quarry pit; our own delivery template |
| Bike courier (`BCOUR` 131), mountain bike race (132), BMX/NRG stunt challenge (`STUNT` 133) | main thread `ODDVEH`: models 462, 463 (courier), 510 (mountain bike), 481 BMX, 522 NRG-500 | yes (bikes on our roads) | not yet | courier drop points (204 floats) and checkpoints; the stunt challenge's 72 floats of corona positions: generated from our roads or parks |
| Valet (`VALET_L`, streamed `valet.scm`) | a main thread at the stock hotel | no | no | the stock hotel |
| Schools: driving (`DRIVES` interior), boat (119), bike (120), flying | missions with tracks of hundreds of floats | partly (driving school pick exists) | no | courses built on our map; better as our own templates |
| Races, Blood Ring (128), Kickstart (129), triathlon (130) | arenas and tracks, stock interior stadiums (`8TRACK`, `BDUPS`, `DIRBIKE`) | races yes (our roads), arenas maybe (stock interiors kept) | not now | race loops from the road graph (our template list); the stadium events need the stock stadium interiors and their triggers |
| Gym fighting styles (`GYMLS`, `GYMSF`, `GYMLV` 114 to 116) | main thread `GYM`: player in a gym interior (area check), on foot at the trainer | **yes**: our gym doors lead into the stock gym rooms | **next** | about 100 floats each, all inside the stock gym interiors, which our maps keep where they are; the walker needs more commands (it refuses `07CB` today); our own `GYM` trigger |
| Ammu-Nation shooting range (`SHRANGE` 113) | main thread `SHOOT`, on foot at a spot in the Ammu-Nation interior | **yes** (Ammu-Nation doors) | **next** | as the gyms: interior coordinates; more commands in the walker |
| Gym machines (bench, bike, treadmill, mat) | streamed scripts started as object brains (`ALLOCATE_STREAMED_SCRIPT_TO_OBJECT`) by the stock main | yes | **small**: register the object brains in our main | the stock gym rooms; the scripts make no call into the stock main (measured) |
| Pool (`pool_script`), arcade machines (`arcade`), vending machines, food carts, betting machine (`otb_script`), roulette, video poker | object brains on the stock objects | yes, in bars, casinos and betting shops whose stock rooms our doors use | **small**: object brains | the scripts make no call into the stock main (measured: no positive jump); the rooms must be kept in the base |
| Blackjack, slot machines, wheel of fortune | object brains | casinos only | no | they call into the stock main by absolute address (1 or 2 calls, measured) |
| Dancing (`dance`), lowrider contest (`lowr_cont`, thread `LOWGAME`), basketball (`basketb`, thread `BBCHAL`) | streamed scripts | yes (clubs, courts) | no | they call into the stock main (2, 5 and 3 calls); a rewrite of the main parts they call is needed first |
| Strip club, bar and casino staff, ambience | attractor brains (`STRIPM`, `STRIPW`, `BARGUY`, `PEDCARD` and so on) and ambience scripts | yes (atmosphere) | small, after the object brains | the attractor brain registrations (`REGISTER_ATTRACTOR_SCRIPT_BRAIN_FOR_CODE_USE`) |
| Girlfriends (`GFINIT`, `gf_date` and others) | story threads and streamed scripts | deferred by the owner | no | story state |
| Territory wars | the exe's gang war system on zones we generate; the stock script switches it on and sets gang strengths | yes | ours to write | `SET_GANG_WARS_ACTIVE`, zone gang strengths per zone from the wizard; the takeover template |
| Import/export (`IMPEXPM`, `IMPEXPC`) | a crane and a list board at the stock docks, 53 floats | maybe (a harbour) | no | a crane and a board placed on our map |
| Collection rewards (`COLLS`) | a main thread pays at each kind's total and calls `PLAYER_MADE_PROGRESS` | yes | **done differently** | spike 25: the exe counts with the map's totals and pays; progress not counted yet (see A) |
| Unique stunt jumps (`HJ`) | the stock thread pays bonuses | yes | done (spike 25) | |

The object-brain step is small and in the stock shape: one
`ALLOCATE_STREAMED_SCRIPT_TO_OBJECT` per (script, model) at start-up, from the user's own
tables. It is designed, not built tonight. What it needs:

- a check that our interiors carry those objects;
- a switch;
- one game run. These scripts were never run on our maps.

## C. Template missions with the shell

A template is a function from map data to a mission document. The document compiles
through `saearth.scm.storymissions` into a block in the stock shape (`mission_shell`, the
body, the cleanup), started on foot at a marker by the launcher. So templates stay
data-in, data-out: they never write script code.

- **Delivery** (plan: courier run against the clock):
  - document: `start` at the contact's story place, `time_limit_s`;
  - objectives `collect` (the package, at a business), then `deliver` (in a vehicle, at
    the second business, radius 5), with `fail: [time_out]`; reward money.
  - Everything it needs compiles today: blip, marker, on-screen timer, pickup, arrival
    test, passed text and tune, reward, progress point, "passed" flag, the next mission
    unlocked.
- **Territory takeover:**
  - document: `start` at the contact; `go_to` the zone; `survive` or `defend` while the
    rival gang attacks; then `take_over_zone`.
  - Missing from the helpers:
    - `take_over_zone`: the gang strength and war commands (`SET_ZONE_GANG_STRENGTH`, gang
      war start). They come with the wizard's gang painting.
    - `defend`: enemy peds with weapons and a target (create char, give weapon, task
      kill); attackers created in waves.
  - These are in the vocabulary and the validator; the compiler refuses them in plain
    words ("cannot be compiled yet; the map builds without this mission") rather than
    guess.

Small helpers added tonight:

- `mission_shell`, `mission_cleanup` and `mission_passed` (spike 56);
- compiled objectives: `go_to`, `collect`, `deliver`, `destroy` (a stock car with a
  blip), `survive` (the mission's own millisecond timer), `lose_wanted`;
- a mission-wide time limit on the on-screen timer;
- the "vehicle destroyed" fail;
- "passed" flags per mission (26176), so `unlocks_after` works;
- on-foot start markers in the launcher.

Still missing for the plan's full list: chase (a driver task on a stock car), defend,
take over a zone, race checkpoints.

## D. Story places, contacts, missions as data

### D1. Story places

Rule and code:

- `data/services/story-places.txt`: the service-rule format, 19 kinds, 79 rules, each by
  tags or the building's class, never by a name alone.
- `saearth.generate.story_places`: the picker, run over the same candidate scan as the
  service spots (`find_candidates`).

Picking:

- Per kind in priority order, best score first, then id.
- One building never hosts two places; each kind has its spacing and maximum (1 to 3).
- First one place per zone, then a fill pass. Zones are the zone plan's districts
  (`zone_of_plan`), or 2 km blocks without a plan.

Each place records:

- a stable id `story:<kind>:<building or feature id>`;
- its kind, name (map data), position and zone;
- the stock interior it can use, or "exterior only";
- what it can host: contact, minigame, mission start, stronghold, job board;
- its score and reasons.

Stock interiors per kind (measured: the enex names in the user's stock IPLs):

| Kind | Stock interior |
|---|---|
| bar | `BAR1`, `BAR2`, `UFOBAR` |
| strip club | `LASTRIP`, `STRIP2` |
| betting | `GENOTB` |
| casino | `CASINO2`, `TRICAS`, `MAFCAS` |
| diner | `DINER1`, `DINER2`, `TSDINER`, `FDREST1`, `REST2` |
| pool hall | `BAR1` |
| gym | `GYM1` to `GYM3` |
| police | `POLICE1` to `POLICE4` |
| warehouse | `GENWRHS`, `ABATOIR` |
| hotel | `MOTEL1` |
| nightclub, garage and scrapyard, office, church, radio station, airfield, marina, farm, stadium | exterior only (which stock marker is the dance club is not identified) |

The interiors would be entered by the generated-door rule of spike 20; this is untested
for these kinds (inferred).

**Bars get a use:**

- a contact meets there (the bartender role);
- the pool table and the arcade machine through the stock object brains, once those are
  registered (survey B);
- a job board, as a mission start.

**Lock Haven, offline** (cached data, 1,074 places, 5,585 buildings, 2 km blocks as
zones), 24 places:

| Kind | Place (map data) | Interior | Hosts |
|---|---|---|---|
| police | University Police | POLICE1 | contact, mission start |
| bar | Hangar 9 | BAR1 | contact, minigame, mission start, job board |
| bar | Old Corner Bar & Grill | BAR2 | same |
| bar | Haywoods at The Clinton County Country Club | UFOBAR | same |
| nightclub | Club Hypnotica | exterior only | contact, minigame, mission start |
| betting | KBR Bingo & More | GENOTB | contact, minigame |
| pool hall | Clinton Lanes (substitute: a bowling alley) | BAR1 | contact, minigame, mission start |
| diner | Second Cup; Texas Lunch | DINER1; DINER2 | contact, mission start |
| gym | Rogers Gym | GYM1 | contact, minigame |
| hotel | Lock Haven Motel; Fairfield Inn & Suites | MOTEL1 | contact, mission start |
| garage/scrapyard | Fuitz Auto Body; Masorti's Auto Repair | exterior only | contact, mission start, stronghold |
| warehouse | Four Star Storage & Rental; Sv Wholesale Llc | GENWRHS; ABATOIR | contact, mission start, stronghold |
| office | The Rosamilia Law Firm; Servant Keeper | exterior only | contact, mission start |
| church | Great Island Presbyterian Church | exterior only | contact |
| radio station | Schlesinger Communications | exterior only | contact, mission start |
| airfield | William T. Piper Memorial Airport | exterior only | contact, mission start, stronghold |
| marina | an unnamed slipway | exterior only | contact, mission start |
| farm | Casper Family Farm & Gardens | exterior only | contact, mission start, stronghold |
| stadium | Thomas Fieldhouse | exterior only | mission start |

Lock Haven has no strip club or casino candidate, so none was picked. Things to tune in
the rules:

- University Police beat the town police on score.
- The pool hall is a bowling alley.

An Amazon locker was the first warehouse until package lockers were excluded.

### D2. Contacts

`make_contacts`:

- One contact per hosting place, the first place of each kind before the second, at
  most 8.
- Stable id `contact:<16 hex of the place id>`, plus the place, zone and a role by kind.
- A stock ped model from a small table by kind. The ids were checked against the user's
  `peds.ide`; only ids are in the code.
- A generated name from our own invented name lists, chosen by a hash of the id. Never
  real people.

Contacts are world-model entries: hand edits are `set`, `add` and `delete` in the
override log layer `story_contacts`, replayed over the generated cast
(`effective_contacts`), so they survive every rescan.

Lock Haven (seed `lock-haven-pa`):

| Name | Role | Model | Place |
|---|---|---|---|
| Walt Bracken | cop on the take | 280 | University Police |
| Abel Holloway | bartender | 177 | Old Corner Bar & Grill |
| Zeke Ellery | club promoter | 19 | Club Hypnotica |
| Marty Delacroix | bookie | 15 | KBR Bingo & More |
| Otis Vance | hustler | 22 | Clinton Lanes |
| Marisol Underhill | server | 214 | Texas Lunch |
| Quinn Dutton | trainer | 96 | Rogers Gym |
| Darnell Pettigrew | night porter | 167 | Fairfield Inn & Suites |

### D3. The mission document

Format: the module docstring of `saearth.scm.storymissions`. In short:

- Fields: `id` (`mission:<slug>`, stable), `number` (64 to 127, given when added, never
  renumbered), `title`, `template`, `contact`, `start` (`at`, optional `place`),
  `unlocks_after`, `time_limit_s`, `reward.money`, `fail` (`vehicle_destroyed`,
  `time_out`; wasted and busted always fail) and `objectives`: 1 to 16 in order.
- Objective vocabulary: `go_to`, `collect`, `deliver`, `destroy`, `survive`,
  `lose_wanted`; also `defend`, `chase`, `take_over_zone`, which are validated but not
  compiled yet.
- Every objective has a `text` line: the player's or our own words, plain ASCII up to
  100 characters (FXT carries no codes).
- Validation: every problem in plain words, with the field named. It checks positions
  inside the map, model id ranges, references to the map's places, contacts and
  missions, and unknown fields.
- Storage: the override log layer `story_missions`, keyed by the id. `add`, `set` (top
  level fields) and `delete` replay like every other edit; undo works.
- Compile:
  - a mission block in the stock shape (body, cleanup, death and arrest through the
    game's own cleanup);
  - our text keys `SAE` plus 2 and 2 base-36 digits;
  - the passed tune, the reward, one progress point and the "passed" flag;
  - an on-foot start marker in the launcher, shown once the missions it waits for are
    passed.

  Missing heights are put on the ground at build time.
- Build: `--side-jobs missions` compiles the map's documents. A document that does not
  compile is left out, with its problems in the build log.

Engine functions (`saearth.api.story`, `saearth.api.storyplaces`), exposed by name in
the CLI (`saearth story ...`) and in the MCP tool list:

- `scan_story_places`, `list_story_places`, `list_contacts`, `edit_contact`;
- `list_missions`, `validate_mission`, `add_mission`, `edit_mission`, `remove_mission`;
- `compile_mission_dry_run`.

Tests (offline):

- `engine/tests/test_story_missions.py`: schema and plain-word problems, references, a
  compiled synthetic mission walked and built into a script with its start marker,
  designed objectives refused, the override-log round trip through the engine functions
  with undo, the build glue compiling the log, contact edits, the job map data from
  layers.
- `engine/tests/test_story_places.py`: the rules parse, picks are deterministic and
  spread, contacts and their replay.

Implemented versus designed:

| Piece | State |
|---|---|
| Paramedic, taxi, vigilante lifts, launcher, progress total | implemented, offline only |
| Story-place rules, picker, Lock Haven picks | implemented, offline |
| Contacts and their edits | implemented |
| Mission document, validation, storage, CLI and MCP | implemented |
| Compiler: go to, collect, deliver, destroy, survive, lose wanted, time limit, unlocks | implemented, offline only (block walks; never run in game) |
| Compiler: defend, chase, take over a zone | designed (vocabulary and validation only) |
| Object brains (pool, arcade, gym machines, vending, betting, roulette, video poker) | designed |
| Gym fighting styles and shooting range lifts | designed (more commands in the walker) |
| Contact blips, a contact standing at the place, mission chains per contact | designed |

## Not done, for tomorrow

- No build was made in this part. The next build with
  `--side-jobs firefighter,vigilante,paramedic,taxi` goes after the q56c proof.
- The story places are not yet tied to the zone plan at build time, and the contacts are
  not yet placed in the world.
- The owner's questions from spike 56 stand. Also: whether the progress total should
  count the collectible kinds, as the stock `COLLS` thread does.
