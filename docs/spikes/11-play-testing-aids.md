# 11: Play-testing aids and three in-game checks

Date: 2026-11-24. Lock Haven test map, stock 1.0 US exe, runtime plugin built from
`plugin/src/main.cpp`.

## What was added

- **Teleport keys** (attended launches). With `saearth-places.txt` next to the exe,
  F7 goes to the next place, F6 to the previous one. The player, or the vehicle the
  player is in, is held still at the target while collision is requested and the scene
  loaded, then put 0.3 m above the first surface found looking down (or at the given
  height), camera behind. The place name shows for 3 s. Keys can be changed in
  `saearth-keys.ini` or with a `keys` line in the places file. Details:
  `plugin/README.md`.
- **Report key** (F8). Appends a numbered line to `saearth-reports.txt` (game clock,
  game timer, last place, player position, heading, health, vehicle model, wanted
  level, info zone and level, stat 181, camera position and look direction, and the
  wall-clock time inside the line only) and saves the last shown frame as
  `saearth-reports/report-NNNN.bmp`. `python tools/dev.py workcopy reports [--clear]`
  copies both to `local/reports/<n>/` (pictures as PNG) and prints them.
- **Places file from the build.** `realterrain.py` writes `saearth-places.txt` into the
  spike folder; `workcopy spike` puts it next to the exe (and removes a stale one when
  the spike has none). Places are found in the map data by tag or by a street name
  compared with a constant; map text never becomes a place name:

  | Place | How it is found | Where (this build) |
  |---|---|---|
  | spawn | player start | 0, 0 |
  | downtown | street point nearest the town hall (amenity=townhall) nearest the centre | 190, -169 |
  | university | centre of the largest university campus outline | -863, 226 |
  | west_of_university | 200 m west of that outline, facing west | -2182, 226 |
  | jay_street_bridge | middle of the longest road bridge named like "Jay" | 749, 122 |
  | highway | middle of the longest motorway piece inside the inset, along it | -63, -2355 |
  | corner_sw/se/nw/ne | 300 m inside each corner | +-2700, +-2700 |
  | wooded_hilltop | highest local top (250 m all round) in mapped woods, inside the inset | -325, 2650 |

  No list of the worst road spots exists yet (the road-edge measurements in
  `docs/STATUS.md` are totals, not places), so none are in the file.
- **Shot-list commands** for the unattended mode, calling the same functions as the
  keys: `place`, `hold`, `kill`, `arrest`, `vehicle`, `leave`, `stat`, `wanted`,
  `report`, `wait` (`plugin/README.md`). `run_unattended.py` now also copies the log
  to `local/shots/<label>/`. The per-shot `state` line gained a trailing `wanted=`;
  nothing in `tools/` parses its fields (`shoot.sh` only greps for "probe" and "pools").

A normal launch is unchanged unless the files or keys are used: the plugin logs one
extra line (`play aids: N places ...`), and the mute logic is untouched.

## What was run

All runs unattended and muted through `tools/spikes/run_unattended.py` against the
build already installed in the work copy (roads agent's build of 17:17), with two
local changes in the work copy only (no rebuild happened during this work, so
`play_places()` ran only through a scratch script on the same cached inputs, not
inside a full `realterrain.py` build): its `main.scm` was replaced by one written by the
current `saearth.scm.minimal` (same player start; this adds stat 181 = 4 and the
restart points, which that build predated), and a `saearth-places.txt` written by the
new `play_places()` on the cached map data was put next to the exe. Shot lists are in
`local/spikes/playtest/run1.txt` to `run5.txt`; logs and pictures in
`local/shots/playtest-run1` to `-run5`. Run 5 used the final plugin build.

## What was seen in game

### Teleport and report

- `place all`: all 11 places reached, ground found in 3 frames each, the name shown on
  screen (underscores draw as spaces in the game font), no fault. Pictures
  `place_*.png` show the player standing on the ground at each place, on the bridge
  deck for `jay_street_bridge`.
- In a vehicle (a Hydra created by the `vehicle 520` command) `place downtown` and
  `place jay_street_bridge` moved the aircraft with the player in it.
- First runs found **no ground at points exactly on a terrain tile seam** (x or y a
  multiple of 250, for example 0, 2900 and 2900, 0), so the player was dropped from
  300 m and died. Looking a fraction of a metre to the side fixes it (run 4: all four
  edge points and 0, -500 found from 1500 m). Why a vertical line on a seam misses is
  not known; the player's own physics lands there.
- `report` wrote reports 1 to 3 with their pictures; the picture does not contain the
  "Report N saved" text. `workcopy reports --clear` copied them to `local/reports/1/`
  (these three are test reports) and emptied the work copy's report file.
- The keys themselves were **not pressed**: no one was at the machine. The key code
  calls the same `Cycle` / `GoTo` / `RequestReport` functions as the commands.

### a. Locked-city wanted level (stat 181)

Ground positions, 12 s each on the ground, wanted level logged every second,
stat 181 = 4 (runs 1 and 5; in run 1 the four edge points failed, see above, so they
were repeated in run 5 with the final build):

| Position | Info zone, level | Highest wanted |
|---|---|---|
| -2182, 226 (west of the university), runs 1 and 5 | GARC, SF | 0 |
| -1300, 300, run 1 | EASB1, SF | 0 |
| -2900, 0 (far west), run 5 | OCEAF2, SF | 0 |
| 0, 2900 (far north), run 5 | BONE, country | 0 |
| 0, -2900 (far south), run 5 | SAN_AND, country | 0 |
| 2900, 0 (far east), run 5 | RED, country | 0 |

Positive control in the same run: `stat 181 0`, then 12 s at -2182, 226 gave
**4 stars**; `wanted 0`, `stat 181 4`, 12 s at the same spot: 0. So the rule is live
on our map and stat 181 = 4 switches it off. This matches gta-reversed: the rule is
`CGameLogic::SetPlayerWantedLevelForForbiddenTerritories` (0x441770), two
hard-coded polygons in the exe (not zone files), checked every 32 frames, skipped
above z 950 or while swimming.

Only stationary positions were tested (and free falls); the player was not walked or
driven across the outlines. The rule reads only the 2D position, so movement should not
matter (inferred, not tested).

### b. Wasted and busted

- `kill death 25` (health set to 0 at -2182, 226): player state 0 -> 1 (wasted) after
  0.6 s, the game faded and put the player at the restart point (0, 0, 41.6 = the
  player start placeholder) 4.9 s later, health 100, game carried on. The clock went
  from 14:02 to 02:07: **+12 hours**, as gta-reversed says (`PassTime(12 * 60)`).
  The same happened six more times in runs 1 to 3 when the edge drops killed the
  player.
- `arrest busted 25` (ped state set to "arrested", the state `CGameLogic::Update`
  watches for): player state 0 -> 2 (busted) at once, back at the police restart
  point (the same placeholder) 4.9 s later, game carried on, clock 02:30 -> 14:31
  (+12 h). Busted is therefore practical to trigger without cops. (Run 1 also showed
  a second, forced bust after the respawn: a bug in the test command, fixed and
  re-run in run 3, which shows one bust.)
- Money and weapons penalties were not checked (the player has neither).
- Also note: the clock runs one game minute per real second, so a long
  session crosses day and night anyway.

### c. Stock restricted zones

Area 69 is the stock info zone `REST` (x -91.6 to 421.2, y 1655 to 2123, from the
user's `data/info.zon`); the naval base is `EASB1` (-1794.9 to -1243.0, 249.9 to
578.4) and `EASB2` (-1794.9 to -1499.9, -50.1 to 249.9). Both lie inside our map.

| Test (run 2) | Zone reported | Highest wanted |
|---|---|---|
| 165, 1890 on the ground, 15 s | REST | 0 |
| same, 150 m and 400 m up, held still, 15 s each | BONE (info zones end at z 200 or 250) | 0 |
| -1519, 414 on the ground, 150 m, 400 m | EASB1, then SF | 0 |
| -1647, 100 on the ground | EASB2 | 0 |
| in a Hydra (model 520): 150 m and 400 m over 165, 1890; 150 m over -1519, 414 | BONE, SF | 0 |

No wanted level, no missiles, nothing else logged. Where the stock behaviour comes
from: nothing in the exe parts read in gta-reversed (`CGameLogic`, `CWanted`,
`CPlayerPed`) gives stars by info zone. That the military-zone stars on the stock map
come from the stock `main.scm` (which our map replaces) is **inferred** from that and
from this in-game result, not read in the script. SAM sites are objects
(`CObject::ProcessSamSiteBehaviour`, 0x5A07D0) that our map does not place; the
Area 69 one is chosen by x >= -1000 and fires only at targets with y <= 2100. So no
fix is needed. A repo-wide search of gta-reversed for the zone names could not be run
(code search needs sign-in), so a zone-name check elsewhere in the exe is not ruled
out by reading; the in-game result is what says there is none in practice.

The zone names still show on screen (Garcia, Bone County, ...) and the radar still
shows the stock map: our build writes no `info.zon`, `map.zon` or radar yet. Zone
levels from `map.zon` still weight restart-point choice (`CRestart`), which matters
once there is more than one restart point.

## Open

- The teleport keys and the report key need one attended check by a person.
- Why a straight-down line on a terrain tile seam finds nothing. (Answered in spike 13: the game treats a collision box as open at its faces; boxes are now padded.)
- A list of the worst road spots, for the places file, once the roads work has one.
