# Spike 113: independent review of the story, payout and progress-transfer work

Date: 2026-12-26. Engine: branch `story-review` on `main` at 0a213d7 (generator 41,
story generator 6, unreleased). Asked for by the handoff in `docs/story-continuity.md`
("Questions to resolve first"), which the owner had another assistant write before he
came back to this one: "Pick up where I left off".

**Nothing here was run in game, in the desktop app or in a browser, and no map was
built**: the owner was playing another game on the computer. Below, **tested** means a
unit test or a script compile, **audited** means `tools/spikes/story_audit.py` on cached
maps, **read** means code or records only.

## What was run

Four reviews, one per question, each in its own worktree, then merged. On the merged
branch: `python tools/dev.py check` passed (2,818 tests, 16 skipped; ruff and mypy
clean; the Rust checks skipped, no cargo), the app's type check passed (211 files, no
errors), and the audit passed on the ten cached maps of the dev library (a private copy;
the dev library was not written).

A fresh environment took mypy 2.5.0 and failed the type check on 22 errors in files
nobody had touched; the main checkout has 2.4.1. The pin is now `>=2.4,<2.5`.

## 1. Can a player on the required route recruit before the finale?

On a generated story nobody edited: yes (audited: ten maps, sizes short, medium and long,
with every shop and with no shop door; respect 12 on the compiled main route in every
line; tested: a sweep of 384 made-up sparse maps, 42 of them with no finale, which the
existing build note covers). Why 12 is enough is on record: `scm/missions.py` (the
respect total), spike 88 PT-8 (measured in game on 0.7.10), `data/story/templates.json`.

After a hand edit: no, until this fix, and the build said nothing.

- Saving any edit in the app's mission editor sent the reward as money only, which
  dropped the respect, even on a title-only edit. Fixed in `StoryPanel.svelte`.
- Moving the carrying mission to the end of its contact's chain made it optional.
- A removed carrier whose next candidate had an edited reward left the route without
  respect.

The build now reads the compiled route (after missions left out, removals, moves and
reward edits). Under 10, the first required generated gang mission (else non-errand)
whose respect no person set gets the 12, with a build note; when none can, the note says
recruiting does not open on the main route. Respect set by hand is never changed.
Generated stories do not change; compiled scripts change only for maps whose route had
lost the respect. Tests: `engine/tests/test_story_recruiting.py`.

## 2. Can a retry pay objective cash twice or lose a contact?

Objective cash was paid again on every retry, in story missions and board jobs (tested):
failing, dying or being busted after a paying objective kept the cash and the mission
stayed open. No case was found that loses a contact, leaves the mission flag set or
mixes the board and campaign counters (tested and read; the table is in the commit
`78ccb6f` and its tests, `engine/tests/test_mission_retries.py`).

Changed, **as a default the owner has not ruled on**: objective cash is added to the
reward and paid once at the pass. The money view uses the same figure. A board job that
contains a zone takeover is refused at compile time (it would switch gang wars off).
Compiled scripts change for every generated story.

## 3. Does the transfer preview agree with a save when mission numbers change?

No defect found in the save reader, the matching or the guards (tested with two layouts
of one story: a mission added in front, one removed, two swapped, one edited, a new
prerequisite; houses added, removed and reordered; a zone relabeled, one resized, one
removed; four deliberate breaks of the code each failed tests). Damaged and foreign
slots are refused before any snapshot is written. A cleared snapshot gives the same
script bytes as a build that never had one. `.gitignore` now names save slots, the
snapshot and the save index.

Read only, in place: 14 development saves. All pass the format checks; none has an
index, so every one previews as cash only. Bellefonte's zone plan matches all 331 boxes
of a real save of that build. The owned-house flag moved from position 8 to position 1
between two Lock Haven builds: matching by id, as built, is what keeps the right house.

## 4. Does the wizard keep an empty Custom setup?

It did, by the wiring and not by design: the setup was worked out from the switches at
each load and the presets lived only in the app. A Custom equal to a preset came back
as the preset; Story with a betting shop added later came back as Custom; the first save
line on a fresh map could be for the old settings; the Library's panels did not refresh
each other; unticking the Library's story box wiped the vehicle jobs.

Changed: the presets are engine functions (`get_gameplay`, `set_gameplay`; CLI `saearth
gameplay show|set`; MCP), the chosen setup is kept in `<map>/gameplay.json` beside the
recipe (not a build input: `test_the_setup_is_not_a_build_input`), the panels refresh
each other, and the Library's story box changes only missions and gangs. A map that
never had a setup chosen shows none; Story is not applied to it.

## Defaults taken, and the owner's rulings

Ruled by the owner on 2026-12-26, the same evening: item 1 "I would've asked for the
same"; item 2 (he was asked it as "stored beside the recipe, so it does not travel with
a shared recipe") "indeed"; item 3 "thats fine"; item 4 (left as it is) "sounds good".
Item 5 was not put to him and stays open.

1. Objective cash at the pass, not along the way with a deduction on failure.
2. The setup beside the recipe, so it does not travel with a shared recipe.
3. An older map with no setup stays unset.
4. A story with only a work contact: the generator gives no recruiting respect, an older
   step in `api/storygen.py` adds it. Left as it is.
5. War activation follows the destination's takeover flag; a matched zone box overwrites
   the destination's gang strengths.

## Not verified

Everything in game: the one payment and the sum shown at the pass; recruiting after a
moved carrier and its hint; the build notes in the app; a real indexed save of a
generator 41 build read against its index; the new-game defaults after a transfer. In
the running app, the ten click paths below.

1. New map, Build: Story is pressed. Custom, untick all, Back, Next: still Custom, empty.
2. The same through the Library and back, and after an app restart.
3. Custom with exactly the four vehicle jobs, leave, return: Custom, not Free Roam.
4. Story, Free Roam, Story: the same missions return; watch the save line each time.
5. Make a story, make a different one, clear: the save line and paid jobs update.
6. No betting shop on Story: the note shows; not on Free Roam. No safe house: its note.
7. Library, Free Roam map: tick and untick the story box; the vehicle jobs stay.
8. Library: toggle betting in the money panel; the build panel's save line refreshes.
9. `saearth gameplay set <map> roam` with the wizard closed; open it: Free Roam.
10. An older map with jobs set and no `gameplay.json`: worked out, nothing written.
