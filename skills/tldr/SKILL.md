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
  talk, or when the user says "tldr", "Too Long Didn't Read", "prépare ton
  meeting", "prépare mon meeting", "prepare my meeting", "synthétise ce que je
  veux dire", "résume ce que je vais dire", "prépare ma daily", "prépare ma
  démo", "fais court", "shorten what I want to say", "make this fit in two
  minutes", "prep my standup".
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

1. **Speech rate: 130 words per minute.** French counts the same as English.
2. **Default budget: 2 minutes = 260 words. Floor of the range: 1 minute = 130
   words.** If the user gave a time, use it: "j'ai une minute" means a 130-word
   cap, not 260.
3. **260 words is a hard cap.** Go beyond only when the user explicitly asks,
   and state the cost in the same reply. Made-up example: "400 words is about
   3 min 05 spoken, 1 min 05 more than the default slot."
4. **A demo budgets live action separately.** Only spoken words count as words;
   each demo step (one click path, one screen, one command) costs 15 seconds of
   the slot. Word cap = 130 × (minutes − 0.25 × steps). State the number of
   steps allowed:

   | Slot | Steps allowed | Live action | Word cap |
   |---|---|---|---|
   | 1 min | 2 max | 30 s | 65 |
   | 2 min | 3 (recommended) | 45 s | 162 |
   | 2 min | 4 max | 60 s | 130 |

   A fifth step in 2 minutes is refused the same way a 261st word is.
5. **Count, never estimate.** A word is a whitespace-separated token ("l'import"
   is one; a lone "?" or ":" is none); stage directions such as
   `[DEMO 1: upload]` are excluded. Print the count and the spoken time
   (words ÷ 130 × 60 s, plus 15 s per step).

## Refinement questions

Four facts are needed. Find each in the input first; ask only for the missing
ones.

| Fact | Question to ask if missing |
|---|---|
| The message | "If they keep one sentence, which one?" |
| The audience | "Who listens: peers on the project, management, or technical people who do not know the topic?" |
| The ask | "What do you want from them: a decision, an information, some help, nothing?" |
| The time | "How long is your slot?" |

1. **Max 3 questions, ideally 1 or 2, all in one message.** Never a second
   round: after the answers, write.
2. **Skip what the input already answers.** "Daily de lundi, il y aura la
   directrice technique, j'ai une minute" answers audience and time; asking
   them again is noise.
3. **Hurry means infer.** On "just do it", "vas-y", "pas le temps", ask
   nothing; infer the missing facts and flag each on the assumptions line.
   Made-up example: "Hypothèses : audience = pairs techniques (déduit de 'la
   daily'), budget = 2 min (défaut)."
4. **Never invent the ask.** If the user says there is none, write "no ask:
   information only". A missing time defaults to 2 minutes for a talk; for a
   demo, ask it, because it sets the number of steps allowed.

## Faithfulness

1. **Every claim in the script traces to the user's input.** No invented fact,
   number, name, date or commitment. Rounding is allowed ("8 %" becomes "about
   one in twelve"); adding is not.
2. **A needed fact that is missing becomes a visible slot:**
   `[TO CONFIRM: new delivery date]`. Never a plausible guess. Each slot is
   repeated under the script so none stays silent.
3. **Never soften or harden a commitment.** "Je pense livrer mercredi" does not
   become "livraison mercredi".
4. **Definitions and analogies are the only text the skill adds**, and only for
   profile 3 below. They explain; they assert nothing about the user's project.

## Critical points and cut list

1. **Name the critical points, max 3:** "in everything you said, the points
   that matter are A, B, C". If four seem critical, the fourth goes to the cut
   list with the reason.
2. **List every cut with one reason each.** Reasons are concrete: "history, not
   needed for the decision", "separate subject", "detail a peer will ask for".
3. **Three things are never cut silently:** the ask, a risk or blocker the
   audience must act on, and a number the conclusion rests on. If the budget
   forces one out, flag it with "⚠" at the top of the cut list. Made-up
   example: "⚠ Coupé : la date de clôture comptable (jeudi). Sans elle, le
   risque n'a plus d'échéance."
4. **Park, do not bury.** A cut the audience may want moves to a closing
   "available after the meeting" line instead of vanishing.

## Audience profiles

State the profile on the assumptions line and say whether it was **asked**,
**stated** by the user or **inferred** (and from what).

| Profile | Order | Keep | Drop |
|---|---|---|---|
| 1. Technical peers | delta since last time, then blocker, then ask | identifiers, exact numbers, shared vocabulary | context they already have; details go to "on request" |
| 2. Management / direction | the answer, then why, then the ask | business effect, the decision needed, rounded numbers tied to a consequence | implementation detail, every technical term |
| 3. Technical, new to the topic | one context sentence (what it is, why they care), then the same message | each term defined on first use, or avoided; one analogy at most | project history, insider shorthand |

The same fact in the three profiles. The 37/25 figures are real; the closing
commitments ("I now prepare...", "I now script it") are made-up illustrations,
not facts from the review:

- **Peers:** "My slot ran 37 minutes; the others averaged 25."
- **Direction:** "I spoke half as long again as my peers. I now prepare each
  slot to fit two minutes." (Conclusion and effect; 37/25 rounded to a ratio.)
- **New to the topic:** "Each of us presents a status slot in the team meeting.
  Mine ran 37 minutes against about 25 for the others, so I now script it."
  (One context sentence first.)

Rules behind the table:

1. **Direction hears the conclusion first.** Made-up example: not "we found two
   date formats in the supplier CSV..." but "The import ships Wednesday, three
   days late. Cause fixed. I need one decision from you."
2. **Direction gets no term to decode.** Made-up example: "the parser crashed
   on 8 % of rows" becomes "about one invoice in twelve was rejected".
3. **Newcomers get the term after its plain meaning.** Made-up example: "a
   note of certainty the tool gives each field, its confidence score".
4. **One analogy at most, and only for profile 3.** A second image costs 15 to
   20 words the budget does not have.
5. **Mixed audience: write for the least-informed listener,** then offer one
   line labelled "for the experts". Made-up example: "Pour les experts :
   l'endpoint est POST /extractions, schéma JSON imposé."

## Dos and don'ts for brevity

| Do | Don't |
|---|---|
| Lead with the point: "Livraison mercredi, trois jours de retard." | Open on the chronology: "Alors lundi on a commencé par..." |
| One number per claim: "94 % des champs corrects." | Three numbers in one sentence; the listener keeps none. |
| Replace a story by its consequence: "diagnostic long, cause corrigée". | Narrate the two days of debugging with truncated logs. |
| Three points max; a fourth goes to the cut list. | "And one last thing" twice. |
| Say what you are NOT covering: "Je ne parle pas du logging aujourd'hui." | Let the audience wonder whether you forgot it. |
| Park details: "L'historique des prompts est disponible après la réunion." | Cut silently, or squeeze the detail in at double speed. |
| End on the ask, as a question the audience can answer with one word. | End on "voilà, je crois que c'est tout". |

## Output format of a run

Written in the user's language (French when the user writes French). Section
labels are translated; this file stays English.

1. **Assumptions line:** audience profile (asked / stated / inferred), budget,
   ask, plus any inferred fact.
2. **Script**, followed by `N words · about M s spoken` (demo: `+ K steps × 15 s`).
3. **Critical points:** A, B, C.
4. **Cut list:** one line per cut, with its reason; "⚠" lines first.
5. **Optional:** a one-line opener and a one-line closing ask, when the script
   will be improvised around rather than read.
6. **Overrule line:** "Dis-moi ce que tu veux remettre, je retire autre chose
   pour rester sous le plafond." Bringing something back always names what
   leaves.

## Pre-send checklist

1. Word count measured, under the cap (130 / 260, or the demo cap); count and
   time printed.
2. The ask is present, in the last sentence, or "no ask" is stated.
3. Every claim traces to the input; no number, name or date added.
4. Vocabulary matches the profile: no undefined term for 2 and 3, no
   over-explaining for 1.
5. No `[TO CONFIRM]` left silent: each one is listed under the script.
6. At most 3 critical points; every cut has a reason; no silent cut of the
   ask, a risk or a load-bearing number.
7. Demo: steps counted, within the allowed number.

Two complete runs in French, input and output, are in
[references/worked-examples.md](references/worked-examples.md): (a) a 1-minute
daily slot to a head of engineering about an invoicing import 3 days late
(88 words), (b) a 2-minute, 3-step demo of an LLM extraction tool to backend
developers new to it (143 words).
