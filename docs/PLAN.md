# Development plan

Written 2026-11-28. This is the one place that says what comes next and in what order.
`docs/STATUS.md` records what works and every decision; `docs/research/gameplay-loop-plan.md`
holds the agreed gameplay design; `docs/spikes/` holds what was run and seen.

## Priorities (owner, 2026-11-28)

1. Missions.
2. World generation.
3. Hand edits through an assistant (MCP).
4. Everything else, including release packaging, after those.

Standing rules: stock gameplay by default; fixes are general rules, never one town's
special case; stability before frame rate or density; do not spend time on small
polish the owner has called not worth it.

## Where things stand

| Area | State |
|---|---|
| World generation, temperate towns | Works on six maps, played by the owner (spikes 49, 62) |
| Desert biome and building style | First tuned version, seen in game on one town (spikes 63-66) |
| Farmland | Fields, hedges, barns, stock ranch fences; seen in game on one map |
| Side jobs (firefighter, vigilante, paramedic, taxi) | Proven in game on Lock Haven, off by default (spikes 56, 61) |
| Missions as data | Two sample missions proven in game; time-limit fix and start blips not yet seen in game |
| Story places and contacts | Picked by rule; Lock Haven has 24 places and 8 contacts; nothing placed in the world yet |
| MCP hand edits | Tools built and driven end to end offline (spike 60); not yet used by the owner |
| App | One flow per map, Setup with add-ons, findings, safe-house list |
| Map data | Two requests per map; land cover in; Overture read but not the main source |
| Saving, garages, SilentPatch | Proven in game (spike 53) |

## Next, in order

### 1. Missions for Lock Haven
- The owner picks contacts and places (from the 24 story places) or accepts the
  generated cast.
- Finish the mission vocabulary: defend, chase, take over a zone.
- Contacts stand in the world at their places; mission start blips (built, to verify).
- The opening: the player wakes up at the starter house; help boxes for the first ten
  minutes.
- The first chain: three to five missions written as documents, compiled, played.
- Collectibles count toward completion as in the stock game.
- Then switch side jobs and missions on by default once the owner has played them.

### 2. MCP test with the owner
- Lock Haven polish through an assistant: the university campus as one area edit, the
  Rec Center as the gym, building name signs, the big stores and the hospital.
- Fix what the session shows is missing (the list in `docs/spikes/60-mcp-readiness.md`).

### 3. World generation
- Faults still open from play-tests: the queue at one timed four-way; a dead-end sign
  that returns out of place; far tree crowns seen close from the air; dropped-building
  counts on York and Kiruna; desert scrub hills without bushes; green far trees on the
  desert map.
- Narrow streets, quays and road tunnels (Cochem, Cork): not started.
- Overture as the main data source: reader built, converters not wired.
- Region by country: road-sign style and building style for places outside the US.
- More building styles where the stock game has the pieces (Mediterranean first).
- Lived-in detail: cables between utility poles, yard objects in the desert style.
- Build speed: stage caching and parallel stages.

### 4. Later
- More side activities by lifting (gym styles, shooting range, pool, arcade machines).
- A "how well will this place play" read when picking an area.
- A larger world than 6 x 6 km: research first, no scale shrinking.
- Co-op: last.

## Release

Version 0.6.1 is prepared as a source release (README, CHANGELOG, NOTICE). Nothing is
pushed. Before a public release: a licence note for the elevation data, Overture as the
main source so the public map server is only a fallback, and an installer. A release to
a few testers who build from source needs only the owner's word to push.
