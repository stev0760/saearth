# Gameplay loop and story: plan from the owner's brainstorm

Date: 2026-11-26. Status: a plan agreed in conversation with the owner. Nothing here is
built. Items marked "decided" are the owner's words or explicit agreement; items marked
"proposed" were suggested and not objected to, and can still change.

Related notes: `stock-side-jobs.md` (lifting taxi, paramedic, firefighter, vigilante),
`stock-safe-houses.md`, `pickups-and-collectibles.md`, `service-spots.md`,
`coop-multiplayer.md`, `lived-in-kit.md`.

## Why this matters (owner, after an hour of play)

The map is already fun without anything to do, because the world is recognisable and
the dense forests are new to this game. Hidden vehicles and emergent events (a police
chase with a go-kart looking on) carry it for now. "Some sense of continuity and reason
for progression is what's needed. Once the novelty of GTA in a real place wears off,
the magic disappears."

## The frame

- Decided: a tongue-in-cheek, fourth-wall-breaking opening. CJ "wakes up" in a strange
  place. A tutorial explains how to get started.
- Proposed: a few camera shots of the map's real landmarks with on-screen text in his
  voice. No voice acting and no motion-captured cutscenes: text boxes, camera work and
  stock animations. The tone makes that limit part of the joke. All story text is our
  own writing.
- Proposed: the stock help boxes carry the tutorial through the first ten minutes: get
  a car, find the first safe house, save, read the map, meet the first contact.
- Decided: the premise is that gangs have taken over wherever the user placed them in
  the wizard, and the sandbox opens up from there.

## Structure

- Decided: the whole map is open from the start. No district gating, no closed bridges.
- Decided: the story sets an order of things to do, not a wall. Proposed shape: each
  part of town has a contact at a real named place, a short chain of missions, its
  territories to take and a stronghold to beat; the last stronghold ends the story with
  a credits joke and the sandbox stays open.
- Decided: contacts are invented characters drawn from the stock cast of pedestrian
  models, with generated names. Never real people. They are editable in the app wizard
  so that users can craft their own story.
- Decided: CJ can recruit gang members as he takes territory, and the early missions
  are built to explain it.

## Missions

Decided: missions come from templates whose blanks are filled from the generated map.
First to build: the territory takeover and one delivery template. "Delivery can be any
number of GTA stuff": drug dealing, mysterious packages and so on.

Proposed template list (about ten templates times many locations gives a campaign that
differs on every map; place names in mission text come from the map, story text is ours):

| Template | Filled from |
|---|---|
| Delivery or courier run against the clock | Two businesses and the road route between them |
| Steal a specific car and bring it to a garage | Car parks, garages, Pay 'n' Spray |
| Chase and take out a target | A start point and the road graph |
| Street or dirt race | A loop found in the road graph |
| Defend or ambush | A named place with open ground |
| Stronghold assault | The area's largest industrial or landmark site |

Build one template end to end, play it, and only then widen. Mission scripting is the
largest new piece of work in the project.

## What the stock game already provides

- Gang wars: the territory system works on zones, which we generate. The wizard paints
  which gang holds which zone; defaults are picked by rule (dense housing for street
  gangs, industrial land for others).
- Rural gangs (proposed): the game has spare gang slots; giving them biker or backwoods
  characters is a data change and suits small towns better than city gangs in the hills.
- Side jobs. Decided: taxi, paramedic, firefighter and vigilante come over as in stock,
  "just extra", not tied to the story, lifted from the user's own game script at build
  time; rewrite only if lifting fails. Research says lifting is workable: firefighter
  and vigilante as is, paramedic with our hospital positions patched in, taxi with our
  destinations and names. Burglary, freight, pimping, trucking and quarry are tied to
  stock places and are not planned. Firefighter is the first proof.
- Collectibles, hidden vehicles, shops, Pay 'n' Spray: in the build today. Safe houses,
  wardrobes, saving, clothes shops and barbers: in progress (spike 32).

## Businesses the loop uses

- Decided: generic local businesses (bars, gyms, barbers, tattoo parlours and similar)
  show their real name from map data and work as the stock business. Chain-style ones
  keep the stock parody brands.
- Decided: all six stock clothing chains stay, matched by shop type, never by a brand
  list: second-hand, charity and discount shops to Binco; sports and shoe shops to
  ProLaps; men's and women's clothing and department stores to ZIP; plain clothes shops
  to SubUrban; boutiques to Victim; upmarket boutiques, bridal and jewellers to Didier
  Sachs. Every matched shop keeps its front and sign even without a working interior.
- Decided: safe houses with wardrobes come before working clothes shops. Houses without
  a garage are valid. Houses are seeded by rule or chosen by hand.
- Deferred: bars and clubs get named signs; girlfriend content ("transplanting the
  girlfriend side story stuff if it is possible and makes sense") is deferred.

## Progression

Proposed: money from jobs and held territory; respect from missions and wars;
properties to buy across the map; our own totals on the stats screen so that 100
percent means something on each map.

## Police and flavour

- Decided: main-town zones get the city police car, outlying and rural zones the ranger.
- Later extra: custom police lettering from the wizard, repainted from the user's own
  game files at build time.

## Co-op

Decided: our own co-op mod designed for our maps, as the last item of work;
collaboration with the CoopAndreas developers is not ruled out (their code is GPL-3.0
and cannot be copied into this MIT project). Design constraints to hold from now on so
the door stays open:

1. All gameplay state lives in our script's own variables and in places the plugin can
   read; nothing hidden in stock code paths.
2. Every generated thing (pickup, parked car, house, mission object) has a stable id.
3. Mission logic is deterministic given its inputs.

## Honest limits

- No voices, no motion capture.
- Generated missions will be simpler than hand-written ones; the lasting fun is the
  loop of territory, money and unlocks more than any single mission.
- Only Lock Haven has been played. Hand and assistant edits (the area editor, MCP) are
  the intended way to give one specific place its character; rules are for faults that
  would be wrong anywhere.

## Order

After the current queue (stairs and roofs, night and ring, road signs and business
names, safe houses, map edges and water exits, narrow streets and quays, lived-in
pass): shared mission groundwork in our script (about three to four days, also needed
for the lifted side jobs), firefighter as the first lifted job, then territory takeover
and the delivery template, the opening and tutorial, then the wizard's gang painting
and contact editor.

## Added 2026-11-27: missions that use the terrain

Owner, while playing the wooded edge of Lock Haven: "we should take advantage of this in
gameplay - woods combat missions on maps with terrain like this would be cool." The
dense forest is what the stock map never had.

Decided by the owner (2026-11-27, "all 4 of those are brilliant"; not built): templates are
offered per map according to what the map has, read
from layers the build already makes (forest stands, slope, water, open ground, roads).

| Template | Needs on the map | Filled from |
|---|---|---|
| Woods ambush or hunt: targets hold a clearing or a cabin, approach on foot through trees | A large forest stand away from roads | Stand polygons, a clearing or building inside, the nearest track as the start |
| Hillside chase on dirt bikes or quads | Slope plus tracks or open hillside | Track edges in the road graph, slope from terrain |
| Downed aircraft or stashed package recovery | Forest or hillside far from roads | A point by rule, a route back to a contact |
| Rural gang stronghold in the woods | Forest near an outlying zone | Ties in with the rural gang slots |

The same idea in reverse for other biomes later (open desert pursuit, river or coast
runs by boat). A map with none of a template's needs does not get that template.

## Added 2026-11-27 night: side jobs

Decided by the owner: side jobs and the completion goal use original game behaviour
(stock progress calls, stats and rewards stay as the lifted blocks have them). Taxi,
vigilante and paramedic are to be lifted after the firefighter, and any other stock
side mission that is relevant on a generated map. Everything else comes from our own
mission generator, by what the map offers. Tooling: our own script assembler and
lifter in `engine/src/saearth/scm/` (no CLEO, no Sanny Builder); see
`docs/spikes/56-mission-groundwork-and-firefighter.md`.

## Added 2026-11-27 night: story places, minigames and hand-edited missions

Decided by the owner:
- Invented characters go to real locations seeded from the map's data: places that
  would be interesting in a story, that a stock San Andreas interior can stand in for,
  and that fit GTA-style activity. "Get creative."
- Bars have no use yet: give them one (the stock game has dancing and other minigames
  to draw on).
- Hand-editing missions must be possible, exposed through the MCP, for players who
  want their own ideas built. So missions are data in the world model, edited through
  the override log like any other hand edit, and compiled by the generator.
