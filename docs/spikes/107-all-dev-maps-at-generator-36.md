# Spike 107: every dev map built at generator 36, and looked at in game

Date: night of 2026-12-13. Engine: `main` at c549dc0 (generator 36), run from a frozen
copy. Asked for by the owner: build every map of the dev library again for a cross
section of the speed work, Pittsburgh included (his word that night; the standing rule
"no tests on Pittsburgh" in docs/test-places.md and docs/PLAN.md is older), take many
pictures and judge how the generated world looks.

Later: items 1 and 2 of "What recurs across maps" (water that is not a broad flat body;
the silent default locale) were closed afterwards, the river bed by generator 37
(`docs/spikes/108-water-cover.md`) and the silent locale by the 0.9.0 changelog entry
("A map that does not have its country and region downloaded yet ..."; the creek part
of item 1 by `docs/spikes/110-creeks.md`).

## What was run

- **Builds**, one at a time, full, from the frozen copy: the two gate maps in a private
  library (`local/rust/library`), the eleven maps of the dev library (`local/library`)
  and Cork from a private copy of its newest spike library. Timed per stage by an
  untracked driver (`local/rust/drive_build.py`); the logs and JSON are in
  `local/rust/night/`. Nothing was installed from these into the owner's game copies.
- **In game**: a throwaway game copy made from the install for the night
  (`local/spikes/night/work-copy`: ModLoader, the plugin, the base archive), each map
  installed there and run with `tools/spikes/run_unattended.py` (muted; every log says
  `audio muted`, `game state 9`, `shots done`). About 970 pictures, 60 to 70 a map,
  chosen by rule from each build's layers so every map gets the same kinds of view
  (named places, street level in the densest tiles, a main road and a residential
  street, signals, the largest bridge, water banks, railway, forest and farmland edges,
  the map edge, aerial views). Pictures: `local/shots/night-<map>/` with contact sheets;
  write-ups a map and a summary: `local/rust/night/survey/`. An agent took and read the
  pictures; I looked at two of them myself (the dry river and the zigzag creek below).
- The app's own settings file was not changed (its hash was compared before and after).

## Build times

Full builds, seconds. One other build or check often ran beside them. "Before" is the
last recorded full build where there is one.

| Map | Before | Generator 36 | Largest stages |
|---|---:|---:|---|
| Graaff-Reinet | | 118 | buildings 25, streetscape 11 |
| Nafplio | | 190 | buildings 55, streetscape 19 |
| Kiruna | | 229 | buildings 64, streetscape 25 |
| New Freedom | | 243 | buildings 61, streetscape 36 |
| Cochem | 993 (generator 35) | 256 | buildings 66, road surface 23 |
| Bellefonte | | 268 | buildings 71, streetscape 36 |
| Astoria | | 278 | buildings 64, streetscape 34 |
| Lock Haven | 927 (generator 35) | 285 | buildings 68, streetscape 32 |
| Red Lion | | 371 | buildings 105, streetscape 71 |
| York | | 614 | buildings 180, streetscape 84, road surface 83 |
| Pittsburgh | over two hours (the owner's memory; not recorded) | 1,502 | buildings 403, kit 166, road surface 153, streetscape 148, findings 95 |
| Cork | 6,471 (its last full build, from the preflight estimate) | 2,271 | kit 531, buildings 458, findings 277, props 269, streetscape 229 |

Every build succeeded. The dev library's Cochem gave the same output hash as the
reference Cochem built in another library (`5b24a16d...`): same inputs, two libraries,
the same bytes. Peak memory of the build process alone: 3 to 4 GB on the towns, 5.6 GB
on York, 8.4 GB on Pittsburgh, 8.2 GB on Cork (the worker processes are not counted).

Kit, props and findings grow much faster than the map: kit is 35 times slower on Cork
than on Lock Haven, the whole build 8 times. These builds were made before the
buildings and the streetscape went onto all cores.

## Seen in game

**Nothing crashed and every map loaded.** Pittsburgh reached the game in about 105 s
(one timed launch; no other map was timed the same way) with every pool under its
limit (buildings 12,400 of 18,000; streaming memory 265 of 384 MB at its peak).

**Bridge lamps (the fix of d3793fd).** Ten lamps on the five bridges of Lock Haven,
photographed from the side, close and from the deck: on each the base sits on the
parapet top; none hangs below the deck. From pictures at about 6 m, not measured with a
collision line.

**Delta install (the check owed by spike 105).** Eight props removed in one
photographed street, a plain build (117 s, carried on after the streets cut), an
install that copied only what changed (93 files, 40 MB), one more run: the props are
gone in game and everything else is as before. `modloader.log` reads the changed
placement files fresh each start and names no cache; no cache folder exists. Settled
for one map with no merged data files. Side finding: that edit sent 83 far-model files
and the terrain collision again.

**What recurs across maps**, worst first (the agent's reading of its pictures unless
marked):

1. **Water that is not a broad flat body.** A long straight-edged stretch of a wide
   river shows the bare bed with streaks of water (Cochem; I saw this picture). A creek
   on a slope is a zigzag chain of flat strips with loose patches (Bellefonte; I saw
   this one too). City river channels have mud banks and patchy water where the city
   has quay walls (Cork). Causes not checked that night.
2. **A map whose country data was never downloaded gets the default look, silently.**
   Kiruna came out North American. With the data fetched and the map built again, the
   houses, the centre line and the signs are Nordic; the trees and the wooden power
   poles are not. The preflight item now says what the missing data costs (8e3fc47);
   the build still falls back.
3. **Teleport places** against walls, on a river or sea bed, on "no ground found", with
   the camera inside the player: on every map.
4. **White puffs at ground level** on four maps, filling a street on one. Not the
   bottom-cloud band, which is logged higher there. Cause unknown.
5. **The bottom-cloud sheet** in every view from about 150 m over the ground (by
   design, spike 94).
6. **Locale gaps**: North American power poles in Greek, German and Swedish towns;
   desert plants of the stock game in the Karoo; no vineyards on a wine river; leafy
   trees in the subarctic.
7. **Town centres and tall buildings**: blocks on open lots with flat window grids,
   windowless slabs, and on the dense city every tower beyond about 200 m a flat
   untextured box (read as the far models standing in; not verified).
8. **Slopes**: buildings on bare plinths, car parks as level plateaus with cut edges,
   long bridges carried flat (a 2 km bridge over navigable water sits at water level).
9. **Kit items in front of doors** (hay bales at a town shop door).
10. Some shop fronts without their brand board.

Not seen in any picture: floating or sunken buildings, holes in the ground, missing
textures, buildings in roads, roads that stop mid-street.

**What looks good**: a red-roofed peninsula town from the air; row-house streets in the
Pennsylvania towns; pastel terraces in Cork; hill houses in Astoria; a river valley road
and railway; bridge decks and parapets; multi-level motorway interchanges on the dense
city; shop fronts and local name boards.

## Not done, not verified

- Left-hand traffic cannot be judged from stills.
- The causes of the water, the puffs and the flat towers were not traced that night
  (the water went to its own spike).
- Frame rates in test mode are not a benchmark and were not measured.
- No map was played; these are fixed cameras and teleports in a new game at noon.
