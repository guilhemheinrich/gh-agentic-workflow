---
name: learning-hexagonal-architecture
description: >-
  Use when a developer wants to learn, revise or be quizzed on hexagonal
  architecture (ports and adapters, driving and driven sides, dependency
  direction) or its modular-monolith variant (a hexagon per module, public APIs,
  cross-module dependencies), or asks to see examples and counter-examples of it
  in a real codebase given a project path. Triggers on "explain hexagonal
  architecture", "ports and adapters", "what is a port", "driving vs driven
  adapter", "modular monolith", "is this code hexagonal", "find hexagonal
  examples in <path>", "architecture hexagonale", "ports et adaptateurs",
  "monolithe modulaire". Not for adopting or recording a paradigm for a project
  (project-philosophy), nor for enforcing, auditing or refactoring an architecture.
---

# Learning hexagonal architecture

## Overview

A learning skill: it teaches one developer the ports-and-adapters pattern, with diagrams and
TypeScript examples, then shows it in code they know. It changes what the person
understands, never the project.

**Core principle:** judge everything against the pattern's intent — the same business
behaviour runs with the technology around it replaced — not against folder names.

## Arguments

`[project path] [modular]`

- No path and a question about the pattern → **teach**.
- A path → **explore** that project for examples and counter-examples.
- A request about code with no path ("is this code hexagonal?", "find examples in my
  project") → **explore** the current workspace, after saying which folder that is; if
  there is no workspace, ask for the path. Pasted code is judged in place, with the same
  finding fields.
- A path that does not exist, cannot be read or is a single file → say so and ask; never
  explore a different directory instead.
- `modular` (or the user mentions a modular monolith, modules, bounded contexts) → add the
  modular variant to whichever mode runs.

## Language

The files of this skill are in English. Teach and report **in the user's language**. Keep
the established terms (port, adapter, driving, driven) and give their translation once.

## Teach mode

1. Ask nothing up front unless the level is truly unclear; start from the problem the
   pattern solves.
2. Read `references/theory.md` and follow its order: one idea, its example, then the next.
   Keep its `[source]` / `[convention]` distinction when speaking: layers named
   domain / application / infrastructure are a later convention, not the pattern.
3. Show the diagrams at the step that needs them (see below).
4. With `modular`: read `references/modular-variant.md` after the plain pattern.
5. End with one or two check questions from the theory file, then offer to explore a
   project of theirs.

Adapt depth to the question. "What is a port?" gets sections 2–3 and one diagram, not the
whole course.

## Diagrams

Standalone SVGs in `assets/`, readable on light and dark backgrounds:

| File | Shows | Use at |
|---|---|---|
| `01-ports-and-adapters.svg` | the application, its ports, driving and driven adapters | theory §2–3 |
| `02-dependency-direction.svg` | control flow versus source-code dependencies | theory §4 |
| `03-modular-variant.svg` | a hexagon per module, public APIs, a cross-module port | modular variant |

Show a diagram by whatever the environment offers: send, open or embed the file, using its
absolute path resolved from this skill's directory. When nothing can display an image,
draw the same idea as a small text diagram; a bare path is not a diagram.
Never describe a diagram the user cannot see as if they could.

## Explore mode

Read `references/exploration.md` and follow it; it says which other reference files to
load. Its non-negotiable points:

- **Read-only** in the target project.
- **A search hit is only a candidate**: read the code before judging.
- Each finding: `file:line`, example or counter-example, what the code does, why, the
  strongest counter-argument, confidence.
- Re-open every cited location before reporting.
- "Nothing convincing found" is a valid result.
- Short report, with a small diagram of what was actually found when it helps.

If the user has not seen the theory, give the verdict first and explain each concept at the
finding that needs it; do not front-load the course.

## Boundaries

| Situation | Use |
|---|---|
| Understand the pattern, see it in real code | this skill |
| Adopt the pattern as a project paradigm, write it to `PHILOSOPHY.md` | `project-philosophy` |
| Enforce it (lint rules, architecture tests), audit or refactor a codebase | architecture rules, review or audit tooling — not this skill |

This skill writes no file in the explored project and prescribes no change. When a learner
asks "should we fix this?", answer the question, then point to the right tool.

## Common mistakes

| Mistake | Instead |
|---|---|
| Teaching domain / application / infrastructure layers as the definition | The definition is inside, outside, ports, adapters. Layers are a convention |
| Counting a `ports/` folder or an `interface` as an example | Read who owns it, whose words it uses, who implements it |
| Listing every violation found | Three examples, three counter-examples, each teaching a different idea |
| A counter-example with no counter-argument | State the best defence of the code; lower the confidence or drop the finding |
| Calling pass-through code without ports a violation | Decide after reading: when there is nothing to isolate, say so |
