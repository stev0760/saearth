# Spike 74: safe houses a user can find, choose and trust

Date: 2026-11-29. Maps: Lock Haven, York and Pittsburgh (test cases only; every rule
here is general). Private copies of the three maps in `local/spikes/m74/lib` (recipe,
edits and model layers copied; the download cache and catalogue linked); the owner's
library was not changed.

## Where this stands (running note)

- Engine done and committed: rooms follow the place, the scan puts houses with their
  own garage first, garage ownership by outline, the safe-house layer on the world map,
  add, remove and choose the starter by hand (engine and MCP).
- Next: the app (world map layer and house tools, the house table, the saves notice),
  then the full builds of Lock Haven and York on the private copies.
- No `local/game-ok` yet: no game run.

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
