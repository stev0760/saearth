# Spike 97: a Southern Africa look on Graaff-Reinet, first try (BL-15)

Next in the order the owner agreed on 2026-12-04 (Mediterranean Europe, then Southern
Africa on Graaff-Reinet). Question: can a preset from the looks the tool has make a
town in South Africa, Zimbabwe, Zambia, Mozambique, Botswana or Namibia read as its
place? **Answer so far: not on this town.** The preset is in the repository; no locale
names it, so maps there keep the look they had (in the arid biome the desert town).

## What was built

- **Preset `southern-africa-town`** (`data/presets/`): one-storey houses under
  corrugated iron (red oxide, silver, green: a new look name `roof_metal_green`, the
  stock corrugated roof tinted) or tile, a veranda on half of them, whitewash with sash
  windows and a green door, painted plaster, face brick; unmapped shops, halls,
  schools and flats capped at one or two storeys, with a low iron roof where the
  footprint takes one; stone or whitewashed churches; tin sheds; thorn bush and gum
  trees; stop as the fallback control with four-way stops; name rules in English,
  Afrikaans and Portuguese.
- A locale line for ZA, ZW, ZM, MZ, BW, NA with white markings was used for the test
  builds and then taken out again.

## Graaff-Reinet, seen in game (2026-12-04 and 05)

The lane-test copy of the map (`local/spikes/bl9b/library-gr`, left-hand, generator 31),
three full builds from a frozen copy, each installed in the test copy and run muted
and unattended (game state 9, no fault). Pictures: `local/shots/sa-graaff-1`, `-2`,
`-3` (six views from 65 m up, three at street level).

- **First build:** the centre came out as plastered blocks of four storeys on sand
  with flat grey roofs: the class rule gives a large footprint without a mapped height
  several storeys.
- **Second (storeys capped):** a low town, right for the Karoo, but still flat grey
  roofs on nearly everything.
- **Third (iron roofs on shops, halls and schools up to a hall's size):** a few red
  and silver ridges; most large footprints are too big or too irregular for a pitched
  roof and stay flat.
- **Why it cannot be judged here:** the map has 1,585 buildings (267 dropped), nearly
  all of them large: Overture and OpenStreetMap hold hardly any house outlines for
  this town, and none for the township north of the centre, which is open ground on
  the map. The look is led by houses (iron roofs, verandas, whitewash), and there are
  almost none to show it on.

## What is the owner's to decide

- A test town for this row that has its houses mapped (`docs/test-places.md` names
  only Graaff-Reinet for Southern Africa; a place is never picked at random).
- Whether the row should wait for a rule that puts houses where a town's residential
  land has none mapped (no such rule exists), which would help every sparsely mapped
  place.
- Until then: nothing changes for a map in these countries.
