# SAndbox Earth

Turn a real-world area, up to 6 x 6 km, into a playable sandbox map for the original
San Andreas on PC (v1.0 US), built on your own computer from your own copy of the game.

Status: early alpha, run from source. There is no installer yet. See `CHANGELOG.md` for
what each version brings and `docs/STATUS.md` for what works and what does not.

This project contains code only. It ships no game files and never modifies your game
install: maps are built into a separate copy of the game (the "work copy").

## What it does today

- A desktop app takes a map from a place search through the data download, the build,
  the install into the work copy and the start of the game. Several maps can be kept
  installed, one switched on at a time.
- A built map has real terrain, roads with traffic and pedestrians, water, buildings
  with shop fronts and name signs, forests, farmland, road signs, working shops,
  safe houses with saving, collectibles, weather from the place's climate, and a map
  edge you cannot fall off.
- Optional and off by default: the stock firefighter, vigilante, paramedic and taxi
  jobs, copied from your own game script at build time, and missions written as data.
- Every hand edit is kept in a log and survives a rebuild. The same engine functions
  are available on the command line and to an AI assistant through an MCP server.

Seven places have been built and run in the game: three Pennsylvania towns and a small
city, a Swedish mining town, a German river town and a New Mexico desert town. Places
with relief, water, a dense core and landmarks make the best maps. Flat farm country,
narrow old-town streets and big cities are weaker today; `docs/STATUS.md` says where.

## Requirements

| For | You need |
|---|---|
| Engine, CLI, MCP server | Python 3.12 |
| Desktop app | Node.js 22+, pnpm, Rust (stable), and the Tauri 2 system prerequisites |
| Runtime plugin, running the game | Windows, Visual Studio 2022 or newer with the C++ x86 tools |
| Playing | Your own San Andreas for PC, version 1.0 US |

## Setup, test, run

Every command is the same on Windows and Linux.

    python tools/dev.py setup --app    # engine + app dependencies
    python tools/dev.py plugin         # build the runtime plugin (Windows)
    python tools/dev.py app dev        # the desktop app

In the app, open Setup first: it finds your game, makes the work copy and offers the
add-ons a map needs (each is downloaded from its own author's release, only when you
agree). Then make a map in the Library.

| Part | Test | Run |
|---|---|---|
| Engine | `python tools/dev.py check` | `python tools/dev.py engine --version` |
| MCP server | covered by `check` (contract test) | `python tools/dev.py engine mcp` |
| App UI | `python tools/dev.py app check` | `python tools/dev.py app web` |
| Desktop app | | `python tools/dev.py app dev` |
| Plugin (Windows) | | `python tools/dev.py plugin` |

After `setup`, the `saearth` command is also available directly inside `.venv`.


## Use an AI assistant (MCP)

The engine has a built-in MCP server (Model Context Protocol), so any AI assistant that
supports MCP can read and change your maps with the same functions the app uses. There is
nothing to switch on: the assistant starts the server itself. The app's **Assistant (MCP)**
screen gives the exact text to paste into Claude Code or into another assistant's MCP
settings, a read-only variant, and the list of tools. From a source checkout the server is
`python tools/dev.py engine mcp` (add `--read-only` to offer only tools that change
nothing). An assistant cannot start the game, delete a map or download add-ons.

## Configuration

| Variable | Meaning |
|---|---|
| `SAEARTH_LIBRARY` | Library folder holding your maps. Defaults to a per-user data folder. |
| `SAEARTH_SA_INSTALL` | Your untouched game folder. Only ever read. |
| `SAEARTH_WORK_COPY` | The separate game copy that builds are written into. |

For development, put local paths in `local/dev.env` (not committed); see
`docs/dev-setup.md`.

## Known limits

- Run from source only; a build takes 15 to 45 minutes and several gigabytes of disk.
- A map needs the runtime plugin; the app installs it into the work copy.
- Saves belong to the build that made them: rebuilding a map starts a new set.
- Share recipes and edits, never built maps: a built map contains files made from
  your game.

## Data and credits

Maps are built from open data downloaded on your computer at build time. The sources,
their licences and the credit lines are listed in the app (Setup, "Map data and
credits") and in `NOTICE.md`.

## Licence

MIT. See `LICENSE`. Not affiliated with or endorsed by the makers of the game.
