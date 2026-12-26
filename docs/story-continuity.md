# First story playthrough and progress transfer

Unreleased, 2026-12-26. Generator 41, story generator 6. Offline verification only.
The next milestone is a complete Lock Haven run on the work copy. No release decision yet.

## Claude handoff

Start with an independent review. The previous project status commit is `ba6c09c`.
Use `git diff ba6c09c..HEAD` to inspect the implementation at handoff. The latest
packaged release remains 0.9.1 with generator 40. An installed release will not
exercise these changes. Leave the game, desktop and work copy alone while the
owner is playing other games. Live testing is deferred.

The goal for a future X and forum reveal is a first playthrough that holds up
after the player recognizes their hometown. The owner chose to preserve the
opening, keep side missions optional, guarantee recruiting on the main route,
offer a recommended Story setup alongside Free Roam and Custom, and support
carrying progress across incompatible rebuilds. The cash-only fallback for
unindexed saves and the persistent New Game snapshot are implementation choices
for review. The owner has not signed off on the runtime experience.

### Questions to resolve first

1. Can a player who follows only required contacts actually recruit before the
   finale? Compare the generated graph with the final compiled graph after shop
   omissions, hand edits and prerequisites are resolved. Check short campaigns
   and sparse maps. The audit checks generated documents before placement.
2. Can retries duplicate objective cash or leave a contact unavailable? Check the
   board and campaign counters independently. The payout table assumes one pass.
3. Does the transfer preview agree with a real indexed slot after mission numbers
   change? Check source and destination IDs, house order, district bounds,
   respect and war activation. Confirm a changed preview is rejected and clearing
   the snapshot restores a clean start. Keep save files out of Git.
4. Does the wizard preserve an intentional empty Custom selection on revisit?
   Verify that switching modes, regenerating a story and returning from the
   Library keep build settings and compatibility messages in sync.

Use the [live checklist](#review-and-live-test-handoff) when the owner is ready.
Record each run in `docs/spikes/` with map, story number, build IDs, steps,
observed results and remaining uncertainty. Update the gap register from evidence.

### Later directions for discussion

The owner already sees emergent police pursuits in stock behavior. Inventory
existing behavior before proposing scripted encounters. A useful next experiment
would be an event tied to a local landmark or a district changing hands. Compare
that with varying the shared finale sequence across regions. For a later visual
pass, focus on procedural street detail and lived-in places within the existing
art style. These are candidates for planning after the playthrough.

### Review of 2026-12-26 (offline)

The four questions above were reviewed and what they found was fixed: `spikes/113`.
What was built after it: `spikes/114`. Both list the defaults taken while the owner
was away, which are his to rule on, and what is still to see in game.

A build that uses transferred progress has a script of its own, so the game keeps its
saves in a separate folder: saves of the same map built without the transfer do not
show while it is installed. Clearing the starting progress and building again brings
those saves back (if nothing else changed) and puts the saves made with the transfer
aside; no save is deleted.

## Player experience

The chosen place is the story. The Ballas have moved into the player's region. Local
contacts, errands and paid jobs give the player reasons to cross it before striking
the Ballas stronghold. The opening stays intact. Finishing the main route leaves
unfinished contacts, income, jobs and territory in play. The ending makes no promise
that every rival district is green. Stock police pursuits can still happen independently.

- The new map wizard recommends Story when a fresh map first reaches Build without
  job settings. It enables missions, gangs, work, income, all four vehicle jobs and
  betting if a shop was picked. A pick can still fail to get a usable door.
  Build generates a medium campaign if none exists. Review placement warnings.
- Free Roam keeps taxi, firefighter, paramedic and vigilante. Custom allows individual
  settings. Missions imply gangs. Switching away from Story keeps generated documents
  for reuse. Resuming a wizard respects existing choices.
- For an older map, explicitly make the story again to get the new generation rules.
  Keep the same story number if comparing versions. Review hand edits and prerequisites.
  Back up your map before regenerating. A rebuild alone keeps existing story documents.
- The generator walks backwards from the finale through prerequisites. The first
  required gang mission, or a required non-errand fallback, gets 12 respect and a
  recruiting hint. Optional chains can be skipped. Missing shop missions can be
  bypassed at compile time. A circular chain stops compilation. Sparse maps may
  lack a playable finale. Check the build notes.
- The finale targets Ballas territory or falls back to a defensible location where
  possible. Other districts can belong to Vagos. Visiting a takeover zone already
  held by Grove counts without repopulating it with rivals.
- The money view separates completion rewards from objective payments. A repeatable
  board job pays cash and registers its title without setting a story completion flag
  or adding campaign progress or recruiting respect. A repeated random draw advances
  one position when the board has multiple jobs.

## Moving progress on the same map

Compare the build panel's estimate with the actual result after building. Identical
fingerprints share a save folder. Generator 41 includes the layout signature in the
fingerprint, so expect a new folder on the first upgrade. Keep old saves and indexes.

1. Build the destination with the desired story, houses and gangs. Leave any older
   saves in the work copy. Open **Transfer progress from another build**.
2. Select a build and slot, preview it and check the matched and omitted counts.
   If there is no source index, only cash can transfer. Cancel by leaving the panel.
3. Choose **Use this progress for New Game**, rebuild, install in the work copy and
   choose **New Game**. A completed mission suppresses the opening. A cash-only start
   still gets the opening. Save to an available slot in this build.
4. The snapshot sets defaults for **every New Game** on this build. Subsequent play
   does not refresh the snapshot. To start fresh, clear starting progress, rebuild
   and reinstall. If a later layout change blocks a build, clear the snapshot,
   build the new destination, preview the source again and repeat.

### Data and boundaries

- Local app API only. `preview_progress` enumerates
  `saearth-saves/<map>/<16-hex-build>/GTASAsf[1-8].b` under the work copy.
  `set_progress_transfer` checks the reviewed result again under the build lock.
  No slot is patched, copied into another build or deleted.
- The library map holds `save-index/<build>.json` with compiled mission numbers,
  prerequisite IDs, rewards, war flags, ordered house IDs and labeled zone bounds.
  Retain this directory when backing up a map. The reviewed snapshot lives in
  `model/local_progress.json`. It changes build inputs. Keep it private and clear
  it before building or sharing a map intended for a fresh playthrough.
- Format 1 recognizes a 202752-byte PC 1.0 layout, additive checksum, BLOCK markers,
  43808-byte script globals and map save gate. Script, zone and player blocks use
  zero-based indices 1, 10 and 15. Unrecognized layouts are rejected. Five local
  Lock Haven development saves were inspected read-only. They predate the index.
  The richer transfer has synthetic coverage and still needs a real indexed save.
- Cash replaces starting money. Completed IDs require all their destination
  prerequisites. A matching ID retains completion even if its content was edited.
  Mission respect is reconstructed from matched source rewards. War activation
  follows matched takeover missions. Owned houses match by ID. The three gang
  strengths require the same zone ID and all six bounds. A changed label is fine.
- No running scripts, positions, vehicles, weapons, clothing, general stats,
  collectibles, side job records or accumulated income pickups are transferred.
  No cross-map import. Raw progress flags from an unindexed build are ambiguous.

## Offline evidence

On 2026-12-26 the full offline run passed 2,742 tests with 48 skips and four
warnings. The focused run including the additional preset round-trip test and
board assertions passed 104 with one install-dependent skip. Ruff and mypy
passed (571 source files). Svelte check reported zero errors or warnings.
The final pre-commit run of `python tools/dev.py check` included tests reading
local game files and used the native DXT encoder. It passed 2,775 tests with
16 skips and four warnings. Cargo was unavailable, so the separate Rust checks
were skipped. No game launch, install, full map build or live save transfer was
performed.

From the repository root with the project virtual environment installed, run
`.venv/Scripts/python.exe tools/spikes/story_audit.py lock-haven-pa`. Additional
cached map IDs can follow. Each needs story places, blockers, districts and an
existing campaign. This generates in memory using the cached size and story number,
validates and compiles generated missions, checks the required respect and finale
opponents, and compiles paid jobs. It does not run the full placement pipeline,
simulate the game or prove that a route is traversable.

| Cached map | Required incl. finale / total | Completion cash | Objective cash |
| --- | ---: | ---: | ---: |
| lock-haven-pa | 11 / 14 | 63,950 | 2,500 |
| bellefonte-pa | 11 / 14 | 54,700 | 2,900 |
| cochem | 11 / 14 | 56,800 | 2,450 |
| kiruna | 11 / 14 | 44,450 | 2,800 |
| astoria-or | 11 / 14 | 44,400 | 1,900 |
| graaff-reinet-south-africa | 11 / 14 | 41,300 | 2,050 |
| nafplio-greece | 11 / 14 | 105,200 | 2,900 |
| new-freedom-shrewsbury | 22 / 27 | 125,750 | 4,850 |
| red-lion-dallastown | 22 / 27 | 86,300 | 4,050 |
| york | 22 / 27 | 66,550 | 6,250 |

All ten had 12 paid variants and a destroy, ambush, takeover, lose wanted and
deliver finale. Totals assume one successful required run, excluding optional
missions and board jobs. Reward scaling varies with local house prices. The shared
finale structure is a good candidate for later variation after the loop works.

## Review and live test handoff

Review `generate/story.py`, `api/storygen.py` and `build/glue/sidejobs.py` together.
Check omitted shops, edited rewards and short stories. Trace the takeover branch and
job bookkeeping in `scm/storymissions.py` and `scm/economy.py`. For continuity follow
`api/continuity.py` through `build/continuity.py`, `build/pipeline.py` and
`scm/minimal.py`. Tests live in `engine/tests/test_continuity.py`,
`test_story_generator.py`, `test_story_missions.py` and `test_scm_economy.py`.
Review wizard resume and refresh behavior in GameplayPanel, BuildPanel and
ProgressTransfer. Run the offline suite with `.venv/Scripts/python.exe -m pytest engine/tests -q`
and the app's Svelte check. Keep game and network tests opt-in.

When the owner is ready for live testing, use the work copy only.

1. Start Lock Haven Story. Check the unchanged opening, town names, reachable first
   contact, board and home save marker. Record build ID, story number and start cash.
2. Skip three optional missions. Check the recruiting hint and actually recruit a
   member before the finale. Fail and retry a mission with an intermediate payment.
   Record cash before and after each objective, failure, retry and final payout.
3. Do consecutive board jobs. Check variety, cash, unchanged campaign progress,
   then buy a house, collect income, save and reload. Check contacts and property.
4. Try the last district both enemy-held and previously captured. Confirm the
   Ballas fight, wanted escape, final delivery and reward. Save and reload after
   the finale. Confirm optional contacts, gang wars and jobs remain available.
5. Keep a known indexed slot. Test a compatible rebuild and then a script change.
   Preview, transfer and compare cash, recruitment, mission markers, property,
   territory and war activation. Save and reload the new game. Verify the old
   slot is unchanged. Clear the snapshot and check a fresh opening.
6. Check Free Roam, Custom with every job off, wizard resume, missing shop and
   missing safe house warnings. Repeat on a contrasting region after Lock Haven.
   Record findings before adding new scripted encounters or changing art direction.
