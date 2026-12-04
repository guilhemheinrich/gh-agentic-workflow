---
name: linear-project-artifact
description: >-
  Build the same shareable project-tracking page, from one project to the next, as a
  Claude Artifact for a Linear project: a "compte-rendu" chapter first (status, verdict,
  blocking points, risks, next steps, written by the agent from measured facts), then
  one tab per milestone, filters on status, ticket type and label, the issue table and
  the dependency graph. The facts come from the `linear-atlas` CLI (`linear_deps.py`,
  keys read from `~/.config/linear`), the page comes from a fixed template, and the
  judgment sits in a small `narrative.json` that the build step validates against the
  graph. Use when asked to build, refresh or share a Linear project's progress page,
  "suivi de projet", "où en est le projet", "artefact Linear", "compte-rendu du projet",
  or to republish an existing project artifact. Triggers on "Linear project artifact",
  "project status artifact", "suivi de projet Linear", "artefact de suivi", "tableau de
  bord Linear", "partager l'avancement du projet", "linear-project-artifact".
license: Apache-2.0
tags:
  - linear
  - process
  - workflow
---

# Linear project artifact — one page, always the same shape

Where [`linear-atlas`](../linear-atlas/SKILL.md) draws and checks a project for the person
running the session, this skill turns the same data into **a page to share**: one Claude
Artifact whose layout never changes, so a reader finds the same chapters in the same place
for every project. What a ticket type or a milestone means is
[`linear-semantics`](../linear-semantics/SKILL.md).

## What the page contains (fixed order)

| Chapter | Source | What it holds |
|---|---|---|
| Compte-rendu | `narrative.json`, written by the agent | status pill (`on_track`, `at_risk`, `blocked`), one-sentence verdict, summary, blocking points with the next action, risks, next steps |
| Jalons | `report.json` | one tab per milestone in Linear's order (plus "Tous" and "Sans jalon"), a progress bar per milestone |
| Filtres | `graph.json` | status, ticket type and label chips; they drive the KPIs and the table, and are remembered per viewer |
| Tickets | `graph.json` | KPIs of the selected tab, then the table: ticket, title, status, type, assignee, blocked by, blocks |
| Graphe | `project.svg` | the dependency graph, one clickable box per ticket; a link opens the interactive SVG |

The filters act on the KPIs and the table of the selected tab. The graph is not filtered:
it is the whole project (a per-tab graph is a recorded grievance, see below).

## Run it

Docker only. Credentials are read by `linear_creds` from `~/.config/linear/<workspace>.env`,
then `LINEAR_API_KEY`, then `~/.config/linear/env`; mount the folder read-only, never put a
key on a command line or in a chat.

```bash
# 1. facts: one read of the project -> graph.json, project.svg, report.json
docker run --rm -v "$PWD":/work -v "$HOME/.config/linear":/root/.config/linear:ro \
  -v "$PWD/linear-report":/out -w /work python:3.12-slim \
  python -I skills/linear-project-artifact/scripts/project_report.py collect \
  "https://linear.app/<workspace>/project/<name>-<slugId>" --out /out

# 2. judgment: the agent reads report.json and writes linear-report/narrative.json (below)

# 3. page: template + facts + narrative -> report.html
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
  "next": ["The two or three moves that unblock the most."]
}
```

Rules that keep it trustworthy:

1. **Every figure comes from `report.json` or `graph.json`**, never from memory. Recompute
   nothing by hand: 62 done of 85 (14 canceled or duplicate out of the 99) is `progress_pct`.
2. **`build` refuses a narrative** whose `status` is unknown, whose `headline` is empty, or
   that names an id absent from the project. A refused build prints the offending ids.
3. **A blocker is an open ticket that holds other open tickets** (`open_blockers`), ranked
   by how many it holds. Name the convergence point when several chains end on one ticket.
4. **Say what is not started**, with the status as Linear shows it (`Backlog` is not
   progress). An empty list is written as such, never padded.
5. No secret, no description text, no personal detail beyond the assignee Linear shows.

## Publish and refresh

1. Read `report.html` before publishing (it is a file the build wrote, so the Artifact rule
   about unread files is already met), then publish it with the `Artifact` tool: `file_path`
   = `report.html`, `files` = `{"project.svg": "<OUT>/project.svg"}`, `icon` = `chart`. The
   page is a fragment: the tool wraps it, so the template carries no `<html>` or `<body>`.
2. **Record the URL** in `~/linear-graphs/<slug>.artifact.json` (`{"url": "..."}`) and pass
   it as `url` on every refresh, so a project keeps one link.
3. **Standalone SVG first** (standing rule for any Linear project): also write
   `~/linear-graphs/<slug>.svg` and `.json` with the `linear-atlas` command (descriptions
   on, that file stays on the user's disk) and hand it over with its `open` command. The
   artifact is the complement meant for sharing, never a replacement.
4. The page is a **snapshot** dated in its header. A refresh is a rerun of the three steps
   and a republish to the same URL.

## Why a plain page and not the Data artifact type

The Data type draws live queries run in each reader's browser with their own access. A CLI
snapshot is the opposite: one read, one reviewed narrative, the same for every reader, and
a template this skill owns so the layout cannot drift. Provenance is carried by the page
itself (snapshot date, link to the Linear project, the command above). Move to the Data type
only when a live, per-reader view is wanted.

## Known limits (declare as grievances when they matter)

- The graph is not filtered by tab or by the chips; the inline copy has no hover preview
  (the interactive SVG, opened from the page, has it). The scripts of `linear_deps.py` bind
  to `document.documentElement` and fit the drawing to the window, so they are stripped from
  the inline copy by `inline_svg()`; a per-tab graph needs `filter_data` + `render_svg` per
  milestone.
- The status `duplicate` counts as closed here; `linear_deps.py check` still treats only
  `completed` and `canceled` as closed.
- No live refresh and no ask-Claude control on the page.

## Tests

`tests/test_project_report.py` replays `../linear-atlas/tests/fixtures/linear-deps-milestones.json`
offline (progress, open blockers, narrative refusal, no script left in the inline SVG):

```bash
docker run --rm -v "$PWD":/work -w /work python:3.12-slim \
  python -I -m unittest discover -s skills/linear-project-artifact/tests -p 'test_*.py'
```
