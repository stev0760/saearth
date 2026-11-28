# Spike 61: the four side jobs and the two story missions in game

Date: 2026-11-28, about 03:00 to 04:30. Build `local/spikes/q60/q60a` (Lock Haven,
`--side-jobs firefighter,vigilante,paramedic,taxi,missions`, fingerprint
`a48272aee9836ec0`; docs/spikes/58 and 60). Shot lists: the mission agent's in
`local/spikes/q60/`, extended copies in `local/hold-53/runs/q60-*.shots.txt`. Pictures and
logs `local/shots/q60-*`.

Every launch ran muted through `tools/spikes/run_unattended.py`, with no `gta_sa.exe`
running before it and without the `report` or `ahead` commands. SilentPatch 1.1 build 34.1
was loaded.

Words used:

- **seen**: in a picture or the runtime log;
- **inferred**: my reading, not checked.

## Set-up

- q60a was installed by hand as the spike folder `saearth-spike-q60a`, in the same steps
  as `workcopy spike` (that command only takes a folder directly under `local/spikes/`):
  - Rural Test (active before) switched off;
  - the folder copied in;
  - its `saearth-map.ini` and `saearth-places.txt` put beside the exe.
- Afterwards Rural Test was switched on again, which removes the spike folder. Its
  `saearth-map.ini` has the md5 it had before.
- The marker file a run wrote in `saearth-saves/lock-haven-pa/a48272aee9836ec0/` was moved
  to `local/hold-53/test-saves/`. No save was made.
- Plugin: the committed one plus four new test-only commands (below). Final build
  `2661432c`, installed and in `plugin/build`. All runs had 0 FAULT.

## New test-only plugin commands (`plugin/src/main.cpp`, README)

The game's radar blips stand in for a player's eyes on the job targets.

- **`blips <name> <r>`**: logs every blip within r m: type (1 car, 2 char, 4 coord,
  5 contact), sprite, colour, position, and a dead ped.
- **`toblip <name> <dist> [any|car|char|coord]`**:
  - puts the player's vehicle dist m from the nearest car, char or plain coord blip,
    facing it;
  - a plain coord blip is sprite 0, a job's target; map icons are skipped;
  - the vehicle goes on the ground found 3 m above the target, so it does not land on a
    roof;
  - dist 0 puts it on the blip.
- **`killblip <name> <r>`**: a pistol hit from the player on every blipped ped, and on
  everyone in a blipped car, within r m.
  - It is a damage event made by the game's own function, so the kill counts as the
    player's.
  - A head explosion (my first try) killed the suspect, but vigilante did not count it.
- **`loadblip <name> <r>`**: the nearest blipped ped on foot within r m gets into the
  player's vehicle as a passenger.

**Harness note:** `pad 19` does not start a job (spike 53); the lists use `key 2 600`.

## Results

### Start heading (seen)

- At a new game the player stands at the starter house exit with heading 152, the starter house's
  151.9 rounded.
- The picture (`q60-last_orders/start_blips.png`, 3 s in) shows CJ facing the street:
  road, kerb and pavement ahead, houses across it.
- **Pass.**
- Also on screen: the stock help text "Respect - Lost. You can now only run a six man
  gang!". It comes from the stock script's stat checks at a new game, not from this
  build's jobs (inferred).

### Vigilante (police car 596), `q60-vigilante`

| Check | Seen |
|---|---|
| mission loads | after `key 2`: flag 1636 = 1, current 2, last 2, launches 1, slot +4 = 1; no crash |
| suspect with a blip on our roads | level 1: one suspect **on foot** (char blip, red) on a street, 264 to 643 m from the start. No car blip at level 1 |
| a kill counts, pays, advances | `toblip ... char` 15 m off, `killblip`: 1 killed; **KILLS 1, LEVEL 2, money 1,000 to 1,050**, timer 04:04 (`cop_after.png`); a new red blip for level 2 |
| leaving the car | stock behaviour: "You have 43 seconds to return to a police vehicle before the mission ends." (`left.png`); flag still 1 after 16 s; **after 66 s: flag 0, current -1** |
| death during the job | started again (flag 1, launches 2), `kill`: **flag 0, current -1** after the respawn |

**Pass.** The first try counted no kill: the head-explosion kill is not the player's (see
`killblip`).

### Paramedic (ambulance 416), `q60-paramedic`

| Check | Seen |
|---|---|
| mission loads | flag 1, current 3, slot running 1; no crash |
| patient on our pavement with a blip | one patient (char blip) at (562.5, -149.6, 40.3), 373 m away; the ambulance was put 4 m from them |
| load | `loadblip`: the patient in the ambulance; the job then set a coord blip at **(496.5, -70.8, 42.6), our hospital pick** (the block's second drop-off) |
| drop-off reachable, delivery pays | `toblip ... coord 0` put the ambulance on it: a street beside the hospital building (`medic_dropped.png`). **Money 1,000 to 1,050, LEVEL 2, SEATS FREE 3**, two new patients |
| leaving the vehicle | **ends at once**: flag 0, current -1 after 4 s (still 0 after 60 s) |
| death during the job | flag 1 before, 0 after, current -1 |

**Pass.** "Reachable" is shown only as the drop-off being on a drivable street: the
ambulance was placed there, not driven.

### Taxi (taxi 420), `q60-taxi`

| Check | Seen |
|---|---|
| mission loads | flag 1, current 4, slot "started" (+20) 1; no crash |
| a fare appears | a hailing ped with a blip, 16 to 46 m from the start |
| destination text names our district | **"Take me to Lock Haven Memorial Park."** (`taxi_text.png`) with a coord blip at (2849.0, 61.1, 39.3), 2.7 km away; the zone there is **"Lock Haven Memorial Park"** (zone name logged on arrival) |
| delivering pays | `toblip ... coord 0`: **money 1,000 to 1,179** (fare and tip); slot +16 and +36 went from 0 to 1 |
| leaving the vehicle | **ends at once**: flag 0, current -1, slot +20 back to 0 |
| death during the job | flag 1 before, 0 after |

**Pass.**

- The first try put the taxi on a roof: `toblip` looked for ground from 30 m above the
  target. That is now 3 m.
- The first try also picked a shop icon as the drop-off: `toblip coord` now takes only
  sprite-0 blips.

### Story mission "Last Orders" (registry 64), `q60-last_orders`, `q60-lo-again`, `q60-lo-timeout`

| Check | Seen |
|---|---|
| start at the bar marker | flag 1, current 64 |
| collect, then text and timer | at Hangar 9: "Get the crate to Clinton Lanes before the clock runs out." and the timer "LAST ORDERS 04:51" (`q60-story-fail/lo_collected.png`) |
| deliver in time | at Clinton Lanes: **passed flag 26176 = 1, flag 0, current -1, money 1,000 to 1,750** (+$750) |
| marker after passing | back on the marker 8 s: **flag stays 0**, current -1: it does not start again |
| fail: time-out | flag 1 at 300 s and at 315 s after the collect; **flag 0, current -1, passed 0 by 345 s** |
| fail: death | started (flag 1), `kill`: **flag 0, current -1, passed 0** |

The marker is not a radar blip. `blips`, which lists contact points too, shows none at
(561.6, -186.8) before or after; the other contact icons are the shops. So "the marker is
gone" was tested by standing on it, not by looking for a blip.

**About the time-out (inferred):** the clock showed 04:51 at the collect, so it ran out
about 291 s later, but the mission ended between 315 and 345 s.
- From about 4 minutes in, the pictures show no HUD and a camera away from the player.
  That is the game's idle camera, because the player stood still that long; the timer was
  not visible.
- Whether the idle camera delays the time-out or the fail sequence just takes that long
  was not settled. It needs one run with the player moving, to see the timer reach 0.
- **Fail by time-out works; its timing is not proven.**

### Story mission "Hot Goods" (registry 65), `q60-hot_goods`

| Check | Seen |
|---|---|
| start at its marker | flag 1, current 65 |
| collect gives two stars | at Four Star Storage: **wanted 2** |
| losing the wanted level passes | `wanted 0`: **passed flag 26180 = 1, flag 0, current -1, money 1,000 to 1,500** (+$500) |
| fail: death | started (flag 1), `kill`: **flag 0, current -1, passed 0** |

**Pass.**

## Owner's files and the work copy afterwards

- No `gta_sa.exe` running.
- Rural Test active, the other four maps installed and switched off, no spike folder.
- Plugin `2661432c` in the work copy and in `plugin/build`.
- No harness files: the `saearth-shots` folder was moved to
  `local/hold-53/harness-shots-leftover-5`.
- Unchanged:
  - `saearth-reports.txt` (140 lines) and its folder;
  - every save (md5 listing);
  - `saearth-user/gta_sa.set` (put back with its time);
  - Documents (listing identical).

## Files

- `plugin/src/main.cpp`: `blips`, `toblip`, `killblip`, `loadblip`.
- `plugin/README.md`: those commands.
- This note.
- Shot lists in `local/hold-53/runs/q60-*.shots.txt`.
- No engine code changed.
