# Developer setup

Everything machine-specific lives in `local/`, which git ignores. Nothing in it is
ever committed (see `docs/decisions/0001-repo-and-local-layout.md`).

## 1. Engine (Windows and Linux)

    python tools/dev.py setup
    python tools/dev.py check

Needs Python 3.12 on the machine. `tools/dev.py` itself runs on any Python 3.10+.
With Rust installed (`cargo`), `setup` also builds the engine's compiled module
(`engine/native`; `python tools/dev.py native` builds it alone). Without it map builds
give the same output, much slower (`BUILDING.md`, section 5).

## 2. App

    python tools/dev.py setup --app
    python tools/dev.py app web      # UI in a browser, with a dev engine on port 8765
    python tools/dev.py app dev      # the desktop app

Needs Node.js 22+ and pnpm. The desktop app also needs Rust (stable, via rustup) and
the Tauri prerequisites for the OS: https://tauri.app/start/prerequisites/

## 3. Local paths

Create `local/dev.env`:

    SAEARTH_SA_INSTALL=<your untouched game folder>

Dev tasks default `SAEARTH_LIBRARY` to `local/library` and `SAEARTH_WORK_COPY` to
`local/work-copy`. Set either in `local/dev.env` to move it.

End users do none of this: the app's Setup screen finds the game folder, makes the
work copy and installs what it needs, and keeps the choices in a per-user settings
file (`%APPDATA%\saearth\settings.json`, `~/.config/saearth/settings.json`;
`SAEARTH_SETTINGS` moves it). An environment variable wins over that file, and the
Setup screen says so, so with `local/dev.env` and the dev defaults the app shows the
dev paths. To try the first-run flow as a new user would, start the UI with the
variables set empty and a test library and settings file, for example:

    SAEARTH_SA_INSTALL= SAEARTH_WORK_COPY= SAEARTH_LIBRARY=local/try/library \
        SAEARTH_SETTINGS=local/try/settings.json python tools/dev.py app web

A scripted run of the UI (Playwright or any other tool that drives the page) sets
`VITE_BASEMAP=none`: the 2D map's background tiles come live from OpenStreetMap's
tile server, whose policy forbids scripts that pan or zoom the map (decision 0008,
addendum). A person using the UI by hand needs nothing.

The same steps are on the command line: `python tools/dev.py engine setup status`
(and `setup game|workcopy|modloader|asi-loader|plugin|base-archive`, `setup download
modloader|asi_loader` for the pinned releases of decision 0011), `engine places search
<name>`, `engine maps sources <lat> <lon>`, `engine maps fetch <map-id>`, `engine maps
rename <map-id> <name>`, `engine maps delete <map-id> --yes`.

## 4. Game work copy (Windows)

The game install is only ever read. Builds and spikes go to a full copy of it:

    python tools/dev.py workcopy create
    python tools/dev.py workcopy status

The work copy needs an ASI loader and ModLoader:

- **ASI loader.** Any one that loads `.asi` files from the game folder. If the
  install already has one (for example Silent's ASI Loader, which ships as
  `vorbisFile.dll` + `vorbisHooked.dll`), the copy has it too.
- **ModLoader.** Download a release from https://github.com/thelink2012/modloader/releases,
  extract it under `local/tools/modloader/<version>/`, then:

      python tools/dev.py workcopy modloader local/tools/modloader/<version>

Optional later: CLEO 5 (https://github.com/cleolibrary/CLEO5/releases). No limit
adjuster is used: the runtime plugin raises the pools a map needs (`docs/STATUS.md`,
"Decisions made").

## 5. Spikes (Windows)

A spike is a hand-made ModLoader folder under `local/spikes/<name>/`.

    python tools/dev.py workcopy spike <name>     # install it and launch the game
    python tools/dev.py workcopy spike <name> --no-launch
    python tools/dev.py workcopy clean            # remove installed spikes
    python tools/dev.py workcopy launch           # just launch

Installing a spike replaces any previously installed spike unless `--keep-others` is
given. Spikes are installed as `modloader/saearth-spike-<name>/` in the work copy.
Write the result up in `docs/spikes/`.

## 6. Runtime plugin (Windows)

See `plugin/README.md`. Build and install it into the work copy with
`python tools/dev.py plugin --install`. Besides its log, it provides:

- crash logging: every fatal fault is written to `saearth-runtime.log` in the work
  copy with its address, registers and a rough call trail;
- an unattended test mode, switched on by a file named `saearth-autostart` next to
  the game executable: it accepts the game's device dialog, starts a new game with
  no input, mutes the game, and, if `saearth-shots.txt` is present, moves a camera
  through the listed positions, saves a screenshot at each and can drop the player
  to test collision. A normal launch unmutes the game again. The shot list also takes
  command lines (teleport, hold and log, kill, arrest, spawn a vehicle, set a stat or
  the wanted level, report, wait), listed in `plugin/README.md`;
  `run_unattended.py` copies the log next to the pictures in `local/shots/<label>/`;
- in test mode only, what lets a run start on a remote desktop, small or disconnected
  (spike 117): the logo and intro movies are skipped (they never end while the remote
  desktop client is in the background); a video mode remembered in `gta_sa.set` that the
  display no longer has is dropped and the game chooses as on a first start; when the
  desktop offers no 800x600x32 mode (a phone connected to the session gives 1080x528)
  the game takes the desktop's own mode, full screen, so the display mode does not
  change; in a disconnected session DXVK is told to make one adapter per GPU
  (`DXVK_CONFIG`, `d3d9.enumerateByDisplays = False`: the session's only display is not
  on the GPU, and DXVK otherwise offers no adapter); and when the system has no audio
  device (a disconnected session) the game gets a silent stand-in DirectSound device
  instead of quitting at "cannot find Audio card installed" (`plugin/src/nullsound.cpp`;
  a real device is always used when there is one). Test pictures are half size, full
  size when the screen is under 1280 wide. A start that stops before the game logs a
  `stall:` line every 20 s (game state, frames, the window's title and a message box's
  text, foreground). Below 640x480 the plugin writes nothing (untested), and on an
  odd-ratio desktop such as 1080x528 a test must not open the Display Setup page (the
  menu's mode list leaves that mode out). With no audio device nothing is heard, so
  sound itself cannot be tested. With no `saearth-autostart` file none of this
  happens;
- play-testing aids for a person at the machine: with `saearth-places.txt` next to
  the exe (written by `realterrain.py`, put there by `workcopy spike`), **F7** and
  **F6** teleport to the next and previous place with the area loaded first, and
  **F8** writes a report line to `saearth-reports.txt` plus a picture in
  `saearth-reports/`. Keys can be changed in `saearth-keys.ini` or a `keys` line in
  the places file (see `plugin/README.md`). After playing, collect the reports with

      python tools/dev.py workcopy reports            copy to local/reports/<n>/ and print
      python tools/dev.py workcopy reports --clear    the same, then empty them in the work copy

## 7. Building and running the test map (Windows)

Map assembly lives in the engine (`saearth.build`, `docs/research/app-first-run.md`,
"build in the app"). There are two ways to run it:

- **As a user does**, in the app (Library, "Build and play": Build, Install in the
  game, Play) or with the CLI on a library map:

      python tools/dev.py engine check lock-haven-pa       what is missing, in words
      python tools/dev.py engine switches lock-haven-pa --ring-km 20 --no-trains
      python tools/dev.py engine build lock-haven-pa       into <library>/maps/<id>/build/out
      python tools/dev.py engine install lock-haven-pa     into the work copy, switched on
      python tools/dev.py engine installed                 installed maps, which one is on
      python tools/dev.py engine activate <id> / deactivate
      python tools/dev.py engine play                      start the game (not muted)
      python tools/dev.py engine log                       what happened in the last run

  A build reads map data only from the library's cache (`fetch_map_data` downloads
  everything, the ring's elevation and the railway stations included; `build_map`
  downloads one source itself, before the build starts: the country and region of a map
  that lacks them, unless its locale and driving side are both set by hand) and writes into
  `build/out.partial`, renamed to `build/out` when complete, plus `build/manifest.json`
  (inputs, options and the hash of every output file, no timestamps) and
  `build/build-log.jsonl`. Installed maps live in `<work copy>/saearth-maps/<id>/`;
  the active one is moved to `modloader/saearth-map-<id>/` and its
  `saearth-places.txt` and `saearth-map.ini` are copied beside the exe
  (`saearth.setup.profiles`).
- **As the spike harness**, `tools/spikes/realterrain.py`: a thin wrapper that parses
  the spike options into `saearth.build.BuildOptions`, runs the same pipeline into
  `local/spikes/realterrain/` and writes the shot list. `workcopy spike` switches an
  app-installed map off (it stays installed) before it copies a spike folder in, and
  switching a map on removes the spike folders, so the game never loads two maps.
  `tools/spikes/outhash.py save|compare` hashes a built folder against a saved
  manifest (the byte-for-byte check of the move; since spike 27 it proves two builds of
  the same inputs identical).
- **Measuring a build** (spike 27): `python tools/dev.py py tools/spikes/meshstats.py
  <map folder> [--json out.json] [--at x,y ...]` reads the built models and reports
  model counts and sizes, stand-in sizes, model ids and their ranges, and the working
  set at a point (default the map origin and a wooded spot) at the stock draw-distance
  factor 1.0 and the dev machine's 1.8, by kind of geometry, model kind and material
  count. The `perf` shot group (`--shots perf`, `tools/spikes/perfshots.py`) holds the
  before/after cameras of spike 27: the four standard sweeps, four street views in the
  most built-up tiles, the woods from town, motorway and air, the longest lit bridge and
  the two largest buildings from 300, 600 and 1500 m, a forest road, aerial sweeps on
  foot and in a helicopter, a trunk line test and a kerb profile. The sweep log lines
  carry the renderer's list counts (`render visible .. lods ..`).
- **Draw calls and where the frame goes** (spike 28): in test mode the plugin counts the
  Direct3D 9 draw calls, triangles and texture changes of every frame and logs them with
  each sweep and camera shot. A shot list line `profile 1` samples the main thread during
  the following sweeps; resolve the logged addresses offline with
  `python local/spikes/p28/symbols.py <runtime log> <sweep>` and `callees.py` (they read
  gta-reversed's address list in `local/reference/gta-reversed` and the call targets from
  the work copy's exe, read only). `weather <id>` forces the weather so pictures of
  different runs share their light. `meshstats.py` reports the working set's materials and
  distinct textures by kind. The dev machine's game copy runs through DXVK (the owner's
  install has it): frame rates and draw counts are DXVK's.

The test map needs the slim base archive in the work copy, built once from your own
game files (the app's Setup does the same):

    python tools/dev.py py tools/spikes/baseimg.py

Then build, install, run unattended and collect pictures in one step:

    bash tools/spikes/shoot.sh realterrain my-run --lod-col \
        --lod-tiles "$(cat local/spikes/lod-tiles.txt)" \
        --ring-km 20 --far-clip 22000 --roads --water --buildings

More layers: `--props --surfaces --tree-lods` (trees, street furniture, ground
surfaces, distant crowns), `--zones` (zone boxes, place names in a ModLoader `.fxt`,
population types in the script), `--parked` (parked-vehicle generators in
`parked.ipl`; implies `--airfield`, runways, taxiways and aprons as flat paved ground).
`--shots core,zones,parked,...` picks the shot groups (default `core`; `all` for every
group: core, far, roads, drape, water, buildings, props, signals, ground, zones,
airfield, parked, restart, looks, rail, raildrive, facades); the harness timeout follows from
the list. The build
log is kept in `local/spikes/realterrain.build.txt`.

The railway (`--rail`, on by default with `--roads`, `--no-rail` to leave it out;
`docs/spikes/17-railway.md`): the four track
files in the map's `data/paths`, the beds graded into the ground and drawn with stock
rail textures from your install, level crossings with the stock barriers and approach
path nodes, the railway on the radar, and `saearth-map.ini` (train settings for the
plugin; `workcopy spike` puts it next to the exe). `--rail-freight-only
--rail-boxcars --rail-max-speed 12` write freight-only trains with box cars and a
12 m/s cap into that file; without them the trains are the stock mix at stock speed.
Shot groups `rail` (the line, the yard, a train downtown, three crossings, the radar,
a sweep along the line) and `raildrive` (a made freight ridden through the tightest
turn at 60 m/s and out through a run-out turn).

Textures, the radar, round tree crowns and the detailed stand-ins are on by default
(`--no-textures`, `--no-radar`, `--no-round-crowns`, `--lod-stride 10 --skirts 0
--lod-sink 0` give the earlier map): ground and road textures are read from your
install's `gta3.img` at build time (names in `data/textures/stock-looks.txt`) and
written only into the map folder (see `docs/spikes/16-textures-and-radar.md`).
Buildings are textured by default too (`--facades`; `--no-facades` gives the
vertex-colour boxes; `docs/spikes/18-facades.md`): untyped footprints take a class from
the land use around them, and walls, doors, shopfronts and roofs are made from stock
textures of your install, chosen by the regional preset `data/presets/
ne-us-small-town.txt` (`--building-preset <name>` for another file in that folder);
porches, chimneys, parapets, steeples and loading docks are generated. `--standins`
(default) puts a stock model in place of an extrusion where the preset lists one that
fits (barns, small churches, fuel canopies); `--no-standins` leaves them out. The
`facades` shot group takes building views (downtown, a row of attached buildings, the
residential street with the most new footprints, industry, the campus, a church, each
stand-in) and a camera sweep through downtown; `looks` includes them.
Service picks (`docs/spikes/20-shop-doors.md`; need a scanned library map,
`saearth services scan`): the hospital and police picks are the restart points
(default; `--no-service-restarts` gives the player start). `--shops <services|all>`
puts a door marker into the stock interior at each pick of those services and adds the
interior watcher to the script, which starts your own stock shop scripts (tables read
from your `main.scm` at build time; shops are left out when it is not the expected
stock script); `--garages` puts the stock Pay 'n' Spray building (models, collision and
the garage box read from your install) at each pay_n_spray pick where the lot takes
it, else a doorless garage box in front of it (listed in the findings);
`--no-shop-blips` leaves out the radar icons. Script settings come from the recipe's
`settings`: `start_money` (default 500, `--start-money` overrides) and `weapon_tiers`
(`all`, the default, sets the stock globals of `data/services/stock-doors.txt` so
Ammu-Nation offers every tier; `stock`, or `--no-shop-globals`, keeps the first tier).
Shot groups `respawn`, `shops`, `shoptour`, `tiers`, `spray`.
Pickups, collectibles, stunt jumps and hidden vehicles
(`docs/spikes/25-pickups-in-game.md`; need a scanned library map, `saearth pickups
scan`): on by default (`--pickups all`). The library map's pickup layer (the default
layout with your choices from the world map) is written into the game: weapons, armour,
bribes, parachutes, snapshots, horseshoes, oysters and the stunt jumps by the map's
main.scm at a new game, spray tags and the stunt jump ramps in `pickups.ipl`, hidden
vehicles as car generators within what the parked vehicles leave of the game's 500.
`--pickups none` leaves them out; `--pickups oyster,horseshoe` writes only those kinds;
`--pickups all,-spray_tag` all but one. Picks the build cannot place (no built roof,
water or wall there, a stunt jump without room or a clear flight) are listed in the
findings, never dropped silently. Shot groups `pickups` (teleport to each kind's place)
and `collect` (collect one of each kind as a player does; ends with a 6-minute wait for
a pickup to come back).
The streetscape (`docs/spikes/23-streetscape-ground.md`; on by default with `--roads
--buildings`, `--no-streetscape` to leave it out): mapped footways, paths and cycleways
drawn as paved walks, mapped steps as stairs with handrails, kerbed sidewalks along
streets by the `street` lines of the regional preset (which kinds of street get them,
widths, kerb height, looks), mapped building entrances as the doors, a walk (and steps
where the ground falls) from every door to the street, and paved ground round
downtown buildings. Flood banks (`--no-banks` to leave them out): levees mapped as
`man_made=dyke` are raised into the ground (height from the map, else the preset's
`street bank` line; fetched once into `local/library/cache/osm/overpass-banks`). The
plugin's `walk` shot command makes the player walk to a point (stairs, kerbs, banks).
Forest stands (`docs/spikes/24-forest-stands.md`; on by default with `--props` and
textures, `--no-stands` gives the earlier map): mapped woods are filled with trees built
into the terrain tiles from stock bark and leaf textures of your install, with a box
round each trunk in the tile's collision; the `forest` lines of the regional preset set
the kinds, mix, spacing, edge, clearances and collision. `--stand-spacing <m>` and
`--stand-cards <n>` override the preset's spacing and cards per tree for a test. With
stands the props stage plants stock trees only within 30 m of a road or walk inside a
wood, and the long-range crowns (`--tree-lods`) are made from the stand trees.
Businesses and name signs (`docs/spikes/26-businesses-and-signs.md`; on by default
with textured buildings): service picks get the front of their service by
`data/services/stock-fronts.txt` and the regional preset's `business` lines (shopfront,
the stock chain's colours, a flat roof for food and store kinds, an awning and the stock
service's own sign texture from your install; a stock exterior from your install where
the lot takes one, `exterior` lines), a pick on an empty lot gets a generated building,
and fuel picks get the stock canopy and pumps where they fit; `--no-business` leaves it
all out. Named places of the map data get name signs (`sign` lines of the preset): boards
drawn at build time with the bundled fonts in `data/fonts` (Noto, OFL), packed into one
atlas per terrain tile, a TXD `saes<tile>` whose parent is `saeground`; `--no-signs`
leaves them out. Chinese, Japanese and Korean need a font of your own in a folder named
by `SAEARTH_FONTS_EXTRA_DIR` (none is bundled). `--sign-test-names` (spike test) gives
eight signed places near downtown made-up names in other scripts. Doors more than 1.5 m
over the ground get a long stair down (`street doors long_rise=` in the preset;
`--no-long-stairs` gives the earlier rule); since spike 30 a straight run climbs at
most `flight_rise=` (3 m) before the stair switches back on a landing, a door more
than `move_rise=` (8 m) over the street moves down its wall to the ground, every door
walk ends at the first sidewalk or kerb, and stairs and door walks keep trees, street
furniture and parked cars off. Drive-in services (`forecourt` lines in
`data/services/stock-fronts.txt`) get a paved pad and a driveway to the street with a
kerb cut; a fuel pick whose canopy does not fit gets its pumps alone on the pad
(`docs/spikes/30-stairs-roofs-forecourts.md`). The plugin's streaming budget is
`[streaming] memory_mb` in `saearth-map.ini`, from the recipe setting
`streaming_memory_mb` (default 384) or `--streaming-mb`. Shot groups `biz` (a camera on
every business pick, the fuel site of reports 77/78, a downtown block, the largest named
store, three high doors), `biztest` (the player walks up long stairs) and `bizcost` (the
four standard sweeps).
The `looks` group takes views for judging the look (town, main road, motorway, car
park, runway, woods, field, river bank, the HUD radar, the pause map) and three fast
camera sweeps; after a run,

    python tools/dev.py py tools/spikes/skyholes.py local/work-copy/saearth-shots

counts sky showing through the ground in the sweep pictures. The build the owner
plays:

    bash tools/spikes/shoot.sh realterrain best --lod-col         --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000         --roads --water --buildings --props --surfaces --tree-lods --zones --parked         --airfield --rail-freight-only --rail-boxcars --rail-max-speed 12 --shots looks

`local/spikes/lod-tiles.txt` lists every tile index except 552 (a known problem: see
`docs/spikes/03-real-terrain.md`). Create it with:

    python -c "print(','.join(str(i) for i in range(576) if i != 552))" > local/spikes/lod-tiles.txt

Pictures land in `local/shots/my-run/`. To play it yourself afterwards:

    python tools/dev.py workcopy launch

and start a New Game. Saved games do not carry over between builds. Places for the
teleport keys: spawn, downtown, university, west_of_university, longest_bridge,
highway, the four corners (300 m in), wooded_hilltop, and with `--parked` apron,
runway_end, car_park, fire_station, slipway, helipad, police and ambulance; with the
railway rail_crossing_1 .. rail_crossing_9 (each level crossing on the train route,
standing on the road facing the tracks), rail_yard and rail_downtown. With pickups, one
place per kind, named `pickup_<kind>`: pickup_oyster (on the water above it: dive),
pickup_horseshoe, pickup_snapshot (on the ground facing it: snapshots show only through
the camera, so carry one), pickup_spray_tag (in front of the wall: carry a spray can),
pickup_stunt_jump (the start of the run-up, facing the ramp: be in a car when you press
F7, the car comes along), pickup_police_bribe, pickup_body_armour, pickup_parachute,
pickup_weapon_melee, pickup_weapon_gift, pickup_weapon_pistol, pickup_weapon_shotgun,
pickup_weapon_smg, pickup_weapon_thrown, pickup_weapon_rifle, pickup_weapon_assault,
pickup_weapon_heavy, pickup_vehicle_land, pickup_vehicle_air, pickup_vehicle_boat (next
to the hidden vehicle).

The first build downloads elevation and map data into `local/library/cache`. The map
data comes from the public Overpass service, which is often busy; later builds read
the cache. A full build of the Lock Haven test map takes about 3 to 4
minutes on the 24-core dev machine at generator 39 (it was 15 to 20 minutes before the
speed work of `docs/PLAN.md`, "The speed work is 0.9.0").

## 8. Stock model catalogue

    python tools/dev.py py -c "from saearth.api import REGISTRY, EngineContext; from saearth.config import Config; print(REGISTRY.call(EngineContext(Config.from_env()), 'build_catalog'))"

indexes the models in your install into `local/library/catalog` (about a minute).

## Tools in `local/tools/` on the first dev machine

| Tool | Version | Source | Licence |
|---|---|---|---|
| plugin-sdk | commit 15f15b6 (2026-09-08) | https://github.com/DK22Pac/plugin-sdk | zlib |
| ModLoader | v0.3.10 | https://github.com/thelink2012/modloader | MIT |

`local/reference/` holds read-only checkouts used for research (BeamNG.Earth and the
owner's Brick Island Stories). Neither is a dependency.
