# Spikes

One write-up per phase 0 spike, with what was tried, what was seen in game, and what it means for the design. See `docs/HANDOFF.md` section 7 for the list.

## Harness check (2026-11-23)

Not a spike, just proof that the tooling for spikes works on the first dev machine:

- Work copy created from the install with `workcopy create`; ModLoader v0.3.10 added.
  ModLoader's log reports `Game version: GTA SA 1.0 US`.
- An empty spike folder installed with `workcopy spike hello` was picked up by
  ModLoader and the game launched from the work copy.
- The plugin stub (`saearth.asi`, built against plugin-sdk 15f15b6 with MSVC 14.50,
  x86) was loaded by the ASI loader and wrote `plugin loaded, version 0.0.1` to
  `saearth-runtime.log`. The second line, written when a game is started, has not
  been checked yet: that needs someone to start a new game from the menu.
