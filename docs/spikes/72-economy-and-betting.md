# Spike 72: money without cheats (rewards, income, repeatable jobs, the betting shop)

Running note (where the work is; read first when resuming):

- 2026-11-29, first pass written and tested offline (not yet in game, no
  `local/game-ok` so far): reward rule (`generate/economy.py`, one marked change in
  `generate/story.py` and `api/storygen.py`); income, job board and betting watcher
  in our script (`scm/economy.py`, wired through `scm/minimal.py`, the build glue
  `build/glue/economy.py` and the pipeline); work variants (`generate/work.py`,
  `api/economy.py`: `generate_work`, `get_economy`); the betting block lifted
  (`scm/lift.py` job `betting`), its door, shop line and service rules. Next: commit,
  the app switches, a test build on `local/spikes/m72/library`, the unattended proof
  scripts, then the game when allowed.

Words: **seen** = in the game through `tools/spikes/run_unattended.py` (muted);
**read** = the user's own script files or gta-reversed as documentation; **inferred**
= reasoning, not checked.
