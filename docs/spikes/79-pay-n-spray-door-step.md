# 79: a Pay 'n' Spray standing a metre above its forecourt; an assistant losing the server

Date: 2026-11-30.

## What was reported

The owner rebuilt Lock Haven with 0.7.8 and drove to the Pay 'n' Spray at Flemington
(the stock garage set placed for the pick `pay_n_spray/osm:way/1546069290`, an auto body
shop on High Street). The garage stood too high: a car could not drive in.

He then asked an AI assistant, connected to the engine over MCP, to fix it. The
assistant lost the server after two calls of `list_map_markers`.

## The garage: what was measured

From the owner's build (its stored world state, read on a copy; nothing in his library
was changed):

| Garage | Floor (m) | Floor minus ground at the door, 0 / 1 / 2 / 4 / 8 m out |
|---|---|---|
| Flemington, `osm:way/1546069290` | 172.49 | 0.96 / 0.98 / 1.00 / 1.11 / 1.32 |
| `gers:b55b0423...` | 170.51 | 0.13 / 0.14 / 0.16 / 0.18 / 0.21 |
| `osm:way/804786957` | 172.03 | -0.02 / -0.02 / -0.03 / -0.05 / -0.08 |
| `gers:b9229347...` | 196.01 | 0.13 / 0.16 / 0.18 / 0.24 / 0.33 |

(Heights above the datum the build works in; the game's z is 132.5 m lower.) The fifth
pick's building is seven times the set's footprint, so it got a bay instead and is not in
this table.

The dev build of Lock Haven of 2026-11-28 placed the same four sets the same way, so this
is not new in 0.7.8; nobody had driven to that garage before.

## Cause

- The set's floor is the ground at the door (`place_garage_sets`).
- The ground under it was then levelled by setting the terrain grid nodes inside the
  set's outline (plus 1.5 m) to the floor. The grid is 12.5 m; the set is 8.5 m wide and
  16 m deep, so one or two nodes fell inside.
- The forecourt in front was graded from the ground sampled at the door after that, not
  from the floor, and its grading moved the one node it shared with the garage
  (172.49 to 171.90).
- The drawn ground at the door is a terrain triangle. At Flemington its third node, 8 m
  beside the door and outside both the garage and the forecourt, lay 1.6 m lower and was
  never touched, so the ground at the door sagged to 171.53: 0.96 m under the floor.

The other three garages stand on flatter ground, so the same rule left them a lip of
0.13 m or less.

## Fix (generator 17)

- The ground under a set and under the first 3 m in front of its door (as wide as its
  approach) is levelled to the floor by **whole terrain cells**: every node of every
  cell that touches them, the rule the stock stand-ins already used (docs/spikes/54).
  Nodes within 5.5 m of a carriageway are still left alone.
- Where the ground under all that rises more than 3 m (the stand-ins' limit), the set
  is not used and the pick gets a drive-in bay (docs/spikes/74).
- The forecourt of a placed set starts at the set's floor and leaves the levelled nodes
  alone.
- After the build, the step between each set's floor and the ground across its door, in
  the first 2 m out, is measured; more than 0.25 m is a "Garages a car cannot drive
  into" finding (`garage_door_step`, high).

Not covered by the check: the generated drive-in bays and the safe-house garages, which
shape their own ground. Whole-cell levelling reaches up to one cell (12.5 m) past a set
and its strip; a node a nearby stand-in's pad levelled before is set again without a
check. The 3 m limit was measured on Lock Haven only (no set there is over it); on
another map it can turn a set into a bay.

## The assistant: what happened

Claude Code's log of the server (`mcp-logs-sandbox-earth`):

1. `list_map_markers` with `layers=["services", "findings"]` returned "Error executing
   tool list_map_markers" and nothing else. `services` is not a layer id; the engine
   answered with the list of known ids, but MCP SDK 2.3 shows the text of an exception
   only when it is its own `ToolError`. Every engine error of every tool had been
   reduced to that one line.
2. `list_map_markers` with no filter: "wrote >16MB to stdout without a JSON-RPC message
   boundary ... Disconnecting". The answer for Lock Haven is 17.6 MB (12 MB of it the
   7,315 pickup candidates), and the SDK sends it twice (structured and as text).

## Fix

- The MCP front door turns every engine error into a `ToolError` carrying the message,
  why, what to do and details; an unexpected failure says it is a fault in SAndbox Earth,
  with its type and text.
- An answer over 4 MB comes back as an error that says how to ask for less, and the
  server stays connected. 4 MB only keeps the connection; an assistant program has its
  own, much smaller limit per answer (Claude Code refuses answers of more than about
  25,000 tokens, roughly 100 KB, with a message), so the instructions and the error
  both point at the filters.
- `list_map_markers` takes a box (west, south, east, north in map metres).
- The server instructions were 4,263 characters; Claude Code keeps 4,096. They are
  3,483 now (a test keeps them under 4,000) and tell the assistant to pass layers and a
  box.

Replayed over stdio against a copy of the owner's map: the wrong layer name comes back
with the known ids; all layers comes back as "17.6 MB, too large to send" and the server
answers the next call; service picks and findings in a 400 m box around the garage come
back in 11 KB (2 garages, 7 findings).

## Tested

- `dev.py check`: 2,086 passed. New tests: a grid falling 0.13 m per metre across a set's
  door side, as at Flemington (the old rule leaves more than 0.5 m at the door; the new
  one none, also after the forecourt is graded; ground too steep keeps the set out);
  the MCP wrapper (error text, the size guard, the signature the SDK reads, the
  instructions' length); the marker box.
- Rebuilt with the fix: a test library made from the owner's Lock Haven (its recipe,
  edits, model files and data cache, copied; his library untouched), built by the dev
  engine (generator 17). The same four sets at the same places and floors; 34 ground
  nodes levelled (10 left by a carriageway); no `garage_door_step` finding. Floor minus
  ground at Flemington: 0.00 from inside the set to 14 m out, then a ramp of 7.5 % to
  the road's centre line 27 m out (road 171.51, ground 171.5). The other sets: 0.00,
  0.00 to -0.01, and 0.13 (unchanged: its door nodes lie by a carriageway).
- **In game, by me** (muted, the test copy `local/spikes/smoke/work-copy`, its plugin
  rebuilt from this tree; pictures and logs in `local/shots/spray-079` and
  `spray-079b`). The game reached state 9 with no fault both times.
  - Run 1: a car put beside the apron and driven (the runner's `drive`) through the
    door: four wheels on the ground throughout, pitch within 2.4 degrees, ground
    39.985 to 40.001 against the floor's 39.99 (game z); the garage reports it inside.
  - Run 2: from the street up the forecourt ramp (pitch 3 to 4.4 degrees, four wheels
    down), level through the door, stopped in the middle of the set. The stock garage
    then closed its door and opened it again (door state open, then opening at 0.15
    after 4 s, then waiting for the player to leave after 12 s; states from
    gta-reversed's `eGarageDoorState`, read as documentation): the stock respray
    cycle. Not checked: the paint colour or a wanted level being cleared.
- The packaged 0.7.9 (`dist/`, built locally): its frozen engine built the test map
  from scratch (generator 17, the same four sets, `sprays.ipl` byte for byte as the
  dev build), its plugin and that map went into the test copy, and run 2 in game gave
  the same: up the ramp, level through the door, the door cycle. The MCP replay
  against the packaged `saearth.exe mcp` gave the same three answers. The packaged app
  starts with the User-Agent `SAndboxEarth/0.7.9` on every tile request.
- Not tested: the owner's own build (it needs his rebuild with 0.7.9), and the
  generated bays and safe-house garages (not part of this rule).
