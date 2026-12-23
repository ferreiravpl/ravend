"""Identity of the project, where its local data lives, JSON/profile I/O, git helpers, locks and the
tree fingerprint (content hash of the working tree) that every state record is tied to."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows: no cross-process locks (native Windows is unsupported anyway)
    fcntl = None

PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_PROTECTED = [".env", ".env.local", ".env.*.local", "*.pem", "*.key", "*id_rsa*"]
# IDE settings the editor rewrites in the background: not part of the change, so they never move the fingerprint.
IDE_DIRS = (".idea", ".vscode")
SKIP_DIRS = {".git", "node_modules", "target", "build", "dist", ".gradle", *IDE_DIRS, "coverage", ".angular", ".next", "out"}


# --------------------------------------------------------------------------- paths & identity

def ravend_home() -> Path:
    # EVAL_RAVEND_HOME exists only for `claude plugin eval`, which lets cases set EVAL_* variables only.
    home = os.environ.get("RAVEND_HOME") or os.environ.get("EVAL_RAVEND_HOME") or Path.home() / ".ravend"
    return Path(home).expanduser().resolve()


def git(args: list[str], cwd: Path, env: dict | None = None) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def repo_root(cwd: Path) -> Path | None:
    top = git(["rev-parse", "--show-toplevel"], cwd)
    return Path(top) if top else None


def _slug(text: str) -> str:
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9._-]+", "-", text.lower())).strip("-.")


def _remote_path(root: Path) -> str:
    """origin as host/owner/repo, whatever the URL style; "" without a remote."""
    remote = git(["config", "--get", "remote.origin.url"], root) or ""
    path = re.sub(r"^[^@/]+@", "", re.sub(r"^[a-z+]+://", "", remote.strip()))
    return re.sub(r"\.git/?$", "", path).replace(":", "/")


def organization(root: Path) -> str | None:
    """Owner of the repository on its host. The host is left out: an ssh alias and the https URL differ in it."""
    parts = _remote_path(root).lower().split("/")
    return parts[1] if len(parts) > 2 and parts[0] else None


def project_id(root: Path) -> str:
    """Stable id shared by every clone/worktree of the same repo: derived from origin, else the git dir."""
    remote = _remote_path(root)
    if remote:
        return _slug(remote)
    common = git(["rev-parse", "--path-format=absolute", "--git-common-dir"], root) or str(root)
    base = Path(common).parent if common.endswith(".git") else Path(common)
    return f"{_slug(base.name)}-{hashlib.sha1(str(base).encode()).hexdigest()[:8]}"


def data_dir(root: Path) -> Path:
    return ravend_home() / "projects" / project_id(root)


def state_dir(root: Path) -> Path:
    """Gate/app state is per checkout: the main clone and each git worktree get their own, so parallel
    runs on different worktrees never overwrite each other's gate result. Specs/knowledge stay shared."""
    key = f"{_slug(root.name) or 'repo'}-{hashlib.sha1(str(root.resolve()).encode()).hexdigest()[:8]}"
    return data_dir(root) / "state" / key


@contextmanager
def file_lock(path: Path, blocking: bool = True, wait_msg: str = ""):
    """Exclusive cross-process lock. Yields True when held, False when non-blocking and busy."""
    if fcntl is None:
        yield True
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            if not blocking:
                yield False
                return
            if wait_msg:
                print(wait_msg, flush=True)
            fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield True
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def ensure_dirs(d: Path) -> None:
    for sub in ("knowledge", "specs", "runs", "state"):
        try:
            (d / sub).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass  # read-only home (sandbox/CI): commands that need to write will report it


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_profile(root: Path) -> dict | None:
    return load_json(data_dir(root) / "profile.json")


def base_branch(root: Path, profile: dict | None) -> str:
    """What the checked-out branch is compared with: its spec's base when it has one, else the project's."""
    return _spec_base(root, profile) or _project_base(root, profile)


def _project_base(root: Path, profile: dict | None) -> str:
    configured = ((profile or {}).get("git") or {}).get("base_branch")
    if configured:
        return configured
    head = git(["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], root)
    if head:
        return head
    for name in ("main", "master", "develop"):
        if git(["rev-parse", "--verify", "--quiet", name], root):
            return name
    return "HEAD"


# A spec stacked on another open spec (its branch started from that spec's branch, whose PR is not merged yet)
# is compared with that branch, so its gate, review and PR cover only its own commits. `base:` in the spec's
# frontmatter names the base by hand. When the parent spec is done, or its branch left origin after its PR,
# the base goes back to the project's.

def _active_specs(root: Path) -> list[dict]:
    specs = [_frontmatter(_read(path)) for path in (data_dir(root) / "specs").glob("*/spec.md")]
    return [fm for fm in specs if fm.get("branch") and fm.get("status") not in ("done", "abandoned")]


def _spec_base(root: Path, profile: dict | None) -> str | None:
    branch = git(["branch", "--show-current"], root)
    if not branch:
        return None
    specs = _active_specs(root)
    own = next((fm for fm in specs if fm["branch"] == branch), {})
    if own.get("base"):
        return own["base"]
    parents = [fm["branch"] for fm in specs if fm["branch"] != branch and _still_open(root, fm)]
    return _closest_parent(root, _project_base(root, profile), parents)


def _still_open(root: Path, spec: dict) -> bool:
    """The spec's branch exists here and, once its PR is open, still exists on origin (a merged PR deletes it)."""
    if not git(["rev-parse", "--verify", "--quiet", f"refs/heads/{spec['branch']}"], root):
        return False
    if spec.get("status") != "shipped" or not git(["config", "--get", "remote.origin.url"], root):
        return True
    return git(["rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{spec['branch']}"], root) is not None


def _closest_parent(root: Path, project_base: str, branches: list[str]) -> str | None:
    """The branch whose commits, beyond the project's base, this branch carries the most of."""
    best, best_count = None, 0
    beyond_base = [f"^{ref}" for ref in _base_refs(root, project_base)]
    for candidate in branches:
        shared = git(["merge-base", "HEAD", candidate], root)
        count = int(git(["rev-list", "--count", shared, *beyond_base], root) or 0) if shared else 0
        if count > best_count:
            best, best_count = candidate, count
    return best


# --------------------------------------------------------------------------- changes & fingerprint

def _base_refs(root: Path, base: str) -> list[str]:
    """The base branch and its copy on origin, whichever exist here: either one may be behind the other."""
    candidates = [base] if base.startswith("origin/") else [base, f"origin/{base}"]
    return [ref for ref in candidates if git(["rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"], root)]


def change_start(root: Path, base: str) -> str | None:
    """Where the branch's own change starts: its merge base with the base branch or with the base's copy on origin,
    whichever is newer. Merging origin/<base> without updating the local <base> then leaves the change as it was."""
    refs = _base_refs(root, base)
    return git(["merge-base", "HEAD", *refs], root) if refs else None


def changed_files(root: Path, scope: str, profile: dict | None, since: str | None = None) -> list[str]:
    """Files changed in the working tree, plus the branch's commits (scope "branch") or everything since a
    recorded tree (`since`, committed or not)."""
    files: set[str] = set()
    has_head = git(["rev-parse", "--verify", "--quiet", "HEAD"], root) is not None
    if has_head:
        files.update((git(["diff", "--name-only", "HEAD"], root) or "").splitlines())
    files.update((git(["diff", "--name-only", "--cached"], root) or "").splitlines())
    files.update((git(["ls-files", "--others", "--exclude-standard"], root) or "").splitlines())
    if since:
        files.update((git(["diff", "--name-only", since], root) or "").splitlines())
    if scope == "branch" and has_head:
        mb = change_start(root, base_branch(root, profile))
        if mb:
            files.update((git(["diff", "--name-only", mb, "HEAD"], root) or "").splitlines())
    return sorted(f for f in files if f and not _is_ide_file(f))


def _is_ide_file(path: str) -> bool:
    return any(part in IDE_DIRS for part in Path(path).parts)


def tree_fingerprint(root: Path) -> str | None:
    """Hash of the full working tree content (tracked + untracked, honoring .gitignore, without IDE settings).
    Identical content gives the same id whether it is committed or not."""
    index = git(["rev-parse", "--path-format=absolute", "--git-path", "index"], root)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_index = Path(tmp) / "index"
            if index and Path(index).exists():
                # copy2 keeps the mtime: git compares it with each file's to spot an edit made in the same second
                shutil.copy2(index, tmp_index)
            env = {**os.environ, "GIT_INDEX_FILE": str(tmp_index)}
            if git(["add", "-A", "--", ".", *(f":(exclude,glob)**/{d}/**" for d in IDE_DIRS)], root, env=env) is None:
                return None
            return git(["write-tree"], root, env=env)
    except OSError:  # no writable temp dir (sandboxes): the state machine treats "unknown" as "changed"
        return None


def diff_fingerprint(root: Path, profile: dict | None) -> str | None:
    """Hash of the change itself: the working tree against the merge base with the base branch, without blob ids
    and line numbers. Bringing the base branch in (merge or rebase) keeps it when the change's hunks are the same.
    None when there is no change to name: on the base branch itself, or nothing differs from it."""
    base = base_branch(root, profile)
    if git(["branch", "--show-current"], root) == base:
        return None
    tree = tree_fingerprint(root)
    start = change_start(root, base)
    patch = git(["diff", "--no-color", "--no-ext-diff", start, tree], root) if tree and start else None
    if not patch:
        return None
    lines = (re.sub(r"^@@ [^@]* @@", "@@", line) for line in patch.splitlines() if not line.startswith("index "))
    return hashlib.sha1("\n".join(lines).encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- small readers

def _read(p: Path, limit: int = 200_000) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _frontmatter(text: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out
