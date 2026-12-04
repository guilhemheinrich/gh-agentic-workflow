---
name: linear-project-artifact
description: >-
  Build the same shareable project-tracking page, from one project to the next, as a
  Claude Artifact for a Linear project, for a product reader: a "compte-rendu" chapter
  first (status, verdict, blocking points, risks, next steps, written by the agent from
  measured facts), then one central card whose tabs are the milestones, with dropdown
  filters (status, ticket type, label, each with a check-all box) and, under the tabs, the
  progress, counts and ticket table of the selected milestone. No dependency graph: that
  stays a developer tool (`linear-atlas`). The facts come from the `linear-atlas` CLI
  (`linear_deps.py`, keys read from `~/.config/linear`), the page comes from a fixed
  template, and the judgment sits in a small `narrative.json` that the build step validates
  against the project. Use when asked to build, refresh or share a Linear project's progress
  page, "suivi de projet", "où en est le projet", "artefact Linear", "compte-rendu du
  projet", or to republish an existing project artifact. Triggers on "Linear project
  artifact", "project status artifact", "suivi de projet Linear", "artefact de suivi",
  "tableau de bord Linear", "partager l'avancement du projet", "linear-project-artifact".
license: Apache-2.0
tags:
  - linear
  - process
  - workflow
---

# Linear project artifact — one page, always the same shape

Where [`linear-atlas`](../linear-atlas/SKILL.md) draws and checks a project for the person
running the session (including its dependency graph), this skill turns the same data into
**a page for a product reader**: one Claude Artifact whose layout never changes, so a reader
finds the same chapters in the same place for every project. What a ticket type or a
milestone means is [`linear-semantics`](../linear-semantics/SKILL.md).

## What the page contains (fixed order)

| Chapter | Source | What it holds |
|---|---|---|
| Compte-rendu | `narrative.json`, written by the agent | status pill (`on_track`, `at_risk`, `blocked`), one-sentence verdict, summary, blocking points with the next action, risks, next steps |
| Filtres (left sidebar) | derived from the tickets of the selected tab | three compact dropdowns with checkboxes, each with a "Tout cocher / décocher" box on top: **Statut**, **Type** (the Linear "Type" label group) and **Label** (every other label, shown `group/name`). Every value starts checked. Under 900px the sidebar stacks above the content |
| Favoris (left sidebar, above the filters) | the viewer's own stars | a toggle button "★ Favoris" with a visible count of the starred tickets present in the data; pressed, it shows only starred tickets, combined with the tab and the Statut / Type / Label filters. Every table row starts with a ☆/★ button (first column) to follow or unfollow the ticket |
| Avancement par jalon | `graph.json`, `report.json` | **one central card**: tabs (one per milestone in Linear's order, plus "Tous les jalons"), then for the selected tab its sentence from `narrative.milestones`, a progress bar, counts (done, in progress, to do, canceled) and the ticket table |

Filters are dropdowns, never chips and never a separate card. Filters and tab drive the counts,
the progress bar and the table together. The dependency graph and the "blocked by / blocks"
columns are not in the page on purpose: too heavy for a product reader. Blocking points live
in the compte-rendu, in words.

**Remembered selection.** The active tab and every filter are kept per viewer, per project, in
the browser (`linear-report:<project URL>`, else the project name), so visiting another
project and coming back changes nothing. Rules that keep it from resetting:

- Nothing stored is pruned. A tab or a value missing from today's data (the live refresh can
  know a milestone the snapshot does not, or the reverse) is shown as "all" / ignored for
  display only; the remembered name stays and applies again when the data has it.
- "Tout décocher" only touches the values of the tab on screen; what was unchecked for other
  tabs is kept.
- Favourites (ticket ids) and the "Favoris" toggle are stored in the same per-project entry,
  so they survive a reload and the live refresh. A starred ticket missing from the data (deleted,
  moved, live not loaded) is neither counted nor shown, never crashes, and stays stored: it
  reappears starred if the data has it again.
- Storage goes localStorage, then sessionStorage, then page memory. When the sandbox refuses
  storage the sidebar says so ("Sélection non mémorisée…") instead of failing silently.

Tests: `python -I -m unittest discover -s skills/linear-project-artifact/tests -p 'test_*.py'`
(Docker, python:3.12-slim) covers the report. The page behaviour (sidebar, filters together,
persistence, live refresh, broken storage) runs in jsdom with
`sh skills/linear-project-artifact/tests/run-browser-tests.sh` (Docker, needs network for
`npm i jsdom`); the Python suite skips that part when Node is absent.

## Run it

Docker only. Credentials are read by `linear_creds` from `~/.config/linear/<workspace>.env`,
then `LINEAR_API_KEY`, then `~/.config/linear/env`; mount the folder read-only, never put a
key on a command line or in a chat.

```bash
# 1. facts: one read of the project -> graph.json, report.json (and project.svg, for you)
docker run --rm -v "$PWD":/work -v "$HOME/.config/linear":/root/.config/linear:ro \
  -v "$PWD/linear-report":/out -w /work python:3.12-slim \
  python -I skills/linear-project-artifact/scripts/project_report.py collect \
  "https://linear.app/<workspace>/project/<name>-<slugId>" --out /out

# 2. judgment: the agent reads report.json and writes linear-report/narrative.json (below)

# 3. page: template + facts + narrative -> report.html (one complete HTML document)
docker run --rm -v "$PWD":/work -v "$PWD/linear-report":/out -w /work python:3.12-slim \
  python -I skills/linear-project-artifact/scripts/project_report.py build --out /out
```

Run from the repository root; adjust the script path if the skill is installed elsewhere.
Descriptions are **not** fetched: the page is meant to be shared, and descriptions can be
sensitive. `collect --from-json FILE` replays a `linear_deps` JSON without the API (tests,
demos).

## The judgment: `narrative.json`

Read `report.json` (counts, progress per milestone, `open_blockers`, `waiting`,
`unassigned_open`, `cycles`) and write, in the user's language (French in practice):

```json
{
  "status": "at_risk",
  "headline": "One sentence: where the project stands and what holds it back.",
  "summary": ["Two or three short paragraphs of what the numbers say."],
  "blockers": [{"id": "TT-1680", "why": "what it blocks", "next": "who does what"}],
  "risks": [{"id": "TT-1851", "text": "optional id, then the risk"}],
  "next": ["The two or three moves that unblock the most."],
  "milestones": {"<exact milestone name>": "One sentence shown when that tab is selected."}
}
```

Rules that keep it trustworthy:

1. **Every figure comes from `report.json` or `graph.json`**, never from memory. Recompute
   nothing by hand: 62 done of 85 (14 canceled or duplicate out of the 99) is `progress_pct`.
2. **`build` refuses a narrative** whose `status` is unknown, whose `headline` is empty, that
   names an id absent from the project, or that gives a sentence to a milestone the project
   does not have. A refused build prints the offending values.
3. **A blocker is an open ticket that holds other open tickets** (`open_blockers`), ranked
   by how many it holds. Name the convergence point when several chains end on one ticket.
4. **Say what is not started**, with the status as Linear shows it (`Backlog` is not
   progress). An empty list is written as such, never padded.
5. One sentence per milestone, in plain words a product reader follows; ticket ids only
   where they help to find the ticket. No secret, no description text, no personal detail
   beyond the assignee Linear shows.

## Live layer and static fallback

The page embeds a **snapshot** (facts at build time) and upgrades itself to **live** data
when the viewer's own Linear connector is usable. No token is ever in the page.

- On load: `await claude.use("mcp")`. `null` (no connector API) leaves the snapshot, badge
  "Instantané". Otherwise `callTool("Linear", "list_issues", {project, limit: 250, fields, cursor})`
  loops on `hasNextPage` / `cursor`, then the tabs, filters, counts and table are re-rendered
  from the live tickets (badge "Live · hh:mm", button "Rafraîchir").
- **Auto refresh**: a header selector "Auto" (Off / 30 s / 60 s / 5 min, default 60 s) re-runs
  the same paged fetch on a plain `setInterval`, chosen over `claude.use('mcp').watchTool(...,
  {refetchInterval})` because the fetch is a cursor loop (250/page) that a single-call watcher
  does not express, and the timer is simpler to pause and test. The choice is stored per project
  with the filters and favourites (`interval`). The timer only runs while the tab is visible
  (paused on `visibilitychange`; on return one refresh if the data is older than the interval),
  skips a tick while a refresh runs (`busy`, so no overlap with a manual click), is rearmed after
  each successful refresh, and stops after a failure that drops to the snapshot (the "Rafraîchir"
  button restarts it). The badge reads "Live · hh:mm · auto 60 s". Tab, filters and favourites
  are untouched by a tick. There is no webhook or receiver: the page can only poll.
- Any failure (`needs_reauth`, `server_not_connected`, `approval_required`, `not_in_manifest`,
  `blocked_by_policy`, bad shape) drops back to the snapshot with the reason in the badge;
  `server_unavailable` is retried once. Reads only.
- **Static by design**: the compte-rendu and the per-milestone sentences (they need judgment);
  the page says "analyse rédigée le <date>". Live `list_issues` returns labels as plain
  strings, so the Type/label split reuses the names seen in the snapshot; a brand-new label
  shows without its group.
- **Declare before publishing** (a first publish of the code is refused without it): after
  `read_declaration`, `declare_capabilities` with
  `{"mcp": {"servers": [{"server": "Linear", "tools": ["list_issues"]}]}}`, then publish.
  `build --linear-server NAME` sets the connector display name the page calls (default
  `Linear`, as `list_connectors` shows it).
- Each viewer needs the Linear connector connected in their claude.ai and the access approval
  prompt accepted; otherwise they see the snapshot. Run offline with a mock `claude.use` to test.

## Publish and refresh

Publish `report.html` with the artifact tools of the session (`publish_files` from the file
on disk, `icon` `chart`, `title` = the project name written in the page's `<title>`). The
page is one complete document with no side file.

1. **Record the URL** in `~/linear-graphs/<slug>.artifact.json` (`{"url": "..."}`) on the
   first publish. A refresh reads it, calls `get_artifact` for the live `version`, and
   republishes to the same slug with that `base_version`, so a project keeps one link.
2. **Standalone SVG first** (standing rule for any Linear project): also write
   `~/linear-graphs/<slug>.svg` and `.json` with the `linear-atlas` command (descriptions
   on, that file stays on the user's disk) and hand it over with its `open` command. The
   artifact is the complement meant for sharing, never a replacement.
3. The embedded snapshot is dated in the header. Rerun the three steps and republish to the
   same URL whenever the analysis must change; ticket states stay current on their own for
   viewers with the connector.

## Why a plain page and not the Data artifact type

The Data type draws live queries run in each reader's browser with their own access. A CLI
snapshot is the opposite: one read, one reviewed narrative, the same for every reader, and
a template this skill owns so the layout cannot drift. Provenance is carried by the page
itself (snapshot date, link to the Linear project, the command above). Move to the Data type
only when a live, per-reader view is wanted.

## Known limits

- Live data needs the viewer's Linear connector; the analysis never refreshes by itself.
- Live new milestones are appended after the snapshot's order; milestone sentences exist only
  for those present at build time.
- Many long milestone names make the tab strip scroll sideways.
- The status `duplicate` counts as closed here; `linear_deps.py check` still treats only
  `completed` and `canceled` as closed.

## Tests

`tests/test_project_report.py` replays `../linear-atlas/tests/fixtures/linear-deps-milestones.json`
offline (progress, open blockers, narrative refusal, label filter, no graph in the page):

```bash
docker run --rm -v "$PWD":/work -w /work python:3.12-slim \
  python -I -m unittest discover -s skills/linear-project-artifact/tests -p 'test_*.py'
```
