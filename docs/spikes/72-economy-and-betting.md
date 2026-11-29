# Spike 72: money without cheats (rewards, income, repeatable jobs, the betting shop)

Running note (where the work is; read first when resuming):

- 2026-11-29: all four parts written, committed and seen in game on a copy of Lock
  Haven (section 5): rewards by rule (offline), house income collected, the district
  pickup made with its rate from the territory, the job board starting different jobs,
  a horse-race bet placed and won. Left: a work job played to the end; the district
  pickup collected; the casino (not started); the owner's decisions (end of file).

Words: **seen** = in the game through `tools/spikes/run_unattended.py` (muted);
**read** = the user's own script files or gta-reversed as documentation; **inferred**
= reasoning, not checked.

## 1. Rewards follow the map's house prices

**Rule** (`data/services/economy.json`, `rewards`; `saearth.generate.economy`): the
story rule still gives each mission its reward from distances, its place in the chain
and its template's extra (at scale 1 now; the fixed `money_scale` 4 is gone). Then one
factor per story multiplies every reward: the smallest factor that meets each target
of the story's size, between 1 and 25, rounded up to $50. A target says "once this
share of the missions is passed, the rewards so far buy the houses at these price
quantiles, one each" (0 the cheapest, 0.5 the middle one, 1 the dearest):

| Size | Targets |
|---|---|
| short | the cheapest house by the end |
| medium | the cheapest a third of the way in; a mid-priced one as well by the end |
| long | the cheapest a quarter in; a mid-priced one by 60 %; one at the 75 % quantile as well by the end |

Prices: the buyable houses of the map's last build (`safehouses.json`, the free starter
left out); before a first build the house rules' base prices (12,000, 25,000, 30,000,
70,000) stand in. The story keeps the rewards it was made with: a story made before
the first build pays by the rules' prices until it is made again (the build itself never
rescales, so hand-edited rewards stay as they are and builds stay deterministic).

The code: `fit_rewards` is called once at the end of `generate_story` (one block marked
ECONOMY in `generate/story.py`, plus the field `StoryInputs.house_prices`), and
`api/storygen.py` passes the last build's prices in (one marked helper).

**Numbers (offline, read from the library maps' last builds):** Lock Haven's ten
buyable houses cost 20,000 to 67,000 (20, 22, 25, 25, 25, 38, 58, 60, 64, 67 thousand).
Its medium story made again on a copy of the map (14 missions, with the new errands):
factor 3.57, **$81,400 in all, $20,100 in the first third** (the cheapest house is
$20,000). The old ten-mission medium story at scale 1 would get factor 4.04 and pay
$59,400 (the fixed 4 gave about the same: the rule lands where the interim number was
on this map). Other maps, a ten-mission medium story shape: York factor 2.9 (cheapest
house 12,000), Pittsburgh 5.7 (every house 25,000), Bellefonte 3.2, Cochem 3.4, Kiruna
3.2.

## 2. Income from what the player holds

**How the stock game pays (read, the user's own main.scm):** assets pay through one
kind of pickup, `CREATE_PROTECTION_PICKUP` (04A6: x, y, z, limit, money per day). The
game fills it by itself while the player is more than 10 m away, at that rate per game
day (24 real minutes), up to the limit, and pays out when walked into once it holds at
least $10 (gta-reversed `CPickup::Update`). The stock asset missions make one when the
asset is won, with the limit equal to one day's pay (2,000 to 10,000), and print
`ASS_LUV` ("This property will now generate revenue up to a maximum of $~1~...").
The stock game also pays for territory, the same way: one such pickup outside the
player's home (limit 10,000), and a small thread that every 20 s reads
`GET_TERRITORY_UNDER_CONTROL_PERCENTAGE` (08E2) and sets the pickup's rate to that
percentage times 50 (times 100 later in the story) with `UPDATE_PICKUP_MONEY_PER_DAY`
(094A), which keeps what has already filled. The percentage counts the zones where the
player's gang is stronger than the two war gangs together, against all zones held by
any of the three (gta-reversed `CGangWars::UpdateTerritoryUnderControlPercentage`).

**Ours (`saearth.scm.economy`, rules in `economy.json`, `income`):**

- each buyable house (not the free starter) gets a cash pickup at its for-sale spot as
  soon as it is bought (our thread watches the house's owned flag in the safe-house
  block; `scm/houses.py` is not changed), paying 4 % of its price a game day, the
  limit one day's pay, with the stock `ASS_LUV` message;
- the held districts pay into one pickup at the starter house's for-sale spot (the
  stock home pickup's place), made at a new game; every 20 s its rate is set to the
  territory percentage times a quarter of the cheapest house's price, divided by 100;
  the limit is two days of the full rate. Money per day is a 16-bit number in the game,
  so at most 65,535.

Lock Haven: houses pay $800 to $2,680 a game day once bought; the districts pay up to
$5,000 a game day with all of the territory (limit $10,000), the same as the stock
game's early rate.

## 3. Endless repeatable paid jobs

**Rule (`saearth.generate.work`, `economy.json` `work`):** the job board stands at the
story place nearest the new-game start that no contact uses. The story generator runs
again and again with the board as its only contact, each run salted with its number,
and the missions of the allowed templates (delivery, heat, chase, race, dealing,
defend; no takeover, which would change the territory) are kept, at most an even share
per template, until there are 12. Each starts at the board and waits for nothing. Pay:
the variants keep the story rule's proportions and pay on average 5 % of the cheapest
house. `generate_work` keeps them in the model folder (`work_jobs.json`); a build with
`work` switched on and no variants makes them first.

In the script the variants are ordinary compiled mission blocks without a start marker
(the story launcher never offers them), numbered from 127 down so they keep clear of
the story's numbers. Our thread draws a marker at the board; walking into it on foot,
with no mission running, prints the drawn job's title and launches it
(`GENERATE_RANDOM_INT_IN_RANGE`, as the stock side jobs draw theirs). The next job
starts only after the player has been more than 6 m from the board. The board has a
short-range radar icon (sprite 52, the dollar) and a one-time help box.

Lock Haven (on a copy of the map): the board at a garage and scrapyard place, 12
variants, two of each kind, paying $800 to $1,350 (the cheapest house is $20,000).

## 4. The betting shop

**Read, the user's own script files:**

- The betting is stock mission block 7 (`OTB`, 14,474 bytes) of main.scm. The stock
  main loop launches it when global 2832 holds 4 (a switch over the minigame
  missions: 0 to 7 are the minigames' blocks 3 to 10).
- Global 2832 is set to 4 by the betting machine's own streamed script `OTB_SCRIPT`
  (streamed 6), which the stock script attaches at start-up to model-table entry 6,
  `OTB_MACHINE` (`ALLOCATE_STREAMED_SCRIPT_TO_OBJECT 6 -6 100 4.0 -1`). Standing 1 m in
  front of a machine shows `OTB_A`; the enter-vehicle button with no mission running,
  global 1560 bit 1 clear and `CAN_PLAYER_START_MISSION` turns control off, fades, sets
  2832 to 4 and waits three frames; if no mission has started by then it gives control
  back.
- The machines: two `OTB_MACHINE` in the stock betting interior `GENOTB` (area 3), placed
  by the user's own `gta_int.img` (`gen_int3_stream0.ipl`), which every map keeps.
- The stock interior manager, for the door name `GENOTB`: streams `OTB_STAFF` (40),
  `CUSTOMER_PANIC` (37) and `OTB_AMBIENCE` (30), loads the animation blocks `OTB` and
  `INT_SHOP` and the peds `VBFYCRP` and `VWFYCRP`, and starts the ambience (which starts
  the staff). The ambience reads the wanted level the player came in with (global
  5036) and its own panic flag (11524).
- The block's globals: the player (8, 12), the mission flag, the timer and coordinate
  scratch (64, 276 to 284) and the current language (616, read for the text scale).
  No jump into the main part, no progress points, highest local 588.
- **Limits:** the block reads no stat (it writes the betting stats 35, 37, 38, 39). The
  stakes are chips of $5, $25, $100, $250, $1,000, $5,000 and $10,000, a total stake
  up to $9,999,999, never more than the cash in hand. The plan's "largest bet grows
  with the gambling skill" is the casino's, not the betting shop's. Kept as stock.

**Ours:** the block is lifted as side job `betting` (registry number 5, `scm/lift.py`;
the language global moves into its slot, which our watcher fills with
`GET_CURRENT_LANGUAGE` before each launch). The map's script attaches `OTB_SCRIPT` to the
machine model and registers the three ambient betting customers' attractor scripts as
stock does; the economy thread answers global 2832 every frame (set the mission flag,
launch the block, clear 2832). New service `betting_shop` (`stock-services.txt`): a
bookmaker, betting office, lottery shop or gambling place first, else a gaming centre,
a casino or a bar or pub (`fill=real`); door `GENOTB` with the stock casino icon
(sprite 25, there is no stock betting icon); the interior manager's line as a `shop`
line, with the stock expect line extended to the scripts it starts by number. The
shop watcher now stores the wanted level on arrival in 5036 as the stock manager does
(for every shop). Switch: `betting` in the side jobs adds the betting shop's door.

Lock Haven (copy, services scanned again): one betting shop, a bar in the town centre
(a substitute: the map has no bookmaker).

## 5. In game (build `local/spikes/m72a`, a copy of Lock Haven, new games)

Build: `local/spikes/m72/build_wt.sh m72a` from a clean worktree of the commit, all
side jobs plus `income,work,betting`, the betting shop's door; 1,290 s. The build log:
"income from 8 houses (1000, 1560, 800, 2920, 1120, 560, 1000, 1520 a game day),
districts up to 3500 a game day at the starter house"; "job board ... with 12
variants, numbers 116..127"; "betting at 1 betting-shop doors"; the betting block
lifted (14 globals moved, no main jump). (On this build the house list differs from
the library's older build: the safe-house work changed the rules the same day; its
cheapest buyable house is $14,000.)

Runs (`tools/spikes/run_unattended.py`, muted; shot lists and logs in
`local/spikes/m72/econ*.shots.txt` and `local/shots/m72a-econ*/`):

- **Seen: the district pickup** at the starter house from the start: an asset pickup
  (type 16, the cash model) with limit 7,000; after the first 20 s check its rate was
  140 a game day: the territory percentage the game gave was 4 (the player's gang holds
  the start district at a new game), times 3,500 / 100. Not collected in the runs: at
  140 a day it holds $10 only after about 100 minutes of play.
- **Seen: a house's income.** The $25,000 suite bought with Tab ($60,000 to $35,000);
  within a second an asset pickup stood at its for-sale spot with limit 1,000. After
  150 s with the player 40 m away and the pickup in view, walking into it paid **$106**
  ($35,000 to $35,106; 1,000 a day over 150 s is 104). Found on the way (run 1): a
  pickup only fills while the game updates it, which it does only within 100 m of the
  camera, and only adds the time while the player is more than 10 m away at that
  moment; a player who appears on it straight from far away (a teleport) gets nothing
  for the time away. Walking or driving up to it, as a player does, collects it. This
  is the stock pickup's own behaviour (gta-reversed `CPickups::Update`,
  `CPickup::Update`); our script has no part in it.
- **Seen: the job board.** Walking into its marker started a job: "UNPAID TAB" (a
  chase variant, number 119) with its brief; after the player was wasted the job ended
  (current mission -1), and the board then started a different one (number 118).
  Not seen: a work job played to the end and paid (they are compiled by the same
  compiler as the story missions, which pay in game since spike 68; not checked for the
  variants themselves).
- **Seen: the betting shop.** A walk from the street into the door (a teleport onto it
  lands on the business front's awning above the door) faded into the stock "Inside
  Track Betting" interior: door used `GENOTB`, area 3, the stock staff (four
  `OTBSTAF` threads), the ambience and the ambient customers (`OTBWTCH`, `OTBSLP`)
  running. In front of a machine the stock help "RETURN Use ITB Machine" showed; the
  Return key started our copy of the betting block (current mission 5, mission flag
  1, controls off, `OTB` running) and the stock betting screen came up: the race card
  with five horses and odds, the chips $0 to $10,000, "PLACE BET", the cash.
  Space selected a horse. **A bet placed and won (run 8):** the right arrow moved to
  the $5 chip, Space put it on (cash $5,000 to $4,995), the down arrow four times
  reached PLACE BET, Space started the race; the horse at 3/1 came first ("STAKE: $5
  WON: $15"), Space continued and the cash read **$5,015**; Return left the screen,
  gave control back and cleared the mission (current -1, flag 0), the player standing
  in the betting shop. Run 7: two $1,000 chips put on and Return pressed before the
  race: the stake came back ($2,995 to $5,000), as stock. (The harness's pad-state
  writes did not reach this screen or the machine; keyboard keys did.)


## 6. What it adds up to on Lock Haven

From the build of this spike (cheapest buyable house $14,000, dearest $73,000; the
library's older build: $20,000 to $67,000) and a game day of 24 minutes:

- **Story** (medium, 14 missions, made again with the rule): $81,400, $20,100 in the
  first third.
- **Paid work:** 12 jobs at the board, $800 to $1,350 each on the older prices
  (5 % of the cheapest house on average); a job takes a few minutes, so roughly
  $10,000 to $15,000 an hour of play.
- **Houses held:** 4 % of the price a game day each ($560 to $2,920 here); all eight
  buyable houses together about $10,500 a game day, about $26,000 an hour.
- **Districts:** up to $3,500 a game day at all of the territory (a quarter of the
  cheapest house); at a new game the player's gang holds 4 %, which pays $140 a day.
- **Betting:** stock odds and chips ($5 to $10,000 a chip); a game of chance, not a
  steady income.

## 7. Not done, and for the owner

- Not seen in game: a work job played to the end and paid; the district pickup
  collected (too slow at 4 % territory for an unattended run); a save and load with the
  new pickups (they are stock pickups, which the game keeps in its save).
- The casino games: not started (the betting shop was the first step; the casino
  needs the stock main script's own routines carried over, docs/spikes/20).
- A map whose services were scanned before this needs them scanned again to get a
  betting-shop pick; a build with `betting` on and no pick has no betting door (the
  build log says so).
- Owner's calls: the betting shop's radar icon (25, the stock casino icon; no stock
  betting icon exists), the job board's (52, the dollar, also used by dealing missions);
  the rates (4 % a game day per house, a quarter of the cheapest house a day for all
  districts, 5 % of the cheapest house per job) and the reward targets per story size;
  whether the free starter house should pay too (it does not).
