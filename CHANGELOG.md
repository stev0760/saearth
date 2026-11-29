# Changelog

Versions follow semantic versioning. Before 1.0 a minor version may change how maps are
built: a map built by an older version shows as out of date and can be built again.

## 0.6.2 (2026-11-29)

From a day of the owner using the app and playing five maps by hand. Maps built by
0.6.1 show as out of date; build them again.

- Fixed: a map with a disused railway and no scrub ground stopped the build at
  "Terrain tiles".
- Fixed: the app offered "Play" for a build that was out of date; it now offers "Build
  again" first.
- Making a story switches it on for the next build, and a build with missions switched
  on and no story makes one. The story panel says whether the missions are in the
  next build.
- The new-map wizard has the story in its build step and returns to the same step
  after the world map.
- The opening's help boxes stay up long enough to read. The game no longer shows "This
  map was rebuilt"; the app says it when a map is installed.
- Mission rewards are four times higher, so a story pays for a first house.
- The starter house can be chosen in the house table and by an assistant.
- An "Assistant (MCP)" screen: how to connect an AI assistant, with the text to paste.
  Assistants can list safe houses, switch their garages and choose the starter.
- A build switch for barbers and clothes shops, off by default: ready, not yet proven
  in the game.
- Fixed: the app and an assistant writing a map's hand edits at the same moment could
  damage the edit log.
- American spelling in the story text and the app's labels.

## 0.6.1 (2026-11-28)

First version prepared for others to try. Run from source; no installer.

- Building styles follow the biome: a south-western desert town style (adobe, stucco,
  flat roofs) beside the north-eastern small-town style.
- A tuned arid biome: desert ground and plants, trees only along water, irrigated
  fields, desert colours on the far land.
- Field fences are the stock ranch fence with its stock behaviour.
- The runtime plugin raises two more of the game's limits for maps with many small
  movable objects.

## 0.6.0 (2026-11-28)

- Road signs and street-name posts can be knocked over; four-way stops take turns.
- Woods and farmland from satellite land cover where the map data has none; fields
  with crop ground, hedges, barns and bales; a biome table chosen from the climate.
- Map data in two requests per map instead of about twelve; an Overture reader.
- Railway tunnels keep their hill and get portals; water never stands above its bank;
  stock models stand on levelled ground; a new game starts outdoors; disused railway
  lines are drawn as old track.
- Side jobs copied from the user's own game script at build time (firefighter,
  vigilante, paramedic, taxi), off by default; story places, contacts and missions as
  editable data.
- Hand-edit functions for an assistant through the MCP server: buildings singly or by
  area, name signs, roads, shops, safe houses, clutter, missions.
- App: one flow from picking a map to playing it, SilentPatch as a Setup step, a
  safe-house list, credits, plain titles for build findings, a time estimate.
- Saving works alongside SilentPatch; long save paths load; a half-parked car in a
  safe-house garage is kept.
- A guard thins optional clutter before a map can exceed the game's limits.

## 0.5.0 (2026-11-27)

- First numbered version: solid roofs and stairs, night lighting, scenic ring and far
  forest, weather from climate data, safe houses with saving, lived-in street
  furniture, map edges, road signs and real business names.
