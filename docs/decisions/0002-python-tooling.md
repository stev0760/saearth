# 0002: Python tooling and pinned versions

Date: 2026-11-23. Status: accepted.

## Decision

- Python 3.12 only (`requires-python = ">=3.12,<3.13"`), in one `.venv` at the repo root.
- Plain `venv` + `pip`; build backend `hatchling`. No uv, poetry or other manager is
  required to work on the project.
- `tools/dev.py` is the task runner. It uses only the standard library, so any Python
  can start it, and the commands are identical on Windows and Linux.
- Lint and format: `ruff`. Types: `mypy --strict`. Tests: `pytest` + `pytest-asyncio`.
- Ruff rules `DTZ` (no naive wall-clock) and `S311` (no unseeded `random`) are on for
  the engine to back rule 8 (deterministic builds).
- The CLI uses `argparse`: no extra dependency in the PyInstaller bundle.

Versions checked on PyPI on 2026-11-23 and pinned as ranges in `engine/pyproject.toml`:

| Package | Version | Licence |
|---|---|---|
| mcp (official MCP Python SDK, v2 line) | 2.3.0 | MIT |
| pydantic | 2.14.4 | MIT |
| pyproj | 3.8.0 | MIT |
| websockets | 17.4 | BSD-3-Clause |
| ruff / mypy / pytest / pytest-asyncio (dev) | 0.17.6 / 2.4.1 / 9.2.0 / 1.5.0 | MIT / MIT / MIT / Apache-2.0 |

Added since (2026-11-24): numpy 2.5.5 (BSD-3), rasterio 1.5.2 (BSD-3, bundles LGPL
native libraries: see docs/research/data-sources-for-production.md and the DEM
agent's notes in the commit that added it) and rwfury 0.6.1 (MIT, beta).

Not added yet, to be pinned when first used: geopandas, shapely, pydelatin. The road,
water and building stages were written on NumPy alone and did not need Shapely.

## Notes

- MCP SDK v2 renamed `FastMCP` to `mcp.server.mcpserver.MCPServer` and ships a
  high-level `mcp.Client`. The handoff's reference link points at the v1 docs.
- A lock file is still to do before the first release, so that release builds are
  reproducible down to transitive dependencies.
