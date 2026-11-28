"""Stage glue moved from ``tools/spikes/`` with its behaviour unchanged: the code that
connects the engine's generation stages into one map build (typing of buildings,
facades, forest stands, the railway, services and pickups, the findings). Some of it
still computes and writes in one go, and some modules still carry the shot helpers
the spike scripts use; splitting each into ``saearth.generate`` (compute) and
``saearth.writers`` (files) is follow-up work. Untyped, under a relaxed mypy setting
(pyproject.toml)."""
