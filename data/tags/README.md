# Model tags

Curated tags for stock San Andreas models: model names and tags only, never game data
(no geometry, textures, numbers copied from game files or anything else from the
archives). The catalogue itself is built locally from each user's own install into
their library (`<library>/catalog/`); these files only correct and extend its
automatic classification.

## Files

Every `*.tags` file in this folder is read, in file-name order. `seed.tags` holds the
first entries, each checked by hand against the evidence (renders of the model, its
collision surfaces, flags and stock placements in a locally built catalogue).

The engine finds this folder through `SAEARTH_TAGS_DIR`, else as `data/tags` of the
source checkout.

## Format

UTF-8 text, one model per line. `#` starts a comment; blank lines are ignored.

    <model name>  key=value  key=value ...

- The model name comes first and is matched case-insensitively.
- Values with spaces are quoted: `note="two gabled buildings on one lot"`.
- Keys:

| Key | Values |
|---|---|
| `kind` | building, building_part, tree, bush, rock, street_furniture, vehicle, interior, land, road, lod, other, unknown |
| `subtype` | a free word, for example lamp, traffic_light, bench, bin, hydrant, fence, wall, bollard, mailbox, newsstand, palm, conifer, deciduous, fire_escape |
| `use` | residential, commercial, industrial, civic, mixed |
| `style` | la, sf, vegas, country (the stock city whose look the model has) |
| `whole` | whole (one complete building), block (several buildings, or buildings with their lot), part |
| `size` | tiny, small, medium, large, huge |
| `tags` | comma-separated free tags, lower case, for example `pitched_roof,brick,porch` |
| `note` | free text for people: what the model is and why the line exists |

An unknown key, kind or value is an error, so a typo is caught when the catalogue
loads. A name that is not in the user's install is reported, not an error.

## Merge order

1. The automatic classification from the catalogue build (`saearth.catalog.rules`).
2. Every `*.tags` file, in file-name order; within and across files a later line for
   the same model overrides earlier ones field by field.

A curated field always beats the automatic one and gets confidence 1.0. Setting
`kind` to a different kind drops the automatic subtype, use and whole values unless
the line sets them too. `tags` accumulate across lines.

## Adding entries

Only add a line after looking at the evidence for that model (a render, its
surfaces, where the stock map uses it). Do not bulk-generate lines from the
automatic pass: the file is worth something only because each line was checked. An
assisted pass may propose lines; a person confirms them.
