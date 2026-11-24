# Spike 8: traffic stops at the placed traffic lights

Date: 2026-11-24. Result: works in game. Generated traffic queues at red and drives on
green at Lock Haven's signalised junctions, and the light models show the phase the
cars obey.

## Question

Spike 7 placed traffic light models at mapped signals, but the path files carried no
light bits, so cars ignored them. What do the path files need, and does the game need
anything from the light object?

## How the stock game does it

Measured on the stock files (read only, in memory) and read in gta-reversed; details
and counts in `docs/research/path-nodes-format.md`, section 4 "Traffic lights".

- The light lives on the navi node of the link that enters the junction: bits 16-17
  are the phase (1 north-south timer, 2 west-east timer), bit 14 says the light stops
  traffic arriving at the owner end (else at the other end).
- The phase is the game's light-object orientation rule on the link direction
  (north-south strictly inside 60..150 or 240..330 degrees): 1685 of 1689 stock lit
  navi nodes. The light objects use the same rule on their +y axis to pick the colour
  they show, and in 1604 of 1605 stock placements show the phase of the nearest
  parallel lit navi node.
- Cars stop in the 12 m before the lit navi node (the link midpoint), not at the
  junction. Stock lit links: median 16.8 m long, navi 8 m from the junction.
- The cycle is global (32.8 s), on game time. Nothing in the reversed stop test reads
  the light object (read in gta-reversed, which is incomplete; not tested in game:
  this run had a model on every photographed approach).

## What was built

- `saearth.generate.signals`: `phase_of_angle`, `phase_of_direction` (the game's
  rule), `assign_phases` (per junction: approaches grouped by axis, crossing roads
  alternate even when both lie in one window), `heading_for_phase`.
- Path compiler: `VehicleEdge.phase_a` / `phase_b`; phases left open are assigned per
  junction with `assign_phases`; a stop node `CompileOptions.signal_link` (16 m) before
  every lit end, so the navi node sits 8 m out.
- Props: every approach of a lit junction gets a phase
  (`PropPlan.signal_phases`); a light whose approach lies in the other window is
  turned just inside the right one; `light_phase(placement)`.
- `tools/spikes/realterrain.py --props` passes the plan's phases into the path graph
  and prints a check of lights against lit navi nodes. Lock Haven: 22 junctions, 66
  approaches, 65 lit navi nodes, none needing the other phase than its direction;
  62 lights, all showing the phase of the nearest parallel lit navi node.
- Plugin shot list: an optional seventh number per shot, the game time in ms to wait
  before the picture, and a log line per picture with the game timer, both car
  phases and the cars within 40 m of the look point: moving, stopped, and stopped
  with `CTrafficLights::ShouldCarStopForLight` true (called from the plugin).

## What was run

    bash tools/spikes/shoot.sh realterrain signals3 --lod-col         --lod-tiles "$(cat local/spikes/lod-tiles.txt)"         --ring-km 20 --far-clip 22000 --roads --water --buildings --props

Pictures: `local/shots/signals3/` and the earlier identical run `local/shots/signals2/`
(without the distance column): `signal0_t0` .. `t8` are the same view of the widest
signalised junction, 4 s of game time apart (one full cycle), then `signal1_t0`,
`signal2_t0`. Two attempts in between crashed inside `modloader.asi` before the game
loaded any map file, while another agent was rebuilding the same spike folder; the
run repeated afterwards was clean.

## Seen in game

From the log of signals3, per picture (cars within 40 m of the junction node; "held"
= stopped and `ShouldCarStopForLight` true; distance of held cars from the node):

| shot | car phase 1 | car phase 2 | cars | stopped | held | held at (m) |
|---|---|---|---|---|---|---|
| t0 | red | red | 2 | 0 | 0 | |
| t1 | green | red | 5 | 1 | 1 | 15.2 |
| t2 | green | red | 7 | 3 | 3 | 15.1 to 19.0 |
| t3 | green | red | 8 | 6 | 4 | 15.1 to 22.6 |
| t4 | red | green | 10 | 0 | 0 | |
| t5 | red | green | 12 | 2 | 0 | |
| t6 | red | green | 5 | 2 | 1 | 6.6 |
| t7 | red | red | 6 | 4 | 3 | 6.6 to 16.1 |
| t8 | red | red | 8 | 6 | 3 | 6.6 to 16.1 |

signals2 showed the same pattern (held 1, 2, 3 on phase-1 green; 0 and 1 on phase-2
green; 3 and 5 with both red).

In the pictures (signals2, the same view): on phase-1 green (t1 to t3) a queue of four
cars builds on the phase-2 road and one more on the opposite approach, and the lamp
facing them shows red; on phase-2 green (t4, t5) that lamp shows green and the queue
drives through the junction; with both red (t7, t8) cars wait again. So the colour a
lamp shows and the phase its cars obey agree. The car held 6.6 m out is on the 15 m
link between the two nodes of this dual-carriageway junction (its light belongs to
the other node). `signal1_t0` (that other node) shows cars waiting at a red lamp. No
crash.

## Problems seen

- Lock Haven has 66 lit approaches but 62 light models (4 were kept off a footpath),
  so on 4 approaches cars stop at a light nobody sees. 66 approaches gave 65 lit navi
  nodes; the missing one is either an approach that is not a traffic path (service
  road, tunnel) or a link lit at both ends where only one light fits. The build now
  prints the compiler's "lit at both ends" notes to tell; not rerun.
- Cars stop well back: the first held car stands 15 m from the junction node,
  because the game stops a car anywhere in the 12 m before the navi node and that
  node is 8 m out (stock-like). A shorter `signal_link` (say 10 to 12 m) would bring
  the queue forward; not tried.
- One collision in the junction between a turning car and a car on the crossing road
  (t8). Not investigated; turning traffic has no protected phase in the game either.
- A dual-carriageway junction is two lit graph nodes 15 m apart. The short link
  between them gets its own light (split in the middle, navi 3.75 m from each end).
  Phases are assigned per node; if one node of such a pair ever needs a flipped
  group and the other does not, the same road would get two phases. It did not
  happen in Lock Haven.

## Not tested

- Peds at the lights (crossing flag 3 is written where a footway crosses a lit link).
- Whether lights work on links whose navi node sits in another file than its owner.
- Left-hand traffic.
