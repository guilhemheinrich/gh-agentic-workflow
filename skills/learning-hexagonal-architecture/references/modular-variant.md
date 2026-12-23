# The modular variant — a hexagon per module

Load this file only when the modular option is on.

Nothing here comes from Cockburn's article. The modular monolith is a separate idea (one
deployable, several strongly bounded modules) that combines well with ports and adapters.
Teach it as a combination, and teach the plain pattern first (`theory.md`).

Diagram: `assets/03-modular-variant.svg`.

## The idea

A single hexagon around a large application protects it from technology, not from itself:
inside, everything can still call everything. The modular variant cuts the inside into
**modules** aligned on business capabilities (catalogue, loans, billing) and applies the
same inside/outside rule to each one. **For a module, the other modules are outside.**

## Four rules

1. **Public API.** Each module exposes one narrow entry point (a facade, a set of driving
   ports, published events). Everything else is private to the module.
2. **Cross-module dependencies go through the public API only.** Never a deep import into
   another module's internals, never its tables.
3. **In the full form, a module that needs another declares a driven port.** `loans` needs
   to know whether a book exists: it declares `ForCheckingBooks` in its own terms; an
   adapter implements it by calling the public API of `catalogue`. The other module is
   treated like any external system. Calling the other module's public API directly,
   without a port of one's own, still respects the module boundary (rules 1, 2 and 4); it
   is the modular monolith without the hexagon on that edge.
4. **The module graph is acyclic and intended.** Who may depend on whom is a decision, and
   ideally a checked one (lint rule, build boundaries, architecture test).

```ts
// modules/catalogue/index.ts — the only file other modules may import
export interface CatalogueApi { bookExists(bookId: string): Promise<boolean>; }

// modules/loans/core/ports.ts — the loans module's own need, in its own words
export interface ForCheckingBooks { exists(bookId: string): Promise<boolean>; }

// modules/loans/adapters/catalogue-books.ts — the adapter between two modules
import type { CatalogueApi } from "@app/catalogue";               // the entry file, nothing deeper
import type { ForCheckingBooks } from "../core/ports";            // the adapter depends on the port
export class CatalogueBooks implements ForCheckingBooks {
  constructor(private readonly catalogue: CatalogueApi) {}
  exists(bookId: string) { return this.catalogue.bookExists(bookId); }
}
```

Counter-example of the same need:

```ts
// modules/loans/core/borrow-book.ts
import { BookEntity } from "@app/catalogue/infrastructure/book.entity"; // deep import
const book = await bookRepo.findOne(…);                                    // other module's table
```

## Data

Each module owns its data. Another module reads it through the public API, or through
events it subscribes to, not through a join on the other module's tables and not through a
shared ORM entity. A shared database server is fine; shared tables are the leak.

## Synchronous call or event

- Call the public API when the caller needs the answer to continue.
- Publish an event when the producer should not know its consumers. An event contract is
  part of the public API: it carries the module's vocabulary, not its entities.

## Shared code

A small shared kernel (ids, money, result types) is normal. Warning sign: a `shared` or
`common` folder that holds business rules, or that every module imports for a different
reason. It is a module nobody named.

## Trade-offs to state

- An adapter between two modules of one process is indirection. With two modules and one
  team, a direct call to the other module's public API (without a local port) is a
  defensible simplification. A deep import is not. When classifying real code: port plus
  public API is an example of both ideas; a direct public-API call respects the module
  boundary and is never a counter-example *of it* (whether the calling core can be tested
  without the other module is the plain pattern's question, judged separately); a deep
  import or a shared table is the counter-example.
- The boundaries cost discipline for as long as the code lives. They pay off when modules
  change at different rates, belong to different people, or may be extracted one day.

## Misreadings

| Misreading | Why it fails |
|---|---|
| Modules cut by technical layer (`controllers/`, `services/`, `repositories/`) | Those are layers. A business change still touches all of them. |
| A barrel file that re-exports everything | A public API that hides nothing. |
| Two modules that import each other | One module with two folders. |
| Shared ORM entities across modules | The schema becomes the real, undeclared public API. |
| One hexagon per module for a module that is pure CRUD | Same cost-without-benefit as in the plain pattern. |
