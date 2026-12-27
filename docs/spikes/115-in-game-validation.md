# Spike 115: in-game validation of spikes 113 and 114, mod garages, and the fixes it led to

Date: 2026-12-26. Engine: branch `story-review` (generator 41, unreleased, not pushed).
The owner, away from the PC: "validation testing is approved". Test place: Lock Haven
(`docs/test-places.md`), Story setup, a freshly generated 14-mission story, 12 board
jobs.

## How it was run

- Three full builds, each from a frozen worktree of the code into a private library,
  never the dev library: at `3235c25` (the work of spikes 113 and 114 plus the gym cap
  of three), at `22d87f3` (mod garages added) and at `5a8a755` (every fix below).
- Each build was installed in the test game copy only and run through
  `tools/spikes/run_unattended.py` (muted; every log says `audio muted`), one run at a
  time: 13 runs on the first build, 5 on the second, 18 on the third. No run faulted.
- The harness drives the game with scripted teleports, key presses and reads of script
  globals, threads, stats and money. Its limits shaped what could be shown: `pad` does
  not reach the scripts' button tests, and it cannot press a mouse button. For the last
  run the fire key was mapped to J in the test copy's settings (restored afterwards).
- Notes, shot lists and pictures are in the untracked `local/` tree.

"Seen" below means seen in game in one of these runs. Everything else says so.

## New since spike 114 (built, then seen in game on the third build)

- **Mod garages (TD-1).** The owner: "yes do the mod garage patch ... mod garage and pay
  n spray can more or less take the same businesses. remember there are multiple types
  of mod garages". Three kinds as variants of `mod_garage`: TransFender, Loco Low Co,
  Wheel Arch Angels. The mod-shop script is read from the user's own game files at
  build time, 42 float values are replaced in place, and the copy is carried inside the
  generated main script with its jumps made absolute. A thread of ours (`SAEMODS`)
  starts it when a mod garage door opens.
  - First tried as a loose patched script file in the map folder: the game ignored it
    and ran the stock one (second build, seen). Carrying it in the main script fixed
    that (third build, seen).
  - Seen at all three sites: the wrong car leaves the door shut, the right car opens
    it, the marker stands on our trigger point, and the shop starts there. A color was
    bought at TransFender (20000 to 19850) and a paint job at Loco Low Co. The car
    comes back at the trigger point on the report's heading (TransFender, Loco Low Co;
    the Wheel Arch Angels exit was spoiled by the test's own car move).
  - Seen: a car held still on a stock mod-shop point with the copy running starts
    nothing.
- **Garage signs.** The owner asked whether mod garages "have correct branding and also
  show the business name". They did not (second build, seen). Now every drive-in garage
  shows the stock sign of its service from the game's own textures and the business's
  name board. Seen: TransFender and Wheel Arch Angels signs read correctly, nothing
  floats or is buried, stock Pay 'n' Spray sheds keep their own painted sign. The game
  has no Loco Low Co sign texture, so that kind shows the business name only.
- **Gym cap** raised to three a map (owner's ruling). Lock Haven still gets two: the
  target scales with the map.

## Results for the work of spikes 113 and 114

| Item | Result |
|---|---|
| Game runs, all tool threads present, new-game values stock | Seen |
| Seven shop rooms (two Ammu-Nations, three barbers, two tattoo parlors) load their own interior and script | Seen |
| Vending machine and food cart take money; the cart raises health | Seen |
| Objective cash paid once at the pass, nothing on death and retry | Seen (+3200 once) |
| Job board launches one job per visit | Seen |
| Pay 'n' Spray resprays and clears the wanted level | Seen |
| Safe-house doors face their decided fronts | Seen |
| Fighting-style instructor present in both gym rooms, lesson starts | Seen; a lesson was not fought to the end (no fight input) |
| Bike workout | Seen: stamina 100 to 112 |
| Bench press | Seen on the third build: reps 3 to 12, muscle 300 to 348 |
| Parachute | Seen: pickup gives it, the stock script starts, the canopy opens on fire, CJ lands alive, the script ends |
| Language global | Seen: reads 0, a wrong value is rewritten within a second |

## Defects found in game and fixed

Each was fixed with a general rule and a test, rebuilt, and seen fixed on the third
build unless it says otherwise.

1. **A mission pickup buried under a door step.** Mission points took their height from
   terrain and roads only. Now every mission and board-job point is settled on the
   surface the player stands on and moved off stairs and solids (within 10 m), or named
   in the build log. Seen: the package stands beside the stair and was collected on
   foot.
2. **Mission packages half sunk in the ground** (the owner had noticed this too). They
   were created with their center at ground height; they now get the 0.6 m lift other
   pickups have. Seen.
3. **Two shops sharing one door**, so one could not be entered. Entrances are now
   claimed one at a time with a minimum gap; the loser is replaced by the next
   candidate. Seen: both rooms are reached through their own doors.
4. **CJ can never eat again after throwing up** (owner's report from an earlier play).
   The stock main script clears the meal count after three game hours; ours had no such
   housekeeping. Seen: the twelfth meal is refused, still locked at 134 s, cleared by
   204 s, and a meal can be bought again.
5. **The parachute never opened; the group photo did nothing.** Both are stock scripts
   the stock main script starts; ours now starts them the same way, with the parachute's
   tuning values read from the user's game files. Parachute seen; the camera was not
   tested.
6. **Gym machines stuck after a death or arrest on one.** The stock machines leave
   their in-use flags set when the player is taken off them. A guard thread clears them.
   Seen after a death at three points of the bench script and an arrest: no leftover
   threads, flags clear, control back, one of each machine script in the next room.
7. **Shop scripts never told the game's language.** Seen fixed.
8. **The loose mod-shop script file was ignored** (above). Seen fixed.

Also learned: the stock bench and bike menus close when Enter is held for more than 20
frames. With the frame limiter off a player should tap Enter, not hold it. This is stock
behavior, not ours.

## After the last run

- **A garage's name board sat behind its raised door** (third build, seen: at a Pay 'n'
  Spray bay, whose door is up whenever the bay is idle, only a strip of the board
  showed). The board is now placed clear of everything the door covers along its
  travel, measured from the door's own box: above it, else beside the opening, else
  left out with a reason. A bay the tool builds with no room for that is built taller
  (0.65 m with the usual bay door, at most 1 m); roof, front wall and stock sign go up
  together. A fourth build at `2ffe38c` (version 0.10.0) and one more muted run: seen at
  all four bays, the whole board shows between the door and the stock sign with the
  door up and with it shut; the TransFender door still opens for the right car in the
  taller bay and the shop starts (40328 reads 3). From closer than about 5 m the open
  door's canopy hides part of the board; that follows from the door's shape.
- **The mod-shop copy seemed not to end after a visit** (its running flag read 1 at
  every sample, also far from the garage). Read from the script afterwards: it does end
  once the visit is over and the car has left the garage, and our thread starts a fresh
  copy in the same frame because the door is still open, as the stock main script does.
  It also ends on death or arrest. Nothing in its idle loop ends it. No failure path
  was found, the flag and the thread cannot disagree in a save (now tested on the
  compiled script), and the records were corrected
  (`docs/research/mod-shop-script.md`, "When it ends"). Not tested in game: save and
  load.

## Found, not fixed

- Related business names still get several boards on one building.
- A Loco Low Co bay reads as a plain garage of its business: no stock sign exists for
  it. The choice of what to show is the owner's (PLAN, open questions).
- The Loco Low Co door model is shorter than the opening it stands in.
- Mod-garage kinds are assigned before placement, so a kind can land on a poor site.
- The wardrobe needs a stock flag set before it offers the first clothes shop's stock.
- The stock gym daily cap locks at the turn of a game year; ours copies that.
- One parachute pickup's in-game height (149 m) differs from the height the pickup
  selection reports (281 m): two height references.
- `services selection` shows no variant for a spread pick.
- The harness: `pad` does not reach script button tests; no mouse buttons.

## Not tested in game

- Save and load, in particular with the mod-shop copy running.
- A full mission played to the end by hand; a board job's delivery.
- A second TransFender on one map; a non-English game.
- The treadmill; bench reps in the second gym room; all machines of one room in one
  visit after a death.
- Steering the parachute; the group photo.
- The desktop app's click paths listed in spike 113.
