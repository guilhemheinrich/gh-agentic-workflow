---
name: project-philosophy
description: >-
  Generator of project philosophies: create or amend the PHILOSOPHY.md file at
  the root of a repository and make sure it is referenced from CLAUDE.md and/or
  AGENTS.md so every agent loads it. Use when a project adopts, refines or
  replaces a guiding paradigm, when a philosophy-* skill (data-first, external
  APIs) must be written to the repo, when recording an implementation decision
  a philosophy requires, when PHILOSOPHY.md exists but agents ignore it, or
  when writing a new philosophy-* skill.
---

# Project Philosophy

## Purpose

`PHILOSOPHY.md` is the single file, at the repository root, that states **why**
the project is built the way it is: the paradigms humans and AI agents must
respect before any feature, spec or prompt. Rules and skills say *how*; the
philosophy says *what we refuse to compromise on*.

This skill is the **generator**: it defines what a philosophy is and how to
write, amend and reference it. Each `philosophy-*` skill is one **instance**
that brings the content, for example `philosophy-data-first` and
`philosophy-external-apis`. Use both together.

## Workflow

1. **Inspect** the repo: read `PHILOSOPHY.md` entirely if it exists, look at
   `CLAUDE.md` / `AGENTS.md`, identify the stack (philosophies often require
   decisions that depend on it).
2. **Write or amend** `PHILOSOPHY.md`.
   - New file: start from
     [templates/PHILOSOPHY.skeleton.md](templates/PHILOSOPHY.skeleton.md) and
     insert the content of the `philosophy-*` skill.
   - Existing file: amend, never rewrite blindly. Keep the skeleton's section
     order and add a new philosophy as a new entry. If two philosophies
     conflict, stop and ask which prevails, and record the arbitration.
   - Weakening or removing a principle needs an explicit human decision and a
     row in the *Amendment log* (date, change, reason).
   - Every **required** decision must appear in *Implementation decisions*,
     filled in or `to be decided`; never silently absent.
3. **Reference** it: insert
   [templates/agent-entry-block.md](templates/agent-entry-block.md) near the
   top of the entry files, replacing the block between the
   `philosophy:start/end` markers if present.

   | Situation | Where to insert |
   |---|---|
   | `AGENTS.md` and `CLAUDE.md` both have content | both |
   | `CLAUDE.md` only imports `@AGENTS.md` | `AGENTS.md` only |
   | Only one of them exists | that one |
   | Neither exists | `AGENTS.md` with the block, `CLAUDE.md` containing `@AGENTS.md` |

4. **Verify:** `grep -l "philosophy:start" AGENTS.md CLAUDE.md` and
   `grep -n "to be decided" PHILOSOPHY.md`; report what changed and every
   pending decision.

## Writing a new philosophy skill

A `philosophy-<name>` skill contains only what is specific to it:

- `references/<name>.md`: the block to insert, with the skeleton's sections
  (*Adopted philosophies*, *Principles*, *Mandatory formats*, *Implementation
  decisions*).
- `SKILL.md`: the core idea, the decisions to obtain from the human, how to
  check the code respects it, and a pointer to this skill for the procedure.

Principles are short and imperative, name the tool chosen or leave it
`to be decided`, and come with one concrete example.

## Anti-patterns

- Copying a philosophy into `AGENTS.md` instead of referencing it: copies drift.
- Restating this procedure inside a `philosophy-*` skill.
- Amending a principle to fit a violating feature without logging it.
