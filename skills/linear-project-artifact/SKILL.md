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
| Aperçu par jalon | `extras.json` (pull requests) + Linear state + delivery model | one stacked bar per milestone over the **code tickets** only: the model's stages (most delivered first) / merged outside the stage branches / PR open / done without code / in progress / to do (canceled excluded; Question, Proof… counted apart); a click selects the milestone tab |
| Activité du projet | `extras.json` | cumulative scope / started / done per day, rebuilt from the issues' created, started and completed dates (Linear's own project graph has no API) |
| Avancement par jalon | `graph.json`, `report.json` | **one central card**: tabs (one per milestone in Linear's order, plus "Tous les jalons"), then a strict search box (case-insensitive substring over id, title, assignee and PR number/repo only: status, type, label and delivery already have their own filters; scoped to the selected tab, so every milestone on "Tous les jalons") and dropdown filters, then for the selected tab its sentence from `narrative.milestones`, a progress bar, counts (done, in progress, to do, canceled) and the ticket table |

The header carries two dates that mean different things: **"Analyse du …"** is when the prose
(compte-rendu and milestone sentences, the LLM's judgment) was generated, stamped by `build`;
the **Live** badge is when the ticket states were last read from Linear. The table has a
**Livraison** column (one chip + PR links, or "via N sous-ticket(s)")
and a **Livraison** filter, and the KPIs gain one count per stage of the model.

Filters are dropdowns with checkboxes and a "Tout cocher / décocher" box on top, never
chips and never a separate card: **Statut**, **Type** (the Linear "Type" label group) and
**Label** (every other label, shown `group/name`). Every value starts checked. Filters and
tab drive the counts, the progress bar and the table together, and are remembered per
viewer in the browser. The dependency graph and the "blocked by / blocks" columns are not
in the page on purpose: too heavy for a product reader. Blocking points live in the
compte-rendu, in words.

## Before you collect: find the declared delivery model

`collect` and `build` refuse to run without an explicit model, because a silent one-stage
"merged into main" default overwrote correct pages (measured 2026-12-16..18: a scheduled refresh
rebuilt 13 Modelo pages three times with it). Look for the declared model, in this order:

1. **The live page**: `get_artifact`/`read_artifact` the published artifact and read its
   `<script type="application/json" id="delivery-model">`; save it to a file and pass it as
   `--delivery-model FILE`. If it is the one-stage "Mergé dans main" default, do not trust it (it may be
   the very overwrite described above): go on to the next source.
2. **The atlas config** entry of the project (`~/.config/linear-atlas/config.json`, read by `collect` on its own).
3. **`.linear.json`** of the repository (`delivery` key), or the project's config row (e.g. `delivery_env`).
4. **Ask the user.** Never guess. Modelo convention: staging = merged on branch `staging`; prod =
   merged on `main` AND contained in a release tag, e.g. `--env staging=staging --env 'prod=main@v*'`.

The Livraison column shows ONE chip per ticket with three values only: the last stage's label
("En prod"), the other stage's label ("En staging"), and "Hors déploiement" for everything else
(no PR, PR open, merged outside the stage branches, non-code). A model with 3 or 4 stages shows one label per
stage. The PR links, the branches that hold each merge and "via N sous-ticket(s)" sit beside the chip.
The overview legend keeps its finer levels.

After publishing, call `get_artifact` again: if the version is not the one you just published, a
concurrent writer (another refresh) overwrote it; re-read the live page and reconcile before retrying.

## Run it

Docker, or `python3` directly on the host (the script is standard library only, and a host
already has `gh` logged in). Credentials are read by `linear_creds` from
`~/.config/linear/<workspace>.env`, then `LINEAR_API_KEY`, then `~/.config/linear/env`; mount
the folder read-only, never put a key on a command line or in a chat.

```bash
# 1. facts: one read of the project -> graph.json, report.json, extras.json (and project.svg, for you)
#    Bitbucket credentials (BB_EMAIL, BB_TOKEN) are read from the mounted file; GitHub uses the
#    `gh` CLI when it is there, else GH_TOKEN through the REST API (no `gh` needed). A provider that is not available is
#    reported once on stderr and its pull requests stay unresolved; with none available the
#    delivery column is simply absent from the page. `--no-delivery` skips the lookup
#    (`--no-bitbucket` is a deprecated alias). The delivery model (what "staging" and "prod"
#    mean here) comes from --delivery-model FILE, --env NAME=BRANCH[@TAG], the atlas config
#    (--config, `~/.config/linear-atlas/config.json`), or the
#    `delivery` key of ./.linear.json; see "Delivery" below. With none of them `collect` and
#    `build` REFUSE to run (no silent default); `--accept-default-model` allows the one-stage
#    "merged into main" model when that really is the rule.
#    Docker: `-e GH_TOKEN` is enough on python:3.12-slim (the REST runner needs no `gh`); or run the
#    same command with python3 on the host. The atlas config is mounted read-only like the credentials.
docker run --rm -v "$PWD":/work -v "$HOME/.config/linear":/root/.config/linear:ro \
  -v "$HOME/.config/linear-atlas":/root/.config/linear-atlas:ro \
  -v "$HOME/.config/modelo-workspace/bitbucket":/root/.config/modelo-workspace/bitbucket:ro \
  -e GH_TOKEN -v "$PWD/linear-report":/out -w /work python:3.12-slim \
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

## Delivery: measured against a declared model, never judged

What "delivered" means differs from one company to the next, so it is a **delivery model** the
project declares and the page carries. Nothing about `staging` or `main` is built in.

```json
{
  "format": "delivery-model/1",
  "code_types": ["Technical task", "Feature", "Bug"],
  "untyped": "code",
  "stages": [
    {"id": "staging", "label": "En staging", "branches": ["develop", "main"]},
    {"id": "prod",    "label": "En prod",    "branches": ["main"], "tag": "v*"}
  ]
}
```

- **`stages`** (1 to 4, lowest first, `id` is a free name: `develop`, `staging`, `prod`, `published`…): a stage is reached when the PR's merge commit is contained
  in **any** of its `branches` and, when a `tag` glob is given, in a tag matching it.
  The highest stage reached wins. On Bitbucket only the **latest** matching tag is tested (tags are
  assumed to move forward on one branch; say so if a project releases from several lines); on GitHub
  any matching tag counts.
- Around the stages, three fixed levels the model does not declare: **no PR**, **PR open** (code not
  merged yet) and **merged outside every stage branch** (a feature or release branch).
- **`code_types`**: only these ticket types, plus any ticket that carries a live PR, enter the
  delivery bar. A Question, Blocker, Research or Proof without a PR never merges code, so it is
  left out of the figures (its chip reads "Hors déploiement" without a PR) (it still counts in the Linear progress bar).
  `untyped` says what a ticket with no type is: `"code"` by default. It is a declared default,
  never an estimate from the title or the text.

**Parent tickets.** A ticket's level is first that of its own live PRs (lowest wins). A ticket with no PR
of its own but with sub-issues (a Feature whose Technical tasks carry the PRs) takes the **lowest level
over its code children**, with `partial` set when they differ. Code children are those of a code type (or
untyped following `untyped`, or carrying live PRs); non-code children (Proof, Question, Research) are
ignored. A code child with no PR counts as "none", and "none" propagates up: the parent is then not
delivered, never optimistically so. The rollup is recursive. In `extras`, such a delivery carries
`"via": "children"` and `"children": [ids]`, and its `prs` stay empty (the page shows "via N sous-ticket(s)").

**Several repositories.** A project that spans two repos (calendar and mail-manager) shares one set of
stages, so levels compare across repos. When a repo reaches a stage differently, add `repos` to the
model: `{"repos": {"modelo-mail-manager": {"prod": {"branches": ["release"], "tag": "v*"}}}}` (key is
`repo` or `owner/repo`; only existing stage ids; only `branches`/`tag` are overridden). Each PR link on
the page is prefixed with its repo (`calendar#186`). A ticket only shows a PR if one is **attached in
Linear**: a PR named in a title alone is invisible, so attach it (`save_issue links`) when opening it.

Three real shapes, from the sentences users gave:

| Project | Model |
|---|---|
| One branch, nothing else | one stage `{"id": "main", "label": "Mergé dans main", "branches": ["main"]}` (only with `--accept-default-model`; never assumed) |
| `develop` and `main` deploy staging by CI, prod = a tag on `main` | the two stages above |
| Library published by tag | one stage `{"id": "published", "label": "Publié", "branches": ["main"], "tag": "v*"}` |

**How a ticket gets its level** (`scripts/delivery.py`; made-up example: stages `staging = [develop, main]`, `prod = [main] + tag v*`):

```text
 declared model                         Linear ticket
 (--delivery-model | --env |            attachments (PR URLs)
  atlas config | .linear.json)                  |
        |                                       v
 normalize_model()                      parse_pr_url()  -> provider (GitHub | Bitbucket)
 1..4 stages, repos overrides                   |
        |                                       v
        |                               pull_request(ref, n)
        |                                       |
        |             +------------+------------+-------------+
        |             |            |                          |
        |         DECLINED       OPEN                       MERGED
        |         level=None   level="open"              commit = merge commit
        |         (ignored)                                     |
        |                                          level = "merged"  (outside every stage)
        v                                                       |
 stages_for(model, repo)  ------------>  for stage in stages, lowest first:
 (repos[owner/repo] or repos[repo]           stage_reached?
  overrides branches / tag)                    commit in ANY stage branch   (contains())
                                               AND, if tag: in a matching tag
                                               -> level = stage.id   (the highest hit wins)
                                                                |
                         +--------------------------------------+
                         v
 ticket_delivery(): level = MIN over the ticket's live PRs, partial = (levels differ); no live PR -> "none"
                         |
                         v
 rollup(): a parent with no PR of its own = MIN over its code sub-issues (a code child with no PR counts as "none")
                         |
                         v
 extras.json -> page: payload.delivery.model + <script id="delivery-model"> (read back on the next refresh)

 level order: none < open < merged < stage 1 < ... < stage N
```

**Where it is declared** (first hit wins): `--delivery-model FILE`, then `--env NAME=BRANCH[,BRANCH][@TAGGLOB]`
(repeatable, lowest stage first, free names; e.g. `--env develop=develop --env staging=main --env 'prod=main@v*'`), then the **atlas config** entry of the URL's project (`--config PATH`, else `$LINEAR_ATLAS_CONFIG`, else
`~/.config/linear-atlas/config.json`; see `linear-atlas/scripts/atlas_config.py`; skipped without a project URL), then the `delivery` key of `./.linear.json`. With none of them the run is refused
(`--accept-default-model` opts into the one-stage default); a model without `stages` counts as none.
A config file that does not parse stops the run with `error:` and is never rewritten. It is
written into `extras.json`, then into the page twice: in `payload.delivery.model` and in
`<script type="application/json" id="delivery-model">`. **A refresh with no config reads it back
from the published page** (that script tag) and passes it as `--delivery-model`, so a model is
declared once. The page also prints the rule in plain words under the overview.

Colours follow the depth from the **last** stage whatever it is called: last stage green, the one
before cyan, then blue, then indigo; slate for merged elsewhere and raspberry for PR open. Not-delivered
buckets (done without code, in progress, to do) keep Linear's colours.

The model is validated by `delivery.normalize_model`: stage ids are free lowercase strings except `none`, `open`,
`merged`, `done`, `started`, `todo` (reserved); a per-repository override (`repos`) may only set `branches`
(non-empty list of strings) and `tag` (string) of an existing stage.

`collect` lists the pull requests Linear attached to each ticket (Bitbucket or GitHub), then asks
the provider matching each URL (read-only) whether it is merged, with which commit, and whether
that commit is contained in the stage branches and in a matching tag. Providers:

| Provider | URL Linear attaches | Auth | Endpoints | Ancestry check |
|---|---|---|---|---|
| Bitbucket | `https://bitbucket.org/<ws>/<repo>/pull-requests/<n>` | `BB_EMAIL` + `BB_TOKEN` (env or `--bitbucket-creds` file) | REST `pullrequests/<n>`, `refs/tags`, `merge-base/<commit>..<branch>` | the merge base equals the commit; tag stage tests the **latest** matching tag only |
| GitHub | `https://github.com/<owner>/<repo>/pull/<n>` | the `gh` CLI, already logged in (`GH_TOKEN` or `gh auth login`); with no `gh` on PATH (the serve container) and `GH_TOKEN` set, the same endpoints are read from `https://api.github.com` with `Authorization: Bearer` (`github_api_runner`, stdlib urllib; redirects followed on the API host only) | `gh api repos/<o>/<r>/pulls/<n>`, `.../tags?per_page=100`, `.../compare/<commit>...<branch>` | `compare` status is `ahead` or `identical`; tag stage accepts **any** matching tag (up to 30; the API does not order tags) |

A 404 or a failing call for one PR leaves it "UNKNOWN" (excluded from the level). A provider that
cannot be used is dropped for the run: its PRs get no level (note "provider unavailable"), one
warning goes to stderr, and the other providers' PRs are still resolved. Two causes are kept apart
(`Clients.not_configured` vs `Clients.failed`, and `unavailable` on each PR entry):
`not_configured` (no Bitbucket credential, `gh` not on PATH) and `runtime_failure` (Bitbucket
answering 401/403/429/5xx or unreachable, `gh` logged out: `ProviderUnavailable`).

Each merged PR entry also says **which configured branch holds it**: `dest` (its target branch),
`branches` `{branch: bool}` for every branch the (per-repo overridden) stages name, and `stages`
`{stage_id: bool}`. Example with `staging = develop, main`, `prod = main`: a PR merged into
`develop` reports `branches: {develop: true, main: false}`, `stages: {staging: true, prod: false}`.
Open, declined, unreadable and merge-commit-less PRs carry no `branches`/`stages` (nothing measured).

**Adding a provider** (GitLab…): subclass `Provider` in `scripts/delivery.py`, set `kind`, `url_re`
(owner, repo, number) and `url_fmt`, implement `from_environment()` (an instance, or None when
unusable), `pull_request(ref, number)` (normalized `{"state": OPEN|MERGED|DECLINED, "dest", "commit"}`
or None), `tag_commits(ref, glob)` and `contains(ref, commit, branch)`, then add the class to
`PROVIDER_CLASSES`. Nothing else changes.

A ticket's level is its **lowest** active PR (declined or superseded PRs are ignored), so it reads
"prod" only when all its PRs are. A batch PR merged into `develop` and later carried to `main` is
found by commit ancestry, not by the destination branch of the ticket's own PR. Made-up example:
PR 395 merged into `develop` as `2244ece`; with stages `staging = [main]`, the ancestry check of
`2244ece` against `main` fails, so the ticket stays "mergé, aucune étape atteinte" (chip "Hors déploiement").

Limits: the answer is as of `collect` time unless the viewer has the local forge MCP (next section);
tickets without an attached PR read "Hors déploiement"; a stage is a branch convention, not proof of a deployment,
whose truth is the Argo sync the `watcher` MCP reads.

## Origins and the live delivery layer (local forge MCP)

The page carries **origins**: the repositories it may ask a viewer's local forge MCP about, as
`{"owner/repo": {"key", "kind", "url"}}` (`key` is the forge key: `WS/REPO`, `github:OWNER/REPO`).
`collect` derives them from the attached PR URLs (a project spanning several repositories gets all of
them) and adds the declared ones: the model's `"origins": ["owner/repo", "github:o/r", "https://…"]`,
or `collect --origin REPO` (repeatable). They land in `extras.json`, in `payload.origins` and in
`<script type="application/json" id="origins">` (read it back like `delivery-model` on a refresh with no
config). **Never a disk path**: the MCP finds the clone whose `origin` matches.

On **Rafraîchir** (and on open), if `claude.use('mcp')` serves `host:forge`
([`forge-mcp`](../forge-mcp/SKILL.md), registered in Claude Desktop), the page fires **one**
`forge_delivery({prs, model})` call **before** awaiting Linear (the app runs only the first host call after
a click), then reapplies the PR levels to the snapshot deliveries and rebuilds the ticket and parent levels
like `build` does. A PR the MCP could not place (no local clone, forge error) keeps its snapshot level, and
the overview line says so, with how old the clones' last fetch is. Without the MCP, with an error or an
unapproved access, the page keeps the snapshot and says why: this is the fallback and it is the previous
behaviour. `build --forge-server NAME` sets the server name (default `host:forge`).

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
- Any failure (`needs_reauth`, `server_not_connected`, `approval_required`, `not_in_manifest`,
  `blocked_by_policy`, bad shape) drops back to the snapshot with the reason in the badge;
  `server_unavailable` is retried once. Reads only.
- **Static by design**: the compte-rendu and the per-milestone sentences (they need judgment);
  the page says "analyse rédigée le <date>". Live `list_issues` returns labels as plain
  strings, so the Type/label split reuses the names seen in the snapshot; a brand-new label
  shows without its group.
- **Declare before publishing** (a first publish of the code is refused without it): after
  `read_declaration`, `declare_capabilities` with
  `{"mcp": {"servers": [{"server": "Linear", "tools": ["list_issues"]}, {"server": "host:forge", "tools": ["forge_delivery"]}]}}`,
  then publish. Without the `host:forge` entry the page still works (Linear live only).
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

## Where the same page is served live

`linear-atlas`'s local `serve` renders this page for a tracked project under **Livraison**
(`/report?project=<slugId>`), resolving the delivery in the background of the daemon with this skill's
`delivery.py` and keeping the result in its SQLite cache (tables `delivery_snapshot` and `pr_cache`; see
the "Livraison view" section of `linear-atlas/SKILL.md`). The model is the same atlas-config entry that
`collect` reads, so declaring it in the page's editor or in `~/.config/linear-atlas/config.json` serves both.
The container is built by
`linear-atlas/scripts/atlas-serve.sh`, which mounts the whole `skills/` directory so the daemon can import
this skill's scripts.

## Known limits

- The resolver reads at most 25 attachments per ticket (`attachments(first: 25)`) and a bounded window of
  tags per repository (Bitbucket: the latest 100; GitHub: 100 per page, 30 candidates matching the glob);
  beyond that a pull request or a release tag is not seen. The rule sentence under the overview describes
  the model's stages and ignores per-repository overrides.

- Live data needs the viewer's Linear connector; the analysis never refreshes by itself.
- Delivery and the activity chart are snapshots of the last `collect`; live viewers keep them by
  ticket id, a ticket new since then shows no delivery. With the local forge MCP the delivery is
  recomputed on the viewer's clones at each click, only for the PRs known at build time and the
  repositories they have cloned under `FORGE_CLONE_ROOTS`.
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
