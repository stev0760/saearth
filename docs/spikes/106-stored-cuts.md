# Spike 106: two more stored cuts, so common edits stop forcing a full build

Date: 2026-12-13. Test places: Lock Haven and Cochem (docs/test-places.md). Engine: this
branch on top of `main` at bbe6e06. Step 1 of "Rebuilding only what an edit touches"
(docs/PLAN.md), the pipeline half; the design study is
`local/rust/incremental-design.md` (untracked).

**Nothing here was run in game.** The game was never started and no work copy was
touched. Every build ran in a private copy of a library (`local/rust/lib-cuts`, copied
from `local/rust/library`), from a frozen copy of the code (`local/rust/cuts-snap`),
while another agent was building on the same machine; the two maps' gate chains also
ran side by side. Times move by tens of seconds between runs for that reason.

## What changed

The world stages (everything before the shops) were one function, `_world`; they are now
three, split at two new cut points, and `_run` carries on after the latest cut whose
key still matches:

| Cut | Before stage | Stages before it | Stored |
|---|---|---|---|
| `terrain` | buildings | elevation, roads, water, banks, road surface | state only |
| `streets` | props | + buildings, streetscape (with the fuel and map-edge plans) | state only |
| `world` | shops | + props, zones, kit, ground, forest, tiles, ring, models, files, paths | state and output folder |

The places are the design's. The code showed nothing better: the props stage filters
removed props only after it has placed them, so a cut between props and kit would keep
only props (10 s) for a kit edit, and would need a cut inside the props stage for a prop
edit. Nothing is written into the output folder before the tiles stage (`maps.mkdir` is
the first write), so the two new cuts store their state alone, and no output file is
stored more than once (the world cut's copy, as before).

How the state crosses a cut: each segment function returns its locals; the driver
merges them over the state it was handed (a name a later stage set wins, as in one
function) and keeps the names any later stage reads (`_CUT_STATE`, from the segment
signatures and `_finish`'s). The names each segment reads from earlier ones were found
by an AST pass over the old `_world` (loads in a segment of names stored in an earlier
one, comprehension and closure scopes handled, augmented assignments checked by hand:
`sign_note` was the one that crossed). `opts` (the building preset is set in the first
segment), the game folder and library as text, the recipe, the map entry and its edits
are taken from the build's own inputs after every cut, never from a stored one: the game
folder and library are plain strings that the path pickler would not rebind.

A full build goes through every cut: it saves the state, loads it back and runs the next
segment on the loaded state, so a build that carries on from a cut and a full build run
the later stages on the same kind of state.

## The keys

Each cut's key is the world key (generator, engine and library versions, code digest,
options, recipe, edits) taken over the cut's own view of the inputs, and the stages
before the cut run on that view, so what the view hides cannot be read by them. Edits
are now keyed with their sequence numbers (orphaned road and rail edits carry them into
the findings); the store format is 3, so the stores of format 2 are not used.

**terrain** (`stages.terrain_view`):
- Options: all of them (the stages read many; a wider key only costs speed).
- Recipe: everything except the setting `safe_houses`. Read in the code: the stages read
  the settings `biome` (`farmglue.choose_biome`), `locale` (`map_locale`),
  `streaming_memory_mb`, the presence of `driving_side` (a log note), the centre, and
  the options. `safe_houses` (garage choices) reaches no option
  (`BuildOptions.from_recipe` does not read it); its other keys are read only by the
  buildings stage (`housesglue.preselect_garages`).
- Edits: every layer except `buildings`, `name_signs`, `service_spots`, `props` and
  `kit`, plus the deleted buildings as plain deletes (one per id, sorted). Read in the
  code: the stages hand `inputs.edits` to `apply_road_edits` (layers `roads` and
  `junctions`), `railway.plan` (`rail.rail_edits`: `railways`), `streetglue.grade_banks`
  (`banks.bank_heights`: `banks`) and `deleted_features(edits, "buildings")` (the
  outlines that keep rivers off buildings); they take no map entry and open no edit log
  of their own. A building deleted and set again is not deleted, so the key is the set
  `deleted_features` gives, not the raw building edits. A layer not named (a new one)
  stays in the key.
- Files: every file the stages opened (the existing audit hook), as before.
- Guard: a cut whose stages opened the map's recipe or edit log themselves is not
  stored (`stages.DIRECT_READS`): for the terrain cut nothing is allowed.

**streets** (`stages.streets_view`):
- Options and recipe: all of the world view's.
- Edits: every world layer except `props` and `kit`. The buildings stage reads
  `buildings` (heights, values, looks, custom models, deletes), `name_signs`
  (`plan_name_signs`) and, from the edit log itself, `service_spots`
  (`api.services._overrides`, through the services glue); the props layer is filtered
  only in the props stage, the kit layer only in the kit stage (`kitglue`,
  `farmglue.edges`).
- Files: those of the terrain cut plus those opened since (the stored terrain rows are
  carried forward when a build resumed from it), so the service scan
  (`model/service_candidates.json`, first opened in the buildings stage), the custom
  model files in the map folder and the game files the facades read are in it.
- Guard: the edit log may be opened directly (the services glue); the recipe may not.
  Checked by reading which engine functions these stages reach that open the edit log
  themselves: only `api.services.service_state` (through the services glue,
  `fuelglue` and `shopnames`), which takes the `service_spots` layer alone. The other
  glue that calls into `saearth.api` (pickups, economy, side jobs, gangs) runs after
  the world cut.
- Module state: `services.PICK_BUILDINGS`, `PICK_SWAPS` and `NO_ENTRANCE` are stored
  with each cut (`side.json` `extra`) and restored on resume, as the world cut did.

**world**: as before (the world view), with the file rows of the earlier cuts carried.

Found on the way and fixed: `fuelglue._CACHE` keeps a map's fuel stations per process,
keyed by map id, and nothing cleared it. In a long-running engine (the app, the gate
script) a build after a service-spot edit would have used the stations of the earlier
build, on the full path as well as on a resumed one, and a gate that runs its builds in
one process would have seen B equal C with both wrong. It is cleared at the start of
every build; a full build in a fresh process does not change (same hashes below).

Also seen: while a Cochem build was storing its world cut, a `du` of the stage folder
that I ran at the same moment made Windows refuse the folder swap ("Access is denied" on
`world` -> `world.old`). The build went on, as the store is written to do, with the live
state and without storing that cut, and left a `world.partial` folder behind. The store
now removes its partial folder when the swap fails. Any program that holds the folder
open (an indexer, a virus scanner, a file manager) can cause the same; the cost is that
the next build cannot carry on from that cut.

## Aliasing

The height grid is one array (`real` is `graded.heights`; `struct_input` holds `graded`)
and the buildings stage writes it in place (stand-in pads, spray pads, forecourts). Each
cut is one pickle of one dict, so an object referenced twice stays one object after
loading (pickle's memo); a unit test checks that `graded.heights is real` after a stored
cut and that the in-place write reaches the later stages. What pickling does not keep is
a view sharing memory with another array; the reuse audit lists such arrays at the cut
it checks (`statedigest.shared_arrays`). The baseline hashes below come from full builds
that went through all three cuts, which is what shows that the stored state behaves as
the live one did.

## The reuse audit

`SAEARTH_REUSE_AUDIT=1`: when a build carried on from a cut, it then runs every stage
again from nothing, through a store of its own, into `out.audit` beside the output, and
fails the build (`ReuseAuditError`) when any of these differ: the state at the cut
(name by name, by a digest of content: arrays by bytes, dicts and sets in any order,
paths by tag and relative path), the services module state kept with it, a file the
fresh run read before the cut that the stored cut does not watch, or any output file.
Off by default; it costs a full build more.

Run with the audit on (measured):

| Map | Edit | Carried on from | Result |
|---|---|---|---|
| Cochem | one building's height | terrain | passed (B 593 s with the audit) |
| Lock Haven | one building's height | terrain | passed (B 667 s with the audit) |
| Cochem | a prop removed | streets | passed (B 528 s with the audit) |
| Lock Haven | a prop removed | streets | passed (B 575 s with the audit) |
| Cochem | another height | terrain | passed: "same state at the cut (51 names) and the same 3166 output files"; no arrays that are views of each other |

"Passed" in the first four rows is read from the build's success: the audit raises on
any difference (state, module state, unwatched files, output), and those builds ended
without one; its own message was read only in the last row, a separate plain build.

The first run of the audit (on both maps, building height) failed on one name,
`road_note`: the road surface stage writes its own duration into that note (the
structures pass, "... 1.4 s"). The output files and every other name were equal. The
digest now counts any duration in a text as the same, as the build log already does;
both height gates were then run again and passed. In each passing gate B also equals C.

## Plan and words

`check_build`'s `rebuild` gets two new modes, "buildings" (resume from the terrain cut)
and "placements" (from the streets cut), with `redo_from` (the first stage made again),
a sentence such as "The ground, water and roads of the last build are stored and nothing
they were made from has changed (what changed: buildings): the buildings and everything
after them (...) are made again.", and `estimate_s` from the last full build's stage
times after the cut plus 10 s to read the state back. The build result's `rebuilt` takes
the same values, with `rebuilt_note` in words. Saved games: these modes say "maybe" (the
fingerprint rule decides; the build result says). The app's types and build panel name
the new modes (not type-checked here: the worktree has no `node_modules`).

## Measured

Each row is one gate run (`tools/spikes/incremental_gate.py --skip-a`): the edit, check_build's
plan and estimate, a plain build B, a `--full` build C of the same inputs, B and C
compared file by file. The edits were chained: each gate's C is the next one's A. The
two maps' chains ran at the same time and another agent was building on the machine, so
the seconds are high and noisy; the rows marked "audit" include a whole fresh run.

A first full build on Lock Haven, run on its own before the chains, gave `40b44e8c...`:
I had emptied the map's edit log, which held a mission title edit that the `07b9ccb7`
baseline was built with; the comparison with that build's manifest showed only
`saearth-map.ini` and `text/saearth_script.fxt` different (the title is 6 characters
longer). With the log put back, the chain's build A gave `07b9ccb7`.

Baselines first (each map's first gate, full build A from the final pipeline code, the
library's edits as they were): Lock Haven `07b9ccb7...` (408.6 s), Cochem `533686e0...`
(368.1 s). Both are the required hashes. They were built at 3f72686; the later commits
change only the audit's digest and the store's clean-up after a failed rename, which no
build output depends on. After the audit fix the chains were started again from the
height edit with a new full build A (with the earlier edits in it).

| Map | Edit | Plan (estimate s) | B resumed from | B s | C s | B = C | Saves carry over |
|---|---|---|---|---:|---:|---|---|
| Lock Haven | mission title | scripts (60) | world | 35.4 | 381.0 | yes | no |
| Lock Haven | pin added | scripts (60) | world | 31.9 | 383.5 | yes | yes |
| Lock Haven | building height (`edit_building`) | buildings (279) | terrain | 667.4 audit | 396.9 | yes | yes |
| Lock Haven | wall set (`edit_buildings --facade`) | buildings (304) | terrain | 297.8 | 392.5 | yes | yes |
| Lock Haven | name board text | buildings (310) | terrain | 281.5 | 394.2 | yes | yes |
| Lock Haven | prop removed | placements (187) | streets | 574.5 audit | 372.9 | yes | no |
| Lock Haven | kit item removed | placements (178) | streets | 165.5 | 363.4 | yes | no |
| Lock Haven | Pay 'n' Spray candidate chosen | buildings (284) | terrain | 271.2 | 359.0 | yes | no |
| Lock Haven | safe-house garage "built" | buildings (282) | terrain | 273.8 | 360.1 | yes | yes |
| Lock Haven | height + kit item (two kinds) | buildings (283) | terrain | 273.2 | 361.9 | yes | no |
| Lock Haven | building removed | full (358) | none | 350.1 | 357.2 | yes | yes |
| Lock Haven | road lanes | full (354) | none | 343.6 | 341.5 | yes | yes |
| Cochem | pin added | scripts (60) | world | 37.4 | 343.4 | yes | yes |
| Cochem | building height | buildings (262) | terrain | 592.9 audit | 334.8 | yes | yes |
| Cochem | wall set | buildings (264) | terrain | 257.2 | 357.3 | yes | yes |
| Cochem | name board text | buildings (270) | terrain | 264.7 | 348.6 | yes | yes |
| Cochem | prop removed | placements (174) | streets | 528.3 audit | 344.7 | yes | no |
| Cochem | kit item removed | placements (173) | streets | 177.8 | 330.9 | yes | no |
| Cochem | Pay 'n' Spray candidate chosen | buildings (258) | terrain | 244.3 | 335.7 | yes | no |
| Cochem | safe-house garage "built" | buildings (260) | terrain | 241.7 | 324.0 | yes | yes |
| Cochem | height + kit item (two kinds) | buildings (252) | terrain | 240.9 | 326.1 | yes | no |
| Cochem | building removed | full (320) | none | 315.4 | 323.8 | yes | yes |
| Cochem | road lanes | full (318) | none | 321.7 | 323.0 | yes | yes |

Cochem has no missions, so the title edit applies to Lock Haven only. Every B's manifest
also equalled a fresh hash of its folder. Two things in the table to read with care: the
garage rows above changed no output file on either map (their hash equals the spot
row's; why the "built" choice made no garage at those houses was not looked into), so
they show only the plan and the match; the garage was therefore tested again below on a
house that has one. And "saves carry over" is what the build reported (the fingerprint
rule), not a save loaded in game.

The garage again, on a house whose garage the last build drew (`set_house_garage
kind=none`; Lock Haven `safe_house/gers:d189a42b...`, a garage built onto the house;
Cochem `safe_house/gers:e6cee7d2...`, a garage in an outbuilding), each gate after the
timed builds below:

| Map | Plan (estimate s) | B resumed from | B s | C s | B = C | Output changed | Saves carry over |
|---|---|---|---:|---:|---|---|---|
| Lock Haven | buildings (263) | terrain | 282.8 | 355.3 | yes | yes (`a4f49a9e` to `d4fac609`) | no |
| Cochem | buildings (249) | terrain | 254.4 | 322.6 | yes | yes (`c131d7c1` to `c76da342`) | no |

Timed alone on Cochem afterwards (the other agent still building; no gate around it), a
plain build after one more edit:

| Edit | Resumed from | Seconds | Full build |
|---|---|---:|---:|
| kit item removed | streets | 163.1 (stages 151.9) | about 330 |
| name board text | terrain | 223.1 (stages about 218) | about 330 |

And on Lock Haven, the same way:

| Edit | Resumed from | Seconds | Full build |
|---|---|---:|---:|
| name board text | terrain | 260.4 (stages 254.6, of which buildings 77.1) | about 360 |
| kit item removed | streets | 152.2 (stages 145.0) | about 360 |

Reading the state back and storing the later cuts costs about 6 to 11 s of these
(seconds minus the stage sums). A full build now stores three cuts and reads two back
more than before; against the full builds of spike 105 (481 s, a different load on the
machine) nothing separates that cost from the noise here. A building, sign, look, spot
or garage edit saves the first five stages (Lock Haven about 90 s of 360); a prop or
street-furniture edit also saves the buildings and the streetscape (about 210 s).

## Disk

Measured on the stores the last full builds left (MB; the state pickles are most of each
earlier cut):

| Map | terrain | streets | world (state + output copy) | all stored | build output |
|---|---:|---:|---:|---:|---:|
| Lock Haven | 366 | 665 | 1675 (797 + 878) | 2706 | 883 |
| Cochem | 324 | 551 | 1058 (561 + 497) | 1933 | 502 |

Chosen: the two new cuts store no output folder at all, because nothing is in it yet
when they are made (the first write is the tiles stage's `maps.mkdir`), so no output
file is stored twice. Store and output together: about 3.6 GB for Lock Haven and 2.4 GB
for Cochem, against 2.5 GB and 1.6 GB with the world cut alone. A content store shared
by the cuts (the design's step 2) would save little here: the states of the three cuts
hold mostly different things (the world state has the tile records and placements the
streets state does not yet have).

## What stays a full build, and why

- Road, junction, railway and bank edits: they change the grading, which every later
  stage stands on.
- Removing a building: its outline keeps the rivers off it (`water_dry`), read before
  the roads stage. The design's early cutoff (key the later stages on the water bodies
  rather than on the deletes) is step 3.
- Options and recipe settings other than the safe houses' garages, a change of the
  downloaded data or game files read before the terrain cut, and any change to the
  engine's code (the code digest).

## Risks

- A file read outside the build thread is not seen by the audit hook (none in the
  stages before the streets cut; the tile workers run after it), nor a file a C library
  opens (as before).
- A file read through a per-process cache in an earlier build is not opened again, so
  it is missing from a cut's files when the cut is first stored in a process that read
  it before (the country lookup is cached by the file's digest; the fuel cache is now
  cleared). The audit's check of unwatched files would show such a file.
- The trace of what the stages read is by reading; the guard and the audit catch a
  direct read of the edit log and a missed input on the edits exercised, not on every
  possible edit.
- A view kept in the state would be split by pickling; none is known.
