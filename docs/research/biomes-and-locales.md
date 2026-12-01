# Biomes and locales: the plan

Date: 2026-12-01. Status: a plan for the owner to approve. Nothing here is built.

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

## The idea: two axes instead of one

- **Biome, from the climate.** The ground, plants, woods, farmland, weather and,
  later, the light. This exists (`data/biomes/biomes.txt`).
- **Locale, from the country.** The building preset, road signs and their units,
  driving side, street widths, road-marking colors (once markings exist) and how
  place names are written. This is new.

Murmansk and Kiruna share a climate and need different towns. Lock Haven and Murmansk
have different climates and get the same town today. Both axes are data files keyed
by climate class and by country code, never by a place name. A recipe can override
either one, as it already can name a `"biome"` or a `"building_preset"`.

What does not change (GTA first): stock art only, stock peds and cars, the stock
parody brands, English story text, stock gameplay. A locale changes how generated
buildings and signs look, not how the game plays.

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
  Devanagari, Hebrew and Thai; CJK is to come as a download. Ethiopic has no font
  and no romanization, so a Jinka name shows only when an English or Latin name is
  tagged.
- **Weather:** chosen by climate already (profiles `northern`, `maritime`, `tropical`
  and others in `data/weather/profiles.txt`).
- **Country data:** the build already fetches Overture `divisions/division`, but not
  its `country` or `norms.driving_side` columns (`fetch/overture.py`). Adding them
  needs no new source.
- **Stock art limits** (`docs/research/stock-catalog-survey.md`): no snow, no autumn
  color, no northern rock. There are 171 stock tree models (38 conifer, 22
  deciduous, 18 palm, 20 dead, 7 Joshua trees).

## The work, in order

Each step has one test place, as the plan's rule for presets already says. Lock Haven
must stay byte for byte the same through steps 1 and 2, checked as in spike 65.

### 1. Country and locale, plumbing only

- Read `country` and `norms.driving_side` from the Overture division the map's
  center falls in. The cached division answers change once, so existing maps fetch
  that one small file again on their next build.
- New `data/locales/locales.txt`: `locale <name> countries=<ISO codes>|default
  preset=<building preset> signs=<sign set> speed=<mph|kmh> side=<left|right>`.
- The preset is chosen in this order: the recipe, then the locale, then the biome,
  then the default. Which one wins between locale and biome is question 1 below.
- The build log and manifest record the locale and what chose it. The app shows the
  biome and the locale in the map panel and lets the user change them.
- Test: every US map unchanged. Kiruna, Cochem, Murmansk and Jinka each show their
  country and locale in the log.

### 2. Locale presets: building styles

Each is a new preset file made from stock looks, checked first in offline renders
(as in spike 65), then in game.

1. **European town (Cochem).** Plaster and stone walls, clay and slate roofs, steeper
   roofs, attached rows downtown, European signs (the base rules), km/h speed signs.
2. **Nordic and post-Soviet city (Murmansk, Kiruna).** Concrete panel blocks of five to
   nine floors with flat roofs, wide yards between blocks, garages in rows, lower
   wooden houses at the edge.
3. **East African town (Jinka).** One-storey stucco and adobe houses, tin and
   corrugated roofs, compound walls, markets, and many unpaved streets drawn as
   dirt. Data is thin there (see the Jinka section above), so the rules carry the look,
   and the small-building floors must not drop houses.

### 3. New biomes: ground, plants, weather

Each row's textures and plants are chosen from the stock catalog by looking them up,
not from memory, and each gets one test place.

- **Boreal (Dfc, Dfd, Dwc; Murmansk, Kiruna).** Conifer stands, rocky open ground, low
  scrub, short grass, no crop farmland. A summer look.
- **Tropical (Af, Am, Aw; Jinka).** Palms and broadleaf trees, red-brown earth, tall
  grass, dirt verges, savanna for Aw.
- **Mediterranean (Csa, Csb).** The stock game's own Californian palette fits it.
  However, Csb also covers wet coasts such as Astoria, so the land cover (tree share)
  must split them, not the climate class alone.
- **Tundra (E).** Later.
- **Light:** sky and light per biome (timecyc) after the rows above.

### 4. Left-hand traffic (research spike, Cork)

The largest unknown. It decides whether the UK, Ireland, Japan, India, Australia and
most of southern Africa can be built properly. The ideas, none tried yet, are in
`docs/research/road-width-and-markings.md`: swap the lane directions in the path
files, look for a handedness setting in the game, or change it in the plugin. Signal
placement, which side signs stand on, one-way streets and kerb furniture all follow
from the answer. Until then, a map in a left-hand country drives on the right, and
the build and the app say so before the build.

### 5. Narrow streets (Cork, the old town of Cochem)

Already researched (`docs/research/road-width-and-markings.md`, options 2 and 3). It
comes after left-hand traffic, because both touch the lane rules.

### 6. Snow and winter (only if the owner wants it)

The stock game has no snow texture and no snow weather. The choices are in question 2.

## Questions for the owner

1. **Which picks the building style: the country or the climate?** Recommended: the
   country (locale) picks the buildings and signs, and the climate (biome) picks
   the nature.
2. **Snow.**
   - (a) A summer look only, as today.
   - (b) A winter switch that makes snowy ground and roof textures at build time
     from the user's own game textures into the map's own texture file, never
     shipped. Falling snow would need plugin work on top.
   - (c) The user's own textures (decision 0007).

   Recommended: (a) now, (b) later as a switch.
3. **Left-hand traffic:** a short research spike first, or skip it with a warning?
   Recommended: the spike.
4. **Order of the locales.** Recommended: the European town first (the most places),
   then Nordic and post-Soviet, then East African.
