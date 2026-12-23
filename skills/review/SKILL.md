---
name: review
description: "Review independente das mudanças da spec, feito por um agente que não viu a implementação — correção, critérios de aceite, escopo, segurança, convenções do projeto e clean code — com findings P0/P1/P2 e evidência (arquivo:linha e cenário de falha)."
argument-hint: "<slug>"
---

# Ravend · review

> **`--headless`**: never ask the user anything, and make your **final message exactly the JSON object in *Output*** — also when blocked or failing (use the blocked/FAIL form). The headless runner parses it.

## 1. Prepare
- `$RV` = the Ravend CLI line printed at session start (`python3 <plugin root>/scripts/ravend.py`; none → this skill's base dir + `/../../scripts/ravend.py`). Type it as that literal absolute path, one command per Bash call — never a shell variable, `;`, `&&`, a pipe or a redirection: headless permissions refuse those. `$RV project` → `data_dir`, `change_start`, `ecosystem`.
- Base ref: `change_start`, the commit the gate also starts from (never compute it from the local base branch, which may be behind origin). Multi-repo spec (`$RV next <slug> --json` → `repos`): one base ref per repo, the `change_start` of `$RV project` run inside `repos[].abs`.
- Ecosystem: `$RV project` → `ecosystem`, the other repositories of the organization on this machine. Run `git -C <abs> fetch -q` in each (offline → say so and go on), so the reviewer reads current code.
- Integrations for `review` (`context`, `git`): the reviewer agent has no MCP access, so gather what helps here and pass it as text — e.g. callers of changed public symbols (`context`), CI checks or existing PR comments for the branch (`git`). Skip if none are chosen.
- Comments: `$RV review comments <slug>` writes `<data_dir>/specs/<slug>/comments.md`, every comment the diff adds (all repos). Read-only data dir (sandbox) and it fails → tell the reviewer to list the added comments from the diff itself.
- Lenses: `$RV next <slug> --json` → `lenses` (risk areas this change touches, from the local profile) and `risk` (which files). Empty → a normal review.

## 1b. Small fix: self-check
`$RV next <slug> --json` → `self_check: true` (a fix of a few lines after an independent review without P0): no reviewer. Read `git diff <since tree>..HEAD` (`since` = the reviewed code's tree per repo; multi-repo: in each repo) and the last `review-N.md`. Check that each of its P0/P1 is fixed, and that the diff adds no bug, scope creep or comment that restates code. Write `{"self": true, "verdict": ..., "findings": [...], "summary": "..."}` (P1 for anything left unfixed) to `review-input.json` and record it as in step 3; the runtime refuses it when the change is not small. Skip step 2.

## 2. Dispatch the reviewer
Call the `ravend:reviewer` agent (fresh context = no implementer bias). Prompt it with paths, not content:
- spec: `<data_dir>/specs/<slug>/spec.md`, verify report: `.../verify.md` (if present)
- base ref (multi-repo: every repo's path + base ref — the reviewer must read every diff), iteration N (`$RV next <slug> --json` before review: previous reviews are listed in the spec's `state.json`), previous review file if any (check that its P0/P1 were addressed)
- the clean-code standard: `<plugin root>/skills/build/references/clean-code.md` (absolute path)
- the comments list: `<data_dir>/specs/<slug>/comments.md` (general reviewer only)
- project notes `<data_dir>/project.md` and knowledge index `<data_dir>/knowledge/index.md` (if present)
- integration findings gathered above (if any)
- the ecosystem list (name, path, relation), read-only, always — general reviewer; add the `use` of the ones in `related_repos`
With lenses, dispatch **two** reviewers in parallel: the general one above, and one more `ravend:reviewer` focused only on the lenses — give it the lens names, the risky files from `risk` and [references/lenses.md](references/lenses.md). Merge both JSONs: concatenate findings (drop exact duplicates), keep the general reviewer's `"ecosystem"`, `"lenses"` = the lenses the specialist reported as checked.
Each agent returns a JSON object (verdict + findings [+ lenses]).

## 3. Record
- Pass the (merged) JSON to the runtime: write it with the Write tool to `<data_dir>/specs/<slug>/review-input.json` (never inside the repository: it changes the code being recorded), then run `$RV review record <slug> --file <that path>` from the repository root — one line, no heredoc or redirection, so it also runs headless. With an ecosystem, `record` refuses a review whose `"ecosystem"` leaves a repository out: look there, never fill it in unread. `next` only accepts the review when its `"lenses"` cover every required lens. It numbers the review, writes `review-N.md` (findings grouped P0 → P1 → P2 with scenario and action) and derives the verdict: any P0/P1 means CHANGES_REQUESTED, whatever the agent wrote.
- If the data dir is read-only (sandbox) and the command fails, write `<data_dir>/specs/<slug>/review-N.md` yourself in that same format (N = existing review files + 1). Say so in your output: `next` does not see a review written this way.
- Next step: `/ravend:continue` (fix round or PR). If a P0/P1 from the previous review is still present, say so explicitly — `next` will stop and hand over.
- Findings that reflect a reusable, project-specific rule → invoke `ravend:remember` (only if not already enforceable by a linter).

## Output
Interactive: verdict + findings table + next step.
`--headless`: end with exactly one JSON object `{"verdict": "APPROVED"|"CHANGES_REQUESTED", "iteration": N, "lenses": ["..."], "findings": [{"severity": "P0|P1|P2", "file": "...", "line": 12, "title": "..."}]}`.
