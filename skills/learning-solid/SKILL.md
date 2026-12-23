---
name: learning-solid
description: >-
  Use when a developer wants to learn, revise or be taught the SOLID principles
  (single responsibility, open/closed, Liskov substitution, interface segregation,
  dependency inversion), asks what one of them means or how two notions differ (DIP
  versus dependency injection versus inversion of control, syntactic versus
  behavioural subtype), or wants examples and counter-examples of SOLID found in
  their own codebase, given as a project path. Not for enforcing SOLID through lint
  rules (see eslint-solid-nestjs) and not for writing a project's guiding philosophy
  (see project-philosophy). Triggers on "SOLID", "SRP", "OCP", "LSP", "ISP", "DIP",
  "explain SOLID", "apprendre SOLID", "find SOLID examples in my code".
tags:
  - learning
  - solid
  - architecture
---

# Learning SOLID: theory, diagrams, and your own code

A learning skill for one developer. It teaches the five principles with one example
and one diagram each, then shows them in code the learner already knows: examples
**and** counter-examples found in a project they name. SOLID is a set of heuristics
for code that is easy to change without breaking, not a set of laws, and this skill
teaches it that way.

**Language (mandatory).** Everything addressed to the learner is written in their
language, the one of their request. Code, identifiers, file paths and the letters
S, O, L, I, D stay as they are. The files of this skill are in English; translate as
you teach.

## Two modes

| The request | Mode |
|---|---|
| No path: "explain SOLID", "what is ISP", "DIP vs DI" | Teach |
| A project path, optionally one principle: `<path> [srp\|ocp\|lsp\|isp\|dip]` | Explore |
| A path that does not exist or holds no source code | Say so, offer Teach |

## When not to use

- Enforcing SOLID or layer boundaries with static analysis: `eslint-solid-nestjs`.
- Writing or amending a project's guiding paradigm (`PHILOSOPHY.md`): `project-philosophy`.
- Reviewing a change for bugs, or auditing a system: this skill produces teaching
  material, not a list of defects to fix.

## Teach mode

Source: `references/theory.md`. Diagrams: `assets/overview.svg`, then `assets/srp.svg`,
`ocp.svg`, `lsp.svg`, `isp.svg`, `dip.svg` (standalone files, readable on light and
dark backgrounds).

For each principle asked for (all five when none is named), give, in this order:

1. The statement, in one sentence.
2. The vocabulary it needs, from the shared table (actor, contract, port…), only the
   terms used.
3. The before/after example, with its code.
4. The trap: what people get wrong about it.
5. The diagram: show the SVG where the harness can display a file, give its path
   otherwise.
6. The question to ask of one's own code.

Start a full tour with the overview diagram and end it with the guardrail
(over-engineering). After teaching, offer Explore mode on a project of theirs.

## Explore mode

**Read-only.** Nothing is written, moved or deleted in the explored project; no
build, test, install or formatter is run there; git is used only through commands
that read (`status`, `log`, `show`, `blame`, `diff`, `ls-files`). In a git
repository, note `git status --short` before starting and compare at the end.

### Steps

1. **Scope.** List the source directories; leave out dependencies, build output,
   generated and vendored code, and fixtures. On a large project, pick the part that
   holds the core logic and say which. State the scope in the report.
2. **Candidates.** For each principle in scope, run the searches of
   `references/exploration.md`. A search hit is a candidate, nothing more.
3. **Read, then judge.** Open the file of every candidate you intend to keep, and
   what the deciding test needs: the callers for ISP and LSP, the other branch sites
   for OCP, the imports for DIP. Apply the deciding test of the table below.
4. **Argue against yourself.** For each kept finding, write the strongest case for
   the opposite verdict. If that case wins, drop the finding or flip it. A candidate
   that fails the test of one principle and passes the test of another is filed
   under the other.
5. **Select.** At most two examples and two counter-examples per principle: the ones
   that teach the most. A principle, or one side of it (examples, counter-examples),
   with nothing that survives steps 3 and 4 gets "nothing convincing found", with
   what was searched and read.
6. **Check the citations.** Reopen each `file:line` you cite and confirm that line
   shows what you say. Fix or drop what does not.
7. **Report**, with the template of `references/exploration.md`.

### The test that decides

| | Counter-example only if | Easily mistaken for it |
|---|---|---|
| S | two actors can be named, and a change asked by one risks what the other relies on | a long file; code that "does several things" for the same people |
| O | the same discriminant is branched on in several places, and variants do get added | one branch in a factory or at the composition root; a closed set |
| L | a promise of the base type is broken by an implementation, and a caller relies on it | any `instanceof`; "is a" in plain language |
| I | callers use different subsets of one interface | a member nobody calls (dead code); a class with many methods |
| D | business policy names a technical detail in its source | any `new`; "not injected" (injection is a technique, DIP is the direction) |

Examples are judged with the same care: an interface with a single implementation and
no test double is the over-engineering guardrail, not an example of OCP or DIP.

### What a finding is

Every finding has these five parts. One missing: it is not reported.

| Part | Content |
|---|---|
| Location | one main `path:line`, relative to the project, opened and confirmed; supporting lines go in the "why" |
| Verdict | example or counter-example, of one principle |
| Why | the deciding test, applied to this code, in one or two sentences |
| Strongest counter-argument | the best case for the opposite verdict |
| Confidence | `high`: definition and relevant callers read, the counter-argument fails on what the code shows. `medium`: code read, but the verdict depends on something the code does not show (actors, future variants). `low`: the opposite reading is about as likely; keep it only if it teaches something, and say so |

### What the report is

- One section per principle, in the order S, O, L, I, D, each a few lines per finding.
- A small diagram of the learner's own code where a relation is easier seen than
  read (who calls what, which way a dependency points): at most six nodes.
- A closing "not verified" list: claims resting on search alone, areas not read,
  hypotheses about actors.
- One closing question that hands a borderline finding to the learner to judge.

Material that is not about one of the five principles (duplication, naming, style)
stays out of the report.

## Quick reference

| | Statement | Question to ask |
|---|---|---|
| S | A module answers to one actor | Which actor can ask me to change? |
| O | Open to extension, closed to modification | Can I add a case without touching existing code? |
| L | A subtype replaces its base type without breaking correctness | Does the subtype keep the parent's contract? |
| I | No caller depends on methods it does not call | Does the caller depend on methods it never calls? |
| D | Policy and detail both depend on abstractions owned by the policy | Does the business rule know the technology? |

## Common mistakes

| Mistake | Instead |
|---|---|
| Calling a search hit a violation | Read the code and apply the deciding test |
| SRP read as "does one thing" | Name the actors |
| DIP read as "uses dependency injection" | Check which way the source dependency points and who owns the abstraction |
| ISP judged on the implementer | List the callers and what each uses |
| Finding something for every principle | "Nothing convincing found" is a result |
| Presenting counter-examples as defects to fix | They are teaching material; whether to change the code depends on whether the change hurts today |
