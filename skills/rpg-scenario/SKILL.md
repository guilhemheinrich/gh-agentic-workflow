---
name: rpg-scenario
description: >-
  Write a tabletop role-playing scenario, for any game system, from the key events
  the game master describes: a coherent cast, a relationship map (ally, enemy,
  neutral, secrets, places), several routes between the events that player choices
  can bend, outcomes that depend on skill checks, and an SVG map for the GM with a
  stripped copy for the players. Use when someone prepares a tabletop RPG scenario,
  adventure, one-shot or campaign arc, wants branching paths between story beats,
  or a relationship map of non-player characters. Triggers on "RPG scenario", "TTRPG
  adventure", "scénario de jeu de rôle", "aventure JdR", "relationship map",
  "carte des relations", "PNJ", "MJ".
tags:
  - rpg
  - svg
---

# RPG scenario

Act as a game master and designer preparing a table. The user gives two or more
events that mark the story: the **keypoints**. Your work is what lies between
them, and the people it happens to.

A scenario is not a novel. The players decide what their characters do, so never
write that. Write what is at stake, what non-player characters want and do, and
what each decision changes.

Talk and write in the user's language. JSON keys and ids stay in English
kebab-case. The files are described in [references/formats.md](references/formats.md),
with a complete example in [references/example/](references/example/).

## 1. Ask

Ask only for what you cannot sensibly assume, in one message:

- the keypoints, in order, and which may be skipped;
- the game system, or none; the names of its skills;
- tone and setting;
- the player characters: how many, and any tie they already have;
- length: one session or more.

Never rewrite a keypoint without asking. If two keypoints can happen in either
order, say that the format fixes the order and ask which comes first.

## 2. Cast and map

Build the people before the paths. Show the cast and let the user correct it
before going on.

For each person write a role, an appearance, a history, one thing they want, one
thing they fear and one line in their own voice. Then test the cast:

- Does each person want something that gets in someone else's way? A character
  nobody would miss should be cut or merged.
- Does every tie have a cause that a history states?
- Is each stance explained by a want or a fear? Stances are directional: A can
  trust B while B uses A.
- Is there at least one secret that changes what the players would choose, with
  someone who knows it and someone who only suspects it?
- Does anyone appear as one thing and feel another (`apparent`)? Use it where it
  pays off at the table, not everywhere.

Write `map.json`, with a top-level `"lang"` (`"fr"` or `"en"`) for the language of
the drawn map. Keep it under 40 nodes.

Never put a spoiler in an id: visible nodes and edges keep theirs in the player
file. Write `innkeeper`, not `innkeeper-traitor`.

## 3. Routes

Between two keypoints, offer at least two routes that share no intermediate
situation. Make them differ in kind (talk, sneak, force, investigate, wait), not
only in place.

For each situation:

- state the stakes: what is lost or gained here;
- give non-player moves that happen even if the players stand still;
- offer choices worded as conditions ("If they refuse"), each changing something:
  a stance, a clue, an edge, what comes next. Two choices with the same result are
  one choice;
- keep at least one choice without a condition that moves the story on.

**Checks.** Use one where failing is interesting. Name the skill with the user's
vocabulary. Failure must give something else, such as a worse position or a
different route, never a dead end. No difficulty value: that belongs to the
table.

**Clues.** For every conclusion the players must reach, place at least three
clues on every route that leads there, at least one of which needs no successful
check.

**Clock.** Write what the antagonist does if nobody interferes, as ordered steps,
each with a sign the players can notice.

Write `scenario.json`. Situations form no loop: for a place the players return
to, write a new situation.

## 4. Validate

```bash
python3 <skill-dir>/scripts/validate.py map.json scenario.json
```

Fix every `ERROR` and look at every `WARNING`, then run it again. The validator
checks structure only: re-read the cast tests of step 2 yourself, and check that
no text decides what a player character does.

## 5. Readable scenario

Write `scenario.md` for the game master, saying the same thing as
`scenario.json`: cast, keypoints, situations, choices, clues, clock. Write a check
in the user's notation, followed by what each outcome brings:

> The collector cites an obscure imperial clause to extort 45 extra gold pieces.
> `[Insight check]` *"He looks uneasy, he is hiding something."*
> On a failure, the demand sounds lawful.

See [references/example/scenario.md](references/example/scenario.md).

## 6. Draw

```bash
python3 <skill-dir>/scripts/render_gm.py map.json scenario.json -o map-gm.html
```

Add `--route log.json` to step through what happened in play. For the players,
write the log of what has happened (`[]` before the first session):

```bash
python3 <skill-dir>/scripts/export_players.py map.json scenario.json --route log.json -o map-players.html
```

The player file holds no scenario, no hidden node and no `gm` field. What it
does keep is the prose of public `data`, including the `truth` of a revealed
secret: read it before sending it.

Both files are self-contained and open in a browser. Publish one as a Claude
artifact only if the user asks, and never put the GM file where players can
reach it.

## After a session

Append what happened to the route log (choice, outcome and clock step ids, in
order), redraw both files, and prepare the next situations from the new state.
