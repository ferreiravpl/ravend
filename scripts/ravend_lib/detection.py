"""Stack/tooling detection used by /ravend:init to propose gate commands."""
from __future__ import annotations

import os
import re
from pathlib import Path

from .core import SKIP_DIRS, _read, load_json, load_profile, organization, project_id, ravend_home

# --------------------------------------------------------------------------- detection

def detect(root: Path) -> dict:
    found: list[dict] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root)
        dirnames[:] = [x for x in dirnames if x not in SKIP_DIRS and not x.startswith(".")]
        if len(rel.parts) > 3:
            dirnames[:] = []
            continue
        names = set(filenames)
        mod: dict = {"path": str(rel) if str(rel) != "." else "."}
        if any(n.endswith(".tf") for n in names):
            mod.update({"stack": "terraform", "build": "terragrunt" if "terragrunt.hcl" in names else "terraform",
                        "signals": [s for s, hit in (("tflint", ".tflint.hcl" in names),
                                                     ("terraform-test", any(n.endswith(".tftest.hcl") for n in names)),
                                                     ("lockfile", ".terraform.lock.hcl" in names)) if hit]})
            found.append(mod)
            continue
        if "Chart.yaml" in names:
            mod.update({"stack": "helm", "build": "helm",
                        "signals": [s for s, hit in (("values-per-env", any(re.match(r"values-.+\.ya?ml$", n) for n in names)),
                                                     ("chart-tests", (Path(dirpath) / "templates" / "tests").is_dir()),
                                                     ("unittest", (Path(dirpath) / "tests").is_dir())) if hit]})
            found.append(mod)
            dirnames[:] = []
            continue
        if "pubspec.yaml" in names:
            found.append({**mod, **_dart_module(root, Path(dirpath))})
            dirnames[:] = [x for x in dirnames if x not in FLUTTER_PLATFORM_DIRS]
            continue
        build_file = next((n for n in ("pom.xml", "build.gradle.kts", "build.gradle") if n in names), None)
        if build_file:
            text = _read(Path(dirpath) / build_file)
            mod["build"] = "maven" if build_file == "pom.xml" else "gradle"
            mod["wrapper"] = ("mvnw" in names) if build_file == "pom.xml" else ("gradlew" in names)
            mod["stack"] = "quarkus" if "io.quarkus" in text else ("spring" if "spring-boot" in text else "java")
            mod["signals"] = [s for s, k in (("testcontainers", "testcontainers"), ("spotless", "spotless"),
                              ("checkstyle", "checkstyle"), ("jacoco", "jacoco"), ("pitest", "pitest"),
                              ("springdoc", "springdoc"), ("smallrye-openapi", "smallrye-openapi"),
                              ("archunit", "archunit"), ("lombok", "lombok")) if k in text]
            native = native_profiles(text)
            if native:
                mod["signals"].append("native")
                mod["native_profiles"] = native
            is_root_aggregator = "<modules>" in text
            if not is_root_aggregator or rel == Path("."):
                found.append(mod)
            continue
        if "package.json" in names:
            pkg = load_json(Path(dirpath) / "package.json", {}) or {}
            deps = {**(pkg.get("dependencies") or {}), **(pkg.get("devDependencies") or {})}
            stack = "angular" if "@angular/core" in deps else ("react" if "react" in deps else
                    ("vue" if "vue" in deps else "node"))
            mod.update({
                "build": "pnpm" if "pnpm-lock.yaml" in names else "yarn" if "yarn.lock" in names
                else "bun" if ("bun.lockb" in names or "bun.lock" in names) else "npm",
                "stack": stack,
                "versions": {k: deps[k] for k in ("@angular/core", "react", "vite", "typescript", "next") if k in deps},
                "scripts": sorted((pkg.get("scripts") or {}).keys()),
                "test_runner": next((t for t in ("vitest", "jest", "karma", "@playwright/test") if t in deps), None),
                "signals": [s for s in ("@playwright/test", "eslint", "prettier", "@biomejs/biome", "msw",
                                        "@testing-library/react", "@stryker-mutator/core", "tailwindcss")
                            if s in deps],
            })
            if any(n.startswith("playwright.config") for n in names):
                mod["signals"].append("playwright.config")
            found.append(mod)
    compose = [str(p.relative_to(root)) for p in root.glob("*compose*.y*ml")]
    workflows = ci_workflows(root)
    stacks = {m["stack"] for m in found} | ({"github-actions"} if workflows else set())
    return {"root": str(root), "modules": found, "stacks": sorted(stacks), "docker_compose": compose,
            "ci": {"provider": "github-actions", "workflows": workflows} if workflows else None,
            "siblings": sibling_repos(root), "has_claude_md": (root / "CLAUDE.md").exists()}


# Native projects a Flutter app generates (android/ is a Gradle build): part of the app, never modules of their own.
FLUTTER_PLATFORM_DIRS = {"android", "ios", "web", "linux", "macos", "windows"}


def _dart_module(root: Path, folder: Path) -> dict:
    pubspec = _read(folder / "pubspec.yaml")
    flutter = re.search(r"sdk:\s*flutter\b", pubspec) is not None
    pinned = any((d / ".fvmrc").exists() or (d / ".fvm" / "fvm_config.json").exists()
                 for d in (folder, *folder.parents) if d == root or root in d.parents)
    signals = [s for s, hit in (("fvm", pinned), ("tests", (folder / "test").is_dir()),
                                ("integration-tests", (folder / "integration_test").is_dir()),
                                ("build_runner", "build_runner" in pubspec)) if hit]
    return {"stack": "flutter" if flutter else "dart", "build": "flutter" if flutter else "dart", "signals": signals}


NATIVE_SETTING_RE = re.compile(r"<quarkus\.native\.enabled>\s*true|<quarkus\.package\.type>\s*native")


def native_profiles(pom: str) -> list[str]:
    """Ids of the Maven profiles that build a native image: named after it, or turning it on."""
    ids = []
    for block in re.findall(r"<profile>(.*?)</profile>", pom, re.S):
        found = re.search(r"<id>\s*([^<\s]+)\s*</id>", block)
        if found and ("native" in found.group(1) or NATIVE_SETTING_RE.search(block)):
            ids.append(found.group(1))
    return ids


# --------------------------------------------------------------------------- CI workflows
# A minimal reader of GitHub Actions workflows (no YAML dependency), good enough to compare what CI runs with the
# local gate: the `run:` steps (single line or `run: |` / `run: >` blocks, read as shell lines), the triggers, and
# the reusable workflows a job calls (`uses: owner/repo/.github/workflows/x.yml@ref` or `./.github/workflows/x.yml`).
# A called workflow is read from this repo or from a clone of its repo next to this one, keeping only the jobs that
# run for this caller.

RUN_RE = re.compile(r"^(?P<indent>\s*)(?:-\s+)?run:\s*(?P<value>.*)$")
HEREDOC_RE = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?")
CALL_RE = re.compile(r"(?:[\w.-]+/(?P<repo>[\w.-]+)/|\./)?(?P<path>\.github/workflows/[\w.-]+\.ya?ml)(?:@[\w./-]+)?")
# A job a caller turns on by passing an input: `if: inputs.x != ''`. Without the input, the job does not run.
INPUT_GUARD_RE = re.compile(r"(?:\$\{\{\s*)?inputs\.([\w-]+)\s*!=\s*(?:''|\"\")\s*(?:\}\})?")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _block(lines: list[str], start: int, key_col: int) -> list[str]:
    """Lines from `start` that belong to a block scalar whose key is at column `key_col`."""
    end = start
    while end < len(lines) and (not lines[end].strip() or _indent(lines[end]) > key_col):
        end += 1
    return lines[start:end]


FUNCTION_RE = re.compile(r"^(?:function\s+)?([\w-]+)\s*\(\)")


def shell_commands(lines: list[str]) -> list[str]:
    """Commands of shell script lines: no comments, no here-document bodies, no calls to the script's own
    functions, continued lines (`\\` at the end, `||`/`&&`/`|` at the start) joined."""
    cmds: list[str] = []
    heredoc_end = None
    for raw in lines:
        line = raw.strip()
        if heredoc_end:
            if line == heredoc_end:
                heredoc_end = None
            continue
        if not line or line.startswith("#"):
            continue
        heredoc = HEREDOC_RE.search(line)
        heredoc_end = heredoc.group(1) if heredoc else None
        if cmds and _continues(cmds[-1], line):
            cmds[-1] = cmds[-1].rstrip("\\").rstrip() + " " + line
        else:
            cmds.append(line)
    functions = {m.group(1) for cmd in cmds for m in [FUNCTION_RE.match(cmd)] if m}
    return [cmd for cmd in cmds if cmd.split()[0] not in functions]


def _continues(previous: str, line: str) -> bool:
    return previous.endswith("\\") or line.startswith(("||", "&&", "|"))


def workflow_runs(text: str) -> list[str]:
    lines, cmds = text.splitlines(), []
    for i, line in enumerate(lines):
        m = RUN_RE.match(line)
        if not m or not m.group("value").strip():
            continue  # a bare `run:` is a mapping (defaults.run), not a command
        value = m.group("value").strip()
        if value[0] in "|>":
            cmds += shell_commands(_block(lines, i + 1, line.index("run:")))
        else:
            cmds += shell_commands([value.strip("'\"")])
    return cmds


def _top_level_block(lines: list[str], key_re: str) -> tuple[str, list[str]]:
    """Inline value and nested lines of a top-level key."""
    start = next((i for i, line in enumerate(lines) if re.match(key_re, line)), None)
    if start is None:
        return "", []
    inline = lines[start].partition(":")[2].strip()
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].strip() and not lines[i].lstrip().startswith("#") and _indent(lines[i]) == 0), len(lines))
    return inline, lines[start + 1:end]


def _items(lines: list[str]) -> list[str]:
    return [line for line in lines if line.strip() and not line.lstrip().startswith("#")]


def _child_keys(lines: list[str]) -> list[str]:
    """Keys (or list items) at the first indentation of a nested block."""
    items = _items(lines)
    col = _indent(items[0]) if items else 0
    return [m.group(1) for line in items if _indent(line) == col
            for m in [re.match(r"^\s*(?:-\s*)?['\"]?([\w-]+)", line)] if m]


def workflow_triggers(text: str) -> set[str]:
    inline, nested = _top_level_block(text.splitlines(), r"^['\"]?(?:on|true)['\"]?:")
    if inline:
        return set(re.findall(r"[\w-]+", inline))
    return set(_child_keys(nested))


def workflow_jobs(text: str) -> dict[str, list[str]]:
    _, nested = _top_level_block(text.splitlines(), r"^jobs:\s*$")
    items = _items(nested)
    col = _indent(items[0]) if items else 0
    jobs: dict[str, list[str]] = {}
    current = None
    for line in nested:
        key = re.match(r"^\s*([\w-]+):\s*$", line)
        if key and _indent(line) == col:
            current = key.group(1)
            jobs[current] = []
        elif current:
            jobs[current].append(line)
    return jobs


def _job_property(job: list[str], key: str) -> tuple[str, list[str]]:
    """Inline value and nested lines of a job-level key (not of a step)."""
    items = _items(job)
    col = _indent(items[0]) if items else 0
    for i, line in enumerate(job):
        if _indent(line) == col and re.match(rf"^\s*{key}:", line):
            return line.partition(":")[2].strip(), _block(job, i + 1, col)
    return "", []


def _runs_for_caller(text: str, inputs: set[str]) -> list[str]:
    """`run:` commands of a reusable workflow, without the jobs guarded by an input the caller does not pass."""
    cmds = []
    for job in workflow_jobs(text).values():
        guard = INPUT_GUARD_RE.fullmatch(_job_property(job, "if")[0])
        if guard and guard.group(1) not in inputs:
            continue
        cmds += workflow_runs("\n".join(job))
    return cmds


def _called_file(root: Path, call: re.Match) -> Path | None:
    repo = root if call.group("repo") is None else root.parent / call.group("repo")
    path = repo / call.group("path")
    return path if path.is_file() else None


def _calls(root: Path, text: str) -> tuple[list[dict], list[str]]:
    """Reusable workflows the jobs call: those read (file shown from the repos' folder) and those not found."""
    called, unresolved = [], []
    for job in workflow_jobs(text).values():
        uses = _job_property(job, "uses")[0].strip("'\"")
        call = CALL_RE.fullmatch(uses)
        if not call:
            continue
        path = _called_file(root, call)
        if path is None:
            unresolved.append(uses)
            continue
        shown = path.relative_to(root) if root in path.parents else path.relative_to(root.parent)
        inputs = set(_child_keys(_job_property(job, "with")[1]))
        called.append({"file": str(shown), "runs": _runs_for_caller(_read(path), inputs)})
    return called, unresolved


def ci_workflows(root: Path) -> list[dict]:
    out = []
    for wf in sorted((root / ".github" / "workflows").glob("*.y*ml")):
        text = _read(wf)
        called, unresolved = _calls(root, text)
        out.append({"file": str(wf.relative_to(root)), "runs": workflow_runs(text),
                    "uses": sorted(set(re.findall(r"uses:\s*([\w.-]+/[\w.-]+)", text))),
                    "reusable": workflow_triggers(text) == {"workflow_call"},
                    "called": called, "unresolved": unresolved})
    return out


def sibling_repos(root: Path) -> list[dict]:
    """Other git repos next to this one (same parent folder), and whether this developer already configured
    Ravend there — /ravend:init offers to start from a sibling's profile and to mark siblings as related."""
    out = []
    try:
        candidates = sorted(p for p in root.parent.iterdir() if p.is_dir() and p != root and (p / ".git").exists())
    except OSError:
        return out
    for path in candidates[:40]:
        pid = project_id(path)
        profile = load_json(ravend_home() / "projects" / pid / "profile.json")
        out.append({"path": str(path), "name": path.name, "project_id": pid, "has_profile": bool(profile),
                    "stacks": (profile or {}).get("stacks", [])})
    return out


def related_repos(root: Path, profile: dict) -> list[dict]:
    """profile.related_repos: [{"name": ..., "path": "../other-repo", "use": "..."}] — read-only references
    (shared libraries, contracts) that live in their own repositories. Paths relative to the repo root."""
    out = []
    for item in profile.get("related_repos") or []:
        item = {"path": item} if isinstance(item, str) else dict(item)
        if not item.get("path"):
            continue
        path = (root / Path(item["path"]).expanduser()).resolve()
        out.append({**item, "name": item.get("name") or path.name, "abs": str(path), "exists": path.is_dir()})
    return out


def ecosystem(root: Path, profile: dict | None) -> list[dict]:
    """The repositories a change here can affect or depend on: the ones cloned next to this one that belong to the
    same organization, plus the related ones. `relation` says what the profiles already know, from either side."""
    own_id, owner = project_id(root), organization(root)
    related = {r["abs"] for r in related_repos(root, profile or {}) if r["exists"]}
    neighbours = [str(Path(r["path"]).resolve()) for r in sibling_repos(root) if r["project_id"] != own_id]
    out = []
    for path in sorted({*related, *neighbours}, key=lambda p: Path(p).name):
        relation = _relation(own_id, owner, Path(path), related)
        if relation:
            out.append({"name": Path(path).name, "abs": path, "relation": relation})
    return out


def _relation(own_id: str, owner: str | None, repo: Path, related: set[str]) -> str | None:
    if str(repo) in related:
        return "used by this repository"
    if own_id in {project_id(Path(r["abs"])) for r in related_repos(repo, load_profile(repo) or {}) if r["exists"]}:
        return "uses this repository"
    if owner and organization(repo) == owner:
        return "organization"
    return None
