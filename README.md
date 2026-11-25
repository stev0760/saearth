# SAndbox Earth

Turn a real-world area into a playable sandbox map for the original San Andreas on PC,
built from your own copy of the game.

Status: viability study. A test town (Lock Haven, PA) runs in the stock game with real
terrain, roads, traffic, pedestrians, a river and buildings, assembled by development
scripts. There is no release and no end-user workflow yet. See `docs/STATUS.md` for
what works and what does not, and `docs/HANDOFF.md` for the original plan.

This project contains code only. It ships no game files and never modifies your game
install: maps are built into a separate work copy.

## Requirements

| For | You need |
|---|---|
| Engine, CLI, MCP server | Python 3.12 |
| Desktop app | Node.js 22+, pnpm, Rust (stable), and the Tauri 2 system prerequisites |
| Runtime plugin, running the game | Windows, Visual Studio 2022 or newer with the C++ x86 tools |

## Setup, test, run

Every command is the same on Windows and Linux.

    python tools/dev.py setup          # engine only
    python tools/dev.py setup --app    # engine + app dependencies

| Part | Test | Run |
|---|---|---|
| Engine | `python tools/dev.py check` | `python tools/dev.py engine --version` |
| MCP server | covered by `check` (contract test) | `python tools/dev.py engine mcp` |
| App UI | `python tools/dev.py app check` | `python tools/dev.py app web` |
| Desktop app | | `python tools/dev.py app dev` |
| Plugin (Windows) | | `python tools/dev.py plugin` |

After `setup`, the `saearth` command is also available directly inside `.venv`.

## Configuration

| Variable | Meaning |
|---|---|
| `SAEARTH_LIBRARY` | Library folder holding your maps. Defaults to a per-user data folder. |
| `SAEARTH_SA_INSTALL` | Your untouched game folder. Only ever read. |
| `SAEARTH_WORK_COPY` | The separate game copy that builds are written into. |

For development, put local paths in `local/dev.env` (not committed); see
`docs/dev-setup.md`.

## Licence

MIT. See `LICENSE`.
