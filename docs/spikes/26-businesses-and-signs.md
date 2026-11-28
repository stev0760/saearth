# Spike 26: businesses, name signs, long stairs and the streaming budget

Date: 2026-11-26. Map: Lock Haven (the full test build). Game: stock 1.0 US exe, our ASI
plugin, ModLoader, the slim base archive, the engine's own main.scm. Every in-game
result below was seen in unattended, muted runs through `tools/spikes/shoot.sh` or
`tools/spikes/run_unattended.py`; pictures and logs are in `local/shots/<label>/`,
before/after pairs in `local/shots/compare-26/` (before `m26-before`, after `m26-final`; `scripts/` holds the made-up names in eight scripts from `m26-scripts`, `signs/` real-name boards from `m26-final`). Marked **measured** (from logs and
build output), **seen** (in a picture), **read** (gta-reversed or documentation) or
**inferred** (my reasoning).

The owner's words: "Fast food places are just regular buildings... perhaps we can
figure out a method to generate signs based on the actual locations"; "Some larger
places, like what appear to be warehouses and large dept stores still feel bland";
"Generate a small building for it [a service spot with no building]... cluckin bell
shouldn't just look like a lock haven house. For things like barbers this can be
different... signs for downtown buildings based on the map data so the real business
name gets procedurally generated in a sign"; on high doors: "Most certainly build long
stairs"; on memory: "I'm ok raising the memory limit... we just don't want to crash."

## What was run

Full flag set of the brief (`local/spikes/m26/flags.sh`), plus:

| Label | Build | Shots | What it is |
|---|---|---|---|
| `m26-stress256` | installed s25 build, plugin with the budget setting, `memory_mb=256` | spike 24's stress list (`local/spikes/forest24/stress.shots.txt`) | baseline address space |
| `m26-stress512` | same, 512 MB | same | **timed out at the first picture**; the coordinator reported that another agent opened file dialogs and a browser on the desktop during it, so the game lost focus. Not used |
| `m26-stress512b` | same, 512 MB, no reserve | same | the double sweep at 512 MB |
| `m26-heavy512` | same, 512 MB, reserve 384 | `local/spikes/m26/heavy.shots.txt`: nine ground-following sweeps across the whole core | fills the budget |
| `m26-before` | current code with `--no-business --no-signs --no-long-stairs --streaming-mb 256` | `biz,bizcost` | before pictures and costs |
| `m26-after1` | everything on, `--sign-test-names` | `biz,biztest,shoptour,bizcost` | first look (boards drawn from the back, see below) |
| `m26-after2` | winding fixed | `biz,biztest,bizcost` | signs visible but mirrored; exterior slide bug |
| `m26-after3` | mirror, slide and door fixes | `biz,biztest,bizcost` | the after pictures and costs |
| `m26-scripts` | as after3 | `signs` | each made-up non-Latin name close up |
| `m26-final` | as after3 without `--sign-test-names` | `biz,biztest,signs,bizcost` | the build left installed |
| `m26-heavy384` | the installed final build, 384 MB | `heavy.shots.txt` | fills the default budget |

New shot groups (`tools/spikes/business.py`), cameras from the library's picks and the
map data, so before and after use the same cameras: `biz` (each pick of the business
services from 16 m out on the street side of its door; the fuel site of reports 77/78;
a downtown block at eye height, chosen as the named place with most named places within
60 m; the largest building holding a named shop; three high doors), `biztest` (walk in
and out of the doors of stock exteriors, generated buildings and high doors; walk the
player up three long stairs), `signs` (7 m in front of chosen boards), `bizcost` (the
four standard sweeps).

## 1. Streaming memory

**Built.** The plugin's budget is `[streaming] memory_mb` (and `reserve_mb`) in
`saearth-map.ini`, written by the build from the recipe setting `streaming_memory_mb`
(`saearth.writers.mapsettings.StreamingSettings`, round-trip test; spike flag
`--streaming-mb`). Default 384 MB. Both places that set the budget (game init and the
300-frame re-apply) read it. Every 300 frames the plugin measures the process's
address space (free total, largest free block, private bytes; also logged with each
pool and sweep line) and, while less than `reserve_mb` (384) is free or the largest free
block is under 96 MB, lowers the budget to what is loaded (never below 256 MB, the value
proven in spikes 16 to 25); the switch is logged.

**Measured.** The exe has no large-address flag (PE characteristics 0x10F): 2 GB of
address space for the game, DXVK and every mod.

| Run | Budget | Streaming peak | Address space free (min) | Largest free block (min) | Private (max) | Fault |
|---|---|---|---|---|---|---|
| stress256 (double sweep) | 256 | 254.2 MB | 668 MB | 322 MB | 717 MB | none |
| stress512b (double sweep) | 512 | 254.3 MB | 666 MB | 320 MB | 720 MB | none |
| heavy512 (whole core) | 512 | 511.8 MB | 333 MB | 138 MB | 1028 MB | none |
| after3 (full build, sweeps) | 384 | 315.7 MB | 570 MB | 225 MB | 820 MB | none |
| heavy384 (whole core, the installed final build) | 384 | 384.0 MB | 436 MB | 138 MB | 920 MB | none; guard never fired |

- The standard double sweep never needs more than about 255 MB: at 256 the streamer
  was evicting, at 512 it simply did not need more. Frame rates of the two runs match
  (town 77.8 / 82.7, the other sweeps within 1 %).
- Filling 512 MB (the heavy run) took the process to about 1 GB private and left 333 MB
  of address space, 138 MB in the largest block: each megabyte the streamer keeps cost
  about 1.2 to 1.7 MB of address space here (inferred from the table: DXVK keeps its own
  copies). The guard lowered the budget from 512 to 464 MB in steps and no fault was
  logged, but freed models did not give the address space back (fragmentation), so
  512 MB is too close to the edge for a long session. At 384 MB, filled by the same
  heavy run on the installed final build (signs and all), 436 MB stayed free, above the
  384 MB reserve, so the guard did not need to act. Lowering the budget makes the streamer evict
  models, not crash (inferred from the stock streamer code, read).
- With the large-address flag the exe would have 4 GB on a 64-bit Windows; setting it
  modifies the exe (decision 0006 says it is never modified), so that is the owner's
  question below.

## 2. Service buildings that read as businesses

Rules in `saearth.generate.business`; data in `data/services/stock-fronts.txt` (names and
colours only) and the regional preset's `business` lines; glue in
`tools/spikes/bizfronts.py`.

**a. Stock exteriors.** Read from the install (names only in the repo): every stock
building whose model name or texture dictionary points at a service, with its stock
placement (binary IPLs in `gta3.img`) and the nearest stock door marker of that service
(text IPLs). Standalone ones with a door marker within 30 m: Cluckin' Bell
`cluckinbell1_cn2`, `des_cluckin`; Ammu-Nation `cunts_ammun`, `desn2_ammun`; Well Stacked
Pizza `CE_pizza1` (its lot is 50 x 30 m and never fit). Burger Shot `burger01_LAw` was
tried and dropped: placed, only its roof burger showed (seen in `m26-after2/
biz_burger_shot2`; the building itself must be another model of the LA block). City
Burger Shots, 24/7s, gyms, barbers and tattoo parlours are parts of larger blocks;
no free-standing tattoo or 24/7 exterior with a door marker was found (fuel kiosks
exist without a door). Rule (`place_exteriors`): the stock door marker goes onto the
pick's door, the model turned so the door faces the street; it replaces the pick's
footprint and must keep 0.5 m from every other footprint, 1 m from every carriageway
and stay in the core; models in file order. A first version slid the model up to 6 m
along the street; the shop's door marker stayed at the pick's door, 4 m from the stock
door, and the player could not enter (seen in `m26-after1`: player stood on the model
2.4 m above the marker). Now no slide. The model goes through the stand-in path (copied
from the user's gta3.img into the build folder, new IDE id, ground levelled).

**b. Business fronts.** Every other pick with a `front` line: shopfront glazing on the
street wall whatever the setback, no porch, the service's wall colour and a flat roof
with a parapet for `food` and `store` kinds (a `row` kind such as barber or tattoo keeps
its row's walls), a striped awning in the service colour, and a fascia board with the
stock sign texture from the install (`sign_*` looks in `data/textures/stock-looks.txt`:
Burger Shot, Cluckin' Bell, Well Stacked Pizza, Ammu-Nation, 24/7, Binco, Victim,
ProLaps, ZIP, barber, tattoo), or the service's stock name drawn as text where the stock
game has no sign texture (gym, clothes, cars, bar). The board shrinks to fit between
door height and the top of the shopfront; where it cannot (a low wall) it stands on the
eave.

**c. Generated buildings.** A pick with no building at its site gets a rectangle of the
kind's size (`build=` in the preset) with its front towards the pick's street, kept
clear of footprints and carriageways, setback and slide tried in a fixed order, then
smaller; it gets the business front, its door at the front's middle (the building's
entrance), and later stages find it (`services.PICK_BUILDINGS` in the spike glue). A
door at an entrance now measures the room in front of it straight out of the door
(`restarts.DoorFinder`), which is what gave the 7-Eleven of reports 77/78 its door.
Fuel picks: the stock canopy `cw2_garagecanopy` as a stand-in and two stock pumps
`petrolpumpnew` (stock objects, id from the kept `multiobj.ide`) between the door and
the street where they fit; a fuel pick within 40 m of a 24/7 pick leaves the building to
the 24/7.

Lock Haven, per service kind (**measured**, `m26-after3` build log):

| Service | Picks with a front rule | Stock exterior | Generated front | Generated building |
|---|---|---|---|---|
| Cluckin' Bell | 5 | 2 | 3 | 0 |
| Ammu-Nation | 3 | 1 | 2 (one on a generated building) | 1 |
| Burger Shot | 5 | 0 | 5 (one on a generated building) | 1 |
| Well Stacked Pizza | 4 | 0 (no fit) | 4 | 0 |
| 24/7 | 6 | 0 | 6 (one on a generated building) | 1 |
| Clothes | 6 | 0 | 5 | 0 (1 not drawn) |
| Barber, tattoo, gym | 3, 2, 2 | 0 | 3, 2, 2 | 0 |
| Bar, car dealer | 4, 2 | 0 | 4, 2 | 0 |
| Fuel station | 6 | 0 | 4 (1 not drawn) | 0; canopies with pumps at 2, no room at 4 |

Boards on the eave instead of the wall: 14 of 42. Shop doors: 26 (24 before, both
from the build logs): the generated buildings at Linde Welding (Ammu-Nation) and
Wayback Burgers gained doors (before they had no building and no room for a door); the
7-Eleven had a door marker on the empty lot before and now has it on its building.

Side effects of the door rule change (`_straight_out`, applies to every building with a
mapped entrance; measured by diffing the build logs): the restart points are the same
except one police point 1 m east (-992 to -991); pickups and collectibles written are
the same counts per kind (259, 39 tags, 6 jumps, 10 vehicles).

**Seen** (`compare-26/biz_*`): the Cluckin' Bell and Ammu-Nation stock buildings with
their own signs on Lock Haven lots; Burger Shot, Cluckin' Bell, 24/7 and Ammu-Nation
fronts with the stock signs and awnings; the 7-Eleven lot of reports 77/78 now a flat
building with the 24/7 sign, a green awning and steps to its door; a canopy with two
pumps in front of the Lucky 7 shop; the barber as a house with an awning and the barber
sign. Doors tested (**seen in the log**, `m26-after3` `biztest`): in and out through
the stock Cluckin' Bell (Ruby Tuesday lot) and the stock Ammu-Nation (Tractor Supply),
the generated building at Linde Welding (Ammu-Nation), a generated front (Goodman's
Arms) and the gym at a high door with a long stair; the earlier tour (`m26-after1`)
went in and out of Burger Shot, Cluckin' Bell and a 24/7 through new fronts. Burger
Shot left through its interior door failed in `biztest` (the harness stands the player
in the interior marker straight after arriving; the tour, which walks to the counter
first, left fine).

## 3. Name signs from the map data

Text: `saearth.text` (new). Fonts are the Noto family in bold, bundled in `data/fonts/`
(SIL OFL 1.1, about 1.2 MB: Latin with diacritics, Greek, Cyrillic, Arabic, Hebrew,
Devanagari, Thai). Shaping by HarfBuzz through uharfbuzz 0.57 (Apache-2.0; added to
decision 0002). Glyph outlines from HarfBuzz are filled by our own NumPy scanline code
(4 x 4 samples per pixel), so no FreeType, Pillow or system font is used: same fonts,
text and library versions give the same pixels (tested). Bidi: a simplified rule (run
levels 0/1/2, rule L2 reordering, digits left to right inside right-to-left text); one-
direction names and Arabic or Hebrew with numbers or Latin words come out right;
explicit embeddings, isolates and bracket mirroring are not handled. Chinese, Japanese
and Korean need a font in `SAEARTH_FONTS_EXTRA_DIR` (Noto Sans SC was used for the test,
not bundled: 8.5 MB). A name is NFC-normalised, stripped of control characters, cut at
48 characters, and fitted: full size, shrunk, two lines, or shortened by words then
characters (`signboards.fit_name`); it is only measured and drawn, never interpreted.

Rule (`saearth.generate.signs`, preset `sign` lines): named places in OSM and Overture
that match a `sign match` kind (food, shop, office, civic, health, other) or carry a
business key, not skipped (benches, ATMs, parks, worship, vacant shops), Overture
confidence at least 0.6, inside or within 3 m of a drawn building with a street front,
one per name per building, service picks excluded (they have the business front).
Prominence: big stores and warehouses (at least 1200 m2, retail, commercial or
industrial: a big board up to 12 m), then main streets, then downtown, then the rest.
Caps: 500 a map, 24 board slots a tile. Boards 4 : 1, 3.2 m (less on a narrow front),
style per kind picked by a hash of the place ID (seven plain colour styles in the
preset, no brand colours); on the street wall over the door or in slots along it; 35 %
of downtown boards on buildings of two storeys or more project from the wall at
first-floor height, readable from both sides. Each tile with signs has its own TXD
`saes<tile>` holding one DXT1 atlas (512 wide, up to 1024 tall) whose parent is
`saeground` (IDE `txdp` section; the game's loader replaces commas by spaces and the
streamer loads the parent first, read); the boards are thin boxes in the tile model,
drawn only.

**Measured** (Lock Haven): 355 boards from 445 candidates in 81 tiles (17 big, 64
projecting); by kind civic 70, food 30, health 35, office 89, other 70, shop 61; fit:
full 92, shrunk 195, two lines 68, shortened 0. Left out: 203 not in a building, 131 low
Overture confidence, 90 over the tile cap, 88 in service pick buildings, 86 in buildings
without a street front, 32 duplicates. Cost: 81 atlases, 8.9 Mpixel, 5.94 MB of TXD files
(about 73 KB a tile, streamed with the tile); TXD pool 3691 of 5000 (3610 before);
sign planning 3 to 7 s of build time.

**Seen**: boards on downtown walls with the real names (`m26-final/biz_downtown_a`:
"Pearl's Cafe on Main"); big boards on three large buildings (`m26-final/sign00..02`);
projecting boards seen along the street (`sign03`, `sign04`). The largest store's own
cameras (`biz_bigstore*`, also from 25 m up) show only its long blank side wall: its
board is on the wall facing its street, which these cameras did not see; not
checked further. With
`--sign-test-names` the eight made-up names in Cyrillic, Arabic with digits, Hebrew,
Devanagari, Thai, Chinese, Latin with diacritics and Greek, close up
(`m26-scripts/sign00..07`). The first after build drew every board from the back (a
plain colour: the game shows triangles whose corners run clockwise on screen) and the
second mirrored the text; both fixed and seen right in the third.

## 4. Long stairs at high doors

Rule (`streetscape._long_stair`, preset `street doors long_rise=8`): a door more than
`max_rise` (1.5 m) over the ground in front of it gets a stair from its step down to the
ground at the steepest stair grade, with handrails both sides: straight out where the
run is clear of buildings and carriageways, else a landing 1.4 m out and the stair
turning along the wall either way; then the walk on to the nearest sidewalk, walk or
carriageway. The door's shop marker, where there is one, now stands at the step height
(the player arrives there by the stair).

**Measured**: the same 962 doors as spike 23 (reproduced with `--no-long-stairs`): 925
served (844 straight, 81 turned), 30 higher than 8 m over the ground (the limit), 7 with
no room (straight and both turns blocked). Streetscape triangles 423k to 817k render
(rails 6k to 291k, steps 118k to 220k), collision 140k to 147k.
**Seen**: three long stairs with rails (`biz_highdoor*`); the player walked up all three
from the foot to the door (`stair0..2`, heights in the log rising 2 to 3 m); the gym's
high door was entered and left through its marker at the step.

## Costs (measured)

| | Before (`m26-before`) | After (`m26-after3`) |
|---|---|---|
| Town sweep | 78.7 fps | 79.1 fps (after2 77.8, final 78.6) |
| West to east / south to north / low | 127.5 / 112.8 / 114.8 | 126.6 / 112.8 / 116.6 (final 127.4 / 111.4 / 115.4) |
| Streaming peak (budget) | 255.9 (256) MB | 315.7 (384) MB, final 318.0 |
| Address space, min free | 609 MB | 570 MB, final 567 |
| `saeground.txd` | 6.25 MB | 6.92 MB (14 sign, label and awning textures) |
| Sign TXDs | none | 81 files, 5.94 MB |
| Map folder | 681 MB | 723 MB |
| Build time | 6 min 12 s | 7 min 30 s |
| New model ids | | 3 exteriors + 1 canopy (ids up to 19,843 of 19,999) |
| Placed objects | | 3 exteriors, 2 canopies, 4 pumps |

No thinning was needed. One run each, so differences of 1 to 2 fps are within the
spread seen before.

## Still wrong, not done

- Most stock exteriors do not fit Lock Haven's lots; Burger Shot, 24/7, gym, barber and
  tattoo have no free-standing stock exterior at all, so they are generated fronts.
- Generated buildings on slopes show a walk-out storey under the shop (the 7-Eleven);
  a shop would want its floor at street level and a retaining edge.
- Four of six fuel picks had no room for the canopy beside the street; the canopy and
  pumps are not keep-outs for parked cars and trees yet.
- 14 fascia boards stand on the eave (low walls); 90 name signs fell to the tile cap
  downtown; Overture lists many stale places (131 dropped for low confidence, and some
  shown names are likely stale).
- The long stairs add 291k rail triangles; no frame-rate cost was measured in the
  sweeps, but a cheaper rail (fewer posts) would be easy.
- Burger Shot leaving through the interior door in `biztest` (harness order, see 2).

## Questions for the owner

1. **Large-address flag.** The exe has 2 GB of address space; the budget is 384 MB with a
   guard. Setting the flag (in a copy of the exe in the work copy) would double the
   room but modifies the exe, which decision 0006 rules out. Keep 384 MB, or allow it?
2. **Service picks: stock name or real name?** Picks show the stock chain's sign
   (Burger Shot over the McDonald's pick). Should they also carry the real place's name
   on a second board, or stay purely GTA?
3. **CJK font.** Bundle a Chinese/Japanese/Korean font (8 to 16 MB each, OFL), download
   it at setup, or leave it to the user?
4. **Bidi scope.** Simplified bidi (above) is enough for names in one direction and the
   usual mix; full Unicode bidi needs a library (python-bidi is LGPL in its older
   versions; not checked further) or our own implementation. Enough for now?
