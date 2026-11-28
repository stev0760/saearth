# Spike 43: the app's first-run journey, end to end (Bellefonte, PA)

Date: 2026-11-27. **App only, no game run**: the game was not launched (another agent
had the game lane, and the owner played in `local/work-copy` from about 12:50). Words
used: **seen** (driven in the browser build and looked at), **read** (code or build
report read, not run in game), **inferred** (my reasoning).

How: `python tools/dev.py app web` (Vite on 1420, engine on 8765) driven headless with
Playwright, mostly at 1366 x 768. A temporary library, settings file and game copy, so
nothing of the owner's was touched (`local/tmp-e2e/web43.sh`):
`SAEARTH_LIBRARY=local/tmp-e2e/library`, `SAEARTH_SETTINGS=local/tmp-e2e/settings-43.json`
(new, so setup started from nothing), `SAEARTH_SA_INSTALL=` and `SAEARTH_WORK_COPY=`
empty (so the game folder had to be detected, not taken from `local/dev.env`).

Not covered: the temporary game copy existed from an earlier pass, so "Make the work
copy", the ModLoader download and the base archive were not run (their buttons and
confirmations were only looked at); the library already held Lock Haven, Kiruna and
Cochem, so the empty first-run library was not seen; the desktop shell (Tauri) was not
run, only the browser build; Play was not pressed.

Screenshots: `local/shots/app-e2e/` (numbers below).

## The Bellefonte map

| | |
|---|---|
| Library folder | `local/tmp-e2e/library/maps/bellefonte-pa/` |
| Recipe | `local/tmp-e2e/library/maps/bellefonte-pa/recipe.json` (centre 40.91175, -77.77720, 6 km box, 20 km ring, weather Continental, all switches default, forest Normal) |
| Build output | `local/tmp-e2e/library/maps/bellefonte-pa/build/out/` (3000 files, 782 MB; report `build/findings.json`, `build/build-log.jsonl`, `build/manifest.json`) |
| Installed | `local/tmp-e2e/work-copy/modloader/saearth-map-bellefonte-pa/`, switched on (`saearth-active.json`) |
| Build time | 920 s (12:30:25 to 12:45:45) in the app, with another agent's work and the owner's game on the machine. Three starts in all: the first two failed after about 7 minutes each (the sign fault below), the third completed |
| Download | about 142 MB listed; took about 18 minutes of wall time because the public Overpass service answered 502 for 7 of 15 sources on the first try (see step 4) |
| Install | 812 MB copied in 3 s (same drive) |

Stage times seen in the progress text (wall clock, build 2): ground to roads 1 min;
buildings 3 min 35 s; streets 1 min 55 s; trees to small things 40 s; ground and
forest 1 min; terrain tiles 2 min 10 s (576 tiles, counted in the message); scenic ring
13 s; stand-ins, signs and radar 1 min 45 s; placement files and railway 1 min 10 s;
paths to findings 40 s; then 48 s at "Done" (100 %) with no message while the output is
moved into place.

### What looks wrong in its build report (read, not seen in game)

- **The first two builds failed** at "Small things" with `ValueError: point
  (1053.58, -3001.40) is outside the core box`: a level-crossing sign option 1.4 m past
  the south edge (`generate/roadsigns.py` `place()` had no box test). Fixed by the
  coordinator's lane (options outside the box are skipped); regression test
  `test_a_sign_option_past_the_box_edge_is_skipped_not_raised` in
  `engine/tests/test_road_signs.py`. Other modules with the same kind of unguarded
  `tile_index` call were listed for another agent (not edited).
- 407 findings (1 high, 196 medium, 196 low, 14 info): rough road 103, building on a
  road 69, junction step 67, **water without a bridge 48** (2 primary and 5 secondary
  roads among them, built as causeways: Spring Creek and Logan Branch run through the
  town, so a missing bridge tag on a main street is worth a look), pickup not written
  40, grade break 35. The one high finding: a bridge deck 13.2 m too short over
  `osm:way/1115818983` at (-2218.7, -765.6).
- Buildings: 7472 placed, 508 dropped; **26 in water**, 69 on a carriageway.
- Earthworks are large: road grading moved ground by up to +-24.6 m (roads sunk up to
  8.5 m); rail beds graded by up to +13.4 / -17.9 m, and the ballast sits more than 5 cm
  off the ground over 5.5 km of 26.2 km of track.
- Respawn picks are not what the names say: the two "Hospital (respawn)" picks are
  "Children's Advocacy Center of Centre County, Mount Nittany Health" and "Family Care
  Home Health Agency, LLC;Family Care Home Health Agency LLC" (an OpenStreetMap
  multi-value name shown raw), and one "Police station (respawn)" is the "Fish and Boat
  Commission". One Ammu-Nation is "Triangle Building Supplies & Services". (Map text is
  data; quoted as found.)
- Shops: 4 Cluckin' Bell and 1 gym got no door ("too little room"); one pizza place had
  no street within 250 m.
- Collectibles: oysters 2 of 7 written, stunt jumps 20 of 48 (crests only in the
  elevation data, not on built roads).
- Water used 255 of the stock 301 water quads.
- `build/out/saearth-places.txt` still says "Written by realterrain.py." in its header,
  though the engine wrote it.

## The journey, step by step

Verdicts: **pass** (works and reads well), **rough** (works, but confusing or missing
something), **broken** (a dead end or wrong).

| # | Step | Verdict | Screenshot |
|---|---|---|---|
| 1 | Start, header, version label | pass | `01-first-start.png` |
| 2 | Setup: game folder detection, version, script | pass, wording rough | `02-setup-start.png`, `03-setup-game-found.png` |
| 3 | Setup: work copy, add-ons, runtime plugin | rough | `04-setup-make-copy-picker.png`, `05-setup-existing-copy.png` |
| 4 | Place search | pass | `06-place-search.png` |
| 5 | Choosing and moving the box, ring size | pass, wording rough | `07-place-chosen-box.png` |
| 6 | Name, weather | pass, small rough edges | `08-weather.png` |
| 7 | Data list and consent | pass, one oddity | `09-data-consent.png` |
| 8 | Download: progress, stop, resume | was broken (row states), fixed | `10`-`12`, `35-download-states-fixed.png` |
| 9 | Download: failed source (Overpass 502) | rough | `13-download-failed-sources.png`, `14-download-complete.png` |
| 10 | Download: offline | pass (after a wording fix) | `32-offline-search.png`, `33-offline-download.png` |
| 11 | Scan, Look | rough | `15-scanned-ready.png`, `23-world-map-bellefonte.png` |
| 12 | Preflight and switches | pass | `16-build-switches.png` |
| 13 | Build: progress, time, log, stop | was rough, partly fixed; Stop can take minutes | `17-building-early.png`, `36-building-elapsed.png`, `20-build-running-elsewhere.png`, `37-build-stopped.png` |
| 14 | Build: failure | was broken (no traceback, wrong advice), fixed | `18-build-stopped-unexpectedly.png`, `19-build-failed-with-traceback.png` |
| 15 | Result and "needs a look" | was rough, fixed | `24-build-done.png`, `30-library-built-findings.png`, `31-needs-a-look-on.png` |
| 16 | Install, switch on, switch between maps, switch off, remove | was broken (any running game blocked it), fixed | `25-install-confirm.png`, `27-installed.png`, `28-all-switched-off.png`, `29-remove-confirm.png` |
| 17 | Rename, delete (on spare maps) | pass | `21-renamed-spare-map.png`, `34-delete-confirm.png` |
| 18 | Window sizes 800 x 600 to 2560 x 1440 | rough | `22-size-*.png` |

### 1. Start and header

The header reads "Version 0.5.0" with a green dot (engine connected); its tooltip says
"Generator 5", which means nothing to a user. With setup unfinished the app opens on
the Library with a "Setup 7" badge and a note in the Build panel; it does not send a new
user to Setup first. With an empty library (not seen here) the first screen would be
mostly an empty list (inferred).

### 2. Setup: game folder

The F: install was found ("Found 1 possible folder(s)." with a "Use F:\..." button);
one click set it; version 1.0 US and an unmodified script were recognised; a note says
the game folder is only read, that saves and settings in Documents are shared by every
copy, and that `ginputsa.asi`, `wshps.asi` and `d3d9.dll` in the install will also load
in the copy (useful). After choosing, the line "Use this folder: done." is an echo of the
button label, not a sentence. Fixed: the found-folder wording.

### 3. Setup: work copy and add-ons

"Make the work copy" offers `C:\Users\<user>\AppData\Local\saearth\work-copy` (a hidden
folder on the system drive; 25.3 GB free there against 5.0 GB needed) and says "25.3 GB
are free at the suggested place" without saying where that place is until the picker
opens. The folder picker marks folders with "[ ]", which reads as check boxes. "Use an
existing work copy" with a typed path worked and every add-on was recognised. The
runtime plugin showed "Check: Installed, but a different version comes with this app"
with "Update it" (worked), while the header said "7 of 7 steps done": a step that wants
an update counts as done.

### 4-5. Place search and the box

Search "Bellefonte" gave five Bellefontes with county and state; the Pennsylvania one
moved the map there. The box can be dragged (seen); the centre updates. "Box and ring
size" said "20 km is the reach the test maps are played with", which is developer talk
(fixed: says what the ring is). The Next button sits below the fold at 768 px height.
Coordinates typed into the search work offline; the Nominatim credit is shown for them
too.

### 6. Name and weather

The name step is clear. Weather preselects Continental (climate class Dfa); shares can
be moved, a moved slider turns the profile to Custom; the shown shares can add up to
101 % (rounding). "Test runs are always sunny, whatever is chosen here." refers to the
developer harness (fixed: no longer shown in the app; the field stays for the CLI and
MCP).

### 7. Data and consent

Clear table: what, from where (links), licence, credit, size, state, "About 142 MB to
download", "Nothing about you is sent; only the area's box". Oddity: "Elevation
(optional)": the map can be built flat without it, but a user reads it as skippable.

### 8. Download progress, stop and resume (was broken, fixed)

Seen: a source that finished went back to "Waiting" while the next one downloaded,
because the rows only learned their result when the whole download ended; on "Try
again" the retried rows kept saying "Failed" while they were being downloaded again; the
heading kept saying "Downloading..." after it had ended; no "n of m". Stop says
"Stopping after this source..." and then "Stopped. What arrived is kept" with Download
and Close; Download went on with the rest (seen). Fixed in
`app/src/lib/NewMapWizard.svelte`: rows above the current one show "Tried; result at
the end" (whether a source arrived is only known when the whole download ends, so the
row does not claim success), a retry
clears the old result of the retried rows, the message says "(4 of 12)", the heading
changes when it ends (`35-download-states-fixed.png`). Still: no byte progress inside
a source, so a 93 MB elevation download is one long line; the table does not scroll to
the row being downloaded; the wizard's Close is disabled while downloading.

### 9. A failed source (Overpass busy)

On the first try 7 of 15 sources failed with HTTP 502 from overpass-api.de (a one-line
test query took 35 s at the time: the service was overloaded, not the app). Each row
said "The public OpenStreetMap service is shared by everyone and is often busy; it did
not answer in time. What you can do: Try again in a few minutes." with the technical
line under Details. It took five presses of Try again over about 15 minutes (the same 5
sources kept failing for three of them) before everything arrived. The engine tries
each Overpass source once per press (`fetch/mapdata._run` passes `retries=0`), and there
is no second Overpass server. The note under the buttons named only four of the six
required sources (fixed: built from the list, and points at the rows' own advice).

### 10. Offline

The engine was restarted with a dead proxy (only this engine; the machine stayed
online). Place search: "The place search service could not be reached. The computer
seems to be offline, or the service is down." with what to do. Download: each OSM row
"The computer could not reach the data service. Check the internet connection, then
press Try again."; cached sources showed "Already here". Pass. The build itself never
downloads (by design), so it is unaffected.

### 11. Scan and Look

The scan ran 57 s showing "reading map data" the whole time (one message, no movement
in words). "Look" shows the same box picture as before: the 75 service spots and 450
pickups are only on the separate world map. The world map took 33 s to draw while the
build ran. Its layer notes say "no saearth-places.txt in the map's build folder" and
"no main.scm in the map's build folder (data/script)": file names, not words for a
user.

### 12. Preflight and switches

"Build and play" lists what is missing (with a button each) before Build is enabled,
then the six switches with one-line hints, the weather, and the space needed (0.8 GB in
the library, 0.8 GB per install). The switches are locked while a build runs (seen).
"Everything else uses the settings the test maps are played with" (fixed: "the standard
settings"). The Library calls a never-changed map "Built, but out of date: ... The
build switches have changed since it was built." when only the defaults changed with
the generator: the user did not change anything.

### 13. The build screen for 15 minutes

Before: a bar and one line ("Building: Buildings: shapes, facades and signs"), no time
estimate, no elapsed time, and the bar sat at 17 % for 3.5 minutes and at 27 % for 2
minutes (its weights come from one Lock Haven build). "Takes several minutes" is the
only hint. Closing the panel or opening the map in a second window showed the map as
not building; Build there gave "Bellefonte, PA is being built already. Another
SAndbox Earth window or tool on this computer is building this map now." Fixed in
`app/src/lib/BuildPanel.svelte`: "Running for 4 min 10 s. A build usually takes 10 to
30 minutes ... Keep SAndbox Earth open until it finishes"; a panel opened while the map
is being built elsewhere says so, disables Build and refreshes itself when that build
ends (`36-building-elapsed.png`, `20-build-running-elsewhere.png`). Still: no way to
re-attach to the progress of a running build, no build log in the app, and the final
48 s at "Done" have no message.

Stop (tested on Kiruna, so Bellefonte's build was not touched): pressed 192 s in, during
"Buildings", it said "Stopping..." for **164 s** before "Stopped. Nothing was changed;
the previous build, if any, is kept." (`37-build-stopped.png`); pressed during the
first stages it stopped in 2 s. Kiruna's output hash was the same before and after
(`8cf12d6b...`) and no partial folder was left. So Stop is checked between stages and
only in some long ones: the buildings stage runs to its end.

### 14. Build failure (was broken, fixed)

The error box said "The build stopped with an error at: Small things ... Report it
with the details below. Turning off a switch (for example trains or name signs) can
sometimes get around it." and Details held one line: `ValueError: point (...) is
outside the core box`. No switch turns that stage off, the engine logged nothing, and
there was no file to send, so a report could not say where it failed. Fixed:
`engine/src/saearth/api/build.py` puts the closing 30 lines of the traceback in Details,
logs the failure, and names a switch only for stages one really turns off (forest,
parked vehicles, shops and pickups; checked against `build/pipeline.py`); otherwise it
says plainly that no switch helps. `app/src/lib/ErrorBox.svelte` gained "Copy details"
(clicked: it put the message, why and details on the clipboard; if the clipboard is
refused it says to select the text by hand) (`38-copy-details.png`).
Tests: `engine/tests/test_build_failure_report.py`. Also: the stage label said "Small
things" though the fault was in road signs, which run inside that stage.

### 15. Result and "needs a look"

After the build: "Built: 3000 files, 0.8 GB. 407 places may need a look." with "Show
them on the world map". That button opened the map with the "Needs a look" layer
switched off, and after a reload the Library no longer mentioned the findings at all.
Fixed (`BuildPanel.svelte`, `WorldMap.svelte`, `routes/+page.svelte`): the count shows
whenever there is a build, with how many are important and one sentence on what they
are; the button turns the layer on (`31-needs-a-look-on.png`). Still rough: 407 is a
lot to face; the map counts 402 (5 have no position); there is no list grouped by kind
or severity in the Library.

### 16. Install and switching (was broken, fixed)

Install asked first, with a clear text, and copied 812 MB in 3 s; the In the game list
showed which map the game loads; switch on, switch between Bellefonte and Lock Haven,
switch off (no map on), remove (asks first, frees 0.8 GB, the build stays) and install
again all worked (seen). Before the fix every one of these was refused with "The game
is running, so the map cannot be installed now" because the owner's game was running
from another folder: the check matched any `gta_sa.exe` on the computer. Fixed in
`engine/src/saearth/setup/profiles.py` and `engine/src/saearth/_platform.py`: only a game
whose image path lies inside this work copy blocks; a running game whose path cannot be
read (for example run as administrator) still blocks, with a message saying why; on
Linux a Wine `Z:` path maps to `/`, other drives count as unknown. Tests in
`engine/tests/test_build.py`. Play stays disabled for a map that is not switched on,
with no hint why.

### 17. Rename and delete

Tested on spare maps only (Bellefonte untouched). Rename keeps the folder id and accepts
"Spare test map U-umlaut"; the box starts with the current name (an earlier note here
said it started empty: that was a misreading of the page text, corrected in part 2).
Delete asks first, says what goes and what stays (downloads, game copy). Both pass.
The spare map's Build panel listed "Flood banks" among the missing required data,
while the wizard marks flood banks optional.

### 18. Window sizes

No horizontal scroll from 800 x 600 to 2560 x 1440. The sidebar is a fixed 320 px at
every size: at 2560 x 1440 the whole Library, Build panel and "In the game" list are
one long column beside a huge map, and "In the game" is below the fold even at 1440 px
height; at 1024 x 600 the box does not fit the map view and the Library buttons are
below the fold.

## What was fixed (files)

- `engine/src/saearth/api/build.py`: traceback in a failed build's details, the
  failure logged, switch advice only where a switch turns the stage off.
  Test: `engine/tests/test_build_failure_report.py`.
- `engine/src/saearth/setup/profiles.py`, `engine/src/saearth/_platform.py`: a game
  running from another folder no longer blocks install, switch or remove.
  Tests: `engine/tests/test_build.py` (four new, two adjusted).
- `engine/src/saearth/api/setup.py`: "Found on this computer; check it is the right
  one." instead of "Found 1 possible folder(s).".
- `engine/tests/test_road_signs.py`: regression test for the sign past the box edge
  (the fix itself is in `generate/roadsigns.py`, by the coordinator's lane).
- `app/src/lib/NewMapWizard.svelte`: download row states, "n of m", heading, required
  sources note, ring wording.
- `app/src/lib/BuildPanel.svelte`: elapsed time and expectation during a build, a
  build running elsewhere, findings shown from the status, wording.
- `app/src/lib/ErrorBox.svelte`: Copy details.
- `app/src/lib/WeatherPicker.svelte`: no "test runs" note.
- `app/src/lib/WorldMap.svelte`, `app/src/routes/+page.svelte`: open the world map
  with a layer switched on.

Checks: `python tools/dev.py check` (1622 passed, 13 skipped) and
`python tools/dev.py app check` (0 errors) after the changes.

## What is left, in priority order

1. **Overpass is tried once per press, from one server.** Bellefonte needed five
   presses over 15 minutes. Proposed: in `fetch/mapdata`, retry a busy answer (502,
   503, 504, 429, timeout) two or three times with 20 to 60 s waits inside the source,
   showing "busy, trying again in 30 s" as progress; fall back to a second public
   Overpass instance; let the wizard retry failed sources once by itself before showing
   Try again.
2. **A long build cannot be followed or re-joined.** Proposed: the engine keeps the
   running build's last progress per map and `get_build_status` returns it (stage,
   fraction, started at); the panel polls it, so closing the panel, a second window or a
   reload shows the same bar and elapsed time. Show the last minute's build log lines in
   a "What is it doing?" disclosure, and a message for the final move into place.
3. **No time estimate.** Proposed: store each finished build's stage durations in the
   library (not in the output, rule 8) and estimate "about N minutes left" from the
   last build of any map on this computer; weight the bar from the same numbers
   instead of the fixed Lock Haven weights.
4. **407 findings with no triage.** Proposed: in the Library, a short grouped list
   ("48 roads cross water without a bridge", ...) with severity, each opening the world
   map filtered to that kind; show the high ones first; reconcile 407 vs 402.
5. **Respawn and shop picks by name only.** Health offices became hospitals, a fish
   and boat office a police station, a building supplier an Ammu-Nation. Proposed: the
   service picker requires `amenity=hospital` / `amenity=police` for respawn points and
   falls back to "none in the box, use the town centre" rather than the nearest
   health-related name; show raw multi-value names (`a;b`) as the first value.
6. **Setup defaults.** The work copy is offered in a hidden AppData folder on the
   system drive; propose Documents or the drive of the game folder, and show the full
   path and free space before the picker. Count a step that wants an update as not done.
7. **"Out of date" blames the user.** "The build switches have changed" appears when
   only the generator's defaults moved. Proposed: say "The map builder has changed
   since this map was built; build again to get the improvements".
8. **Required vs optional disagree** between the wizard (flood banks optional) and the
   Build panel (flood banks missing), and "Elevation (optional)" reads as skippable.
   Proposed: one source of truth (`runner.needed_sources`) for both, and label
   elevation "recommended: without it the ground is flat".
9. **Layout at both ends of the size range.** Proposed: a wider or resizable sidebar
   above 1600 px, "In the game" as its own tab or section at the top, and fit the box
   to the map view on open.
10. **Developer words left in user text**: "Generator 5" tooltip, file names in the
    world map layer notes, "Written by realterrain.py." in the places file, the folder
    picker's "[ ]", "Use this folder: done.".
11. **Stop waits for the stage to end** (164 s in the buildings stage). Proposed: call
    the stop check inside the long loops of buildings, streetscape and models, as the
    terrain tiles already report per tile.
12. **Play still blocks on any running `gta_sa.exe`** (`profiles.launch` uses
    `process_running`): with the user's own install running, Play says "The game is
    already running. Switch to the game window", which points at the wrong game.
    Proposed: the same path test as install, with a message that names the other
    folder.
13. **First run lands on the Library**, not on Setup, and Play gives no hint when the
    map is not switched on. A place search for out-of-range coordinates ("-95, 500")
    is sent to the online search as text and finds street numbers in Argentina and
    Australia; it should say the coordinates are out of range.

## State left behind

- The temporary game copy (`local/tmp-e2e/work-copy`) changed: Bellefonte is installed
  and switched on; Lock Haven is installed and switched off; Kiruna was removed and
  installed again from its (out-of-date) library build, so its installed bytes are not
  the earlier ones (0.7 GB listed now against 0.8 GB before). Its runtime plugin was
  updated by Setup's "Update it".
- Bellefonte is installed only in the temporary copy, **not** in `local/work-copy`.
- `local/tmp-e2e/settings-43.json` holds this pass's choices (game folder F:, work copy
  the temporary one).

## Not verified

The built Bellefonte map was not run in game. The desktop shell's folder pickers,
sidecar start and window sizes were not tried. The work copy creation, ModLoader
download and base archive were not run from the app in this pass.

## Part 2 (same day, afternoon): the leftover list

Same setup (temporary library, settings and game copy, browser build driven headless).
No game was launched. Items are numbered as in "What is left" above; item 5 (respawn
picks) went to the generate lane. Seen in the browser unless marked read or unit-tested.

### 1. Overpass: retries, a second server, one retry by itself

- `fetch/mapdata.patient_post` wraps the one replaceable post function for each source.
  On a busy answer (HTTP 429, 502, 503, 504, a timeout) it asks the second public
  server at once (`overpass.kumi.systems`, chosen because it answered a one-node test
  query in 1 s while `overpass.private.coffee` and `overpass.osm.jp` did not), then waits
  30 s, counting down in the progress text ("the OpenStreetMap service is busy; asking
  again in 25 s"), and asks both once more. Other errors and other addresses pass
  straight through. Stop during the wait stops the download (the fetch loop re-raises
  `Cancelled` instead of reporting it as a failed source). The wait is injectable
  (`sleep`), so the tests never wait. Tests: five new in `engine/tests/test_map_data.py`.
- The data step's note says so in words.
- The wizard tries the failed sources once more by itself after 60 s when every failure
  can be retried, with "Try now" and "Don't try by itself" (`46-auto-retry-countdown.png`;
  seen with the engine cut off from the network: it counted down, retried once, then
  left Try again to the user).
- Not seen against a really busy Overpass this afternoon.

### 2. Following and re-joining a running build

- `api/buildtrack.py` wraps the build's progress report. `get_build_status` now carries
  `live` while a build of the map runs in this engine: the message, a bar fraction,
  elapsed seconds, seconds left, where the estimate comes from, whether it is slower than
  last time, and the last 12 messages. The Build panel polls it, so leaving the map and
  coming back, a reload, or a second window shows the same bar, times and Stop
  (`43-building-own.png`, `44-building-rejoined.png`). A new engine function `stop_build`
  stops a build from a window that did not start it (seen: a Kiruna build stopped from
  the re-joined panel; its earlier output hash `8cf12d6b...` unchanged). Not added to the
  MCP list (outside this lane); CLI and RPC reach it by name.
- "More about this build" lists the last messages with their times; "Space, the last
  build and the last game" holds the last build's notes (`build-log.jsonl`).
- The quiet last stretch after the last stage now reads "Finishing: checking the new
  files and putting the build in place (about 48 s)".

### 3. Estimate and bar weights from past builds

- Stage times of each finished build go to `<library>/stats/build-times.json` (last 20
  builds), never into a build's output or manifest, so builds stay deterministic. The
  estimate uses this map's last build, else the last build of any map on this computer,
  else the builder's reference weights ("a typical build"), and says which. The bar moves
  by those times; a stage that reports its own progress (terrain tiles) is placed by it.
- For the Bellefonte rebuild below, the history was seeded by hand with the stage times
  read off the morning's build (920 s), since that build finished before the code
  existed. Tests: `engine/tests/test_build_track.py`.

### 4. Findings grouped, counts that agree

- `get_build_status` findings now carry `groups` (kind, plain title, count, how many on
  the map, worst severity), `on_map` and `notes`. The Library shows "402 places may need
  a look, 1 important. Plus 5 notes from the build.", the four most severe groups and
  "Show all 21 kinds"; each line opens the world map with "Needs a look" switched on and
  both the list and the map filtered to that kind (`41-library-state-first.png`,
  `42-world-map-filtered.png`: all 48 "Roads crossing water with no bridge" lie along
  Spring Creek and Logan Branch). The world map's count is 402 and its note says the
  other 5 are notes listed in the Library. Marker labels use the plain titles. Test in
  `engine/tests/test_findings_api.py`.

### 6. Setup defaults

- The suggested work copy is now a visible folder in the user's home
  (`C:\Users\<user>\SAndbox Earth work copy`), or `<game drive>\SAndbox Earth work copy`
  when the game sits on another drive with more room; the summary names the suggested
  path. Unit-tested only (the temporary copy already existed).
- A step that wants an update (the runtime plugin) no longer counts as done: the Setup
  badge showed "1" this afternoon because the plugin in the temporary copy is older than
  the one the plugin lane has built since.

### 7. "Out of date" wording

When only the builder's defaults changed, the reason now reads "The builder's standard
settings have changed since this map was built." (or just the builder line), folded
under "Why out of date?" with "Build again to get the changes; until then the map plays
as it was built." Bellefonte showed exactly this in the afternoon, after the other
lanes' changes. Tests pin the strings to `build/manifest.outdated`.

### 8. Required and optional data

`describe_data_sources` and `fetch_map_data` now take "required" from the builder's own
`runner.needed_sources` for the map's switches. Elevation, ring elevation, flood banks,
car parks and airfields, and districts are required (they were marked optional in the
download table while the build refused to start without them); scenic ring land cover,
More shops and services, Railways and Small things stay optional. Test in
`engine/tests/test_map_data.py`.

### 9. Stop inside long stages (described, not changed)

Stop is honoured wherever the builder reports progress: `build/progress.Progress._emit`
calls the stop check on every `stage()` and `within()`. The buildings stage
(`build/pipeline.py` from `progress.stage("buildings")`), the streetscape stage and the
stand-ins and radar stage report nothing inside, so a Stop waits for their end (164 s in
the morning, 165 s again this afternoon on Kiruna). There is no cheap safe check at the
API or runner level: the only outside lever is raising an exception into the build
thread, which can land inside a half-written file or a held lock. What the stages need:
call `progress.within(done, total, detail)` once per building tile (or per 100
buildings) and once per streetscape and stand-in tile, as the terrain tiles already do.
That both moves the bar inside the stage and makes Stop answer within seconds.

### 10. Play with another game running

`profiles.launch` now uses the same path test as install: a game running from the copy
says "already running"; a game running from another folder says "Another San Andreas is
running. It was started from <folder>, not from the game copy. Only one copy of the
game can run at a time." Test in `engine/tests/test_build.py` (the start function is
replaced, so nothing is started).

### 11. The Library column

- The selected map's state comes first: one headline ("Not built yet", "Building",
  "Built, but out of date", "Ready to play", "Installed, switched off", "Built, not in the
  game yet"), one short line, the bar while building, and the three buttons. Then what
  blocks a build, then the findings. Switches and weather are folded under "Settings for
  the next build"; space, the build notes and the last game run under "Space, the last
  build and the last game"; long explanations under "Why?" folds. The map list is
  compact (coordinates moved to the tooltip) and scrolls on its own; the map's own
  buttons (Open world map, Download data, Rename, Delete) sit under its panel.
- The sidebar is 320 px in windows up to about 1230 px wide and grows to 440 px
  (`45-size-1024x600.png`, `45-size-1920x1080.png`, `45-size-2560x1440.png`).
- Play explains itself when the map is not switched on.

### 12. Developer words

Fixed: the version tooltip ("SAndbox Earth 0.5.0, map builder 5: a map built by an
older builder shows as out of date"), the world map's layer notes ("none yet: they come
with the first build", "where the last build put them"), the folder picker's "[ ]" (a
drawn folder shape), Setup's "Use this folder: done." ("Done just now."). Left:
`build/terrain.py` still writes "Written by realterrain.py." into the places file
(build lane).

### 13. First run and coordinates

The app opens on Setup when no game folder is chosen yet (read; this settings file
already had one). Coordinates out of range ("-95, 500") are refused with "Those
coordinates are not on the Earth" and never sent to the online search (test in
`engine/tests/test_place_search.py`).

### Files (part 2)

Engine: `fetch/mapdata.py`, `api/buildtrack.py` (new), `api/build.py`, `api/findings.py`,
`api/markers.py`, `api/mapdata.py`, `api/setup.py`, `setup/profiles.py`, `_platform.py`.
Tests: `test_map_data.py`, `test_build_track.py` (new), `test_build_failure_report.py`,
`test_findings_api.py`, `test_worldmap.py`, `test_build.py`, `test_setup.py`,
`test_place_search.py`. App: `lib/BuildPanel.svelte` (rewritten), `lib/NewMapWizard.svelte`,
`lib/WorldMap.svelte`, `lib/Setup.svelte`, `lib/PathPicker.svelte`,
`lib/types.ts`, `routes/+page.svelte`.

### Not done in part 2

- The Bellefonte rebuild that would check the estimate against a real build: paused at
  14:00 because the owner used the app from this working tree (no code edits in his
  lanes meanwhile). The history is seeded with the morning's 920 s stage times, so the
  next Bellefonte build will show "this map's last build" as its source.
- `api/build.py` `_plugin_need` (done after the owner's session started, engine only):
  the note now names each pool the map outgrows, pointer nodes and the Dummys pool
  ("more small movable things (sign posts, bins, barriers) than the game's stock pool for
  them holds (about N, stock M, raised to K)"), and never prints "None"
  (`test_plugin_need_in_plain_words_for_each_pool`).
- Item 9 (Stop inside long stages) and the "Written by realterrain.py." header are in
  the build lane.
