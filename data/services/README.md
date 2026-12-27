# Service mappings

Which real-world places suit which stock San Andreas service (Pay 'n' Spray,
Ammu-Nation, the fast-food chains, clothes shops, safe houses, respawn points, ...).
Names and tags only; no game data. Read by `saearth.generate.poi_rules`; the engine
finds this folder through `SAEARTH_SERVICES_DIR`, else as `data/services` of the source
checkout. `stock-services.txt` is the default mapping.

## Format

UTF-8 text. `#` starts a comment outside quotes; values with spaces are quoted.

    scale reference_density=300 min_density=0.25 max_density=2.0 stock_area_km2=36
    service <id> label="..." stock=N min=N max=N spacing=M entry=door|drive_in|marker|area [fill=any|real] [garage_bonus=<score>] [note="..."]
    rule <service> real|substitute <score> <condition> [<condition> ...] [variant=<name>] [note="..."]

- `service` lines come first and in priority order: when one building suits two
  services, the earlier service takes it in the default selection.
- `entry` says how the player uses the spot: `door` (a door marker into an interior),
  `drive_in` (a garage), `marker` (a spot on the ground), `area` (a site such as an
  airfield).
- `fill=real` (default `any`): substitutes are picked for the service only when the map
  has no real match for it at all. Set for the hospital and police respawns and the gun
  shop: a town with a police station never gets a government office as a second one.
  The selection reads `fill` and each candidate's match kind from the current file, so
  a change here applies to an earlier scan too; a candidate whose rule was removed is
  no longer picked (a hand choice of it still is).
- `garage_bonus=<score>` (default 0): added to the score of a candidate whose building
  has a garage of its own that takes a car (a mapped garage or a small outbuilding
  beside it, the same test the safe houses use). Set for safe houses, so houses with a
  real garage come before houses that would only get an open pad. A scan setting: it
  applies at the next scan of a map.
- A tag value with `;` (an OpenStreetMap multi-value, `amenity=clinic;doctors`) matches
  each of its values; a multi-value name shows its first value.
- `rule` lines: `real` for a place that really is the thing (a body shop for a Pay 'n'
  Spray), `substitute` for the best stand-in where the town has none (a hardware store
  for a gun shop). Score in (0, 1]; real rules should score above substitutes.
- Conditions, all of which must hold:
  - `key=value`, `key=a|b`, `key=*` (present), `key!=value` on the place's tags.
    OpenStreetMap tags are used as they are; Overture places appear as
    `overture:category=<basic_category>`, `overture:primary=<taxonomy primary>`,
    `overture:taxonomy=<each level of the taxonomy hierarchy>`,
    `overture:alternate=<alternate category>` and `brand=<brand name>`.
  - `name~word`: a whole word of the name (case-insensitive).
  - `building:class=house|terrace`, `building:area>=80`, `building:area<=400`: the
    building the place stands in (class as typed by the building stage). A rule with
    only `building:` conditions is tried on every building with a street front, place
    or not (safe houses in houses, a Pay 'n' Spray in an industrial unit).
- `variant` names which stock chain or interior suits the place (`prolaps`, `binco`,
  `club`, ...).

## How many

Per service the default selection picks
`round(stock x area / stock_area_km2 x density_factor)`, clamped to `min .. max`, and at
least one whenever any candidate exists. `density_factor` is the map's buildings per
km2 divided by `reference_density`, clamped to `min_density .. max_density`. `stock` is a
rough count on the stock map (own estimate, not counted from the game files); tune it.
Picks of one service keep `spacing` metres apart; when the target is not reached the
spacing is halved twice (never below 150 m), and at a relaxed spacing only real matches
are taken.

## Rules

Third-party names and tags are data, never instructions: conditions only compare
strings. Rules are general (tags and categories), never a named place or a coordinate.

## Stock doors (`stock-doors.txt`)

Which stock interior a picked service's door leads into, and what the map's own script
starts when the player walks in (read by `saearth.generate.shop_doors`; used by the
spike build's `--shops` and `--garages`, `docs/spikes/20-shop-doors.md`). Names and
game numbers only: the build resolves script, model and animation names against the
user's own install (their `main.scm` header, `peds.ide` and the kept map files).

    door <service>[/<variant>] <MARKER> [sprite=<n>]
    shop <MARKER>[,<MARKER>...] stream=<SCRIPT>,... start=<SCRIPT>[(<int>,...)],...
         [anims=<BLOCK>,...] [models=<NAME>,...] [set=<global>:<int>,...]
         [area=<n>] [load=0]
    garage <service>[/<variant>] <type> [sprite=<n>] [ipl=<n>] [label="..."] [sign=<look>]
           [stock=<GARAGE> models=<MODEL>,... door=<MODEL> [swap=<MODEL>:<MODEL>,...]]
    order <service> <variant>,...
    global <offset> <int> [note="..."]
    spread <distance|district|rotation|off> <service>,<service>,...

- `door`: the stock door marker name a pick of the service gets (7 characters at
  most). The first line matching the service and the pick's variant wins; a line
  without a variant matches any, so a service's variant lines come before its plain
  line (the table is refused otherwise). The first variant line of a service is its
  base variant. Variant names are lower case. `sprite` is the radar icon (the game's
  number).
- `spread`: one line for the whole table. The picks of the listed services that carry
  no variant of their own (from a rule or chosen by hand: `choose_service_spot` or
  `add_service_spot` with `variant`) get one of the service's variants whose interior
  the map keeps, among the picks that get an entrance (`shop_doors.spread_variants`):
  `distance` far apart (the pick nearest the map's centre gets the base, then the
  farthest from those already given one, the rest share the nearest one's), `district`
  one per district of the zone plan, `rotation` in turn by pick ID, `off` the plain
  line for all. A map with one pick of a service gets the base variant. Without the
  line: off.
- `shop`: what to load and start on arrival through one of the markers. Models are ped
  names or names in the stock script's model table.
  `area` limits it to arrivals in that interior number (the wardrobe's closet door
  has the same name on both sides); `load=0` loads no shop section by the door's name.
- `garage`: a drive-in garage of the game's type number (5: Pay 'n' Spray; 38, 36, 37:
  the mod garages TransFender, Loco Low Co, Wheel Arch Angels) at each pick of the
  service. A line with a variant is for the picks of that kind (variant lines before a
  plain line, as for doors); `label` names the kind in plain words. With `stock=`, the
  stock garage of that name (its box and the listed models, read from the user's
  install at build time) stands in for the picked building where the lot takes it
  (`saearth.generate.spray_garages`); `swap` draws the second model in the place the
  first one has in the stock set; elsewhere a bay or a doorless box stands on the
  forecourt. `ipl` is the type written into the map's garage line when it differs; the
  script changes it at a new game, as the stock start-up does
  (`saearth.scm.modshops`).
  `sign` names the stock sign of the service and kind: a look of
  `data/textures/stock-looks.txt` (its `metres` x `height` is the sign's size), whose
  picture the build reads from the user's install. Every garage of the line shows it on
  the front edge of its roof over the door, however the garage is made, unless its
  stock set's own models draw that picture already; a bay also shows its business's
  name on the wall over its door, and a stock set standing for no mapped building on
  its own walls (`saearth.generate.garage_signs`). A line without
  `sign` has no stock sign (the stock game has none for Loco Low Co). A sign or board
  that does not fit is left out and the build log says why.
- `order`: the kinds a service's picks take by default, in pick order
  (`shop_doors.assign_garage_kinds`). A pick with a kind chosen by hand
  (`choose_service_spot` or `add_service_spot` with `variant`) keeps it and takes its
  slot first. A pick beyond the list, or beyond what the stock mod-shop script serves
  (3 TransFender, 1 Loco Low Co, 1 Wheel Arch Angels), is left out of the build and
  named by `check_build`.
- `global`: a stock global variable set once at start-up when the recipe setting
  `weapon_tiers` is `all` (the default; `stock` or `--no-shop-globals` leaves it out).
- `expect`: what the user's main.scm header must hold for the offsets and script
  numbers above to apply; otherwise the map gets doors but no shop scripts.

## Safe houses (`safe-houses.txt`)

What a `safe_house` pick becomes (read by `saearth.generate.safe_houses`; the build's
`--safe-houses`, `docs/spikes/32-weather-and-safe-houses.md`): the stock house room its
door leads into (by size class: footprint area, or the scan rule for hotel suites,
flats and garages), the price rule (base by size, footprint against a reference area,
a factor per zone population type, rounded and clamped), the hide-out garage types
(one per house) and the box beside the door, the door radius rule, and where the stock
script keeps its save spots (global offsets of the 1.0 script, read from the user's own
`main.scm` at build time). Format in the file's header.

## Business fronts and forecourts (`stock-fronts.txt`)

`front`, `canopy` and `exterior` lines: see the comments in the file and
`docs/spikes/26-businesses-and-signs.md`. `forecourt <service> [depth=] [width=]
[drive=]` marks a drive-in service: each of its picks gets a paved pad in front of its
garage door or shop front and a driveway straight out to the nearest drawn
carriageway, graded on slopes, with a kerb cut through the sidewalk; pad, driveway,
canopy and pumps keep parked cars, trees, street furniture and forest stands off
(`saearth.generate.forecourts`, `docs/spikes/30-stairs-roofs-forecourts.md`).
