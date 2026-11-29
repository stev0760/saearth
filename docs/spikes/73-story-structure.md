# Spike 73: story structure, the way the base game paces it

Running note (where the work is; newest first):

- 2026-11-29: engine, data and app done and checked offline (first commit). Next: one
  full build of the private Lock Haven copy from a frozen snapshot, then the unattended
  proof run when `local/game-ok` exists (it did not at the start).
- 2026-11-29: started. Private library copy at `local/spikes/m73/library` (Lock Haven
  without its build folder; the cache and catalogue copied).

Date: 2026-11-29. Lane: `generate/story.py`, `data/story/`, `scm/missions.py`,
`scm/storymissions.py`, `api/story*.py`, `app/src/lib/StoryPanel.svelte`. Goal: the
owner's "Story structure" section of `docs/PLAN.md`. Words: **seen** = in the game,
through `tools/spikes/run_unattended.py`; **read** = gta-reversed or the user's own
files as documentation; **inferred** = reasoning, not checked.

## 1. Chains per contact

Rules (`generate/story.py`, numbers in `data/story/templates.json`):

- A few contacts spread over the map (as before: the one nearest the new-game start
  first). Each gives a **chain**: a line of missions; the player goes back to the same
  contact for the next one. Sizes: short 3 contacts x 2, medium 4 x 3, long 6 x 4
  (before: 3 x 1, 5 x 2, 8 x 3), plus the errands below in the first chain.
- **A contact's chain opens the next contact's**: by default when the contact before
  has one mission left (`chain.next_contact_opens` = `one_left`; `after_last` and
  `after_first` are the other choices). So at most two contacts have work at once, and
  each has one mission to give at a time: one icon, one person standing there.
- Each contact's first mission opens with two or three lines from the contact (the
  `briefing` field of a mission, shown one after another at the start).
- The same template never twice for one contact; a title is not used twice in a story.

**Contact icons** (the owner's table, stock icons only). Every mission of a contact
shows the contact's icon: the stock single letter where the contact's name starts with
C, D, R, S, T, W or Z, else the icon of the contact's first mission kind. The sprite
numbers come from gta-reversed `RadarBlipFileNames` and each was looked at, decoded from
the user's own `hud.txd` (read): C = 12 (`radar_CatalinaPink`, a pink C), D = 24
(`radar_MadDog`), R = 34 (`radar_Ryder`), S = 38 (`radar_Sweet`, white), T = 42
(`radar_TorenoRanch`, a tan T), W = 46, Z = 47. Not used: 13 is "CV", 16 a C with a
badge, 36 a red S (the school), 40 "TT", 8 "BS"; the white single T (`radar_toreno`)
is in the texture file but in no sprite slot. A mission without a contact keeps its
kind's icon; an errand without a contact shows its shop's icon.

**Introductions.** When a later contact's first mission appears, a help box says
"New contact: {name} at {place} has work for you. Look for their icon on the map."
(once: shown when the start blip first goes up, whose flag is in the save). The story's
first contact is introduced by the opening's last box.

## 2. The premise and clear starts and ends

- The opening (`data/story/opening.json`, 5 boxes now): "You wake up in {district},
  {city}. A minute ago this was Los Santos. ...", "Gangs have taken over {city}. The
  Ballas hold most of it. You and Grove Street are here to bring the place back to
  order.", the save disk, the map's icons, the first contact. `{city}` is the map's own
  name: the recipe name up to its first comma ("Lock Haven, PA" gives "Lock Haven"),
  else "this town".
- The story's first mission's briefing says it again from the contact's mouth ("The
  Ballas and their friends run the streets here now. Grove Street wants it back.").
- **Start:** the title in the stock story-mission style: style 2, bottom right. Counted
  in the user's own main.scm (read): 131 title prints use style 2 (`SWEET_1`,
  `INTRO_1`...), the side jobs use 5 (`TAXI_M`, `FIRE_M`), "MISSION FAILED" 1. Before,
  our missions used 5.
- **End:** the stock `M_PASS` ("MISSION PASSED!" with "$reward" under it) through
  `PRINT_WITH_NUMBER_BIG`, `M_PASSD` when there is no reward, the stock passed tune,
  then the money; a failure prints the stock `M_FAIL`. Both keys read from the user's
  own `american.gxt`, not written. Before: our own "JOB DONE" / "JOB FAILED".

## 3. Errands at the map's own shops

The first contact's chain has the size's errands (short 1, medium 2, long 3) between
its other missions: eat (Burger Shot, Cluckin' Bell or the pizza place), a haircut, new
clothes, a tattoo, in that order of preference, only kinds the next build makes doors
for: the build options' shop list (`TESTED_SHOPS`; barbers and clothes shops only when
the map's `untried_shops` setting is on). On Lock Haven by default: eat and a tattoo.

New objective `shop` `{service, at, pick}`: a blip on the door, then: the player is in
an interior (`GET_AREA_VISIBLE` not 0), the money (`STORE_SCORE`) goes down while inside
("Buy something at the counter."), and the player is back outside ("Done. Head back
outside."); leaving without buying starts the objective over. At build time the blip
goes to the outside of the door the build made for that shop's spot (else the nearest
door of that kind within 300 m); a build without such a door leaves the errand out.

**A mission left out at build time no longer breaks the chain**: the build glue now
passes its wait on (what waited for it waits for what it waited for) and compiles those
missions again. Before, only the generator and hand removals did this.

## 4. Difficulty by rule

Six rows in `templates.json` (`difficulty.rows`); the n-th mission that is not an
errand, of the size's planned count, takes row n x 6 / planned, so every story climbs
from row 0 to row 5 whatever its length. Per row: timed legs (road metres / speed x
time_factor 1.0 down to 0.75, plus a margin 40 s down to 20 s; before: x 1.0 + 45 s),
wanted stars on a heat job 2 to 4, chase speed 22 to 32 m/s and escape distance 350 to
250 m, defend 3 to 8 attackers with pistol, uzi, then shotgun for 60 to 120 s, dealing
3 or 4 drops, takeover 3 to 5 gang members. The first rows are already a little harder
than before ("solid, a bit easy").

## 5. Control for the user

- **Story number**, kept in the recipe (`settings.story.number`), so a shared recipe
  gives the same story. Number 0 makes the same choices the generator made before
  numbers existed (same ids where the same contact gets the same template); another
  number changes the first contact (one of the three nearest the start), the template
  order, the places, titles and wordings, and every mission id (so hand edits of the old
  story do not land on unrelated missions of the new one; they stay in the log, idle).
  `make_different_story` moves to the next number.
- **One mission**, engine functions with the same names in MCP and the CLI
  (`saearth story remake|move`): `remake_mission(map, mission, what)` with what =
  `place` (same kind and contact, other places), `kind` (another kind, errands
  included, from the same contact) or `contact` (another contact gives it, a contact
  not yet in the story first); its reward and its place in the chain stay; recorded as
  one hand edit, and each call gives another one (a variant counter from the log).
  `move_mission(map, mission, earlier|later)`: the mission trades places with the one
  it waits for, or with the next one waiting for it; what waited for one now waits for
  the other. Changing the title, reward and time limit is the existing `edit_mission`;
  removing is `remove_mission`.
- **The app's story panel**: the missions in the order they can be played, grouped by
  contact; per mission Change (title, reward, time limit; 0:00 means none), Make again
  (other place / other kind / other contact), Earlier, Later, Remove (with a
  confirmation); "Make a different story" (with a confirmation) and the story number.
- **The build panel** shows `story_note` when a build made a story by itself.
- **Fast rebuilds**: hand edits of missions (layer `story_missions`) and the `story`
  setting are now inputs of the script only (`build/stages.py`): before, every mission
  edit changed the stored world's key and forced a full rebuild.

## What changes for unchanged inputs (rule 8)

- Story generator version 3. A story generated again for the same map comes out
  different (chains, errands, briefings, difficulty, sizes).
- The compiled script changes for unchanged mission documents: the title style, the
  stock passed and failed texts, contact icons on start blips, the new-contact help.
- The opening changes (5 boxes, the city name).
- The build's own generator version was not changed; the engine code digest changes
  anyway, so the first build after this is a full one.

## Tested offline

`engine/tests/test_story_structure.py` (synthetic map, invented names): errands in the
first chain at the map's shops, none without shops (with the reason); briefings with
the premise and the city name, an introduction for each later contact; difficulty rows
rising; story numbers (same number same story, another number other ids); contact
icons (letters, first-mission kind, errand shop icon); play order, swap and passed-on
waits; remake by place, kind and contact (deterministic, valid); the build glue (an
errand's blip at its door, an errand without a door left out with the chain kept whole,
one icon per contact, introductions on later contacts' first missions only, the stock
passed text, the title style); the engine functions (number kept in the recipe, a
different story, two remakes giving two missions and kept over a regeneration, a move).
`test_story_generator.py` updated for the new chain rule and opening.
