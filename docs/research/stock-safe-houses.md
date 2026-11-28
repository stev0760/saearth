# Stock safe houses: how San Andreas builds them, and what a generated map needs

Research note, 2026-11-26 (night). Topic: buyable houses, the interior behind the door,
the wardrobe, the save point, the garage, the collectible-set rewards, and what a rebuilt
map does to old saves. For the agent that builds the first version.

Nothing here was run in the game (another agent had it). Every claim carries a mark:

- **[M] measured**: parsed from the user's install (read only) with throwaway scripts in
  the scratch folder `scratchpad/research-night2/` (not in the repo): the whole stock
  `main.scm` disassembled with the local research disassembler
  (`local/tools/scm/scmdis.py`, command table `local/tools/sblib/sa.json`), the text IPL
  files under `data/maps` (`enex`, `grge`), `script.img` (the wardrobe script),
  `gta3.img`'s directory, the model files' IDE lines.
- **[R] read**: documentation or reverse-engineered source, file named. The reverse-
  engineered project is `local/reference/gta-reversed` (behaviour described in my own
  words, no code copied). Public modding documentation: GTAMods wiki pages 0517 and 0518.
- **[I] inferred**: my reasoning from [M] and [R]. Needs a game test.

Install measured: `F:\Program Files (x86)\Rockstar Games\GTA San Andreas` (v1.0 US). No
asset bytes, script listings or coordinate tables are copied here; the build reads
positions from the user's install the way spike 20 does (rule 1). Where a number is a
price, an interior id, a count or a command layout it is given, because those are
interop facts.

---

## Part A. Plain-language summary

### What a stock safe house is made of

A safe house in San Andreas is not one thing. It is six small mechanisms that happen to
sit in the same building, and only one of them (the save pickup) is "the save house":

1. **The for-sale sign.** A pickup (a floating "for sale" icon) with a price. The game's
   own code shows "Press the action key to buy this property" and, on the key press with
   enough cash, hands control back to the script. The stock script (not the exe) then
   plays a short camera shot, shows "PROPERTY ACQUIRED"-style text, turns the radar icon
   from "for sale" to "owned", and unlocks the door. The sign, the price text and the
   key handling are exe code; everything after the purchase is main-script code.
2. **The door.** A door marker (`enex` line in an IPL) of the usual kind. The stock houses
   start with their door turned off by script and turn it on at purchase. The marker
   leads into one of 13 stock house interiors in `savehous.ipl` (plus CJ's Ganton house
   and two others). A house interior is a free-standing room: any number of outside doors
   can lead into the same room, the same way spike 20's shop doors do.
3. **The save pickup** (a floppy disk) inside the room. A script thread creates it, waits
   for the player to walk onto it, opens the game's save menu with one command and puts
   the player back at a fixed spot. The saving itself is exe code.
4. **The wardrobe.** A second door marker inside each house (named `CHANGER`) leads to a
   shared changing room (interior 14). A stock streamed script (`WARDROBE`, number 63 in
   the user's table) runs the clothes menu. Our own interior watcher from spike 20 already
   knows how to start such scripts; the wardrobe is one more table entry.
5. **The garage.** A box in the IPL (`grge` section) with a "safe house" type number.
   Each safe-house type owns one fixed set of four stored-car slots in the game.
6. **The rewards.** Finishing a collectible set (all oysters, all horseshoes, all
   snapshots, all tags) makes a main-script thread create four weapon pickups at a fixed
   place, in three cases a house or garage. Plain pickups, easy to copy.

### What it means for a generated map

- **A buyable house is cheap.** One for-sale pickup, one door marker, one radar icon, one
  small script thread, and a few lines for the "bought" moment. Our own main.scm can do
  all of it with about ten commands. No stock script is needed except the wardrobe.
- **The interiors already exist** in the user's install and our empty-world recipe already
  keeps them (spike 20). Several houses can share one interior.
- **The wardrobe and (probably) the garage cost almost nothing extra.** The wardrobe is one
  watcher entry. The garage is an IPL box; two things about it need a game test.
- **Saving is the hard part.** Placing the save pickup and calling the menu is easy and
  small. Loading a save is where a rebuilt map breaks, because the game's save file
  stores the main script's state by byte position and its tables by slot number, and
  nothing checks it against the map being loaded. A save from one build loaded into
  another build will, at best, bring back the old build's pickups, zones and car
  generators, and at worst overwrite the new script's tables and jump into the middle of
  the wrong instruction. A save is only safe against the exact build that made it.
- **A safe rule** (details in Part D): every build gets a fingerprint; saves are kept per
  fingerprint; the game refuses to load a save whose fingerprint differs. Without that
  rule saves must stay off.

### Ranked plan for a first version (details and tests in Part G)

1. **Prove the purchase path in game** (the one step the sources do not show). If the
   exe does not take the money, our thread must.
2. **Buyable house**: for-sale pickup, door off until bought, "asset acquired" text,
   owned radar icon, door on. One interior shared by several houses.
3. **Wardrobe**: one watcher entry for the door name `CHANGER`.
4. **Reward pickups**, with thresholds fixed to our totals (the stock script compares
   with the fixed numbers 50 and 100 and would never fire on a smaller set).
5. **Garage** (a hide-out box), after test of a doorless one.
6. **Save pickup and save menu**, behind the fingerprint rule; ship it off by default
   until the plugin enforces the rule.

---

## Part B. Every part of a stock safe house and who implements it

### B1. The property-for-sale pickup and the purchase

| Piece | Who | Detail |
|---|---|---|
| Pickup record, model, price text, help text | exe | Pickup type 18 (`PICKUP_PROPERTY_FORSALE`) and type 17 (`PICKUP_PROPERTY_LOCKED`, for "cannot buy yet"). Models are found by name: `property_fsale` (model id 1273, txd `icons3`) and `property_locked` (1272, `icons4`). [M] IDE lines; [R] gta-reversed `ModelIndices.cpp`. |
| Creating them | script commands | `0518 CREATE_FORSALE_PROPERTY_PICKUP x y z price "GXTKEY" -> handle` and `0517 CREATE_LOCKED_PROPERTY_PICKUP x y z "GXTKEY" -> handle`. The stock script always passes `PROP_3` ("buy" text) to the for-sale one and `PROP_4` ("cannot buy yet") to the locked one. [M] argument layout from the disassembly; [R] GTAMods 0517/0518. The price is stored in the pickup's ammo field; the on-screen price is price divided by five in the object's cost field (cosmetic). [R] `Pickup.cpp`. |
| Help text and refusal text | exe | While the player stands on it the exe shows the `PROP_3` text with the price filled in. On the action key it shows `PROP_2` (on a mission) or `PROP_1` (not enough cash). [R] `Pickup.cpp` (`Update`, for-sale branch). |
| Taking the money and marking the pickup collected | **unconfirmed** | GTAMods 0518 says: with enough money and the mission flag clear, the money is subtracted and the pickup is picked up. [R] The reverse-engineered `CPickup::Update` that I read has the two refusal messages but **no visible success path** (no money taken, no pickup removed); the function is marked as reversed, so either its decompile is incomplete here or the step lives elsewhere. [M] Nothing in the stock script takes the price: the buy thread `BUY1` only waits on `HAS_PICKUP_BEEN_COLLECTED`, and the shared purchase mission only raises stat 15 (`STAT_PROPERTY_BUDGET`) by the price. So the exe is the likely owner of the money step. **[I] Test 1 below.** |
| The purchase thread | main script | Stock: threads `BUY1`, `BUY2`, `BUY3` (the first three properties) and `BUY_PRO` (a loop over the other 29), each: `WAIT`, `IS_PLAYER_PLAYING`, a "not busy" global is 0, `HAS_PICKUP_BEEN_COLLECTED handle`, then `LOAD_AND_LAUNCH_MISSION_INTERNAL 134`. [M] |
| The "asset acquired" presentation | main script (mission 134, the last mission in the file, script name `BUYPRO1`) | [M] Sets the player's control off and widescreen on, a fixed camera looking at the house, raises stat 15 by the price (`INCREMENT_INT_STAT 15 price`), removes the for-sale blip and adds the owned blip, enables the door, activates the property's garage if it has one, `PLAYER_MADE_PROGRESS`, then prints the big text `BUYPRO` (or `HSUITE` for the hotel suite), plays the mission-passed tune (`PLAY_MISSION_PASSED_TUNE 2`), waits 5 s, gives control back. All of these are single script commands; nothing exe-specific beyond them. |
| Asset income | exe + script | Businesses (not houses) use `04A6 CREATE_PROTECTION_PICKUP x y z cap perDay -> handle` (type 16, model `bigdollar`, id 1274) and `094A UPDATE_PICKUP_MONEY_PER_DAY handle perDay`. Revenue builds up at 1 day per 24 game minutes while the player is more than 10 m away; collected at 10 dollars or more. [M] stock use; [R] `Pickup.cpp`. No stock house pays income. |

Stock prices [M]: 29 properties from 6,000 to 120,000 dollars (steps 6k, 10k, 20k, 30k,
35k, 40k, 50k, 100k, 120k), plus three business assets (50,000, 30,000, 80,000). The
build will want its own price rule; the game does not constrain prices (an integer in the
pickup's ammo field).

### B2. The save pickup (the floppy disk) and what saving requires

[M] from the stock main script, thread `PSAVE1`:

- The save pickup is a plain pickup: `0213 CREATE_PICKUP model type x y z -> handle` with
  model `PICKUPSAVE` (stock passes -43, the 43rd entry of the main script's model name
  table; the game's model id is **1277**, txd `icons4`) and **type 3** (once). Use the
  model id 1277 directly in our script. [M]
- 18 save spots exist in the stock table: 13 in stock interiors (CJ's Ganton house, Madd
  Dogg's mansion, the desert hangar-house, and ten rooms of `savehous.ipl`), 5
  more in exterior buildings unlocked by story progress (the thread's counter starts at 13
  and the story raises it to 18). Each spot has a pickup position, a "put the player here
  after saving" position and a heading. [M]
- The thread's loop: creates all pickups once (only when the story flags say the player is
  free), then each frame tests `HAS_PICKUP_BEEN_COLLECTED` on the 18 handles by array
  index. On a hit: it runs a small routine that sets the "busy" global, turns player control
  off, calls **`03D8 ACTIVATE_SAVE_MENU`** (no arguments), loops on **`03D9
  HAS_SAVE_GAME_FINISHED`** with `WAIT 0`, fades in, restores control; then it removes that
  pickup, **creates it again** at the same place (so it can be used again), `CLEAR_AREA`s
  the "out" spot, `SET_CHAR_COORDINATES` and `SET_CHAR_HEADING` to put the player there. [M]
- The first-use help text key is `SAVE` (shown once by a different thread, on first
  entry to CJ's house: `PRINT_HELP SAVE`). [M]
- What the exe requires. [R] `Pickup.cpp`: the save-game pickup model is one of three
  "non-mission pickups": it is only collected when the player on foot is free to start a
  mission (`CPlayerPed::CanPlayerStartMission`: game state is playing, not co-op, ped in
  control or driving, no physical-response or event-response task, not attacking, and so
  on). The player must be on foot; a car does not collect it. The same function also
  gates door transitions. The save menu itself is exe code (`CGenericGameStorage`).
- What the map must provide: the pickup model files (id 1277 and `icons4.txd`) are in the
  stock `gta3.img` [M] and must survive the slim base archive (see "Models" below).
  Nothing in the map is otherwise required.

### B3. The entrance into a safe-house interior

[M] from the text IPLs (`enex` lines; flags and names from `savehous.ipl`, `int_LA.ipl`,
`int_SF.ipl`, `gen_int5.ipl`, `countn2.ipl`). Format: entrance centre, rotation, size,
exit position and rotation, interior (area code), flags, name, sky colour, peds, time on,
time off.

**How the pairing works** [R] `EntryExit.cpp`, `EntryExitManager.cpp`, [M] the data: an
exterior marker (area 0) with flag **4 (create linked pair)** has the name of an interior;
after loading, the game links it to the first marker with the same name that does not carry
flag 4 (the interior-side marker). At the moment the player uses the exterior marker the
game also points the interior marker's link back at it, so leaving the room brings the
player out at the last exterior door used. Several exterior markers may share one name and
one interior (stock: 8 doors on `SVCUNT`, 6 on `SVLAMD`); this is exactly the mechanism of spike 20's shop doors.

| Interior (marker name) | Interior id (area code) | Where defined [M] | Stock exterior doors | Save spot in it |
|---|---|---|---|---|
| `SVLAMD` | 8 | `savehous.ipl` | 6 | yes |
| `SVLASM` | 11 | `savehous.ipl` | 2 | yes |
| `SVLABIG` | 12 | `savehous.ipl` | 0 (unused by stock) | no |
| `SVVGMD` | 9 | `savehous.ipl` | 1 | yes |
| `SVVGHO1` | 1 | `savehous.ipl` | 2 | yes |
| `SVVGHO2` | 2 | `savehous.ipl` | 2 | yes |
| `SVSFSM` | 6 | `savehous.ipl` | 3 | yes (one) |
| `SVSFMD` | 10 | `savehous.ipl` | 1 | yes |
| `SVSFBG` | 6 | `savehous.ipl` | 3 | yes |
| `SVHOT1` | 5 | `savehous.ipl` | 1 | yes |
| `SVCUNT` | 6 | `savehous.ipl` | 8 | yes |
| `SVGNMT1`, `SVGNMT2` | 9, 10 | `savehous.ipl` | 0 (unused) | no |
| `CARLS` (CJ's Ganton house) | 3 | `int_LA.ipl` | 1 (`LAe2.ipl`, flag 4) | yes (spot 0) |
| `RCPLAY` | 6 | `int_SF.ipl` | 1 (Wang-type asset, flag 4) | no |
| `DESHOUS` (desert hangar-house) | 10 | `countn2.ipl` | 1 | yes |
| `MADDOGS` (Madd Dogg's mansion) | 5 | `int_LA.ipl` | 1 (`LAhills.ipl`, flag 4) | yes |

(The save-spot-to-interior mapping above is by proximity of the decoded save positions to
each interior marker's exit, [M] but a nearest-room match, not a script-stated link.
Several rooms share an id: ids 6, 9 and 10 are used by two or three different rooms each;
the id is the visibility area, not a unique room.)

The marker records for the interior side have flags 0, a sky colour (2, 4 or 12 depending
on the room) and `peds` 0; the exterior side has flags 4, sky 0, peds 2 and time range
0 to 24. [M] The ped count is the number of interior peds the game may spawn; shops use it.
The 15 `CHANGER` markers (14 house closets with flag 4 and one shared changing room, see B4) are in the same files.

The stock script enables and disables a door with `09B4 SET_CLOSEST_ENTRY_EXIT_FLAG x y
radius flag state`, which finds the nearest marker to (x, y) within the radius and sets or
clears one flag. The stock script uses flag **16384 (0x4000, "enable access")** with
radius 10 (5 for one) and the property pickup's own position. [M] `0x4000` is set when the
game builds the marker (unless the marker is a burglary one), so the stock script **turns
every house door off at new game** (29 calls with state 0) and on at purchase (state 1).
[M]+[R]

### B4. The wardrobe

- Marker side [M]: every `savehous.ipl` interior (13 rooms) and CJ's house have a marker
  named **`CHANGER`** with flag 4 (a linked-pair door on the closet). There is one shared
  interior-side `CHANGER` marker (flags 0) in `gen_int5.ipl` with interior id **14**: the
  changing room. Walking through a house's `CHANGER` door leads to that shared room, and
  out again to the house.
- Script side [M]: the stock interior manager thread (`INTMAN`, in the main script) reads
  the name of the door the player used (`094B GET_NAME_OF_ENTRY_EXIT_CHAR_USED`) and the
  area; if the name is `CHANGER` **or** the area is 14 it checks that streamed script 63
  has no instance, `STREAM_SCRIPT 63`, `LOAD_ALL_MODELS_NOW`, waits for `HAS_STREAMED_SCRIPT_LOADED`,
  `START_NEW_STREAMED_SCRIPT 63` (no arguments). The script is `WARDROBE` (12,534 bytes in
  the user's table, position 63). On leaving it marks scripts 63, 64 and 65 not needed.
- The script is self-contained [M]: it requests the animation block `CLOTHES` itself and
  loads its shop (`LOAD_SHOP`, `GET_SHOPPING_EXTRA_INFO` etc.); of the shared low globals it
  reads only the player (8 and 12) and uses 276 to 284 and 616 as its own scratch (written
  before read). So **it starts as-is**, the same way spike 20 starts shop scripts: one
  `ShopEntry` with `names=("CHANGER",)`, `stream=(63,)`, `start=((63, ()),)`, using the
  user's streamed-script table. The wardrobe saves and restores nothing of its own; the
  worn clothes are the player's stored clothes state (exe).
- Needed on the map side: the house interior (it already has the `CHANGER` door) and the
  shared room (`gen_int5.ipl` is kept by the empty-world recipe, per spike 20). [I] Whether
  the watcher's "leave the interior" release works when the player goes house to closet to
  house is a test (the closet is a different interior id 14, not 0).

### B5. The save-house garage

- **IPL record** [M] (`grge` section, 11 fields): lower corner x y z, front direction x y,
  upper corner x y z, flags, **type**, name. Stock: 52 lines in the text IPLs (the pool
  limit is 50, [R] `Garages.h` `MAX_NUM_GARAGES`; the two facts disagree by two, so stay
  well under 50). Types seen [M]: 1 (17 lines, mission/target), 2 (3, bomb shops), 5 (11,
  Pay 'n' Spray), 16, 17, 18, 24 to 32, 33 to 35 (impound), 39 to 42, 44, 45 (hangars).
- **Hide-out (safe house) types** [R] `Garage.cpp` `IsHideOut`: 16 Ganton, 17 Santa Maria,
  18 Rockshore, 24 Fort Carson, 25 Verdant Meadows, 26 Dillimore, 27 Prickle Pine, 28
  Whitewood, 29 Palomino Creek, 30 Redsands West, 31 El Corona, 32 Mulholland, 39 Calton
  Heights, 40 Paradiso, 41 Doherty, 42 Hashbury, 45 abandoned airport hangar. Stock has
  exactly one garage of each. The type number selects the stored-car slot (below).
- **Stored cars** [R] `Garages.h`, `Garage.cpp`: `aCarsInSafeHouse[20][4]`: 20 slots of
  4 cars; the type to slot function (`FindSafeHouseIndexForGarageType`, not reversed in the
  reference; the source comments call its transcription wrong) gives each hide-out type one
  slot (Ganton 0, then 1 to 11, impounds 12 to 14, then 15 to 19). The per-garage limit of
  4 is a constant (`NUM_GARAGE_STORED_CARS`). Each stored car keeps position, model,
  colours, mods (15 slots), handling flags. **Slot is by type, not by garage:** two garages
  of one type would share the 4 slots [I]; so a map has at most **17 car-storing garages**
  (the 16 house types plus the hangar) [I].
- **Door** [R]: a garage finds its door objects by model (`IsModelIndexADoor`: models the
  IDE marks as garage doors) near its box and slides them. The stock door models belong to
  the dropped exterior, so a generated hide-out has to bring a door model or run doorless.
  Spike 20 saw that a **doorless** type-5 box works for Pay 'n' Spray (car must be fully
  inside and still). Whether a doorless hide-out stores and returns cars is untested. [I]
- **Script commands** [M] stock use: `0299 ACTIVATE_GARAGE "name"` (stock houses keep
  their garages inactive until bought, then activate at purchase), `02B9 DEACTIVATE_GARAGE`,
  `CHANGE_GARAGE_TYPE`, `OPEN_GARAGE`, `CLOSE_GARAGE`, `IS_GARAGE_OPEN`. 14 of the 29
  stock properties carry a garage name (activated at purchase). [M]
- Garage records are saved whole (count, boxes, door states, stored cars). [R]

### B6. Collectible-set rewards

[M] thread `COLLS` (main script): every 3 s it reads the totals and, for each set, once
only (a done-flag global), runs the reward:

| Set | Test the stock script makes | Reward (stock) |
|---|---|---|
| 50 oysters | stat 243 equals **50** | stats and global tweaks (lung capacity, girlfriend limits), help text `OYST100`. No pickups. |
| 50 horseshoes | stat 241 equals **50** | four weapon pickups (`032B CREATE_PICKUP_WITH_AMMO`, type 15) at one fixed place outside; help `LUCK100` |
| 50 snapshots | stat 231 equals **50** | four weapon pickups at one garage; help `FOTO100` |
| 100 tags | `08E1 FIND_NUMBER_TAGS_TAGGED` equals **100** | four weapon pickups inside CJ's house; help `TAG_100`; also changes gang weapons |
| everything | progress percentage at least 100 | cash, stats, car generators switched on; help `GAME100` |

- **They are plain pickups**, created with the same 032B command spike 25 already writes.
  No stock reward is a health pickup; I found no health or armour pickup created at a
  safe house by the main script [M] (health and armour pickups in interiors belong to
  missions). The caller's "health pickups at safe houses" has no stock counterpart in the
  script I read.
- **Thresholds are hard-coded** (50 and 100). On a map with fewer collectibles they never
  fire. Our thread must compare each collected count to its total: stats 244 (oysters),
  242 (horseshoes), 232 (snapshots) are the totals, raised by the create commands
  (measured in spike 25). For tags use the number of tags the map placed; `08E1` returns
  either a count or a percentage: with exactly 100 stock tags the stock script cannot tell,
  and I did not find the command implemented in the reference. **[I]** test its return
  value on a map with 39 tags (Lock Haven).
- The reward place is the owner's choice: the stock ones are a house interior, a garage
  and a casino forecourt. A generated map would put them at the player's first owned house
  (or at the spawn), inside or at the door.

### B7. Radar icons

[M] Commands: `02A7 ADD_SPRITE_BLIP_FOR_CONTACT_POINT x y z sprite -> handle` (long
range) and `0570 ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT x y z sprite -> handle`
(shown only near the player on the HUD, always on the pause map), followed by `018B
CHANGE_BLIP_DISPLAY handle 2` (blip only, no map marker). Sprites: **31** for-sale
property, **32** locked (cannot buy yet), **35** owned house (the safe-house icon). The
blip is removed (`0164 REMOVE_BLIP`) and re-added with the other sprite at purchase.
[M] numbers; the sprite names (green / red / house) are from memory and need one look
in game. Radar trace pool: 175 shared by everything (blips, our shop blips). [R]

### B8. What the stock game stores per property in a save

[R] gta-reversed `Pickups.cpp`, `EntryExitManager.cpp`, `Garages.cpp`, `TheScripts.cpp`;
[I] where inferred:

- the for-sale or owned **pickup record** in the 620-slot pickup array (type, position,
  price in the ammo field, model);
- the **door's flags** (the 0x4000 access bit) and its link, by the door's slot in the
  enex pool;
- the **script's globals**: the property positions, prices, blip and pickup handles, the
  "is mine" state, stat 15 (property budget) in the stats block;
- the **garage record** (box, type, door state) and its **stored cars** (by the type's
  slot);
- the **running script threads** (the buy threads and the save thread) at their current
  instruction offset;
- nothing of the interior (it is static map data), nothing of the wardrobe or other
  streamed scripts (they are not saved, they restart when the player walks through the
  door again).

---

## Part C. Models, pools and limits

| Item | Limit | Mark |
|---|---|---|
| Pickups, all kinds together (for-sale, owned, save, weapons, collectibles, health, armour) | 620 (`MAX_NUM_PICKUPS`) | [R] `Pickups.h`. Spike 25: Lock Haven uses 359 plus the house set. |
| Door markers (`enex`) | 400 pool; the empty-world kept 155 stock markers (interior side and others) in spike 20, 187 of 400 with 32 shop doors, so about 200 free | [R] `EntryExitManager.cpp`; [M] spike 20 |
| Garages | 50 (stock text IPL has 52; stay under 50 including Pay 'n' Spray bays) | [R] / [M] |
| Car-storing hide-out garages | 17 usable (16 house types plus the hangar), 4 cars each | [I] from [R] |
| Stored cars slots | 20 slots x 4 cars | [R] |
| Radar traces | 175 | [R] |
| Properties (our own script) | no game limit; practical limit is pickups, doors, blips | [I] |
| Interiors reused by several houses at once | no limit seen: stock has 8 exterior doors on one room (`SVCUNT`) | [M] |
| Interior peds | `peds` field of the exterior marker (stock 2) | [M] |
| Save slots | 8 stock slots (file names `GTASAsf1..8.b`) | [I] from memory of the game; check |

**Models.** [M] `property_fsale.dff`, `property_locked.dff`, `pickupsave.dff`,
`bigdollar.dff`, `health.dff`, `bodyarmour.dff`, `adrenaline.dff`, `clothesp.dff` and the
texture archives `icons1.txd` to `icons8.txd` are in the user's `gta3.img`; their
definitions (ids 1239 to 1277) are in `maps/generic/dynamic.ide`. [I] The slim base
archive (`tools/spikes/baseimg.py`) drops models defined only by the stock exterior IDE
files, so these should survive, but spike 25 only proved the health, armour, bribe,
weapon and collectible models. First test: create one of each (1272, 1273, 1277) and
look.

---

## Part D. What saving depends on

### D1. What a save contains and what a load puts back

[R] gta-reversed `GenericGameStorage.cpp` `GenericSave` lists the blocks in order:
simple variables, **scripts**, pools (peds, objects), **garages**, game logic, **paths**,
**pickups**, restarts, radar, **zones**, gangs, **car generators**, player info, stats,
set pieces, streaming, ped types, **tags**, **IPL store**, shopping, gang wars, **stunt
jumps**, **entry exits**, radio, 3D markers. On load each block is read back and
**nothing checks it against the map being loaded** (no map name, no script hash, no count
check except where the block carries its own count). What matters for us:

| Block | Saved | Load does | Rebuild effect [mark] |
|---|---|---|---|
| Scripts: global variable area | whole area, as a byte count and bytes | writes the bytes back into script space **from offset 0** | If the old area is larger than the new build's, it overwrites the header tables and the start of the code in memory; if smaller, the tail keeps the new defaults. Every global's meaning is by byte offset, so any change in layout scrambles every stored value. [R] `TheScripts.cpp` `Save`/`Load`; effect [I] |
| Scripts: running threads | each non-streamed thread: slot, its state, **instruction pointer as an offset into script space**, return stack | creates the threads and sets each instruction pointer to the saved offset | A new main.scm with different code lengths puts every thread in the middle of another instruction. Crash or garbage. [R]; effect [I] |
| Scripts: start-up code | not saved | **does not run again**; start-up work (pickups, car generators, locks, blips) is never redone | A loaded save brings back the saving build's pickups, door locks and so on from the other blocks, and the new build's start-up is skipped. [R] |
| Scripts: streamed | not saved (external scripts skipped) | not restored | restarted by our watcher on the next door entry. [R] |
| Scripts: other | script brains table, "on a mission" flag, building swaps and hidden objects (by **pool index** of buildings, objects, dummies), blocked vehicle models, attached anim groups | restored by index | A rebuild that reorders the IPL instances hides or swaps other buildings. [R]; [I] |
| Main-script size fields | saved | read and **ignored** | no protection. [R] |
| Pickups | all 620 records (type, model, position, price, flags) and the array of collected handles | restored whole; objects re-created from the records | The old build's pickups (and their old positions) return, whatever the new script created. A script holding a handle in a global finds the slot by index; a new script's handles point at other pickups. [R]; [I] |
| Garages | count, flags, stored cars, **all garage records whole** | restored whole | the old garages (boxes, types, door states, stored cars) replace the new IPL's. [R] |
| Zones | counts and **full arrays** (navigation zones, zone infos, map zones with boxes and names) and visited flags | `Init()` then the saved arrays replace the map's | the old build's zones and place names return. [R] |
| Restart points | counts and points | restored whole | old respawn points. [R] |
| Car generators | script ones (those not from an IPL) whole, by **slot index** | restored whole | old generators return; new ones the script made are gone. [R] |
| Stunt jumps | all records | restored whole | old jumps (spike 25 said the same). [R] |
| Tags | count (written but **not read back**: the load saves the count into the buffer instead of reading it, a known quirk of the game) and one alpha byte per tag **in registration order** | reads one byte per tag the new map has | A different tag count shifts every later block in the file. Inferred: the load fails or corrupts the blocks after tags. Same count in another order puts sprayed states on other tags. [R]; effect [I] |
| Entry exits | the entry-exit stack and, for every marker in the pool, its **slot index, flags and link index** | restored by slot | The door unlocked at purchase is remembered as a flag on slot N; if the IPL order or count changes, slot N is another door. [R]; effect [I] |
| IPL store | one byte per IPL slot (is the dynamic IPL loaded) | by slot | a different IPL list shifts the bytes. [R] |
| Paths | only the number and states of script path-node switches | by index | harmless unless the script used `SWITCH_..._NODES`. [R] |
| Shopping | price modifiers and bought flags | by index | depends on shopping.dat only (stock). [R] |
| Stats | all stats incl. property budget (15), collectible totals (232, 242, 244) | restored | totals from the old map. [R]; [I] |

**Shared save folder.** [I] The game's save slots live in the user's Documents folder (the
stock location); the work copy is a separate game folder but, unless the plugin redirects
it, saves into the same place as the owner's real install. A story save loaded into one of
our maps (main script of the story, different size) hits the scripts block at once; a save
of ours loaded into the stock game does the same the other way round. This needs checking
(`gta_sa.set`, the registry key for the user files folder, and the save file names) and
should be fixed before saves are offered.

### D2. The safe rule

[I] (nothing of this is built; the plugin hooks needed are not tested).

1. **Fingerprint every build.** A hash of the built `main.scm`, the IPL list and order
   (enex, grge, tags, car generators, stunt jumps, pickups: all the things stored by index)
   and the generator version, written to `saearth-map.ini` in the map folder.
2. **Per-fingerprint saves.** The plugin points the game's user-files folder to a folder
   named by the fingerprint (or prefixes the slot file name), so a save only ever meets
   the build that made it. A rebuilt map therefore starts with empty slots. If the plugin
   cannot redirect, show a warning and keep saves off.
3. **Belt and braces: a marker in the save.** Start-up code writes the build hash into a
   reserved global (4 bytes). The plugin, after the scripts block has been loaded (or
   before the script threads are restored) compares that global with the hash in
   `saearth-map.ini`; on a mismatch it refuses the load and shows a message. The check
   must run before the threads are resumed, otherwise a mismatch has already corrupted
   script space.
4. **Edits that do not change the build** (a changed price in the recipe that is only read
   at start-up) still change the fingerprint; the rule is conservative. A "compatible
   change" class can come later if the global layout and code size stay identical (the
   fingerprint then covers code and layout only), but pickups, doors and zones also live
   in the save, so a conservative rule is the only safe one today.
5. **Until the plugin enforces this, the save pickup stays out of default builds.** A
   save point that writes to the owner's slots is a hazard (spike 20 already stops
   unattended tests for this reason).

---

## Part E. Minimum script for our own main.scm

The shop pattern from spike 20 applies: our own main.scm carries the user's streamed-script
table and model-name table (`saearth.scm.stock.read_header`), and our own threads start
stock streamed scripts. Layout of each command below is [M] from the stock script;
the GXT keys must exist in the user's text (they do in stock, `PROP_1` to `PROP_4`, `SAVE`,
`BUYPRO`, `FESZ_CA`; check `BUYPRO` and `HSUITE` wording, or write our own with `PRINT_BIG`
on a key we add via a plugin text file, which is not tried).

### E1. Buyable house (write ourselves; no stock script needed)

At start-up for each house `i`:

1. `09B4 SET_CLOSEST_ENTRY_EXIT_FLAG x y 10.0 16384 0`: turn the door off. (x y: the
   pickup's position. **The door must be the nearest door to that point within 10 m**: a
   placement rule: no other door marker (ours or stock) nearer the house door than that.)
2. `0518 CREATE_FORSALE_PROPERTY_PICKUP x y z price "PROP_3" -> handle` (z of 0.6 m
   above the ground as other pickups; a z of -100 or less means "ground + 0.5").
3. `0570 ADD_SHORT_RANGE_SPRITE_BLIP_FOR_CONTACT_POINT x y z 31 -> blip` and
   `018B CHANGE_BLIP_DISPLAY blip 2`.

One thread per house, or one thread looping over a table:

4. `0001 WAIT 0`, then `00D6 IF` / `0256 IS_PLAYER_PLAYING player` and `0214
   HAS_PICKUP_BEEN_COLLECTED handle`.
5. On true: if the exe did not take the money (Test 1), `0109 ADD_SCORE player -price`
   (checking the player has it first). Then the "asset acquired" moment: camera
   (`015F SET_FIXED_CAMERA_POSITION`, `0160 POINT_CAMERA_AT_POINT`) is optional; the
   minimum is `0623 INCREMENT_INT_STAT 15 price`, `0164 REMOVE_BLIP old`, a new
   `0570 ... sprite 35` blip, `09B4 ... 16384 1` (door on), optional `0299 ACTIVATE_GARAGE
   name`, `00BA PRINT_BIG BUYPRO 5000 2`, `0394 PLAY_MISSION_PASSED_TUNE 2`.
6. Optional second pickup for an "income" asset: `04A6 CREATE_PROTECTION_PICKUP x y z cap
   perDay -> handle`.

Do not start the stock `BUY_PRO` code or mission 134: they index the stock's 32
property arrays by global offsets and run from a switch table that is specific to the
story (and need the story's globals).

### E2. Interior door (data only)

An `enex` line, our own IPL, like the shop doors: entrance on the generated door, exit 2
to 4 m out on the street side (where the player pops out), area code 0, flags 4 (create
linked pair), name = the interior's marker name from the table in B3, sky 0, peds 2, time
0 to 24. The room is the stock one kept by the recipe. **Door marker count**: one per house
(the interior side is shared).

### E3. Wardrobe (stock script, as-is)

`ShopEntry(names=("CHANGER",), stream=(63,), start=((63, ()),))` in the watcher table,
nothing else. The script number 63 and the check "streamed table must be the user's" are
already the spike 20 build's habit. Test that it releases after the closet. [I]

### E4. Save point (write ourselves; the stock `PSAVE1` is bound to the story)

1. `0213 CREATE_PICKUP 1277 3 x y z -> handle` at a spot inside the interior (stock spots
   are about 1 to 4 m from the room's entrance side, in a corner of the main room; the
   build reads the nearest stock save spot of the interior from the user's install and
   uses it).
2. Loop: `HAS_PICKUP_BEEN_COLLECTED handle`; on true: `01B4 SET_PLAYER_CONTROL 0`,
   `03D8 ACTIVATE_SAVE_MENU`, `WAIT 0` until `03D9 HAS_SAVE_GAME_FINISHED`,
   `016A DO_FADE`, `0215 REMOVE_PICKUP handle`, create it again, `0395 CLEAR_AREA`, put the
   player at the "out" spot (`00A1 SET_CHAR_COORDINATES`, `0173 SET_CHAR_HEADING`),
   `01B4 SET_PLAYER_CONTROL 1`.
3. Gate behind the fingerprint rule (D2).

### E5. Reward pickups (write ourselves)

A `COLLS`-like thread: each 3 s read stats 231/232, 241/242, 243/244 (`0652 GET_INT_STAT
id -> var`), tag count (`08E1`), compare to our totals; once per set create four `032B
CREATE_PICKUP_WITH_AMMO model 15 ammo x y z`, using the weapon models and ammo counts
already in `data/pickups/stock-items.txt`; `03E5 PRINT_HELP` on `OYST100`, `LUCK100`,
`FOTO100`, `TAG_100`. The done-flags are globals, which are saved: after a load the
pickups return from the pickup block, not from this thread.

### E6. Garage (data, plus a start-up command)

An IPL `grge` line (already written by `IplGarage`): box, flags 1, **type** one of the
hide-out types of B5 (pick a free one per house, at most 17), name (up to 7 characters). Do
the garage's `ACTIVATE_GARAGE` / `DEACTIVATE_GARAGE` at purchase/start. A door model is
needed for a visible door (the build already supports `door=<MODEL>` in `stock-doors.txt`
for spray garages).

---

## Part F. Known unknowns

- Whether the exe or the script takes the money (B1).
- The return value of `08E1` (count or percent).
- Whether a doorless hide-out stores and restores cars; whether two garages of one type
  share a slot (E6, B5).
- Whether pickup models 1272 to 1277 survive the slim base archive.
- Whether the game is happy with 18+ houses' exterior doors sharing 13 rooms (stock has 8
  doors on one room, so yes up to 8; more is not shown).
- Where the work copy writes its save files, and whether the plugin can redirect them.
- The exact sprite pictures for 31, 32, 35.
- Whether `INTMAN`-style release works for the closet (area 14) round trip.

---

## Part G. Ranked plan, and what must be tested in game first

### Plan

1. **Purchase path** (test 1 below). Decides whether our thread takes the money.
2. **Buyable houses by rule.** Rule for the first version: residential building footprints
   of the generator's "house" class near a street, the nearest door within 10 m of its own
   pickup and farther than 10 m from any other door; at most about 8 per map for the first
   version; price by lot class (the stock range 6,000 to 120,000, a fixed table by
   category, deterministic); interior chosen by round robin of the 13 rooms so several
   houses use the same room; radar icon 31 then 35.
3. **Wardrobe**: table entry.
4. **Reward pickups**: `COLLS`-like thread with our totals; place at the first house.
5. **Garage**: a hide-out box at houses whose lot has a garage-sized free area; limit 17.
6. **Save**: the pickup, the thread and the menu, only with the fingerprint rule.

### Tests, in this order

1. **Purchase path**: with the minimal E1 thread but **no** ADD_SCORE, stand on a for-sale
   pickup with cash above the price and press the action key; watch cash, the pickup and
   the handle (`HAS_PICKUP_BEEN_COLLECTED`). Repeat with less cash (`PROP_1`) and on a
   mission flag (`PROP_2`). Result decides E1 step 5.
2. **Models** 1272, 1273 and 1277 appear and the for-sale text shows the price.
3. **Door off/on**: the `09B4` call with radius 10 on a generated door; the door ignores
   the player until purchase; the marker does not draw while off.
4. **Wardrobe**: house door, interior, `CHANGER` door, menu opens, clothes change, leave;
   watcher releases.
5. **Reward thresholds**: finish a set on a 3-item test map; the reward pickups appear.
6. **Hide-out garage**: doorless box, type 31 (say); drive in, park, leave, come back; are
   cars stored; second garage of same type shares slot?
7. **Save and load** with the fingerprint rule: save in the house, rebuild with a changed
   price, load, expect the plugin to refuse; same build loads and reproduces owned
   houses, doors, stats. Run only against a **separate user-files folder** (the owner's
   slots must not be touched).
