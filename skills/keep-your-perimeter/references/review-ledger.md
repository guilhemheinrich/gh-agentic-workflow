# Review ledger

Adversarial review history of this skill, one row per finding. Charter of every round: *Guilhem
is reliably told when he drifts or misses something, with few false alarms; nothing-to-report is
valid; no guessed attribution (Notion transcripts have no speakers).* Later rounds are appended
below; rows are never rewritten.

Dispositions: **fixed** (the root cause is removed), **accepted** (real, kept as a stated limit),
**rejected** (not applied, with the reason).

## Root causes (round 1)

| RC | Root cause | Fix, in one line |
|---|---|---|
| RC1 | Commit and delivery were not a recoverable state machine. | At-least-once delivery: report file with `notified: false` first, cold before hot, idempotent appends, unread reports re-surfaced (`memory.md` §Commit order). |
| RC2 | Deferred items had no way back into a run. | Candidate set = new segments ∪ hot items in `pending_overflow` / `unchallenged` / `reminder_due`; `state`, `last_surfaced_at` added. |
| RC3 | Judgment was tied to the perimeter and the date at first read. | `perimeter_rev` + 14-day re-judgment on change; first-run rule replaced by the `stale` guard (resolved or past, never merely old). |
| RC4 | The watermark recorded edit times, not coverage. | `covered_until` per kind, advanced on complete listings only, empty windows included; `pending_pages`; saturation split; UTC everywhere; `Hebdo Tiger` rows in `hebdo` only. |
| RC5 | "Out of perimeter" had two contradictory definitions. | Drift needs a written line (Others', Grey zone without agreement, breached stop-rule); unlisted subject = footer line, no stop order. |
| RC6 | Attribution could be guessed. | « tu » inference deleted; `mentions_g` (certain / ambiguous / no); `uncertain` never named; a drift cannot rest on `uncertain`. |
| RC7 | Evidence levels had three definitions. | One table; own page = `stated`; challengers never change the level; promotion needs surfaced + verification; a drift is never promoted. |
| RC8 | The challenger could not see what a multi-source drift rests on, and doubt was not recorded. | `evidence[]` (3 quotes), `local_facts[]`, `confidence`; fail-open shows `firm` only; quote-less candidates decided locally. |
| RC9 | Identity was a quote hash, and tombstones carried no meaning. | Key = subject + class + value; changed value = new item with `supersedes`; tombstones carry subject / class / gist; lone `drop` does not tombstone. |
| RC10 | The `MISSED` tests used evidence the run did not have, and "mentioned" stood for "known". | Two reference pages fetched every run; comparison by date and by proposition; Linear failure is not evidence; `participants: null` ≠ `[]`. |
| RC11 | Privacy covered quotes only, and transport wrote outside the allowed area. | Every payload field sanitised, payload reduced, local validator, transport in `KYP_HOME/tmp/`. |
| RC12 | The lock was an age check without ownership. | Lease: token, heartbeat, 20-minute run budget, atomic takeover by rename, release only with the token. |
| RC13 | The execution contract did not match the commands prescribed. | Explicit host command list, no interpreter, `$KYP_LLM_ASK` resolved once, per-child `wait $pid`, `bash script`, no login shell assumed. |
| RC14 | The cost claim was a guess. | Claim removed; `--max-tokens 1500` + estimate from `--top` prices against `KYP_MAX_USD_PER_RUN`; empty completion = failed call. |
| RC15 | The stop sentence had two shapes. | One class `DRIFT`, one template « Problème : <fait>. Hors périmètre : arrête. ». |
| RC16 | Unattended prerequisites were unverified. | Preflight (`notion-get-self`) + prerequisite checklist run in the scheduled context. |

## Round 1 — reviewer `gpt` (verdict: NOT IMPLEMENTABLE, 29 findings)

| Round | Reviewer | Finding | RC | Disposition |
|---|---|---|---|---|
| 1 | gpt | 1. A crash can lose an alert before delivery | RC1 | fixed — except the instant between `notified: true` and the final message: accepted (see Notes). |
| 1 | gpt | 2. Partial commit can destroy a verified fact | RC1 | fixed — cold and tombstone appends precede the hot rewrite and are idempotent by `id`. |
| 1 | gpt | 3. Attribution rules permit guessing the addressee or actor | RC6 | fixed |
| 1 | gpt | 4. Out-of-scope definition contradicts itself on unlisted initiatives | RC5 | fixed |
| 1 | gpt | 5. Challenge cannot validate multi-segment drift or `quote: null` | RC8 | fixed |
| 1 | gpt | 6. Overflow, reminders, deferred challenges have no replay path | RC2 | fixed |
| 1 | gpt | 7. Semantic dedupe suppresses new decisions and deadlines | RC9 | fixed |
| 1 | gpt | 8. Tombstone schema cannot support semantic dedupe | RC9 | fixed |
| 1 | gpt | 9. `MISSED` test needs evidence incremental collection lacks | RC10 | fixed |
| 1 | gpt | 10. Mentioning a subject treated as knowing its later developments | RC10 | fixed |
| 1 | gpt | 11. Incomplete collection recorded as processed | RC4 | fixed for truncated pages, capped transcripts and failed fetches (`pending_pages`). **Accepted** for a decision absent from a meeting's AI summary: reading every transcript is out of budget; the limit is stated in `sources-and-adapters.md`. |
| 1 | gpt | 12. Enumeration has no completeness guarantee | RC4 | fixed — a single day that still saturates stays `partiel` on every run: accepted, visible. |
| 1 | gpt | 13. Redaction does not cover every payload field | RC11 | fixed |
| 1 | gpt | 14. Challenge writes outside the authorized directory | RC11 | fixed |
| 1 | gpt | 15. A verified alert can leave hot before first delivery | RC1 / RC7 | fixed — promotion requires `surfaced_count` ≥ 1; a drift is never promoted. |
| 1 | gpt | 16. Missed-only fallback discards drift evidence for good | RC3 | fixed |
| 1 | gpt | 17. First-run suppression discards still-active drift by age | RC3 | fixed |
| 1 | gpt | 18. Stale-lock protocol admits concurrent writers or deadlock | RC12 | fixed |
| 1 | gpt | 19. Filesystem operations vs host-tool restriction; fish vs `zsh -c` | RC13 | fixed |
| 1 | gpt | 20. Bare `wait`, unused `$KYP_LLM_ASK`, unsupervised deadline | RC13 | fixed |
| 1 | gpt | 21. Fail-open shows doubtful candidates | RC8 | fixed |
| 1 | gpt | 22. Challenger consensus treated as factual evidence | RC7 | fixed |
| 1 | gpt | 23. Empty windows and missing watermarks conflict | RC4 | fixed |
| 1 | gpt | 24. `Hebdo Tiger` row assigned to two kinds | RC4 | fixed |
| 1 | gpt | 25. Unknown attendance conflated with absence | RC10 | fixed |
| 1 | gpt | 26. Cost claim has no enforceable bound | RC14 | fixed |
| 1 | gpt | 27. Stop message not consistently implemented | RC15 | fixed |
| 1 | gpt | 28. Unattended prerequisites do not establish tool access (speculative) | RC16 | fixed — it can only be proven by the one scheduled test run the checklist now requires. |
| 1 | gpt | 29. Report filenames collide within a minute | RC1 | fixed — UTC seconds + run id. |

## Round 1 — reviewer `gemini` (verdict: IMPLEMENTABLE WITH FIXES, 12 findings)

| Round | Reviewer | Finding | RC | Disposition |
|---|---|---|---|---|
| 1 | gemini | 1. `DRIFT` contradicts itself on unlisted subjects | RC5 | fixed — the contradiction is removed. The implied remedy (alert on any unlisted subject) is **rejected**: an incomplete perimeter file would turn into stop orders; unlisted subjects go to the footer instead. |
| 1 | gemini | 2. Own-page promotion pollutes cold; evidence levels differ across files | RC7 | fixed |
| 1 | gemini | 3. Tombstones lack fields; append-only vs pruning; lone `drop` suppresses | RC9 | fixed — pruning is a manual maintenance step outside a run. |
| 1 | gemini | 4. `high_water` vs empty windows: perpetual backfill, false gap alerts | RC4 | fixed |
| 1 | gemini | 5. `MISSED` test 1 depends on rows the collection skips | RC10 | fixed |
| 1 | gemini | 6. Two files disagree on naming `uncertain` speakers | RC6 | fixed |
| 1 | gemini | 7. `surfaced_count` and watermark written before delivery | RC1 | fixed — same residual window as gpt 1. |
| 1 | gemini | 8. No re-entry path; no `last_surfaced_at` | RC2 | fixed |
| 1 | gemini | 9. Payload leaks names in `perimeter` / `perimeter_entry`; Guilhem unredacted | RC11 | fixed |
| 1 | gemini | 10. Search fallback misses pages; `Hebdo Tiger` split across kinds | RC4 | fixed — narrowed monthly queries + cursor, else `partiel`. |
| 1 | gemini | 11. `wait` discards exit codes; single quote breaks transverse scattering | RC13 / RC8 | fixed |
| 1 | gemini | 12. Lock race and missing `owner.json`; unnormalized timestamps | RC12 / RC4 | fixed |

## Notes (round 1)

Simplifications made while fixing, each removing machinery rather than adding it:

- `BLOCKER-OUT-OF-SCOPE` merged into `DRIFT` (shape `others`): one class, one sentence.
- Challenger verdict `downgrade` removed: `keep` or `drop`. Weak evidence is a `drop`; two drops
  tombstone, and a `firm` candidate with newer evidence may come back.
- The challenger payload no longer carries the whole perimeter: `mine` titles plus each
  candidate's own `perimeter_entry`. Manager flags and objectives are not sent.
- The first-run suppression rule is gone: the general `stale` guard covers it.
- The outage streak is a counter in `watermark.json`, not a scan of past reports.

Residual, accepted:

- **Delivery window.** `notified: true` is written as the last tool action, just before the
  final message. A crash exactly there leaves a report on disk that is not re-surfaced. Leaving
  `notified: false` until the next run would close it, at the price of printing every report
  twice; the duplicate was judged worse than the window.
- **Summary-first meetings** (gpt 11) and **a single saturated day** (gpt 12), as noted above.
- **Misses are not challenged**: they are gated by the four tests and cost one line when wrong.

## Round 2 — reviewer `gpt-6.3-astra` (verdict: IMPLEMENTABLE WITH FIXES, 12 findings)

| Round | Reviewer | Finding | Root cause | Disposition |
|---|---|---|---|---|
| round 2 | gpt-6.3-astra | 1. Incremental collection cannot establish the history drift detection needs | `local_facts` had no data source | fixed — `activity.jsonl` and `agreements.jsonl`, fed from every normalized page, 30 days; stop-rule counts and agreement lookups read them. A young index makes the candidate `doubtful`. |
| round 2 | gpt-6.3-astra | 2. Deferred misses reject themselves on re-entry | Memory test did not exclude the item's own id | fixed — only another id, or an already surfaced item, blocks. |
| round 2 | gpt-6.3-astra | 3. Execution protocol violates the Docker-only boundary | Host commands listed without stating their status against the rule | fixed in text — stated as a narrow carve-out (file plumbing under `KYP_HOME`, the `llm-ask.sh` shell client). **Open: Guilhem must confirm it**; the skill is not to be scheduled before. |
| round 2 | gpt-6.3-astra | 4. Search fallback narrows by title month while coverage is by edit time | Title date used as a proxy for edit date | fixed — month narrowing deleted; unfiltered query paged to exhaustion, else `partiel` and no advance. Accepted: without server-side filters and without a cursor, `hebdo` pages and `Point Ju` stay `partiel`. |
| round 2 | gpt-6.3-astra | 5. A tombstone for one action suppresses a different action on the same entry | Drift key was shape + entry only | fixed — the key carries a short normalised action phrase. |
| round 2 | gpt-6.3-astra | 6. Stale-lock takeover is not exclusive | Rename without re-reading ownership | fixed — claim directory, rename, re-read of `owner.json`, token check before every write. Residual two-writer instant accepted: the commit order is idempotent. |
| round 2 | gpt-6.3-astra | 7. Tombstone append skipped when the id exists | A dated event was treated as a fact about an id | fixed — idempotent on (id, reason, day); the latest line per id decides. |
| round 2 | gpt-6.3-astra | 8. Cost ceiling is an estimate, not an enforced bound | Claim stronger than the mechanism | fixed — renamed "estimated bound"; `chars / 2` on a 12 000-character payload; prices bound to the slugs actually called; 2 calls per run, no retry; empty completion = failed call. Accepted: a provider can still bill more than estimated. |
| round 2 | gpt-6.3-astra | 9. Validator fails open on errors and lacks names from deferred evidence | Dictionary built from the current run only; `||` hid errors | fixed — `names[]` stored on hot items and added to the dictionary; the calls happen only when both `grep` exit exactly 1. |
| round 2 | gpt-6.3-astra | 10. One oversized candidate blocks the challenge queue | No per-field bound | fixed — per-field bounds; a candidate that cannot fit alone is decided locally and skipped. |
| round 2 | gpt-6.3-astra | 11. Attendance: `[]` undefined, `null` wording asserts he heard it | Two encodings of "unknown", one wording | fixed — `null` and `[]` are both unknown attendance; wording « mentionné en réunion, pas encore tracé ». |
| round 2 | gpt-6.3-astra | 12. Template hints contradict missed-only rules | Unchecked hints admitted as relevance | fixed — an unchecked hint is never a "Mine" entry; missed-only admits confirmed entries or a certain mention only. |

Trend: round 1 — 41 findings, 2 verdicts (NOT IMPLEMENTABLE / IMPLEMENTABLE WITH FIXES); round 2 —
12 findings, IMPLEMENTABLE WITH FIXES. Findings 2, 5, 7 and 9 are defects introduced by round 1
fixes (RC2, RC9, RC1, RC11).

## Round 3 — reviewer `gpt-6.3-astra` (verdict: IMPLEMENTABLE WITH FIXES, 12 findings)

Most findings are second-order effects of the history index added in round 2. This round
narrowed claims rather than adding machinery.

| Round | Reviewer | Finding | Root cause | Disposition |
|---|---|---|---|---|
| round 3 | gpt-6.3-astra | 1. Any recorded assignment suppresses a grey-zone drift | "Agreement" was any assignment, approver unchecked | fixed — a line needs a named approver; suppression needs the approver the perimeter entry names. |
| round 3 | gpt-6.3-astra | 2. The index cannot establish the stop-rules the template offers | Template promised duration and parallelism; the index holds dates and subjects | fixed by narrowing — one rule, the scatter limit (distinct non-Mine subjects in 7 days). **Accepted limit**: duration-based rules are out of scope until a time source exists. |
| round 3 | gpt-6.3-astra | 3. Editing a page does not retract what was extracted from it | Index appended instead of replaced | fixed — a re-processed page's lines, and its never-surfaced hot items, are deleted before re-extraction. |
| round 3 | gpt-6.3-astra | 4. Superseded decisions stay blockers when a decision is reversed | Lookups did not exclude superseded propositions; ids collided on a returning value | fixed — lookups ignore superseded propositions; the superseded id is hashed into the new id. |
| round 3 | gpt-6.3-astra | 5. Deferred items cannot be re-validated on attribution and attendance | Hot evidence dropped the segment's attribution fields | fixed — `speaker`, `speaker_status`, `mentions_g`, `participants`, `own_row` persisted per evidence entry. |
| round 3 | gpt-6.3-astra | 6. `MISSED` admits what Guilhem wrote himself | No exclusion of his own row | fixed — `own_row: true` is never a miss, in any mode. |
| round 3 | gpt-6.3-astra | 7. A permanently partial search blocks the perimeter revision | Revision stored globally, on all-kind completeness | fixed — `perimeter_rev` is per kind and is set even when the kind was judged `partiel`. |
| round 3 | gpt-6.3-astra | 8. The validator dictionary stores customer personal data | Dictionary covered customers | fixed — people only; customers are masked by pattern; file mode 600, removed by an `EXIT` trap. |
| round 3 | gpt-6.3-astra | 9. Failed fetches end up processed without content | One terminal rule for partial and failed pages | fixed — `fetch_failed` is never processed; retried while within 14 days, reported once. |
| round 3 | gpt-6.3-astra | 10. The challenge queue can starve new candidates | Carried-over items always first, unbounded retries | fixed — 2 of 6 slots reserved for new candidates; 3 attempts then a local decision; an oversized candidate never re-enters. |
| round 3 | gpt-6.3-astra | 11. The 75-second bound excludes the ranking call | Ranking had no deadline | fixed — ranking under `--budget 10`, calls under `--budget 60`. `llm-ask.sh`'s own wall-clock budget is used instead of `timeout`, which stock macOS does not ship. |
| round 3 | gpt-6.3-astra | 12. The scheduled prerequisite passes without the two required databases | Preflight checked identity only | fixed — My meetings and Daily Tiger are probed separately; « Source indispensable illisible » fails the acceptance check. |

Trend: 41 → 12 → 12 findings. Round 3 opened no new area; findings 1, 2, 3 and 8 are effects of
round 2's fixes for findings 1 and 9.

**Review coverage, stated honestly.** Rounds 2 and 3 had a **single effective reviewer**. The
second lanes — `gemini-4-neon`, `kimi-k3.1-pro`, `deepseek-v4.1-flash` — returned empty content
with `finish_reason=length`, and `minimax` was blocked by the account's zero-data-retention
policy. The convergence above is one model's view, not a panel's.

## Round 4 — reviewer `gpt-6.3-astra` (verdict: IMPLEMENTABLE WITH FIXES, 10 findings)

Final revision pass: smallest edits, no new file, no new concept beyond one key part (`aspect`)
and one state (`withdrawn`).

| Round | Reviewer | Finding | Root cause | Disposition |
|---|---|---|---|---|
| round 4 | gpt-6.3-astra | 1. Normalized record omits `own_row` | Field persisted in memory but never produced by the adapter | fixed — `own_row` in the record, computed from the contributor id; separate from `mentions_g`. |
| round 4 | gpt-6.3-astra | 2. Supersession replaces independent propositions on one subject | Replacement scoped to subject + class only | fixed — `aspect` added to the key; replacement only within one aspect, `MISSED` only. |
| round 4 | gpt-6.3-astra | 3. Reminder for a drift the edited page withdrew | Surfaced items kept their obsolete quote | fixed — state `withdrawn`: no reminder, never shown again. |
| round 4 | gpt-6.3-astra | 4. Partial re-judgment skips pages absent from that listing | Revision tracked per kind, not per page | fixed — `judged_rev` per processed page; a page is skipped only if unchanged and judged against the current perimeter. |
| round 4 | gpt-6.3-astra | 5. Approval attributed only by an AI summary suppresses a drift | Agreement index ignored attribution reliability | fixed — indexed only from the approver's own row or a `known` speaker. |
| round 4 | gpt-6.3-astra | 6. One approval authorizes every later intervention on the subject | Agreement had no scope and no end | **accepted with mitigation** — `action` gist, 30-day validity, compatibility judged by pass 1. Residual: the scope match is a model judgment, lenient by direction. |
| round 4 | gpt-6.3-astra | 7. Challenge state destroyed when the evidence page is re-processed | Deletion before re-extraction lost queue metadata | fixed — an item re-yielded with the same id keeps `first_seen`, `challenge_attempts` and state. |
| round 4 | gpt-6.3-astra | 8. Superseded cold facts block again once their replacement expires | Supersession lived only in a hot item's field | fixed — the current value is the latest surfaced one among hot items, cold facts and `expired` tombstones (which now carry `aspect` and `value`). |
| round 4 | gpt-6.3-astra | 9. Unwritable memory directory has no path through the lock | Every `mkdir` failure read as an existing lock | fixed — unsaved mode: no lock, no write, report sent with `mémoire non enregistrée`. |
| round 4 | gpt-6.3-astra | 10. Scheduled prompt still prescribes a one-read preflight | Prompt body not updated with the round 3 fix | fixed — prompt states the identity read, the two separate listings and « Source indispensable illisible ». |

## Termination

- **Trend**: 41 → 12 → 12 → 10 findings over four rounds.
- **Verdicts**: round 1 NOT IMPLEMENTABLE (gpt) / IMPLEMENTABLE WITH FIXES (gemini); rounds 2, 3
  and 4 IMPLEMENTABLE WITH FIXES. From round 2 on, the findings are second-order edge cases of
  the history and agreement machinery, not new areas.
- **Reviewers**: round 1 had two; rounds 2 to 4 had a **single effective reviewer**
  (`gpt-6.3-astra`). The other lanes returned empty content with `finish_reason=length`, or were
  blocked by the account's zero-data-retention policy.
- **How it ended**: by accepted dispositions after the budget of 4 rounds. **This is not a clean
  verdict.** The round 4 fixes have not been reviewed.

Accepted residual limits, in one place:

| Limit | Why it is accepted |
|---|---|
| A crash between `notified: true` and the final message leaves the report on disk only. | Closing it would print every report twice. |
| A meeting is judged on its AI summary; what the summary omits is not seen. | Reading every transcript is out of budget. |
| A single day whose listing still saturates, and `hebdo` pages / `Point Ju` when the search tool cannot prove completeness, stay `partiel`. | Stated in the footer at every run; what is returned is still judged. |
| Misses are not challenged. | Gated by four tests; a wrong miss costs one line. |
| Stop-rules are limited to the scatter count; duration-based rules are out of scope. | No time source exists in what the skill reads. |
| The scope of an approval (round 4, finding 6) is matched by pass 1's judgment, in the lenient direction. | A stricter match needs structure the sources do not carry. |
| The cost figure is an estimated bound; a provider can bill more. | `--max-tokens`, 2 calls per run and no retry bound it in practice. |
| Customer names are masked by pattern, not checked by the validator. | A customer list would itself be personal data stored locally. |
| Two runs racing a stale-lock takeover can both write for an instant. | The commit order is idempotent: worst case, a report shown twice. |
| The host-command carve-out (file plumbing under `KYP_HOME`, `llm-ask.sh`) is pending. | Guilhem's decision; the skill is not to be scheduled before. |
