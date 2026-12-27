# Spike 104: 0.8.7 and story generator 5, reviewed after the release

Date: 2026-12-13. Test place: Lock Haven (docs/test-places.md). Engine: `main` at
6c413be (0.8.7, generator 35, story generator 5) and the changes of this note on top.

**What was seen in game:** only the owner's own play of the first few story missions on
Lock Haven at 0.8.7, in the smoke copy (`local/spikes/smoke/work-copy`, one save in
play there). The assistant built nothing and ran nothing in game for this note.
Everything else here was read in the code and the data, or checked by a script over the
data files.

## How 0.8.7 came about

The owner had another model rewrite the story features and go straight to a release
(commits 95fb726 to 6c413be, 2026-12-12). The same release took in the whole batch of
spike 102 and spike 103 under one generator number, 35. The tag is pushed; CI and the
release workflow passed; the GitHub release is a draft. No map build and no game run is
recorded for it. The car park work of spike 102 (item 6) is not in it.

## The owner's verdict so far (2026-12-13)

A few missions in: "solid". The writing and design are "drastically better" than
generator 4, more coherent, funnier and closer to the base game; the old story "had
absolutely zero character". In places the new lines read as machine writing; he will
revise them by hand.

Later, for the record: on 2026-12-14 the text of all three story files was rewritten
in a drier voice after his review (704fed4; rules in `docs/story-writing.md`). On
2026-12-15 he played a generator 39 build of Bellefonte in his play copy, the first
build he played that carries the rewritten text: "bellefonte is great. this is really
coming together". He said nothing about the story text itself or about any single
mission, so the rewritten lines have no verdict from him yet, and the list "Never run
in game" below stands.

## What the review found

Read and checked, not played:

- Choices stay seeded by hash; nothing unseeded was added. New objective points
  (`enemies_at`) go through the reach check as the others do.
- All 701 text strings of `data/story/personas.json` and `templates.json`: plain
  ASCII, no blank the generator does not fill, and every objective, briefing and
  closing line fits 100 characters with the kind words in its blanks. With names of
  ordinary length (a 21-letter place, a 17-letter contact) 10 of the 520 patterns
  with blanks fall back to a kind word.
- `python tools/dev.py check`: 2408 passed, 16 skipped.

Never run in game, to watch in play:

- The `ambush` objective, the `destroy` objective with several vehicles, and the
  closing line printed before "JOB DONE".
- The finale: a wreck, an ambush, a zone takeover (or a yard to hold), losing the
  wanted level and the way home, in one mission. A takeover in the middle of a mission
  has no record of being played.
- A briefing now opens every mission, not only a contact's first, at 3.5 s a line
  (4.5 s before).

## Changed without the owner's word

His to keep or change; nothing here was touched:

- Money: the base pay of `heat` 200 to 250 and of `race` 300 to 350; `destroy`,
  `ambush` and tour stops pay on their own (150 a step, 500 in the finale); the finale's
  base is 1,000.
- Difficulty: a delivery's pickup gives a wanted level from the third difficulty row;
  the fleeing car's class rises with the rows (`chase_tier`).
- The job board (`data/services/economy.json`) also offers sabotage, ambush and tour.
- `heat` is shown as "Smash and grab" and has a third objective (take it somewhere).
- Icons for the new templates: finale 38, sabotage 55 (the chase's car), ambush 19
  (the defend flag), tour 51. The icon table's note says the owner decided the icons;
  these four he did not.
- The contact name lists were replaced, so a story made again has new names.
- Words from the base game: the first opening box starts with a line CJ says in the
  base game, and lines name Tenpenny and Sweet. `opening.json` says the boxes are our
  own words.

## Fixed in this session

- The explanations the rewrite dropped are back: the module note of
  `generate/story.py` (pacing, unlocks, where missions go, voice), `remake_mission`,
  `_course`, `_dijkstra`, the clearances of the reach check, and the premise in
  `data/story/opening.json`. No behavior changed.
- `docs/STATUS.md` said the 2026-12-12 batch was unreleased and the generator not
  bumped; it now says what 0.8.7 holds.

## Editing the writing

The rules for the voice (set by the owner on 2026-12-14, when the text of all three
files was rewritten) are in `docs/story-writing.md`. Read them before adding a line.

Two levels. The first changes what the generator writes on every map; the second
changes one map.

**The generator's lines (every map).** Three data files, plain JSON, in `data/story/`:

- `opening.json`: the five help boxes at a new game.
- `personas.json`: `roles` maps a contact's role to a persona. Each persona has
  `first` (the story's first briefing), `contact` (a contact's introduction),
  `mission` (a short exchange per template), `outros` (closing lines) and `prefers`
  (templates the role likes). `place_lines` holds objective lines by the kind of place
  (church, bar, farm and so on).
- `templates.json`: for each template its `titles` and objective `lines`; also the
  errands, the fallback briefings, the new-contact help lines and the finale.

Each entry is a list of alternatives; the generator picks one by hash, so adding,
removing or rewording alternatives is safe. A briefing is a list of lines, each shown
on its own. The blanks are `{contact}`, `{first}` (first name), `{home}` (the
contact's place), `{place}`, `{place2}`, `{district}`, `{city}` and `{prev}` (the
contact before). Keep to plain ASCII; an objective, briefing or closing line has 100
characters after filling, a help box 200. A line that runs over with the real names
loses a name to its kind word ("the church"), and over that it is cut, so leave room.

Then make the story again (the Story panel, "Make the story again", or
`python tools/dev.py engine story generate <map>`) and build the map: the lines are
written into the game's text at build time. A mission edited by hand on a map keeps
its edit when the story is made again, so it does not take new lines from the files.

**One map's missions.** In the app's Story panel, or through the assistant
(`list_story`, `edit_mission`): a mission's `title`, `briefing` (up to 4 lines; 5 from story generator 8),
`outro` and each objective's `text` are fields of its document. The edit goes into the
map's override log and shows at the next build.

## Lamps on bridges (owner, 2026-12-13; first reported with the dense city test)

The owner: street lamp poles on bridges stand with their base half-way below the
bridge. PLAN had it from 2026-11-28 ("Street lamps on highway bridges stand at about
half height"), never handled.

Cause, read in the code and in the catalog of the dev library: the bridge stage gives
each lamp the height of the parapet top (`generate/bridges.py`, `_lamps`), and the
build wrote that height as the model's origin. The origin of `lamppost3`, the lamp
every preset names, is at mid-height: its lowest vertex is 3.874 m below it. So 3.9 m
of a 7.7 m pole hung below the parapet. Street props never had the fault: they are
placed by the model's lowest vertex (`props`, `footprint.z_min`).

Fix: `bridges.lamp_origin_z` lifts a bridge lamp by its model's lowest vertex, the
props' rule, and the build uses it. One unit test. Not built and not seen in game;
the generator number is not bumped (the next build that is to be released bumps it).
