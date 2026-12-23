# Exploration mode: signals, deciding tests, report

For each principle: where to look (signals), what to read before judging, the test
that decides, and what looks like a finding but is not. A signal produces
**candidates**. Only reading the code produces a verdict. Signals are described, not
scripted: turn each into a search that fits the language of the project.

Classes are not required. In code without them, read "module" as file or package,
"interface" as any contract a caller relies on (a function type, a protocol, an
implicitly satisfied interface, a duck-typed parameter), and "subtype" as any
implementation of that contract.

## S: Single Responsibility

| | |
|---|---|
| Signals | Large files; imports from unrelated areas in one module (persistence + rendering + pricing); names like `Manager`, `Utils`, `Helper`, `Service` with many public methods; history, when available: `git log --format=%s -- <file>` showing unrelated subjects. |
| Read | The public methods of the module, grouped by **who would ask for that group to change**. |
| Counter-example when | You can name at least two actors, and one plausible change asked by the first that risks breaking what the second relies on. |
| Example when | Two concerns that different actors own sit in separate modules, and a change to one cannot touch the other. |
| Not a finding | A long file serving one actor. An orchestrator that only delegates. "It does several things" with nobody different asking for them. |

An actor is a group of people with their own reasons to ask for a change: a team, a
business function, or a distinct group of users (the users of one language of a
multi-language tool). Actors are rarely visible in code. Name them as a hypothesis,
and cap confidence at `medium` unless history, ownership files or comments back them.

## O: Open/Closed

| | |
|---|---|
| Signals | `switch` or `if`/`else if` chains on a kind, type tag, extension or `instanceof`; the same discriminant tested in several places; on the positive side: registries, lookup tables, strategy lists, plugin interfaces. |
| Read | Every site that branches on the same discriminant (count them), and what adding one more variant would require editing. History helps: has a variant actually been added? |
| Counter-example when | The same discriminant is branched on in two or more places, and a variant has been added or plausibly will be. |
| Example when | Adding a variant is one new unit plus one registration line, and the consuming code stays untouched. |
| Not a finding | A single branch at the composition root or in a factory: that is where the choice is meant to live. A branch over a closed set that never grows (a compiler-checked exhaustive union is a deliberate alternative: closed set of types, open set of operations). |

## L: Liskov Substitution

| | |
|---|---|
| Signals | `extends`, `implements`, overrides; implementations that throw "not implemented" / "unsupported", return early or do nothing; callers that test `instanceof`, a type name or a kind field on a value they received as the base type. |
| Read | The base contract (signature, documentation, tests, what callers assume), then each override, then at least one caller. |
| Counter-example when | You can state the promise of the base type that an implementation breaks, and point at a caller that relies on it (or that already works around it). |
| Example when | Several implementations, a null object included, are used through the base type by a caller that never asks which one it holds. |
| Not a finding | `instanceof` on error types or on a discriminated union. An abstract method that throws in the abstract base. A subtype that merely adds methods. |

No inheritance and no shared contract with several implementations: LSP is not
applicable here. Say so; do not stretch it.

## I: Interface Segregation

| | |
|---|---|
| Signals | Interfaces or abstract types with many members; parameters typed as a whole service, a whole config or a whole request when one field is used; test doubles that stub many members the test never exercises; implementers with empty or throwing methods (an LSP symptom that hints at a fat interface). |
| Read | For the candidate interface, a small matrix: each caller, and the members it really uses. |
| Counter-example when | Two callers use disjoint subsets, or one caller uses a small subset while the rest changes for reasons that are not its own. |
| Example when | Each caller receives a type that holds what it calls and little else. |
| Not a finding | A member nobody calls: that is dead code. A large interface whose callers all use most of it. A class with many methods (ISP is about what callers depend on, not about the implementer). |

"No caller" is a claim about the whole codebase: say which directories were searched.

## D: Dependency Inversion

First locate the two levels **in this codebase**: where the business policy lives, and
where the technical details live (database, HTTP, file system, framework, vendor SDK).
A codebase that is all glue or all tooling may have no policy layer worth the name:
then DIP has little to say, and that is the result.

| | |
|---|---|
| Signals | Imports of drivers, ORM, HTTP clients, file system or SDKs in policy modules; `new` of such classes there; on the positive side: an interface declared next to the policy, implemented in a technical module, and wired in one place. |
| Read | The imports of the policy module, where the abstraction is **declared**, and whose vocabulary it speaks (the need of the policy, or the vendor's API). |
| Counter-example when | A policy module names a technical detail in its source: an import, a concrete type, a `new`. This holds when the concrete infrastructure class arrives through the constructor (injected, not inverted), and when the interface is declared by the infrastructure side and imported by the policy. |
| Example when | The abstraction is owned by the policy side and shaped by its need; the technical module imports it and implements it. |
| Not a finding | `new` of a collaborator of the same level. A dependency that is merely "not injected" while no technical detail is named. Wiring code at the composition root, whose job is to name the details. |

## Over-engineering is a counter-example too

An interface with one implementation and no test double, or an abstraction with no
variation, is not an example of OCP or DIP. Report it as the guardrail in action:
the abstraction came before the second variation.

## Report template

Written in the user's language. Keep the headings' letters, translate the rest.

```markdown
# SOLID in <project>

Scope read: <directories>, <n> files read in full, <m> in part. Not read: <what was left out and why>.
<One or two sentences: the overall picture.>

## S: Single Responsibility

**Example**: `path/to/file.ext:42`, <what is there, one line>
- Why: <the deciding test, applied to this code; supporting `path:line` go here>
- Strongest counter-argument: <the best case against this verdict>
- Confidence: high | medium | low, <what it rests on>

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
<D only: "Over-engineering: …" or "Over-engineering: none found">

## Not verified
<claims that rest on search only, areas not read, hypotheses about actors>

## A question for you
<one borderline finding, handed to the learner to judge>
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
