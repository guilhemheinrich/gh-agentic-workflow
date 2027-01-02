# Formats: `rpg-map/1` and `rpg-scenario/1`

An adventure is two JSON files. The map is the world before play begins; the
scenario says what can happen and refers to map ids. Keys are English, ids are
ASCII kebab-case, prose is in the user's language. Neither format knows any game
system: no dice, no difficulty. Put system-specific values in a `data` object.

A complete example sits in [example/](example/).

An optional top-level `"lang"` (a tag such as `"fr"`) in either file sets the
language of the HTML map: `fr` or `en`.

## Map

```json
{"format": "rpg-map/1", "lang": "en", "nodes": [], "edges": []}
```

### Nodes: `{id, kind, name, visibility, data, gm}`

`kind` is `person`, `group`, `place`, `secret` or `party` (all player characters
as one node). `visibility` is `gm` or `players`. `data` follows the node's
visibility; `gm` never reaches players.

| Kind | Fields |
|---|---|
| person | `data.role`, `data.appearance`, optional `data.image`; `gm.history`, `gm.wants`, `gm.fears`, `gm.voiceLine`. All required except the image. |
| secret | `data.truth`, `data.stakes`, hidden while the node is `gm` |

`data.image` is a `data:` URI, or a path to a png, jpg, gif or webp file inside
the map's folder. Remote URLs are dropped.

### Ties: `{id, from, to, type, visibility, data, gm}`

A tie says what the relation is, never how one side feels.

| `type` | from → to |
|---|---|
| `foaf:knows`, `rel:*` (for example `rel:employedBy`) | person → person |
| `rpg:relates` | any pair involving a group or the party |
| `rpg:member_of` | person or group → group |
| `rpg:is_in` | person, group or party → place |
| `rpg:part_of` | place → place, group → group |
| `rpg:knows_secret`, with `data.certainty` `knows` or `suspects` | person, group or party → secret |
| `rpg:concerns` | secret → person, group or place |

### Stance: `{id, from, to, type: "rpg:stance", stance, apparent?, visibility}`

The attitude of `from` toward `to`, between persons, groups or the party:
`ally`, `enemy` or `neutral`. At most one per ordered pair, with id
`st-<from>-<to>`. No edge means "not decided", which is not `neutral`. A mutual
feeling is two edges.

`apparent` is what the players believe when it differs from `stance`: a hidden
betrayal. The GM view shows both; the player view shows `apparent`.

A player-visible edge may not touch a `gm` node.

## Scenario

```json
{"format": "rpg-scenario/1", "start": "sit-levy", "keypoints": [], "situations": [],
 "revelations": [], "clues": [], "clock": []}
```

| Object | Shape |
|---|---|
| keypoint | `{id, summary, required, situation}`, in story order |
| situation | `{id, stakes, npcMoves[], onEnter[], choices[], checks[]}` |
| npcMoves entry | `{text, when?}`: what NPCs do on their own, never what player characters do |
| choice | `{id, label, when?, effects[], leadsTo}`: no roll; the label is conditional ("If they pay") |
| check | `{id, trigger, skill, outcomes[]}`: `skill` is a free label; a check resolves once |
| outcome | `{id, degree, text, effects[], leadsTo}`: `success` and `failure` are mandatory, `partial` and others optional |
| revelation | `{id, secret?, neededBefore: [keypoint id]}` |
| clue | `{id, revelation, text}` |
| clock step | `{id, text, signal, effects[]}`: what the antagonist does if the players do nothing |

`leadsTo` is always present: a situation id, `stay` or `end`. Situations form an
acyclic graph.

### Effects

| Effect | Does |
|---|---|
| `{"set_stance": {from, to, stance, apparent?, visibility?}}` | creates or replaces that pair's stance edge. Omitting `apparent` removes the old one; omitting `visibility` keeps it (`gm` on creation) |
| `{"add_edge": {"edge": {...}}}` | adds a tie, never a stance edge |
| `{"remove_edge": {id}}` | removes an edge |
| `{"reveal": {id}}` | a node or edge becomes `players` |
| `{"give_clue": {id}}` | the only way to obtain a clue |
| `{"set_flag": {name}}` | records a fact for later conditions |

### Conditions

`when` is a list, all of which must hold: `{"stance": [from, to, value]}`,
`{"revealed": id}`, `{"clue": id}`, `{"flag": name}`.

To move a character, `remove_edge` the old `rpg:is_in` tie, then `add_edge` the
new one: the map draws a node in the first place it finds.

Ids of visible nodes and edges reach the player file, so they must not spoil
anything.

## Route log

A JSON array of choice ids, outcome ids and clock step ids, in the order they
happened:

```json
["ch-refuse", "clk-burn", "ch-read"]
```

The state at any moment is the map plus the effects of the log, in order.
Entering a situation applies its `onEnter`.

## Limits

- A situation cannot be revisited.
- Keypoints have one fixed order and one situation each.
- A secret is revealed whole. Express partial knowledge with clues or `certainty: suspects`.
- Revealing a secret does not rewrite prose: its `truth` may name a node that is still `gm`.
- The map layout is designed for up to 40 nodes.
