# SAndbox Earth

Turn a real-world area, up to 6 x 6 km, into a playable sandbox map for the original
San Andreas on PC (v1.0 US), built on your own computer from your own copy of the game.

Status: early alpha. `KNOWN_ISSUES.md` lists what is known to be wrong or missing and
how to report something new; `CHANGELOG.md` says what each version brings.

This project contains code only. It ships no game files and never modifies your game
install: maps are built into a separate copy of the game (the "work copy").

## Get it (Windows)

No installer and nothing to compile: a folder to unzip and an exe to double-click.

1. Download `SAndbox-Earth-<version>-windows-x64.zip` from the
   [Releases](../../releases) page.
2. Unzip the whole folder to a place you can write to, such as Documents. Do not start
   the app from inside the zip.
3. Double-click `SAndbox Earth.exe`. The app is not signed, so Windows may say "Windows
   protected your PC": click "More info", then "Run anyway".
4. Open Setup and work down the list (your game folder, the game copy, the add-ons),
   then make a map in the Library: pick a place, download, build, install, play.

You need Windows 10 or 11 (64-bit), your own copy of San Andreas for PC version 1.0 US,
about 6 GB of free disk space for the game copy plus 1 to 3 GB per map, an internet
connection, and the Microsoft Edge WebView2 Runtime (part of Windows 11 and of most
Windows 10 computers; the `README.txt` in the zip says where to get it).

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

## Build from source

For developers. Players do not need any of this. **`BUILDING.md` is the step-by-step
page**: what to install, the two commands that produce the application folder, and
what to do when a step fails. In short:

| For | You need |
|---|---|
| Engine, CLI, MCP server | Python 3.12 |
| Desktop app | Node.js 22+, pnpm, Rust (stable), and the Tauri 2 system prerequisites |
| Runtime plugin, running the game | Windows, Visual Studio 2022 or newer with the C++ x86 tools |
| Playing | Your own San Andreas for PC, version 1.0 US |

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
| The Windows application (zip) | smoke test inside | `python tools/dev.py package` (see `docs/release.md`) |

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
