---
name: api-tests
description: "Como escrever testes de API/integração duráveis para critérios [api] — contrato HTTP, status, validação e persistência pela stack real (Spring MockMvc/RestAssured, Quarkus @QuarkusTest, Testcontainers/Dev Services, contrato OpenAPI). Carregada automaticamente quando um comportamento HTTP precisa ser provado."
---

# API tests

The deliverable is a test in the repo that runs in the gate, not a manual request. Prefer the level that proves the AC with the least machinery.

## Choose the level
| Need | Spring | Quarkus |
|---|---|---|
| request mapping, validation, error format, serialization | `@WebMvcTest` + MockMvc, services mocked | `@QuarkusTest` + RestAssured with `@InjectMock` |
| full flow incl. persistence/transactions | `@SpringBootTest(RANDOM_PORT)` + RestAssured + Testcontainers `@ServiceConnection` | `@QuarkusTest` + Dev Services DB |
| packaged artifact / container | Failsafe IT against the jar | `@QuarkusIntegrationTest` |
Snippets per stack: `ravend:stack-spring` / `ravend:stack-quarkus` references.

## What each API AC test asserts
1. Status code **and** body shape/values of the success path (not just 200).
2. The main error path of the AC: validation (400 with the project's error format), not found (404), conflict (409), auth (401/403) when relevant.
3. Side effects that matter: persisted state (re-fetch via API or repository), emitted events/messages when the AC says so.
4. Idempotency/pagination/sorting rules when the AC mentions them.
5. Bounds at the bound: the maximum passes and one over it fails — a value far over the limit still passes when the limit moves. A query that picks one row among several (ORDER BY, filter) is tested with rows that differ only in what decides it; fixtures that give every row the same timestamp hide a wrong order.
Name the test after the behavior it proves (no AC ids in code; verify.md maps AC → test).

## Contract check (when an OpenAPI spec exists)
- Spring springdoc → `/v3/api-docs`; Quarkus smallrye-openapi → `/q/openapi`.
- If the change alters the contract, make sure the generated spec reflects it (annotations, DTO schema) and that frontend clients/types generated from it are regenerated the way the project does.
- Hand-written (spec-first) OpenAPI: test the rules every operation follows (naming, error format, required headers, bounds on request fields, `Retry-After` on 429/503, examples valid against their schema). Statuses and codes per operation stay in the YAML, and breaking changes are the diff tool's job (oasdiff). Don't restate them in a test.
- Optional fuzzing in gate.full when the tool is available: `schemathesis run http://localhost:8080/v3/api-docs --checks all` (needs `needs_app`).

## Rules
- Real database through Testcontainers/Dev Services when production uses it; H2 only if the project already standardizes on it.
- Tests create their own data and do not depend on order; never point tests at shared environments.
- Don't loosen security config to make a test pass — authenticate the test client the way existing tests do.
