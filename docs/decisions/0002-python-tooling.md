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
| pyarrow (added 2026-11-24) | 26.0.1 | Apache-2.0 |
| ruff / mypy / pytest / pytest-asyncio (dev) | 0.17.6 / 2.4.1 / 9.2.0 / 1.5.0 | MIT / MIT / MIT / Apache-2.0 |

Added since (2026-11-24): numpy 2.5.5 (BSD-3), rasterio 1.5.2 (BSD-3; its wheels
bundle native libraries under LGPL, such as GEOS, which matters for how the engine is
packaged later) and rwfury 0.6.1 (MIT, beta).

Added 2026-11-24 (Overture buildings, spike 15): pyarrow 26.0.1 (Apache-2.0; cp312
wheels for Windows and Linux, 29 MB and 55 MB). Its wheels bundle Arrow C++ with lz4,
Brotli, rapidjson, snappy, gflags, glog, re2, c-ares, zstd, thrift, protobuf, utf8proc,
xxhash and the AWS SDK linked in, and zlib and OpenSSL as shared libraries, under BSD,
MIT, zlib and Apache-2.0 terms (LLVM parts under Apache-2.0 with the LLVM exception);
the Windows wheel also ships the MSVC runtime. No GPL or LGPL component is listed in the
wheel's LICENSE.txt. DuckDB (MIT) and the overturemaps CLI (MIT) were measured and not
added (spike 15).

Not added yet, to be pinned when first used: geopandas, shapely, pydelatin. The road,
water and building stages were written on NumPy alone and did not need Shapely.

## Notes

- MCP SDK v2 renamed `FastMCP` to `mcp.server.mcpserver.MCPServer` and ships a
  high-level `mcp.Client`. The handoff's reference link points at the v1 docs.
- A lock file is still to do before the first release, so that release builds are
  reproducible down to transitive dependencies.

Added 2026-11-26 (name signs, `docs/spikes/26-businesses-and-signs.md`):

- uharfbuzz 0.57.0 (Apache-2.0, the only licence file in its wheel's `dist-info`; the
  HarfBuzz library it links in is under HarfBuzz's own MIT-style "Old MIT" licence per
  the HarfBuzz project, which the wheel does not ship, so a release bundle must add
  it): text shaping for signs (`saearth.text`). abi3 wheels for Windows
  and Linux. Glyph outlines come from HarfBuzz too and are filled by our own NumPy code,
  so no FreeType, Pillow or platform text API is involved and the same fonts give the
  same pixels on every machine.
- Bundled fonts in `data/fonts/`: Noto Sans, Noto Sans Arabic, Hebrew, Devanagari and
  Thai, bold, from notofonts (SIL Open Font License 1.1, `data/fonts/OFL.txt`, sources and
  copyright lines in `data/fonts/README.md`; about 1.2 MB). The OFL allows bundling and redistribution with MIT software; the fonts
  may not be sold on their own and keep their licence and names. Chinese, Japanese
  and Korean are not bundled (8 to 16 MB a font); a font in `SAEARTH_FONTS_EXTRA_DIR`
  is used for them (an owner question, spike 26).
