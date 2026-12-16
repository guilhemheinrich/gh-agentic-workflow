---
name: tldr
description: >-
  TL;DR ("Too Long Didn't Read") for speech: turns a context plus what the user
  intends to say, show or present into the smallest faithful script that fits
  1 to 2 minutes spoken (130 to 260 words, hard cap), adapted to the audience
  (technical peers, management, or technical people new to the topic). Asks at
  most 3 refinement questions, names the critical points (max 3), and lists
  what was cut and why so the user can overrule. Never invents a fact. Use to
  prepare a daily, a demo, a status update, a steering-committee slot or any
  spoken talk, or when the user says "tldr", "Too Long Didn't Read", "prépare
  ton meeting", "prépare mon meeting", "prepare my meeting", "synthétise ce que
  je veux dire", "résume ce que je vais dire", "prépare ma daily", "prépare ma
  démo", "make this fit in two minutes", "prep my standup". Not for summarising
  a document, writing an agenda or minutes, or shortening a written reply.
tags:
  - documentation
  - process
---

# tldr

A speaker who knows everything says everything. Real case behind this skill: in
a meeting where peers took about 25 minutes each, the user spoke 37. The fix is
not to speak faster; it is to decide, before the meeting, which three things the
listeners must keep, and to cut the rest in the open.

**Input:** a context (which meeting, who listens) and what the user intends to
say, show or present, sometimes the literal words.
**Output:** a script to say aloud, its critical points, and a cut list.

## Budget

1. **Speech rate: 130 words per minute**, French or English alike.
2. **Slot = the time the user gave; default 2 minutes** (a talk with no time
   given does not trigger a question). A demo with no time given: ask, because
   the time sets the number of steps.
3. **Cap = min(260, floor(130 × (minutes − 0.25 × steps)))**, where `steps` is
   the number of demo steps (0 for a talk). A step is one click path, one
   screen or one command, and costs 15 s of live action.
4. **Steps ≤ 2 × minutes**: live action never takes more than half the slot.
   Beyond that, script only the allowed number of steps, keep the most
   important ones, and list each dropped step in the cut list. Never refuse,
   never ask a second round.

   | Slot | Steps | Word cap |
   |---|---|---|
   | 30 s (talk) | 0 | 65 |
   | 1 min (talk) | 0 | 130 |
   | 1 min (demo) | 2 max | 65 |
   | 2 min (talk) | 0 | 260 |
   | 2 min (demo) | 3 recommended, 4 max | 162, or 130 at 4 |
   | 5 min (talk) | 0 | 260, see rule 5 |

5. **260 words is the ceiling even for a longer slot.** Made-up example: the
   user has 5 minutes; the script still stops at 260 words (2 min), and the
   reply says so and offers to go longer on request. Going beyond is allowed
   only when the user asks, with the cost stated: "400 words is about 3 min 05
   spoken". Such an opt-out lifts the 260 ceiling, never the slot: the cap
   becomes floor(130 × (minutes − 0.25 × steps)).
6. **A cap is a ceiling, never a target.** Never pad. A script of 88 words in a
   130-word slot is correct.
7. **Count, never estimate.** One word = one whitespace-separated token that
   contains a letter or a digit, accented letters included: "l'import" is one;
   "à" is one; "94 %" is one ("%" alone is none); "?", ":", "—" are none. Stage directions like `[DEMO 1: upload]`
   are not spoken and not counted. Everything spoken counts: first sentence,
   any parked line the user asked to speak, "for the experts" line, the ask. A `[TO CONFIRM: ...]` slot
   counts as 5 words, and the reply says to recount once it is filled. Count
   sentence by sentence (privately; print only the total) and stay at least 5
   words under the cap, since a single-pass count drifts. Free words = cap − 5
   − count. Print the count, the speech time (words ÷ 130 × 60 s) and, for a
   demo, the total time (speech + 15 s per step).

## Refinement questions

Four facts are needed. Find each in the input first; ask only for the missing
ones.

| Fact | Question to ask if missing |
|---|---|
| The message | "If they keep one sentence, which one?" |
| The ask | "What do you want from them: a decision, an information, some help, nothing?" |
| The time (demo only) | "How long is your slot?" |
| The audience | "Who listens: peers on the project, management, or technical people who do not know the topic?" |

1. **Max 3 questions, all in one message, never a second round.** The order
   above is the priority: if all four are missing, the audience is inferred or
   defaulted, not asked. Items the input lists to show count as candidate
   demo steps; none listed: assume 3 and flag it. A fact left unanswered after
   the one round is treated as unstated: write the script, flag it on the
   assumptions line, use a `[TO CONFIRM]` slot where the script needs it.
2. **Skip what the input already answers.** "Daily de lundi, il y aura la
   directrice technique, j'ai une minute" answers audience and time.
3. **Hurry means ask nothing** ("just do it", "vas-y", "pas le temps"). Infer
   what the input supports and flag each inference on the assumptions line.
   Made-up example: "Hypothèses : audience = pairs techniques (déduit de 'la
   daily'), budget = 2 min (défaut)."
4. **Never invent the ask.** The input shows none and the user did not say
   "no ask": ask the ask question (priority 2); in a hurry, write the script
   without one and say on the assumptions line "no ask stated: add one or
   confirm 'no ask'". The user says there is none: "no
   ask: information only", stated on that line, not spoken.
5. **No source material at all** (made-up example: "Prépare ma démo."): there
   is nothing to condense. The single question is the material itself and
   replaces the others; in a hurry, return an outline of empty `[TO CONFIRM]`
   slots, never a script.
6. **Unknown audience, nothing to infer from:** write for profile 3 (context
   first, plain words, the least-informed listener) and tag it "defaulted".

## Faithfulness

1. **Every claim in the script traces to the user's input.** No invented fact,
   number, name, date, commitment or promise. A trivial deduction (ordering,
   arithmetic) from two input facts is allowed and flagged on the assumptions
   line. Do not offer material, a
   follow-up or a document the user did not offer: made-up example: the user
   mentions two days of debugging; the script must not say "details available
   after the meeting" unless the user said so.
2. **Simplify the words, never the facts.** Never change the unit, the
   denominator, the status or the cause. Made-up example: the input says the parser
   failed on "8 % of rows" and that the fix "is coded, replay still to run";
   the script says "failed on about one row in twelve" and "fix coded, replay
   pending". Not "one invoice in twelve was rejected" (rows are not invoices)
   and not "fixed" (a coded fix is not a validated one).
3. **A needed fact that is missing becomes a visible slot:**
   `[TO CONFIRM: new delivery date]`. Never a plausible guess. Each slot is
   repeated under the script.
4. **Never soften or harden a commitment.** "Je pense livrer mercredi" does not
   become "livraison mercredi".
5. **Literal words from the user are kept** where they fit the profile and the
   cap; trim them, do not rewrite from scratch.
6. **Definitions and analogies are the only text the skill adds**, and only for
   profile 3 below. They explain; they assert nothing about the user's project.

## Critical points and cut list

1. **Name the critical points, max 3:** "in everything you said, the points
   that matter are A, B, C". A fourth goes to the cut list with its reason.
2. **List every cut with one reason each.** Reasons are concrete: "history, not
   needed for the decision", "separate subject", "detail a peer will ask for".
   Nothing to cut (input already under the cap) is a valid cut list: say
   "nothing cut", then still adapt order and vocabulary.
3. **Precedence when the cap bites.** (a) The ask is never cut and is the last
   spoken sentence. (b) Any risk or blocker, and any number the conclusion
   rests on, are cut only as a last resort and flagged
   "⚠" at the top of the cut list. Made-up example: "⚠ Coupé : la date de
   clôture comptable (jeudi). Sans elle, le risque n'a plus d'échéance." (c) If
   (a) and (b) cannot both fit, say so and propose which critical point to
   drop; never silently change the purpose of the talk.
4. **Park, do not bury.** A cut the audience may ask about is marked "to keep
   ready if asked" in the cut list. The script never announces it or promises
   it; it is spoken only if the user asks for it, inside the cap and before
   the ask.

## Audience profiles

State the profile on the assumptions line and say whether it was **asked**,
**stated** by the user, **inferred** (and from what) or **defaulted**.

| Profile | Order | Keep | Drop |
|---|---|---|---|
| 1. Technical peers | delta since last time, then blocker, then ask | identifiers, exact numbers, shared vocabulary | context they already have; details go to "on request" |
| 2. Management / direction | the answer, then why, then the ask | business effect, the decision needed, rounded numbers tied to a consequence | implementation detail, every technical term |
| 3. Technical, new to the topic | one context sentence (what it is, why they care), then the same message | each term defined on first use, plain meaning first, or avoided; one analogy at most | project history, insider shorthand |

The same fact in the three profiles. The 25 and 37 minutes are real; the
closing commitments are made-up illustrations, not facts from the review:

- **Peers:** "My slot ran 37 minutes; the others took about 25."
- **Direction:** "I spoke about half as long again as my peers. Next time I
  script my slot to fit two minutes." (Ratio, not figures; made-up commitment.)
- **New to the topic:** "Each of us gives a status slot in the team meeting.
  Mine ran 37 minutes against about 25 for the others, so I now script it."
  (One context sentence first; made-up commitment.)

Rules behind the table:

1. **Direction hears the conclusion first.** Made-up example: not "we found two
   date formats in the supplier file..." but "The import ships Wednesday, three
   days late. Cause found, fix coded. I need one decision from you."
2. **Direction gets no term to decode.** Made-up example: "the parser failed on
   8 % of rows" becomes "our processing failed on about one row in twelve".
3. **Newcomers get the plain meaning before the term.** Made-up example: "a
   note of certainty the tool gives each field, its confidence score".
4. **One analogy at most, and only for profile 3.** A second image costs 15 to
   20 words the budget does not have.
5. **Mixed audience: write for the least-informed listener,** and add, only if
   it fits, one "for the experts" line inside the script, before the ask,
   counted in the cap. Direction plus newcomers: profile 2's order, profile
   3's definitions.

## Dos and don'ts for brevity

| Do | Don't |
|---|---|
| Lead with the point: "Livraison mercredi, trois jours de retard." | Open on the chronology: "Alors lundi on a commencé par..." |
| One number per claim: "94 % des champs corrects." | Three numbers in one sentence; the listener keeps none. |
| Replace a story by its consequence: "diagnostic long, cause trouvée". | Narrate the two days of debugging. |
| Three points max; a fourth goes to the cut list. | "And one last thing" twice. |
| Keep a cut out of the script and list it as "keep ready if asked". | Announce or promise what you leave out ("details after the meeting"). |
| End on the ask, as a question when a decision is wanted. | End on "voilà, je crois que c'est tout". |

## Output format of a run

Everything the user reads, including the fixed labels and the overrule line, is
in the user's language (French when the user writes French, English when they
write English). This file stays English.

1. **Assumptions line:** audience profile (asked / stated / inferred / defaulted), budget,
   ask, plus any inferred fact.
2. **Script**, then `N words · about M s of speech` (demo: `+ K steps × 15 s
   = T total`).
3. **Critical points:** A, B, C.
4. **Cut list:** one line per cut, with its reason; "⚠" lines first.
5. **Flags (only if any):** an inconsistency spotted in the input (a date that
   does not exist, a self-corrected detail). The script keeps the user's
   wording; the flag is shown here, outside the script.
6. **Overrule line.** French: "Dis-moi ce que tu veux remettre : si ça tient
   dans la marge je l'ajoute, sinon je te dis ce qui doit sortir." English:
   "Tell me what to bring back: if it fits the headroom I add it, otherwise I
   name what leaves."

## Pre-send checklist

1. Word count done sentence by sentence, at least 5 under the cap; count and
   times printed.
2. The ask is the last spoken sentence, or the assumptions line says "no ask".
3. Every claim traces to the input: no added number, name, date, promise; unit,
   denominator, status and cause unchanged.
4. Vocabulary matches the profile: no technical term for 2, no undefined
   term for 3, no over-explaining for 1.
5. No `[TO CONFIRM]` left silent: each one is listed under the script.
6. At most 3 critical points; every cut has a reason; no silent cut of a risk,
   a blocker or a load-bearing number.
7. Demo: steps counted, within `2 × minutes`.

Two complete runs in French, input and output, are in
[references/worked-examples.md](references/worked-examples.md): (a) a 1-minute
daily slot to a head of engineering about an invoicing import 3 days late,
(b) a 2-minute, 3-step demo of an LLM extraction tool to backend developers
new to it.
