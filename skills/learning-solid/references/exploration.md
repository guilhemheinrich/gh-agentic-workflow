# Exploration mode: signals, deciding tests, report

For each principle: where to look (signals), what to read before judging, the test
that decides, what makes the verdict stronger, and what looks like a finding but is
not. A signal produces **candidates**. Only reading the code produces a verdict.
Signals are described, not scripted: turn each into a search that fits the language
of the project.

Classes are not required. In code without them, read "module" as file or package,
"contract" as what a caller is entitled to expect from what it receives (a declared
interface, a protocol, a function type, documented behaviour), and "subtype" as any
implementation of that contract.

## S: Single Responsibility

| | |
|---|---|
| Signals | Large files; imports from unrelated areas in one module (persistence + rendering + pricing); names like `Manager`, `Utils`, `Helper`, `Service` with many public methods; history, when available: `git log --format=%s -- <file>` showing unrelated subjects. |
| Read | The public methods of the module, grouped by **who would ask for that group to change**. |
| Counter-example when | Two actors can be named, and the module holds code that each of them would ask to change. |
| Example when | Concerns owned by different actors sit in different modules. One may depend on the other: a renderer that reads the invoice it renders is still a separate responsibility. |
| Stronger when | A plausible change asked by one actor would touch code the other relies on; history shows unrelated reasons for the edits. |
| Not a finding | A long file serving one actor. "It does several things" with nobody different asking for them. |

An actor is a group of people with their own reasons to ask for a change: a team, a
business function, or a distinct group of users (the users of one language of a
multi-language tool). Actors are rarely visible in code: an SRP verdict is `medium`
at most, with the actors stated as its hypothesis, unless history, ownership files or
comments name them. With nothing pointing to two actors, there is no finding.

## O: Open/Closed

| | |
|---|---|
| Signals | `switch` or `if`/`else if` chains on a kind, type tag, extension or `instanceof`; on the positive side: registries, lookup tables, strategy lists, plugin interfaces. |
| Read | The unit that branches, and what adding one more variant would require editing. History helps: has a variant actually been added, and what did that commit touch? |
| Counter-example when | Adding a variant that has occurred, or is concretely expected, means editing this unit instead of adding code beside it. One branch site is enough. |
| Example when | Adding a variant is new code plus its registration, and the consuming unit stays untouched. |
| Stronger when | The same discriminant is tested in several places; a past commit that added a variant had to edit them. |
| Not a finding | A branch at the composition root or in a factory that only selects or wires: that is where the choice is meant to live (variant-specific logic placed there is judged like any other unit). A branch over a closed set that does not grow (a compiler-checked exhaustive union is a deliberate alternative: closed set of types, open set of operations). A branch whose default already handles new variants. |

## L: Liskov Substitution

| | |
|---|---|
| Signals | `extends`, `implements`, overrides, several implementations of one contract; implementations that throw "not implemented" / "unsupported", return early or do nothing; callers that test `instanceof`, a type name or a kind field on a value they received as the base type. |
| Read | The contract (signatures, documentation, tests), then each implementation you judge. What a caller assumes is a lead to check against the contract, not a promise in itself. |
| Counter-example when | An implementation breaks a promise of the contract. State the promise, and where it comes from. |
| Example when | At least two implementations (a subclass and its base, or two implementers; a test double counts) keep the promises of the contract, and callers use them through it. A null object qualifies only if doing nothing is within the contract. |
| Stronger when | A caller relies on the broken promise, or already works around it with a type check. |
| Not a finding | `instanceof` on error types or on a discriminated union. An abstract method that throws in the abstract base. A subtype that adds methods without breaking an invariant or the history constraint of its base (mutators added under a base whose contract promises immutability do break it; a read-only view promises nothing of the kind). An exception the contract allows in that situation, or a subtype of it. |

A caller that never asks which implementation it holds proves nothing by itself:
`stretch(r: Rectangle)` never asks either. No contract with at least one
implementation standing in for it: LSP is not applicable here. Say so; do not
stretch it.

## I: Interface Segregation

| | |
|---|---|
| Signals | Interfaces or abstract types with many members; parameters typed as a whole service, a whole config or a whole request when one field is used; test doubles that stub many members the test never exercises; implementers with empty or throwing methods (an LSP symptom that hints at a fat interface). |
| Read | For the candidate contract, a small matrix: each caller, the type it declares it needs, and the members it really uses. |
| Counter-example when | A caller is made to depend on a declared contract wider than what it calls: its parameter or field type (a type annotation counts, enforced or not), a required base class, a runtime type check, or a fixture it must build. |
| Example when | Each caller's declared dependency holds what it calls and little else. |
| Stronger when | Different callers use different parts of the same contract; the unused part changes for reasons that are not the caller's; its tests must stub members it never calls. |
| Not a finding | A member that no caller uses and no caller's declared dependency includes: that is dead code. A large contract whose callers all use most of it. A class with many methods (ISP is about what callers depend on, not about the implementer). A duck-typed parameter: a caller that only calls `print()` on whatever it receives depends on `print()` alone, whatever else the object can do. An untyped dictionary or bag declares nothing: the test cannot be applied, so it is a question for the learner, not a finding. |

"No caller" is a claim about the whole codebase: make it only after searching the
whole repository, and say so; otherwise it goes to "not verified".

## D: Dependency Inversion

First locate the two levels **in this codebase**. The policy is the rule or algorithm
the code exists for: a business rule in an application, the core algorithm in a tool
(a compiler's passes, a graph traversal). The details are what the policy directs:
database, HTTP, file system, framework, vendor SDK. Code that is only glue between
two details has no policy; then DIP has little to say, and that is the result.

| | |
|---|---|
| Signals | Imports of drivers, ORM, HTTP clients, file system or SDKs in policy modules; `new` of such classes there; on the positive side: an abstraction next to the policy, satisfied by a technical module, and wired in one place. |
| Read | The imports of the policy module, where the abstraction is declared, and whose vocabulary it speaks (the need of the policy, or the vendor's API). |
| Counter-example when | A policy module names a technical detail in its source: an import, a concrete type, a `new`. This holds when the concrete class arrives through the constructor (injected, not inverted), and when the policy imports its abstraction from a technical module or the abstraction mirrors a vendor API. |
| Example when | The policy depends only on an abstraction that neither names a technical detail nor lives in a technical module (it is declared on the policy side, or is a neutral contract such as one from the language's standard library), and the detail conforms to it: by an explicit `implements`, or implicitly where the language allows (structural or duck typing, a function passed in). |
| Stronger when | The abstraction is declared on the policy side and shaped by its need (a port), and the technical module depends on it. |
| Not a finding | `new` of a collaborator of the same level. A dependency that is merely "not injected" while no technical detail is named. Wiring code at the composition root, whose job is to name the details. |

## The guardrail: abstraction without variation

An abstraction can also come too early. Report it as a finding of its own, with the
same five parts, under the principle it was written for (O or D) and with the verdict
"guardrail", only when all of this was checked:

- one implementation in the whole repository, not only in the scope read;
- no test double, inline or mock-library ones included (read the tests);
- no technical detail behind it (a port over a database or a network call protects a
  real boundary with a single adapter, and stays an example of DIP);
- not a public extension point meant for code outside the repository;
- no second variant concretely planned (an open ticket, a comment, a branch).

One of these not checked: it goes to "not verified", not to the findings.

## Report template

Written in the user's language. Keep the headings' letters, translate the rest. With
one principle requested, only its section appears.

```markdown
# SOLID in <project>

Scope read: <directories>, <n> files read in full, <m> in part. Not read: <what was left out and why>.
<One or two sentences: the overall picture.>

## S: Single Responsibility

**Example**: `path/to/file.ext:42`, <what is there, one line>
- Why: <the deciding test, applied to this code; supporting `path:line` go here>
- Strongest counter-argument: <the best case against this verdict>
- Confidence: high | medium, <what it rests on; for medium, the hypothesis>

**Counter-example**: `path/to/other.ext:17`, <one line>
- Why: …
- Strongest counter-argument: …
- Confidence: …

<optional diagram, at most 6 nodes, of this code>

## O: Open/Closed
Nothing convincing found. Searched <signals>, read <files>; <why the candidates did
not hold>.

## L: Liskov Substitution
**Example**: …

Counter-example: nothing convincing found. <searched, read, why not>

## I … ## D …
<under O or D, when one exists: **Guardrail**: `path:line`, with the same four lines>
<optional, one line: a candidate read and dropped, and why>

## Not verified
<claims that rest on search only, areas not read, hypotheses about actors>

## A question for you
<only when an undecided candidate or a medium finding exists: hand it to the learner>
```

Every `path:line` in the report, the supporting ones included, goes through the
citation check.

Diagram: a Mermaid `flowchart` (or a plain-text sketch where Mermaid does not render)
of the real code, named with its real identifiers, showing the one relation the
finding is about: who calls what, what branches on what, which way an import points.

```mermaid
flowchart LR
  ReportService -->|uses print only| Machine
  Machine -.->|also declares| scan & fax
```
