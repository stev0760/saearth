# Biomes and locales: the plan and the coverage tracker

Date: 2026-12-01. Status: the owner approved the plan on 2026-12-01 (his answers are in
"Decided"). Nothing is built yet. The two coverage tables below track the work: update a
row's status when its work lands, so this file always shows how much of the world the
tool covers.

## The problem

One key, the place's climate class, chooses both the natural look of a map and the
style of its town. Only two answers exist, so almost every place outside the US
south-west gets a north-eastern US small town. Measured with
`saearth.model.weather.koppen_class` and `data/biomes/biomes.txt` on the test places:

| Place | Climate class | Biome today | Building preset today |
|---|---|---|---|
| Lock Haven, York, Bellefonte | Dfa | temperate | ne-us-small-town |
| Denver | Dfa | temperate | ne-us-small-town |
| Astoria | Csb | temperate | ne-us-small-town |
| San Diego | BSh | arid | sw-us-desert-town |
| Socorro | BSk | arid | sw-us-desert-town |
| Cochem, Cork | Cfb | temperate | ne-us-small-town |
| Kiruna, Murmansk | Dfc | temperate | ne-us-small-town |
| Jinka (Ethiopia) | Aw | temperate | ne-us-small-town |

Seen in game: Kiruna and Cochem came out as US towns, with clapboard houses, a "SPEED
LIMIT 50" board and a "YIELD" sign (docs/spikes/49). Murmansk (0.7.9) reads as a US
town in a northern summer.

### Jinka, seen in game (2026-12-01)

Built with the dev engine at 0.7.9 (generator 17) in a private test library, installed
in a test copy of the game, and toured unattended and muted: six aerial camera shots
and twelve places from the build's place list (pictures in `local/shots/jinka-tour/`).

- **It works.** The build took 804 s. The game reached its loaded state with no fault,
  with traffic and peds on the streets.
- **The look is a US suburb.** Brick and clapboard houses of two and three floors and a
  five-floor block by the hospital. Tarmac roads with yellow center lines. Lush green
  lawns. Tall conifer woods on the hills.
- **The data is thin, so rules decide almost everything:**
  - Building heights came from the rule for 100 % of the buildings and from mapped
    floor counts for none.
  - 22,408 buildings were kept and 2,095 dropped: 897 crossed the map edge, about
    1,100 were under the size floors (12 m2, and 20 m2 for small buildings), and
    about 100 stood on a road. In a town of small houses, the size floors drop
    houses, not sheds, so a locale needs its own floors.
  - No railway. Nine name boards, all in Latin script; one name was left out for
    want of a font.
- **One small fault, not specific to Jinka:** the place point of a drive-in bay
  (`pay_n_spray_1`) put the player on the building's roof.

## Decided (owner, 2026-12-01)

1. **The country picks the buildings and signs; the climate picks the nature.** Inside
   one country the biome may still refine the style. For example, the US stays
   north-eastern in a temperate climate and becomes the desert town in an arid one.
2. **Summer only for now; snow later.** The owner wants snow eventually. First study
   the existing San Andreas winter and snow mods to learn how they do it (textures,
   ground, falling snow, lighting). Nothing is taken from them without checking its
   licence, and nothing is used directly.
3. **Left-hand traffic gets a research test first** (on Cork).
4. **Locale order:** the European town first, then Nordic and post-Soviet, then East
   African. Asia (East, Southeast and South Asia) and Latin America (Mexico, Central
   and South America) are added to the plan. The aim is complete coverage of the
   world over time.

## The idea: two axes

- **Biome, from the climate.** The ground, plants, woods, farmland, weather and,
  later, the light and the snow. This exists (`data/biomes/biomes.txt`).
- **Locale, from the country.** The building preset, road signs and their units,
  driving side, street widths, the smallest building kept, road-marking colors (once
  markings exist) and how place names are written. This is new.

Both are data files keyed by climate class and by country code, never by a place
name. A recipe can override either one, as it already can name a `"biome"` or a
`"building_preset"`. A locale line may name a preset per biome (the US case above).

Large countries have more than one style, so a locale can also be keyed by a region
code (a state or province, ISO 3166-2, such as `US-PA`). A region code wins over the
country, and the country's locale covers the regions no line names. The US is split
this way from the start (rows below). Other large countries can split later the same
way: Canada, Brazil, India, China, Russia and Germany are the likely ones. (Proposed
2026-12-01 after the owner's question; reading the region code is part of step 1.)

What does not change (GTA first): stock art only, stock peds and cars, the stock
parody brands, English story text, stock gameplay. A locale changes how generated
buildings, streets and signs look, not how the game plays.

## Coverage tracker: biomes (every climate class)

Status words: **exists**, **in work**, **planned**, **later**, **not planned**.

| Climate classes | What they are | Biome | Status | Test place |
|---|---|---|---|---|
| BWh, BWk, BSh, BSk | hot and cold deserts, steppes | arid | exists, seen in game | Socorro |
| Cfb, Cfc, Cwb, Cwc | oceanic, subtropical highland | temperate | exists | Cochem |
| Dfa, Dfb, Dwa, Dwb, Dsa, Dsb | continental | temperate | exists, seen in game | Lock Haven |
| Af, Am | rainforest, monsoon | tropical wet | planned | Hilo; Hoi An |
| Aw, As | savanna | tropical savanna | planned | Jinka |
| Dfc, Dfd, Dwc, Dwd, Dsc, Dsd | subarctic | boreal | first version, seen in game on Kiruna and Murmansk (BL-11, spikes 83, 89) | Murmansk, Kiruna |
| Csa, Csb, Csc | Mediterranean (wet Csb coasts split off by land cover) | mediterranean | first version, seen in game on San Luis Obispo; a Cs place with 58 % or more trees on its open land keeps temperate (BL-11, spike 91) | San Luis Obispo; Nafplio |
| Cfa, Cwa | humid subtropical | subtropical (temperate until then) | later | Beaufort; Yangshuo |
| ET | tundra | tundra | later | Longyearbyen |
| EF | ice cap | none (no towns) | not planned | none |
| winter in C, D and E | snow on the ground and roofs | a winter switch per map | later (decision 2) | to pick (with the snow work) |

## Coverage tracker: locales (every country)

The country comes from the map data. Driving side and the scripts are listed so the
blockers are visible. Driving side comes from the map data (Overture
`norms.driving_side`); the column below only shows which locales need left-hand
traffic.

| Locale | Covers | Driving | Scripts | Status | Test place |
|---|---|---|---|---|---|
| US north-east and mid-Atlantic | New England, New York, Pennsylvania, New Jersey, Maryland and neighbors | right | Latin | exists (`ne-us-small-town`) | Lock Haven |
| US south-west | Arizona, New Mexico, Nevada, desert California, west Texas | right | Latin | exists (`sw-us-desert-town`, today by the arid biome) | Socorro |
| US South and Gulf coast | the south-east, Florida, Texas, Louisiana | right | Latin | planned | Beaufort |
| US Midwest and Great Plains | the Great Lakes states, the Plains | right | Latin | planned | Dodge City |
| US West Coast and Pacific Northwest | California outside the desert, Oregon, Washington | right | Latin | first version (`us-west-coast-town`; `us-california-town` in the mediterranean biome; BL-6, spike 91), seen in game | Astoria, San Luis Obispo |
| US Mountain West | Colorado, Utah, Idaho, Montana, Wyoming | right | Latin | planned | Durango |
| Canada | Canada (Quebec may split off) | right | Latin | planned (north-east US until then) | Lunenburg |
| Western and central Europe | Germany, France, Benelux, Alps, Poland, Czechia and neighbors | right | Latin | first version (`eu-central-town`, BL-7, spike 84), seen in game | Cochem |
| Nordic and Baltic | Sweden, Norway, Finland, Denmark, Iceland, the Baltic states | right | Latin | first version (`nordic-town`, BL-8, spike 89), seen in game; Norway and Finland drawn with white center lines (owner's call) | Kiruna |
| Post-Soviet and eastern Europe | Russia, Ukraine, Belarus, the Caucasus, Central Asia | right | Cyrillic (bundled), Georgian (romanized), Armenian (to check) | first version (`post-soviet-town`, BL-8, spike 89), seen in game; zone names on Overture data being fixed | Murmansk |
| East Africa | Ethiopia, Kenya, Tanzania, Uganda, Rwanda and neighbors | Ethiopia right; Kenya, Tanzania, Uganda left | Latin; Ethiopic has no font | planned, third | Jinka |
| Mediterranean Europe | Spain, Portugal, Italy, Greece, the Balkan coast | right (Malta, Cyprus left) | Latin, Greek (bundled) | planned | Nafplio |
| British Isles | United Kingdom, Ireland | left | Latin | first version (`british-isles-town`, BL-15), seen in game; left-hand traffic works (BL-9e) | Cork |
| Mexico, Central America, Caribbean | Mexico to Panama, the Caribbean | right (Jamaica, Bahamas, Barbados, Trinidad left) | Latin | planned | Antigua Guatemala |
| Andean South America | Colombia, Venezuela, Ecuador, Peru, Bolivia | right | Latin | planned | Salento |
| Southern Cone and Brazil | Argentina, Chile, Uruguay, Paraguay, Brazil | right (Guyana, Suriname left) | Latin | planned | Ouro Preto |
| South Asia | India, Pakistan, Bangladesh, Sri Lanka, Nepal, Bhutan | left | Devanagari, Arabic (bundled); Bengali, Tamil, Telugu, Gujarati, Gurmukhi, Kannada, Malayalam, Sinhala have no font | planned, needs left-hand and fonts | Darjeeling |
| Japan | Japan | left | CJK (download, STATUS decision 22); kana romanized | planned, needs left-hand and the CJK font | Takayama |
| China | China, Hong Kong, Macau | right (Hong Kong, Macau left) | CJK (download); Han names need pinyin for zone names | planned, needs the CJK font and pinyin | Yangshuo |
| Korea and Taiwan | South Korea, Taiwan | right | CJK (download); Hangul romanized | planned, needs the CJK font | Gyeongju |
| Southeast Asia | Thailand, Vietnam, Indonesia, Malaysia, Philippines, Cambodia, Laos, Myanmar, Singapore | Thailand, Indonesia, Malaysia, Singapore left; others right | Thai (bundled), Latin; Khmer, Lao, Myanmar have no font | planned | Hoi An |
| North Africa | Morocco, Algeria, Tunisia, Libya, Egypt | right | Arabic (bundled), Latin | planned | Chefchaouen |
| Arabian Peninsula and the Levant | the Gulf states, Oman, Yemen, Jordan, Syria, Lebanon, Israel, Iraq | right | Arabic, Hebrew (bundled) | planned | Nizwa |
| Turkey and Iran | Turkey, Iran | right | Latin (Turkish), Arabic script (Persian, bundled) | planned | Mardin |
| West and central Africa | Nigeria, Ghana, Senegal, Cameroon, Congo and neighbors | right | Latin | planned | Saint-Louis |
| Southern Africa | South Africa, Zimbabwe, Zambia, Mozambique, Botswana, Namibia | left | Latin | planned, needs left-hand | Graaff-Reinet |
| Oceania | Australia, New Zealand, the Pacific islands | left (most) | Latin | planned, needs left-hand | Broken Hill |
| Default | any country no locale names | from the map data | whatever is bundled | planned (step 1) | none |

Every row's test town is in `docs/test-places.md`.

### Test towns

The test town of every row is in `docs/test-places.md`, the one list of test places
(agreed by the owner on 2026-12-01). Add a town there before testing a new kind of
place.

### Asia: what the rural places need

- **Rice paddies and terraces** are a farmland look the tool does not have: flat
  flooded fields with raised banks, stepped on hillsides. The stock game has no paddy
  texture, so this needs research (stock field and water looks, or a made texture). It
  belongs to the Asian locales as a farmland override, since the climate alone does
  not say where rice grows.
- **Japan:** left-hand traffic and the CJK font first. Narrow one-lane village roads
  (step 6), wooden houses with tiled roofs, farmhouses, steep cedar woods (the conifer
  stands exist), shrines and temples as landmarks. Place names: `name:en` and
  romanized Japanese names are already read when they are tagged.
- **China:** right-hand traffic, so no traffic blocker. Signs need the CJK font, and
  zone names need pinyin, because the game's own font draws only Latin. Han
  characters are not romanized today, and villages often have no `name:en`, so a
  pinyin converter is needed (a library, its licence checked first). Buildings: village
  houses of two to four floors in concrete and brick with tile roofs; paddies,
  terraces and karst hills. Rural map data must be measured on the test town before
  relying on it.

### The Middle East: what it needs

It is covered by the North Africa, Arabian Peninsula and Levant, and Turkey and Iran
rows. None needs left-hand traffic or a new font: Arabic and Hebrew sign text is
already shaped right to left with HarfBuzz. Zone names need a Latin name (`name:en`
or a romanization), because the game's font draws only Latin. Its own needs:

- flat-roofed stone and concrete buildings, courtyard houses, walled compounds and
  rooftop water tanks;
- minarets and domes as landmarks: no stock model is one, so they would be generated
  from stock textures like the other buildings;
- the climate is mostly the arid biome, which exists, and the Mediterranean on the
  coasts.

### The Pacific Northwest is not the north-east (owner, 2026-12-01)

The owner, after the Astoria tour: the Pacific Northwest should look different from the
north-eastern places such as Pennsylvania, and the base game already has prior art for
it, because of its setting. San Fierro is the game's San Francisco: painted wooden row
houses and Victorian fronts on steep streets, a brick downtown, fog, the bay. The
forested counties round Mount Chiliad (Flint County, Back o' Beyond) are conifer
country. So the US West Coast locale starts from San Fierro's palette and the conifer
country's woods, not from the north-east preset Astoria uses today. Its first test town
is Astoria (wet Csb coast, hills, a river mouth, wooden houses on steep streets), then
San Luis Obispo (dry Csb). The survey of each stock region's palette (task BL-5) gives
the textures.

## How the base game did it (owner, 2026-12-01)

San Andreas's map artists gave each region its own character by hand, within the same
limits we have: one engine, a small texture budget, stock peds and cars. We are trying
to do the same thing by rule, so their work is the reference for every locale and
biome. Study it before a preset is written, and borrow its palettes where they fit.

**The regions as built.** This table is from the game as played, not yet surveyed.
The survey below is to confirm it.

| Region | Its look | What it can teach |
|---|---|---|
| Los Santos | stucco, flat roofs, Spanish-style houses, palms, wide boulevards, smog | Mediterranean, Latin America, US South and West Coast |
| San Fierro | steep streets, painted wooden row houses, brick downtown, fog | US West Coast, European rows |
| Las Venturas | the strip, motels, chapels, desert stucco | US south-west cities |
| Red County | farmland, wood-sided houses, barns, small brick main streets | US north-east and Midwest (our `ne-us-small-town`) |
| Flint County, Mount Chiliad | woods, logging, mountain roads | temperate and boreal woods |
| Bone County | desert, trailers, adobe villages, Joshua trees | arid (our `sw-us-desert-town`), East Africa |
| Tierra Robada | Spanish mission towns, coastal desert | Mexico, Central America, Mediterranean |

**How they did it, read from the data** (`docs/research/stock-catalog-survey.md`,
`stock-world-dressing.md`, `zones-and-names.md`, docs/spikes/32):

- **Each city has its own models and textures.** The model files come in four
  region folders: la, sf, vegas and country (484, 386, 323 and 377 buildings). They
  are mostly unique chunks placed once: only 165 of 1,190 whole buildings are placed
  more than once.
- **Some things are shared by every region:** trees, bushes and much of the street
  furniture are in the `generic` folder (149 of the 171 trees).
- **The weather follows the region.** Boxes fixed in the exe give LA, SF, Vegas,
  the desert and the rest their own weather lists: LA smog, SF fog, desert
  sandstorms.
- **The light can change locally.** Eight timecycle boxes (`tcyc`) shift the sky,
  far clip and color grade in small areas.
- **The people and cars follow the zone.** The zone's population type
  (`popcycle.dat`) and its level (`map.zon`) choose who walks and drives there.
  Each ped group has three city variants (`pedgrp.dat`), and the level also
  chooses the police.
- **The ground grows its own plants.** Each surface type scatters its own stock
  plants and grass (desert plants on sand, field plants on crop rows).

**What we take from it:**
- One consistent palette per locale: walls, roofs, ground and road textures that
  belong together, as each stock city has.
- A few landmark buildings per town on top of the rules.
- Weather and light per biome, as the stock weather regions do.
- Optionally, a stock population per locale: which city's ped variants and police
  a map gets. That is a gameplay-tone choice, so it is the owner's.

**Survey to do first (step 2, before the European preset):** for each stock region,
list the wall, roof, window, ground and road textures it uses and on what kinds of
building. Write it as a palette per region in `docs/research/`, then name the stock
palette each locale borrows from. The catalog already tags every stock model with
its region (`catalog/build.py`), so this is mostly reading.

## What exists to build on

- **Biomes:** `temperate` (the default for every class no biome names) and `arid` (BW
  and BS, tuned on Socorro, docs/spikes/63 to 66). Since spike 65, the biome's
  `preset=` chooses the building preset. The header of `biomes.txt` still says
  "information only", which is out of date.
- **Building presets:** `ne-us-small-town` and `sw-us-desert-town`. The desert work
  added stock wall and roof looks a new preset can reuse: stucco, concrete, adobe,
  clay tile, tin and corrugated roofs (`data/textures/stock-looks.txt`).
- **Road signs:** the base rules in `data/presets/road-signs.txt` are already the
  European kind: disc speed signs, a red-bordered give-way triangle, a red no-entry
  disc, and `traffic side=right`. The north-east US preset replaces them with US
  faces. So a European place gets US signs only because it gets the US preset.
- **Names:** signs and zones use the local name when a bundled font can draw it,
  else `name:en`, `int_name`, a Latin `name:<lang>`, or a built-in romanization
  (`generate/signtext.py`). Fonts are bundled for Latin, Greek, Cyrillic, Arabic,
  Devanagari, Hebrew and Thai; CJK is to come as a download. All of these are Noto
  fonts under the OFL, which is also true of the missing scripts.
- **Weather:** chosen by climate already (profiles `northern`, `maritime`, `tropical`
  and others in `data/weather/profiles.txt`).
- **Country data:** the build already fetches Overture `divisions/division`, but not
  its `country` or `norms.driving_side` columns (`fetch/overture.py`). Adding them
  needs no new source.
- **Stock art limits** (`docs/research/stock-catalog-survey.md`): no snow, no autumn
  color, no northern rock. There are 171 stock tree models (38 conifer, 22
  deciduous, 18 palm, 20 dead, 7 Joshua trees).

## Task list (scaffold, 2026-12-01)

The work below as numbered tasks, each small enough to build, test and commit on its own.
`docs/PLAN.md` lists them with their state; this table says what each one is. "Done"
means: in the data files and the code, built on its test town, checked in offline
renders where it changes looks, seen in game, the tracker rows above updated, and Lock
Haven byte for byte unchanged unless the task is meant to change it.

| Task | What | Done when | Needs | Test town |
|---|---|---|---|---|
| BL-1 | Country and region lookup: `country`, `region` and `norms.driving_side` of the Overture division under the map's centre, read with the map data, recorded in the build log and manifest | each test map logs its country and region; Lock Haven unchanged | none | Lock Haven, Astoria, Cochem, Murmansk, Jinka |
| BL-2 | Locale table: `data/locales/locales.txt` (locale lines keyed by country or region codes, a preset per biome); the preset chosen by recipe, then locale, then default; the biome's preset only a fallback | every built map picks the preset it picks today (the locale table starts with the two US presets); Lock Haven and Socorro unchanged | BL-1 | Lock Haven, Socorro |
| BL-3 | The app shows the map's biome and locale and lets the user change them (recipe settings `biome`, `locale`) | changed in the app, the next build uses it | BL-2 | any |
| BL-4 | A map in a left-hand country says before its build that traffic drives on the right | the notice shows for Cork, not for Lock Haven | BL-1 | Cork |
| BL-5 | Survey of each stock region's palette (walls, roofs, windows, ground, roads), and which stock region each locale borrows from | `docs/research/stock-region-palettes.md` (done 2026-12-01) | none | none |
| BL-6 | US West Coast and Pacific Northwest preset, from San Fierro's palette and the conifer country (see above) | Astoria reads as a Pacific Northwest town in renders and in game | BL-2, BL-5 | Astoria, then San Luis Obispo |
| BL-7 | Western and central European town preset | Cochem reads as a Moselle town | BL-2, BL-5 | Cochem |
| BL-8 | Nordic and post-Soviet presets | Kiruna and Murmansk read as their own towns | BL-2, BL-5 | Kiruna, Murmansk |
| BL-9 | Left-hand traffic research test | a written answer: which of the three ideas works, seen in game | none | Cork |
| BL-10 | East African town preset, with its own smallest-building floors (the Jinka finding) | Jinka reads as an East African town; its small houses kept | BL-2, BL-5 | Jinka |
| BL-11 | New biomes, one at a time: boreal, tropical (savanna and wet), mediterranean (with the land-cover split for wet Csb), subtropical, tundra | each test town's ground, plants and woods read as their climate | none | Murmansk, Jinka, Hilo, San Luis Obispo, Beaufort, Longyearbyen |
| BL-12 | Fonts for the missing scripts, and pinyin for Chinese zone names | each script draws on a sign; Chinese names romanised | none | Darjeeling, Yangshuo |
| BL-13 | Narrow streets | Cork's centre and Cochem's old town drivable at their real width | BL-9 | Cork, Cochem |
| BL-14 | Rice paddies and terraces, a farmland look of the Asian locales | paddies read as paddies in renders and in game | BL-2 | Yangshuo, Takayama |
| BL-15 | The other locale rows (Latin America, Mediterranean Europe, the Middle East, Africa, Asia, Oceania), as their blockers clear | each row's test town reads as its place | BL-2, BL-5, and BL-9 or BL-12 where marked | the row's town |
| BL-16 | Light per biome (timecyc) | the sky and light of each biome's test town read as its climate | BL-11 | per biome |
| BL-17 | Garage and service bay looks per locale | a bay no longer reads as a safe-house garage | BL-2 | Lock Haven |
| BL-18 | Snow: study the existing winter mods (licences, how), then a per-map winter switch | a written study; then a winter map seen in game | none | a D or E climate town |

**BL-1: where the codes come from (measured 2026-12-01, a choice for the owner).**
Overture's division areas (`divisions/division_area`) carry `country` and `region`
(ISO 3166-1 and 3166-2) on every row: Astoria's locality row is `US`, `US-OR`, and
Clatsop County and Oregon carry the same. Read for a box of about 200 m round Astoria's
centre they cost a 64.6 MB download (19 MB cached), because every area whose bounding
box meets the box comes along: the outlines of the United States (3 MB), Canada
(4.5 MB) and Russia (4.9 MB, whose box wraps the globe). Choices:
- (a) those rows, with a point-in-outline test on the region and locality rows: exact
  (Astoria lies on the Oregon-Washington border river), about 65 MB more per map;
- (b) Overture's division points (`divisions/division`, small rows) and the nearest
  locality's codes: light, wrong near a border;
- (c) a bundled boundary table (for example Natural Earth's first-level divisions,
  public domain), read offline: no download per map, a new bundled file.

Driving side needs no download either way: a short list of left-hand countries in
`data/locales/locales.txt`. Suggestion: (a) now, (c) when a release needs it smaller.

**Decided (owner, 2026-12-02): (a), Overture's division areas.** Also decided the same
day: the agreed order stands, the European town (BL-7) before the Pacific Northwest
(BL-6).

Suggested order: BL-1, BL-2, BL-5 (done), then BL-6, since Astoria is the active test
town and the owner asked for it; the agreed order (decision 4) put the European town
first, so whether BL-6 goes before BL-7 is the owner's call. BL-9 and BL-11 can run
beside the presets.

## The work, in order

Each locale and biome has one test place. Lock Haven must stay byte for byte the same
through steps 1 and 2, checked as in spike 65. A locale or biome is done when its rules
are in the data files, it is built on its test place, it is checked in offline renders
and seen in game, and its row above says so.

### 1. Country and locale, plumbing only

- Read `country`, the region code and `norms.driving_side` from the Overture
  divisions the map's center falls in. The cached division answers change once, so existing maps fetch
  that one small file again on their next build.
- New `data/locales/locales.txt`: `locale <name> countries=<ISO codes>|default
  preset=<building preset> [<biome>=<preset> ...] signs=<sign set> speed=<mph|kmh>
  min_building=<m2>`.
- The preset is chosen in this order: the recipe, then the locale (with its biome
  refinement), then the default. The biome no longer picks the buildings.
- The build log and manifest record the country, the locale and what chose them.
  The app shows the biome and the locale in the map panel and lets the user change
  them.
- A map in a left-hand country says before its build that traffic drives on the right
  (until step 3 lands).
- Test: every US map unchanged. Kiruna, Cochem, Murmansk and Jinka each show their
  country and locale in the log.

### 2. Locale presets, in the agreed order

First the survey of the stock regions' palettes (see "How the base game did it"), so
each locale starts from the stock region it resembles.

Each is a new preset file made from stock looks, checked first in offline renders
(as in spike 65), then in game. Every locale sets the same list:
- buildings: walls, roofs, floor counts, rows or detached houses;
- signs and their units;
- street widths and the share of unpaved streets;
- the smallest building kept;
- the built-on garages and service bays: today every one gets the same concrete walls
  and flat roof, so a Pay 'n' Spray bay looks much like a safe-house garage (owner,
  2026-12-01: not pressing, fit it in here);
- and later, road-marking colors.

1. **Western and central European town (Cochem).** Plaster and stone walls, clay and
   slate roofs, steeper roofs, attached rows downtown, European signs (the base
   rules), km/h speed signs.
2. **Nordic and post-Soviet (Kiruna, Murmansk).** Concrete panel blocks of five to nine
   floors with flat roofs, wide yards between blocks, garages in rows, lower wooden
   houses at the edge; Nordic towns with painted wooden houses.
3. **East African town (Jinka).** One-storey stucco and adobe houses, tin and
   corrugated roofs, compound walls, markets, and many unpaved streets drawn as
   dirt. Data is thin there (see the Jinka section above), so the rules carry the look,
   and the small-building floors must not drop houses.
4. **The rest, as their blockers clear.** These need no left-hand traffic and no new
   font, so they can come first:
   - Latin America: Mexico and Central America; Andean; Southern Cone and Brazil;
   - Mediterranean Europe;
   - Middle East and North Africa;
   - West and central Africa.

   These wait for left-hand traffic or fonts:
   - Southeast Asia (Thailand can go once left-hand traffic works);
   - South Asia;
   - East Asia;
   - British Isles, southern Africa and Oceania.

### 3. Left-hand traffic (research test on Cork; can run beside step 2)

The largest unknown, and the blocker for the British Isles, Japan, South Asia, much of
Southeast Asia, southern and eastern Africa, Oceania and parts of the Caribbean. The
ideas were in `docs/research/road-width-and-markings.md`:
- swap the lane directions in the path files;
- look for a handedness setting in the game;
- or change it in the plugin.

Answered by `docs/spikes/82-left-hand-traffic.md` (task BL-9, seen in game on Lock Haven
and Cork). A two-way link cannot be swapped and the game has no setting, but the path
files can still do it: each two-way road becomes two one-way chains on the left, with
an entry and an exit per road at junctions. It costs navi nodes. Cork fits only with
plain pass-through nodes joined first and the compiler's thinning (busiest file 1,010
of 1,024), so a denser left-hand centre would likely need the plugin route, still
untried.

Signal placement, which side signs stand on, one-way streets and kerb furniture all
follow from the answer.

### 4. New biomes (can run beside step 2)

Each row's textures and plants are chosen from the stock catalog by looking them up,
not from memory.

- **Boreal (Murmansk, Kiruna).** Conifer stands, rocky open ground, low scrub, short
  grass, no crop farmland. A summer look.
- **Tropical savanna and tropical wet (Jinka, then a rainforest place).** Palms and
  broadleaf trees, red-brown earth, tall grass, dirt verges.
- **Mediterranean.** The stock game's own Californian palette fits it. However, Csb
  also covers wet coasts such as Astoria, so the land cover (tree share) must split
  them, not the climate class alone.
- **Subtropical, then tundra.**
- **Light:** sky and light per biome (timecyc) after the rows above.

### 5. Fonts for the remaining scripts

Bengali, Tamil, Telugu, Gujarati, Gurmukhi, Kannada, Malayalam, Sinhala, Ethiopic,
Khmer, Lao, Myanmar and Armenian (to check), plus CJK as already decided. All are Noto
fonts under the OFL; they come as downloads like CJK or bundled, by size.

### 6. Narrow streets (Cork, the old town of Cochem)

Already researched (`docs/research/road-width-and-markings.md`, options 2 and 3). It
comes after left-hand traffic, because both touch the lane rules.

### 7. Snow and winter (later, decision 2)

1. Research: how the existing San Andreas winter and snow mods make snowy ground and
   roofs, falling snow and winter light. Write it up in `docs/research/`, with each
   mod's licence. This is to learn from only; nothing is used directly.
2. Then a per-map winter switch on the D, E and cold C biomes. Snowy textures would
   be made at build time from the user's own game textures into the map's own
   texture file, never shipped. Falling snow likely needs plugin work.
