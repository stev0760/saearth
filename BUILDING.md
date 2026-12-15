# Building SAndbox Earth from source

This page takes you from an empty folder to the same thing a release is: a folder with
`SAndbox Earth.exe` that you double-click. It is written for people and for AI agents;
nothing here has to be worked out from the code.

Players do not need this page. They download the zip from the Releases page.

## 1. Install these first (Windows 10 or 11, 64-bit)

| Tool | Version | What it builds | Check it with |
|---|---|---|---|
| Git | any recent | gets the code | `git --version` |
| Python | **3.12** (not 3.13 or newer: the engine pins 3.12) | the engine | `py -3.12 --version` |
| Node.js | 22 or newer (tested with 24) | the app's screens | `node --version` |
| pnpm | 10 (`corepack enable`, or `npm install -g pnpm`) | the app's screens | `pnpm --version` |
| Rust | stable, installed with rustup (1.100 is what CI and releases use) | the app shell, and the engine's native texture encoder | `cargo --version` |
| Visual Studio 2022 or 2026, Community or Build Tools, with the workload "Desktop development with C++" | includes the x86 compiler | the runtime plugin (the game is a 32-bit program) | the plugin build finds it by itself |

To run the app you also need the Microsoft Edge WebView2 Runtime, which Windows 11 and
most Windows 10 computers already have.

You do not need the game to build. You need your own copy of the game (PC, version
1.0 US) to make and play a map, and for the tests that read game files, which are
skipped without it.

## 2. Get the code and the one outside library

    git clone <this repository> saearth
    cd saearth
    git clone https://github.com/DK22Pac/plugin-sdk.git local/tools/plugin-sdk
    git -C local/tools/plugin-sdk checkout 15f15b60bbf74c106e1b496ff92c98764abf4605

plugin-sdk (zlib license) is the library the runtime plugin is built against. The commit
above is the one releases are built with. `local/` is ignored by git: nothing in it is
ever committed.

## 3. Build the application

    python tools/dev.py setup --app
    python tools/dev.py package

`python` here can be any Python 3.10 or newer; the task runner makes its own
environment with Python 3.12 in `.venv` and runs everything inside it.

| Command | What it does | First run takes |
|---|---|---|
| `setup --app` | creates `.venv`, installs the engine and its libraries, installs the app's packages with pnpm | about 3 minutes |
| `package` | freezes the engine into `saearth.exe`, builds the app, builds plugin-sdk and the plugin, puts the folder together, tests it, zips it | 10 to 20 minutes; later runs are faster |

The result:

    dist/SAndbox-Earth-<version>-windows-x64/        double-click "SAndbox Earth.exe" in here
    dist/SAndbox-Earth-<version>-windows-x64.zip     the same folder, to hand to someone

`package` ends with a smoke test of the packaged engine and prints the size of the
folder and the zip. If it ends without an error, the application is built.

To rebuild only part of it: `python tools/dev.py package --skip-engine`, `--skip-app`
or `--skip-plugin` reuse the part built before. `docs/release.md` says what is in the
folder, why it is laid out the way it is, and how a release is made on GitHub.

## 4. Check your work

    python tools/dev.py check        lint, type check and tests of the engine (about 4 minutes)
    python tools/dev.py app check    type check of the app's screens

Both must pass before a commit. The same checks run on GitHub for every push to main
and every pull request.

## 5. Work on it without packaging

    python tools/dev.py app dev      the desktop app, with the engine run from source
    python tools/dev.py app web      the app's screens in a browser
    python tools/dev.py engine --help    the command line (the same engine)
    python tools/dev.py plugin       the runtime plugin alone
    python tools/dev.py native       the engine's compiled module alone (engine/native)

`setup` also builds `engine/native`, a Rust module with a fast DXT texture encoder and
some of the builder's dense loops, when `cargo` is installed, and says so when it is
not. Without it the engine uses its Python code, which writes the same bytes, only much
slower; `check` runs either way and prints which encoder the tests used. A map build
also runs its terrain tiles, buildings and streetscape on worker processes (as many
as the computer has cores, up to a cap per stage; `SAEARTH_BUILD_WORKERS` sets the
number, 1 for none), with the same output whatever the number. `SAEARTH_NATIVE=0` forces the Python encoder.
`python tools/dev.py engine --version` shows which one an install uses. `package` is
stricter: it always builds `engine/native`, freezes it into the engine and fails if the
packaged engine does not report `texture encoder: native`, so a release never ships the
slow fallback. A source checkout that finds the module out of date (its output differs
from the Python encoder's on a built-in test texture) logs one warning and uses the
Python encoder.

For development the game folder and the library are set in `local/dev.env`; see
`docs/dev-setup.md`. A packaged application needs none of that: its Setup screen asks.

## If something goes wrong

| What you see | Cause and fix |
|---|---|
| `setup` cannot find Python 3.12 | Install Python 3.12 from python.org with the "py launcher" ticked. `py -3.12 --version` must work. |
| `pnpm` is not found | Run `corepack enable` in a new terminal, or `npm install -g pnpm`. |
| `package: Rust (cargo) was not found` | Install Rust from https://rustup.rs and open a new terminal. The script also looks in `%USERPROFILE%\.cargo\bin`. |
| `plugin build: Visual Studio was not found` or `No Visual Studio install with the C++ x86 tools` | Install the "Desktop development with C++" workload in the Visual Studio Installer. |
| `plugin build: plugin-sdk was not found at ...` | Do step 2, or set `PLUGIN_SDK_DIR` to your checkout. |
| The packaged engine stops with `No module named ...` | A library loads a part of itself that the freezer did not see. Add the library to `COLLECT_ALL` (or the module to `HIDDEN_IMPORTS`) at the top of `tools/package.py` and run `package` again. |
| The packaged engine cannot find a rule file under `data` | The engine must be in `engine/` with `data/` beside that folder; do not move files inside the application folder. `docs/release.md` explains the layout. |
| The app says the engine was not found | The exe was started from inside the zip, or moved out of its folder. Unzip the whole folder and start it from there. |
| Windows says "Windows protected your PC" | The exe is not signed. Click "More info", then "Run anyway". |
| An antivirus program flags `saearth.exe` | A known false alarm for programs frozen with PyInstaller that are not signed. Build it yourself from this page if you want to be sure what is in it. |

## Linux

The engine, the command line and the MCP server run on Linux with the same commands
(CI checks the engine and the app's type check there); the desktop app on Linux has
not been tried. `engine/native` builds on Linux and its tests pass on the CI runner
(first seen on 2026-12-15); a map built with it on Linux, or with worker processes
there, has not been tried. The runtime plugin, the packaged application and the game itself are
Windows only.

## Rules that hold while you build

- No game file is ever committed or packed: no models, textures, scripts, executables
  or archives of the game.
- The game folder is only read. Everything is written to a separate copy of the game.
- `local/` is for anything that belongs to one computer: the game copy, downloaded
  tools, the map library used in development.

`CLAUDE.md` has the project's rules in full and the layout of the code.
