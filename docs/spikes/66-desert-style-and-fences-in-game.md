# Spike 66: post-and-rail fences and the desert town style, in game

Date: 2026-11-28. Builds from commit eb2e46d (spike 65 section 7):

- `local/spikes/b63/library/maps/rural-test/build`;
- `local/spikes/b63/library/maps/socorro-new-mexico/build`.

Each was installed by hand as a spike folder. The six installed maps were not touched;
Lock Haven was switched on again afterwards.

Every launch ran muted through `tools/spikes/run_unattended.py`, with no `gta_sa.exe`
running before it and without the `report` or `ahead` commands. Plugin `0d1e5f7f`
(Dummy pool 5,000), SilentPatch loaded. **0 FAULT in all seven runs.**

Words used:

- **seen**: in a picture or the runtime log;
- **measured**: logged numbers;
- **inferred**: my reading, not checked.

## 1. Rural Test: the post-and-rail field fence (`cxreffencesld`)

**Pools at game init:** dummy **3,483 / 5,000** (as built), double-link nodes 3,976,
building 10,512, objects 0.

### Look (seen, `fences-second/fence_look.png`, `fence_air_01.png`)

- An **open post-and-rail fence**: two rails on posts, 11.6 m pieces, along fields and
  the farm road, with gaps at the ways.
- Two tones by day:
  - most pieces are dark brown, almost black in the shade;
  - some are pale grey and weathered.
- **No piece is solid black by day.** The darkest read as dark-stained wood.
- In the air view the dark and pale pieces alternate along some runs: a mixed but
  plausible look (inferred: prelit colours differ by piece).

### Cars into the fence (measured with `near` before and after)

| Hit | Seen |
|---|---|
| launched square on at **10 m/s** | the car **stopped dead** against the piece; the piece did not move (`h10`, `s66-g2`) |
| launched at **5 m/s** | stopped short of or against the piece; the piece did not move |
| launched at **20 m/s** | the piece was knocked out of place; the car carried on 5 m past the line (`s66-g3`) |
| launched at **30 m/s** | the piece was knocked out of place; the car carried on 23 m (`g3_look.png`) |
| 12 launches at **25 m/s** round the densest spot (-120, -120) | 4 pieces knocked out of place (several launches met no piece square on) |

- **So the pieces do not give way at 30 to 40 km/h.** They stop a car the way a wall does
  until somewhere between 10 and 20 m/s (36 to 72 km/h).
- The map's object.dat row is loaded (ModLoader: "Loading custom object data ...
  object.dat"):

      cxreffencesld  mass 150, turn 300, uproot 200, special collision 4 (fence part)

- Why that does not let a 1,700 kg car through at 10 m/s was not found (inferred: the
  fence-part response needs more than the uproot limit, or the row is not reaching the
  model). **Not as designed; for the fence lane.**

### Densest spot (-120, -120) (measured)

- 27 to 29 pieces within 45 m.
- Objects pool 36 at most, 91 to 500 fps in the picture frames, 0 FAULT.

### Leave and return

- After the 12 hits the last car was driven 350 m away for 30 s and the player came back
  on foot.
- The 4 knocked pieces were **still out of place**.
- The other 11 cars were still parked there, so the area had not streamed out. **Not
  settled**: it needs a longer trip with all cars gone.

### The pasture (2710, -2865) (seen, `fences-second/pasture.png`)

- Now a **yellow-green, flecked, uneven grass texture**: rougher and drier than spike
  64's smooth green.
- No grass clutter on it.

## 2. Socorro with the `sw-us-desert-town` preset

**Pools at game init:**

- building 8,843;
- dummy 2,616 / 5,000;
- double-link nodes 2,765;
- largest free block 721 MB.

**Frame rate:** on the same 4.3 km run as spike 64, **526 fps** (510 then), p99 5.15 ms,
worst 25 ms, streaming at most 101 MB.

| Check | Seen (pictures in `local/shots/desert-style/`) |
|---|---|
| Houses (-1990, 690) | **one-storey adobe and stucco houses with flat roofs and parapets**, tan and brown, beside a stone-walled two-storey house. **Dirt yards**, a sidewalk, wooden utility poles, a small palm (`houses.png`). From the air: rows of flat-roofed boxes on dirt lots, a few green trees and one green park (`houses_air_01`). Low adobe walls: not picked out at this spot |
| Downtown (-1360, -40) | a tan stucco two-storey block with rows of small windows and a grey stucco wall. The frames did not catch false fronts or porches. From the air: tan, brown and brick flat-roofed blocks, a courtyard block, a canopy (`downtown_air_01`) |
| Lit panes | at 21:00 the sky is still a sunset (summer); **at midnight a few warm panes glow on a brick block, the walls stay dark** (`midnight_air_01`). The street frames at night show no lit panes in view |
| Dusk 20:00 | **an orange sky, warm light on the adobe street** (`dusk_houses`, `dusk_street`): the real dusk look |
| Adobe-row stand-ins (98 alike) | at the densest group (-591, 1443): from the street, brown stucco boxes among other kinds (`adobe_row`); from the air, mixed with corrugated and tiled-roof sheds (`adobe_air_01`). **Not obviously repetitive here.** All stand on the ground |
| Street trees | **some palms** (small fan palms along streets) and dark leafy desert-looking trees. **The far, low-detail trees across town are still the round light-green crowns** (`downtown_air_01`, `houses_air_01`) |
| Scrub hills (2273, 266) | the same sparse dry grass tufts on tan ground; **no Joshua trees or bushes in view** at that point (`scrub.png`) |

## Work copy at the end

- No `gta_sa.exe` running.
- **Lock Haven active**; the six maps installed as before; no spike folder.
- Plugin `0d1e5f7f` in the work copy and in `plugin/build`.
- No harness files: `saearth-shots` was moved to
  `local/hold-64/harness-shots-leftover-66`.
- Any save-folder marker these runs wrote was moved to `local/hold-64/test-saves/`.
- Unchanged:
  - reports (140 lines) and their folder;
  - every save (md5 listing);
  - `saearth-user/gta_sa.set` (put back with its time);
  - Documents (listing identical).

## Files

- This note.
- Shot lists `local/hold-64/g1`..`g4.shots.txt` and `s1.shots.txt`.
- Pictures:
  - `local/shots/s66-*`;
  - `local/shots/fences-second/`;
  - `local/shots/desert-style/`.
- No code changed.
