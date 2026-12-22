# External APIs — content to insert into PHILOSOPHY.md

> Insert this block into `PHILOSOPHY.md` following the `project-philosophy`
> skill.

## Adopted philosophies

- **Contract-bound external APIs** — an external API is consumed through its
  official package, or through a package generated from its contract; never
  through hand-written HTTP.

## 1. Principles

1. **The provider's contract is the source of truth.** Application code never
   restates routes, payloads or types of an external API.
2. **Official package first.** If the provider maintains one, the whole repo
   uses it, front-end and back-end.
3. **Otherwise, a generated package.** `packages/<api>-client/` is rebuilt from
   the OpenAPI contract by one committed task; its output is never edited.
4. **Regenerable, not generated once.** CI reruns the script and fails on any
   difference.
5. **No silent exception.** An operation the official package does not wrap goes
   through its public request method. No such method, no package and no
   contract, or an operation absent from the contract: a human decision,
   recorded below.

## 2. Mandatory formats

Every spec or issue that touches an external API states: **API**, **source**
(official package and version, or contract file), **operations used**, and the
**consumers** (back-end, front-end).

## 3. Implementation decisions

| External API | Source | Package imported by apps | Regeneration | Exceptions (date, reason, removal condition) |
|---|---|---|---|---|
| <name> | <official package \| contract> | <name> | <command, or "dependency update"> | none |
