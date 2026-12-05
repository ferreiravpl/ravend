---
name: build
description: "Implementa a spec task por task — teste falhando primeiro, depois o código, o quality gate e um commit por task. Também corrige o que a verificação ou o review apontaram (o Ravend sabe o que falhou). Para uma mudança trivial, aceita a descrição direto, sem spec."
argument-hint: "<slug | descrição de uma mudança trivial>"
---

# Ravend · build

> **`--headless`**: never ask the user anything, and make your **final message exactly the JSON object in *Output*** — also when blocked or failing (use the blocked/FAIL form). The headless runner parses it.

## 0. Setup
- `$RV` = the Ravend CLI line printed at session start (`python3 <plugin root>/scripts/ravend.py`; none → this skill's base dir + `/../../scripts/ravend.py`). Type it as that literal absolute path, one command per Bash call — never a shell variable, `;`, `&&`, a pipe or a redirection: headless permissions refuse those. `$RV project` → `data_dir`, `base_branch`, `has_profile`. No profile → stop and ask for `/ravend:init` (the gate is what makes this pipeline trustworthy).
- Argument is a slug → read `<data_dir>/specs/<slug>/spec.md`. No slug and it is a trivial change → work without a spec (skip to step 2, single "task").
- **Mode**: `$RV next <slug> --json`. `build` → section 2 for `task`. `fix` → section 3 (`fix` = `verify`, `review` or `ci`; details in `problem`, `review`, `blocking`, `logs`). `approve` → interactive: ask for approval, then `$RV spec approve <slug>`; headless with `--approved`: run it; without: report blocked. Anything else → tell the user to run `/ravend:continue`.
- Branch: if on `base_branch`, `git switch -c <spec.branch>` (or reuse it). If the tree has unrelated uncommitted changes, stop and ask — never mix them in.
- Arm the Stop-hook gate: `$RV arm`.
- Integrations (`$RV project` → `integrations`, roles for `build`): `docs` for the APIs of the library versions in use, `context` to find similar features and usages, `design` for UI tasks, `database` to check the real schema (read-only). Pass the relevant server names to `ravend:implementer` agents.
- Load the stack skill(s) of the modules you will touch (`ravend:stack-spring`, `ravend:stack-quarkus`, `ravend:stack-angular`, `ravend:stack-react`, `ravend:stack-terraform`, `ravend:stack-helm`, `ravend:stack-github-actions`). Read `<data_dir>/project.md` conventions if not already in context.
- Related repositories (`$RV project` → `related_repos`: shared libraries, contracts) are **read-only** here — read their code to use them correctly; a change they need goes into the spec's `repos:` (the spec then goes back for approval) or a separate spec in that repo (say so, don't edit it).
- **Multi-repo spec** (`next` has `repos`): each task comes with `repo` and `repo_path`. Read, edit, run `$RV gate fast` and commit **inside `repo_path`** (`cd` there); before that repo's first task, `git switch -c <spec.branch>` there (unrelated uncommitted changes → stop and ask). Run `$RV task done` and `$RV arm` from this (origin) repo. An edit refused because the directory is outside the session → ask the developer to run `/add-dir <repo_path>`, then retry; never work around it. `parallel: false` → never dispatch `ravend:implementer`; work sequentially.

## 1. Pick work
Unchecked tasks in order, respecting `deps`. If ≥2 remaining tasks are marked `[P]` with disjoint files, you may dispatch one `ravend:implementer` agent per task with worktree isolation (Agent tool, `isolation: "worktree"`), give each the spec path + task id + the CLI's absolute path, then merge their branches one by one and run `$RV gate fast` after each merge. Otherwise work sequentially in this session — it is cheaper and keeps context coherent.

## 2. Per task: red → green → refactor → gate → commit
Load [references/clean-code.md](references/clean-code.md) once per session; it is the standard for every line you write.
1. **Read** only the files listed for the task plus what they directly depend on, and the test helpers/fixtures earlier tasks of this spec created (reuse them, don't copy setup).
2. **Red**: write the tests for the ACs this task proves, at the level tagged in the AC (`[unit]` → unit test; `[api]` → see `ravend:api-tests`; `[contract]`/`[async]`/`[migration]` → see `ravend:event-tests`; `[infra]` → see `ravend:stack-terraform` / `ravend:stack-helm` / `ravend:stack-github-actions`; `[e2e]`/`[visual]` → see `ravend:e2e-playwright`). Run the narrowest command for those tests and confirm they fail **for the expected reason** (not a compile error in the test itself). Bugs: the failing test must reproduce the report. A test asserts behavior or a rule over an artifact — never prose, a copy of the artifact or a reimplemented domain algorithm (standard: *What a test may assert*).
3. **Green**: the minimal production change that makes them pass, following the codebase's existing patterns (find a similar feature and mirror its structure and conventions, not its complexity). No speculative abstractions, no drive-by refactors outside the task's files.
4. **Refactor** (tests stay green, behavior unchanged; only code written for this spec): read every function and test in this task's diff (`git diff`) as a newcomer: if its name and body don't tell what it does in 30 seconds, split it into named steps. Then walk the clean-code standard — guard clauses instead of if/else ladders; lambdas holding logic, long pipelines, compound conditions and pipelines parked in local variables → helper methods named after what they return; mechanism names (`process`, `childrenOf`, `x`) → domain names; layout (one pipeline operation per line, blank line after each closing brace, one type per file); magic literals → named constants; pairs/tuples/nested collections → small records; argument or outer-object mutation → functions that return values; duplicated setup/config/catalogs → one source; branches no AC needs and comments that restate the code or mention the process → deleted. Lower complexity is never a reason to make a line denser. Re-run the task's tests.
5. **Gate**: `$RV gate fast`. On failure read the excerpt (full log path is printed), fix the root cause, re-run. Never weaken, skip, or delete a test to get green; never add `@Disabled`/`.skip`. After 2 failed attempts on the same problem, switch to root-cause debugging (`superpowers:systematic-debugging` if installed: reproduce, isolate, hypothesis, verify) instead of trying variations. After 3: stop, record it in the spec `## Log`, report blocked.
6. **Close**: `$RV task done <slug> T<n>` — the runtime ticks the box and logs it; never edit the checkbox by hand (`next` reads it). Add a `## Log` line only for a notable decision. If `profile.git.commit_per_task` is not false: review `git status`, stage only this task's files, commit `<type>(<scope>): <task title> [<slug> T<n>]`.

## 3. Fix mode (`next` says `fix`)
- `fix: verify`: `problem` says what failed. Gate red → read the last gate excerpt (`$RV status --json` → `last_gate.full`, log path inside). Uncovered criteria → write the missing tests; one marked "needs a behavioral AC" → don't write it, report blocked so the developer rewords the AC. Fix only that.
- `fix: ci`: the PR's CI is red on something the local gate did not catch (native image, another OS/JDK, integration env). Read the excerpts in `logs` (failed steps only). Reproduce locally with the same command when possible; fix the cause. If the local gate lacks that check, tell the developer (`ravend doctor` shows the gate × CI gap). Commit; `next` then re-verifies, re-reviews and asks to push.
- `fix: review`: read the file in `review` (`review-N.md`). Fix every P0/P1, nothing else; a P0/P1 that is a behavior bug gets a regression test first — a wording or documentation fix gets none. If you disagree with a finding, do not silently skip it — write the rebuttal under it in review-N.md.
- Fixes follow the clean-code standard too (refactor step included). Review and task ids go only in the commit message, never in code or comments.
- Then gate fast → commit `fix(<scope>): address <gate|review-N> [<slug>]`.

## 4. Finish
All tasks ticked → **consolidate**: read the whole spec diff (`git diff <base_branch>...HEAD`; multi-repo: in each `repo_path`) and remove what repeats across tasks (test setup → one helper/fixture, config built in several places → one factory, catalogs kept by hand in several files → one source), plus anything the clean-code standard still flags. Run `$RV review comments <slug>`: it lists every comment the diff adds (all repos); delete each one that does not carry a why (standard: *Comments*). Every command, example or behavior the diff writes in a README/doc is run once with the documented result, and a test covers each behavior claim (yours or of a tool you depend on) — never document what you have not seen happen. Gate fast, then commit `refactor(<scope>): consolidate <slug>` (nothing to change → no commit).
Gate fast green → suggest `/ravend:continue` (the next step is verify).
If the change revealed a reusable, project-specific lesson, invoke `ravend:remember`.

## Output
Interactive: tasks done, commits, gate result, anything deferred.
`--headless`: no questions; end with exactly one JSON object `{"status": "done"|"blocked", "summary": "...", "blockers": [...]}`.
