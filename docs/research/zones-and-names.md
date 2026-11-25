# Zones, place names and population types

Date: 2026-11-24. Sources, marked per statement:

- **[S]** read from the owner's PC 1.0 install (read only; nothing copied into the repo):
  `data/info.zon`, `data/map.zon`, `data/gta.dat`, `data/popcycle.dat`, `data/pedgrp.dat`,
  `data/cargrp.dat`, `data/maps/cull.ipl`, `data/script/main.scm`, `text/*.gxt`.
- **[R]** gta-reversed source (github.com/gta-reversed/gta-reversed): `TheZones.cpp`,
  `Zone.h`, `ZoneInfo.h`, `FileLoader.cpp`, `PlaceName.cpp`, `Hud.cpp`, `PopCycle.cpp/.h`,
  `Population.cpp`, `Weather.cpp`, `Streaming.cpp`, `CullZones.cpp/.h`, `Text.cpp`,
  `Scripts/Commands/ZoneCommands.cpp`, `GameCommands.cpp`, `GameLogic.cpp`.
- **[M]** ModLoader 0.3.10 docs in `local/tools/modloader/v0.3.10/modloader/.data/` and
  the upstream source (github.com/thelink2012/modloader: `src/plugins/gta3/std.text/
  text.cpp`, `src/shared/fxt_parser/fxt.hpp`, `fxt_parser.hpp`), plus the work copy's
  `modloader.log`.
- **[O]** Sanny Builder's SA opcode library (`sannybuilder/library`, `sa/sa.json`).

Nothing here was tested in game. Code: `engine/src/saearth/fetch/places.py`,
`generate/zones.py`, `writers/zon.py`, `writers/gxt.py`, `scm/minimal.py`
(`zone_population`). Tests: `test_places_fetch.py`, `test_zones_generate.py`,
`test_writers_zon.py`, `test_writers_gxt.py`, `test_scm_zones.py`, `test_zones_network.py`.

## 1. Zone files

`gta.dat` loads both as IPL files, map.zon first ("have to load map.zon before any of
the IPLs") [S]: `IPL DATA\MAP.ZON`, then `IPL DATA\INFO.ZON`. One `zone` section, one
line per box, read by `CFileLoader::LoadZone` with
`"%s %d %f %f %f %f %f %f %d %s"` after commas become spaces [R]:

    LABEL, TYPE, X1, Y1, Z1, X2, Y2, Z2, LEVEL, TEXT_KEY

| Field | Meaning |
|---|---|
| LABEL | the box's own label; copied as 7 characters plus NUL, upper-cased [R]. Scripts address zones by it (`FindZoneByLabel`). Boxes with the same label share one zone-info record (`AssignZoneInfoForThisZone`) [R]. Stock labels are unique except `MONINT` [S]. |
| TYPE | 0 navigation zone, 1 local navigation zone, 2 info (lookup only), 3 map zone (`eZoneType`) [R]. All 378 info.zon lines are 0; all 6 map.zon lines are 3 [S]. |
| box | stored as int16, truncated (`CreateZone`) [R]; edges inclusive (`PointLiesWithinZone`) [R]. Stock values are fractional [S]. |
| LEVEL | 0 countryside, 1 Los Santos, 2 San Fierro, 3 Las Venturas. Every stock info.zon line has 1 [S]. Only map zones decide the level (below). |
| TEXT_KEY | GXT key of the name on screen, 7 characters plus NUL [R]. Stock map.zon uses `UNUSED` [S]. |

**Limits** [R]: 380 navigation zones, 380 zone infos, 39 map zones (the earlier research
gave the same). `CTheZones::Init` creates `SAN_AND` (navigation, -3000..3000, text
`SAN_AND` = "San Andreas") and `THEMAP` (map, -3000..3000) before the files load, so a
file can add 379 navigation zones and 38 map zones. Stock uses 378 and 6 [S].

**Which zone wins** [R]: `FindSmallestZoneForPosition` starts from `SAN_AND` and walks
all navigation zones; a zone that holds the point replaces the current pick only if
`(x2 - x1) + (y2 - y1)` is strictly smaller. So nested and overlapping boxes are fine,
the smallest wins, of two the same size the earlier one in the file wins, and a box as
big as the whole map never beats `SAN_AND`. Outside every box the game shows "San
Andreas". The same lookup (without the navigation-only filter) gives the zone info used
for population.

**Map zones** [R]: `GetLevelFromPosition` returns the level of the first map zone after
`THEMAP` that holds the point. The level picks the police officer, police car, medic,
fire-fighter and taxi-driver models (`ms_aDefaultCopModel[level]` and friends in
`Streaming.cpp`), and in level 0 the game does not stream ambulances or fire engines for
accidents and fires. It also weights the choice of restart point. Stock map.zon makes
most of -3000..3000 level 1, 2 or 3 [S], so a generated map that keeps it inherits the
stock LA / SF / LV split.

## 2. Names on screen

The bottom-right area name is the zone name [R]: `CPlaceName::Process` takes the
smallest zone at the player (or their vehicle), and when its text key differs from the
last one, `CHud::SetZoneName(TheText.Get(key))` fades the new name in, shows it about
3 s and fades it out (`CHud::DrawAreaName`). Font: gothic, right-aligned, scale 1.2 x
1.9, wrap at 180 px from the left. Two adjacent boxes with the same text key do not
re-announce. The pause-menu map shows the zone name under the cursor
(`CPlaceName::GetForMap`). Entering an interior shows the ENEX name the same way.

**There is no street-name display in San Andreas.** The lower-right text is only the
zone name (and the vehicle name above it). Street names could only be shown as zones:
narrow boxes along streets, which would be the smallest zone wherever they are, so the
district name would disappear while on a street, and a 6 km town has far more street
segments than the 379 boxes allow. The practical route is the runtime plugin drawing a
second line from our own street data; `generate.zones.street_names(graph)` groups the
road graph by name (display name, length, bounding box, edge IDs) for that. Not built.

Stock zone names [S]: 169 distinct text keys; all resolve in the MAIN table of
american.gxt; characters used: ` '-.` and `A-Z a-z` (no digits); the longest is 26
characters ("Randolph Industrial Estate").

## 3. GXT (american.gxt and the others)

Layout, checked on all five stock files [S], matching `CText::Load` [R]:

    u16 version = 4, u16 bits per char = 8
    "TABL" u32 size; size / 12 entries of char[8] name, u32 offset   (127 tables)
    each table at its offset, start aligned to 4 bytes with 0 to 3 zero bytes:
      mission tables only: char[8] name again
      "TKEY" u32 size; entries u32 TDAT offset, u32 hash, sorted by hash
      "TDAT" u32 size; NUL-terminated 8-bit strings, contiguous, in their own
             order (not hash order); the file ends without padding

The hash is CRC-32 of the upper-cased key without the final inversion
(`zlib.crc32(key) ^ 0xFFFFFFFF`): every stock zone key resolves this way [S]. Key names
are not stored. The game keeps MAIN and one mission table loaded and `TheText.Get`
looks in MAIN first [R]; zone names live in MAIN (5428 keys in american.gxt [S]).

`writers.gxt.read_gxt` / `write_gxt` round-trip all five stock files byte for byte
(test, skipped without the install). `merge_main` sets keys in MAIN, refuses a new key
whose hash already exists unless it is listed as an override, keeps existing strings in
place and appends new ones.

## 4. Text route: ModLoader FXT, not a merged GXT

A mod's `american.gxt` replaces the stock file (std.text redirects `CText::Load` to the
mod's file [M]). That works but means writing a derived copy of the user's 738 KB game
text into the build folder, it only covers players using English, and it would have to
be rebuilt from each user's install.

**FXT is better, and needs no CLEO** [M]: std.text loads every `*.fxt` file found
anywhere in a mod folder (it matches by extension only). Format: `KEY text` per line,
`#` starts a comment, the key ends at the first whitespace, the text is the rest of the
line with trailing whitespace trimmed, 1023-byte lines. The entries go into a table that
std.text serves from a hook on `CText::Get` (0x6A0050 in the 1.0 US exe; the address
appears 7 times in `std.text.dll`), and the hook answers from the FXT table **before**
calling the original `Get`, so an FXT entry overrides a stock key of the same name
(`fxt.hpp`, `GxtHook`). Keys are hashed over their first 7 characters (FNV-1a). The
upstream release notes list "Fixed Mod Loader FXT hooks mistakenly relying on CLEO
hooks" (0.2.x); the work copy has no CLEO, and its `modloader.log` shows "Loaded menu fxt
for locale 1033", i.e. ModLoader's own menu text already comes through this mechanism
here. Because the hook sits above the language choice, FXT names show in every
language.

So zone names go in one FXT file, and the whole-map name replaces "San Andreas" by an
FXT entry `SAN_AND <town>`. `writers.gxt.format_fxt` refuses `#`, `~` and non-ASCII.
Not tested in game: that our keys show; whether `SAN_AND` is used anywhere other than
the area name.

## 5. Population

**Zone info** [R] (`CZoneInfo`, 17 bytes): gang strength for 10 gangs, dealer strength,
radar colour, population type (5 bits), radar mode, no-cops flag, allowed races. A zone
never touched by the script has population type RESIDENTIAL_AVERAGE (5), no gangs, no
dealers. Gang turf (radar colours, gang peds, gang wars) only exists where the script
sets gang strength.

**The script sets it at start-up** [S][O]: stock main.scm has 340
`SET_ZONE_POPULATION_TYPE` (0767), 336 `SET_ZONE_GANG_STRENGTH` (076C), 37
`SET_ZONE_DEALER_STRENGTH` (076A), 26 `SET_ZONE_POPULATION_RACE` (0874), 13
`SET_ZONE_NO_COPS` (09B7). 0767 takes the zone label as an 8-byte string and the type as
a number: stock bytes `67 07 09 'MARKST' 00 00 04 0E` [S]. The lookup is
`FindZoneByLabel`, which returns -1 for an unknown label [R]; gta-reversed guards that,
the original may not, so every scripted label must exist in info.zon (tested).
`scm.minimal.build_minimal_scm(..., zone_population=[(label, type), ...])` writes one
13-byte 0767 per box; left out, the script is unchanged.

**popcycle.dat** [S][R]: 20 sections in this order, each 12 two-hour rows for weekdays
and 12 for weekends: BUSINESS 0, DESERT 1, ENTERTAINMENT 2, COUNTRYSIDE 3,
RESIDENTIAL_RICH 4, RESIDENTIAL_AVERAGE 5, RESIDENTIAL_POOR 6, GANGLAND 7, BEACH 8,
SHOPPING 9, PARK 10, INDUSTRY 11, ENTERTAINMENT_BUSY 12, SHOPPING_BUSY 13,
SHOPPING_POSH 14, RESIDENTIAL_RICH_SECLUDED 15, AIRPORT 16, GOLF_CLUB 17,
OUT_OF_TOWN_FACTORY 18, AIRPORT_RUNWAY 19. Each row: max peds, max cars, dealer / gang
/ cop / other percentages, then 18 percentages over the ped groups (workers, business,
clubbers, farmers, beach, park, casual rich / average / poor, prostitutes, criminals,
golfers, servants, aircrew, entertainers, out-of-town factory, desert folk, runway
crew). Cars are picked from `cargrp.dat` by the same group (one line per group, plus
gangs, dealers, boats, cheats) [S]. ModLoader can only replace popcycle.dat, not merge it
[M].

Weekday averages of the stock rows for the types we use [S]:

| Type | Peds | Cars | Mix (day) | Midnight |
|---|---|---|---|---|
| COUNTRYSIDE 3 | 2-5 | 6-9 | farmers 75, casual poor 17 | farmers 60, prostitutes 15, criminals 15 |
| RESIDENTIAL_AVERAGE 5 | 8-18 | 12-15 | casual average 75, business 12 | prostitutes 15, criminals 15 |
| SHOPPING 9 | 8-18 | 12-15 | casual average 52, business 17, clubbers 9 | 20 each of five groups |
| PARK 10 | 4-8 | 12 | park folk 42, casual average 18 | prostitutes 30, clubbers 25 |
| INDUSTRY 11 | 8-20 | 12-15 | workers 66 | workers 50, prostitutes 20 |
| GOLF_CLUB 17 | 0-4 | 0-4 | golfers 100 | golfers 100 |

Every stock type puts prostitutes and criminals on the street at night. A small-town
popcycle.dat of our own would fix that; it is replace-only and was not written.

**Ped variant and weather follow hardcoded coordinates, not zones** [R]. The game picks
the LA, SF or LV member of each ped group (casual average LA / SF / VG and so on) from
`CWeather::WeatherRegion`, which `FindWeatherRegion` sets from the camera position with
fixed stock boxes: LV for x > 1000 and y > 910; desert for -850 < x < 1000 and y > 1280;
SF for x < -1430 and -580 < y < 1430; LA for 250 < x < 3000 and y < -850; default
(LA peds) elsewhere. A generated map therefore gets LV peds and weather in its
north-east, desert weather along its north, SF peds and fog in its west. No data file
changes this; a plugin hook on `CWeather::UpdateWeatherRegion` (0x72A640 per
gta-reversed; not checked against the exe) could set one region everywhere.

## 6. Restricted areas

The stock 5-star rule is **not** a named zone [S][R]. `CCullZones::Update` gives the
player wanted level 5 inside attribute zones with flag `MILITARY_ZONE` (0x1000) unless
`SET_DISABLE_MILITARY_ZONES` (0A24) is on. Those come from `data/maps/cull.ipl`
(11-field `cull` lines, flags in field 10): six boxes, three at Area 69 (centres
(190, 1870), (290, 2011), (334, 1862)) and three at the Easter Basin naval base
((-1357, 504), (-1381, 421), (-1482, 308)) [S]. info.zon only names Area 69: zone `REST`
(-91..421, 1655..2123) shows "Restricted Area" [S]; the naval base has no zone of its
own (it lies in `EASB1`, "Easter Basin"). Replacing info.zon removes the name, not the
wanted level. The spike's gta.dat already drops `cull.ipl` (`tools/spikes/emptyworld.py`
`EXTERIOR_IPL_FILES`), which by the above removes the military zones; 0A24 is the
script fallback. The separate four-star rule for the stock "locked cities" is
`CGameLogic::SetPlayerWantedLevelForForbiddenTerritories`, keyed on stat 181, already
handled in `scm/minimal.py`.

## 7. The zones stage

`fetch.places.fetch_places` (Overpass, development only, decision 0008; same cache and
retry discipline as the other OSM stages) gets place nodes and polygons, municipal
boundaries (admin levels 7 to 10), named land use, named parks, campuses, cemeteries,
hospitals, schools, aerodromes, protected areas, and the names of rivers and lakes.
`generate.zones.build_place_features` projects them. `build_zones(places, land, water)`
takes land use from the props stage and water from the water stage (through small
adapters, so it imports neither) and:

1. names every 50 m cell, least to most specific: an invented 2 km block name
   (`"<town> North"`, centre block `"<town>"`), townships, protected areas (only with
   `protected_names=True`: Bald Eagle State Forest alone pushes Lock Haven from a 100 m
   to a 150 m grid), islands,
   incorporated places, place nodes without a polygon (squares by place type, never
   over an incorporated place), named areas of at least 2 ha; smaller polygons win
   within a layer;
2. gives each cell a kind: residential in incorporated places, countryside elsewhere,
   then land use, then Downtown (invented: the commercial land nearest the town node,
   else a 600 m square round it), named areas, water (named after the river or lake);
3. folds patches under 2 ha into a neighbour and cuts each (name, kind) region into
   rectangles; if that needs more than the budget (350 of the 379), the grid coarsens
   (100 m, 150 m, ...). Boxes tile the core exactly and are all smaller than `SAN_AND`.

Kind to population type: downtown SHOPPING, residential RESIDENTIAL_AVERAGE, industrial
INDUSTRY, campus SHOPPING, park PARK (golf courses GOLF_CLUB), countryside and water
COUNTRYSIDE. No beach, desert, casino or gang types; no gang strength is set.

Names are third-party text (rule 10): `sanitize_name` drops game formatting codes
(`~r~`), `#`, control characters and anything outside letters, digits, space, `'`, `-`,
`.`; folds accents, dashes and quotes; `&` becomes "and". `fit_name` keeps names to 26
characters: initials dropped, then abbreviations (University, Township, Memorial, Saint,
compass words ...), then descriptive words (Catholic, County, Branch ...), then the
longest part of a dashed name, then words from the end. Each district records the
original name and whether it was mapped or invented.

IDs: a district's ID (`zone:osm:relation/187546`, `zone:invented:downtown`) is stable and
is what hand edits (override log) should key on; a box's ID adds its kind and
south-west corner. Labels (`SZ...`) and text keys (`SN...`) belong to one build and are
renumbered when the data changes. Labels are `SZ00001`..., text keys
`SN00001`..., one key per display name; none of the first 999 keys collides with a
stock MAIN hash (test).

Lock Haven (OSM data of 2026-11-25T00:04Z): 9 place nodes, 50 named polygons, 40
named water features under 5 names; 348 boxes on a 100 m grid; 35 districts with 34 display names, 34 mapped and 1
invented (Downtown Lock Haven); 18 named areas under 2 ha dropped (among them Triangle Park,
Veterans Park, Hammermill Park, Lock Haven Memorial Park, Robb Elementary School, the
YMCA and William McCollum Field).

## 8. Integration note (wired in: `realterrain.py --zones`, see `spikes/12-zones-parked-airfield.md`)

In `tools/spikes/realterrain.py`, after the props features and water bodies exist
(`prop_features` is the `generate.props.build_prop_features` result, `water_build` the
`generate.water.build_water_bodies` result; pass `()` when a run has no water):

```python
from saearth.fetch.places import fetch_places, places_bbox
from saearth.generate import zones as gz
from saearth.writers.gxt import write_fxt
from saearth.writers.zon import LEVEL_LOS_SANTOS, info_lines, map_lines, write_zon

raw = fetch_places(cache, *places_bbox(frame, EXTENT)).raw
places = gz.build_place_features(raw, frame, EXTENT)
plan = gz.build_zones(
    places, gz.land_areas_from_props(prop_features), gz.water_areas_from_build(water_build)
)
write_zon(OUT / "data" / "info.zon", info_lines(plan.zones))
write_zon(OUT / "data" / "map.zon", map_lines(level=LEVEL_LOS_SANTOS))
write_fxt(OUT / "text" / "saearth_zones.fxt", plan.text_entries(), header="sa-earth zone names")
write_minimal_scm(script_dir / "main.scm", start, ..., zone_population=plan.population())
```

Files in the mod folder:

| File | Content |
|---|---|
| `data/info.zon` | the boxes (replaces the stock 378) |
| `data/map.zon` | one map zone over the core at level 1 (replaces the stock LA / SF / LV split) |
| `text/saearth_zones.fxt` | `SAN_AND <town>` and one line per name; any path in the mod folder works |
| `data/script/main.scm` | as now, plus one 0767 per box |

gta.dat needs no change: the stock lines `IPL DATA\MAP.ZON` and `IPL DATA\INFO.ZON` are
kept by `filtered_stock_lines`, and ModLoader's std.data overrides `*.zon` by file name
[M], as it already does for `data/water.dat`. To check in game: `modloader.log` lists
"Installing file ...\data\info.zon"; walking from the town centre shows "Downtown Lock
Haven", then "Lock Haven"; flying past the core edge shows "Lock Haven", not "San
Andreas"; police are LAPD models. If the .zon override does not happen (stock names
appear), replace the two stock lines in place (map.zon must stay before every other
IPL line) with `IPL DATA\MAPS\SAEARTH\SAEARTH_MAP.ZON` and `...\SAEARTH_INFO.ZON` and
write the files there under those names. A merged `text/american.gxt`
(`writers.gxt.merge_main` on the user's stock file) is the fallback if FXT fails.

Rules for the build:

- Write info.zon, the FXT and main.scm from the same plan, every build. A main.scm from
  one build next to an info.zon from another runs 0767 on labels that do not exist
  (`FindZoneByLabel` returns -1; may crash the original exe).
- A save stores the whole zone and zone-info arrays (`CTheZones::Save`). A save made
  before a rebuild keeps the old boxes and keys while the new FXT gives the keys new
  names, so old saves show wrong names after any data change.
- `scm/minimal.py` is shared. Added there: `OP_SET_ZONE_POPULATION_TYPE`,
  `MAX_POPULATION_TYPE`, `ZonePopulation`, `_zone_population()`, and a trailing keyword
  `zone_population=None` on `main_code`, `build_minimal_scm` and `write_minimal_scm`;
  the file was run through `ruff format`.
