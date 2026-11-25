# Developer setup

Everything machine-specific lives in `local/`, which git ignores. Nothing in it is
ever committed (see `docs/decisions/0001-repo-and-local-layout.md`).

## 1. Engine (Windows and Linux)

    python tools/dev.py setup
    python tools/dev.py check

Needs Python 3.12 on the machine. `tools/dev.py` itself runs on any Python 3.10+.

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

Optional later: CLEO 5 (https://github.com/cleolibrary/CLEO5/releases) and a limit
adjuster. Which limit adjuster is an open question; see the handoff.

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
- play-testing aids for a person at the machine: with `saearth-places.txt` next to
  the exe (written by `realterrain.py`, put there by `workcopy spike`), **F7** and
  **F6** teleport to the next and previous place with the area loaded first, and
  **F8** writes a report line to `saearth-reports.txt` plus a picture in
  `saearth-reports/`. Keys can be changed in `saearth-keys.ini` or a `keys` line in
  the places file (see `plugin/README.md`). After playing, collect the reports with

      python tools/dev.py workcopy reports            copy to local/reports/<n>/ and print
      python tools/dev.py workcopy reports --clear    the same, then empty them in the work copy

## 7. Building and running the test map (Windows)

The test map is assembled by `tools/spikes/realterrain.py`. It needs the slim base
archive in the work copy, built once from your own game files:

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
airfield, parked, restart, looks); the harness timeout follows from the list. The build
log is kept in `local/spikes/realterrain.build.txt`.

Textures, the radar, round tree crowns and the detailed stand-ins are on by default
(`--no-textures`, `--no-radar`, `--no-round-crowns`, `--lod-stride 10 --skirts 0
--lod-sink 0` give the earlier map): ground and road textures are read from your
install's `gta3.img` at build time (names in `data/textures/stock-looks.txt`) and
written only into the map folder (see `docs/spikes/16-textures-and-radar.md`).
The `looks` group takes views for judging the look (town, main road, motorway, car
park, runway, woods, field, river bank, the HUD radar, the pause map) and three fast
camera sweeps; after a run,

    python tools/dev.py py tools/spikes/skyholes.py local/work-copy/saearth-shots

counts sky showing through the ground in the sweep pictures. The build the owner
plays:

    bash tools/spikes/shoot.sh realterrain best --lod-col         --lod-tiles "$(cat local/spikes/lod-tiles.txt)" --ring-km 20 --far-clip 22000         --roads --water --buildings --props --surfaces --tree-lods --zones --parked         --airfield --shots looks

`local/spikes/lod-tiles.txt` lists every tile index except 552 (a known problem: see
`docs/spikes/03-real-terrain.md`). Create it with:

    python -c "print(','.join(str(i) for i in range(576) if i != 552))" > local/spikes/lod-tiles.txt

Pictures land in `local/shots/my-run/`. To play it yourself afterwards:

    python tools/dev.py workcopy launch

and start a New Game. Saved games do not carry over between builds. Places for the
teleport keys: spawn, downtown, university, west_of_university, jay_street_bridge,
highway, the four corners (300 m in), wooded_hilltop, and with `--parked` apron,
runway_end, car_park, fire_station, slipway, helipad, police and ambulance.

The first build downloads elevation and map data into `local/library/cache`. The map
data comes from the public Overpass service, which is often busy; later builds read
the cache.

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
