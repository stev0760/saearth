# Writing rules for the generated story

These are the rules for every line in `data/story/` (`opening.json`, `templates.json`,
`personas.json`) and for any mission text added later. The owner set the tone on
2026-12-14, after a rewrite that had the right spirit and too much of everything. How
the files are laid out and how to edit them is in
`docs/spikes/104-story-generator-5-review.md`.

## The premise

A real place, mapped from today's data, stands inside a game set in 1992. CJ went to
sleep in Los Santos and woke up there. The Ballas arrived the same way. Nobody can say
how, and almost nobody finds it odd.

That is the joke, and it is enough. The lines do not explain it and do not wink at it.
The place being real and ordinary is what makes the game's business in it funny.

## The voice

1. **San Andreas, 1992.** Stock-game tone, generic American characters, the game's own
   world: Grove Street, Ballas, Sweet, crooked cops, Pay 'n' Spray, Cluckin' Bell.
   Nothing a person could not have said in 1992: no later slang, brands or technology.
   Nothing from another game in the series.
2. **Characters are sincere.** Each contact cares about one small thing of their own (a
   bar tab, a fence, a shift, the roof fund) and treats crime as the plain way to settle
   it. They do not know they are funny.
3. **CJ is tired and practical.** Short lines. He asks about the money, the risk and the
   way home, and he complains. He rarely jokes, and never about being in a game.
4. **Only the radio host notices the premise,** as a 1992 talk-radio crank: towns that
   appear overnight, roads that stop. He never uses a word from video games (map, spawn,
   stats, render, simulation). The opening help boxes may speak to the player, lightly.
5. **One bit per character, used sparingly.** A persona's theme (odds for the bookie,
   the clock for the trainer) shows in some lines, not in all of them. A line that is
   only a pun on the job is cut.
6. **Objectives are plain.** On-screen objective text says what to do, as the stock game
   does. At most one dry remark, and only where the place earns it. The humor lives in
   the briefings.
   A briefing promises nothing the mission does not do: no bonus it does not pay, no
   smoke or sign the player will not see ("More if you bring the ride back" and "Look
   for the smoke" were cut after the night2 validation).
7. **Understate.** Full stops, not exclamation marks. A contact says "Carl" now and
   then, not at the end of each line. Insults are rare and from the game's own stock.

## What to avoid

- Tidy pairs and labels: "grease and bad decisions", "classic motel energy".
- CJ repeating the job as a question so the contact can deliver a comeback. Once in a
  while is fine; as the shape of every exchange it is a tell.
- The same joke on a second persona.
- Lines borrowed from the base game. One is kept on purpose: the first opening box
  begins with "Aw shit, here we go again". Do not add others.

## What a line may not assume

The same line plays on every map and at any point in a save.

- **CJ has only just arrived.** He knows Los Santos, Grove Street, Sweet, the Ballas and
  the police. He remembers nothing from later in the base game's story.
- **Nothing about how the player looks:** not clothes, hair, tattoos or build.
- **Nothing about the map:** not its size, country, climate or how long a drive takes.
  Places come from the blanks; a line reads right in a village and in a city, in
  Pennsylvania and abroad.
- **Nothing about a contact beyond the role.** Contacts have invented names and no set
  age or sex; "son" from a preacher to CJ is fine, "old man" to a farmer is a guess.
  For a third person, prefer "the car", "the driver", "they" where it reads naturally.

## The mechanics

- Plain ASCII, no `#` and no `~`.
- A line fits 100 characters and a help box 200, after the blanks are filled with long
  names. Keep lines well short of that: a line that runs over loses the real name to a
  kind word ("the church").
- Blanks: `{contact}`, `{first}`, `{prev}`, `{place}`, `{place2}`, `{district}`,
  `{city}`, `{home}`. A line never puts "a" or "the" in front of `{place}`.
- A briefing is two or three lines. Each spoken line starts with its speaker
  (`{contact}:` on first sight, `{first}:` after, `CJ:`).
- A contact's first mission plays the introduction and then the job's own lines, five
  at most: a later contact's introduction gives up its third line when both do not
  fit, the story's opening keeps its three and takes only the job's first line. So a
  job's lines never assume an earlier job with this contact ("again", "last time"),
  begin with `{first}:`, and an introduction's second line reads right with the job
  straight after it.
- No line comes twice in one story: two contacts of one persona each say their own.
- A police contact's first briefing names the Ballas and a preacher's names `{city}`:
  a test relies on both.
- `engine/tests/test_story_structure.py` checks the limits; run
  `python tools/dev.py test tests/test_story_structure.py` after an edit.
- Text is written at build time. An existing map keeps its story until "Make the story
  again", and a mission edited by hand keeps that edit.

## A worked example

Before:

    Trainer: Heavy bag session over at {place} -- except the bags shoot back!
    CJ: Real funny, fool. Watch me clear 'em out.

After:

    Trainer: Pick something up for me at {place}. There may be guys waiting.
    CJ: You could've led with that.

The first is a pun on the job with an exclamation mark, and CJ answers with a quip. In
the second the trainer leaves the danger for last, because to him it is a detail, and CJ
is annoyed.
