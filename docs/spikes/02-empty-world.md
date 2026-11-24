# Empty world: removing the stock map and standing on generated ground

Not one of the five numbered spikes, but everything else depends on it. Done
unattended on 2026-11-24. Builder: `tools/spikes/emptyworld.py`.

## Result

The game boots into a world with no stock exterior, running a story-free main.scm
written by the engine itself, and the player stands on terrain tiles written by the
engine's DFF and COL writers. No limit adjuster, no Sanny Builder.

Pool use at game start, from the plugin's log:

| | Collision models | Buildings |
|---|---|---|
| Stock map | 9959 / 10150 | 9210 / 13000 |
| Empty world, 9 generated tiles | 3419 / 10150 | 288 / 13000 |

## The recipe that works

1. **gta.dat** (the mod's copy replaces the stock one): the stock file minus the
   exterior placement lines: every IPL under `maps\LA`, `SF`, `vegas`, `country`, and
   `levelmap`, `seabed`, `paths`..`paths5`, `cull`, `tunnels`, the three `occlu*`
   exterior files and `audiozon`. The interior placement files stay. **All stock IDE
   lines stay.**
2. **Shadow the stock stream placement files.** gta3.img holds 164 binary `.ipl`
   files (159 `*_streamN` files of the dropped parents and five scripted ones:
   barriers1, barriers2, carter, crack, truthsfarm). The game streams them by position
   whether or not their parent is in gta.dat. A loose file of the same name in the mod
   folder replaces each with a 76-byte empty one.
3. **Shadow the stock exterior collision archives.** 206 `.col` files in gta3.img
   serve only exterior models (6955 models). Each is replaced by a file holding one
   entry no model uses.
4. **Our own main.scm** (`saearth.scm.minimal`): names the thread, sets a few rules,
   creates the player, fades in, idles.
5. Our tiles: one model per 250 m tile with its own origin, a COL3 mesh, a normal
   draw distance (299), registered with IDE, IPL and COLFILE lines.

## What each failed attempt taught (all seen in game)

| Attempt | What happened | Why |
|---|---|---|
| Drop exterior IPL lines only | Fault at 0x405CB6 in the placement loader | Stream placement files load by position and need their parent's data |
| Also drop exterior IDE lines | "Too many objects without modelinfo structures" about 10900 times, then a fault inside ModLoader's stream plugin when the player is created | Archive files with no model definition go into a small fixed directory, which overflows |
| Keep IDE lines, drop placements | Fault at 0x0156173D building the first ped | With no exterior placements the game allocates collision for every defined model: pool 10150 / 10150 |
| Stock main.scm on the empty world | Fault when the script requests models | The story script needs exterior models |
| Interiors needed one "exterior" file | Fault at 0x405CA4 | `levelxre.ide` defines models three interior placement files use |

Earlier note corrected: the ring spike guessed the stock map leaves only a handful of
free collision models. The real figure is 191 free. The four-versus-eight result
there is not explained yet.

## Rendering notes

- A model with vertex colours and material lighting coefficients of 1.0 is blown out
  to near white. With ambient 0 and diffuse 0 the colours show, but roughly twice as
  bright as the values written. To calibrate.
- The sea still surrounds everything at Z = 0, as expected. The stock zone names
  remain ("Ganton") because the zone files are still the stock ones.

## Not done yet

- The player model is not visible: the script does not set up his clothes yet.
- Parked cars still appear from somewhere; not traced.
- Zones, radar, paths, water, timecyc are all still stock.
- The minimal script has no external script table, so shops will not work yet.
