# Making Linear keys clickable on the Git host

A pull request description that says `Linear: TT-4541` gives the reader nothing to
click: no Git host turns a Linear key into a link by itself, and the Linear
integrations (Bitbucket, GitHub, GitLab) attach the PR to the issue on the Linear
side without rewriting the text on the host side. Real case: modelo-broker-pa PR #623
named `TT-4541` and its five children as bare keys, while `PR #620` next to them was a
link, because Bitbucket links its own PRs and nothing else.

## The other half: the PR must also be attached to the ticket (Resources)

A link in the PR text points from the host to Linear. The reverse, the PR shown in
the issue's **Resources** section (Linear's name for the issue attachments), is a
separate fact, and it is mandatory for every PR that merges code for a ticket.

- No workspace or user setting makes Resources appear: it shows as soon as the
  issue has an attachment. The only related setting, Settings > Account > Code &
  reviews > "Git attachment format" (Title or Title+Repository), changes only how
  GitHub/GitLab attachments are labelled.
- Linear's Git integrations (GitHub, GitLab) attach a PR/MR when the issue key is
  in the branch name or the PR title, or when the description holds a magic word
  plus key: `Fixes TT-123` (closing), `Refs`, `Part of`, `Contributes to`,
  `Towards` (non-closing), `Related to` (reference only). Several issues:
  `Fixes TT-1, TT-2`. Editing the title or description of an open PR links it
  after the fact.
- Closing words also drive status automations on merge. This workspace sets Done
  itself (accepted by the receiving branch, pipeline green), so a leaf PR into a
  feature branch should use `Refs`/`Part of`; for the integration PR into the
  integration branch `Fixes` is fine if the team's Workflow automation matches
  (check it).
- When the integration is not installed for the host (a Bitbucket PR attached in
  Resources was seen), or the attachment is missing after the PR is opened or
  edited, attach it with the Linear MCP `create_attachment` (issue id, PR url,
  title such as `PR #544`). Verify by reading the issue (`get_issue`, then
  `get_attachment`).

The two layers below concern the text on the host side only.

Two layers, in this order:

1. **The rule, always**: the agent writes the link itself,
   `Linear: [TT-4541](https://linear.app/septeo-proptech/issue/TT-4541)`, taking the URL
   from the issue's `url` field (`get_issue`). The title part of Linear's URL
   (`/TT-4541/retirer-les-anciennes-…`) is optional: `…/issue/TT-4541` resolves. Commit
   trailers (`Refs: TT-4541`) stay bare; tools read them, not people.
2. **The safety net, per repository**: an autolink rule on the Git host, so that a key
   someone forgot to link, an old PR or a commit message still becomes clickable. It is
   set up once, by a repository admin, and it never replaces the rule: the net only
   knows the prefixes it was given.

## The multi-workspace catch: one rule per team key, resolved to its workspace

A Linear URL needs two things: the **workspace slug** (`septeo-proptech`) and the
**issue key** (`TT-4541`, team key `TT` plus number). An autolink rule matches a
**prefix** and points it at **one** URL template, so each rule is "this team key lives
in this workspace". Team keys are unique inside one workspace, not across workspaces:
two organisations can both have a `TT` team.

So, before writing any rule:

1. **List the team keys the repository actually references**: the `team` of
   `.claude/linear/phases.json`, plus what history shows —
   `git log --format=%B | grep -oE 'Refs: [A-Z][A-Z0-9]*-[0-9]+' | sort | uniq -c`
   and the `<key>-<n>` prefixes of branch names (`git branch -a`).
2. **Resolve each key to its workspace** with one issue of that team: `get_issue`
   returns `url`, whose first path segment is the slug.
3. **One rule per (key, workspace) pair.** Made-up example: a repository whose tickets
   are `TT-…` (workspace `septeo-proptech`) and `OPS-…` (workspace `acme-infra`) gets two
   rules, `TT-` → `https://linear.app/septeo-proptech/issue/TT-…` and `OPS-` →
   `https://linear.app/acme-infra/issue/OPS-…`.
4. **A key that exists in two workspaces the repository uses gets no rule**: one prefix
   can only point at one place, and a link to the wrong workspace is worse than no
   link. Those references rely on the explicit link of layer 1 alone.

The rules are per repository on every host below, so a monorepo serving several
workspaces is the only case where step 4 bites; separate repositories each get the
pair that is theirs.

## Bitbucket Cloud — repository links

Where: **Repository settings → Workflow → Links → Add new link → Custom**. The pattern
is a Python regular expression, the URL references capture groups as `\1`, `\2`
([Atlassian: Link to a web service](https://support.atlassian.com/bitbucket-cloud/docs/link-to-a-web-service/)).

| Field | Value (team `TT`, workspace `septeo-proptech`) |
|---|---|
| Link key (regex) | `(TT-\d+)` |
| URL | `https://linear.app/septeo-proptech/issue/\1` |

Caveats measured by others, check them on your own repository before relying on it:

- Atlassian documents the links for commit messages and pull request comments; test
  that a PR **description** renders the link in the current PR UI (a community thread
  reported custom links missing from a newer PR UI).
- The rule is per repository: there is no workspace-level custom link (feature
  request [BCLOUD-20753](https://jira.atlassian.com/browse/BCLOUD-20753)), and custom
  links are not exposed in the repository's REST description, so a bulk setup across
  many repositories is clicking, not scripting.
- Bitbucket's own `#123` linking wins over a custom pattern; Linear keys have a
  letter prefix, so they do not collide with it.

## GitHub — autolink references

Where: **Settings → Autolink references → Add autolink reference**, repository admin
only ([GitHub docs](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/configuring-autolinks-to-reference-external-resources)).
Applies to issues, pull requests, commit messages and release descriptions. GitHub
documents it for Pro, Team, Enterprise Cloud and Enterprise Server.

| Field | Value |
|---|---|
| Reference prefix | `TT-` |
| Target URL | `https://linear.app/septeo-proptech/issue/TT-<num>` |
| Alphanumeric | off (Linear numbers are digits) |

Scriptable, which matters when the pair has to go to many repositories
([REST: autolinks](https://docs.github.com/en/rest/repos/autolinks)):

```bash
gh api repos/<owner>/<repo>/autolinks \
  -f key_prefix='TT-' \
  -f url_template='https://linear.app/septeo-proptech/issue/TT-<num>' \
  -F is_alphanumeric=false
```

`gh api repos/<owner>/<repo>/autolinks` lists the existing ones; run it first, a
duplicate prefix is refused.

## GitLab — custom issue tracker

GitLab has no free-form autolink. The closest is **Settings → Integrations → Custom
issue tracker** ([GitLab docs](https://docs.gitlab.com/user/project/integrations/custom_issue_tracker)):
it recognises `<PROJECT>-<ID>` references and replaces `:id` in the issue URL with the
number, but **ignores the `<PROJECT>` part**. Setting the issue URL to
`https://linear.app/septeo-proptech/issue/TT-:id` therefore works for a project whose
tickets all belong to one team key; a second key would be sent to `TT-` numbers. One
integration per project, so a GitLab project referencing two team keys keeps explicit
links only.

## Other hosts

No equivalent was checked for Azure DevOps, Gitea or Forgejo. Until someone does, the
explicit link of layer 1 is the whole answer there.
