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
you teach. The diagrams carry English labels: when the learner's language is not
English, give the meaning of the labels in one or two sentences under the diagram.

## Two modes

| The request | Mode |
|---|---|
| No path: "explain SOLID", "what is ISP", "DIP vs DI" | Teach |
| A project path, optionally one principle: `<path> [srp\|ocp\|lsp\|isp\|dip]` | Explore |
| Examples in "my code" asked for, with no path | Ask which path (the current workspace, if there is one), then Explore |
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
3. The example of `references/theory.md`, with its code, as it is given there.
4. The trap: what people get wrong about it.
5. The diagram: show the SVG where the harness can display a file; otherwise give the
   absolute path of the file inside this skill's directory.
6. The question to ask of one's own code.

Start a full tour with the overview diagram and end it with the guardrail
(over-engineering). After teaching, offer Explore mode on a project of theirs.

## Explore mode

**Read-only.** Nothing is written, moved or deleted in the explored project; no
build, test, install or formatter is run there. Git is used only to read (`log`,
`show`, `blame`, `diff`, `ls-files`), and `status` only as
`git -c core.fsmonitor=false --no-optional-locks status --short`, because a plain
`git status` may rewrite the index or wake a file-system monitor. In a git
repository, run that status before starting and again at the end.

### Steps

1. **Scope.** State it in the report.
   - A directory: list its source directories; leave out dependencies, build output,
     generated and vendored code, and fixtures. Tests are not explored for findings,
     but they are read as evidence (what a contract promises, which test doubles
     exist).
   - A single file: that file is the subject. Its project (the nearest enclosing
     repository or package root) is read as far as the deciding tests need: callers,
     implementations, other branch sites. Findings are located in the file. With no
     enclosing root, the file's directory is the base for paths, and what cannot be
     checked beyond it goes to "not verified".
   - A large project or a monorepo: pick the part that holds the core logic. A claim
     that reaches outside it ("no caller", "one implementation", "no test double") is
     either checked across the whole repository or listed under "not verified".
   - One principle named: search, judge and report that principle only.
2. **Candidates.** For each principle in scope, search for the signals of
   `references/exploration.md`. A search hit is a candidate, nothing more.
3. **Read, then judge.** Open the file of every candidate you intend to keep, and
   what the deciding test needs: the contract and its implementations for LSP, the
   callers for ISP, what adding a variant would touch for OCP, the imports for DIP.
   Apply the deciding test of the table below.
4. **Argue against yourself.** For each kept finding, write the strongest case for
   the opposite verdict. If that case wins, drop the finding or flip it. A candidate
   that fails the test of one principle and passes the test of another principle in
   scope is filed under the other.
5. **Select.** At most two examples, two counter-examples and one guardrail finding
   per principle: the ones that teach the most. A principle, or one side of it (examples, counter-examples),
   with nothing that survives steps 3 and 4 gets "nothing convincing found", with
   what was searched and read.
6. **Check the citations.** Reopen each `file:line` you cite and confirm that line
   shows what you say. Fix or drop what does not.
7. **Report**, with the template of `references/exploration.md`.

### The test that decides

The test is the definition of the principle, applied to the code. Surface patterns
(repetition, an `instanceof`, a long file) point at candidates and may strengthen a
verdict; they never decide.

| | Counter-example when | Example when | Easily mistaken for a counter-example |
|---|---|---|---|
| S | two actors can be named, and the module holds code that each of them would ask to change | concerns owned by different actors sit in different modules (a dependency between the two is fine) | a long file; code that "does several things" for the same people |
| O | adding a variant that has occurred, or is concretely expected, means editing this unit instead of adding code beside it | adding a variant is new code plus its registration; the consuming unit stays untouched | a branch that only selects or wires, in a factory or at the composition root; a branch over a closed set |
| L | an implementation breaks a promise of the contract it stands for (state the promise) | at least two implementations (a test double counts) keep the contract's promises, and callers use them through the contract | any `instanceof`; "is a" in plain language |
| I | a caller is made to depend on a declared contract wider than what it calls | each caller's declared dependency holds what it calls and little else | a class with many methods; an undeclared, duck-typed parameter |
| D | a policy module names a technical detail in its source, or imports its abstraction from a technical module | the policy depends only on an abstraction that neither names nor lives with a technical detail; the detail conforms to it | any `new`; "not injected" (injection is a technique, DIP is the direction) |

"Policy" is the rule or algorithm the code exists for: a business rule, or the core
algorithm of a tool. Details per principle, and what strengthens or weakens each
verdict: `references/exploration.md`.

### What a finding is

Every finding has these five parts. One missing: it is not reported.

| Part | Content |
|---|---|
| Location | one main `path:line`, relative to the project, opened and confirmed; supporting lines go in the "why" |
| Verdict | example or counter-example of one principle (or "guardrail", see `references/exploration.md`) |
| Why | the deciding test, applied to this code, in one or two sentences |
| Strongest counter-argument | the best case for the opposite verdict |
| Confidence | `high`: the code read settles the deciding test, and the counter-argument fails on what the code shows. `medium`: the code is read, and the verdict holds under one hypothesis the code cannot show (who the actors are, whether a variant will come); the "why" states that hypothesis |

Confidence says how settled the verdict is, not how much it matters: say in the
"why" or the counter-argument when a settled counter-example costs nothing today.
A candidate whose opposite reading is about as likely, or whose test cannot be
applied (an untyped dictionary passed around declares nothing), is not a finding. It
may become the closing question.

### What the report is

- One section per principle in scope, in the order S, O, L, I, D, a few lines per
  finding.
- A small diagram of the learner's own code where a relation is easier seen than
  read (who calls what, which way a dependency points): at most six nodes.
- A closing "not verified" list: claims resting on search alone, areas not read,
  hypotheses about actors.
- When an undecided candidate or a `medium` finding exists: one closing question that
  hands it to the learner to judge. Otherwise no question.

Material that is not about one of the five principles (duplication, naming, style)
stays out of the report.

## Quick reference

| | Statement | Question to ask |
|---|---|---|
| S | A module answers to one actor | Which actor can ask me to change? |
| O | Open to extension, closed to modification | Can I add a case without touching existing code? |
| L | A subtype replaces its base type without breaking correctness | Does the subtype keep the parent's contract? |
| I | No caller depends on methods it does not call | Does the caller depend on methods it never calls? |
| D | Policy and detail both depend on abstractions; abstractions do not depend on details | Does the business rule know the technology? |

## Common mistakes

| Mistake | Instead |
|---|---|
| Calling a search hit a violation | Read the code and apply the deciding test |
| SRP read as "does one thing" | Name the actors |
| DIP read as "uses dependency injection" | Check which way the source dependency points |
| ISP judged on the implementer | List the callers and what each is made to depend on |
| Finding something for every principle | "Nothing convincing found" is a result |
| Presenting counter-examples as defects to fix | They are teaching material; whether to change the code depends on whether the change hurts today |
