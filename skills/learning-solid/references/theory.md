# SOLID: theory

SOLID is five object-oriented design principles compiled by Robert C. Martin around
2000 from earlier work (Meyer 1988, Liskov 1987); the acronym comes from Michael
Feathers. The goal is code that is **easy to change without breaking**. They are
heuristics, not laws: apply one when the pain of change shows up, not in advance
everywhere. Examples are in TypeScript; the ideas hold for modules and functions in
any language.

Overview diagram: `../assets/overview.svg`.

## Shared vocabulary

| Term | Meaning |
|---|---|
| Module | A cohesive unit of code: class, file, package. |
| Actor | A group of people who ask for a change (accounting for a tax rule, the product team for a page layout). |
| Responsibility | A *reason to change*, tied to one actor. |
| Abstraction | An interface or contract that hides the implementation. |
| Polymorphism | One call (`m.pay()`) runs different code depending on the real type. |
| Coupling | How much one module depends on another. |
| Cohesion | How much the elements of a module serve one purpose. Aim: high cohesion, low coupling. |
| Contract | What a type promises: signatures, preconditions, postconditions, invariants. |
| Invariant | A property that always holds for an object (`balance >= 0`). |
| Syntactic subtype | A type assignable to the base type: it compiles. |
| Behavioural subtype | A subtype that also keeps the parent's contract: what LSP requires. |
| High-level module | Policy: a business rule (`PlaceOrder`), or the core algorithm of a tool. |
| Low-level module | Technical detail that the policy directs (database, HTTP, e-mail). |
| Port | An interface defined by the high-level module to state what it needs. |

## S: Single Responsibility

**A module should have one reason to change: it answers to one actor.**

```ts
// Before: two actors, accounting (tax rule) and product team (PDF layout)
class Invoice { total() { /* tax rule */ } toPdf() { /* layout */ } }

// After: one responsibility each
class Invoice { total() { /* tax rule */ } }
class InvoicePdfRenderer { render(i: Invoice) { /* layout */ } }
```

- The unit of measure is the actor, not the number of things the code does. A class
  with ten methods that all change for the same people has one responsibility.
- Trap: "does one thing" is a rule for functions. SRP is about who asks for changes.
- Question: which actor can ask me to change? Symptom: one file edited by different
  teams, for unrelated reasons.

Diagram: `../assets/srp.svg`.

## O: Open/Closed

**Open to extension, closed to modification.** Meyer (1988) meant implementation
inheritance; Martin (1996) meant polymorphism behind a stable interface, which is the
usual reading today.

```ts
// Before: every new payment kind edits this function
function checkout(kind: "card" | "paypal", amount: number) {
  if (kind === "card") { /* … */ } else if (kind === "paypal") { /* … */ }
}

// After: add a class; `checkout` never changes
interface PaymentMethod { pay(amount: number): void }
class Card implements PaymentMethod { pay(a: number) {} }
class PayPal implements PaymentMethod { pay(a: number) {} }
const checkout = (m: PaymentMethod, a: number) => m.pay(a);
```

- The `card`/`paypal` choice does not disappear. It moves, once, to the composition
  root or a factory. One branch in that place is the design working, not a violation.
- Trap: closure is never total. Close the module against the variations that have
  actually happened, not against every imaginable one.
- Question: can I add a case without touching existing code? Symptom: an `if`/`switch`
  cascade on a type, especially the same one repeated in several places.

Diagram: `../assets/ocp.svg`.

## L: Liskov Substitution

**Any subtype must be able to replace its base type without altering correctness:
it must be a behavioural subtype.** In contract terms: preconditions not
strengthened, postconditions not weakened, invariants preserved, parameters
contravariant, return types covariant, no exception outside those the base contract
allows (a subtype of an allowed exception is fine), and the history constraint (a
subtype may not allow state changes the base type forbids).

```ts
class Rectangle {
  constructor(protected w: number, protected h: number) {}
  setW(w: number) { this.w = w }
  setH(h: number) { this.h = h }
  area() { return this.w * this.h }
}
class Square extends Rectangle {
  constructor(side: number) { super(side, side) }
  setW(w: number) { this.w = w; this.h = w } // weakens setW's postcondition
  setH(h: number) { this.w = h; this.h = h }
}
function stretch(r: Rectangle) { r.setW(5); r.setH(4); return r.area() }
// expects 20; a Square gives 16
```

- `Square` is a syntactic subtype but not a behavioural one. Immutable shapes would be
  substitutable: mutation is what creates the problem.
- Trap: "is a" in everyday language does not mean substitutable.
- Question: does the subtype keep the parent's contract? Symptom: a subclass that
  throws `NotImplemented`, an `instanceof` in the caller.

Diagram: `../assets/lsp.svg`.

## I: Interface Segregation

**No client should depend on methods it does not call.** The client is the calling
code. Origin (Xerox): every client was recompiled and redeployed when a method it
never used changed.

```ts
// Before: fat interface. ReportService only prints, yet depends on scan() and fax()
interface Machine { print(doc: string): void; scan(): string; fax(doc: string): void }
class ReportService {
  constructor(private machine: Machine) {}
  publish(r: string) { this.machine.print(r) }
}

// After: one small interface per client need
interface Printer { print(doc: string): void }
interface Scanner { scan(): string }
interface Fax { fax(doc: string): void }
class ReportService {
  constructor(private printer: Printer) {}
  publish(r: string) { this.printer.print(r) }
}
class BasicPrinter implements Printer { print(doc: string) {} }
class OfficeMachine implements Printer, Scanner, Fax { /* all three */ }
```

- Trap: split by who calls, not by what the implementation contains. The client is the
  code that calls the interface, not the class that implements it. List each caller
  and what it really uses, then write one interface per need.
- A `throw new Error("unsupported")` in an implementer is an LSP matter, not the
  definition of ISP (it often hints at a fat interface, though).
- Do not over-fragment: one interface per method for a single caller is noise.
- Question: does the calling code depend on methods it never calls? Symptom: a client
  retested or redeployed for a method it does not use.

Diagram: `../assets/isp.svg`.

## D: Dependency Inversion

1. **High-level modules do not depend on low-level modules; both depend on
   abstractions.**
2. **Abstractions do not depend on details; details depend on abstractions.**

The port belongs to the high-level module, which defines it from its own need; the
low-level module implements it.

```ts
// Before: the business rule depends on MySQL
class PlaceOrder { private db = new MySqlClient(); }

// After: port owned by the domain; infrastructure depends on the domain
interface OrderRepository { save(o: Order): Promise<void> }
class PlaceOrder {
  constructor(private repo: OrderRepository) {}
  execute(o: Order) { return this.repo.save(o) }
}
class MySqlOrderRepository implements OrderRepository { async save(o: Order) { /* SQL */ } }
```

Three notions that are often confused:

| Notion | What it is |
|---|---|
| DIP | A principle: the direction of dependencies in the source code. |
| Dependency injection | A technique: the implementation is supplied from outside. It serves DIP without guaranteeing it, and is one form of IoC. |
| Inversion of control | A wider notion: a decision your code used to make (when to run, which dependency to build) is made from outside. A framework calling your code is the best-known form. |

Injecting a concrete `MySqlClient` through the constructor is dependency injection
with no inversion: the business rule still names the technology.

- Question: does the business rule know the technology? Symptom: `new` of an
  infrastructure class inside business code.

Diagram: `../assets/dip.svg`.

## Reading them together

| Principle | Question to ask | Symptom of a violation |
|---|---|---|
| SRP | Which actor can ask me to change? | One file edited by different teams |
| OCP | Can I add a case without touching existing code? | `if`/`switch` cascade on a type |
| LSP | Does the subtype keep the parent's contract? | `instanceof`, "not supported" exceptions |
| ISP | Does the calling code depend on methods it never calls? | A client retested for a method it does not use |
| DIP | Does the business rule know the technology? | `new` of an infrastructure class in business code |

**Guardrail.** Applied mechanically, the principles produce over-engineering: an
interface for a single implementation, an abstraction with no variation. Create the
abstraction when a second variation appears or when the tests require it. A port in
front of a technical detail, like `OrderRepository`, earns its place with a single
adapter as soon as the business rule has to be tested without the database.
