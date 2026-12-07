---
name: clip
description: >-
  Pin a reference (a link with a title) or a note (a sentence) to the italic
  closing summary of the current session, until the user clears it. Clips are
  stored in session metadata, so they survive compaction and can be listed and
  cleared one by one, by kind, or all at once. `/agent-sessions:clip help` lists the
  subcommands.
tags:
  - claude
  - hooks
---

# `/agent-sessions:clip` — Pin something to the session summary

Goal: what the user clips shows up in the closing summary of every following
reply, until they clear it. Everything else in the summary (the sentences, the
links the agent picks on its own) stays on-the-fly and is not touched here.

Input: `$ARGUMENTS`.

## Find the CLI

The conversation-focus prompt hook quotes the exact command line in this turn's
context, session id included: a line starting `/agent-sessions:clip command: run its
subcommands with python3 "…/clip.py" --harness claude-code --session <id>`.
Use that line as `<CLI>` below. If it is absent, the hook or session metadata is
disabled: tell the user clips cannot be stored in this session, and stop.

## Parse the arguments

Read the first word of `$ARGUMENTS`:

| First word | Action |
|---|---|
| empty, `help` | `<CLI> help`, then relay the text in the user's language |
| `list` | `<CLI> list`, then show ids, kinds and content |
| `clear` | `<CLI> clear <id>` or `refs` / `notes` / `all` (second word); with no second word, ask which |
| `ref` | rest = `<url> [title]`: a reference |
| `note` | rest = the text: a note |
| starts with `http://`, `https://` or `file://` | a reference: first word = URL, the rest = the title |
| anything else | a note: the whole input is the text |

`ref` and `note` exist so that a text starting with `list` or `help` can still
be clipped: `/agent-sessions:clip note list the open risks first`.

## Reference: the title decides the heading

- A title given by the user is used verbatim.
- **No title: guess one** from what the conversation says about the link: the
  ticket id and short name for a Linear issue (`TT-1234 · webhook 202`), the
  PR number for a pull request, the file's role for a roadmap or a graph. Keep
  it short (2-6 words). Never invent a URL, and never guess a title you cannot
  ground in the conversation or in the URL itself: fall back to the host and
  last path segment.
- Run `<CLI> add-ref <url> --title "<title>"`. A URL clipped twice keeps its id
  and only changes title.

## Note: keep the user's meaning

Run `<CLI> add-note "<text>"` with the user's text, whitespace-collapsed, not
reworded. The summary hook rewords it to fit the sentences; the stored text
stays the user's.

## Confirm

Answer in one line in the user's language: what was pinned, with its id (e.g.
`Épinglé c3 : [TT-1234 · webhook 202](https://…)`). For `list`, show the clips
as a short list and say which are references and which are notes. The pinned
clips then appear in this reply's own summary.

## Examples

Made-up inputs, same rules:

| Input | Result |
|---|---|
| `/agent-sessions:clip https://linear.app/acme/issue/TT-1234 Ticket source` | ref c1, title `Ticket source` |
| `/agent-sessions:clip https://github.com/acme/api/pull/28` | ref c2, title guessed: `PR #28` |
| `/agent-sessions:clip décision : on garde l'API v2 jusqu'en janvier` | note c3, folded into the summary sentences |
| `/agent-sessions:clip note help me decide the retry policy` | note, not the help screen |
| `/agent-sessions:clip clear c2` | removes only the PR reference |
| `/agent-sessions:clip clear notes` | removes every note, keeps the references |
