# Spike 83: the boreal biome on Kiruna (task BL-11)

The first of the new biomes (`docs/research/biomes-and-locales.md`, step 4): the
subarctic taiga, Koeppen Dfc, Dfd, Dwc, Dwd, Dsc and Dsd. Test town Kiruna, Sweden (Dfc;
`docs/test-places.md`), built in the dev library with the shipped code; logs, renders,
contact sheets and shots in `local/spikes/bl11/` and `local/shots/kiruna-boreal*/`
(local only: they show stock textures).

## What the biome says (`data/biomes/biomes.txt`)

A summer look. Only ground the biome changes is listed; lawns and mapped scrub keep the
stock looks, and there are no farmland rules.

| Ground | Look (stock texture) | SA surface | Why |
|---|---|---|---|
| open ground | `boreal_grass` (`sw_grass01`) | GRASS_SHORT_LUSH | muted short grass |
| steep rock | `boreal_rock` (`rock_country128`) | ROCK_DRY | grey rock |
| land cover bare | `boreal_gravel` (`cw2_mountdirt`) 2, `boreal_rock` 1 | GRAVEL, P_MOUNTAIN | gravel; bare rock with the game's boulders |
| land cover shrub | stock `scrub` | P_BUSHY | low bushes on heath |
| land cover grassland | `boreal_grass` 3, `boreal_gravel` 1 | GRASS_SHORT_LUSH, GRAVEL | grass with gravel patches |
| land cover cropland | stock `field_pasture` | GRASS_LONG_LUSH | hay meadow, not crops |
| land cover wetland | `boreal_bog` (`grassdeep1`) 2, `boreal_peat` (`desmud`, tinted dark) 1 | GRASS_LONG_LUSH, MUD_WET | wet grass and peat |
| woods | the preset's `needleleaved` mix (pine, spruce) | | conifer woods |

GRAVEL, MUD_WET and ROCK_DRY grow nothing: their plant and object columns in the stock
`surfinfo.dat` are 0 (the columns told apart by GRASS_SHORT_LUSH, plants only, and
P_MOUNTAIN, objects only, as `generate/plantbudget.py` lists them). P_MOUNTAIN is
already counted by the plant budget.

## How the looks were chosen

A contact sheet of 36 stock countryside textures (forest floors, moss and grass, rock,
scree, gravel, mud) from the user's install, `local/spikes/bl11/sheet_boreal1.png`.

**First pick, seen in game: three were blends.** `grass10_stones256` (grass with stones),
`forestfloor256mudblend` (peat) and `rocktq128` (granite with lichen) looked whole on the
sheet but are pictures of one ground fading into another (the stock map uses them at
the edge between two grounds). Tiled over open ground they show as stripes, one band
of grass and one of stones every 8 m (shots `open`, `grassland`, `peat` of
`local/shots/kiruna-boreal/`). The bog grass (`grassdeep1`) and the gravel
(`cw2_mountdirt`) read well; granite on flat ground read as cracked slabs.

**The check now used** (`local/spikes/bl11/tileable.py`): the colour drift from the top
quarter to the bottom quarter, and the seam (first row against last, first column
against last) against the mean step inside. A whole-tile picture has little drift and
seams no larger than its inside. The three blends had drift 26.7 to 27.8 and vertical
seams 1.8 to 2.4 times their inside; the looks chosen now have drift 0.2 to 5.3 and seams
within about a third of their inside. Every look above passes it.

**Second build, seen in game: no stripes.** The open ground looked olive near the camera
and pale sand from about 45 m on, with a sharp straight edge between
(`local/shots/kiruna-open/open_low.png`; from 77 m up all of it was pale). I first took
this for the one-level 128 px grass texture (`grasstype3` has no mip chain) and swapped
it for `sw_grass01` (256 px, nine levels, the stock pasture look); the third build showed
the same edge in the same place, so that was wrong.

**What it is (third build, `local/shots/kiruna-open-3/`, `kiruna-flip/`):** the edge is
the border of the next 250 m tile, and the pale ground beyond it is that tile's
**stand-in**, not its detailed ground: the detailed tile had not streamed in within the
6 s the shot waits after the camera jumps there (from inside that tile, looking back,
both tiles are olive, `flip_low.png`). The grass tufts on the pale part grow from the
collision, which is loaded. In play the detailed ground is drawn to 299 m
(`tile_distance`), so the stand-in shows only beyond that. The pale look is
itself only for that moment: the same view about 20 s later shows the tile in its own
olive (`local/shots/gl1-kiruna/open_low_w0.png`), and on Lock Haven, with longer waits,
the stand-ins beyond 299 m read in their own colours (`local/shots/gl1-lockhaven/`).
Not a fault of the map; a shot list's first view needs a longer wait (task GL-1,
closed).

The open ground keeps `sw_grass01`: it reads as muted short grass with tufts in game
(`flip_low.png`, `flip_side.png`), and a mip chain is better at a distance anyway.

## Not done yet (said plainly)

- Kiruna seen in game only in camera shots, not driven or walked.
- Woods: the preset has no birch, the commonest broadleaf of the taiga; mapped woods
  that say `leaf_type=broadleaved` get the temperate oak, elm and ash.
- Steep rock: Kiruna has almost none (0.0 % of the core), so the rock look is barely
  tested; Murmansk is the second test town.
- The boulders of P_MOUNTAIN did not show in the teleported camera shots (the known
  procedural-object limits of spike 09).
- Building preset: Kiruna keeps the north-eastern US preset until the Nordic preset
  (BL-8).
