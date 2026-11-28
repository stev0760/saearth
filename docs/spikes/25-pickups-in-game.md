# Spike 25: pickups, collectibles, stunt jumps and hidden vehicles in the game

Date: 2026-11-26. Map: Lock Haven (the full test build). Game: stock 1.0 US exe, our ASI
plugin, ModLoader, the slim base archive, the engine's own main.scm. Every in-game result
below was seen in unattended, muted runs through `tools/spikes/run_unattended.py`
(`shoot.sh`); logs and pictures are in `local/shots/<label>/`, the best pictures copied to
`local/shots/spike25/`. Marked **seen** (in a picture), **measured** (in the plugin's log
of the game's own state), **read** (gta-reversed as documentation, the user's own script
files, decoded read-only with a throwaway script; nothing kept), **inferred** (my
reasoning, not tested).

The owner played 90 minutes and found no collectibles: the pickup layer (359 picks on the
world map) was never written into the game. Now it is.

## Answer in short

| Kind | Written (Lock Haven) | In game |
|---|---|---|
| Weapons (melee, gifts, pistol, shotgun, SMG, thrown, rifle, assault, heavy), parachute | 129 weapons and 4 parachutes, all selected (variants drawn by the stock weights, stock ammo) | **measured**: collected (weapon and ammo in hand or pickup disabled), back after 6 minutes; **seen**: the pickups lying there |
| Body armour | 24 of 24 | **measured**: armour 0 to 100 |
| Police bribe | 25 of 25 | **measured**: wanted level 2 to 1, stat 182 +1 |
| Health, adrenaline | 0 (stock has none; the world map can add them) | **measured** (probe): a health pickup is made; not taken at full health (stock rule) |
| Oyster | 26 of 26 | **measured**: $100, stat 243 +1, "x out of 26" total; **seen** under water |
| Horseshoe | 26 of 26 | **measured**: $100, stat 241 +1, luck +1000 / 26 on the map (and "HORSESHOES 1 OUT OF 2" seen in the probe) |
| Snapshot | 25 of 26 | **measured**: a real photo with the camera (aim and fire): $100, stat 231 +1; **seen**: "SNAPSHOT 1 OUT OF 25" |
| Spray tag | 39 of 52 (13 under bridges have no built wall) | **measured**: sprayed with the spray can, alpha 0 to 255, tags sprayed 0 to 1 of 39; **seen** on the wall before (rival tag) and after (the Grove tag over it) |
| Unique stunt jump | 6 of 36 (19 roof-line crests, 6 without room for a ramp, 5 with no clear flight or landing) | **measured**: a car launched up the ramp armed the jump and landed in the box: found and done, stats 144 and 145 +1, $500; **seen**: the ramp beside the road |
| Hidden vehicles | 10 of 11 (car generators: 450 parked + 10 = 460 of 500) | **measured**: the kart, the Leviathan and the Vortex hovercraft spawned at their spots; **seen** |

Radar and pause map: nothing added. The stock game shows no collectible, pickup or jump
on the radar or the map, and our script creates none (stock behaviour).

## How it is built

The layering of the project: the selection (`saearth.generate.pickup_selection`: the
default layout plus the owner's choices from the override log) stays the world-model
layer. A new writer step turns it into SA files:

- `saearth.generate.pickup_writer.plan_pickup_world` plans every pick on **the build's own
  world** (`BuildWorld`: graded ground, road and walk tops, built water rectangles, the
  extruded footprints and their roof heights, the build's carriageways) and returns what
  each writer needs, the teleport places, and findings for whatever it could not place;
- `saearth.scm.pickups` writes the script part into our main.scm (round-trip tested with
  `read_pickup_script`);
- tags and stunt jump ramps go into `pickups.ipl` (the existing IPL writer, round trip
  tested), hidden vehicles become script car generators (`CREATE_CAR_GENERATOR`, as the
  parked vehicles);
- `data/pickups/stock-items.txt` (names, ids, counts only) says what a pick of each kind
  becomes: model ids, the stock ammo and the stock weights of each weapon class, the eight
  stock tag models with the stock map's own counts as weights, the ramp, the hidden
  vehicle models. Parser `saearth.generate.pickup_items`.

Spike glue: `tools/spikes/pickupglue.py`, wired into `realterrain.py` as `--pickups`
(default `all`; `none`; a list of kind ids; `all,-spray_tag`), plus the shot groups
`pickups` (teleport to each kind's place), `collect` (collect one of each kind as a
player does) and `pickupback` (the same, then wait for a pickup to come back).

### What the stock game does (read, then measured)

The stock INITIAL mission makes the free-roam world once at a new game. Read from the
user's own main.scm (throwaway decode): weapons are `CREATE_PICKUP_WITH_AMMO` (032B) type
15 with an ammo count per weapon (colt 35, desert eagle 30, shotgun 30, sawn-off 25,
combat 50, micro uzi 60, mp5 70, tec-9 50, ak 60, m4 70, rifle 30, sniper 20, rockets 10,
flamethrower 2000, minigun 200, grenades 20, tear gas 10, molotovs 10, satchels 15,
spray can 500, extinguisher 3000, camera 50); melee, gifts, armour, bribes and parachutes
are `CREATE_PICKUP` (0213) type 15 without ammo; snapshots, horseshoes and oysters are
0958 / 0959 / 095A with x y z; stunt jumps are 0814 with fifteen floats and the reward.
Our script uses the same commands with the same layouts, before the player is created
(nothing waits first), so the game's own code collects, counts and pays.

Measured in the probe (run `s25-probe1`, a hand-made main.scm on the runway, then put
back): every create command works; `jumps` shows the 0814 boxes as **centre plus
half-size** (the second triple is a half size, as the stock values 2.5, 2.7, 3.2 had
suggested); **the collectible commands raise the totals** (stats 232, 242, 244 were 1, 2
and 1 before anything was collected, matching what was created); type 15 pickups come
back **6 minutes** after being collected (`regen_in` 357 s, bribes 300 s; gta-reversed
transcribes 36 s and 30 s, a missing zero). The same was seen on the full map: the shovel
taken at the start of run `s25-collect1` was there again 6 minutes later
(`spike25/pickup_back_after_6_min.png`).

### Heights from the built world

A pick lies 0.6 m above what it stands on in the build: the road or walk top where there
is one, else the graded ground (a built surface more than 2 m above the ground is a deck,
not this point's ground); the ground under a bridge for under-deck picks; the deck for
deck picks; the roof top of the built footprint holding a roof pick; the bed of built
water (at least 1 m deep, at most 0.5 m under the level) for oysters; plus the kind's
float (snapshots 3 m). A pick whose surface the build lacks is dropped with a finding
(`pickup_not_written`, with a fix "rule out this spot" through the override log):
nothing is written blind.

### Spray tags

A tag model faces its local -X axis with the origin on the wall (read from its
geometry; **seen**: the tag faces out of the wall, readable, at the planned height). The
writer snaps each tag pick to the nearest wall of a built footprint within 6 m, 2 cm out,
1.6 m above the ground at the wall (the 2 m tag spans 0.6 to 2.6 m), turned to face out,
and needs 1.5 m of open ground in front (not in another building, water or a
carriageway). Model per tag drawn by the stock map's own counts (tag_vagos 25, tag_kilo
18, tag_rollin 13, tag_front 12, tag_temple 11, tag_azteca 11, tag_01 6, tag_seville 4).
The game registers every placed tag model by itself (**read**: `CEntity::SetModelIndexNoCreate`
calls `CTagManager::AddTag`; **measured**: `tags=39` at the start, the count written).

Lock Haven: 39 of 52 written; 13 under-bridge tag picks have no built wall within 6 m
(the bridge abutments are not footprints). The abutment walls of `generate.bridges`
could take them later.

Spraying (run `s25-collect1`): the spray can given, the player stood 1.2 m in front
facing the wall, aim and fire held 8 s through the pad state (`aimfire`): alpha 0 to
255, tagged 0 to 1, the stock "TAG ONE" text. Stat 322 did not change: the exe does not
count tags in a stat (**read**: only the HUD text uses the tag manager's count); in the
stock script stat 322 is set once to 1 by a story thread (decode), so it is a story
flag, not a tag counter. Nothing to keep.

### Snapshots

Snapshots show only through the camera (stock): the pickup is invisible in normal
pictures (**seen**: nothing in the fixed camera picture of a snapshot in the probe). The
camera given, the player at the snapshot's teleport place (on the ground, facing it),
aim and fire held through the pad state: the game took the photo itself
(`CPickups::PictureTaken`), $100 and stat 231 +1 (**measured**), "SNAPSHOT 1 OUT OF 25"
(**seen**). The plugin's `photo` fallback (calling the game's photo check directly) was
not needed.

### Unique stunt jumps

The game arms a jump only for a car in the start box at 20 m/s or more **touching
nothing** (**read**, gta-reversed `CStuntJumpManager::Update`), so the start box must be
in the air past a lip. The scan's flights were on the elevation data; the writer re-flies
every jump on the built world:

1. A take-off the scan found on a road **crest** is kept only when the built road crests
   there too (3% up, 3% down, 8% change over 25 m each side). This is the earlier
   research's worry: the elevation data is a surface model, and downtown "crests" were
   roof lines. Lock Haven: 19 of 36 jump picks were such crests and are dropped with a
   finding.
2. Every jump gets the stock ramp `ramp_bot` (levelxre.ide, kept by the empty-world
   recipe; one slope rising 2.47 m over 5.66 m, 6 m wide, mass 99999 in object.dat),
   placed on the take-off line just off the carriageway (at least 0.5 m clear, ground
   within +0.5 / -1.0 m under it, no building or water between road and ramp): traffic
   keeps its road. 6 picks had no room.
3. The flight is flown from the lip at 20 and 32 m/s; it must clear every built building
   by 1 m, not leave the map, land on dry ground no steeper than 35%, and fly at least
   25 m at 20 m/s. Start box: 3 m past the lip, 1.5 m above it, 3.5 x 3.5 x 2.5 m half
   size. Landing box: from the slow landing minus 8 m to the fast one plus 8 m, 7 m each
   side, from the lowest ground minus 2 m to the highest plus 5 m. Camera: 25 m to the
   side of the slow flight's middle, 6 m above the higher of the ground and the lip, on
   the side without a building. Reward 500 (all stock jumps pay 500; the exe pays $10,000
   for the last one).

**Seen**: the ramp stands beside the road on the grass (`spike25/stunt_jump_ramp.png`).
**Measured** (run `s25-collect1`): a car (model 411) put 35 m before the ramp and
launched at 36 m/s, then left to its own physics, went up the ramp and armed the jump
(`found=1`, stat 144 0 to 1, the slow-motion camera state). It came down 30 m past the
lip, short of the landing box (then planned from the 22 m/s flight minus 6 m), so the
jump was not completed. The landing box now starts from the 20 m/s flight (the slowest
car the game arms) minus 8 m. Run `s25-collect2`, the car launched 25 m before the ramp
at 42 m/s: armed (`found=1`, stat 144 +1), landed inside the box: `done=1`, stat 145
0 to 1, $500 paid (money 200 to 700). The bonus text itself was not caught in a picture
(the picture is taken 9 s later).

### Hidden vehicles and the car generator budget

The game has 500 car generators; the parked vehicles of a Lock Haven build use 450
(`generate.vehicles` / `parking`). The rule: hidden vehicles take what the parked
vehicles leave (500 minus parked); over that, the lowest kinds in the rules file are
dropped with a `pickup_limit` finding and one `pickup_not_written` per vehicle. The parked
vehicles are not trimmed for them (an owner question below). Each needs open ground: no
footprint or water within 4 m (land) or 8 m (aircraft), ground within 1 m over that
square, off the carriageway; a boat goes onto built water at least 1 m deep within 30 m
of its shore pick, at the water level. Always spawned (force spawn), unlocked, model per
pick by weight from the stock special vehicles (Rhino, monster truck, kart, quad,
Bandito, Sandking; Hunter, Hydra, stunt plane, Rustler, Leviathan; Vortex, Squalo,
Jetmax, Sea Sparrow).

Lock Haven: 10 of 11 (one Hunter on uneven ground dropped); car generators 460 of 500
(**measured**: `generators used=460`). **Seen**: a kart, a Leviathan on the airfield
grass, a Vortex on the river.

### Limits

Pickups 620 (pickups and collectibles; Lock Haven 259), tags 150 (39), stunt jumps 256,
car generators 500 (460). Each one exceeded is a `pickup_limit` finding (medium) and the
extra picks are listed one by one; main.scm is also checked against the game's 200,000
byte main script space (Lock Haven: 92,948 bytes).

## Counters and rewards with non-stock totals

Stock totals are 50 snapshots, 50 horseshoes, 50 oysters, 100 tags, 70 jumps. What the
code does with another total:

- **The "x out of y" texts use the game's own totals** (**measured** and **seen**): the
  collectible commands raise stats 232 / 242 / 244, so the text says "out of 26" on Lock
  Haven; tags use the number of registered tags (39); jumps count the jumps made.
- **The exe's own completion rewards fire at the map's total** (**measured** in the probe
  with totals 2 and 1): the last horseshoe paid $100 + $100,000 and luck reached 1000
  (it rises by 1000 / total each); the only oyster paid $100 + $100,000; the only
  snapshot $100 + $100,000. Read: the last stunt jump pays $10,000, all tags show the
  "all tags" text.
- **The stock weapon rewards are story script**, not the exe: the stock main.scm watches
  the collected stats and compares them with the constant 50 (decode: `IS_INT_VAR_EQUAL_TO_
  NUMBER ... 50`), then creates weapon pickups at the Four Dragons casino (horseshoes), the
  Doherty garage (snapshots), sets lung capacity (oysters), and for the tags arms the Grove
  (documented in walkthroughs). Our main.scm does not run that script, so none appears.

Chosen: keep the exe's behaviour (map totals, map-total completion bonus), which is the
closest to stock a map with another count can be; do not imitate the constant 50.
**Proposed rule for the weapon rewards** (not built, owner's call): our script watches
the same stats against the map's total (the stat the game keeps, not 50) and, once a set
is complete, creates the stock reward set (the same weapons, type 15) at the map's
player start, or at a safe house once safe houses exist; the oyster reward sets the same
stats as stock.

## Teleport places (F7 / F6)

One per kind, named `pickup_<kind>`, the easiest pick on open ground, nearest the map
centre: pickup_oyster (on the water above it: dive), pickup_horseshoe, pickup_snapshot (on
the ground facing it; carry a camera), pickup_spray_tag (in front of the wall; carry a
spray can), pickup_stunt_jump (the run-up start facing the ramp; be in a car when you press
F7, it comes along), pickup_police_bribe, pickup_body_armour, pickup_parachute,
pickup_weapon_melee, pickup_weapon_gift, pickup_weapon_pistol, pickup_weapon_shotgun,
pickup_weapon_smg, pickup_weapon_thrown, pickup_weapon_rifle, pickup_weapon_assault,
pickup_weapon_heavy, pickup_vehicle_land, pickup_vehicle_air, pickup_vehicle_boat.

## Stock tables and how the runs were iterated

The pickup writer needs no build-time read of the user's main.scm or script.img: pickups
take the game's numeric model ids (nothing indexes the main script's model table), and
collecting, counting and paying are the exe's own code. So there is no fallback path,
and pickups work with a modded main.scm too. The ammo and weight numbers in
`stock-items.txt` are a committed numbers table from a read-only decode of the stock
script, the same category as `stock-doors.txt` (owner question 2 of spike 20).

Script-only iteration: the probe was one hand-made main.scm swapped into the installed
map (backed up and put back byte for byte). Everything else was a full build (about
6 minutes): placement depends on the built world, so there was no honest shortcut past
the script emission, which the probe had proven.

The numbers above are the installed build's (`s25-final`); the jump speed and landing
change after the first build did not change which picks were written. main.scm is
92,948 bytes of the game's 200,000.

## Harness additions (plugin)

Read-only commands `stats`, `pickups`, `jumps`, `tags`; `give` (a weapon); `aimfire`
(aim and fire through the pad state, as `pad` writes it); `photo` (fallback, unused).
None files a report; the owner's `saearth-reports.txt` and `saearth-reports` folder were
checksummed before the first run and are unchanged.

## Runs

| Run | What | Seen / measured |
|---|---|---|
| `s25-probe1` | hand-made main.scm (the engine's writer) with a colt, armour, bribe, health, 2 horseshoes, an oyster, a snapshot and a jump on the runway; installed main.scm backed up and put back | every command works; totals raised by the create commands; 1 of 2 and completion bonuses; photo by aim and fire; jump boxes centre plus half size; regeneration 6 / 5 minutes |
| `s25-collect1` | full build, `--shots collect` (then with the 6-minute wait) | oyster, snapshot, tag, bribe, armour, parachute, 7 weapon classes collected; jump armed, landed short; three hidden vehicles; the shovel back after 6 minutes; horseshoe and SMG not reached (both under a bridge deck: the harness teleport lands on the deck) |
| `s25-collect2` | full build, landing box from 20 m/s, `--shots collect,shops,respawn` | jump completed; tag sprayed (Grove tag seen); shops as in spike 20 (Ammu-Nation menu with every tier, Burger Shot bought $5000 to $4996), wasted and busted back at the restart points; no fault |
| `s25-final` | the installed build: teleport places of under-deck picks moved beside the deck (`pickup_horseshoe` now stands under the bridge next to it); `--shots pickups,collect` | all 20 teleport places reached with ground found; every kind collected again, now also the horseshoe on the full map ($100, stat 241 +1, luck 38 = 1000 / 26) and the SMG (both walked in under a bridge); jump completed again; no fault |

## Not right yet

- Stunt jumps: few survive (6 of 36 in the first build); 19 were roof-line crests. The
  scan should fly jumps on the graded terrain (planned when map assembly moves into the
  engine), so the layout picks real take-offs and the world map shows what the game gets.
  Until then the world map shows jump picks the game does not have; they are in the
  findings.
- 13 under-bridge spray tags have no built wall (abutments are not footprints).
- Tag picks are still all "easy" (the scan's grading).
- The ramp is a single slope (no sides, no back): it looks like a plank on the grass.
- A car put on the run-up by the harness is not a player at full throttle; whether a
  player reaches each landing box is untested beyond the one jump.
- Saves: pickups, collectibles, jumps, tags and script car generators are in the save.
  A save from another build of the map brings back the old ones, and a different tag
  count misaligns the save (research note). Start a new game per build.

## Owner questions

1. Weapon rewards for completed sets: build the proposed rule (stock reward set at the
   player start until safe houses exist)?
2. Car generators: hidden vehicles take only what the 450 parked vehicles leave (50).
   Should hidden vehicles come first and the parked vehicles give way on a denser map?
3. Stunt jumps: until the scan flies on the built ground, should the build replace a
   dropped jump with the next best candidate (more jumps, but the world map would not
   show them), or keep the world map and the game identical (fewer jumps)?
