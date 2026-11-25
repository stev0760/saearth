# Service mappings

Which real-world places suit which stock San Andreas service (Pay 'n' Spray,
Ammu-Nation, the fast-food chains, clothes shops, safe houses, respawn points, ...).
Names and tags only; no game data. Read by `saearth.generate.poi_rules`; the engine
finds this folder through `SAEARTH_SERVICES_DIR`, else as `data/services` of the source
checkout. `stock-services.txt` is the default mapping.

## Format

UTF-8 text. `#` starts a comment outside quotes; values with spaces are quoted.

    scale reference_density=300 min_density=0.25 max_density=2.0 stock_area_km2=36
    service <id> label="..." stock=N min=N max=N spacing=M entry=door|drive_in|marker|area [note="..."]
    rule <service> real|substitute <score> <condition> [<condition> ...] [variant=<name>] [note="..."]

- `service` lines come first and in priority order: when one building suits two
  services, the earlier service takes it in the default selection.
- `entry` says how the player uses the spot: `door` (a door marker into an interior),
  `drive_in` (a garage), `marker` (a spot on the ground), `area` (a site such as an
  airfield).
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
