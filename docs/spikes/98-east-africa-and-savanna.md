# Spike 98: the tropical-savanna biome, the East Africa look, and safe house garages (BL-10, BL-11)

Owner, 2026-12-05, after playing Jinka (Ethiopia) on 0.8.3: "I'm surprised it looks like
a USA country/suburban town almost", and "the starter safehouse spawned a garage but
there is already literally a smaller garage outbuilding next to it" (F8 reports 183 to
185); then "we may as well build that biome and locale now!", and on the garage: "the
added garage is partially blocking the steps and would be much better just replacing
that outbuilding to the side ... seems like a thing we could generalize".

Everything below was built from a frozen copy and run muted and unattended in the test
copy (game state 9, no fault in any run), on a private copy of his Jinka map
(`local/spikes/jinka1205/`; his own library and game copy were only read).

## Why Jinka looked American

Ethiopia had no locale (East Africa was a planned row) and the Aw climate no biome, so
the map took the default north-eastern US town on the temperate ground. Not a fault;
the row had not been built.

## What was built

- **Biome `tropical-savanna`** (`data/biomes/biomes.txt`, Koeppen Aw and As): tall
  yellow-green grass on open ground, red earth where the land cover is bare and round
  the buildings in town (no lawns), bush, open broadleaf woods, small farm plots. Two
  new look names, stock textures tinted: `savanna_grass`, `savanna_earth`. Street and
  park trees: the palms and bushy trees of the desert town, without the cacti
  (`props.TROPICAL`). Rainforest (Af, Am) stays temperate.
- **Preset `east-africa-town`** and locale `east-africa` (ET, KE, TZ, UG, RW, BI, white
  markings, the same preset in every biome): small one-storey houses under silver and
  rusted corrugated iron (new look name `roof_metal_rust`), earth plaster, painted
  plaster in strong colours or fired brick, tin kiosks, painted shop rows of one or two
  storeys, plain concrete blocks. A footprint from 14 m2 is a dwelling, and the preset
  guesses no garages: on Jinka the default typing had drawn thousands of small houses
  as sheds and garages with garage doors.

## Safe house garages: four rules for every map

1. **One garage door per house.** A small building beside a safe house that the typing
   rules guessed to be a garage, and that is not its garage, is drawn as a shed (no
   garage door); a garage the map data tags stays one. On his build's data: the 26 m2
   outbuilding at the report and eight others on the map.
2. **Clear of the door.** A garage, mapped or built, keeps 1.8 m from the straight way
   between the house's door and its road (`house_garages.blocks_door`). A mapped one
   that crowds the door is used only when no garage can be built clear of it.
3. **In the place of the outbuilding.** A garage built for a house goes first where a
   small outbuilding of the house stands (or 1.5 to 3 m to the side of it), and that
   outbuilding is not drawn; only then onto or beside the house.
4. **A small building beside the house counts as its outbuilding whatever a preset typed
   it** (up to 60 m2, the house at least 1.8 times its size, within 12 m): so a preset
   that guesses no outbuildings leaves its safe houses their garages.

## Seen in game

- **The report spot, on the 0.8.3 look** (`local/shots/jinka-garage-1`, `-3`; the recipe
  pinned to the old preset and biome for the comparison): with rule 1 the small
  outbuilding is a plain shed; with rules 2 and 3 the garage stands where the 49 m2
  outbuilding stood, clear of the starter house's steps, with its driveway.
- **The new look** (`local/shots/jinka-ea-1`, `-2`; the five 250 m cells with the most
  house-sized buildings, and the report spot): a town of small brick, earth and painted
  houses under silver, rusted and green iron roofs on red earth, palms in the streets.
  Build: biome tropical-savanna (Aw), locale east-africa from the country ET; 22,408
  buildings (2,095 dropped); busiest path file 447 navi nodes; 71 level junctions
  slowed. Safe houses: 3 use an outbuilding, 1 has a garage built in the place of one
  (the starter house), 3 have none.

## Not done / open

- A hut in the same yard can still count as "another dwelling" and keep a house from
  its outbuilding (3 of 7 safe houses on Jinka got no garage). A fix was tried offline
  (a replay gave 7 of 7) but not seen in game, so it is not in.
- No round thatched houses, compound fences, hand-painted shop fronts or banana
  plants: no rule or stock texture. Ethiopic names are not read by the name rule.
- Kenya, Tanzania and Uganda drive on the left (the locale table says so); Jinka is
  right-hand, so the left-hand side of this look is unseen. Seen on one town.
- Not judged by the owner yet (pictures sent).
