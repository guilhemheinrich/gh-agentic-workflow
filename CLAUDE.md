@AGENTS.md

## Delivery routine: merge into main and push

By default, merge the change into `main` and push `main` directly: no pull request.
The git hooks run the checks (`.githooks/pre-push`, enabled by `npm install`, or
`git config core.hooksPath .githooks`).

- Exception: large work, meaning more than 10 files touched, goes through a branch and a
  pull request. Files changed by a purely mechanical operation (bulk rename,
  find-and-replace, regenerated output) do not count.
- Merge locally: a merge done on GitHub skips the hook.
- Never bypass a failing hook with `--no-verify`; fix the cause.
