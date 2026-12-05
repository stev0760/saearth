# Spike 97: the Southern Africa locale, on Graaff-Reinet and then Makhanda (BL-15)

Next in the order the owner agreed on 2026-12-04 (Mediterranean Europe, then Southern
Africa on Graaff-Reinet). Question: can a preset from the looks the tool has make a
town in South Africa, Zimbabwe, Zambia, Mozambique, Botswana or Namibia read as its
place? **Not on Graaff-Reinet, whose map data has almost no houses; yes on Makhanda**,
the test town the owner asked for when shown that ("Pick a new town", 2026-12-05).

## What was built

- **Preset `southern-africa-town`** (`data/presets/`): one-storey houses under
  corrugated iron (red oxide, silver, green: a new look name `roof_metal_green`, the
  stock corrugated roof tinted) or tile, a veranda on half of them, whitewash with sash
  windows and a green door, painted plaster, face brick; unmapped shops, halls,
  schools and flats capped at one or two storeys, with a low iron roof where the
  footprint takes one; stone or whitewashed churches; tin sheds; thorn bush and gum
  trees; stop as the fallback control with four-way stops; name rules in English,
  Afrikaans and Portuguese. No ground line of its own: the biome decides.
- **Locale line `southern-africa`:** ZA, ZW, ZM, MZ, BW, NA, white road markings, the
  same preset in every biome. The countries the gap check proposed for the row
  (Lesotho, Eswatini, Malawi, Angola) are not in the line: the owner's to agree.

## Graaff-Reinet: three builds, and why it could not be judged there

The lane-test copy of the map (`local/spikes/bl9b/library-gr`, left-hand, generator 31,
arid biome), three full builds from a frozen copy, each run muted and unattended in
the test copy (game state 9, no fault). Pictures: `local/shots/sa-graaff-1`, `-2`, `-3`.

- **First build:** the centre came out as plastered blocks of four storeys on sand
  with flat grey roofs: the class rule gives a large footprint without a mapped height
  several storeys. **Second (storeys capped):** a low town, right for the Karoo, but
  flat grey roofs on nearly everything. **Third (iron roofs on shops, halls and
  schools up to a hall's size):** a few red and silver ridges; most large footprints
  are too big or irregular for a pitched roof.
- **The data:** 1,585 buildings (267 dropped), nearly all large; OpenStreetMap has 440
  building outlines in the 6 km box and hardly a house, and none for the township
  north of the centre, which is open ground on the map. A look led by houses has
  nothing to show there.

## Choosing another town (the owner: "Pick a new town")

Building outlines in OpenStreetMap in a 6 km box, counted through the public Overpass
server on 2026-12-05: Graaff-Reinet 440, Oudtshoorn 68, Prince Albert 88, Cradock 133,
Beaufort West 1,200, Clarens 1,691, Montagu 2,574, Inhambane 3,875, Swellendam 4,872,
Makhanda 4,964, Luderitz 7,366, Knysna 9,177, Swakopmund 10,247, Maun 18,154,
Livingstone 23,862, Stellenbosch 25,109. **Makhanda (Grahamstown)** was picked: the
size of the first test town, a settler town with a main street, a cathedral,
iron-roofed suburbs, a university and a township in one box, left-hand. It is in
`docs/test-places.md` beside Graaff-Reinet, which stays the row's arid, Karoo map.

## Makhanda, seen in game (2026-12-05)

A new map in a private library (`local/spikes/stage1205/library`: Overture data, 6 km
box, 25 km ring, driving side left; the service and pickup scans run first), built in
full from the frozen copy with the preset and the locale line, installed in the test
copy and run muted and unattended twice. Game state 9, no fault.

- **Build:** biome temperate (Cfb), locale `southern-africa` from the country ZA,
  preset "the southern-africa locale's preset"; 6,171 buildings (553 dropped), 4,226
  of them house-sized (40 to 260 m2); heights by rule for 99 %; busiest path file 400
  navi nodes; `[traffic] mirror_lanes=1`.
- **Pictures** (`local/shots/sa-makhanda-2/`, the five 250 m cells with the most
  house-sized buildings, `pick_house_spots.py`; first set in `sa-makhanda-1`):
  - `h1_air.png`: the township east of the town: a grid of earth streets with rows of
    small houses under red and silver iron roofs, pylons across it. It reads as a
    South African township at once.
  - `h3_low.png`, `h3.png`: the town: face-brick and plastered buildings of one and
    two storeys, red, green and tile roofs, a brick church with a spire, a named shop
    front.
  - `dense2_air.png` (first set): the suburbs round a brick church, red iron roofs
    among the trees.
- **Ground:** green, the temperate biome's lawn and field. The Eastern Cape is drier
  to the eye than that; the ground is the biome's, by climate class, and was not
  changed.

## What it does not do yet

- **No Cape Dutch gable, no iron lacework on the verandas, no boundary walls, no
  shacks:** no rule or stock texture. A township house is the small house of the
  preset, not a tin shack.
- **Large footprints stay flat-roofed** where they are too big or irregular for a
  pitched roof (the centre of both towns).
- **Seen on two towns in South Africa.** Zimbabwe, Zambia, Mozambique, Botswana and
  Namibia take the same preset unseen.

## The owner's word

2026-12-05, on the three Makhanda pictures: "Makhanda looks good." The same day he had
the tracker's proposed placements finished, so Lesotho, Eswatini, Malawi and Angola
are in the locale line too (ten countries; unseen).
