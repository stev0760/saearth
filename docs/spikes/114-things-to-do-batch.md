# Spike 114: shop variety, machines, food carts, the globals move and the follow-up fixes

Date: 2026-12-26. Engine: branch `story-review` (generator 41, unreleased, not pushed).
The owner, away from the keyboard and not to be asked: "just build ... I want things
built that were already planned and documented". The items are steps 2, 3 (first half)
and 6 of PLAN's "Order of work proposed for the next sessions", the open list of
2026-12-12, and the defects the reviews of spike 113 found and left.

**Nothing here was run in game, in the desktop app or in a browser, and no map was
built.** Every item below is built and unit-tested only. On the merged branch `python
tools/dev.py check` passed: 2,926 tests, 16 skipped, ruff and mypy clean, the Rust
checks skipped (no cargo). Stock script facts were read from the owner's own game files
through the readers; nothing from the game is in the repo.

## Built

- **Shop variety (TD-6 to TD-9).** Each barber, tattoo parlor, Ammu-Nation and gym pick
  that gets an entrance takes one of the stock rooms (three barbers, three tattoo
  parlors, five Ammu-Nations, three gyms): `data/services/stock-doors.txt`,
  `generate/shop_doors.py` (`spread_variants`). A hand choice wins (`variant` on
  `choose_service_spot` and `add_service_spot`; CLI `services choose|add --variant`).
- **Machines and carts (TD-12, TD-5, TD-13).** The stock object brains for vending
  machines, food carts and the four gym machines are registered at start-up
  (`scm/brains.py`, `data/services/stock-brains.txt`). Food carts are a kit rule
  (`carts`, `data/kit/stock-carts.txt`): beside a path in a park of 4,000 m2 or more, and
  on a busy shopping street; at most 20 a map; removable with `remove_kit_item`. The
  tool's handles moved off the globals the gym brains write: player group 16 to 44,
  blip 24 to 32, pickup 28 to 40.
- **The economy block (TD-3)** moved from 41000..41552 to 28000..28552, off the stock
  mod-shop script's range. `docs/research/script-globals.md` is the map of every range;
  `engine/tests/test_script_globals.py` fails on any overlap with another block of ours
  or with a stock script the tool runs or plans to run.
- **Follow-up fixes from spike 113.** `fail: vehicle_destroyed` fires (it never did);
  a board job's reward plus objective pay meets the pay rule; the money view counts what
  the last build compiled and says when it is an estimate; the work counter counts
  finished jobs; a launcher sets the mission flag before its one-frame wait;
  `edit_mission` changes a reward part by part in every front door; the save index
  records where its build's save keeps progress (`read`) and the New Game territory
  (`start_zones`), so a save of another layout gives cash only with a reason and only
  territory changed in play moves; `check_build` says when a snapshot no longer fits;
  territory counts leave out empty boxes.
- **From the 2026-12-12 list.** One business spelled two ways in two sources gets one
  name board; the service scan finds doors with the build's finder on the last build's
  fronts (`doorfronts.json`), else says it is an estimate; safe houses, garage bays and
  stock spray sets use the decided fronts; a slipway into water the build leaves out is
  a road again; a custom model's floor is given in the exported ground's heights by the
  build and the check; `export_ground_model` takes a building id with a margin.
- **Pool guard.** Thinned files keep LF on every platform.

## Defaults taken, and the owner's rulings

Ruled by the owner on 2026-12-26, the same evening: item 1, the spread by distance,
"reasonable" (plan question 1 is answered). Items 2 to 5 were not put to him and stay
open.

1. The spread is `distance` (plan question 1): the pick nearest the map's center gets
   the base room, the farthest the next. `district` and `rotation` are built; the choice
   is one word on the `spread` line of `stock-doors.txt`.
2. AMMUN4 is last in its list (no street door in the stock map); the tattoo base stays
   TATTOO.
3. With `vehicle_destroyed` set, a chase is passed only by killing the driver.
4. Forecourts keep the old door finder: with the decided fronts two of 89 would lose
   their forecourt.
5. The pool guard still thins gravestones first (York loses 438 of 1,377; the costs of
   four other orders are in the agent's table, kept in this branch's history).

## Found, not fixed

- The tool's script walker stopped on all 79 stock streamed scripts (CARMOD1 at command
  0A0F), so the verification note's section 1.5 was wrong that it can find the mod-shop
  script's points. In work the same day.
- The safe-house block 42000..43184 sits on the stock cranes', impound's and valet's
  globals: harmless until one of them is lifted (TD-19).
- Kit markers list objects the pool guard thinned (York: 1,377 gravestones listed, 939
  in game), so `remove_kit_item` shows them.
- The scan has no drawn door bays; `scan_story_places` still uses street fronts; a
  spread pick shows `variant: null` before a build; a hand variant can only be cleared
  with the whole choice.

## What a build of this branch changes

Every map's script (handles, registrations, the economy block, the launch flag); door
markers on any map with two or more picks of a spread service; kit placements where
carts fit; 5 to 17 name boards a map; one new report file; two safe houses and one spray
set over the six stored worlds counted. All inside generator 41, which no one has built
or released. Work variants change when made again.

## Added the same evening: gyms and the script reader

- **Gyms (TD-4).** The three stock fighting-style missions and our copy of the stock gym
  thread are carried from the user's own script at build time, for the rooms a map's gym
  doors lead into (`scm/gyms.py`, `build/glue/gyms.py`). Stock muscle checks and trainer
  fights are kept. Unlike stock: gyms are open from the start, and their doors are not
  switched off during other missions. The gym cap is three a map (owner, 2026-12-26:
  "yes raise the gym cap to three"), so a map with three gyms offers all three styles. A
  learned style is not carried by a progress transfer.
- **The script reader (before any mod garage).** The walker reads every stock script of
  the user's install: 78 of 79 streamed scripts (the last holds no code), the main part
  and all 135 mission blocks; before, none, the main part not, and 5. `scm/reader.py`
  gives a script's globals and float operands by offset; a test recomputes the stock
  global ranges from the files. `docs/research/mod-shop-script.md` is the plan for a
  patched mod-shop copy, not built: plan question 3 is the owner's. Eight stock scripts
  (casino games, basketball, dance, lowrider) jump into the stock main part, so they
  cannot simply be started under our script.
- The opcode table carries each command's name from the Sanny Builder library, which
  has no licence file. Counts are interop facts; whether the 1,134 names stay is the
  owner's call.
- To see in game: in each gym room, the trainer's offer, the refusal on low muscle, the
  style learned and used outside, a machine during the mission, leaving mid-fight, no
  second progress point, save and reload.

## To see in game

- A haircut at each of three barbers: another worker, room and style list at each. Both
  tattoo rooms. AMMUN2's clerk behind the counter and a purchase. GYM2 loads and exits.
- A can from a street machine ($1, health, a can in hand; no crash with the can model
  not loaded). Each gym machine in GYM1. A cart in a park: a vendor appears, food sells.
- House income, the district pickup, the job board and betting after the globals move;
  save and reload.
- No double launch at the board; the lifted vehicle jobs start as before.
- The picks that moved (the build log names them); a slipway and its boat; two boards
  gone where they doubled.
