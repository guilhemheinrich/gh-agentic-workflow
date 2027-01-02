# Feature Specification: `rpg-scenario` skill

**Feature Branch**: `018-rpg-scenario-skill`
**Created**: 2026-12-30
**Status**: Draft
**Input**: Help a game master or designer write tabletop RPG scenarios, for any game system. The user describes two or more events (keypoints); the skill proposes several paths between them that player choices can bend, contingencies that depend on a skill check, detailed and coherent characters, a reusable relationship map in JSON (FOAF-inspired, with controlled ally / enemy / neutral links, shared secrets and places), and a Claude artifact template that draws the map in SVG.

## Context

No existing project covers the whole need:

| Source | Borrowed idea | What it lacks here | Licence |
|---|---|---|---|
| [relationship-map-instance](https://github.com/guilhemheinrich/relationship-map-instance) | person, group, place; hostile / friendly / neutral; link rules | secrets, scenario, direction on `connait` | none declared |
| [adventure-graph](https://github.com/openfantasymap/adventure-graph) | secrets, clues, visibility, GM-only block, automated checks | typed stance between NPCs | Apache-2.0 code, CC BY 4.0 model |
| [gm-apprentice](https://github.com/AntTheLimey/gm-apprentice) | directional tone, the closest precedent for stance | a JSON map | CC BY-SA 4.0 |
| [rpg-prep](https://github.com/Stevesibilia/rpg-prep) | prepare pressures, never player actions; antagonist clock | a data format | none detected |
| [The Alexandrian](https://thealexandrian.net/wordpress/8122/roleplaying-games/node-based-scenario-design-collectors-edition) | node-based design, Three Clue Rule | method only | ideas only |

Decision: an independent format. No code or text is copied from these sources. Compatibility with `ofm-adventure/1` is not a goal of this spec.

## Requirements

### Files

- **FR-1.** An adventure is two JSON files: a map (`rpg-map/1`), which is the initial state of the world, and a scenario (`rpg-scenario/1`), which references map ids. Keys are English, ids are ASCII kebab-case, and prose is in the user's language. An optional top-level `lang` (`fr` or `en`) in either file sets the language of the drawn map.
- **FR-2.** Both formats and every rule below are independent of any game system: no dice notation and no difficulty value. A free `data` object is the only place for system-specific additions.

### Map

- **FR-3. Nodes**: `{id, kind, name, visibility, data, gm}`. `kind` is `person`, `group`, `place`, `secret` or `party` (the player characters as one node). `visibility` is `gm` or `players`. `data` follows the node's visibility; `gm` never reaches players. A person carries `data.role`, `data.appearance`, an optional `data.image` (URI, embedded as a data URI in the artifact), `gm.history`, `gm.wants`, `gm.fears` and `gm.voiceLine`. A secret carries `data.truth` and `data.stakes`, hidden while the node is `gm`.
- **FR-4. Ties**: `{id, from, to, type, visibility, data, gm}`. A tie says what the relation is, never how one side feels.

| `type` | from → to |
|---|---|
| `foaf:knows`, `rel:*` | person → person |
| `rpg:relates` | any pair involving a group or the party |
| `rpg:member_of` | person or group → group (`foaf:member` runs the other way, so it is not used) |
| `rpg:is_in` | person, group or party → place |
| `rpg:part_of` | place → place, group → group |
| `rpg:knows_secret` (`data.certainty`: `knows` or `suspects`) | person, group or party → secret |
| `rpg:concerns` | secret → person, group or place |

- **FR-5. Stance**: a separate edge, `{id, from, to, type: "rpg:stance", stance, apparent?, visibility}`, between persons, groups or the party. `stance` is `ally`, `enemy` or `neutral`: the attitude of `from` toward `to`. There is at most one per ordered pair, with id `st-<from>-<to>`. No edge means "not decided", which is not `neutral`. A mutual feeling is two edges.
- **FR-6. Hidden betrayal**: `apparent` is what the players believe when it differs from `stance`. The GM view shows both. The player view shows `apparent` as the stance and drops the field.

### Scenario

- **FR-7a. Start**: `start` is the id of the situation where play begins; it may precede the first keypoint.
- **FR-7. Keypoints**: an ordered array of `{id, summary, required, situation}`. The array order is the story order. Each keypoint has exactly one situation. The skill never rewrites a keypoint without asking. Keypoints that may happen in either order are out of scope.
- **FR-8. Situations**: `{id, stakes, npcMoves[], onEnter[], choices[], checks[]}`. `npcMoves` entries are `{text, when?}` and say what NPCs do on their own, never what player characters do. A path is a route through situations, not a stored list.
- **FR-9. Choices** (no roll): `{id, label, when?, effects[], leadsTo}`. The label is conditional ("If they pay").
- **FR-10. Checks**: `{id, trigger, skill, outcomes[]}` with `skill` a free label. Each outcome is `{id, degree, text, effects[], leadsTo}`. `success` and `failure` are mandatory; `partial` and other degrees are optional. A check resolves once.
- **FR-11.** `leadsTo` is always present: a situation id, `stay`, or `end`. Situations form an acyclic graph.
- **FR-12. Effects**: `set_stance {from, to, stance, apparent?, visibility?}` creates or replaces the stance edge of that pair (an omitted `apparent` removes the old one; an omitted `visibility` keeps it, or `gm` on creation); `add_edge {edge}` (a tie as in FR-4, never a stance edge); `remove_edge {id}`; `reveal {id}` (a node or edge becomes `players`); `give_clue {id}`; `set_flag {name}`.
- **FR-13. Conditions**: `when` is a list, all of which must hold, of `{stance: [from, to, value]}`, `{revealed: id}`, `{clue: id}` or `{flag: name}`.
- **FR-14. Route log**: an ordered array of choice ids, outcome ids and clock step ids. The state at any moment is the map plus the effects of the log, in order; entering a situation applies its `onEnter`.
- **FR-15. Revelations and clues**: a revelation is `{id, secret?, neededBefore: [keypoint id]}`; a clue is `{id, revelation, text}`. The only way to obtain a clue is a `give_clue` effect.
- **FR-16. Clock**: ordered antagonist steps `{id, text, signal, effects[]}` for what happens if the players do nothing. The GM decides when a step fires and logs it.

### Validator

- **FR-17.** `scripts/validate.py` (Python 3, standard library) rejects, with the offending id:
  - a dangling id; a tie or stance that breaks FR-4 or FR-5; a person missing a field FR-3 requires (`image` excepted);
  - a situation with no unconditional choice whose target is not `stay`, or a `leadsTo` outside FR-11; a cycle;
  - `end` reachable from `start` without passing through every required keypoint, in order; an optional keypoint that no route goes around;
  - fewer than two routes, with no intermediate situation in common and at least one each, between consecutive required keypoints;
  - an outcome or choice, including a failure, from which the next required keypoint is unreachable;
  - a revelation for which some route from `start` to its `neededBefore` keypoint offers fewer than three clues, or none outside a successful check;
  - a player-visible edge touching a `gm` node; an empty clock.

  Two sets of routes are used. "A way forward exists" (the two-route and reachability rules) counts only unconditional choices and check outcomes, so a condition is never the sole way forward. Cycle, bypass and clue rules count every choice, conditional ones included. A route **offers** the clues of each situation it crosses before the target: `onEnter`, check outcomes, and the choices that lead to `stay` or to the next situation on that route.
- **FR-18.** It warns when two choices of a situation have the same target and the same effects.

### Readable scenario

- **FR-24.** The skill also writes the scenario as a Markdown document for the GM, in the user's language, saying the same thing as `scenario.json`: cast, keypoints, situations, choices, clock. A check is written in the user's notation, for example: *The collector cites an obscure imperial clause to extort 45 extra gold pieces.* `[Insight check]` *"He looks uneasy, he is hiding something."*, followed by what a failure brings.

### Artifact

- **FR-19.** One self-contained HTML template, data embedded, no external library, drawing the map in SVG: one column per place (plus "nowhere"), nested places as nested frames, groups as tags on members, secrets as dashed diamonds in a bottom band.
- **FR-20.** Stance is shown by colour **and** line pattern, with an arrowhead; a tie is thin grey. When `apparent` differs, both are drawn and labelled.
- **FR-21.** The GM file filters by kind and stance, focuses a node's neighbourhood on click, and replays a route log.
- **FR-22.** `scripts/export_players.py --route <log>` writes a static snapshot: effects applied, then `gm` nodes, `gm` edges, edges touching them, every `gm` object and `apparent` resolved as in FR-6. The player file contains no scenario, effect or clock. Data is removed, not hidden. The GM file is written by `scripts/render_gm.py`, with an optional `--route`.

### Skill

- **FR-23.** `skills/rpg-scenario/` holds `SKILL.md` (the method: ask for keypoints, system and tone; propose the cast and map, then the paths; validate; write the readable scenario; draw), `references/` (the formats), `templates/`, `scripts/`, and is registered in `asset-registry.yml` as `AGENTS.md` requires.

## Scope: OUT

- Import from `relationship-map-instance` and import or export of `ofm-adventure/1`. For a later importer: `Personne`, `Groupe`, `Lieu` map to `person`, `group`, `place`; `est dans` to `rpg:is_in`; `appartient à` to `rpg:member_of` or `rpg:part_of`; `connait` to two ties; `Hostile` and `Amicale` to stance edges. `Neutre` is that project's default, so it imports as no stance.
- Game-system adapters, combat statistics, maps of places.
- Editing the map inside the artifact.

## Known limits

- The validator checks structure. Whether characters are coherent and choices matter rests on the method in `SKILL.md`.
- A revealed secret's `truth` may name a node that is still `gm`; no rule reads prose.
- A secret is revealed whole. Partial knowledge is expressed with clues or `certainty: suspects`.
- A situation cannot be revisited: the graph is acyclic.
- Keypoints have one fixed order and one situation each.
- The layout is designed for up to 40 nodes.

## Success criteria

- The fixtures in `fixtures/` pass the validator.
- Each rule of FR-17 has a test with a fixture broken in that one way.
- The player export of the fixtures, for the empty route log and for `[ch-refuse]`, contains no value of any `gm` object, no `gm` node or edge and no `apparent` field, and shows the innkeeper as `ally` of the party. After a `reveal`, the revealed node's `data` is player content, even where its prose names a hidden character.
- The skill produces the readable Markdown scenario for the fixtures, with the `c-insight` check in the FR-24 notation.
- The template renders the fixtures with no console error.
