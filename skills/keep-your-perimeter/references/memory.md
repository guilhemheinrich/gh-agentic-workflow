# Memory — state outside the repository

A fresh session remembers nothing. These files are the only continuity between runs: what was
read (**watermark**), what was noticed (**hot**), what stays true (**cold**), what must not come
back (**tombstones**), and what was reported (**runs**).

## Location and allowed commands

`KYP_HOME` = `$KYP_HOME` when set, else `~/.claude/keep-your-perimeter/`. Directory mode `700`,
files `600`. Never inside a git repository, never committed, never synced or attached anywhere.

It is the **only writable area** of a run, transport files included (`tmp/`). Files are written
with the agent's own file tool into `tmp/<runid>/`, then moved into place with `mv` (atomic).

**Execution boundary.** Guilhem's rule is Docker-only for running tools, with `git`, `bash`, `jq`
and `date` allowed on the host. This skill runs no interpreter and builds nothing, so it needs no
container. Beyond those four it uses a **narrow carve-out, to be confirmed by Guilhem**:

- file plumbing restricted to paths under `KYP_HOME`: `mkdir`, `mv`, `rm`, `cat`, `touch`,
  `chmod`, `stat`, `grep` — moving and checking the skill's own files, not executing anything;
- `"$KYP_LLM_ASK"`, the `llm-ask.sh` shell script installed by the `openrouter-adversarial-review`
  skill (bash, `curl`, `jq`; no interpreter).

Nothing else runs on the host. Until the carve-out is confirmed, the skill is not to be scheduled.
Scripts are run as `bash "$KYP_HOME/tmp/<runid>/<name>.sh"`; no login shell or profile is assumed.

**Time.** Every stored timestamp is UTC, `YYYY-MM-DDTHH:MM:SSZ` (`date -u +%Y-%m-%dT%H:%M:%SZ`).
A source timestamp with an offset is converted to `Z` when the record is normalized, so that all
comparisons are between `Z` strings (or `jq 'fromdateiso8601'` epochs). Europe/Paris is used only
for what the report displays.

## Files

| File | Content |
|---|---|
| `perimeter.md` | Guilhem's perimeter (from `perimeter.template.md`), or a one-line pointer `@/absolute/path.md`; one level of pointer, no more. Read, never written (except the one-time copy of the template when missing). |
| `watermark.json` | Coverage per source kind, perimeter revision, challenge outage streak. |
| `hot.jsonl` | One observation per line, with a state and an expiry. Rewritten whole at each run. |
| `cold.jsonl` | One durable fact per line: decisions, deadlines, changes, agreements. Append-only. |
| `tombstones.jsonl` | One drop event per line. Append-only. |
| `activity.jsonl` | History index: what Guilhem did outside "Mine", one line per page and subject. |
| `agreements.jsonl` | History index: agreements stated in the sources, one line per page and subject. |
| `runs/<YYYYMMDDTHHMMSSZ>-<runid>.md` | The French report of a run, with a delivery header. |
| `tmp/<runid>/` | Transport and staging files of the current run. Removed at the end of the run; anything left in `tmp/` is swept at the start of the next one. |
| `lock/` | Lease (see Lock). |

`<runid>` = 8 hex characters: `h=$(printf '%s' "$(date -u +%s)-$$-$RANDOM" | git hash-object --stdin); runid=${h:0:8}`.

## Identity of an observation (dedupe key)

An observation is a **proposition**, not a sentence on a page:

`key = { subject, class, aspect, value }`, `id` = `git hash-object` of `subject|class|aspect|value`
(each part lowercased, whitespace collapsed; plus `|<supersedes id>` when there is one).

- `subject`: the perimeter entry's own wording when the subject matches one, else the shortest
  noun phrase naming it.
- `class`: `DRIFT` or `MISSED`.
- `aspect`: which question the proposition answers. `MISSED`: `deadline` \| `request` \|
  `decision` \| `scope` \| `other`. `DRIFT`: its shape.
- `value`: what is asserted. `MISSED`: the date (ISO), the requested action, the decided thing.
  `DRIFT`: the action as a short normalised phrase (English infinitive, five words at most:
  `debug export failure`). The same action reworded day after day matches by meaning and stays
  one item; a different action on the same entry is another item, which no tombstone of the
  first one blocks.

Before minting an id, pass 1 compares the candidate **by meaning** with open hot items, cold
facts and the tombstones of the last 30 days, and reuses the existing id on a match.

**Changed value (`MISSED` only).** Propositions replace each other only within one
(`subject`, `class`, `aspect`): a deadline never supersedes a request on the same subject. Within
one aspect, the **current value is the latest surfaced one** — among surfaced hot items, cold
facts and `expired` tombstones, by date. A candidate equal to the current value is a duplicate;
any other value is a new observation carrying `supersedes: <id of the current one>`. A cold fact
therefore blocks only while no later value was surfaced. Made-up example: Calendar goes to
production on 15 January (cold), then 8 January (surfaced, expired), then 15 January again —
three items, each shown.

## Schema — hot item

```json
{
  "id": "9f2c1e…",
  "key": { "subject": "payment export job", "class": "DRIFT", "aspect": "others", "value": "debug export failure" },
  "supersedes": null,
  "class": "DRIFT",
  "shape": "others",
  "miss_kind": null,
  "statement": "G is debugging the export job of the Payment brick, listed under Others'.",
  "perimeter_entry": "Others': Payment export job",
  "evidence": [
    { "page_id": "43028a7b-…", "url": "https://app.notion.com/p/…",
      "title": "Daily Tiger — Guilhem — 16/12/2026", "source_kind": "daily",
      "edited_at": "2026-12-16T11:02:00Z", "speaker": "Guilhem", "speaker_status": "known",
      "mentions_g": "certain", "own_row": true, "participants": null,
      "quote": "j'ai commencé à regarder pourquoi l'export Paiement échoue en recette" }
  ],
  "local_facts": ["agreements.jsonl + cold facts, 30 days: no agreement for this subject"],
  "names": ["Marc"],
  "evidence_level": "stated",
  "confidence": "firm",
  "challenge": "kept",
  "challenge_attempts": 1,
  "state": "surfaced",
  "tags": [],
  "first_seen": "2026-12-16T11:41:07Z",
  "last_seen": "2026-12-16T11:41:07Z",
  "last_surfaced_at": "2026-12-16T11:41:07Z",
  "surfaced_count": 1,
  "expires_at": "2026-12-30T11:41:07Z"
}
```

(Made-up values.)

| Field | Values |
|---|---|
| `shape` | `DRIFT` only: `others` \| `grey_unagreed` \| `stop_rule`. |
| `miss_kind` | `MISSED` only: `ask` \| `deadline` \| `decision` \| `change` \| `objective`. |
| `evidence[]` | 1 to 3 entries; `quote` verbatim, 300 characters at most; no secret, no salary data. Each entry keeps the segment's `speaker`, `speaker_status`, `mentions_g`, the page's `participants` (`null` or a list) and `own_row` (the page is Guilhem's own row): a replayed item is re-tested on these, since its page is not fetched again. |
| `local_facts[]` | Up to 3 short facts read from the history index (`judgment.md` §Candidate), 200 characters each. |
| `names[]` | **People** names present in the quotes and the statement (never a customer), recorded when the item is created: the payload validator needs them when the item is sent in a later run. |
| `challenge_attempts` | How many times the item was sent to pass 2. |
| `evidence_level` | `stated` \| `probable` \| `confirmed` — the single table in `judgment.md`. |
| `confidence` | `firm` \| `doubtful` (`judgment.md` §Candidate). |
| `challenge` | `pending` (not yet sent) \| `kept` \| `split` \| `local` (decided without challengers) \| `n/a` (`MISSED`). |
| `state` | See below. |
| `tags[]` | Report suffixes that must survive a deferral, e.g. `Linear non vérifié`. |
| `expires_at` | `first_seen` + 14 days. |

### States

| `state` | Meaning | Next run |
|---|---|---|
| `new` | Created in the current run (never persisted as such: a commit turns it into one of the states below). | — |
| `pending_overflow` | Eligible but over a cap. | Re-enters the candidate set, **ahead of new items, oldest first**. Never expires: the queue is first-in first-out, so it is always reached. |
| `unchallenged` | Sent or due, with no decisive answer yet (outage, cost guard, one lone `drop`). | Re-enters and is sent again, 3 attempts at most (`judgment.md` §Caps). Expires at `expires_at`; footer `<n> candidat(s) expiré(s) sans challenge`. |
| `reminder_due` | `DRIFT` in state `surfaced`, `surfaced_count` = 1, `last_surfaced_at` at least 24 hours old. Set when the run opens. | Re-enters, shown once more with ` · rappel`, not re-challenged, then `surfaced`. |
| `surfaced` | Shown (`surfaced_count` ≥ 1, `last_surfaced_at` set). A `MISSED` is shown once; a `DRIFT` once plus one reminder. | Stays until promotion or expiry. |
| `withdrawn` | Was surfaced, and its only evidence quote is gone from the re-processed page. | No reminder, never shown again, not promoted; expires normally. |

Every item that re-enters is **re-validated** by pass 1 against the current perimeter and guards
before it is shown or sent: resolved, agreed meanwhile, or bound to a date now past → dropped with
a tombstone (`resolved`, `agreed`, `stale`).

## Cold facts, promotion, expiry

Cold holds what stays true: a cold fact is the hot item (same `id`, `key`, `statement`,
`evidence`) plus `kind` (`decision` \| `deadline` \| `change` \| `agreement`), `promoted_at`,
`verified_by` (`second_source` \| `guilhem`) and `verified_ref` (a URL, or `chat`). Pass 1 uses
cold facts to recognise agreed work and known decisions.

- **Promotion** (hot → cold) needs **both**: the item was surfaced at least once, **and** it is
  verified by a second independent source or by Guilhem himself (a later page of his own stating
  the same proposition, or his word in a session). A statement on its author's own page is not a
  verification by itself. The cold line is appended **before** the item leaves hot.
- Only `MISSED` items of kind `decision`, `deadline` or `change` are promoted. An `ask` simply
  expires. A `DRIFT` is **never** promoted: a cold drift would silence a drift that continues.
  When Guilhem says the work is agreed, that is a new cold `agreement` and the drift item is
  dropped (`agreed`); when he denies it, it is dropped (`denied_by_guilhem`).
- Promotion never edits `perimeter.md`: a cold fact that contradicts it is one line of the report.
- **Expiry**: a `surfaced` or `unchallenged` item past `expires_at` is dropped (`expired`).

## History index

Stop-rule counts and agreement lookups need history that a run no longer has in hand (processed
pages are not fetched again). Two small files hold it, fed **while every page is normalized**,
whether or not the page yields a candidate:

- `activity.jsonl`: `{ "date", "subject", "actor": "G", "page_id", "source_url" }` — one line for
  each subject Guilhem himself acts on (same actor rule as `DRIFT`) that matches no confirmed
  "Mine" entry. It supports one measurement only: the number of **distinct subjects** over a
  period. It holds no duration and no start or end, so it proves neither time spent nor parallelism.
- `agreements.jsonl`: `{ "date", "subject", "action", "agreed_by", "page_id", "url" }` — one line
  for each statement that **a named person or role approved** an action (« validé par … »),
  recorded **only when the attribution is reliable**: the page is the approver's own row, or the
  segment's `speaker_status` is `known`. A name in an AI summary (`uncertain`) is not recorded;
  neither is a bare assignment or an approval with no approver. `action` is a short gist of what
  was approved. Guilhem's word in a session adds a line.

An agreement — indexed or cold — counts for 30 days, and only for an action compatible with its
`action` gist, as pass 1 judges it.

A page's lines are **replaced, not accumulated**: when a `page_id` is processed again, all its
earlier lines in both files are deleted and the new version is extracted. Hot items whose only
evidence is that page follow the new version: re-yielded with the same `id` → kept as they are
(`first_seen`, `challenge_attempts`, state); no longer yielded → deleted if never surfaced,
`withdrawn` if surfaced.
Lines older than **30 days** are ignored on read and removed by the commit. A line whose subject
now matches a confirmed "Mine" entry is ignored. Both files are local.

## Tombstones

`{ "id", "subject", "class", "aspect", "value", "gist", "dropped_at", "reason" }` — `gist` is 80 characters at most,
with no person name. A tombstone is a dated **event**: the file is append-only, and for one `id`
the **latest** line decides. Removing lines older than 90 days is a separate, manual maintenance
step, never part of a run.

| `reason` | Blocks the same proposition for 30 days? |
|---|---|
| `challenge_drop` (both challengers dropped it) | Yes, unless the new candidate is `firm` and has evidence from a page edited after `dropped_at`: then it is a new item (`supersedes`). |
| `denied_by_guilhem`, `agreed`, `resolved`, `stale`, `unverifiable` | Yes. |
| `expired` | No: a drift still going on after 14 days is a new item and is shown again. |

One challenger answering `drop` while the other errored or stayed silent is **not** a tombstone:
the item becomes `unchallenged`.

## Watermark

```json
{
  "version": 2,
  "updated_at": "2026-12-16T18:02:40Z",
  "challenge_down_streak": 0,
  "kinds": {
    "meeting": {
      "covered_until": "2026-12-16T18:00:11Z",
      "perimeter_rev": "<git hash-object of the perimeter file as last judged for this kind>",
      "processed": { "<page_id>": { "edited_at": "…", "judged_rev": "<perimeter hash it was judged against>" } },
      "pending_pages": { "<page_id>": { "title": "…", "url": "…", "edited_at": "…", "retries": 1, "reason": "truncated" } }
    },
    "daily": { }, "hebdo": { }, "other": { }
  }
}
```

- `covered_until` = end of the last interval of that kind that was **fully enumerated and fully
  read**. It advances to the run's start time whenever the listing was complete, **including when
  the window was empty**. It never depends on a page's edit time.
- **Window** of a kind = `covered_until` → run start. No `covered_until`: the last 14 days. A
  window longer than 14 days is cut to 14 and the footer says `<n> jours non couverts`.
- **Listing** asks for pages edited on or after the day before `covered_until` (Notion date
  filters are day-granular). A page is **skipped only if** its `edited_at` is unchanged **and** its
  `judged_rev` equals the hash of the current perimeter file; otherwise, or when it is in
  `pending_pages`, it is read and judged.
- A page goes to `processed` only when it was **read whole**; otherwise to `pending_pages`, with
  its `edited_at` and a `reason`, and it is retried at every run. Pending pages never hold
  `covered_until` back: they are tracked by id.
  - `truncated`, `transcript_capped` (there is content): after 3 retries the page is judged on
    what was read, moved to `processed`, and reported once as `non lu : <title>` with its link.
  - `fetch_failed` (failed or empty fetch, no content): **never** moved to `processed`. Retried
    while its `edited_at` is within the last 14 days; reported `non lu : <title>` once, after the
    third failure, then retried silently.
- **Saturated listing** (as many rows as the page limit and no way to page further): split the
  interval in two and list each half; a single day that still saturates leaves `covered_until` at
  the start of that day and puts `partiel : <kind> <date>` in the footer. Later days are still read.
- A kind whose listing failed (`non lu`) keeps its `covered_until`. The other kinds advance.
- **Perimeter revision.** A kind whose `perimeter_rev` differs from the hash of the current
  perimeter file is listed from 14 days back, once, then its `perimeter_rev` is set — also when
  the listing could only be `partiel`. No page is exempted by that: the `judged_rev` test above
  re-judges any page of the old revision whenever a listing returns it, in this run or a later
  one. Known items match by key and are not shown again. Footer, once: `périmètre modifié :
  14 jours rejugés`.
- `challenge_down_streak` counts consecutive runs whose challenge was unavailable; 0 after any
  run with an answer or with nothing to challenge.
- `processed` entries older than 30 days are pruned.

## Lock (lease)

1. `mkdir "$KYP_HOME/lock"`. Success: write `lock/owner.json` = `{ "token": "<40-hex random>",
   "started_at": "<Z>" }` and `lock/heartbeat` (content: `date -u +%s`). Rewrite `heartbeat` at
   every step of the run.
2. Failure **and `lock/` exists**: the lock is held. (Failure with no `lock/` directory — read-only
   disk, permission, no space — is not a lock: the run goes on in **unsaved mode**, see
   §Corruption.) Its age = now − the number in `heartbeat`; when `heartbeat` or
   `owner.json` is missing or unreadable, now − the directory's mtime
   (`stat -f %m lock 2>/dev/null || stat -c %Y lock`).
   - Under 30 minutes: a run is live. Stop: « Un passage est déjà en cours, rien à faire. »
   - 30 minutes or more: stale. Prepare `lock.claim-<token>/` holding this run's `owner.json`
     and `heartbeat`; re-check the age; `mv lock lock.stale-<token>`; `mv lock.claim-<token>
     lock`; then **re-read `lock/owner.json` and go on only if the token is this run's**
     (otherwise stop and remove only this run's own `claim` / `stale` leftovers). Footer:
     `verrou périmé repris`.
3. A run has a **hard budget of 20 minutes** from `started_at`. Past it, it stops collecting
   (the kinds not finished do not advance), commits what it judged and says `budget dépassé`.
4. **Re-read `owner.json` before every write** — the `tmp/` sweep, each staging write, each
   commit step, the release. Token no longer this run's: write nothing more, remove nothing; the
   final message is « Verrou repris par un autre passage : rien n'a été enregistré. » Release =
   `rm -r "$KYP_HOME/lock"`, only with a matching token.

Two runs racing a takeover can still both pass the re-read for an instant. That residual
two-writer risk is accepted: the commit order below is idempotent, so the worst case is one
report shown twice, never a lost fact.

## Commit order and delivery (at-least-once)

The report file starts with a delivery header:

```
---
run: 4be1a09c
notified: false
items: [9f2c1e…, 07aa31…]
---
<the report, exactly as notified>
```

Order, each file staged in `tmp/<runid>/` then moved:

1. `runs/<stamp>-<runid>.md`, with `notified: false`.
2. Append to `cold.jsonl` (skip an `id` already there).
3. Append to `tombstones.jsonl` (skip only a line with the same `id`, `reason` and `dropped_at`
   day: a later drop of the same `id` for another reason is a new line).
4. Rewrite `hot.jsonl` (states, `surfaced_count`, `last_surfaced_at`; promoted and dropped items
   removed), then `activity.jsonl` and `agreements.jsonl` (new lines added, lines over 30 days removed).
5. `watermark.json`.
6. Remove `tmp/<runid>/`, set `notified: true` in the report file, release the lock.
7. Send the final message — the notification. Nothing follows it.

At the start of every run, each report still at `notified: false` is **printed at the top of the
new report** under « Rapport non lu du <JJ/MM HH:MM> : », then set to `notified: true` in the
new run's step 6. Items whose `id` is listed in such a report are recorded as surfaced and not
printed a second time in the new run's own sections.

| Crash | What the next run finds | Outcome |
|---|---|---|
| Before 1 | Nothing written. | Same window read again. |
| After 1, before 5 | Unread report; watermark not moved. | Report re-surfaced; window read again; its items matched by `id`, shown once. |
| After 2 or 3, before 4 | A cold line or tombstone whose item is still in hot. | The append is skipped by `id`; hot is cleaned. No fact is lost. |
| After 5, before `notified: true` | Unread report; memory consistent. | Report re-surfaced. |
| After `notified: true`, before the message | Nothing. | The one remaining window: the report is on disk only. Accepted. |

## Privacy

- **No salary, bonus or compensation data**: such a segment is `NOTHING` and is not stored.
- No secret, token, signed URL or customer personal data. Nothing from the private Linear team `GTE`.
- Quotes are evidence, not transcripts: 300 characters, 3 per item. Transcripts are never written to disk.
- Deleting `KYP_HOME` is always safe: the next run is a first run.

## Corruption and missing files

| Situation | Behaviour |
|---|---|
| `KYP_HOME` or `watermark.json` missing | Create; first run (14 days). |
| `watermark.json` unparseable | Move it to `watermark.json.corrupt-<stamp>`, treat as missing, `watermark réinitialisé` in the footer. |
| An unparseable line in a `.jsonl` file | Skip it, copy the original file to `<name>.corrupt-<stamp>` before any rewrite, say how many lines were skipped. |
| `hot.jsonl` missing with a watermark present | Empty hot tier; say so (an alert may be shown once more). |
| `perimeter.md` or its pointer target missing | Missed-only mode. |
| Cannot create or write `KYP_HOME` (any `mkdir` error other than an existing `lock/`, or a failed write) | **Unsaved mode**: no lock, no memory write, no watermark advance. Memory is read if readable; the report is still sent, with `mémoire non enregistrée` in the footer; the next run repeats it. |

Never repair a file by guessing its content and never reset silently: each recovery is one footer item.
