# Notion template — Daily Tiger / Hebdo Tiger (individual entry)

Shared by `report-daily` and `report-hebdo`. This file is the single source of truth
for what gets published in the Notion database "Daily Tiger". Everything is written in
French, in the first person ("j'ai fusionné", "j'attends"), for a reader who has two
minutes: a manager or a colleague from another team.

Reference entries to imitate (same database, written for Julien):

- Daily: https://app.notion.com/p/43028a7bca15816e9921deaa0b547c60 (Daily Tiger — mardi 08/12/2026)
- Hebdo: https://app.notion.com/p/42f28a7bca158118a0b4dd5ecf02fa96 (Hebdo Tiger — lundi 07/12/2026)

## Destination

- Database page: https://app.notion.com/p/c2644454b79a4418adef4c3a207f165e
- Data source: `collection://c8ac8d38-d3a3-4528-a6b1-68377549ed3f`
- One row per contributor and per edition. Never write a row for someone else.
- Before the first write of a session, fetch the data source once to confirm the exact
  property names and the allowed options of `Projets` and `Attendu de` (they change).
- Before writing page content, read the Notion-flavored markdown spec
  (`notion://docs/notion-flavored-markdown-spec`, through the Notion `fetch` tool).

## Idempotency

`Clé Tiger` is the stable key. Query the data source for a row with that key first:

- found -> update its properties and replace its content;
- not found -> create it.

Key format: `individuel:<daily|hebdo>:<YYYY-MM-DD, Paris date of the edition>:guilhem`
(team rows use the prefix `equipe:`; the "Bilans individuels" view lists every row whose
`Contributeur Tiger` is filled). If a row of Guilhem already exists with another key
shape, copy that shape instead and say so in the final message.

## Properties

| Property | Value |
|---|---|
| Édition (title) | `Daily Tiger — mardi 09/12/2026 (Guilhem)` or `Hebdo Tiger — lundi 14/12/2026 (Guilhem)`. Weekday in lowercase, date `DD/MM/YYYY`. |
| Date | The edition day (Paris), a date without time. |
| Type Tiger | `Daily individuelle` or `Hebdo individuel`. |
| Contributeur Tiger | `guilhem` |
| Clé Tiger | See above. |
| Résumé | ONE sentence, the headline (see below). |
| Projets | Projects named in the edition, among the EXISTING options only (Hub, Broker PA, Calendar, Notifications, ...). Never invent an option. |
| Attendu de | People whose answer or gesture is awaited, among the existing options. Empty if nobody. |
| Décision à prendre | The one decision posed to the audience, or empty. |
| Panne en cours | Checked only if a source reports an ongoing outage. |
| Artefact | Public URL of a published page, only if one was really published. Otherwise empty. |

Headline (`Résumé`), a single sentence:

- Daily: `Hier et cette nuit, <what moved, with versions>; aujourd'hui, l'enjeu est <the one thing that matters>.`
- Hebdo: `La semaine dernière, <what moved>; cette semaine, l'enjeu est <the one thing that matters>.`

## Page content, in this order

```
## En tête
<the headline sentence, then one figure if useful: "14 PR fusionnées, 9 tickets Done">

## À retenir
- <3 bullets at most: what a hurried reader must keep>

## Réunions
- <title as a Notion link> — <time>, <participants> : <2-3 lines said/decided, asks for Guilhem>
(or "Aucune réunion.")

## Arrivé en recette
- <application> <version or image rc-NNN> — <date> — PR concernées (#NN dépôt)
(or "Rien.")

## Arrivé en production
- <application> <tagged version 1.2.3> — <date> — PR concernées
(or "Rien.")

## Ce que j'ai porté
### <chantier>
- Statut : En cours | Terminé | Bloqué | À faire
- Porteur : Guilhem
- Fait : <1-2 plain sentences: what it changes for a user or a developer>   (hebdo: "Semaine écoulée")
- Prochain pas : <1 sentence>
- Preuve : <PR (repo + number, state, CI), tickets and statuses, image or version seen; say what is NOT proven>
- Ticket : [TT-1234](https://linear.app/septeo-proptech/issue/TT-1234)

## Sujets en suspens
- <what stays open: unverified switch, ticket still in Backlog although its PR is merged, PR without review>

## Attendu des participants
- <who must do what, by name> (or "Aucun nouvel attendu nominatif vérifié.")

## Sources
<systems really read, and what is "non vérifié">
```

A "chantier" is a business or technical subject a reader understands, not a repository.
Mechanical PRs (dependency bumps, registry switch) go into one shared chantier and are
never counted as business deliveries.

## Evidence rules (the same as the reference entries)

- "Fusionné" is not "livré", and "image servie" is not "trafic validé". Always keep apart:
  merged / in recette / in production / verified.
- A deployment is stated only if the Watcher tool or Argo CD shows it. Never infer a
  deployment from a merge. A source that could not be read is written `non vérifié`, with
  its name.
- One line per fact, sourced by a link. No hash, no invented impact, no superlative.
- Rephrase PR titles; keep the PR number in "Preuve".
- Never write a secret, a token, a password or a private ticket (team `GTE`) in the page.
  The database is read by the whole team.
