---
name: verify
description: "Prova que a spec está pronta — roda o quality gate completo (build, todos os testes, lint, integração, E2E), confere se cada critério de aceite tem um teste que passa e escreve os testes de API/E2E que faltam. Não altera código de produção."
argument-hint: "<slug>"
---

# Ravend · verify

> **`--headless`**: never ask the user anything, and make your **final message exactly the JSON object in *Output*** — also when blocked or failing (use the blocked/FAIL form). The headless runner parses it.

Verification is evidence, not opinion: every acceptance criterion maps to a test that ran green in the full gate.

## 0. Small fix
`$RV next <slug> --json` → `light: true` (a fix of a few lines after a green verify): run only `$RV gate fast --since <since>` (`since` from `next`: the verified tree; multi-repo: in each `repos[].abs`, with that repo's entry) — no full gate, no matrix, no record; `next` reads that gate. Then stop (headless: `{"gate": "PASS"|"FAIL", "uncovered_criteria": [], "summary": "gate fast"}`).

## 1. Full gate
`$RV` = the Ravend CLI line printed at session start (`python3 <plugin root>/scripts/ravend.py`; none → this skill's base dir + `/../../scripts/ravend.py`). Type it as that literal absolute path, one command per Bash call — never a shell variable, `;`, `&&`, a pipe or a redirection: headless permissions refuse those.
Integrations (`$RV project` → `integrations`, roles for `verify`): `browser`, `api`, `database`, `design`, `observability`.
Run `$RV gate full` (multi-repo spec, `next` → `repos`: run it inside each `repos[].abs`, then record from this repo; every repo must already be on the spec branch — never switch a repo's branch yourself, before or after: the records are tied to that branch's code). It runs every `gate.full` step from the local profile against the branch diff, starts the app when a step needs it, and prints only failure excerpts plus log paths. Do not re-run the same commands by hand to "double-check" — trust the gate output.

## 2. Acceptance-criteria matrix
Read `<data_dir>/specs/<slug>/spec.md`. For each AC find the test that proves it (search test names/descriptions for the behavior; read the test to confirm it actually asserts the "then" clause). Classify:
- **covered** — a test asserts it and ran in the gate;
- **weak** — a test exists but does not assert the outcome (e.g. only "no exception", only status 200 without body, snapshot of nothing);
- **missing**.

## 3. Close gaps
- `[unit]`/`[api]` gaps → write the test (see `ravend:api-tests` for API level), run it. `[contract]`/`[async]`/`[migration]` gaps → `ravend:event-tests`. `[infra]` gaps → the plan/test/lint of the IaC stack skill. The `api` integration can exercise the endpoint to learn the real contract and `database` can confirm persistence — the proof is still a test in the repo.
- `[e2e]`/`[visual]` gaps → delegate to the `ravend:verifier` agent with: spec path, the AC ids, app URL/start info from the profile, the CLI's absolute path, and the `browser` (default: Playwright MCP) and `design` server names. It explores the UI with that browser MCP and writes durable `@playwright/test` specs following `ravend:e2e-playwright`; browser snapshots stay in its context, not here.
- Tests you write assert behavior or a rule over an artifact — never prose, a copy of the artifact or a reimplemented domain algorithm ([../build/references/clean-code.md](../build/references/clean-code.md), *What a test may assert*). An AC that can only be "proven" that way is a spec problem: don't write that test; record it with `--uncovered "ACn: needs a behavioral AC — <why>"` and tell the developer the AC must be reworded.
- Never change production code in this skill. If a new test exposes a real bug, record it as failing and record it with `--uncovered` so `next` sends it back to build as a fix.
- Re-run `$RV gate full` after adding tests.

## 4. Optional depth (large tier, or when the profile defines the steps)
Diff coverage and mutation testing run as `gate.full` steps when configured (e.g. JaCoCo + diff-cover, PIT `-DtargetClasses`, Stryker `--mutate <changed files>`). Surviving mutants in changed lines → treat as weak tests.

## 5. Record
- Write `<data_dir>/specs/<slug>/verify.md`: date, gate result (step → status), AC matrix (AC → test file::name, prefixed with the repo for a multi-repo spec → covered/weak/missing), evidence paths (screenshots/traces under `<data_dir>/specs/<slug>/evidence/`).
- Then record it for the state machine (from this, the origin, repo): `$RV verify record <slug>` plus one `--uncovered "AC2: why"` per missing/weak criterion. The runtime takes the gate result from its own last `gate full` and refuses if that gate did not run on exactly this code — re-run the gate, then record. If the data dir is read-only (sandbox), say so in the output instead.

## Output
Interactive: gate status, matrix summary, gaps closed/remaining, next step (`/ravend:continue`).
`--headless`: end with exactly one JSON object `{"gate": "PASS"|"FAIL", "uncovered_criteria": ["AC2: ..."], "summary": "..."}`.
