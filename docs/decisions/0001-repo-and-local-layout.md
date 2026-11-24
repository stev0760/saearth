# 0001: Repo root and the untracked `local/` folder

Date: 2026-11-23. Status: accepted.

## Decision

- The repository root is the project folder itself (not a nested `sa-earth/`).
- Everything machine-specific lives in `local/`, which is ignored by git:
  - `local/tools/` downloaded mod tools (plugin-sdk, ModLoader, CLEO, Sanny Builder, ...)
  - `local/work-copy/` the game work copy that spikes and builds write into
  - `local/library/` the dev library (`SAEARTH_LIBRARY` default for dev tasks)
  - `local/spikes/` hand-made spike folders (they contain game-format files)
  - `local/dev.env` local paths such as `SAEARTH_SA_INSTALL`
- `.gitignore` also blocks game file types (`*.dff`, `*.txd`, `*.col`, `*.img`, `*.scm`,
  `*.asi`, `*.exe`, `*.dll`, `*.ifp`) anywhere in the tree as a second guard for rule 1.

## Why

One folder to open, one checkout to move to Linux later, and no way for a stray
`git add .` to pick up game assets or third-party tools.
