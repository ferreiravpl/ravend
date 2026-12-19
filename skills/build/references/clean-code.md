# Clean code standard

Applies to code written for the current spec (production and tests). Pre-existing code outside the task stays as it is. The project's written rules (project notes, AGENTS.md/CLAUDE.md, linters) win over this file; the codebase's style (naming, layout, idioms) is mirrored, its complexity is not.

## Readability first
The goal is code a developer who never saw the spec understands in **30 seconds per function**: the name says what it does, the body reads as a few named steps. Complexity limits are ceilings, not targets — never trade an `if` for a denser expression (nested lambdas, ternaries, chained calls, ad-hoc pairs) just to lower a metric. A plain `if` with an early return beats a clever pipeline.

## Control flow
- Guard clauses and early returns instead of `if / else if / else` ladders; no `else` after `return`/`throw`/`continue`.
- Nesting ≤ 2 levels inside a function — **a lambda counts as a level**. A lambda whose body holds another pipeline, a loop, or more than one condition becomes a named method (pass it as a method reference).
- Ternary only picks a value. If either side recurses, throws, has an effect, or runs a pipeline → `if` with early return.
- A compound condition (`&&`, `||`) or a negated chain or comparison (`!order.getItems().isEmpty()`, `!x.equals(y)`) gets a name: a predicate method (`hasItems(order)`, `isOutOfStock(item)`) or a local variable. Negating one well-named predicate (`!isSnakeCase(name)`, `not(Order::isPaid)`) is already readable — leave it.
- The same `switch`/`if` chain over a type or status in more than one place → one lookup table, map or polymorphic method.

## Functions
- One job, one level of abstraction: a function either **orchestrates** named steps or **does** one low-level step, never both. The name says the job. Aim for ≤ 15 lines.
- A local variable that holds a multi-step pipeline is not a named step: a body made of several such variables does several low-level jobs — each pipeline becomes a method named after what it returns, and the function keeps only the orchestration.
- ≤ 3 parameters. More → a parameter object/record. No boolean flag parameters: two functions instead.
- `Optional` (or the language's maybe type) is a return type only: never a parameter or a field. The caller resolves it and passes the value, or there is one method/constructor per case.
- Return values; don't mutate arguments or outer objects. No `void` method that fills a parameter; no side effects inside pipelines (`forEach`/`peek` changing a builder, list or map declared outside) — build the value with a function that returns it.
- An expression used twice in a function → a local variable with a name.
- Prefer immutable values (records, data classes, `final`/`const`, readonly) and pure functions; keep side effects at the edges.

## Pipelines (streams, LINQ, array chains)
- A pipeline with more than 3 operations, or one that answers a question ("which orders are overdue?"), lives in its own method named after the answer: `overdueOrders()`. The caller reads the name, not the pipeline.
- Each step does one thing; logic inside a step goes to a named method. No pipeline nested inside another pipeline's lambda.
- One operation per line: the source (`orders.stream()`, `Stream.of(...)`) on the first line, then every intermediate and terminal operation (`.filter`, `.map`, `.flatMap`, `.toList`, `.collect`) on its own line — also in short chains. The repository's formatter, when it has one, wins.
- Never use pairs (`Map.entry`, `Map.Entry`, tuples, 2-element arrays) as a value that travels between steps or methods: declare a small record/type with named fields.

## Names, literals and types
- Intention-revealing names, no abbreviations or one-letter names outside trivial lambdas/loops (`request`, not `b`). A variable named after what it holds (`entry`, not `example`, for a map entry).
- A method that returns data is named after **what it returns** in domain terms (`unpaidInvoices(customer)`, `overdueOrders()`), not after a relation or mechanism (`childrenOf`, `asList`, `process`, `handle`). Parameters and lambda variables too: `invoice`, `lineTotal`, not `x`, `value`, `s`.
- **No magic literals.** Every number, character or string whose meaning depends on the domain or a protocol gets a named constant or a helper: positions, weights, moduli, status codes, limits, header values, message fragments (`CHECK_DIGIT_MODULUS = 11`, `digitAt(code, i)` instead of `code.charAt(i) - '0'`). Only `0`, `1`, `-1`, `""` and the like used for their arithmetic meaning stay inline.
- Library navigation chains (`a.getB().getC().get(KEY).getD()`) live in one adapter method named in domain terms; the rest of the code calls it. Raw types and casts from a library are confined there too.
- Real types for structured data: no `Object[]`, untyped maps, nested collections (`Map<Integer, Set<String>>`) or tuples as domain data, no index-based field access, no cast chains or avoidable unchecked suppressions.
- Each type earns its place. An interface is right when its implementations differ in **behavior** or vary independently: a port and its adapters, strategies, a seam the tests replace with a double, a contract the framework or a generated client requires. It is overhead when every implementation only **carries data** and the interface exists to share accessors: then one record with the fields consumers read does the job. The context a caller needs (the parent object, a status) travels next to the value in the call or stream, not inside the data type. Mirror the codebase: where the architecture defines ports or extension points, follow it.
- One name, one role: no overloads doing different jobs (a public entry and its recursive step) — the recursion gets its own name (`undeclaredFields(example)` → `undeclaredFieldsIn(node, schema)`).

## Layout
Where the repository has no formatter deciding it:
- A blank line after every closing brace of a block (`if`, `for`, `while`, `try`, `switch`, a lambda body) before the next statement — not when the next line is another `}` or the same construct continuing (`else`, `catch`, `finally`). A statement right after a statement without braces needs no blank line.
- One type per file: no class, record, enum or interface declared inside another type — each gets its own file (package-private is fine). Only a framework that requires nesting (e.g. JUnit `@Nested`) is an exception.

## DRY, YAGNI, KISS
- **DRY**: one source of truth for each piece of knowledge — a catalog, a config, a mapping, a test setup, a default every row shares. Adding the next item should mean editing one place. Two pipelines with the same shape over different sources → one method with the source as parameter.
- **YAGNI**: no branch, parameter, option, extension point or input type that no acceptance criterion needs. Validate at system boundaries; don't defend against cases that cannot occur inside.
- **KISS**: the simplest construct the team already reads; standard library before a new abstraction; one obvious way.
- **Delete before refactoring**: before restructuring code, ask whether it should exist at all. Polishing code that should be deleted is the costliest outcome.

## What a test may assert
- **Behavior**, or a **rule** every element of a declarative artifact (OpenAPI, schema, config, catalog) must follow: naming, error format, required headers, bounds declared, examples valid against their schema.
- **Never a hand-kept copy of the artifact** (a per-endpoint table of statuses and codes, the values of a config file restated in code): every change goes in two places and the test only proves the copy matches. Compatibility belongs to the diff tool (oasdiff, schema registry, golden fixtures). An exact inventory (the list of endpoints) only when the AC is that inventory.
- **Never prose**: descriptions, docs, comments or log wording. Rewording breaks the test, and an implementation that violates the sentence still passes. A rule only an implementation can honor is proven by that implementation's tests — now, or in the story that builds it.
- **A value carried from elsewhere** (trace id, correlation id, the caller's identity) is proven with a known input and the exact value — send a `traceparent` with a fixed trace id and assert the body has that id. A format check (`^[0-9a-f]{32}$`) passes with a value from anywhere.
- **No domain logic in tests**: never reimplement a business algorithm (check digits, pricing, tax) to validate fixtures or compute expected values. Use the production code when it exists, otherwise known-good literals.

## Tests
- A test body is arrange / act / assert in a few lines that state the scenario; walking structures, filtering and building labels go to helpers named after what they return (`pendingInvoices()`, `fieldsMissingFrom(schema, payload)`).
- One shared helper/fixture/builder per setup — reuse what earlier tasks of the spec created; never copy setup between test classes.
- Data tables: one row per line, shared defaults in one helper, no positional constructors with nested collections. A builder only for inputs of the behavior under test (`order().withItem(...)`), never a DSL that restates a declarative file.
- Variations of one case → a parameterized/table test. Resource lifecycle through the framework (fixtures, `@AutoClose`, `afterEach`), not hand-written open/close pairs.
- Test names describe the behavior (`rejectsCouponBelowMinimum`), not ids.

## Comments
- Business code and tests: comment only the **why** — a business rule, an external constraint, a non-obvious trap. Never restate the **what**. Doc comments on public API only when they add something the signature doesn't (unit, format, invariant, thrown errors); no `@param id the id`. A doc comment that paraphrases the name (`/** The type URI of a problem. */ problemType(...)`) restates; on records, test code and non-public helpers, doc comments only for a non-obvious why. A why about a field, constant or method goes in that member's doc comment, not in a `//` line above or inside it. `@return`/`@throws` that repeat the signature (an unchecked exception the name already implies) and comments that label a group of tests restate too. Before finishing, `ravend review comments <slug>` lists every comment the change adds: each one that does not carry a why is deleted.
- Foundation, infra and configuration (IaC, Helm values, CI workflows, build files, shared libraries' public API, framework config): comment each non-obvious setting, value or workaround with its reason and source (limit, incident, vendor docs) — readers can't infer intent from a value.
- Never in code: references to the delivery process — review rounds, task ids, spec slugs, acceptance-criterion numbers, story ids, "decided on <date>". They go in commit messages and the PR.
- No commented-out code.
- Language: follow the repository's rule (see the session's language note).
