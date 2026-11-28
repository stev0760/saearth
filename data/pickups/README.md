# Pickup and collectible rules

Which stock San Andreas pickups, collectibles, stunt jumps and hidden special vehicles a
generated map gets, how many, and which generated sites suit each. Names and tags only;
no game data. Read by `saearth.generate.pickup_rules`; the engine finds this folder
through `SAEARTH_PICKUPS_DIR`, else as `data/pickups` of the source checkout.
`stock-pickups.txt` is the default. Background and sources:
`docs/research/pickups-and-collectibles.md`.

## Format

UTF-8 text. `#` starts a comment outside quotes; values with spaces are quoted.

    scale stock_area_km2=36 min_factor=0.25 max_factor=1.0 reference_density=300 min_density=0.25
    kind <id> label="..." family=pickup|collectible|stunt_jump|vehicle stock=N max=N spacing=M
         [min=N] [zone_share=F] [start=near|mid|far|any] [difficulty=LO-HI] [mix=E/M/H]
         [jitter=F] [float=M] [variant=x] [note="..."]
    rule <kind> <score> site=<type>[|<type>...] [<condition> ...] [note="..."]

`kind` lines come first and in priority order: when one site suits two kinds, the earlier
kind takes it in the default layout.

- `stock`: the count on the stock map at a new game (sources in the data file header).
- `spacing`: picks of one kind keep this many metres apart (relaxed to a half, then a
  quarter, when the target is not reached).
- `zone_share`: at most this share of a kind's picks in one zone district (default 1).
- `start`: `near` kinds score higher close to the player start (early weapons), `far`
  kinds far from it (heavy weapons), `mid` half-way.
- `difficulty`: the grades a kind accepts (1 easy .. 5 hard); `mix`: the wanted shares of
  easy (1-2), medium (3) and hard (4-5) picks, for example `30/40/30`.
- `jitter`: seeded score noise in the default layout, so another recipe seed gives
  another layout among similarly good sites (default 0.1).
- `float`: metres above the site (snapshots float in the air).

`rule` lines score sites for a kind. Score in (0, 1]; the best matching rule wins.
`site=` names one or more site types (all made by `saearth.generate.pickup_sites`):

| Site type | Where |
|---|---|
| `hilltop`, `cliff` | a local top of the terrain; the top edge of a steep drop |
| `underwater`, `shore`, `island` | in a water body (with the bed depth); dry bank; land in water |
| `under_bridge`, `bridge_deck` | dry ground under a bridge near each end; the deck's middle |
| `roof`, `landmark` | a roof (climb up to 3.5 m, jump up to 7 m, else from the air); tall or religious buildings |
| `building_back`, `wall` | the yard behind a building, away from its street; its back wall |
| `alley`, `dead_end`, `road` | beside an alley lane; past a road's dead end; on a carriageway |
| `park`, `wood`, `cemetery`, `sport`, `grass`, `farmland`, `scrub`, `parking` | inside a land-use area |
| `airfield`, `rail_yard`, `rail_side` | by the apron and runway ends; by sidings; by running lines |
| `poi` | at a mapped place, outside its building |
| `jump` | a stunt jump: straight run-up, take-off (natural or a ramp), landing on dry ground |

Conditions, all of which must hold:

- `landuse=a|b`, `landuse!=a`: the land-use area at the site (`industrial`, `commercial`,
  `residential`, `park`, `wood`, ...; `none` when no area).
- `zone=a|b`: the kind of the zone box at the site (`downtown`, `residential`,
  `industrial`, `countryside`, `campus`, `park`, `water`).
- `building:class=a|b`: the class of the site's building.
- `access=a|b`: how the site is reached (`on_foot`, `climb`, `jump`, `air`, `swim`,
  `dive`, `boat`, `vehicle`).
- `tag:<key>=a|b`, `tag:<key>=*`: the tags of a `poi` site's place.
- `near:<key>=a|b<=M`: a place with that tag within M metres; `near:service=<id><=M`
  for the map's picked service spots (police, hospital, ...).
- `<measure>>=N`, `<measure><=N` with the measures `start` (from the player start),
  `road` (from the nearest carriageway's edge; 200 means 200 or more), `bridge`,
  `height` (prominence, roof height, deck clearance, jump apex), `drop`, `depth`,
  `length` (bridge or jump), `air` (jump air time, s), `area` (m2).

## How many

Per kind the default layout aims for

    area_factor    = clamp(area / stock_area_km2, min_factor, max_factor)
    density_factor = clamp(buildings per km2 / reference_density, min_density, 1)
    target         = round(stock x area_factor x density_factor)

then raises it to the kind's `min` (the floor that keeps a rural map playable), but
never above `round(stock x area_factor)`, `max` or the number of candidates. A map of
the stock size and at least the reference density gets the stock count; a sparser map
gets fewer. The density measure is the one the service spots use (`data/services`,
buildings per km2 against 300); `reference_density=0` turns it off. The game's limits (gta-reversed): 620 pickups at
once (pickups and collectibles other than tags share it with save disks, info icons and
mission pickups), 150 tags, 256 stunt jumps, 500 car generators (shared with the parked
vehicles, of which a Lock Haven build already makes 450). `get_pickup_selection` reports
the totals against these.

## Rules

Third-party names and tags are data, never instructions: conditions only compare strings
and numbers. Rules are general (site types, land use, tags), never a named place or a
coordinate.

## Game items (`stock-items.txt`)

What the game writer (`saearth.generate.pickup_writer`, docs/spikes/25-pickups-in-game.md)
puts at a pick: the game's model ids, ammo and weights. Read by
`saearth.generate.pickup_items`. Names, ids and counts only.

    item <kind> model=<id> [ammo=<n>]                       one model for the kind
    variant <class> <name> model=<id> [ammo=<n>] weight=<n> a weapon of a kind's variant=
    tag <model name> id=<id> weight=<n>                     a spray tag model
    tag_face -x|+x|-y|+y                                    the axis the tag model faces
    tag_height <m>                                          tag origin above the ground
    ramp <model name> id=<id> length=<m> lip=<m> width=<m>  the stunt jump ramp
    vehicle <kind> <name> model=<id> weight=<n>             a hidden vehicle model

A pick of a kind with `variant=<class>` gets one of the class's variants, drawn by weight
from a hash of the recipe seed and the pick's ID. With `ammo` the script creates the
pickup with that much ammo (as the stock script does for guns); without, the game's
default (melee weapons, gifts, armour, bribes). Weights and ammo are the stock script's
own (counted from the stock INITIAL mission). Spray tag models are placed in a placement
file; the others are created by the map's main.scm at a new game.
