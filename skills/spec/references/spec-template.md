---
slug: <kebab-case-slug>
title: <short title>
tier: small | large | bug
status: draft | approved | in-progress | review | done | abandoned
source: <PROJ-123 | https://github.com/org/repo/issues/45 | prompt>
branch: feat/<slug>
repos: <../other-repo, ...>   # only for a multi-repo spec; omit otherwise
created: <YYYY-MM-DD>
---

# <Title>

## Problem
<Why this exists, for whom, current vs desired behavior. Bugs: observed vs expected + reproduction steps.>

## Acceptance criteria
- AC1 [api]: Given <state>, when <action>, then <observable result>.
- AC2 [unit]: Given …, when …, then ….
- AC3 [e2e]: Given …, when …, then ….
<!-- levels: [unit] [api] [contract] [async] [migration] [infra] [e2e] [visual] -->

## Design            <!-- large only -->
- Affected: <module/file list>
- Contracts: <endpoint, DTO, event, DB schema/migration, infra resource changes>
- Depends on: <related repo + what must exist there first, if any>
- Shared with other services: <concept — sources checked — same | differs (observation) | undefined (observation)>
- Decisions: <choice — reason — rejected alternative>

## Out of scope
- <explicitly excluded items>

## Assumptions
- <assumption the implementation relies on>

## Open questions
- <only if any; blocking ones are prefixed with BLOCKING:, cross-service differences with OBSERVATION:>

## Tasks
- [ ] T1: <title> — files: <paths> — proves: AC1 — deps: none
- [ ] T2: <title> — files: <paths> — proves: AC2, AC3 — deps: T1
- [ ] T3: <title> — files: <paths> — proves: AC4 — deps: none [P]
- [ ] T4: <title> — repo: <other-repo folder> — files: <paths in that repo> — proves: AC5 — deps: none   <!-- multi-repo only -->

## Log
- <YYYY-MM-DD> spec created (tier <tier>)
