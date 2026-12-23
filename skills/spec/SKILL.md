---
name: spec
description: "Transforma uma demanda (texto, PROJ-123, #45, URL do Jira/GitHub/Taiga ou arquivo de história) numa spec do tamanho certo, com critérios de aceite testáveis e tasks, sem implementar nada. Use para planejar antes de codar; o /ravend:start já começa por aqui."
argument-hint: "<demanda | PROJ-123 | #45 | URL | arquivo.md> [--tier trivial|small|large|bug]"
---

# Ravend · spec

> **`--headless`**: never ask the user anything, and make your **final message exactly the JSON object in *Output*** — also when blocked or failing (use the blocked/FAIL form). The headless runner parses it.

Goal: the smallest spec that lets the work be built and verified without guessing. One file, not five.

## 0. Locate project data
Run `project` with the Ravend CLI (`python3 <plugin root>/scripts/ravend.py` from the session-start line, typed as that literal path); none → this skill's base directory + `/../../scripts/ravend.py`. It prints `data_dir`. If `has_profile` is false, tell the user to run `/ravend:init` first (headless: proceed anyway, gate will be unavailable).
Specs live in `<data_dir>/specs/<slug>/spec.md` — on the developer's machine, never in the repo.
The same output has `integrations`: MCP servers the developer chose per role. Here use `issues`/`git` for intake, `context` to explore code, `knowledge` for internal docs/decisions, `design` for UI frames, `database` for the real schema, `observability` for bug evidence (stack trace, frequency, first seen). A chosen server that is not connected → continue without it and say so in one line.

## 1. Intake
- Jira key → read it with the `issues` integration (or any Atlassian MCP tools available); otherwise ask the user to paste it (headless: fail with a blocking question).
- GitHub issue (`#45` or URL) → the `git`/`issues` integration if chosen, else `gh issue view <n> --json title,body,labels,comments`.
- Other tracker URL or ref (Taiga, Linear…) → the `issues` integration (e.g. resolve the ref, then read the user story/issue with its comments). A bare `#45` is GitHub unless the only `issues` integration is another tracker.
- Path to a file (a story or epic written by a planning tool such as BMAD) → read it; its acceptance criteria are the starting point — keep their intent and ids, rewrite only to make them testable.
- Free text → use as is.
**Other repositories.** `ecosystem` in the same output lists the organization's other repositories on this machine. Whatever the tier, when the demand changes something another repository can see (API, event, file format, shared library, configuration, name, default), search all of them, declared as related or not, for who reads or depends on it, and write in the Problem who is affected and what must change together, or that nobody is. All of them (and `siblings`) can be read to understand what already exists. When the demand needs changes in a sibling that `has_profile`, plan them in this spec (**multi-repo spec**): list it in `repos:` (path relative to this repo, e.g. `../contracts`), tag each of its tasks `repo: <folder>` (omitted = this repo) with `files:` relative to that repo, and order tasks by dependency with `deps` (shared library/contract before the code that uses it). A sibling this repo consumes only as a published artifact (a versioned Maven/npm/pub dependency) never joins `repos:`: the consumer's CI cannot resolve an unreleased version. The library change is its own spec and PR; this spec lists `Depends on: <library> release <version>` and its version bump task waits for that release. A sibling without a profile, or a `related_repos` entry you do not add to `repos:`, stays read-only: the change becomes `Depends on` + `BLOCKING: run /ravend:init in <repo>` (or ask whether to include it). A multi-repo spec always needs the developer's approval through the runtime (`$RV spec approve <slug>`), whatever the tier.
**Shared concepts.** When the demand writes or changes a contract (API, event, schema, shared config), list every concept it shares with another service: identifiers and their format, enums and codes, shapes reused across APIs (address, money, error body with its types and codes), headers, and any number or catalog another service may own. Check each against the related and sibling repos' contracts on the default branch and on their open PRs and branches (`gh pr list --repo <repo> --state open`), the shared contracts library, what shared libraries actually answer (an error body, a header) and the architecture docs. Record the result in the Design's `Shared with other services`. A difference, two docs that contradict each other, or a format or owner nothing defines becomes an `OBSERVATION:` under Open questions, naming the sources and who should decide: it does not block the spec, but it is never settled silently as an assumption, and it goes into the PR description.
Then read only what is needed to understand the affected area: entry points, the module(s) touched, one or two similar existing features. Prefer the `context` integration for semantic search; otherwise use the `Explore` agent for broad searches so file dumps stay out of this context.

## 2. Classify the tier (decide, state it in one line, move on)
| Tier | Signals | Output |
|---|---|---|
| trivial | ≤2 files, no new behavior/contract, obvious | **no spec** — say "trivial: implement directly with /ravend:build" and stop |
| small | one module/layer, behavior clear | spec with Problem, Acceptance criteria, Tasks |
| large | several modules or full stack, new API/DB contract, migration, security, or real ambiguity | full template incl. Design |
| bug | defect report | Problem (observed vs expected + repro), AC = the regression test, Tasks |

The user can force a tier (`--tier`). When unsure between two tiers, pick the larger only if a wrong guess would cost rework across modules. Risk (money, auth, privacy, contracts, migrations, infra) is not a tier question: the profile's risk areas make `next` ask for approval and extra review lenses by themselves — list each task's files accurately so they are detected.

## 3. Ambiguity
List assumptions explicitly. If an open question changes the design or the acceptance criteria, it is **blocking**: interactive → ask in pt-BR — question, header, options and descriptions, even when the story/code is in English (AskUserQuestion, ≤4 questions, with a recommended option); headless → put it under `## Open questions` and report it as blocking. Never invent business rules silently — nor protections: a rate limit, lockout or block the story and the architecture don't list is a question, blocking when it can refuse legitimate users; don't build it and leave it "for the team to decide".

## 4. Write the spec
Use [references/spec-template.md](references/spec-template.md). Rules:
- Acceptance criteria are **Given/When/Then**, each tagged with the test level that will prove it: `[unit]`, `[api]`, `[contract]` (event/API contract between producer and consumer), `[async]` (messaging, jobs, retries, idempotency), `[migration]` (schema change safe with the previous app version), `[infra]` (IaC/CI: plan, policy, lint), `[e2e]`, `[visual]`. They become tests in /ravend:build — write them so a test can assert them. For a declarative artifact (API/event contract, schema, config), an AC states the rules every element follows (plus the exact inventory when that is the requirement) — never "the artifact matches this table", wording a document must contain, or fixture data checked by a domain algorithm: those become tests that copy the artifact, assert prose or duplicate domain logic. Behavior a later story implements is that story's AC.
- Read the architecture rules the demand touches: each one that names a test ("a test proves …") becomes an AC.
- Tasks are vertical and small (one commit each), each lists the files it touches and the ACs it proves. Mark `[P]` only when tasks touch disjoint files and have no dependency. When several tasks need the same test setup, fixture or config, the first one creates the shared helper (list its file) and the others depend on it and reuse it.
- Design section only for `large`: what changes and why, contracts (endpoints/DTOs/schema), trade-offs. Do not restate the codebase.
- Slug: kebab-case, ≤40 chars. Branch: `<profile.git.branch_prefix or feat/><slug>`.
- If an existing project lesson in `<data_dir>/knowledge/` applies, reference it in the task.

## 5. Approval
- Write the spec with `status: draft` for `large`; interactive → present a 5-line summary in pt-BR + path and ask for approval; on approval run `$RV spec approve <slug>` (do not edit the status by hand). Headless without `--approved` → leave it draft.
- `small`/`bug`: set `status: approved` unless there are blocking questions.
- With `--approved`: set `status: approved`.

## Output
Interactive: summary (tier, #ACs, #tasks, path) and the next command (`/ravend:continue`).
`--headless`: never ask questions; end with exactly one JSON object: `{"slug": "...", "tier": "...", "spec_path": "...", "blocking_questions": [...]}`.
