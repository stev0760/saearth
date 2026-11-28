# Spike 68: the remaining objective kinds, contacts, the opening and a story generator

Date: 2026-11-28. Lane: `engine/src/saearth/scm/`, `generate/story.py`, `api/storygen.py`,
`data/story/`. Goal B of `docs/PLAN.md`. **Nothing here was run in the game.** Gang
territory by rule (`generate/gangs.py`, the gang editor's functions) was done before this
part and is unchanged. Words: **read** = gta-reversed as documentation; **inferred** = my
reasoning, to be checked in game.

## What each objective kind compiles to

All three kinds are compiled (`saearth.scm.storymissions`, docstring has the fields).
Mission-wide fail checks (time limit, wasted, busted, a lost vehicle) run in every wait.

- **defend** `{at, seconds, radius, attackers {model, count, weapon}, protect}`: a
  blip at the place; when the player is inside the radius the models load and the
  attackers are made, one per point on a ring 45 m round, each put on the nearest car
  node (`GET_CLOSEST_CAR_NODE`), armed, red-blipped and given the game's own kill task
  (`TASK_KILL_CHAR_ON_FOOT`) on the player, or on the protected ped. `protect` is none
  (hold the place), a stock ped (blue blip, friend colour) or a stock van. A clock
  counts the hold from the game timer. Passes when the time is up and every attacker
  is dead; fails if the protected ped or van dies or the player goes three radii away.
- **chase** `{vehicle {model, at, heading}, driver, speed, escape_m}`: a stock car with
  a stock driver and a blip, parked until the player is within 60 m; then the game's
  own wandering driver (`CAR_WANDER_RANDOMLY`, avoid-cars style, the given cruise
  speed) takes it along the path nodes, which are our road network. Passes when the
  car is wrecked or the driver is dead; fails when the player is `escape_m` away.
- **take_over_zone** `{at, gang, strength, provokers, zone?}`: the stock gang war on
  the zone box at `at`. The zone label is filled at build time from the zone plan
  (smallest box holding the point); a build with no zone there leaves the mission out
  with that reason. How the stock game does it (read in gta-reversed `CGangWars`, not seen in game): a war starts when
  wars are on and the provocation (one per Ballas or Vagos kill, decaying) goes above
  2.1 while the player stands in a zone where a war may start; the training zone
  limits that to one zone; kills on a mission count only after
  `CAN_TRIGGER_GANG_WAR_WHEN_ON_A_MISSION`; three waves later the enemy strength moves
  to Grove. The mission: sets the gang's strength if the zone has none, training zone
  and specific zone = this zone, kills on a mission allowed, wars on; four gang members
  (ped type of that gang, so the kills provoke) come at the player. Passes when the
  zone is the player's as the game counts it (Grove above 0 and at least Ballas plus
  Vagos); fails if a war started and ended without that. The cleanup clears the
  training limits and switches wars off, then on again if this or any other takeover
  is passed: **the first passed takeover switches gang wars on**, as stock does after
  its first war mission (turf colours appear then; the war state is in the save).
  The generator never targets a zone Grove holds (it would pass at once) and gives
  the zone's own holder as the gang.

## Contacts at their places

A mission's contact (stock ped model from the contact) stands 2 m beside its start
marker, facing it, while the mission is available and the player is within 120 m;
deleted when the player is 160 m away, walks off (`REMOVE_CHAR_ELEGANTLY`) once the
mission is passed. No voice, no cutscene. The launcher thread does it, only when no
mission runs (`missions._contact_ped`, layout version 4, handles at 26944). The marker
of a generated mission is 2.5 m out from the place's door on the street side (else the
nearest street point). Because a contact's missions are a line, one contact stands at a
place at a time. Inferred, not checked: a stale ped handle after a load is harmless (peds are not
saved; handles carry a generation byte). After a pass the contact's next mission at the
same marker makes a fresh ped while the old one walks off.

## The opening

At a new game (`data/story/opening.json`, our words): four help boxes, the first 5 s in,
each next one at least 25 s after the one before was shown, then as soon as no help
box is up and no mission runs: where you are (the start district), the house and its floppy disk, the map and its
blips, the first contact and place. The thread and its stage (global 27200) are in the
save, so after a load it carries on and never shows a box twice (inferred from how the
game saves script threads; not seen). Boxes are up to 200 characters; no cap was found
in our FXT writer, and the game side of the FXT path was not checked (unverified). A box whose blank the
map cannot fill is left out. Built with `missions` on.

## The story generator

Templates are data (`data/story/templates.json`): needs, several titles and several
wordings per line, blanks `{contact}`, `{place}`, `{place2}`, `{district}` filled from
the map (a name that does not fit 100 characters, or has letters the game text cannot
show, becomes the kind word). Choices go by a stable hash of the map id and mission.

| Template | Needs | Compiles to |
|---|---|---|
| delivery | two other story places 300 m to 3 km apart | collect at A, deliver at B in a vehicle, time limit |
| heat | one other story place 300 m to 3 km | collect with 2 stars (3 later in the chain), lose the wanted level |
| chase | a street 150 to 600 m from the contact | chase a stock car with a stock thug |
| defend | a place with open ground (hosts a stronghold: farm, depot, scrapyard, airfield) 200 m to 3 km | defend: hold, protect a ped or protect a van (by hash), 60 or 90 s, 3 to 6 attackers |
| takeover | a box held by Ballas or Vagos within 1.5 km, not used yet | take_over_zone with the holder as gang |
| race | a 1.2 to 4 km course on ordinary streets from near the contact | in-vehicle go_to to the start line, up to 14 checkpoints, the finish; time limit: a **time trial** |
| dealing | three street points 150 m apart in a district within 2 km | collect at the contact, 3 or 4 drops with stars 1, 2, 3, 4 and pay 100, 200, 300, 400, lose the wanted level |

Rules: contacts spread over the map (nearest the start first, then each farthest from
those taken), ordered by distance from the start; short 3 contacts x 1, medium 5 x 2,
long 8 x 3 missions; templates not used yet first, never twice per contact; the story's
first mission is a delivery or heat when it can be. Unlocks: a contact's missions form a
line, and a contact's first mission waits for the previous contact's first. Money:
300 + 250 per km + 100 per place in the chain + a template extra, in steps of 50. Time:
straight metres x 1.4 / 11 m/s + 45 s, up in 10 s (race: 17 m/s, plus 60 s to find a
car). Numbers: free from 64, skipping hand-added missions. Ids:
`mission:g_<template>_<12 hex>`, stable for the map, contact and template.

Storage: the generated documents are kept in the map's model folder
(`story_missions.json`) as the base the override log (layer `story_missions`) is
replayed over. So `edit_mission` and `remove_mission` work on generated missions and
survive regeneration; hand-added missions are never touched; removing one in the middle
keeps the chain (those waiting for it wait for what it waited for). The build with
`--side-jobs ...,missions` compiles what is there.

### Engine functions (CLI `saearth story generate|chain|clear`, MCP same names)

- `generate_story(map_id, size="medium", start=None)`; `start` = `[x, y]` map metres,
  else the last build's start, else the map centre. Scans the story places first if
  needed; offline. Returns
  `{map_id, size, start: [x, y], start_from, chain: [{id, number, template, contact,
  contact_name, place, place_name, unlocks_after: [id]}], skipped: [{template, contact,
  reason}], hand_missions: [id], hand_edited: [id], notes: [str]}`.
- `list_story(map_id)` (read only) returns `{map_id, generated: bool, size, generator,
  start, start_from, missions: [{id, number, title, template, origin: "generated" |
  "generated, edited" | "hand", contact, contact_name, place, place_name, unlocks_after,
  reward: {money}, time_limit_s, objectives: [type], compiles, problems: [str]}],
  removed: [id], skipped: [...]}`, in chain order, hand missions last.
- `clear_story(map_id)` returns `{map_id, removed: n, kept: [id], idle_edits: [seq],
  waiting_on_removed: [id]}`.
- Editing a mission is the existing `edit_mission`, `remove_mission`, `add_mission`;
  undo works through the log.

## Three generated chains (offline, private library copy `local/spikes/m68/library`)

Medium size. Lock Haven with the start of its last build's starter house given; the
other two from the map centre (no build in the copy). Lists in
`local/spikes/m68/chains/`. Format: number, template, contact at place.

**Lock Haven (the test map)**: 64 delivery, Darnell Pettigrew at Fairfield Inn & Suites
(marina to a law firm, 390 s, $1,000); 65 heat, same contact; 66 race, Quinn Dutton at
Rogers Gym (10 checkpoints, 300 s); 67 chase, same; 68 takeover (a Ballas box of the
town), Marisol Underhill at Texas Lunch; 69 dealing (4 drops in a township), same; 70
defend (a storage yard, protect a van), Otis Vance at Clinton Lanes; 71 dealing, same;
72 defend (an auto repair yard), Marty Delacroix at KBR Bingo & More; 73 takeover, same.

**The desert map**: 64 delivery and 65 heat at a fitness studio; 66 defend and 67 chase
at the nightclub (unnamed: kind word); 68 dealing and 69 takeover (a Ballas estate) at a
closed motel; 70 race and 71 chase at a brewery; 72 dealing and 73 heat at a body shop.

**kiruna**: 64 heat and 65 delivery (190 s) at a cafe; 66 takeover and 67 defend at a
housing block; 68 race and 69 chase at a car workshop; 70 dealing and 71 takeover at a
hotel; 72 defend and 73 heat at the ice arena. Two contacts had no usable marker spot
(no door, no street within 80 m) and were passed over.

No template was skipped on any of the three; all 30 missions validate and compile.

## Tested offline

`tests/test_story_generator.py` (synthetic grid town, invented names): every template
used and compiled and walked; the chain shape; money, time and takeover rules (never a
Grove zone); deterministic, and two map ids give different wordings; templates skipped
with reasons on a bare map; numbers around hand missions; the build glue (zone labels
from the plan, contact peds, the opening's four boxes in order, a removal keeping the
chain); the engine functions with an edit and a removal kept over a regeneration, a
hand mission untouched, clear and generate again. `tests/test_story_missions.py`: the
three kinds (from the previous part) and the new return shape. `check` is green.

## Build and shot lists

One build, `local/spikes/m68/m68a` (`local/spikes/m68/build.sh`: the spike 60 flag
set with `--side-jobs firefighter,vigilante,paramedic,taxi,missions,gangs`, from the
private library copy; 1,220 s, exit 0, source tree unchanged during it). Build log: the
four side jobs lifted as in spike 61; all 10 generated missions compiled (10 generated,
0 by hand; none left out), the two takeovers on zones `SZ00268` and `SZ00298`; the
opening with 4 help boxes; gangs: 121 of 340 zone boxes held (Ballas 104, Grove 3,
Vagos 14). Not installed, not run: the work copy was not touched. The two built takeover zones
were checked against the build's own holders afterwards (`gangs zones` on the copy):
both Ballas 25 by rule. The generator now gives the player's gang the zone of the start
the story is made for (a given start too); found after the build, so the built story
was generated with the preview's holders, which matched here.

Shot lists in `local/spikes/m68/` (made by `make_shots.py` from the generated story):
`64_delivery` ... `73_takeover` (one per mission), `opening`, `gangs`, and `firefighter`,
`vigilante`, `paramedic`, `taxi` (as spike 61, `key 2 600`, `toblip`, `killblip`,
`loadblip`). Each says what to expect in its header.

New test-only plugin commands the lists need (not built; `plugin/` untouched):

- `setglobal <offset> <int>`: write a script global (sets the passed flags a mission
  waits for, so each list starts at its mission).
- `peds <name> <x> <y> <r>`: log every ped within r m of the point: model, ped type,
  created by script or game, health (the contact at the marker, gang peds in a zone).
- `zonegang <name> <x> <y>`: log the navigation zone label at the point, its ten gang
  strengths, and `CGangWars` state: wars active, State, State2, Provocation, training
  mission and zone, specific zones.
- `killblip <name> <r> red`: the existing command limited to red-blipped (threat) peds,
  so a defend's protected ped (blue) is spared.
- `killwave <name> <r>`: a pistol hit from the player on every ped of the current war's
  attack wave within r m (their peds may carry no script blip).
- `killgang <name> <r>`: a pistol hit from the player on every Ballas or Vagos ped
  within r m (provokes a stock war in the gang look list).

## Parked

- Street race opponents: the race is a time trial. Real opponents would need stock cars
  driven along our checkpoint list (`CAR_GOTO_COORDINATES_RACING` per checkpoint, or a
  recorded path); not tried from a generated script.
- The contact ped is always created as a male civilian ped type; female models keep
  their look but not the female ped type.
- A takeover's gang comes from the zone holders when generated; if the zones change at
  a later build, the mission adds its gang to whoever holds the zone then.
- The desert map and kiruna chains start from the map centre until they are built.
- The opening's second box (the floppy disk) assumes safe houses with saving on; it is
  shown whatever the build's house switches are.
- After a pass the next mission of the same contact spawns a second ped of that contact
  while the first walks off (visible double for a moment).
- Story-place rules picked a business marked "(Closed)" as a contact place and a canyon
  as a pickup place on the desert map: rule fixes outside this goal.
- The opening and contacts were not seen in game; nor were the three kinds.
