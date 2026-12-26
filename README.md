# SAndbox Earth

SAndbox Earth builds a playable map for the original San Andreas (PC, version 1.0 US)
out of any real place. You pick an area of up to 6 x 6 km anywhere on Earth. The tool
downloads open map data for it and builds a complete game map on your own computer,
from your own copy of the game: the real hills, streets, rivers and buildings, drawn
with the game's own models and textures and filled with the game's own gameplay.

It is a generator, not a map. Nothing is modeled by hand and nothing is specific to one
place: the same rules turn a mountain town, a desert crossroads or a harbor city into a
map. The result is not a faithful copy of the place either. It is San Andreas, with its
2004 look and its way of playing, laid out on the real ground plan.

Status: early alpha. Only a small part of what the engine can do has been tried so
far, on a small number of places, so expect rough edges. `KNOWN_ISSUES.md` lists what is
known to be wrong or missing and how to report something new; `CHANGELOG.md` says what
each version brings.

## What a map has

Taken from the real place:

- the terrain, from elevation data;
- the road network with its street names on the signs, and the railways;
- rivers, lakes and coast;
- every building's footprint and height, with a look chosen by what kind of building
  it is and by the region's climate;
- woods, fields and other land use;
- where the businesses are and what kind they are, so a real restaurant becomes one of
  the game's restaurants and a real body shop a Pay 'n' Spray;
- weather that follows the place's climate.

Brought by the game:

- traffic, pedestrians and trains;
- shops you can walk into: Ammu-Nation, the food chains, clothes shops, barbers, gyms
  and a betting shop, plus Pay 'n' Spray garages and fuel stations;
- safe houses to buy, with saving and garages;
- gang territories and gang wars;
- a story made for the map: contacts with their own chains of missions, paid in money
  that buys the houses;
- the firefighter, vigilante, paramedic and taxi jobs, copied from your own game at
  build time;
- weapons, collectibles, hospitals and police stations to come back to, and a map edge
  you cannot fall off.

You choose in the build step which of these a map gets.

## How it works

1. **Setup, once.** Point the app at your game. It makes a separate copy of the game to
   work in and offers the add-ons a map needs, each downloaded from its own author only
   when you agree. Your game install is only ever read.
2. **Make a map.** Search for a place, set the area, download its data, build, install,
   play. A town builds in a few minutes on a fast PC with many processor cores, and
   takes longer on a smaller one; a big, dense city takes longer and is experimental.
   Several maps can be kept installed, with one switched on at a time.
3. **Change it.** Decide which businesses become which shops, add or remove safe houses,
   pick where you start, shape the story, the gang territories, the money and the
   weather, then build again. Every change is kept as an edit and survives rebuilds;
   changes to the story, gangs, money or weather rebuild in under a minute.

A map is described by a small recipe file and your edits. Share those, never a built
map: a built map contains files made from your game.

The same engine runs behind the app, a command line and an MCP server, so an AI
assistant can read and change a map too (see below).

## Get it (Windows)

Download `SAndbox-Earth-<version>-windows-x64.zip` from the [Releases](../../releases)
page, unzip it and run `SAndbox Earth.exe`. There is no installer. The app is not
signed, so Windows SmartScreen will ask before the first run.

You need Windows 10 or 11 (64-bit), your own copy of San Andreas for PC version 1.0 US,
about 6 GB of free disk space for the game copy plus 1 to 3.5 GB per map, an internet
connection, and the Microsoft Edge WebView2 Runtime, which Windows 11 and most
Windows 10 computers already have.

## What it is not

- It contains no game files. Everything a map needs from the game is read from your own
  copy at build time, and nothing is written into your game install.
- It does not work with other versions of the game or with the remastered edition.
- Compatible builds share saves. For an incompatible rebuild, start a new game.
  You can [preview a transfer of selected progress](docs/story-continuity.md)
  from the same map first. Older builds without an index support cash only.
- It is not affiliated with or endorsed by the makers of the game.

## Use an AI assistant (MCP)

The engine has a built-in MCP server (Model Context Protocol), so any AI assistant that
supports MCP can read and change your maps with the same functions the app uses, and
some the app has no screen for yet, such as changing buildings one by one or by area.
There is nothing to switch on: the assistant starts the server itself. The app's
**Assistant (MCP)** screen gives the exact text to paste into Claude Code or into
another assistant's MCP settings, a read-only variant, and the list of tools. An
assistant cannot start the game, delete a map or download add-ons.

## Build from source

For developers; players do not need any of this. **`BUILDING.md` is the step-by-step
page**: what to install, the two commands that produce the application folder, and what
to do when a step fails. In short:

| For | You need |
|---|---|
| Engine, CLI, MCP server | Python 3.12; Rust (stable) for the engine's compiled module, without which builds are much slower |
| Desktop app | Node.js 22+, pnpm, Rust (stable), and the Tauri 2 system prerequisites |
| Runtime plugin, running the game | Windows, Visual Studio 2022 or newer with the C++ x86 tools |

The commands are the same on Windows and Linux; the plugin and the package are
Windows only.

    python tools/dev.py setup --app    # engine + app dependencies
    python tools/dev.py check          # lint, type-check and tests (what CI runs)
    python tools/dev.py app dev        # the desktop app
    python tools/dev.py native         # the engine's compiled module (needs Rust)
    python tools/dev.py plugin         # build the runtime plugin (Windows)
    python tools/dev.py package        # the Windows application folder and zip
    python tools/dev.py engine mcp     # the MCP server (add --read-only)

After `setup`, the `saearth` command is also available directly inside `.venv`.

| Variable | Meaning |
|---|---|
| `SAEARTH_LIBRARY` | Library folder holding your maps. Defaults to a per-user data folder. |
| `SAEARTH_SA_INSTALL` | Your untouched game folder. Only ever read. |
| `SAEARTH_WORK_COPY` | The separate game copy that builds are written into. |

For development, put local paths in `local/dev.env` (not committed); see
`docs/dev-setup.md`. Where the project stands and why things are the way they are:
`docs/STATUS.md` and `docs/PLAN.md`.

## Data and credits

Maps are built from open data downloaded on your computer at build time. The sources,
their licenses and the credit lines are listed in the app (Setup, "Map data and
credits") and in `NOTICE.md`.

## License

MIT. See `LICENSE`.
