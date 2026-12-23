# Hexagonal architecture — theory

Source of truth: Alistair Cockburn, "Hexagonal architecture" (technical report, 2005), also
named **Ports and Adapters**. Each claim below is tagged:

- **[source]** — stated in Cockburn's article.
- **[convention]** — widely practised and compatible with the pattern, but added later by
  others. Teach it as a convention, never as "what hexagonal architecture requires".

Teach in this order. One idea, then its example, then the next idea.

## 1. The problem and the intent

**[source]** Business logic leaks into the user interface and into database code. Logic in
the UI cannot be reached by an automated test, a batch script or another program without
going through the screen. Logic tied to the database cannot run, or be tested, without that
database.

**[source]** Intent: let an application be driven equally by users, programs, automated
tests or batch scripts, and be developed and tested in isolation from its eventual run-time
devices and databases. In one line: the application must work without a UI and without a
database.

The test that follows from the intent, and the one to keep in mind for everything else:
**can the same business behaviour run with every technology around it replaced?**

## 2. Inside, outside, ports, adapters

Diagram: `assets/01-ports-and-adapters.svg`.

- **[source] Inside / outside.** There is "the application" (inside) and everything it talks
  to (outside). This is the only asymmetry that matters. The article says nothing about how
  the inside is organised.
- **[source] Port.** A boundary where the application holds one *purposeful conversation*
  with the outside. It takes the form of an API written in the application's own terms.
  "Notify the borrower" is a port. "Send an SMTP message" is not, unless mail transport is
  the application's own business: it names a technology the application only happens to use.
- **[source] Adapter.** Code that converts between a port and one concrete technology.
  There are typically several adapters for one port: a REST adapter, a CLI adapter and a
  test harness can all drive the same port; a SQL adapter and an in-memory one can both
  serve the same port.
- **[source] The hexagon.** Six means nothing. The shape only leaves room to draw several
  ports around the application, instead of the top-and-bottom of a layered drawing.

## 3. Driving and driven

- **[source] Primary (driving)** actors *drive* the application: a user through a GUI, an
  HTTP client, a scheduler, a test. **Secondary (driven)** actors *are driven by* it: a
  database, a mail service, another system. Primary on the left of the drawing, secondary
  on the right, by habit only.
- **[source]** This left/right split is a consequence of the pattern, not its point. The
  point stays inside versus outside.
- **[convention] Naming.** Cockburn later promoted naming ports by purpose,
  `ForBorrowingBooks`, `ForStoringLoans`. Any naming that states the conversation and not
  the technology does the job.

**[convention]** The two sides are usually built differently, and this is where learners
get lost:

| | Driving side | Driven side |
|---|---|---|
| Who calls whom | adapter calls the application | application calls the adapter |
| The port is | an API the application **offers** | an interface the application **requires** |
| Who implements the port | the application | the adapter |
| Typical adapters | HTTP controller, CLI, queue consumer, test | SQL repository, HTTP client, mailer, in-memory fake |

## 4. Dependency direction

Diagram: `assets/02-dependency-direction.svg`.

At run time control goes left to right: adapter → application → adapter. In the source code
every dependency points **inward**: both kinds of adapter depend on the application's
ports, and the application depends on no adapter. (The article states the goal and names
the mechanism below; the "arrows point inward" phrasing is **[convention]**.)

In TypeScript the dependency is not always a visible `import`: a class with the right
methods satisfies a port structurally, and the composition root is where the compiler
checks it. What must hold is the negative half: nothing inside names an adapter.

On the driving side this is free: the caller naturally depends on what it calls. On the
driven side the call goes outward, so the dependency has to be turned around: the
application declares the interface it needs (the port), the adapter implements it, and
something outside hands the adapter in. **[source]** The article names this Dependency
Inversion and Dependency Injection, wired by hand or by a framework.

**[convention] Composition root.** The one place that knows every concrete class and wires
adapters to the application (`main`, a DI module). It lives outside the application.

## 5. One example, end to end (TypeScript)

```ts
// ── inside ────────────────────────────────────────────────────────────────
// Driven ports: what the application requires, in its own words.
export interface ForStoringLoans {
  activeLoansOf(memberId: string): Promise<Loan[]>;
  save(loan: Loan): Promise<void>;
}
export interface ForNotifyingMembers {
  loanConfirmed(memberId: string, dueOn: Date): Promise<void>;
}

// Driving port: what the application offers.
export interface ForBorrowingBooks {
  borrow(memberId: string, bookId: string, today: Date): Promise<Loan>;
}

export class BorrowBook implements ForBorrowingBooks {
  constructor(
    private readonly loans: ForStoringLoans,
    private readonly notifier: ForNotifyingMembers,
  ) {}

  async borrow(memberId: string, bookId: string, today: Date): Promise<Loan> {
    const active = await this.loans.activeLoansOf(memberId);
    if (active.length >= 3) throw new LoanLimitReached(memberId); // the business rule
    const loan = Loan.start(memberId, bookId, today);              // due date computed inside
    await this.loans.save(loan);
    await this.notifier.loanConfirmed(memberId, loan.dueOn);
    return loan;
  }
}

// ── outside: driven adapter ───────────────────────────────────────────────
import type { Pool } from "pg";
export class PostgresLoans implements ForStoringLoans {
  constructor(private readonly pool: Pool) {}
  async activeLoansOf(memberId: string) {
    const { rows } = await this.pool.query(
      "select * from loans where member_id = $1 and returned_on is null", [memberId]);
    return rows.map(toLoan); // translation only, no rule
  }
  async save(loan: Loan) { await this.pool.query("insert into loans …", [/* … */]); }
}

// ── outside: driving adapter ──────────────────────────────────────────────
export function loanRoutes(app: Express, borrowing: ForBorrowingBooks) {
  app.post("/loans", async (req, res) => {
    try {
      const loan = await borrowing.borrow(req.body.memberId, req.body.bookId, new Date());
      res.status(201).json({ dueOn: loan.dueOn });
    } catch (e) {
      if (e instanceof LoanLimitReached) return res.status(409).json({ error: "limit" });
      throw e;
    }
  });
}

// ── outside: composition root ─────────────────────────────────────────────
const borrowing = new BorrowBook(new PostgresLoans(pool), new SmtpNotifier(smtp));
loanRoutes(app, borrowing);
```

What to point at:

- `BorrowBook` imports neither `express` nor `pg`. Delete both adapters and it still compiles.
- The three-loans rule exists once, inside. The controller maps an outcome to a status code;
  it does not decide anything.
- `today` is passed in. The clock is an outside device too.

**The demonstration is a second adapter on each side.** **[source]** The article shows it
with a test harness driving the application and an in-memory mock serving it. The same
here: the behaviour driven by a test and served by memory.

```ts
class InMemoryLoans implements ForStoringLoans {
  constructor(readonly all: Loan[] = []) {}
  async activeLoansOf(memberId: string) {            // same contract as the SQL adapter
    return this.all.filter(l => l.memberId === memberId && !l.returnedOn);
  }
  async save(loan: Loan) { this.all.push(loan); }
}
class RecordingNotifier implements ForNotifyingMembers {
  readonly confirmed: string[] = [];
  async loanConfirmed(memberId: string) { this.confirmed.push(memberId); }
}

test("a loan is stored and confirmed; a fourth one is refused", async () => {
  const loans = new InMemoryLoans();
  const notifier = new RecordingNotifier();
  const borrowing = new BorrowBook(loans, notifier);   // the test is the driving adapter
  const today = new Date();

  for (const book of ["b1", "b2", "b3"]) await borrowing.borrow("m1", book, today);
  expect(loans.all).toHaveLength(3);
  expect(notifier.confirmed).toEqual(["m1", "m1", "m1"]);

  await expect(borrowing.borrow("m1", "b4", today)).rejects.toThrow(LoanLimitReached);
});
```

No HTTP server, no database, no module patching: the doubles are handed in (here through
the constructor; any injection will do). A project where no test of this kind can be
written does not have the architecture, whatever its folders are called.

The same code broken, for contrast:

```ts
// inside/borrow-book.ts
import { Pool } from "pg";                       // the inside imports a driver
export class BorrowBook {
  private pool = new Pool();                     // and picks its own adapter
  async borrow(req: express.Request) {           // and speaks HTTP
    const { rows } = await this.pool.query("select count(*) …");
    …
  }
}
```

## 6. What the pattern does not say

The first three items are **[convention]**: usually sound, not the definition. The last
one is a misreading the article itself addresses.

- **Layers named domain / application / infrastructure.** The article criticises stacked
  layer drawings and does not prescribe any internal structure. These names come from
  Domain-Driven Design, Onion Architecture (Palermo, 2008) and Clean Architecture
  (Martin, 2012), which share the inward dependency rule and add rules about the inside.
- **Entities, aggregates, value objects, use-case classes, repositories as a layer.** DDD.
  A hexagon may contain a rich domain model or forty lines of functions.
- **Folders.** A `ports/` folder is a filing choice. A project can follow the pattern with
  no such folder and violate it with one.
- **One port per use case, or an interface in front of every class.** **[source]** How many
  ports is "a matter of taste"; the article finds two to four typical and considers both
  extremes (one per use case, only two in total) poor.

## 7. Misreadings to recognise

| Misreading | Why it fails the intent |
|---|---|
| Port shaped like its technology (`query(sql)`, `get(url)`, returns ORM rows or HTTP responses) | The technology cannot be replaced without rewriting the inside. The port leaks. |
| Business rule in a driving adapter (a controller that checks the loan limit) | A second driving adapter (batch, test) would skip the rule. |
| Business rule in a driven adapter (a SQL `WHERE` that decides who is eligible, beyond the question the port asks) | Replacing that adapter, by another store or a test double, loses the rule. |
| Inside builds its adapter (`new PostgresLoans()` in a use case) | The dependency points outward again; no test can swap it. |
| A driving adapter calls a driven adapter directly (a controller that queries the database) | The conversation bypasses the application. Adapters composed behind one port (a retry or cache wrapper around a SQL adapter) are fine. |
| Interface declared next to its only implementation, mirroring its methods | A header file, not a port: nothing was expressed in the application's terms. |
| Classes that carry the ORM's decorators or base class, used as the model inside | The storage schema now drives the business code. (A plain class mapped from outside is fine.) |
| Ports and layers everywhere in a CRUD pass-through | Nothing to isolate. Cost without benefit. |

## 8. When it is worth it

**[convention]** A judgment, not a rule of the pattern. Worth it when there is real
business behaviour to protect, more than one way in (API plus
jobs plus tests) or a technology likely to change or painful in tests. Not worth it for a
thin CRUD service, a script, or a prototype whose rules are not known yet. Saying so is part
of teaching the pattern honestly.

## Quick check questions

Use one or two, in the learner's language, after the theory:

1. A controller validates that the member has fewer than three loans before calling the use
   case. What breaks when a nightly batch also creates loans?
2. `interface UserRepository { findByEmailSql(query: string): Promise<Row[]> }`. Port or
   not? Why?
3. What does the test above replace in the composition root, on each side?
