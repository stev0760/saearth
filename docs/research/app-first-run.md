# The app-only path: first-run setup and the new-map wizard

Date: 2026-11-25, updated 2026-11-26 (section "2026-11-26" below: downloads with
consent, the desktop shell, rename/delete/stop, and the plan for "Build and install").
What a first-time user can now do in the desktop app without developer docs, what is
still missing, and what is the owner's to decide.

Tested for real: the UI in a browser against a real engine (`python tools/dev.py app
web`, driven by Playwright) at desktop width (1366 x 820) and phone width (390 x 844),
with an empty test library and settings file under `local/` (deleted afterwards), the
real game install read only, and a real work copy made in a temporary folder (deleted
afterwards). The desktop shell (`app dev`, Tauri) was not started. The game was not
launched. Screenshots: `local/shots/app-flow/`.

## What a first-time user sees, step by step

### Start

1. **Welcome** (`01-welcome-desktop.png`, `09-welcome-phone.png`; first Setup screen
   `02-setup-start-desktop.png`, `09-setup-start-phone.png`). The 2D map starts on the
   whole world, not North America. Empty library: "Make a map" (no game
   needed) and "Set up the game" (needed later, to play). The header has Library and
   Setup; Setup shows how many required steps are left.

### Setup (`get_setup_status`, one checklist; every step names the engine function that does it)

2. **Game folder** (`02-setup-start-desktop.png`). The engine looks in the usual
   install places and the installer's registry entry and offers what it found ("Use
   F:\...\GTA San Andreas"), or "Choose game folder" opens the in-app folder picker.
3. **Checks** (`03-setup-game-found-desktop.png`): version (1.0 US detected from the
   exe on disk; this check is new: the engine had none. It ports plugin-sdk's
   `detect_game_id` signatures and reads them from the file through the PE section
   table. plugin-sdk itself has the old `0x82457C` test commented out; this install
   matched the HOODLUM signature at `0x401000`. An unrecognised exe is a warning, a
   known other version is a problem; the app never says where to get another exe), game script (reuses the existing check: the shop table's `expect` line in
   `data/services/stock-doors.txt`; unmodified main.scm, else a warning that shops will be
   left out), and a note that the game folder is only read, which other add-ons will
   also load in the copy (here GInputSA, widescreen fix, a d3d9.dll), and that saved
   games and settings live in Documents and are shared by every copy.
4. **Work copy** (`04-setup-folder-picker-desktop.png`, `05-setup-copying-desktop.png`):
   says how big it is and how much space is free; suggests a per-user folder (never
   Program Files); asks for confirmation; copies with a progress bar (4.7 GB here, under
   a minute on this machine). The copy is made in `<folder>.partial` and renamed at the
   end, so an interrupted copy is never mistaken for a finished one; a retry replaces
   the unfinished one.
5. **ASI loader**: found in the copy here (the install has Silent's loader). Otherwise
   the step says what to download (Ultimate ASI Loader, link to its releases) and
   installs it from the downloaded .zip.
6. **ModLoader** (`06-setup-modloader-todo-desktop.png`,
   `07-setup-pick-modloader-zip-desktop.png`): the user downloads the release .zip
   (link shown; a matching file in Downloads is pre-selected), then picks it; the
   engine installs `modloader.asi` and the `modloader` folder, skipping anything else
   in the zip and any path that leaves the target.
7. **Base archive**: one click, about two seconds here. The output is byte-identical
   to the one `tools/spikes/baseimg.py` makes (sha256 compared against the dev work
   copy's file, read only).
8. **Runtime plugin**: one click; copies the built `saearth.asi`.
9. **All done** (`08-setup-all-done-desktop.png`, `30-setup-done-phone.png`), plus the place-search privacy switch
   and where the library and settings live.

### New map wizard

10. **Place** (`10-wizard-search-desktop.png`, `21-wizard-search-phone.png`): search
    in any language (tested live: 白川村, Кам'янець-Подільський), or type
    coordinates, or pan and click. Results show the name in the UI language, the
    local name in its own script and the full place label, with the search service's
    attribution.
11. **Box** (`11-wizard-box-moved-ring-desktop.png`): the 6 x 6 km box with its 750 m
    cells can be dragged (mouse or touch); "Ring" zooms out to the scenic ring. Box and
    ring size are under "Box and ring size".
12. **Name** (`12-wizard-name-desktop.png`): prefilled from the chosen place; any
    script.
13. **Data** (`13-wizard-data-sources-desktop.png`, `22-wizard-data-phone.png`): every
    source with what it is, provider and link, licence and attribution, rough size,
    and whether it is already on this computer; total MB; a note that the public
    OpenStreetMap service is often busy and failures can be retried.
14. **Download** (`14-wizard-downloading-desktop.png`,
    `15-wizard-downloaded-desktop.png`): one source at a time with a progress bar and
    the row being downloaded marked. A failed source shows why and what to do, with
    details behind a disclosure; "Try again" asks only for what failed; "Continue
    without them" is allowed when only optional sources failed. Real run (Shirakawa,
    Japan): all 11 sources arrived in about five minutes, 31 MB.
15. **Scan** (`16-wizard-scanning-desktop.png`): service spots, pickup spots, then the
    map picture, all offline from what was downloaded. Shirakawa: 29 service spots,
    181 pickup spots.
16. **Look** (`17-wizard-done-desktop.png`): "Open world map". The "Build and install"
    step is shown and marked as not available in the app yet, with the reason (map
    assembly is still a developer script, being moved into the engine).
17. **World map** (`18-world-map-desktop.png`, `25-world-map-phone.png`): the existing
    world map, with Japanese shop names as they are in the map data.

A library map whose data is missing or partial has "Download data", which opens the
wizard at the Data step for that map (phone: `26-wizard-resume-data-phone.png`,
`27-wizard-download-done-phone.png`, `28-wizard-scanning-phone.png`,
`29-wizard-done-phone.png`, all from the cache; the rescan gave the same 29 and 181
spots).

### Errors

Engine errors now carry what went wrong, why, what to do, whether retrying can help,
and the technical detail (JSON-RPC `error.data`). The app shows them with one
component; details are behind a "Details" disclosure; "Try again" appears only where
it can help. Examples: `23-setup-error-phone.png` (a folder that is not the game),
`24-wizard-search-off-error-phone.png` (online search switched off). An unexpected
engine fault now says it is a fault in the tool, not the user's doing, and includes
the exception text instead of only "internal engine error". The world map uses the
same component.

## What the app does itself, and what needs the user's hands

| Step | Who | Why |
|---|---|---|
| Find the game folder | App (common places, registry), or the user picks it | |
| Check version and script | App | Read only |
| Make the work copy | App | |
| ASI loader | App, if the install already has one; else the app downloads Ultimate ASI Loader after the user agrees (or installs a zip the user picked) | Decision 0011 |
| ModLoader | App downloads it after the user agrees (or installs a zip the user picked) | Decision 0011 |
| Base archive | App | Built from the user's own files |
| Runtime plugin | App, when a built `saearth.asi` comes with the app | No release bundle exists yet; in a source checkout it is `plugin/build/saearth.asi` (built with Visual Studio) |
| Place search, data download, scans | App | |
| Build and install the map | Nobody in the app yet | Map assembly is still `tools/spikes/realterrain.py` |

## New engine functions (all in the registry; CLI and MCP names are the same)

Setup (`saearth.api.setup`): `get_setup_status`, `find_game_folders`,
`set_game_folder`, `set_work_copy`, `create_work_copy`, `install_asi_loader`,
`install_modloader`, `install_runtime_plugin`, `build_base_archive`,
`set_place_search_online`, `browse_folders`.

New map (`saearth.api.mapdata`): `search_places`, `describe_data_sources`,
`fetch_map_data`.

MCP exposes all of them except `browse_folders` (the app's folder picker; an agent
gets paths from its user instead of listing the user's disk) and
`set_place_search_online` (the user's own privacy choice). `search_places` and
`fetch_map_data` carry MCP's open-world hint (new `open_world` flag on
`engine_function`). CLI: `saearth setup ...`, `saearth places search`,
`saearth maps sources`, `saearth maps fetch`; CLI errors now print why and what to do.

Supporting modules: `saearth.settings` (per-user settings; environment wins and is
reported), `saearth.setup.gameinfo` (exe version from the PE file, the plugin-sdk
signatures; main.scm check reusing the shop table's `expect` line; ASI loader and
other add-ons), `saearth.setup.workcopy`, `saearth.setup.baseimg` (engine port of the
spike's base archive), `saearth.writers.img_subset` (streams chosen IMG entries
verbatim; round-trip test), `saearth.fetch.geocode`, `saearth.fetch.mapdata` (the
source list with licences, and the fetch with the same boxes the scans read).
`build_catalog` now uses the game folder chosen in Setup too.

Tests: `test_setup.py`, `test_place_search.py`, `test_map_data.py`, additions to
`test_rpc.py`, `test_cli.py`, `test_mcp_contract.py`. `python tools/dev.py check`
passes (1109 passed, 10 network tests skipped); `python tools/dev.py app check`
passes.

## Geocoder

Nominatim on button press, one request per second, cached, client `saearth-engine`,
switchable off, coordinates answered locally. Written up as
`docs/decisions/0010-place-search.md`, status proposed.

## Real versus unit-tested only

Real: setup against the real install (read only) into a temporary work copy;
ModLoader from the real release zip; base archive (byte-identical to the spike's);
plugin copy; live place search (two searches); live download of all sources for one
6 x 6 km box in Japan; both scans and the world map from that download; desktop and
phone layouts.

Unit tests only: wrong-version and unknown executables (hand-made PE files); Ultimate
ASI Loader install; refusals (inside the game folder, non-empty target, unfinished
copy made by someone else); busy, offline and cut-short download failures and their
retry; place search cache, rate limit and non-Latin answers (hand-made answers).

Not tested: the desktop shell (Tauri); a game launch with the app-made work copy;
whether Ultimate ASI Loader as `dinput8.dll` loads ModLoader in this game (the dev
machine uses Silent's loader); Linux.

## Still missing before "a new city in the app alone", by weight

1. **Build and install in the app.** Map assembly must move from
   `tools/spikes/realterrain.py` into the engine (separate job, in progress elsewhere).
   Until then the app can make, download, scan, show and edit a map, but not play it.
   It also needs: install the built map into the work copy, and a "Play" button that
   starts the game from the work copy.
2. **A release bundle**: the engine as a sidecar executable, the runtime plugin built
   and shipped next to it (today the app finds it only in a source checkout), and an
   installer. Today a user needs Python, Node and the repo.
3. **Basemap.** The 2D map uses `tile.openstreetmap.org`, which decision 0008 rules
   out for a shipped app (HANDOFF section 12, item 4: the owner's open question).
4. ~~Native file and folder dialogs and external links in the desktop shell.~~ Done
   2026-11-26 (see below).
5. **Overpass for production** (decision 0008): the wizard downloads OpenStreetMap
   data from the public Overpass server, which is fine for development only.
6. **The scenic ring's elevation** is not downloaded by the wizard (the build does it);
   the first build will download more.
7. ~~Map ids for non-Latin names.~~ Done 2026-11-26: transliterated (AnyAscii).
8. ~~Deleting or renaming a map.~~ Done 2026-11-26.
9. **A progress bar inside one source** (the 31 MB elevation tile shows no movement
   until it is done). A Stop button exists since 2026-11-26, but it takes effect
   between sources.

## Changes needed in files I was asked not to touch

- `tools/spikes/baseimg.py` could call `saearth.setup.baseimg.build` instead of its
  own copy (the output is the same bytes); `tools/spikes/emptyworld.py`'s
  `EXTERIOR_FOLDERS`, `EXTERIOR_IDE_FILES` and `exterior_model_names` now also exist in
  `saearth.setup.baseimg`.
- `docs/STATUS.md` should list the first-run setup and the wizard, and decision 0010;
  since 2026-11-26 also decision 0011 (consented add-on downloads), rename, delete and
  Stop in the app, and the build plan at the end of this note.
- `engine/src/saearth/generate/pathnodes.py` `write_path_files` writes SA files from
  `generate/`; it belongs in `writers/` (step 3 of the build plan).

## Questions for the owner

1. Geocoder: confirm decision 0010; and the User-Agent (`saearth-engine` as asked, or
   the policy's preferred name with a contact URL once there is a public URL).
2. Basemap for the shipped app (HANDOFF 12.4); the wizard depends on it.
3. ~~ASI loader advice~~ and 4. ~~downloads by the app~~: settled 2026-11-26, see
   decision 0011 and the new questions at the end of the 2026-11-26 section.
5. Is the work copy's default place (the per-user data folder, often on C:) right, or
   should the app ask every time? It needs about 5 GB.
6. Should Setup be required before the wizard? It is not now: looking at a map needs
   no game files.

## 2026-11-26: downloads with consent, the desktop shell, rename, delete, stop

Screenshots: `local/shots/app-flow-2/`. The test library, settings and work copy were
temporary folders under `local/`, deleted afterwards. The game folder was only read,
and the game was not launched.

### What changed for a first-time user

- **ModLoader and the ASI loader without a trip to GitHub.** The ModLoader step, and
  the ASI loader step when the game folder has no loader, now start with one line:
  "The tool can download ModLoader 0.3.10 (2.7 MB, MIT licence) from its own release
  page and install it". The button is "Download it for me...". It opens the
  consent box (`01-modloader-consent-desktop.png`, `03-modloader-consent-phone.png`),
  which shows:
  - the file and its size, the version and author;
  - the release page as a link, and the licence as a link;
  - what goes into the work copy;
  - that the file is checked against a SHA-256 (the hash itself is under "Checksum").

  Nothing is downloaded until "Yes, download and install". The old way is under "Or
  install a file you downloaded yourself" (`04-modloader-manual-phone.png`) and works
  offline. Pinned releases, hashes, licences and the loader choice are in decision
  0011.
- **Stop.** The data download in the new-map wizard
  (`07-wizard-stopping-desktop.png`, `08-wizard-stopped-desktop.png`), the add-on
  downloads and the work-copy copy have a Stop button.
  - Data download: Stop finishes the current source, keeps what arrived, then says so.
    "Download" goes on with the rest.
  - Add-on downloads and the work-copy copy stop at the next progress report. Nothing
    half-done is used: the unfinished download is deleted, and an unfinished copy stays
    in `<folder>.partial`, which the next try replaces.
- **Rename and Delete** for the selected library map. Screenshots:
  `05-delete-confirm-desktop.png`, `06-rename-desktop.png`,
  `09-library-rename-phone.png`.
  - Rename changes the shown name only. The box says the folder, edits and data stay.
  - Delete asks first: what is removed, that it cannot be undone, that downloaded data
    stays, and that the game folder and the work copy are not touched.
- **Readable folder names for any script.** A map named only in a non-Latin script now
  gets a transliterated id instead of `map`:
  - `Αθήνα` becomes `athina`; `Кам'янець-Подільський` becomes `kam-yanets-podil-s-kiy`.
  - `白川村` becomes `baichuancun`. That is the Mandarin reading of the characters, not
    the Japanese "Shirakawa".
  - `القاهرة` becomes `lqhrh`: Arabic script writes no short vowels.

  This uses AnyAscii (ISC licence, one 345 KB wheel, no dependencies). Latin names
  keep the old ids. A name that would be a Windows device name (`con`, `com1`) gets
  `-map` appended, because Windows cannot make such a folder.
- **The desktop app** (Tauri) now uses the system's own dialogs and opens links in the
  system browser (details below). The window is titled "SAndbox Earth", opens at
  1280 x 800 centred, and cannot be made smaller than 900 x 600. The product name in
  `tauri.conf.json` is "SAndbox Earth" (was "sa-earth").

### Engine and front doors

New engine functions:
- `download_addon(addon)`: open-world, idempotent. Module `saearth.setup.addons`.
- `rename_map(map_id, name)`: idempotent.
- `delete_map(map_id)`: destructive. It removes only `<library>/maps/<id>`. The id is
  checked by the same rule as `open_map`, and the folder must sit directly in `maps/`
  and not be a link. Read-only files on Windows are handled.

`get_setup_status`: the ModLoader and ASI loader items carry a `download` offer when
there is something to download.
- The offer has the file, host, release page, licence, size, SHA-256, author, what is
  installed, whether it is already cached, and the consent text.
- The `action` button is now "Install from a file" (the manual path).

Cancelling (transport, not an engine function):
- The JSON-RPC client sends `{"method":"cancel","params":{"id":N}}`. The call then
  raises `Cancelled` (code -32800, "Stopped", with why and fix) at its next progress
  report. `ctx.check_cancelled()` is there for loops without progress.
- When the connection closes (the app quits), every running call is asked to stop, so
  a worker thread cannot keep the engine alive.
- The UI passes an `AbortSignal` to `engine.call`.

Zip safety, also for zips the user picks:
- Only plain relative member names are read. Absolute paths, drive letters, `..`, `:`
  streams, device names, trailing dots or spaces and control characters are rejected.
- Symlink entries are skipped.
- An archive is refused if it unpacks to more than 256 MB in total or 64 MB in one
  member.
- Every target path is checked to be inside the work copy.

CLI: `saearth setup download modloader|asi_loader`, `saearth maps rename <id>
<name>`, and `saearth maps delete <id> --yes`. Without `--yes` it says what would be
lost and stops.

MCP gets `rename_map` and not `download_addon` or `delete_map`:
- `download_addon` installs third-party programs, and the user agrees to that in the
  app after seeing what it is. An agent cannot give that consent for them.
- `delete_map` throws away hand edits for good. HANDOFF section 10 already lists
  "deleting maps" among the things that need confirmation, and MCP has no
  confirmation step.
- `rename_map` only changes a label and can be undone.

The MCP instructions now say that the add-on downloads need the user's consent in the
app. This follows how `browse_folders` and `set_place_search_online` were kept off.

Tests:
- `engine/tests/test_addon_downloads.py`, 25 tests: the pin table, the offer, download
  and cache, mismatch, oversize, a damaged cache, offline plus the manual path, stop,
  unsafe member names, symlinks, an oversized archive, rename and delete through the
  registry, and stopping the map data download. Two more tests download the two real
  pinned files and checks them; they run only with `SAEARTH_NETWORK_TESTS`, and they were
  run here and passed.
- Additions to `test_library.py` (transliteration, rename, delete including a read-only
  file, unsafe ids), `test_rpc.py` (cancel; closing the connection stops a running
  call), `test_cli.py` and `test_mcp_contract.py`.

### Verified where

Real desktop window (`python tools/dev.py app dev`, Tauri 2.12.7 with WebView2
158, Rust 1.100 from `%USERPROFILE%\.cargo\bin`, which is not on the default `PATH`):

- The sidecar engine started from `.venv`. The app connected ("Engine 0.0.1") and
  showed the library from the test folder (`20-desktop-library.png`).
- **Native folder dialog**: "Change" on the game folder opened the Windows folder
  dialog. The path was put into its name box and OK pressed through Win32 messages
  aimed at that dialog only. The engine took the folder.
- **Native file dialog**: "Install from a file" on ModLoader opened the Windows file
  dialog with a "Zip archive (*.zip)" filter, titled "ModLoader: Install from a file"
  (`21-desktop-native-zip-dialog.png`). Picking `modloader-v0.3.10.zip` installed
  ModLoader into the test work copy.
- **Links**:
  - Clicking an `https://` link in the window was intercepted, and a new Firefox
    process (the system browser here) started at that moment.
  - The opener plugin refuses `file://` URLs ("Not allowed to open url ..."), so its
    permissions are in force.
- **Clean stop**: the window was closed with `WM_CLOSE` during a data download
  (`23-desktop-downloading.png`). The app, the `.venv` launcher process and the real
  Python engine process were all gone within 0.6 s. No `vite`, `tauri` or engine
  process was left.
  - The engine is killed in the middle of a source. The fetchers write their cache
    entries to a temporary `.part` file and rename it (checked in `fetch.dem`,
    `fetch.buildings`, `fetch.banks`, `fetch.geocode`), so a kill leaves no entry that
    looks finished.

How the window was driven:
- WebView2 started with `--remote-debugging-port`, and the page was driven over the
  DevTools protocol (clicks, reads, screenshots).
- The native dialogs were captured with `PrintWindow` and filled through Win32
  messages to that dialog only. No keystrokes went to the desktop, because another
  agent's unattended game run was in progress.

Browser build (`app web`, Playwright, 1366 x 820 and 390 x 844):
- consent box, real downloads of both pinned files (hash checked, installed into the
  test work copy);
- install from a picked zip;
- rename, delete with confirmation;
- wizard Stop during a real download from the public services (stopped after
  elevation; the rest showed as "To download" and could be resumed).

Unit tests only:
- a hash mismatch and an oversized download from a real server;
- Stop of an add-on download (too fast to catch by hand) and of the work-copy copy;
- the hostile zip cases.

Not tested:
- the stopped wizard rows now say "To download" instead of "Waiting" (changed after
  the browser run; type-checked only);
- Ultimate ASI Loader v9.7.4 in game (decision 0011, the in-game check);
- a release bundle (`app build`);
- Linux.

### Still missing (updated)

1. **Build and install in the app**: plan below.
2. **A release bundle**: engine as a sidecar executable, the plugin shipped next to it,
   an installer.
3. **Basemap** for a shipped app (HANDOFF 12.4).
4. **Overpass for production** (decision 0008).
5. **Progress inside one source** of the data download, so Stop can act inside the
   31 MB elevation tile too. It needs a byte callback in `fetch.dem.http_download` and
   the other fetchers.
6. **The ring elevation** is still downloaded at build time.
7. **The in-game check** of Ultimate ASI Loader (decision 0011).
8. **Downloads folder suggestion**: on a machine without a Downloads folder in the
   usual place (as here), the manual path has no pre-selected zip. The native dialog
   then opens at the last folder Windows remembers.
9. **An unpacked release in the desktop app**: the native picker for "Install from a
   file" accepts only `.zip` files, so a user who unpacked the release cannot pick the
   folder there. The in-app picker (browser) still accepts both.
10. **`app dev` from a fresh shell**: Rust is installed on this machine, but
    `%USERPROFILE%\.cargo\bin` is not on `PATH`, so `python tools/dev.py app dev`
    cannot find cargo until it is added.

### Questions for the owner (new)

1. Decision 0011 recommends Ultimate ASI Loader (clear MIT licence, adds one file,
   replaces no game file) pinned at v9.7.4 rather than the brand-new v10 line. Is that
   right? It still needs one in-game run: Ultimate ASI Loader plus ModLoader plus
   `saearth.asi` on a work copy without the vorbisFile-style loader.
2. The dev machine's loader is not one of Silent's releases. It is an 18,944-byte
   `vorbisFile.dll` from 2005. Should the app warn about unknown loaders in the game
   folder, or keep accepting any loader that is there?
3. When a newer ModLoader or Ultimate ASI Loader comes out, who updates the pin table,
   and with which check (an in-game run before the pin changes)?
4. MCP and HANDOFF section 10 disagree. Section 10 says anything touching the work copy
   needs confirmation. The first-run job exposed `create_work_copy`,
   `install_modloader`, `install_asi_loader`, `install_runtime_plugin` and
   `build_base_archive` on MCP without one. The build plan keeps `install_map` and
   `launch_game` off MCP for that reason. Should the setup tools come off MCP too, or
   should MCP get a confirmation step?

## Plan: moving map assembly into the engine ("Build and install" in the app)

This is the input for the next, exclusive job. It rests on a read of
`tools/spikes/realterrain.py` (3,028 lines; `main()` from line 1133), the glue modules
it imports, `tools/spikes/shoot.sh`, `tools/workcopy.py` and
`tools/spikes/run_unattended.py`. Line numbers are as of 2026-11-26 and will drift.

### What realterrain.py does, in order

Setup (RT 1397-1420):
- Options come from argparse (about 55 of them, below).
- `SAEARTH_SA_INSTALL` and `SAEARTH_LIBRARY` are read from the environment.
- The recipe is loaded (default `recipes/lock-haven-pa.json`), with `ScriptSettings`.
- A `LocalFrame` is set up: the core is 24 x 24 tiles of 250 m, sampled every 12.5 m.

**Phase A: compute** (writes nothing today; it should write world-model layers)

| # | Stage | Lines (RT) | Engine today | Glue today |
|---|---|---|---|---|
| A1 | Elevation of the core: fetch and sample | 1422 | `fetch.dem`, `generate.heightgrid` | |
| A2 | Airfield surface and grading (optional) | 1431-1439 | `generate.parking`, `generate.airfield` | `mapextras.fetch_vehicle_sites` |
| A3 | Hand edits: open the map, effective override log | 1447 | `library`, `edits` | `needslook.map_entry_and_edits` |
| A4 | Roads: fetch, graph, edits, clean, widen; lines beneath; grade separation; rail plan; terrain grading | 1457-1527 | `generate.roads`, `generate.road_edits`, `generate.gradesep` | `needslook.beneath_lines`, `railway.plan/grade` (fetches lines, stations, a wider DEM) |
| A5 | Water bodies, levels, carving | 1532-1555 | `generate.water` | |
| A6 | Rail regrade | 1556-1561 | `generate.rail`, `generate.railbed` | `railway.grade` |
| A7 | Flood banks | 1564-1579 | `generate.banks` | `streetglue.grade_banks` |
| A8 | Settle ground under roads; road meshes; ride report; bridge structures | 1580-1630 | `generate.roads`, `generate.bridges` | `railway.settle`, `needslook.ride_report` |
| A9 | Airfield meshes | 1631-1635 | `generate.airfield` | |
| A10 | Buildings: footprints (Overture/OSM), typing, heights, roofs, entrances, facades, stand-ins, garages, meshes, overlaps | 1649-1799 | `model.building_sources`, `generate.buildings` | `facades.*` (typing, roof rules, plan, stand-ins), `streetglue.match_entrances`, `services.*` (spray sets, picks, flatten) |
| A11 | Streetscape | 1802-1819 | `generate.streetscape` | `streetglue.build` |
| A12 | Props: fetch, catalogue, choose models | 1823-1847 (`build_props` 711-779) | `fetch.props`, `catalog`, `generate.props` | local `build_props`, `object_dat_names`, `baseimg.kept_model_names` (the engine has its own copy in `setup.baseimg`) |
| A13 | Zones | 1850 | `generate.zones` | `mapextras.build_zone_plan` (fetches places) |
| A14 | Parking | 1856 | `generate.parking` | `mapextras.build_parking` |
| A15 | Ring elevation at 250 m | 1869-1873 | `fetch.dem`, `generate.heightgrid` | |
| A16 | Datum and colours | 1875-1889 | `generate.props.forest_weight` | local `shade_colours` (RT 127) |
| A17 | Rail beds | 1892-1909 | `generate.railbed` | `railway.game_beds` |
| A18 | Surfaces | 1915 | | `groundcover.surface_grid` (reads surface names from the install) |
| A19 | Ground textures and paved areas | 1931-1969 | `generate.paved` | `texturing.prepare` (reads textures from the install's `gta3.img`), `texturing.lod_colours` |
| A20 | Forest stands and crowns | 1973-2006 | | `forest.*`, `groundcover.canopy_points` |

**Phase B: assemble and write** (today one long run from RT 2008, which starts with
`rmtree(OUT)`)

| # | Output | Lines (RT) | Who writes |
|---|---|---|---|
| B1 | Tile models `sae_tNNN.dff`, LODs, one `terrain.col` | 2039-2277 | local `grid_mesh`, `skirt_mesh`, `merge_meshes` plus `texturing`, `groundcover`, `facades`, `forest` mesh helpers; `writers.dff`, `writers.col` |
| B2 | Ring band LODs | 2280-2332 | local `band_mesh`; `writers.dff` |
| B3 | Stand-in and garage models, copied out of the install's `gta3.img` | 2334-2359 | `facades.write_standins`, `services.write_spray_models` |
| B4 | Radar tiles and preview | 2362 (292-357) | local `write_radar` (renders and writes: `generate.radar.render_map`, `writers.txd`) |
| B5 | `saeground.txd`, `terrain.ide`, `terrainNN.ipl`, `ring.ipl`, `propsNN.ipl`, `standins.ipl`, `sprays.ipl`, `bridges.ipl` | 2379-2431 | `texturing.write`, local `write_props`; `writers.ide`, `writers.ipl`, `writers.txd` |
| B6 | `rail.ipl`, `data/paths/tracks*.dat`, `saearth-map.ini` | 2433-2459 | `railway.barrier_insts`, `railway.write_files`; `writers.tracks`, `writers.mapsettings` |
| B7 | `parked.ipl` or car generators | 2461-2482 | `mapextras.write_parked` |
| B8 | `data/info.zon`, `data/map.zon`, `text/saearth_zones.fxt` | 2484 | `mapextras.write_zone_files`; `writers.zon`, `writers.gxt` |
| B9 | Traffic paths `gta3.img/nodes*.dat` | 2487-2519 | local `path_graph` (456), `generate.pathnodes.compile_paths` and `write_path_files` |
| B10 | Kept stock `gta.dat` lines; retuned tree IDEs | 2524-2528 | `emptyworld.filtered_stock_lines` (reads the install's `gta.dat`), `groundcover.retune_tree_ides` (computes and writes) |
| B11 | `shops.ipl` | 2531-2561 | `services.plan_shops` |
| B12 | `pickups.ipl`, car generators | 2565-2591 | `pickupglue.plan` (reads the map's pickup layer through `api.pickups.pickup_state`) |
| B13 | `data/gta.dat`, `data/water.dat`, `data/timecyc.dat` | 2592-2620 | `writers.gtadat`, `writers.water`, `ring.patch_timecyc` (reads the install's `timecyc.dat`) |
| B14 | Restart points and `data/script/main.scm` | 2649-2685 | `services.restart_plan`, `services.resolve_shop_table` (reads the install's `main.scm`, IDEs, peds), `scm.minimal.write_minimal_scm` |
| B15 | Shot list (spike only) and `saearth-places.txt` | 2687-2899 | `roadshots`, `bridgeshots`, `looks`, the shot parts of `services`, `railway`, `pickupglue`, `mapextras`, `groundcover`; local `play_places` |
| B16 | Copy places and `main.scm` into `<library>/maps/<id>/build/` | 2900-2906 | local |
| B17 | `road-ride.json`, `findings.json` (also copied into the map's `build/`) | 2909-2965 | `needslook.write_ride`, `needslook.write_findings` (runs every `analysis.detect_*` and writes; `place_positions` fetches places again) |

**Places where computing and writing are mixed** (they break the rule "stages write
model layers, writers are a final step"):
- B1, the tile loop;
- B4, `write_radar`;
- B10, `retune_tree_ides`;
- B17, `write_findings`;
- B3, copying models out of `gta3.img` while assembling. That is acceptable as a
  writer step, but it belongs in `writers/`.
- In the engine itself, `generate/pathnodes.py:245 write_path_files` writes SA files
  from inside `generate/`. It should move to `writers/`.

**Glue size** (lines): `services.py` 761 (about half of it shots), `bridgeshots.py`
538, `railway.py` 517, `looks.py` 447, `texturing.py` 417, `mapextras.py` 398,
`emptyworld.py` 386, `pickupglue.py` 342, `needslook.py` 313, `groundcover.py` 303,
`facades.py` 292, `ring.py` 271, `roadshots.py` 198, `forest.py` 188, `streetglue.py`
141, `baseimg.py` 129, plus about 1,000 lines of local functions in realterrain.py
itself.
- The shot modules (`roadshots`, `bridgeshots`, `looks`, and the shot parts of the
  others) are test tooling. They stay in `tools/spikes/`.
- Everything else moves.

**Install and launch today**:
- `tools/workcopy.py spike <name>` (`cmd_spike`, line 126):
  - needs `<work copy>/modloader`;
  - removes every other `modloader/saearth-spike-*` folder unless `--keep-others`;
  - copies `local/spikes/<name>` to `modloader/saearth-spike-<name>/`;
  - puts `saearth-places.txt` and `saearth-map.ini` next to `gta_sa.exe`, or removes
    them there when the spike has none.

  Those two files beside the exe mean that **only one map can be active at a time**.
- `run_unattended.py` (237 lines):
  - writes `saearth-autostart` and the shot list into the work copy, starts
    `gta_sa.exe`, and polls `saearth-runtime.log`;
  - stops on FAULT, process exit, "shots done", or "game state 9" plus a hold time;
  - kills the game and copies the log and screenshots (BMP to PNG) to
    `local/shots/<label>/`.

  Muting, the device dialog and starting a new game are done by the plugin when
  `saearth-autostart` exists (`plugin/src/main.cpp:140-208`).
- `shoot.sh` = realterrain.py, then `workcopy spike realterrain --no-launch`, then
  `run_unattended.py`.

### Options (realterrain.py argparse) and where they go

The roughly 55 options split into three groups:
1. **Map settings**, which belong in `recipe.settings`, the user's choices:
   - `--roads`, `--water`, `--buildings`, `--buildings-source`, `--props`, `--zones`,
     `--parked`, `--airfield`, `--garages`, `--rail*`, `--shops`, `--shop-blips`,
     `--shop-globals`, `--pickups`, `--start-money`, `--building-preset`, `--far-clip`,
     `--ring-km`.
   - Most of these should simply be on for an app build. The app should not show 50
     switches.
2. **Tuning with a fixed good value**, which belongs in a versioned
   `BuildOptions` default:
   - `--lod-*`, `--skirts`, `--tile-distance`, `--tiles-per-ipl`, `--stand-*`,
     `--round-crowns`, `--road-section`, `--mapped-widths`, `--no-drape`,
     `--rail-height`.
   - Changing one of these defaults changes the output, so it goes with a
     `GENERATOR_VERSION` bump.
3. **Spike-only**: `--shots`, `--out`, `--no-*` switches used for comparisons. These
   stay in the spike shim.

The current defaults are not "everything on":
- `--roads`, `--water`, `--buildings`, `--props`, `--zones`, `--surfaces`, `--garages`
  and `--parked` are all off by default, and shoot.sh runs pass them explicitly.
- The first commit must write down the option set the Lock Haven test map is really
  built with (from `local/spikes/realterrain.build.txt` and the latest
  `docs/spikes/*.md`). That set becomes the app's default.

### Target shape in the engine

A new package `saearth.build` (not under `generate/`, which stays stages only):

- `build/options.py`: `BuildOptions` (pydantic, frozen). Built from
  `recipe.settings` plus the defaults; `from_args` for the spike shim. It is
  serialised into the build manifest.
- `build/inputs.py`: `BuildInputs`, everything a build may read, gathered once and
  checked before any work starts:
  - the recipe and the effective edits;
  - the data snapshot: the cache entries `describe_data_sources` lists, and nothing
    fetched now;
  - the game folder, read only, for textures, `gta.dat`, `timecyc.dat`, `main.scm`,
    IDEs and `object.dat`;
  - the catalogue;
  - the map's service and pickup layers.
- `build/stages.py`: one function per A-stage, taking the inputs and earlier layers
  and returning a layer. Large layers are pickled or written as npz under
  `<map>/model/`, keyed by stage name plus a hash of their inputs, so a rebuild after
  an edit can skip unchanged stages later. Caching is not needed in the first version.
- `build/assemble.py`: the B-steps as writers over the layers, into
  `<map>/build/.partial/`. That folder is renamed to `<map>/build/out/` at the end, the
  same pattern as the work copy, so a stopped or failed build never leaves a
  half-written map that looks finished. `build/` keeps `findings.json`, `road-ride.json`,
  `saearth-places.txt` and `data/script/main.scm` where `api.findings`,
  `api.markers` and `api.pickups` already read them.
- `build/manifest.py`: `build/manifest.json` holds the recipe hash, edits hash,
  snapshot id, generator version, options, the game-file fingerprints read (size and
  SHA-256 of `gta3.img`, `gta.dat`, `main.scm`, `timecyc.dat`), and the SHA-256 of
  every output file, in sorted order. No timestamps.
- `build/log.py`: the build log is `build/build-log.jsonl`. Each line has a stage, a
  message and counts. Durations go only to the progress messages, never into files.

### Engine functions the app will call

| Function | Flags | What it does | MCP |
|---|---|---|---|
| `check_build(map_id)` | read-only | What a build would need and what is missing, as setup-style items: data sources not downloaded, Setup not ready (game folder, base archive), catalogue not built. Each item names the function that fixes it. | yes |
| `build_map(map_id)` | idempotent | Runs phase A and phase B into `<map>/build/`. Progress per stage, weighted by the measured stage times. Stoppable between stages and inside the tile loop, through `ctx.check_cancelled()`. Returns a summary, the findings count by severity, and the manifest's output hash. Never touches the network or the work copy. | yes: it writes only into the library |
| `get_build_status(map_id)` | read-only | Last build: the manifest, whether it is out of date (recipe, edits or generator version changed since), and its log. | yes |
| `install_map(map_id)` | | Ports `cmd_spike`: needs a marked work copy with ModLoader and the base archive. Copies `build/out` to `<work copy>/modloader/saearth-map-<id>/`, removes other `saearth-map-*` folders (one active map; the app says so), and puts the two exe-side files in place. Writes an `installed.json` marker in the work copy with the map id and manifest hash. | no: it changes the work copy; HANDOFF section 10 wants confirmation |
| `launch_game()` | | Starts `gta_sa.exe` from the work copy for a person at the machine, not muted. Refuses when the work copy has no installed map, or when the game is already running. | no: launching needs confirmation (HANDOFF section 10) |
| `read_runtime_log()` | read-only | `saearth-runtime.log` and the ModLoader log tail after a run, with the faulting address if any. This gives a crash a plain message in the app. | yes |

The unattended launch (`run_unattended.py`) stays a dev tool, but should call the same
engine launch code with an `unattended=True` flag that writes `saearth-autostart` and
the shot list. That keeps "launch only through the muted path" (CLAUDE.md) true for
tests.

CLI: `saearth build <map-id>` replaces the stub (today it exits 3 with "not
implemented"). Add `saearth install <map-id>` and `saearth play`.

### How progress and findings reach the UI

- Progress uses the existing JSON-RPC notifications. The message is
  `"<stage label>: <detail>"`, which is the form the wizard already shows ("Roads:
  grading 3 of 7"). The fraction is the sum of the finished stage weights plus the
  share of the current stage. Weights come from the timings in `docs/spikes/`: a full
  Lock Haven build takes 360-730 s, of which streetscape is about 70 s and stands about
  33 s.
- Stop uses the new `cancel`. A full build takes minutes, so it must be stoppable, and
  the window can be closed safely during a build (the connection close stops it).
- Findings: `build_map` returns the counts. The wizard's "Build" step shows "Built. 3
  places need a look" with "Open world map". The world map already draws the findings
  layer (`list_map_markers`), and the findings tools already read
  `build/findings.json`.
- Errors: a stage that fails raises an `EngineError` naming the stage, with why and
  fix. A missing input is caught by `check_build` before any work starts.

### What must be true for determinism

- **No network inside a build.**
  - Today `fetch_*` downloads on a cache miss in A1, A4, A12, A13, A15 and B17, and
    `beneath_lines` and the rail planner quietly do without when offline. So the
    output depends on whether the machine is online.
  - In the engine the build gets a cache-only network (the `OFFLINE` network of
    `fetch.mapdata`) and treats a miss as a `check_build` problem.
  - The fetches the build still does now move into `fetch_map_data` as sources: the
    wider rail DEM, stations, the ring elevation and the places for `place_positions`.
- **Same inputs, same bytes.**
  - Iterate in sorted order. Most sets are sorted before output already; audit the
    glue modules as they move.
  - Seeded choices only. The engine already seeds with SHA-256.
  - Read files from sorted listings.
  - No wall clock in any output.
  - Record the game-file fingerprints in the manifest, so "same recipe + same snapshot
    + same generator version" is checkable.
- **Floating point**: numpy only, without multithreaded reductions. Note it in the
  manifest (numpy version) and compare output hashes across two machines once.
- **Golden check for the move**:
  - Before the first commit, build Lock Haven with the documented option set and save
    the SHA-256 of every output file (`local/spikes/realterrain.baseline.json`).
  - Every refactor commit must reproduce it byte for byte (a small
    `tools/spikes/outhash.py`).
  - Commits that change output on purpose (the compute/write splits should not) bump
    `GENERATOR_VERSION` and record a new baseline.

### Commit order (shoot.sh works after every commit)

0. **Baseline**: the output-hash script and the baseline for Lock Haven with the
   documented options. Nothing else changes.
1. **Options**: `saearth.build.options.BuildOptions` with the argparse defaults;
   realterrain parses into it and passes it on. Same bytes.
2. **Move glue into the engine, one module per commit**, in dependency order:
   - `baseimg.kept_model_names` and `emptyworld.filtered_stock_lines` (the engine has
     the first already, in `setup.baseimg`);
   - `ring.patch_timecyc`;
   - `texturing`, `groundcover`, `forest`, `facades`, `streetglue`;
   - `railway` (without shots), `mapextras` (without shots), `services` (without
     shots), `pickupglue` (without shots);
   - `needslook` (detectors and writer split).

   Each lands as `saearth.generate.<name>` (compute) plus `saearth.writers.<name>`
   (files) where it writes. realterrain imports from the engine, and the shot helpers
   stay in `tools/spikes/` and import from the engine. Each commit: tests for the
   moved code plus the same bytes.

   The other agent is working in `generate/`, `writers/` and `tools/spikes/`, so this
   job must own those folders while it runs.
3. **Split compute and write**: the tile loop into a tile-mesh layer and a writer; the
   radar render and its writer; `retune_tree_ides` into compute and write;
   `write_findings` into detect and write; `write_path_files` to `writers/`. Same
   bytes.
4. **Inputs and the cache-only network**: `BuildInputs`, plus moving the build-time
   fetches into `fetch_map_data` sources. realterrain gathers inputs up front and runs
   with the offline network. The bytes are the same when the cache is warm. Run
   `fetch_map_data` for Lock Haven first.
5. **Pipeline**: `saearth.build.run(ctx, entry, options, out_dir)` holds the A-stages
   and B-writers in order. `realterrain.py` becomes a shim: parse the arguments, call
   `run` with `out_dir=local/spikes/realterrain`, then write the shot list. Same bytes;
   shoot.sh unchanged.
6. **`build_map`, `check_build`, `get_build_status`**, the manifest and the build log;
   CLI `saearth build`. Test: a small synthetic recipe with a hand-made cache fixture
   and no game files (stages that need game files are skipped and say so). With
   `SAEARTH_SA_INSTALL`, the Lock Haven build must equal the baseline.
7. **`install_map`**: `tools/workcopy.py spike` calls the engine's install code with a
   different folder prefix, so shoot.sh keeps working; round-trip test on a marker-only
   work copy.
8. **`launch_game` and `read_runtime_log`**; `run_unattended.py` uses the engine launch
   with `unattended=True`.
9. **App**:
   - The wizard's "Build" step and the library's "Build and install" and "Play"
     buttons.
   - `check_build` problems are shown like Setup items.
   - Progress and Stop work as for the data download.
   - Install and Play each ask first, and say that the map replaces the one installed
     before.

Open points for the owner before step 9:
- Should more than one map be installable at once? The exe-side files would need to
  move into the map folder and the plugin would read them from there.
- Which switches the app shows: probably none at first, with a "Details" panel later.

## 2026-11-26 (afternoon): map assembly moved into the engine; Build, Install and Play in the app

What was done against the plan above, in its order, where the code showed the plan was
wrong, and what was proven.

### Baseline and determinism

- Lock Haven built twice with the full flags (the owner's play build) into two
  different folders (`local/spikes/build-move/base1`, `base2`): **identical**, 1490
  files, 754.2 MB, and identical copies in the library map's `build/`. The build was
  already deterministic run to run and does not embed its output path. The saved
  manifest is `local/spikes/realterrain.baseline.json` (also
  `local/spikes/build-move/base1.json`); `tools/spikes/outhash.py save|compare` makes
  and checks it.
- Before the baseline, every fetch the build makes was tried against the offline
  network: all were in the cache, so no run in this job downloaded anything for
  Lock Haven.
- One hazard found while moving: `services.PICK_BUILDINGS` is module state filled by
  the business stage. In the one-shot spike script that was harmless; in the engine,
  which builds many maps in one process, it would leak one build's generated buildings
  into the next. `pipeline.run` now clears it first.

### The steps as commits, with their check

| # | Step | Check |
|---|---|---|
| 0 | `tools/spikes/outhash.py` and the baseline | two builds identical |
| 1 | Glue moved into `saearth.build.glue` (bizfronts, business, facades, forest, groundcover, mapextras, needslook, pickupglue, railway, services, streetglue, texturing; `stock` from emptyworld, baseimg and ring); the tools/spikes names stay as aliases; map-data reads through `saearth.build.cached` | build A: same bytes (all 1490 files, the shot list, the library copies) |
| 2 | `BuildOptions`; `pipeline.run` (the body of `realterrain.main`) returning the layers; `terrain` (realterrain's own helpers); realterrain.py a wrapper that parses into `BuildOptions`, runs the pipeline and writes the shot list; the cache-only network for every read; the ring elevation, the wider railway elevation and the stations moved into `fetch_map_data` | build B: same bytes |
| 3 | Manifest, build log, `.partial` folder, `runner.check/build/status`; engine functions and the CLI (`saearth build/check/switches/install/installed/activate/deactivate/play/log`) | build C2 (through `saearth build`, the app's code path): 1489 of 1490 files identical; `findings.json` differs only in its `source` field ("saearth build lock-haven-pa" instead of "tools/spikes/realterrain.py Lock Haven, PA"), checked by comparing the parsed documents |
| 4 | Install, switch, remove and launch (`saearth.setup.profiles`); `workcopy spike` switches an app map off first; `run_unattended.py` uses the engine's test-mode launch | unit tests on temporary work copies; in game (below) |
| 5 | The app: the wizard's Build step, the Library's "Build and play" panel and the "In the game" list | browser run (below) |
| 6 | Fixes found by the second place: the DEM mosaic across a Copernicus latitude band edge; a failed stage reported in plain words | Lock Haven does not touch the changed path (one band) |
| - | Final check with all of the above in place | build D through `realterrain.py`: same bytes, same shot list, same library copies (448 s) |

Build C's first attempt failed at the fuel canopies: `bizfronts.write_fuel` imported
`facades` by its bare spike name inside a function, which only worked while
`tools/spikes` was on the path. A test now forbids spike-module imports anywhere in
`saearth.build` (`facades.style_views`, a shot helper, moved to the spike script).

### Where the plan was wrong or changed

- **"One module per commit, split into generate/ and writers/"** was too fine for the
  time: each check is a 7.5-minute build. The glue moved as it is, into
  `saearth.build.glue`, under a relaxed mypy setting (`ignore_errors` for
  `saearth.build.glue.*`, `pipeline` and `terrain`); the entry points (`BuildOptions`,
  `pipeline.run`, the runner, the engine functions) are typed. The compute/write
  splits of plan step 3 (tile loop, radar, tree IDEs, findings, `write_path_files`)
  are **not done**. The shot helpers inside the moved modules (services, railway,
  pickupglue, mapextras, groundcover, business) came along; only the pure shot modules
  (roadshots, bridgeshots, looks) stayed in tools/spikes.
- **Stages writing layers under `<map>/model/`**: not done; `run` keeps the layers in
  memory and returns them (the spike script makes its shots from them).
- **One active map**: the plan's `install_map` replaced the other maps. The owner's
  decision (several kept, one active) is implemented instead (Install below).
- **Optional data**: a missing source that a stage has a fallback for (railways,
  railway stations, Overture places) is a `check_build` warning, not a block; every
  other miss blocks the build before it starts, and inside a build a miss raises
  `MissingInput`, never a download.
- **Map size**: the generator only makes 6 x 6 km maps (`coords.CORE_HALF_M`), but
  the wizard offers 2 to 6 km and downloads the chosen box. `check_build` refuses a
  smaller box in plain words. Owner question below.
- **Launch in test mode**: `run_unattended.py` keeps starting and watching the game
  itself (it needs the process handle) but prepares and clears the test mode through
  `saearth.setup.profiles.prepare_unattended/finish_unattended`.

### Options (realterrain's 58 switches)

- **Map settings** (`MAP_SETTINGS`, 27): ring reach, far clip, roads, water,
  buildings and their source and preset, props, forest stands and spacing, zones,
  parked vehicles, airfield, rail and its three train settings, shops, garages, shop
  blips and globals, pickups, start money, streaming budget, service restarts,
  business fronts, name signs. An app build takes the **app defaults** (exactly the
  owner's play flags, including the stand-in tile list without tile 552) and reads
  from the recipe only `ring_km` plus six plain switches (`forest`
  dense/normal/sparse/off, `shops`, `pickups`, `parked_vehicles`, `trains`,
  `name_signs`); the far clip follows the ring (reach plus 2 km, at most 32000)
  unless `far_clip_m` is set. A test proves that `realterrain.py` with the play flags
  parses to exactly the app defaults.
- **Tuning** (`TUNING`, 18): surfaces, tree crowns, facades, stand-ins, textures,
  radar, crown shape, cards per tree, LOD distance, stride, sink, skirts, stand-in
  collision, the stand-in tile list and count, tiles per IPL, tile draw distance,
  rail height. Fixed; a change goes with a generator version bump.
- **Spike-only** (`SPIKE_ONLY`, 15): no-paths, mapped widths, no-drape, road
  section, no-structures, no-guardrails, no-streetscape, no-banks, no-long-stairs,
  parked IPL, unlinked, lod-far, lod-inset, no-lod, sign test names; plus the
  script's own recipe path, `--shots` and `--out`.

### Engine functions (CLI command in brackets)

| Function | What | MCP |
|---|---|---|
| `check_build` (check) | build readiness as setup-style items (game folder and files, map data, scans, map size, space) plus install readiness (game copy items) and the switches | yes |
| `set_build_switches` (switches) | the six switches and the ring reach, kept in the recipe | yes |
| `build_map` (build) | the build, progress by stage weighted by measured times, stoppable, returns size, output hash and findings by severity | yes (writes only into the library) |
| `get_build_status` | manifest summary, out of date and why, findings, installed and active | yes |
| `install_map` (install) | copy the build into the game copy and switch it on | yes (owner, 2026-11-26) |
| `list_installed_maps` (installed) | installed maps, the active one, dev spike folders | yes |
| `activate_map`, `deactivate_map` (activate, deactivate) | switch maps | yes |
| `remove_installed_map` | delete an installed copy to free space | no: the user's housekeeping |
| `launch_game` (play) | start the game, not muted, for the person at the computer | no: the user's act |
| `read_runtime_log` (log) | the plugin's log and the end of ModLoader's log, a crash in words | yes |

### Install and switching

`<work copy>/saearth-maps/<id>/map/` (while inactive), `.../exe/` (its
`saearth-places.txt` and `saearth-map.ini`), `.../installed.json`. Activating moves
`map/` to `modloader/saearth-map-<id>/` (a rename, nothing copied) and copies the two
exe-side files beside the exe; the map active before moves back. Every step refuses
while `gta_sa.exe` runs and works only in a folder with the work-copy marker; an
install is written into `<id>.partial` first. A unit test installs two maps,
switches, switches off and removes both, and finds the work copy byte for byte as
before (the owner's report file included). Activating removes dev `saearth-spike-*`
folders and `workcopy spike` switches an app map off, so the game never loads two
maps.

### What a user does now, in the app

Proven in the browser build (`python tools/dev.py app web`) against a temporary
library, settings file and game copy (`local/tmp-e2e/`, nothing in `local/library`
touched). Screenshots in `local/shots/app-build/`:

1. Setup, first run: game folder, game copy, ASI loader, ModLoader, base archive,
   runtime plugin (`00-setup-done.png`; for this run the copy and the add-ons were
   made with the same engine functions from the CLI, to point the copy at E:).
2. Library, New map: search a place and pick it (`01-wizard-place.png`).
3. Name, then Data: what will be downloaded, from where, under which licence; the
   scenic ring's elevation is now on the list (`02-wizard-data.png`).
4. Download with progress; the public OpenStreetMap service was busy several times,
   "Try again" fetched the rest (`03-wizard-download.png`,
   `03b-wizard-download-failed.png`).
5. Scan for shop and pickup spots, look at the map (`04-wizard-scanned.png`).
6. "Next: build": the switches, the space needed, Build with stage progress and Stop
   (`05-wizard-build-step.png`, `06-building-progress.png`). An error shows the stage,
   why, what to do and the technical details (`07-cochem-build-failed.png`).
7. Install in the game: it asks first and says the map replaces the one switched on
   before (`08-install-confirm.png`), copies with progress (`09-installed.png`).
8. Play: it asks first and says to choose New Game (`10-play-confirm.png`); "What
   happened in the last game run?" reads the runtime log (`12-last-run-log.png`).
9. Library, "In the game": the installed maps, which one the game loads, Switch on /
   Switch off / Remove (`16-build-stopped-and-switcher.png`,
   `17-library-switcher.png`); Stop during a build keeps the previous build (`16`).

The game was not started with the app's Play button (that start is not muted); every
game run below went through `run_unattended.py`, muted.

### Proven in game

| Map | Built by | Installed by | Run | Result |
|---|---|---|---|---|
| Lock Haven (temp library copy, ring 20 km) | `saearth build` (engine path, 459 s, 1490 files, 754 MB, output hash `5cd2f1fb...`) | app, Install | temp game copy, core shots | reached the game, all 9 shots, no fault (`11-game-lockhaven-*.png`, `local/shots/app-lockhaven/`) |
| Kiruna, Sweden (fresh download, 67.8 N, 25 km ring, all defaults) | app, Build (326 s, 1472 files, 759 MB) | app, Install (switched Lock Haven off) | temp game copy, overview shots | reached the game, all shots, no fault (`15-game-kiruna-*.png`, `local/shots/app-kiruna/`) |
| Lock Haven (same build) | as above | `saearth install` into `local/work-copy` | dev game copy, core shots | reached the game, all 9 shots saved, no fault; the harness hit its 165 s timeout just before "shots done" (a diagnosis build was using the CPU at the same time) |

What looked wrong in Kiruna: the New England preset everywhere (clapboard and brick,
broadleaf crowns for a subarctic birch forest); a stock "Respect lost" message on
screen at start; the far overview shot shows only haze (the camera height came from
an estimate); the airfield's "runway_end" teleport place lies 4.1 km south, outside
the map. The zone name "Kiruna" shows.

Cochem, Germany (fresh download, 50.15 N) did **not** build: first the ring crossed
the 50th parallel (fixed, see step 6), then two terrain tiles of the old town came
to 81,958 and 66,951 vertices against the game's 65,535 per model, with sparse forest
too (`local/tmp-e2e/diag.txt`): the excess is the tile's own ground, roads, steps and
buildings, not the trees. Not fixed (a tile model would have to be split); the app
reports it as "The build stopped with an error at: Terrain tiles".

Times and sizes: a full Lock Haven build 446 to 459 s (stages: terrain tiles 115 s,
streets 69 s, stand-ins and radar 62 s, buildings 47 s, water 40 s, forest 30 s);
Kiruna 326 s; install 754 MB in about 6 s on the same drive, switching instant. Each
map takes about 0.75 GB in the library and the same per installed copy.

The playable Lock Haven left in `local/work-copy` is this engine-path build:
installed with `saearth install` from the temporary library, switched on
(`modloader/saearth-map-lock-haven-pa/`, `saearth-active.json`), the old
`saearth-spike-realterrain` folder removed by the switch, no `saearth-autostart`, the
owner's `saearth-reports.txt` and `saearth-reports/` unchanged (checksums before and
after). `python tools/dev.py workcopy spike ...` switches it off again (it stays
installed; `saearth activate lock-haven-pa` switches it back on).

### Still missing before "a new city in the app alone"

By weight:

1. **Places that are not Lock Haven break the generator in new ways.** Cochem (Germany,
   on the Mosel, steep and wooded) found two in the first try: the scenic ring
   crossed the 50th parallel, where Copernicus tiles change their column count (fixed:
   the DEM mosaic now resamples across a latitude band edge), and two old-town
   terrain tiles passed the 65,535-vertex limit of one model (81,958 and 66,951
   vertices, also with sparse forest: the ground, roads, steps and buildings alone).
   The fix is a general rule (split a crowded tile into two models), not done.
   Kiruna, Sweden then built and loaded with every default.
   Each new kind of place will find more of these; the app reports them in plain
   words with the stage and the technical text.
2. **Map size**: only 6 x 6 km builds; the wizard offers smaller boxes.
3. **One regional preset** (`ne-us-small-town`) is used for every place: German
   half-timbered towns get New England clapboard.
4. **Build time**: 7.5 minutes for Lock Haven, longer for a hilly wooded place; no
   stage caching yet, so any switch change rebuilds everything.
5. **Space**: about 0.75 GB in the library and the same again per installed map.
6. **The glue is untyped** and still mixes computing and writing; preflight checks
   (object counts, streaming limits) are not run before writing.
7. **The desktop shell** was not tried with the new screens (only the browser build);
   the folder pickers and the shell's sidecar are unchanged.
8. Setup still needs ModLoader from a download (the app offers to download it with
   consent) and the runtime plugin built from source (a release bundle would carry
   it).

### What is out of date in CLAUDE.md (not edited, as asked)

- "Layout": "`tools/spikes/` holds the scripts that assemble test maps
  (`realterrain.py` builds the Lock Haven test map) ... Map assembly still lives
  there; moving it into the engine is planned work." Map assembly is in
  `engine/src/saearth/build/` now; `realterrain.py` is a wrapper that adds the shot
  list.
- "Commands": there is now an end-user path (`python tools/dev.py engine build
  <map-id>`, `install`, `installed`, `activate`, `deactivate`, `play`, `log`, `check`,
  `switches`) besides `shoot.sh`; `tools/spikes/outhash.py` checks a build byte for
  byte.
- "Rules", rule 6 ("Generation stages write world-model layers, never SA files"):
  still true of `saearth.generate`, but `saearth.build.glue` and `pipeline` (moved
  as they were) still write some SA files from compute code; the split is follow-up
  work. Worth a note so nobody copies the pattern.
- The installed-map layout (`saearth-maps/`, `modloader/saearth-map-<id>/`,
  `saearth-active.json`) is new and not mentioned.

### Questions for the owner

1. **Smaller maps.** The wizard offers 2 to 6 km boxes, but only 6 km builds. Make the
   builder take the recipe's box (a real change: tiles, stand-ins, paths), or let the
   wizard offer 6 km only for now?
2. **The ring and its far clip.** New maps default to a 25 km ring (the wizard's
   default), so the app sets the far clip to 27000; the Lock Haven play build uses a
   20 km ring and 22000. Is the "reach plus 2 km" rule right, and should the wizard's
   default be 20 km (the tested one)?
3. **Which switches the app shows.** Now: forest (dense, normal, sparse, off), shops
   and garages, pickups, parked vehicles, trains, name signs, plus the ring in the
   wizard. Enough, too many, or others (start money, weapon tiers, streaming memory
   are recipe settings without a control)?
4. **MCP and installed maps.** Build, install, activate and deactivate are MCP tools
   (per your 2026-11-26 rule); removing an installed copy and starting the game are
   not. Keep `remove_installed_map` off MCP?
5. **Space.** Each installed map is a full copy (about 0.75 GB) next to the library's
   build. Keep both, or install by moving the build into the game copy (half the
   space, but then the library has no build to reinstall from)?
6. **A town-specific place in the teleport list.** `play_places` looks for a bridge
   named "Jay" (Lock Haven's Jay Street bridge); harmless elsewhere but a Lock Haven
   special case in the generator. Replace it by a general rule ("the longest town
   bridge")? That changes `saearth-places.txt` for Lock Haven.
