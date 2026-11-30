# 0003: Terrain meshing library

Date: 2026-11-23. Status: accepted, to be confirmed when terrain work starts.

## Context

The first plan said `pydelatin` has no Windows wheels and asked for a decision in the
first session: build it in CI, or use the `pymartini` fallback from the start.

## Finding

That is no longer true. `pydelatin` 0.4.0 on PyPI ships `win_amd64` wheels for CPython
3.9 to 3.15, including 3.12, alongside manylinux, musllinux and macOS wheels. It is MIT
licensed. (`pymartini` is at 0.6.0, MIT.)

## Decision

Use `pydelatin` as planned. No CI build of it and no fallback path is needed. Keep
`pymartini` in mind only if `pydelatin` turns out to misbehave on real DEM tiles.

The dependency is added to `engine/pyproject.toml` when the terrain stage is written,
not before, and its install is then covered by CI on both Windows and Linux.
