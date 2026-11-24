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

See `plugin/README.md`.

## Tools in `local/tools/` on the first dev machine

| Tool | Version | Source | Licence |
|---|---|---|---|
| plugin-sdk | commit 15f15b6 (2026-09-08) | https://github.com/DK22Pac/plugin-sdk | zlib |
| ModLoader | v0.3.10 | https://github.com/thelink2012/modloader | MIT |
