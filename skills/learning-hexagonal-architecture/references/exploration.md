# Exploration mode — examples and counter-examples in a real project

Input: a project path, and optionally the modular option. Output: a short report in the
conversation.

Read `theory.md` first: it is the yardstick every finding is judged against. With the
modular option, read `modular-variant.md` too. Their teaching order does not apply here:
in a report, a concept is explained in one sentence at the first finding that needs it. The goal is to **teach with the learner's own code**, not to audit it: a few
well-chosen, verified findings beat a complete inventory.

## Rules

1. **Read-only.** In the target project, only read, list and search. Run nothing that
   belongs to the project or its toolchain: no install, build, test, linter, type-checker
   or script (they write caches and build files), and no git command that changes state.
   The report goes to the conversation, never to a file in the project.
2. **A search hit is a candidate, never a finding.** A folder called `ports/`, an
   `interface`, an import line: each one only tells where to read. Judge after reading.
3. **Every finding cites `file:line` that was opened in this session.** Before reporting,
   re-open each cited location and check the line still says what the finding claims.
   A finding that cannot be re-confirmed is dropped.
4. **"Nothing convincing found" is a valid result**, for examples, for counter-examples, or
   for both. Do not promote a weak candidate to fill a section.
5. **Judge against the intent, not against folder names or a preferred framework.** The
   intent: the same business behaviour can run with the technology around it replaced.
6. **The report explains; it does not prescribe.** A finding says what the code does and
   what that shows. If the learner then asks what a better version would look like,
   explain it in the conversation; changing the project is not this skill's job.
7. **Stay on the pattern.** Something else noticed on the way (a bug, a style issue, a
   tool that does not seem to run) gets one line under "Not covered" at most. Do not
   investigate it. A boundary rule the project wrote for itself (lint configuration,
   architecture test) is different: it states the project's own claim, so cite it as
   context for a finding, without checking whether the tool enforces it.

## Procedure

### 1. Map (a few minutes, no judging yet)

- Languages, entry points (`main`, server bootstrap, CLI, job runners), top-level layout.
- Does the project *claim* the pattern (README, architecture docs, folder names)? Note the
  claim; it is context, not evidence.
- Find where concrete classes get wired together (composition root, DI modules).
- Large project: pick one or two areas with real business behaviour and say which ones were
  chosen. Do not pretend to have covered the rest.

If, **after reading** the entry points and following at least one request from the outside
to the storage, the project turns out to have no behaviour of its own to isolate (a
pass-through, a script, a UI-only app), say so and stop. Decide this from the code, never
from routes or folder names: a CRUD-looking service driven by both HTTP and a batch, with
an in-memory store in its tests, is an example.

### 2. Collect candidates

Signals, to adapt to the language. Run them with the search tool at hand; exclude
dependencies, build output and generated code. Names are hints: the surest way to find
the inside is to follow the calls inward from the entry points and the composition root
found in step 1. In functional code a port is a function type and an adapter a factory
function or an object literal; "class" below stands for those too.

| Looking for | Signal |
|---|---|
| The inside | folders or packages named `domain`, `core`, `application`, `usecases`, `model`; classes named `*UseCase`, `*Service`, `*Handler` |
| Driven ports | interfaces / protocols / abstract classes declared in the inside; names like `*Repository`, `*Gateway`, `*Port`, `*Client`, `*Notifier`, `For*`; constructor parameters typed by an interface |
| Driven adapters | `implements <port>`; classes prefixed by a technology (`Postgres*`, `Http*`, `S3*`, `InMemory*`, `Fake*`) |
| Driving adapters | controllers, route handlers, CLI commands, queue or event consumers, scheduled jobs |
| Outward dependency (counter-example) | in the inside: imports of a web framework, ORM, database driver, HTTP client, cloud SDK; reads of environment variables, system clock, file system |
| Inside builds its adapter (counter-example) | `new <ConcreteAdapter>(` or a static/singleton accessor inside the inside |
| Leaky port (counter-example) | port signatures that mention SQL, query builders, ORM entities, HTTP requests/responses, status codes, vendor types |
| Rule in an adapter (counter-example) | conditionals on business values in controllers or handlers; SQL conditions that decide more than the port asks; calculations in serializers |
| Adapter bypass (counter-example) | a driving adapter importing a driven adapter or a database client directly |
| Proof of replaceability | in-memory or fake implementations of a port; tests that build a use case without a server or database, passing the doubles in through a port (a *use-case* test that has to patch a driver module with `jest.mock` or `vi.mock` suggests there was no port to pass them through: check; an adapter's own test mocking its driver says nothing) |

Modular option, in addition:

| Looking for | Signal |
|---|---|
| Module boundaries | folders named `modules`, `contexts`, `features`, or one package per business capability; workspace packages |
| Public API | one entry file per module (`index`, `api`, `public`, a facade); `exports` maps; visibility modifiers; boundary lint rules or architecture tests |
| Deep import (counter-example) | an import from another module whose path goes past that module's entry file |
| Shared data (counter-example) | one module's persistence code referencing another module's tables or ORM entities |
| Cycle (counter-example) | two modules importing each other, directly or through a third (a reported cycle cites every edge) |
| Cross-module port | an interface declared in the consuming module and implemented by an adapter that calls the other module's public API |
| Unnamed module | a `shared` / `common` folder holding business rules |

What counts as a module's public API depends on the stack. Use what the project declares:
an entry file, a package `exports` map, a visibility modifier, or the export list of a
dependency-injection module. Importing something the module does not declare public is the
breach; importing what it does declare is not, even when the import path is long.

### 3. Read before judging

For each candidate worth keeping, open the code. What to read depends on the claim:

- **A port**: its declaration, **where it is declared** (inside or next to the adapter),
  at least one implementation, at least one caller, and where the implementation is chosen.
  In structurally typed languages an adapter may satisfy a port without naming it: the
  wiring is the evidence.
- **An adapter**: the whole class or function. Does it translate and delegate, or decide?
- **An inside class**: all of it. Imports and constructor first, then the method bodies:
  environment, clock, file system, global `fetch` and singletons hide there.
- **A module boundary**: the entry file, and the imports of at least one consumer.

Questions that settle most cases:

1. Whose words does the port use: the application's, or the technology's?
2. Could a second adapter be written without touching the inside? Does one exist (often a
   test double)?
3. If the driving adapter were replaced by a test, would any business rule be lost?
4. Who picks the concrete class, and where?

### 4. Write each finding

Every finding has exactly these six fields:

| Field | Content |
|---|---|
| **Where** | `path/to/file.ext:line`, relative to the project root or to a common prefix stated once in the report; a second location when the finding is a relation between two places; for pasted code, the line within the snippet |
| **Kind** | `example` or `counter-example`, and of what (driven port, driving adapter, dependency direction, composition root, replaceability, module boundary, …) |
| **What the code does** | one or two sentences of fact, checkable by opening the file |
| **Why** | which part of the theory it illustrates or breaks, tied to the intent |
| **Strongest counter-argument** | the best case a competent author of this code would make against the verdict. Not a strawman. If it is convincing, change the verdict or drop the finding |
| **Confidence** | `high`, `medium` or `low`, with the reason: what was read, and what was not |

Calibrating confidence:

- **high** — declaration, implementation, caller and wiring all read; the counter-argument
  does not hold against the intent.
- **medium** — the pattern is clear in what was read, but something relevant was not read,
  or the counter-argument is a matter of legitimate taste.
- **low** — report only if it teaches something; say what would settle it.

Recurring judgment calls, with the counter-argument that deserves to be stated:

- *DI-framework decorators on an inside class.* Strictly an outward import. Counter-argument:
  it is metadata, the class still runs in a plain test with `new`. Usually `medium`, and a
  good discussion point, not a headline counter-example.
- *An interface with a single implementation.* Counter-argument for: the second
  implementation is the test double, or the boundary is the point. Counter-argument
  against: no test double exists and the interface mirrors the class. Read the tests.
- *ORM entity used inside* (a class carrying the ORM's decorators or base class; a plain
  class mapped from the adapter side is not one). Counter-argument: in a small service,
  mapping twice costs more than the coupling. A counter-example; not necessarily a mistake.
- *No ports at all in a pass-through area.* Not a counter-example. Nothing to isolate.
- *A condition in a query.* `WHERE returned_on IS NULL` behind `activeLoansOf` answers the
  question the port asks: translation. A threshold, a status rule or an eligibility test
  the port's contract does not state is a rule living in the adapter.
- *An adapter that calls another adapter.* Behind one port (retry, cache, fallback around
  a store): composition, fine. A driving adapter reaching a driven one without going
  through the application: bypass.
- *Folder names without the substance* (a `domain/` folder that imports the ORM). A strong
  counter-example precisely because of the claim.
- *A cross-module port placed in a shared folder*, implemented directly by the providing
  module. The consumer does depend on an abstraction, not on the other module: an example
  of the boundary. Counter-argument: the contract belongs to nobody, and the shared folder
  grows with every such need. Usually `medium`.

### 5. Select and report

Keep the findings that teach the most: at most **three examples and three
counter-examples**, strongest first, each one illustrating a *different* idea. Mention in
one line how many other candidates were opened, read and set aside.

With the modular option the budget is the same three and three, shared between the plain
pattern and module boundaries; the verdict gets one sentence on the modules.

Report shape, in the learner's language:

```
**Verdict** — two or three sentences: does this project follow the pattern, where, and how
far. Name the areas actually read.

**Examples**
1. <Kind> — `file:line`
   What the code does. Why it illustrates the pattern.
   Counter-argument: … Confidence: …

**Counter-examples**
1. …

**What was found** (diagram, only when it helps)

**Not covered** — areas not read, questions left open.
```

The six fields are a content requirement, not a form: where, kind, what and why read as
one or two sentences; the counter-argument and the confidence are labelled, as above.

Length: about 500 words, diagram and paths excluded. When every path shares a long prefix,
state it once ("paths are under `apps/backend/src/`") and cite the rest. Quote at most a
few lines of code per finding; the `file:line` is there to be opened.

### The diagram

Draw **what was actually found**, with the project's real names, not the textbook picture
(the SVGs in `assets/` belong to teach mode).
Include it when it shows something a sentence does not: an arrow pointing the wrong way, a
module cycle, a port with its two adapters. Skip it when the findings are unrelated points.

A text diagram renders everywhere:

```
                      ┌────────── inside ──────────┐
 OrdersController ──▶ │ PlaceOrder                 │
  (driving adapter)   │   ├─▶ OrderRepository      │◀─implements── SqlOrderRepository
                      │   │    (driven port)       │               (driven adapter)
                      │   └──────────────────────✗─┼──▶ stripe SDK
                      └────────────────────────────┘
 ✗ = the inside imports the vendor SDK directly, with no port
```

Use Mermaid instead when the conversation renders it. Mark every counter-example on the
diagram (`✗` and a short legend) so the picture and the findings say the same thing.

## Before sending

- [ ] Every `file:line` re-opened and confirmed.
- [ ] Every finding has its six fields, and its counter-argument is one a real author would make.
- [ ] No finding rests on a name, a folder or a search hit alone.
- [ ] Empty sections say "nothing convincing found" and why, in one line.
- [ ] Nothing was written, installed or run in the project.
