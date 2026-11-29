# Spike 74: safe houses a user can find, choose and trust

Date: 2026-11-29. Maps: Lock Haven, York and Pittsburgh (test cases only; every rule
here is general). Private copies of the three maps in `local/spikes/m74/lib` (recipe,
edits and model layers copied; the download cache and catalogue linked); the owner's
library was not changed.

## Where this stands (running note)

- Engine committed (43f3ffd), app committed (1bf639f).
- Done: engine, app, both full builds (section 6), the game proof on Lock Haven
  (section 7); the game copy is back as it was. Left: see "Not done" at the end.

## Findings before any change (read from the last builds in the owner's library)

- Pittsburgh (the dense city test): 11 houses, 10 hotel suites (SVHOT1) and the starter.
  The starter is a hotel too (`size` suite), but the starter rule (`starter
  rooms=SVLASM,SVSFSM`) put it in SVLASM, a small house room with wood panelling and
  flowered curtains (seen in game: `local/shots/c36-best/11_starter_house_inside.png`,
  the Lock Haven starter in SVLASM). That is the "country house in a big city".
- Lock Haven: the four large houses lead into SVVGHO2. Where the stock game uses each
  room (measured: the exterior door markers of the user's own `data/maps/**/*.ipl`, read
  only):

| Room | Stock exterior doors | Kind of place in the stock game |
|---|---|---|
| SVCUNT | 8, all in `country/*.ipl` | country |
| SVLASM | 2, LA (`LAe`, `LAs2`) | city streets, but seen in game as a plain small house |
| SVSFSM | 3, SF (`SFe`, `SFw`) and Vegas (`vegasN`) | town and city |
| SVLAMD | 6, LA and Vegas suburbs | town |
| SVVGMD | 1, Vegas (`vegasW`) | town (suburb) |
| SVSFMD | 1, SF (`SFs`) | city |
| SVSFBG | 3, SF (`SFSe`, `SFe`) and the LA hills (`LAhills`) | big houses |
| SVVGHO1 | 2, Vegas (`vegasE`, `vegasN`), on the Strip | hotel rooms over casinos |
| SVVGHO2 | 2, Vegas (`vegasE`, `vegasN`), on the Strip | hotel rooms over casinos |
| SVHOT1 | 1, SF (`SFs`) | a hotel suite |

- Garages (last builds, older code): Lock Haven 11 houses, 5 with a garage (1 in an
  outbuilding, 4 open pads), 6 without (4 of them hotel suites). York 11 houses, 2 with
  a garage (both pads), 9 without (6 suites).

## 1. Safe houses on the world map (built; clicked through in the app)

- A layer of their own, `safe_houses`, first in `list_map_markers` and on by default
  (`api/markers.py`). It joins the last build's `safehouses.json` and the map's current
  safe-house picks (scan plus hand edits) by pick id, so a house added or removed by
  hand shows before the next build. Marker ids `house:<pick id>`; kind `starter_house`
  for the starter (or the house chosen as the next starter), else `safe_house`; the
  label carries the price (or "free"), the garage in words, or that it is made at the
  next build; the state says starter, for sale, new at the next build, removed at the
  next build. The service spots layer no longer holds safe houses.
- In the app (`WorldMap.svelte`): a house-shaped marker, gold, the starter green, with a
  short tag beside it ("$30k, garage", "$12k, open pad", "Starter", "new"); a Safe
  houses section with the list (click to jump), "Add a safe house", and for a selected
  house its price, room ("Town house" and why), garage, the open-pad warning, and
  buttons: Make this the starter / Let the tool choose the starter, No garage here /
  Garage back on, Remove this house (hand-added) / Not a safe house (generated), Bring it
  back (a removed generated house).
- Clicked through on the private Lock Haven copy (the app in a browser against a dev
  engine on the private library; `local/spikes/m74/app1.png` to `app5.png`): the layer
  with 12 houses and their tags; "Add a safe house", then a click on a house: the house
  appeared as "new" and selected; "Make this the starter": it turned green, "starter at
  the next build"; a click in an empty field: "There is no building there ... Zoom in
  and click on a house." Not clicked: remove, bring back, the garage switch, the house
  table (covered by the engine tests and the type check only).
- Seen while clicking: adding a house by hand keeps the map's house count (12): the
  selection drops its lowest generated pick to make room, as it does for every service.

## 2. By hand, engine and MCP (built; tested offline)

- `add_safe_house(map_id, x, y)`: the click must be on a building of the map's shapes
  (`get_map_shapes`) or within 15 m of its outline (the build's own hand reach); the spot
  is stored on the building (the click when inside, else the building's centre) as a
  `safe_house` service spot in the override log (`add_service_spot`), so it survives a
  new scan and every rebuild (rule 7). Refused in plain words: no building near, the
  building is already a safe house, the map not scanned yet.
- `remove_safe_house(map_id, house)`: a hand-added house is deleted from the log; a
  generated one is ruled out (`choose_service_spot` chosen false; the selection may pick
  another house to keep the count; `clear_service_choice` brings it back); a starter
  choice pointing at it goes too.
- `set_starter_house` now takes any house the next build makes (the current picks, a
  hand-added one included) as well as the last build's, by pick id or house id.
  Before, it only knew the last build's houses.
- `list_safe_houses` lists both, with `in_last_build`, `in_next_build`, `user_added`,
  `room`, `place`, `place_words`, `place_reason`, and `next_build` (the new-game words).
- MCP: `add_safe_house` and `remove_safe_house` in `mcp/toolnames.py` and both lists of
  `test_mcp_contract.py`.
- Tests: `test_safe_house_list.py` (add on a building, refusals, starter before any
  build, remove both kinds, the starter choice dropped, survives a new scan and reaches
  the house planner as the starter; the marker layer).
- Rebuild kind (the rule of docs/spikes/70, unchanged): choosing the starter is a
  script-only rebuild; adding or removing a house and garage choices rebuild in full,
  because a house's garage changes a building.

## 3. The room follows the place (built; tested offline)

- `data/services/safe-houses.txt`: each room lists the places it suits
  (`places=city,town,country`), and `place` lines decide the kind of place of each
  house from what the generator knows; the first that holds wins, else a town. City:
  the building is at least 12 m tall, or 25% of the ground within 200 m is built on, or
  it is an apartment, commercial, retail, office or hotel building with at least 15%
  built on, or its zone is business, busy shopping, busy entertainment or posh
  shopping. Country: a farm building, or at most 4% built on, or a countryside or
  desert zone with at most 8% built on. Every building preset uses the same rules
  (they read the buildings and zones, not the preset).
- Rooms: city SVHOT1, SVVGHO1, SVVGHO2 (hotel rooms), SVSFMD, SVSFBG; town SVLASM,
  SVSFSM, SVLAMD, SVVGMD, SVSFMD, SVSFBG; country SVCUNT, SVLASM. A house takes its size
  among its place's rooms, else the place's nearest size; a hotel always SVHOT1.
- The starter: `starter rooms=SVHOT1 place=city`, `starter rooms=SVCUNT place=country`,
  else SVLASM or SVSFSM as before; a starter that is a hotel keeps its suite. So the
  dense city's starter (a hotel) now wakes up in SVHOT1, not SVLASM.
- Which room looks like what is partly inferred: SVLASM and SVHOT1 were seen in game in
  earlier runs; the others are classed by where the stock game puts their doors (table
  above), not by a look in game.
- Offline on the scan's own buildings (`local/spikes/m74/garages.py`, flat ground):
  Lock Haven 10 houses: 3 hotels (city 1, town 1, country 1), town houses in SVVGMD,
  SVLAMD, SVSFSM, SVLASM, a country house in SVCUNT; the four large houses that went to
  the Vegas hotel room SVVGHO2 before now take a town or country house room. York: all
  town but one hotel (city). Pittsburgh: 9 hotels, 6 of them city, the starter in
  SVHOT1.

## 4. More real garages (built)

What limited them (measured offline, `local/spikes/m74/pool.py`, `pool2.py`): of the
250 safe-house candidates of the scan, Lock Haven had 9 with a garage of their own and
York 27; over every house the building rule takes, Lock Haven has 118 of 3600 and York
18 of 621. The picks did not look for them: houses scored the same with or without.

- The service scan adds `garage_bonus` (data: `garage_bonus=0.2` on the `safe_house`
  line of `stock-services.txt`) to a candidate whose building has its own garage or
  outbuilding that takes the stock box (`house_garages.has_own_garage`, the same test the
  build uses). A house with one scores 0.90, above a named hotel (0.88), below a motel.
  It applies at the next scan of a map (the app's scan, or `services scan`).
- A garage belongs to the house whose outline is nearest it (it was the nearest
  centre, which can give a long house's garage to a small neighbour). It changed little
  (+4 of 3600 houses on Lock Haven) but is right.
- No garage building was invented: houses without a real garage still get the open pad
  where the front yard takes one, and the pad warning stays. A garage built on an empty
  lot beside a house was not done (the owner's call: a building the map data does not
  have).

| Offline, scan buildings (`garages.py`) | houses | real garage | pad | none (of which hotels) |
|---|---|---|---|---|
| Lock Haven, before | 11 | 1 | 5 | 5 (4) |
| Lock Haven, after | 10 | 7 | 0 | 3 (3) |
| York, before | 11 | 0 | 4 | 7 (6) |
| York, after | 12 | 8 | 0 | 4 (4) |

The counts from the full builds are in section 6.

## 5. Saves, said in the app (built)

"Takes effect when the map is built again. The new build starts from a new game: saves
of the current build cannot be loaded into it." is in the Safe houses section and the
house details of the world map, under any other edited spot there, and in the house
table; the Build panel says "The new build starts from a new game: saves of the current
build cannot be loaded into it." beside the rebuild estimate whenever the map is out
of date (quick or full). A rebuild of unchanged inputs makes the same files and so the
same save folder; only then do saves carry over, so the sentence shows only when the
map is out of date. Seen in the app for the world map; the Build panel sentence was
type-checked, not looked at.

## 6. Full builds on the private copies

Both maps were scanned again with the new code (`services scan`), then built in full
(`engine build`, `SAEARTH_LIBRARY=local/spikes/m74/lib`). On Lock Haven one house was
added by hand in the app (a house at about (-32, 112)) and made the starter before the
build, to see the hand house and the starter choice reach the build.

Lock Haven (1091 s): 12 picks, 9 houses. 7 with a real garage (all outbuildings), 1
open pad (the hand-added starter: the outbuilding beside it is 8.3 x 4.4 m inside, too
small), 1 without (a hotel). Rooms: town SVVGMD x2, SVSFBG, SVSFSM, SVLAMD; country
SVCUNT x2 and the hotel's SVHOT1; the starter (town) SVLASM, free, owned. Three picks
made no house: two with no reachable door, one whose building the build did not keep.
The last build in the owner's library had 11 houses, 1 outbuilding and 4 pads: the
houses now are fewer (fewer hotels among the picks, and three picks without a door) but
nearly all have a closing garage.

York (2135 s): 12 picks, 12 houses. 8 with a real garage (all outbuildings), no open
pad, 4 without (the 4 hotels). Rooms: town SVSFMD x2, SVSFBG x2, SVVGMD, SVLASM, the
starter SVLASM (free); country SVCUNT (a countryside zone); hotels SVHOT1, two of them
city (12 m and 15 m tall). The last build in the owner's library had 11 houses, 2 pads
and no real garage.

| Full builds | houses | real garage | open pad | none (of which hotels) |
|---|---|---|---|---|
| Lock Haven, last library build (older code) | 11 | 1 | 4 | 6 (4) |
| Lock Haven, private build, after | 9 | 7 | 1 | 1 (1) |
| York, last library build (older code) | 11 | 0 | 2 | 9 (6) |
| York, private build, after | 12 | 8 | 0 | 4 (4) |

Build output changes for unchanged inputs: yes, on purpose. A map scanned again picks
other safe houses (the garage bonus), and every build gives rooms by place (large
houses no longer go to the Vegas hotel room; the starter's room follows its place).
The houses' global block in the script is unchanged in layout (`scm/houses.py` not
touched); only which houses and rooms fill it differ. A map not scanned again keeps its
picks; its rooms still follow the new rules at the next build.

## 7. In game (Lock Haven, private build, three unattended runs)

The private Lock Haven build was installed in the work copy under the game lock, run
muted through `tools/spikes/run_unattended.py`, and the owner's Lock Haven build was
installed and switched on again afterwards (its output hash `dee81d94...` as before);
the harness picture folder was removed. Shot lists: `local/spikes/m74/lh.shots.txt`,
`lh2.shots.txt`, `lh3.shots.txt` (made by `local/spikes/m74/make_shots.py` from the
build's `safehouses.json`); pictures and logs in `local/shots/m74-lh1`, `-lh2`, `-lh3`.

Seen in game:
- The new game starts at the hand-added starter house: the player stands at its exit
  (-30.4, 124.6) at the start (`at_start`), the house drawn with its porch and the
  marked pad beside it (`starter_front.png`).
- Walking from the exit to the door (run 3, `walk`): the player enters SVLASM (area 11,
  `door_used="SVLASM"`). The teleport straight onto the door in runs 1 and 2 landed on
  the porch roof instead (the harness looks for ground from above); a harness matter,
  the walk-in shows the door works.
- Buying a house with an outbuilding garage (sh5f767ed117, $14,000, town): the cash
  went from 200,000 to 186,000 at the sign; its door led into SVSFSM (area 6). SVSFSM
  is the same wood-panelled room as SVLASM (`bought_inside.png`): both small town rooms
  look alike.
- Its garage (the outbuilding built as a drive-in garage, `s5f767e`, type 25): a car
  set inside with the player out of it was stored when the player stood 12 m in front
  (`garages left`: door shut, `stored=494,...`), and stayed stored with the player 95 m
  away for 25 s. Coming back to 12 m for 10 s the door did not open and the car was not
  seen again; whether it comes out on a closer approach was not tried.
- Run 1 is not a garage proof: the player was still in the car when the next teleport
  ran and drove it out (fixed in run 2 by waiting after leaving).
- Odd, not followed up: in run 2 the garage log listed a second car, model 540 with no
  position (`nan`), inside the box, and stored it too. It may be a harness reading of a
  free vehicle slot; worth a look before relying on stored-car counts.

Not tried in game: a city room (no city house on these maps' builds apart from the
hotel suites, already seen in earlier spikes), the SVCUNT country room, SVSFBG, the
open pad, removing a house.

## Not done

- A garage built on an empty lot beside a house that has no garage building (the
  owner's call: it adds a building the map data does not have). Houses without one
  keep the open pad, flagged as before.
- The rooms other than SVLASM, SVSFSM and SVHOT1 were not looked at in game; their
  classes (city, town, country) come from where the stock game uses them.
- In game: the stored car coming back out of the garage, a city room, the SVCUNT
  country room, removing a house. The second car with no position in the garage log.
- The app's house table and the Build panel's new-game sentence were type-checked, not
  looked at in the browser.
