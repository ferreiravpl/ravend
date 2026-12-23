"""Unit tests for scripts/ravend.py (stdlib unittest). Run: python3 -m unittest discover -s tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import ravend_lib as ravend  # noqa: E402

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ravend.py"

# The suite never reaches the network: the update check reads from here (nothing is published there).
os.environ["RAVEND_UPDATE_URL"] = "file:///nonexistent/ravend-published"


def sh(cmd, cwd, **env):
    return subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True, env={**os.environ, **env})


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home = base / "home"
        self.repo = base / "repo"
        (self.repo / "src").mkdir(parents=True)
        (self.repo / "test").mkdir()
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b;\n")
        (self.repo / "test" / "sum.test.js").write_text(
            "import { test } from 'node:test'; import assert from 'node:assert/strict';\n"
            "import { sum } from '../src/sum.js';\ntest('sum', () => assert.equal(sum(2, 2), 4));\n")
        (self.repo / "package.json").write_text('{"name":"demo","type":"module"}')
        sh("git init -q -b main && git -c user.email=t@t -c user.name=t add -A && "
           "git -c user.email=t@t -c user.name=t commit -qm init", self.repo)
        os.environ["RAVEND_HOME"] = str(self.home)
        self.data = ravend.data_dir(self.repo)
        ravend.save_json(self.data / "profile.json", {
            "version": 1, "stacks": ["node"], "protected_paths": [".env"],
            "gate": {"fast": [{"name": "tests", "run": "node --test", "when": ["src/*", "test/*"]}],
                     "full": [{"name": "tests", "run": "node --test"}]}})

    def tearDown(self):
        os.environ.pop("RAVEND_HOME", None)
        self.tmp.cleanup()

    def run_cli(self, *args, stdin=None, **env):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.repo, input=stdin, capture_output=True,
                              text=True, env={**os.environ, **env})

    def hook(self, event, **payload):
        payload.setdefault("cwd", str(self.repo))
        payload.setdefault("session_id", "s1")
        return self.run_cli("hook", event, stdin=json.dumps(payload))


class Identity(unittest.TestCase):
    def test_project_id_from_remote_is_stable_across_url_styles(self):
        with tempfile.TemporaryDirectory() as tmp:
            sh("git init -q && git remote add origin git@github.com:Org/Repo.git", tmp)
            ssh = ravend.project_id(Path(tmp))
            sh("git remote set-url origin https://github.com/Org/Repo.git", tmp)
            self.assertEqual(ssh, ravend.project_id(Path(tmp)))
            self.assertEqual(ssh, "github.com-org-repo")


class Placeholders(unittest.TestCase):
    def test_java_tests_maps_main_and_test_files(self):
        files = ["svc/src/main/java/a/OrderService.java", "svc/src/test/java/a/PriceTest.java", "README.md"]
        self.assertEqual(ravend._java_tests(files), "OrderService*Test,PriceTest")

    def test_java_tests_boot_the_app_once_when_main_code_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests = root / "svc" / "src" / "test" / "java" / "a"
            tests.mkdir(parents=True)
            (tests / "OrderApiTest.java").write_text("@QuarkusTest\nclass OrderApiTest {\n" + "  // many cases\n" * 50 + "}\n")
            (tests / "AppBootTest.java").write_text("@QuarkusTest\nclass AppBootTest {}\n")
            (tests / "PriceTest.java").write_text("class PriceTest {}\n")
            main = ["svc/src/main/java/a/NewBean.java"]
            self.assertEqual(ravend._java_tests(main, root), "NewBean*Test,AppBootTest")
            self.assertEqual(ravend._java_tests(["svc/src/test/java/a/PriceTest.java"], root), "PriceTest")

    def test_gradle_tests_expands_one_flag_per_pattern(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for f in ("src/main/java/A.java", "src/test/java/BTest.java"):
                (root / f).parent.mkdir(parents=True, exist_ok=True)
                (root / f).write_text("x")
            step = {"run": "./gradlew test {gradle_tests}"}
            cmd, _ = ravend.resolve_step(step, root, ["src/main/java/A.java", "src/test/java/BTest.java"], "main")
            self.assertEqual(cmd, "./gradlew test --tests 'A*Test' --tests BTest")
            cmd, _ = ravend.resolve_step(step, root, [], "main")
            self.assertIsNone(cmd)  # nothing changed -> skipped

    def test_files_are_relative_to_step_cwd_and_skip_when_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "web" / "src").mkdir(parents=True)
            (root / "web" / "src" / "a.ts").write_text("x")
            step = {"run": "eslint {files}", "cwd": "web", "when": ["web/*"]}
            cmd, _ = ravend.resolve_step(step, root, ["web/src/a.ts", "api/X.java"], "main")
            self.assertEqual(cmd, "eslint src/a.ts")
            cmd, why = ravend.resolve_step(step, root, ["api/X.java"], "main")
            self.assertIsNone(cmd)
            self.assertIn("when", why)


class Gate(RepoCase):
    def test_fast_gate_skips_when_nothing_changed_and_fails_on_broken_code(self):
        self.assertEqual(self.run_cli("gate", "fast").returncode, 0)
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        res = self.run_cli("gate", "fast")
        self.assertEqual(res.returncode, 1)
        self.assertIn("RAVEND_GATE FAST: FAIL", res.stdout)
        self.assertIn("full log:", res.stdout)

    def test_missing_profile_returns_2(self):
        (self.data / "profile.json").unlink()
        self.assertEqual(self.run_cli("gate", "fast").returncode, 2)


class TreeFingerprint(RepoCase):
    def test_a_same_size_edit_in_the_second_of_the_commit_is_seen(self):
        """git trusts size and mtime unless the entry is as recent as the index file: the edit here keeps both, as
        two writes in one second do, and the index is read in a later second."""
        source, index = self.repo / "src" / "sum.js", self.repo / ".git" / "index"
        now = int(time.time()) - 5
        os.utime(source, (now, now))
        sh("git add -A", self.repo)
        os.utime(index, (now, now))
        committed = sh("git rev-parse HEAD^{tree}", self.repo).stdout.strip()
        source.write_text(source.read_text().replace("a + b", "a - b"))
        os.utime(source, (now, now))
        self.assertNotEqual(ravend.tree_fingerprint(self.repo), committed)


class IdeFiles(RepoCase):
    def test_ide_settings_change_neither_the_fingerprint_nor_the_changed_files(self):
        before = ravend.tree_fingerprint(self.repo)
        for f in (".idea/workspace.xml", ".vscode/settings.json", "svc/.idea/misc.xml"):
            (self.repo / f).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / f).write_text("<project/>")
        self.assertEqual(ravend.tree_fingerprint(self.repo), before)
        self.assertEqual(ravend.changed_files(self.repo, "worktree", None), [])
        (self.repo / "src" / "new.js").write_text("export const x = 1;\n")
        self.assertNotEqual(ravend.tree_fingerprint(self.repo), before)
        self.assertEqual(ravend.changed_files(self.repo, "worktree", None), ["src/new.js"])


class Hooks(RepoCase):
    def test_stop_is_noop_when_not_armed(self):
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        self.assertEqual(self.hook("stop").stdout.strip(), "")

    def test_stop_blocks_on_red_then_allows_after_fix_and_commit(self):
        self.run_cli("arm", RAVEND_SESSION_ID="s1")
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        out = json.loads(self.hook("stop").stdout)
        self.assertEqual(out["decision"], "block")
        self.assertEqual(self.hook("stop", session_id="other").stdout.strip(), "")
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b;\n// changed\n")
        self.assertEqual(self.hook("stop").stdout.strip(), "")
        sh("git -c user.email=t@t -c user.name=t commit -qam fix", self.repo)
        state = json.loads((ravend.state_dir(self.repo) / "green.json").read_text())
        self.assertEqual(state["fast"], ravend.tree_fingerprint(self.repo))  # same tree after commit

    def test_stop_gives_up_after_max_blocks(self):
        self.run_cli("arm", RAVEND_SESSION_ID="s1")
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        decisions = [json.loads(self.hook("stop").stdout).get("decision") for _ in range(4)]
        self.assertEqual(decisions, ["block", "block", "block", None])

    def test_pre_edit_denies_protected_paths_only(self):
        denied = json.loads(self.hook("pre-edit", tool_input={"file_path": str(self.repo / ".env")}).stdout)
        self.assertEqual(denied["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.hook("pre-edit", tool_input={"file_path": str(self.repo / "src/a.js")}).stdout, "")

    def test_session_start_injects_context_and_env(self):
        env_file = Path(self.tmp.name) / "env"
        res = self.run_cli("hook", "session-start", stdin=json.dumps({"cwd": str(self.repo), "session_id": "s9"}),
                           CLAUDE_ENV_FILE=str(env_file))
        self.assertIn("local data dir (never committed)", res.stdout)
        self.assertIn("Brazilian Portuguese (pt-BR)", res.stdout)
        self.assertIn("follows the repository's written rules", res.stdout)
        self.assertIn(f"Ravend CLI: `python3 {ravend.PLUGIN_ROOT}/scripts/ravend.py`", res.stdout)
        self.assertIn("RAVEND_SESSION_ID=s9", env_file.read_text())

    def test_hooks_are_silent_outside_ravend_projects(self):
        with tempfile.TemporaryDirectory() as other:
            sh("git init -q", other)
            for event in ("session-start", "pre-edit", "post-edit", "stop"):
                res = self.run_cli("hook", event, stdin=json.dumps({"cwd": other, "session_id": "s1"}))
                self.assertEqual((res.returncode, res.stdout.strip()), (0, ""), event)


class Integrations(RepoCase):
    def test_tool_prefix_matches_claude_code_naming(self):
        self.assertEqual(ravend.mcp_tool_prefix("claude.ai Atlassian"), "mcp__claude_ai_Atlassian")
        self.assertEqual(ravend.mcp_tool_prefix("plugin:context7:context7"), "mcp__plugin_context7_context7")
        self.assertEqual(ravend.mcp_tool_prefix("my-db"), "mcp__my-db")

    def test_list_line_parsing_never_keeps_secrets(self):
        row = ravend._list_line("pg: npx -y @org/postgres-mcp --password hunter2 postgres://u:p@h/db - ✔ Connected")
        self.assertEqual((row["name"], row["status"]), ("pg", "Connected"))
        self.assertNotIn("hunter2", json.dumps(row))
        self.assertNotIn("u:p", json.dumps(row))
        row = ravend._list_line("db: npx postgres://admin:pw@db.local/mcp @x/db-mcp - ✔ Connected")
        self.assertEqual(row["hint"], "npx @x/db-mcp")
        row = ravend._list_line("claude.ai Atlassian: https://mcp.atlassian.com/v1/sse?token=abc - ✗ Failed to connect")
        self.assertEqual((row["hint"], row["status"]), ("mcp.atlassian.com", "Failed to connect"))
        self.assertIsNone(ravend._list_line("Checking MCP server health…"))

    def test_discovers_user_local_and_project_servers_without_secrets(self):
        cfg = Path(self.tmp.name) / "cfg"
        ravend.save_json(cfg / ".claude.json", {
            "mcpServers": {"github": {"type": "http", "url": "https://api.githubcopilot.com/mcp/",
                                      "headers": {"Authorization": "Bearer SECRET"}}},
            "projects": {str(self.repo): {"mcpServers": {"pw": {"command": "npx", "args": ["@playwright/mcp@1"],
                                                                "env": {"TOKEN": "SECRET"}}}}}})
        ravend.save_json(self.repo / ".mcp.json", {"mcpServers": {"serena": {"command": "uvx", "args": ["serena-mcp"]}}})
        os.environ["CLAUDE_CONFIG_DIR"] = str(cfg)
        try:
            rows = {r["name"]: r for r in ravend.mcp_servers(self.repo, probe=False)}
        finally:
            os.environ.pop("CLAUDE_CONFIG_DIR")
        self.assertEqual({n: r["source"] for n, r in rows.items()},
                         {"github": "user", "pw": "local", "serena": "project"})
        self.assertEqual(rows["pw"]["hint"], "npx @playwright/mcp@1")
        self.assertNotIn("SECRET", json.dumps(rows))

    def test_integrations_are_filtered_by_stage_and_injected_at_session_start(self):
        profile = json.loads((self.data / "profile.json").read_text())
        profile["integrations"] = {"issues": ["claude.ai Atlassian"], "browser": ["playwright"], "empty": []}
        ravend.save_json(self.data / "profile.json", profile)
        self.assertEqual(list(ravend.integrations(profile, "spec")), ["issues"])
        self.assertEqual(ravend.integration_tools(profile, "verify"), ["mcp__playwright"])
        self.assertNotIn("empty", ravend.integrations(profile))
        out = self.hook("session-start").stdout
        self.assertIn("issues→claude.ai Atlassian [spec]", out)
        project = json.loads(self.run_cli("project").stdout)
        self.assertEqual(project["integrations"]["browser"]["tools"], ["mcp__playwright"])


class Checkouts(RepoCase):
    def test_worktrees_keep_separate_gate_state(self):
        wt = Path(self.tmp.name) / "repo-wt"
        sh(f"git worktree add -q -b feat/x {wt}", self.repo)
        self.assertEqual(ravend.data_dir(wt), self.data)  # specs/knowledge shared
        self.assertNotEqual(ravend.state_dir(wt), ravend.state_dir(self.repo))
        (wt / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        self.assertEqual(subprocess.run([sys.executable, str(SCRIPT), "gate", "full"], cwd=wt, capture_output=True,
                                        env=os.environ.copy()).returncode, 1)
        self.assertEqual(self.run_cli("gate", "full").returncode, 0)
        self.assertEqual(json.loads((ravend.state_dir(wt) / "last-gate-full.json").read_text())["status"], "FAIL")
        self.assertEqual(json.loads((ravend.state_dir(self.repo) / "last-gate-full.json").read_text())["status"], "PASS")

    def test_non_blocking_lock_reports_busy(self):
        lock = Path(self.tmp.name) / "x.lock"
        with ravend.file_lock(lock, blocking=False) as first:
            with ravend.file_lock(lock, blocking=False) as second:
                self.assertEqual((first, second), (True, ravend.fcntl is None))


class TerminalCommand(RepoCase):
    def test_install_cli_finds_installed_plugin_and_forwards(self):
        cfg, bindir = Path(self.tmp.name) / "cfg", Path(self.tmp.name) / "bin"
        ravend.save_json(cfg / "plugins" / "installed_plugins.json", {"version": 2, "plugins": {
            "ravend@ravend": [{"scope": "user", "installPath": str(SCRIPT.parent.parent)}]}})
        self.assertEqual(self.run_cli("install-cli", "--dir", str(bindir)).returncode, 0)
        env = {"CLAUDE_CONFIG_DIR": str(cfg)}
        res = subprocess.run([str(bindir / "ravend"), "status"], cwd=self.repo, capture_output=True, text=True,
                             env={**os.environ, **env})
        self.assertIn("perfil sim", res.stdout)
        res = subprocess.run([str(bindir / "ravend"), "auto", "--help"], cwd=self.repo, capture_output=True, text=True,
                             env={**os.environ, **env})
        self.assertIn("usage: ravend auto", res.stdout)


SPEC = """---
slug: s
title: Coupon
tier: {tier}
status: {status}
branch: feat/s
---
# Coupon

## Tasks
- [ ] T1: first — files: src/sum.js — proves: AC1 — deps: none
- [ ] T2: second — files: src/sum.js — proves: AC1 — deps: T1

## Log
"""


class FlowBase(RepoCase):
    def write_spec(self, tier="small", status="approved"):
        path = ravend.spec_file(self.data, "s")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SPEC.format(tier=tier, status=status))
        return path

    def nxt(self):
        return ravend.next_action(self.repo, "s")


class AddedComments(FlowBase):
    def test_lists_each_comment_block_the_change_adds_with_where_it_starts(self):
        (self.repo / "src" / "Order.java").write_text("class Order {\n    // kept from before\n}\n")
        sh("git -c user.email=t@t -c user.name=t add -A && git -c user.email=t@t -c user.name=t commit -qm base", self.repo)
        (self.repo / "src" / "Order.java").write_text(
            "class Order {\n    // kept from before\n\n    /**\n     * Total of the order.\n     */\n"
            "    long total() { return 1; }\n    String site = \"http://x\"; // trailing code comment is code\n}\n")
        (self.repo / "tool.py").write_text("#!/usr/bin/env python3\n# The vendor API rounds half up.\nx = 1\n")
        (self.repo / "V2.sql").write_text("-- Keeps the old column for the previous app version.\nselect 1;\n")
        (self.repo / "README.md").write_text("# Title\n")
        sh("git add -A", self.repo)
        found = ravend.added_comments(self.repo, "HEAD")
        self.assertEqual(found, [
            {"file": "V2.sql", "line": 1, "text": "-- Keeps the old column for the previous app version."},
            {"file": "src/Order.java", "line": 4, "text": "/** * Total of the order. */"},
            {"file": "tool.py", "line": 2, "text": "# The vendor API rounds half up."}])

    def test_review_comments_writes_the_list_for_the_reviewer(self):
        self.write_spec()
        (self.repo / "src" / "sum.js").write_text("// Adds two numbers.\nexport const sum = (a, b) => a + b;\n")
        res = self.run_cli("review", "comments", "s")
        report = (self.data / "specs" / "s" / "comments.md").read_text()
        self.assertIn("1 comentário", res.stdout)
        self.assertIn("`src/sum.js:1` — // Adds two numbers.", report)


class Flow(FlowBase):
    def test_no_spec_points_to_start_and_one_spec_is_picked_automatically(self):
        self.assertEqual(ravend.next_action(self.repo)["action"], "start")
        self.write_spec()
        self.assertEqual(ravend.next_action(self.repo)["slug"], "s")

    def test_large_draft_waits_for_approval_and_blocking_questions_win(self):
        path = self.write_spec(tier="large", status="draft")
        self.assertEqual(self.nxt()["action"], "approve")
        path.write_text(path.read_text() + "\n## Open questions\n- BLOCKING: which currency?\n")
        info = self.nxt()
        self.assertEqual((info["action"], info["questions"]), ("answer", ["BLOCKING: which currency?"]))
        self.assertEqual(self.run_cli("spec", "approve", "s").returncode, 0)
        self.assertEqual(self.nxt()["action"], "build")

    def test_full_cycle_build_verify_fix_review_ship(self):
        self.write_spec()
        self.assertEqual((self.nxt()["action"], self.nxt()["task"]), ("build", "T1"))
        self.assertEqual(self.run_cli("task", "done", "s", "t1").returncode, 0)
        self.assertEqual(self.nxt()["task"], "T2")
        self.assertEqual(self.run_cli("task", "done", "s", "T9").returncode, 2)  # unknown task
        self.run_cli("task", "done", "s", "T2")
        self.assertIn("in-progress", ravend.spec_file(self.data, "s").read_text())
        self.assertEqual(self.nxt()["action"], "verify")
        # recording without a gate on this exact code is refused
        self.assertEqual(self.run_cli("verify", "record", "s").returncode, 2)
        self.run_cli("gate", "full")
        self.assertEqual(self.run_cli("verify", "record", "s", "--uncovered", "AC1: no test").returncode, 0)
        info = self.nxt()
        self.assertEqual((info["action"], info["fix"]), ("fix", "verify"))
        (self.repo / "test" / "more.test.js").write_text("import { test } from 'node:test'; test('x', () => {});\n")
        self.assertEqual(self.nxt()["action"], "verify")  # code changed after the record
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.assertEqual(self.nxt()["action"], "review")
        review = {"verdict": "APPROVED", "findings": [{"severity": "P1", "file": "src/sum.js", "line": 1,
                                                       "title": "overflow", "scenario": "big numbers"}]}
        res = self.run_cli("review", "record", "s", stdin=json.dumps(review))
        self.assertIn("CHANGES_REQUESTED", res.stdout)  # a P1 can never be APPROVED
        self.assertIn("overflow", (self.data / "specs" / "s" / "review-1.md").read_text())
        self.assertEqual((self.nxt()["action"], self.nxt()["fix"]), ("fix", "review"))
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // fixed\n")
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.run_cli("review", "record", "s", stdin='{"verdict": "APPROVED", "findings": []}')
        self.assertEqual(self.nxt()["action"], "ship")
        self.run_cli("spec", "done", "s", "--pr", "https://example.com/pr/9")
        info = self.nxt()
        self.assertEqual(info["action"], "done")
        self.assertIn("pr/9", info["message"])

    def test_review_file_inside_the_repo_is_refused(self):
        self.write_spec()
        (self.repo / "review.json").write_text('{"findings": []}')
        res = self.run_cli("review", "record", "s", "--file", str(self.repo / "review.json"))
        self.assertEqual(res.returncode, 2)
        self.assertIn("pasta de dados", res.stderr)
        outside = Path(self.tmp.name) / "review.json"
        outside.write_text('{"findings": []}')
        self.assertEqual(self.run_cli("review", "record", "s", "--file", str(outside)).returncode, 0)
        self.assertEqual(ravend.spec_state(self.data, "s")["reviews"][0]["raw"], {"findings": []})

    def test_review_file_in_a_data_dir_inside_the_repo_is_accepted(self):
        os.environ["RAVEND_HOME"] = str(self.repo / ".ravend-home")  # as in the evals: data dir inside the repo
        (self.repo / ".git" / "info" / "exclude").write_text(".ravend-home/\n")
        self.data = ravend.data_dir(self.repo)
        ravend.save_json(self.data / "profile.json", {"version": 1, "gate": {"fast": [], "full": []}})
        review_input = self.write_spec().parent / "review-input.json"
        review_input.write_text('{"findings": []}')
        res = self.run_cli("review", "record", "s", "--file", str(review_input))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(ravend.spec_state(self.data, "s")["reviews"]), 1)

    def test_repeated_review_findings_escalate_to_human(self):
        self.write_spec()
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        bad = json.dumps({"findings": [{"severity": "P0", "file": "a.js", "title": "same bug"}]})
        for i in range(2):
            (self.repo / "src" / "sum.js").write_text(f"export const sum = (a, b) => a + b; // try {i}\n")
            self.run_cli("gate", "full")
            self.run_cli("verify", "record", "s")
            self.run_cli("review", "record", "s", stdin=bad)
        info = self.nxt()
        self.assertEqual(info["action"], "human")
        self.assertEqual(info["blocking"], ["a.js — same bug"])

    def verified_and_reviewed(self, review):
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.run_cli("review", "record", "s", stdin=json.dumps(review))

    def light_gate(self):
        since = self.nxt()["since"][ravend.project_id(self.repo)]
        return self.run_cli("gate", "fast", "--since", since)

    def test_a_small_fix_needs_only_the_fast_gate_and_a_self_check(self):
        self.write_spec()
        self.verified_and_reviewed({"findings": [{"severity": "P1", "file": "src/sum.js", "title": "restating comment"}],
                                    "lenses": ["security"]})
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // kept\n")
        subprocess.run(["git", "commit", "-qam", "fix"], cwd=self.repo, check=True)
        self.run_cli("gate", "fast")  # committed: the worktree has nothing to gate, so it proves nothing
        info = self.nxt()
        self.assertEqual((info["action"], info.get("light")), ("verify", True))
        res = self.light_gate()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("1 changed file(s)", res.stdout)
        info = self.nxt()
        self.assertEqual((info["action"], info.get("self_check")), ("review", True))
        self.assertEqual(info["since"], ravend.record_fingerprints(ravend.spec_state(self.data, "s")["reviews"][0],
                                                                    ravend.project_id(self.repo)))
        res = self.run_cli("review", "record", "s", stdin='{"self": true, "findings": []}')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.nxt()["action"], "ship")
        second = ravend.spec_state(self.data, "s")["reviews"][-1]
        self.assertEqual((second["self"], second["lenses"]), (True, ["security"]))
        self.assertIn("conferência do orquestrador", (self.data / "specs" / "s" / "review-2.md").read_text())

    def test_a_review_holds_for_the_code_handed_to_the_reviewer_when_fixed_before_it_is_recorded(self):
        self.write_spec()
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.run_cli("review", "comments", "s")
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // kept\n")
        review = {"findings": [{"severity": "P1", "file": "src/sum.js", "title": "restating comment"}]}
        res = self.run_cli("review", "record", "s", stdin=json.dumps(review))
        self.assertIn("CHANGES_REQUESTED", res.stdout)
        self.assertIn("o código mudou depois", res.stdout)
        self.assertEqual((self.nxt()["action"], self.nxt().get("light")), ("verify", True))
        self.light_gate()
        self.assertEqual((self.nxt()["action"], self.nxt().get("self_check")), ("review", True))

    def test_a_handed_over_code_older_than_the_last_verify_is_not_the_reviewed_code(self):
        self.write_spec()
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.run_cli("review", "comments", "s")
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // kept\n")
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        res = self.run_cli("review", "record", "s", stdin='{"findings": []}')
        self.assertNotIn("o código mudou depois", res.stdout)
        self.assertEqual(self.nxt()["action"], "ship")

    def test_a_red_fast_gate_on_a_small_fix_is_a_fix_round(self):
        self.write_spec()
        self.verified_and_reviewed({"findings": []})
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        self.light_gate()
        info = self.nxt()
        self.assertEqual((info["action"], info["fix"], info["problem"]), ("fix", "verify", "gate fast vermelho"))

    def test_a_big_change_or_a_p0_fix_still_needs_the_full_gate_and_a_reviewer(self):
        self.write_spec()
        self.verified_and_reviewed({"findings": [{"severity": "P0", "file": "src/sum.js", "title": "wrong sum"}]})
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // checked\n")
        self.assertFalse(self.nxt().get("light"))  # one line, but it fixes a P0
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.assertFalse(self.nxt().get("self_check"))
        res = self.run_cli("review", "record", "s", stdin='{"self": true, "findings": []}')
        self.assertEqual(res.returncode, 2)
        self.assertIn("reviewer", res.stderr)
        self.run_cli("review", "record", "s", stdin='{"findings": []}')
        (self.repo / "src" / "more.js").write_text("".join(f"export const n{i} = {i};\n" for i in range(31)))
        info = self.nxt()
        self.assertEqual(info["action"], "verify")
        self.assertFalse(info.get("light"))

    def test_small_fixes_add_up_against_the_last_full_records(self):
        self.write_spec()
        self.verified_and_reviewed({"findings": []})
        for step in range(2):
            (self.repo / "src" / f"part{step}.js").write_text("".join(f"export const p{i} = {i};\n" for i in range(20)))
            if self.nxt().get("light"):
                self.light_gate()
            if self.nxt()["action"] == "review":
                self.run_cli("review", "record", "s", stdin='{"self": true, "findings": []}')
        info = self.nxt()  # 40 lines since the full verify: the second step is not small any more
        self.assertEqual(info["action"], "verify")
        self.assertFalse(info.get("light"))

    def test_two_active_specs_need_a_choice_unless_the_branch_tells(self):
        self.write_spec()
        other = ravend.spec_file(self.data, "other")
        other.parent.mkdir(parents=True)
        other.write_text(SPEC.format(tier="small", status="approved").replace("feat/s", "feat/other"))
        self.assertEqual(ravend.next_action(self.repo)["action"], "choose")
        sh("git switch -q -c feat/other", self.repo)
        self.assertEqual(ravend.next_action(self.repo)["slug"], "other")

    def test_next_task_respects_deps(self):
        path = self.write_spec()
        path.write_text(path.read_text().replace("first — files: src/sum.js — proves: AC1 — deps: none",
                                                 "first — files: src/sum.js — proves: AC1 — deps: T2")
                        .replace("second — files: src/sum.js — proves: AC1 — deps: T1",
                                 "second — files: src/sum.js — proves: AC1 — deps: none"))
        self.assertEqual(self.nxt()["task"], "T2")

    def test_legacy_records_still_count_for_the_origin(self):
        path = self.write_spec()
        path.write_text(path.read_text().replace("- [ ]", "- [x]"))
        ravend.save_json(self.data / "specs" / "s" / "state.json", {"verify": [
            {"fingerprint": ravend.tree_fingerprint(self.repo), "gate": "PASS", "uncovered": []}]})
        self.assertEqual(self.nxt()["action"], "review")


class App(RepoCase):
    def test_app_running_from_another_checkout_blocks_a_second_start(self):
        sleeper = subprocess.Popen(["sleep", "30"])
        try:
            ravend.save_json(self.data / "state" / "other-checkout" / "app.json", {"api": sleeper.pid})
            ok, msg = ravend.app_start(self.repo, {"app": {"name": "api", "start": "true"}})
            self.assertFalse(ok)
            self.assertIn("other-checkout", msg)
        finally:
            sleeper.kill()
            sleeper.wait()
        self.assertIsNone(ravend.app_owner(self.repo))  # dead pids do not block


class UpdateNotice(RepoCase):
    def publish(self, version, changelog=""):
        published = Path(self.tmp.name) / "published"
        (published / ".claude-plugin").mkdir(parents=True, exist_ok=True)
        (published / ".claude-plugin" / "plugin.json").write_text(json.dumps({"version": version}))
        (published / "CHANGELOG.md").write_text(changelog)
        return {"RAVEND_UPDATE_URL": published.as_uri()}

    def session_start(self, **env):
        return self.run_cli("hook", "session-start", stdin=json.dumps({"cwd": str(self.repo)}), **env)

    def test_newer_published_version_is_announced_with_its_changes(self):
        env = self.publish("99.0.0", "# Changelog\n## 99.0.0\n- big change\n- another one\n## 0.0.1\n- ancient\n")
        res = self.session_start(**env)
        self.assertEqual(res.returncode, 0)
        self.assertIn("update available", res.stdout)
        self.assertIn("99.0.0 — big change", res.stdout)
        self.assertIn("99.0.0 — another one", res.stdout)
        self.assertNotIn("ancient", res.stdout)
        self.assertIn(ravend.UPDATE_COMMAND, res.stdout)

    def test_installed_version_already_published_is_silent(self):
        env = self.publish(ravend.diagnostics._plugin_version(), "## 0.0.1\n- ancient\n")
        self.assertNotIn("update available", self.session_start(**env).stdout)

    def test_unreachable_source_never_breaks_the_session(self):
        res = self.session_start()
        self.assertEqual(res.returncode, 0)
        self.assertNotIn("update available", res.stdout)
        self.assertIn("local data dir", res.stdout)

    def test_published_release_is_cached_between_sessions(self):
        self.assertIn("update available", self.session_start(**self.publish("99.0.0")).stdout)
        self.assertIn("update available", self.session_start(**self.publish(ravend.diagnostics._plugin_version())).stdout)

    def test_doctor_warns_about_the_update(self):
        res = self.run_cli("doctor", **self.publish("99.0.0", "## 99.0.0\n- big change\n"))
        self.assertIn("atualização: instalada", res.stdout)
        self.assertIn("99.0.0 — big change", res.stdout)

    def test_changelog_has_lines_for_the_current_version(self):
        root = Path(__file__).resolve().parent.parent
        version = json.loads((root / ".claude-plugin" / "plugin.json").read_text())["version"]
        lines = ravend.changes_since((root / "CHANGELOG.md").read_text(), "0.0.0", version)
        self.assertTrue(any(line.startswith(version + " — ") for line in lines),
                        f"CHANGELOG.md needs a `## {version}` section with at least one `- ` line")


class Doctor(RepoCase):
    NATIVE_POM = "<project><dependency>io.quarkus</dependency><profiles><profile><id>native</id></profile></profiles></project>"

    def test_doctor_warns_when_nothing_builds_the_native_image_of_a_module_that_ships_it(self):
        (self.repo / "svc").mkdir()
        (self.repo / "svc" / "pom.xml").write_text(self.NATIVE_POM)
        profile = json.loads((self.data / "profile.json").read_text())
        profile["gate"]["full"] = [{"name": "verify", "run": "./mvnw -B verify", "cwd": "svc"}]
        self.assertEqual(ravend.native_gap(self.repo, profile), ["-Pnative em svc"])
        ravend.save_json(self.data / "profile.json", profile)
        self.assertIn("native", self.run_cli("doctor", "--no-probe").stdout)
        profile["gate"]["full"].append({"name": "native", "run": "./mvnw -B verify -Pnative", "cwd": "svc"})
        self.assertEqual(ravend.native_gap(self.repo, profile), [])

    def test_a_native_profile_is_found_by_what_it_turns_on_whatever_its_id(self):
        (self.repo / "pom.xml").write_text(
            "<project><dependency>io.quarkus</dependency><profiles>"
            "<profile><id>coverage</id><properties><jacoco>true</jacoco></properties></profile>"
            "<profile><id>image-it</id><properties><quarkus.native.enabled>true</quarkus.native.enabled>"
            "</properties></profile></profiles></project>")
        profile = {"gate": {"full": [{"name": "verify", "run": "./mvnw -B verify -Pcoverage"}]}}
        self.assertEqual(ravend.native_gap(self.repo, profile), ["-Pimage-it em ."])
        profile["gate"]["full"].append({"name": "native", "run": "./mvnw -B verify -Pimage-it"})
        self.assertEqual(ravend.native_gap(self.repo, profile), [])

    def test_a_ci_native_build_closes_the_native_gap(self):
        (self.repo / "pom.xml").write_text(self.NATIVE_POM)
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        (self.repo / ".github" / "workflows" / "ci.yml").write_text(
            "on: [pull_request]\njobs:\n  b:\n    steps:\n      - run: ./mvnw -B verify -Dnative\n")
        self.assertEqual(ravend.native_gap(self.repo, {"gate": {"full": []}}), [])

    def test_missing_tool_check_reads_the_command_not_the_shell_around_it(self):
        profile = json.loads((self.data / "profile.json").read_text())
        profile["gate"]["full"] = [{"name": "env", "run": "PATH=$PATH:/opt/x NODE_ENV=test node --test"},
                                   {"name": "loop", "run": "for f in a b; do echo $f; done"},
                                   {"name": "sub", "run": "cd src && ./build.sh"},
                                   {"name": "absent", "run": "MODE=ci no-such-tool-xyz check"}]
        ravend.save_json(self.data / "profile.json", profile)
        out = self.run_cli("doctor", "--no-probe").stdout
        self.assertIn("absent: `no-such-tool-xyz` não encontrado", out)
        for name in ("env:", "loop:", "sub:", "`PATH", "`for`", "`cd`"):
            self.assertNotIn(name + (" `" if name.endswith(":") else ""), out)

    def test_doctor_reports_missing_gate_command_and_profile(self):
        res = self.run_cli("doctor", "--no-probe")
        self.assertIn("perfil", res.stdout)
        profile = json.loads((self.data / "profile.json").read_text())
        profile["gate"]["full"] = [{"name": "build", "run": "./mvnw -q verify"}]
        ravend.save_json(self.data / "profile.json", profile)
        res = self.run_cli("doctor", "--no-probe")
        self.assertEqual(res.returncode, 1)
        self.assertIn("`./mvnw` não encontrado", res.stdout)
        (self.data / "profile.json").unlink()
        self.assertIn("rode /ravend:init", self.run_cli("doctor", "--no-probe").stdout)


FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args[:2] == ["pr", "view"]:
    print(Path(os.environ["FAKE_GH_PR"]).read_text()); sys.exit(0)
if args[:2] == ["run", "view"]:
    print("step 1 ok\nERROR: native image build failed: class X not registered for reflection\n"); sys.exit(0)
sys.exit(1)
"""


class RiskAndCI(FlowBase):
    def setUp(self):
        super().setUp()
        self.bin = Path(self.tmp.name) / "bin"
        self.bin.mkdir()
        (self.bin / "gh").write_text(FAKE_GH)
        (self.bin / "gh").chmod(0o755)
        self.pr_json = Path(self.tmp.name) / "pr.json"
        self.env = {"PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_PR": str(self.pr_json),
                    "RAVEND_CI_INTERVAL": "0"}

    def cli(self, *args, **kw):
        return self.run_cli(*args, **{**self.env, **kw})

    def set_profile(self, **extra):
        profile = json.loads((self.data / "profile.json").read_text())
        profile.update(extra)
        ravend.save_json(self.data / "profile.json", profile)

    def verified_and_reviewed(self, review='{"verdict": "APPROVED", "findings": []}'):
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.run_cli("review", "record", "s", stdin=review)

    def pr(self, state="OPEN", head=None, checks=(), reviews=()):
        head = head or ravend.git(["rev-parse", "HEAD"], self.repo)
        self.pr_json.write_text(json.dumps({"state": state, "headRefOid": head, "url": "https://example.com/pr/9",
                                            "statusCheckRollup": list(checks), "author": {"login": "dev"},
                                            "reviews": list(reviews)}))

    def review_on(self, head, author="colega", state="COMMENTED", rid="R1"):
        return {"id": rid, "author": {"login": author}, "state": state, "submittedAt": "2026-12-03T22:00:00Z",
                "commit": {"oid": head}, "body": f"review {rid}"}

    def shipped_with_green_ci(self):
        self.write_spec()
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.verified_and_reviewed()
        self.run_cli("spec", "shipped", "s", "--pr", "https://example.com/pr/9")
        green = [{"__typename": "CheckRun", "name": "build", "status": "COMPLETED", "conclusion": "SUCCESS"}]
        return green

    def test_a_task_wrapped_over_several_lines_keeps_its_files_and_deps(self):
        text = SPEC.format(tier="small", status="approved").replace(
            "- [ ] T2:", "- [ ] T9: wrapped task — files: src/a.js,\n  src/pay/charge.js — proves: AC1\n  — deps: T1\n- [ ] T2:")
        wrapped = next(t for t in ravend.task_meta(text) if t["id"] == "T9")
        self.assertEqual((wrapped["title"], wrapped["deps"]), ("wrapped task", ["T1"]))
        profile = {"risk": [{"name": "payments", "paths": ["src/pay/**"]}]}
        self.assertEqual(ravend.risk_hits(self.repo, text, profile)[0]["files"], ["src/pay/charge.js"])

    def test_risk_area_needs_human_approval_and_review_lenses_even_when_small(self):
        self.set_profile(risk=[{"name": "dinheiro", "paths": ["src/*"], "lenses": ["money", "Concurrency"]},
                               {"name": "docs", "paths": ["docs/**"], "lenses": ["contract"]}])
        self.write_spec()  # small, already approved by the spec skill
        info = self.nxt()
        self.assertEqual(info["action"], "approve")
        self.assertEqual([h["name"] for h in info["risk"]], ["dinheiro"])  # from the task's declared files
        self.assertEqual(self.run_cli("spec", "approve", "s").returncode, 0)
        self.assertEqual(self.nxt()["action"], "build")
        self.run_cli("task", "done", "s", "T1")
        self.run_cli("task", "done", "s", "T2")
        self.verified_and_reviewed()
        info = self.nxt()
        self.assertEqual((info["action"], info["lenses"]), ("review", ["concurrency", "money"]))
        self.run_cli("review", "record", "s", stdin='{"verdict": "APPROVED", "findings": [], "lenses": ["money"]}')
        self.assertIn("concurrency", self.nxt()["message"])
        self.run_cli("review", "record", "s",
                     stdin='{"verdict": "APPROVED", "findings": [], "lenses": ["money", "concurrency"]}')
        self.assertEqual(self.nxt()["action"], "ship")

    def test_after_the_pr_ci_is_followed_until_merge_and_red_ci_is_a_fix_round(self):
        self.write_spec()
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.verified_and_reviewed()
        self.assertEqual(self.run_cli("spec", "shipped", "s").returncode, 2)  # needs --pr
        self.run_cli("spec", "shipped", "s", "--pr", "https://example.com/pr/9")
        self.assertEqual(self.nxt()["action"], "ci")
        self.pr(checks=[{"__typename": "CheckRun", "name": "build", "status": "IN_PROGRESS", "conclusion": ""}])
        self.cli("ci", "s")
        self.assertIn("Aguardando", self.nxt()["message"])
        self.pr(checks=[{"__typename": "CheckRun", "name": "native", "status": "COMPLETED", "conclusion": "FAILURE",
                         "detailsUrl": "https://github.com/o/r/actions/runs/42/job/7"},
                        {"__typename": "StatusContext", "context": "lint", "state": "SUCCESS"}])
        res = self.cli("ci", "s", "--wait", "1")
        self.assertIn("VERMELHO", res.stdout)
        info = self.nxt()
        self.assertEqual((info["action"], info["fix"]), ("fix", "ci"))
        self.assertIn("native", info["problem"])
        self.assertIn("not registered for reflection", Path(info["logs"][0]).read_text())
        # the fix is a new commit: verify and review again, then push it to the PR, then CI again
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // native fix\n")
        sh("git -c user.email=t@t -c user.name=t commit -qam fix", self.repo)
        self.assertEqual(self.nxt()["action"], "verify")
        self.verified_and_reviewed()
        self.assertEqual(self.nxt()["action"], "ship")  # local commit not in the PR yet
        self.pr(checks=[{"__typename": "CheckRun", "name": "native", "status": "COMPLETED", "conclusion": "SUCCESS"}])
        self.cli("ci", "s")
        self.assertEqual(self.nxt()["action"], "merge")
        self.pr(state="MERGED", checks=[])
        self.cli("ci", "s")
        self.assertEqual(self.nxt()["action"], "done")

    def test_a_push_whose_checks_github_did_not_create_yet_is_not_green(self):
        green = self.shipped_with_green_ci()
        self.pr(checks=[])
        res = self.cli("ci", "s")
        self.assertIn("ainda rodando", res.stdout)
        self.assertEqual(self.nxt()["action"], "ci")
        self.pr(checks=green)
        self.cli("ci", "s")
        self.assertIn("CI verde", self.nxt()["message"])

    def test_a_pr_without_checks_stops_waiting_after_the_grace_period_and_says_so(self):
        self.shipped_with_green_ci()
        self.pr(checks=[])
        self.cli("ci", "s")
        res = self.cli("ci", "s", RAVEND_CI_GRACE="0")  # counted from the first time, also without --wait
        self.assertIn("sem checks", res.stdout)
        info = self.nxt()
        self.assertEqual(info["action"], "merge")
        self.assertNotIn("verde", info["message"])

    def test_waiting_covers_the_time_until_the_checks_appear(self):
        green = self.shipped_with_green_ci()
        self.pr(checks=[])
        empty = json.loads(self.pr_json.read_text())
        reads = [json.dumps(empty), json.dumps({**empty, "statusCheckRollup": green})]
        with mock.patch.dict(os.environ, self.env), \
                mock.patch.object(ravend.ci, "_gh", side_effect=[(0, r) for r in reads]) as gh:
            entry = ravend.ci_check(self.repo, "s", 1)
        self.assertEqual((entry["state"], gh.call_count), ("pass", 2))

    def test_a_human_review_on_the_pushed_code_is_a_fix_round_that_goes_through_verify_and_review(self):
        green = self.shipped_with_green_ci()
        head = ravend.git(["rev-parse", "HEAD"], self.repo)
        older = self.review_on("0" * 40, rid="R0")  # made on code no longer in the PR
        own_reply = self.review_on(head, author="dev", rid="R9")  # the PR author answering in a thread
        self.pr(checks=green, reviews=[older, own_reply, self.review_on(head, state="APPROVED", rid="R8")])
        self.cli("ci", "s")
        self.assertEqual(self.nxt()["action"], "merge")
        self.pr(checks=green, reviews=[older, own_reply, self.review_on(head)])
        self.cli("ci", "s")
        info = self.nxt()
        self.assertEqual((info["action"], info["fix"]), ("fix", "pr-review"))
        self.assertEqual([(r["author"], r["body"]) for r in info["reviews"]], [("colega", "review R1")])
        # the fix is a new commit: it is verified and reviewed before it can be pushed to the PR
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a + b; // review fix\n")
        sh("git -c user.email=t@t -c user.name=t commit -qam fix", self.repo)
        self.assertEqual(self.nxt()["action"], "verify")
        self.verified_and_reviewed()
        self.assertEqual(self.nxt()["action"], "ship")
        new_head = ravend.git(["rev-parse", "HEAD"], self.repo)
        self.pr(head=new_head, checks=green, reviews=[self.review_on(head)])
        self.cli("ci", "s")
        self.assertEqual(self.nxt()["action"], "merge")

    def test_a_human_review_answered_without_code_changes_is_marked_answered(self):
        green = self.shipped_with_green_ci()
        head = ravend.git(["rev-parse", "HEAD"], self.repo)
        self.pr(checks=green, reviews=[self.review_on(head)])
        self.cli("ci", "s")
        self.assertEqual(self.nxt()["fix"], "pr-review")
        self.assertEqual(self.cli("ci", "s", "--answered").returncode, 0)
        self.assertEqual(self.nxt()["action"], "merge")
        self.cli("ci", "s")  # the same review read again stays answered
        self.assertEqual(self.nxt()["action"], "merge")

    def test_ci_can_be_recorded_by_hand_without_gh(self):
        self.write_spec()
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.verified_and_reviewed()
        self.run_cli("spec", "shipped", "s", "--pr", "https://example.com/pr/9")
        self.run_cli("ci", "s", "--state", "fail", "--failed", "e2e: timeout")
        self.assertEqual(self.nxt()["fix"], "ci")
        self.assertEqual(ravend.classify([{"name": "a", "status": "COMPLETED", "conclusion": "SKIPPED"}])[0], "pass")


class Guards(RepoCase):
    def pre(self, event, tool, **tool_input):
        payload = {"tool_name": tool, "tool_input": tool_input}
        agent = tool_input.pop("_agent", None)
        if agent:
            payload["agent_type"] = agent
        res = self.hook(event, **payload)
        return "deny" in res.stdout

    def test_commands_that_change_real_infra_are_denied_but_reads_and_plans_pass(self):
        self.assertTrue(self.pre("pre-command", "Bash", command="cd infra && terraform -chdir=x apply -auto-approve"))
        self.assertTrue(self.pre("pre-command", "Bash", command="gh pr merge 3 --squash"))
        self.assertFalse(self.pre("pre-command", "Bash", command="terraform plan -out tf.plan"))
        self.assertFalse(self.pre("pre-command", "Bash", command='git commit -m "explica o terraform apply no CI"'))
        self.assertTrue(self.pre("pre-command", "mcp__aws-api__call_aws", cli_command="aws sqs purge-queue --queue-url q"))
        self.assertFalse(self.pre("pre-command", "mcp__aws-api__call_aws", cli_command="aws sqs get-queue-attributes --queue-url q"))
        self.assertFalse(self.pre("pre-command", "mcp__github__create_pull_request", body="CI runs terraform apply after merge"))
        self.assertTrue(self.pre("pre-command", "mcp__github__merge_pull_request", pull_number=3))
        res = self.hook("pre-command", tool_name="Bash", tool_input={"command": "terraform apply"})
        self.assertIn("deny", res.stdout)
        res = subprocess.run([sys.executable, str(SCRIPT), "hook", "pre-command"], cwd=self.repo, capture_output=True,
                             text=True, env={**os.environ, "RAVEND_GUARD": "off"},
                             input=json.dumps({"cwd": str(self.repo), "tool_name": "Bash",
                                               "tool_input": {"command": "terraform apply"}}))
        self.assertNotIn("deny", res.stdout)

    def test_code_of_an_active_spec_is_pushed_only_after_verify_and_review_of_that_code(self):
        sh("git switch -q -c feat/s", self.repo)
        path = ravend.spec_file(self.data, "s")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(SPEC.format(tier="small", status="approved"))
        for t in ("T1", "T2"):
            self.run_cli("task", "done", "s", t)
        self.assertTrue(self.pre("pre-command", "Bash", command="git push -u origin feat/s"))
        self.assertTrue(self.pre("pre-command", "Bash", command="git -C . push"))
        self.assertFalse(self.pre("pre-command", "Bash", command='git commit -m "antes do git push"'))
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "s")
        self.run_cli("review", "record", "s", stdin='{"verdict": "APPROVED", "findings": []}')
        self.assertFalse(self.pre("pre-command", "Bash", command="git push -u origin feat/s"))
        sh("git switch -q -c outra", self.repo)
        self.assertFalse(self.pre("pre-command", "Bash", command="git push"))  # no spec on this branch

    def test_reviewer_is_read_only_and_verifier_only_touches_tests(self):
        src = str(self.repo / "src" / "sum.js")
        self.assertTrue(self.pre("pre-edit", "Edit", file_path=src, _agent="ravend:reviewer"))
        self.assertTrue(self.pre("pre-command", "Bash", command="git checkout main", _agent="ravend:reviewer"))
        self.assertFalse(self.pre("pre-command", "Bash", command="git diff main...HEAD | head", _agent="ravend:reviewer"))
        self.assertTrue(self.pre("pre-edit", "Write", file_path=src, _agent="ravend:verifier"))
        self.assertFalse(self.pre("pre-edit", "Write", file_path=str(self.repo / "test" / "x.test.js"), _agent="ravend:verifier"))
        self.assertFalse(self.pre("pre-edit", "Edit", file_path=src))  # the main session may edit code

    def test_related_repositories_are_read_only(self):
        other = Path(self.tmp.name) / "contracts"
        other.mkdir()
        profile = json.loads((self.data / "profile.json").read_text())
        profile["related_repos"] = [{"name": "contracts", "path": "../contracts", "use": "event records"}]
        ravend.save_json(self.data / "profile.json", profile)
        self.assertTrue(self.pre("pre-edit", "Write", file_path=str(other / "Event.java")))
        self.assertIn("contracts=", self.hook("session-start").stdout)


class InfraAndCI(RepoCase):
    WORKFLOW = """name: ci
on: [pull_request]
jobs:
  build:
    steps:
      - uses: actions/checkout@v4
      - run: ./mvnw -B -ntp verify
      - name: native
        run: |
          ./mvnw -B package -Dnative \\
            -DskipTests
      - run: terraform fmt -check -recursive
"""

    def test_detects_terraform_helm_workflows_and_configured_siblings(self):
        (self.repo / "infra" / "network").mkdir(parents=True)
        (self.repo / "infra" / "network" / "main.tf").write_text('resource "x" "y" {}\\n')
        (self.repo / "infra" / "network" / ".tflint.hcl").write_text("")
        (self.repo / "chart" / "templates").mkdir(parents=True)
        (self.repo / "chart" / "Chart.yaml").write_text("name: c\\n")
        (self.repo / "chart" / "values-staging.yaml").write_text("")
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        (self.repo / ".github" / "workflows" / "ci.yml").write_text(self.WORKFLOW)
        sibling = Path(self.tmp.name) / "lib"
        sibling.mkdir()
        sh("git init -q", sibling)
        ravend.save_json(ravend.data_dir(sibling) / "profile.json", {"stacks": ["quarkus"]})
        info = json.loads(self.run_cli("detect").stdout)
        stacks = {m["path"]: m for m in info["modules"]}
        self.assertEqual(stacks["infra/network"]["stack"], "terraform")
        self.assertIn("tflint", stacks["infra/network"]["signals"])
        self.assertEqual(stacks["chart"]["signals"], ["values-per-env"])
        self.assertIn("github-actions", info["stacks"])
        self.assertIn("./mvnw -B package -Dnative -DskipTests", info["ci"]["workflows"][0]["runs"])
        self.assertEqual([(s["name"], s["has_profile"]) for s in info["siblings"]], [("lib", True)])

    def test_detects_flutter_apps_and_packages_without_their_platform_folders(self):
        (self.repo / "pubspec.yaml").write_text("name: app\ndependencies:\n  flutter:\n    sdk: flutter\n")
        (self.repo / ".fvmrc").write_text('{"flutter": "3.50.1"}')
        (self.repo / "android" / "app").mkdir(parents=True)
        (self.repo / "android" / "app" / "build.gradle.kts").write_text("plugins {}\n")
        (self.repo / "packages" / "client").mkdir(parents=True)
        (self.repo / "packages" / "client" / "pubspec.yaml").write_text("name: client\ndependencies:\n  dio: ^5.0.0\n")
        (self.repo / "packages" / "client" / "test").mkdir()
        modules = {m["path"]: m for m in ravend.detect(self.repo)["modules"]}
        self.assertEqual(modules["."]["stack"], "flutter")
        self.assertEqual(modules["."]["signals"], ["fvm", "tests"])  # the repo fixture has a test/ folder
        self.assertEqual((modules["packages/client"]["stack"], modules["packages/client"]["signals"]),
                         ("dart", ["fvm", "tests"]))
        self.assertNotIn("android/app", modules)
        self.assertIn("flutter", ravend.detect(self.repo)["stacks"])

    def test_doctor_warns_when_ci_runs_what_the_gate_does_not(self):
        (self.repo / ".github" / "workflows").mkdir(parents=True)
        (self.repo / ".github" / "workflows" / "ci.yml").write_text(self.WORKFLOW)
        profile = json.loads((self.data / "profile.json").read_text())
        profile["gate"]["full"] = [{"name": "verify", "run": "node --test"}, {"name": "jvm", "run": "./mvnw -q verify"}]
        ravend.save_json(self.data / "profile.json", profile)
        drift = ravend.ci_drift(self.repo, profile)
        self.assertEqual(drift, ["`mvn package [native]` (.github/workflows/ci.yml)",
                                 "`terraform fmt` (.github/workflows/ci.yml)"])
        self.assertIn("gate × CI", self.run_cli("doctor", "--no-probe").stdout)

    SHELL_NOISE = """on:
  pull_request:
defaults:
  run:
    shell: bash
    working-directory: app
jobs:
  check:
    steps:
      - run: |
          mkdir -p "$HOME/.m2"
          cat > "$HOME/.m2/settings.xml" <<'XML'
          <settings><id>repo</id></settings>
          XML
          rel() {
            local p
            p=$(realpath -m "$1")
            case "$p" in ..|../*) echo "outside" >&2; return 1 ;; esac
          }
          spec=$(rel "$SPEC")
          if [ -n "$BASE" ]; then
            echo "base"
          elif [ "$EVENT" = pull_request ]; then
            path=''
          fi
          { echo "spec=$spec"; } >> "$GITHUB_OUTPUT"
          echo "$SUM  file" | sha256sum -c -
          "$RUNNER_TEMP/specdiff" breaking "$BASE" "$SPEC"
          lint-tool check src
          echo "::error::wrong branch; pick main in Run workflow" && exit 1
          ./mvnw -q org.apache.maven.plugins:maven-help-plugin:3.6.0:evaluate -Dexpression=x -DforceStdout
          ./mvnw -B versions:set -DnewVersion="$RELEASE"
          ./mvnw -B -U deploy -DskipTests
          RED='[expect verify fail] red-case'
          expect() { gh run view "$1" --json conclusion; }
          expect "$RED / verify" failure
          for i in 1 2 3; do [ -z "$i" ] && break; done
          if (( major > 1
                || (major == 1 && minor < 2) )); then
            sha="$(gh api "repos/$REPO/git/tags" --jq '.sha')"
          fi
          widget-tool --version
          case "$got" in ''|skipped) got=skipped ;; esac
          if ! (cd "$pkg" && widget-tool test); then echo "failed"; fi
"""

    def write_workflow(self, name, text, repo=None):
        folder = (repo or self.repo) / ".github" / "workflows"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)

    def drift_with(self, *gate_runs):
        return ravend.ci_drift(self.repo, {"gate": {"full": [{"name": "s", "run": r} for r in gate_runs]}})

    def test_shell_around_the_commands_is_not_taken_for_a_command(self):
        self.write_workflow("ci.yml", self.SHELL_NOISE)
        self.assertEqual(self.drift_with("./mvnw verify"), ["`specdiff breaking` (.github/workflows/ci.yml)",
                                                            "`lint-tool check` (.github/workflows/ci.yml)",
                                                            "`widget-tool test` (.github/workflows/ci.yml)"])

    def test_wrapped_tools_and_scripted_gate_steps_cover_what_ci_runs(self):
        self.write_workflow("ci.yml", "on: [pull_request]\njobs:\n  c:\n    steps:\n"
                            "      - run: flutter analyze\n      - run: actionlint\n      - run: helm lint chart\n"
                            "      - run: specdiff breaking a.yaml b.yaml\n")
        script = Path(self.tmp.name) / "breaking.sh"
        script.write_text("#!/usr/bin/env bash\nset -euo pipefail\nspecdiff breaking \"$1\" api.yaml\n")
        self.assertEqual(self.drift_with(
            "fvm flutter analyze",
            'docker run --rm -v "$PWD:/repo:ro" -w /repo acme/actionlint:1.7.7 -no-color',
            "docker run --rm -v $PWD:/apps alpine/helm:3.17 lint chart",
            f"bash {script} {{base}}"), [])

    def test_a_reusable_workflow_counts_only_where_it_is_called(self):
        self.write_workflow("build.yml", "on:\n  workflow_call:\n    inputs:\n      spec:\n        type: string\n"
                            "jobs:\n  b:\n    steps:\n      - run: ./mvnw -B verify\n")
        self.assertTrue(ravend.ci_workflows(self.repo)[0]["reusable"])
        self.assertEqual(self.drift_with(), [])
        self.write_workflow("ci.yml", "on: [pull_request]\njobs:\n  ci:\n    uses: ./.github/workflows/build.yml\n")
        self.assertEqual(self.drift_with(), ["`mvn verify` (.github/workflows/ci.yml → .github/workflows/build.yml)"])

    REUSABLE = """name: java
on:
  workflow_call:
    inputs:
      api-spec:
        type: string
        default: ''
jobs:
  verify:
    if: ${{ !(inputs.self-test-only) }}
    steps:
      - run: ./mvnw -B -ntp -U verify
  api:
    if: inputs.api-spec != ''
    steps:
      - name: compare
        if: github.event_name == 'pull_request'
        run: specdiff breaking base.yaml "$SPEC"
"""

    def test_a_reusable_workflow_cloned_next_to_the_repo_is_read_with_the_jobs_the_caller_turns_on(self):
        shared = Path(self.tmp.name) / "shared-ci"
        self.write_workflow("java.yml", self.REUSABLE, repo=shared)
        caller = "on: [pull_request]\njobs:\n  ci:\n    uses: acme/shared-ci/.github/workflows/java.yml@v1\n"
        self.write_workflow("ci.yml", caller + "    secrets: inherit\n")
        source = ".github/workflows/ci.yml → shared-ci/.github/workflows/java.yml"
        self.assertEqual(self.drift_with(), [f"`mvn verify` ({source})"])
        self.assertEqual(self.drift_with("./mvnw -q verify"), [])
        self.write_workflow("ci.yml", caller + "    with:\n      api-spec: api.yaml\n")
        self.assertEqual(self.drift_with("./mvnw -q verify"), [f"`specdiff breaking` ({source})"])

    def test_doctor_says_when_a_called_workflow_cannot_be_read(self):
        self.write_workflow("ci.yml", "on: [pull_request]\njobs:\n  ci:\n"
                            "    uses: acme/not-cloned/.github/workflows/java.yml@v1\n")
        self.assertEqual(ravend.ci_workflows(self.repo)[0]["unresolved"],
                         ["acme/not-cloned/.github/workflows/java.yml@v1"])
        out = self.run_cli("doctor", "--no-probe").stdout
        self.assertIn("acme/not-cloned/.github/workflows/java.yml@v1", out)
        self.assertNotIn("o gate full cobre o que o CI roda", out)


STACKED_SPEC = """---
slug: {slug}
title: {slug}
tier: small
status: {status}
branch: feat/{slug}
{extra}---
## Tasks
- [x] T1: work — files: src/{slug}.js — proves: AC1 — deps: none
"""


def commit_all(repo: Path, message: str):
    sh(f"git -c user.email=t@t -c user.name=t add -A && git -c user.email=t@t -c user.name=t commit -qm {message}", repo)


class StackedSpecs(FlowBase):
    def add_spec(self, slug, status="in-progress", extra=""):
        path = ravend.spec_file(self.data, slug)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(STACKED_SPEC.format(slug=slug, status=status, extra=extra))

    def branch_with_file(self, slug):
        sh(f"git switch -qc feat/{slug}", self.repo)
        (self.repo / "src" / f"{slug}.js").write_text(f"export const {slug} = 1;\n")
        commit_all(self.repo, slug)

    def stack_child_on_parent(self):
        self.add_spec("parent", status="shipped")
        self.add_spec("child")
        self.branch_with_file("parent")
        self.branch_with_file("child")

    def base(self):
        return ravend.base_branch(self.repo, ravend.load_profile(self.repo))

    def test_a_spec_branched_from_another_open_spec_is_compared_with_it(self):
        self.stack_child_on_parent()
        self.assertEqual(self.base(), "feat/parent")
        self.assertEqual(ravend.changed_files(self.repo, "branch", ravend.load_profile(self.repo)), ["src/child.js"])
        self.assertEqual(self.run_cli("project").returncode, 0)
        self.assertIn('"base_branch": "feat/parent"', self.run_cli("project").stdout)
        self.run_cli("spec", "done", "parent")
        self.assertEqual(self.base(), "main")

    def test_the_parent_branch_gone_from_origin_after_its_pr_sends_the_base_back_to_main(self):
        origin = Path(self.tmp.name) / "origin.git"
        sh(f"git init -q --bare {origin} && git remote add origin {origin} && git push -q origin main", self.repo)
        self.data = ravend.data_dir(self.repo)  # the project id now comes from the remote
        self.stack_child_on_parent()
        sh("git push -q origin feat/parent", self.repo)
        self.assertEqual(self.base(), "feat/parent")
        sh("git push -q origin --delete feat/parent && git fetch -q --prune origin", self.repo)
        self.assertEqual(self.base(), "main")

    def test_a_base_written_in_the_spec_wins(self):
        self.add_spec("child", extra="base: release/1.x\n")
        sh("git branch release/1.x", self.repo)
        self.branch_with_file("child")
        self.assertEqual(self.base(), "release/1.x")

    def test_bringing_main_into_the_branch_keeps_the_review_of_an_unchanged_diff(self):
        self.add_spec("child")
        self.branch_with_file("child")
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "child")
        self.run_cli("review", "record", "child", stdin='{"verdict": "APPROVED", "findings": []}')
        self.assertEqual(ravend.next_action(self.repo, "child")["action"], "ship")
        sh("git switch -q main", self.repo)
        (self.repo / "src" / "other.js").write_text("export const other = 2;\n")
        commit_all(self.repo, "other")
        sh("git switch -q feat/child && git -c user.email=t@t -c user.name=t merge -q --no-edit main", self.repo)
        self.assertEqual(ravend.next_action(self.repo, "child")["action"], "verify")
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "child")
        self.assertEqual(ravend.next_action(self.repo, "child")["action"], "ship")
        (self.repo / "src" / "child.js").write_text("export const child = 3;\n")
        commit_all(self.repo, "change")
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "child")
        self.assertEqual(ravend.next_action(self.repo, "child")["action"], "review")

    def add_origin(self):
        origin = Path(self.tmp.name) / "origin.git"
        sh(f"git init -q --bare {origin} && git remote add origin {origin} && git push -q origin main", self.repo)
        profile = ravend.load_json(self.data / "profile.json")
        self.data = ravend.data_dir(self.repo)  # the project id now comes from the remote
        ravend.save_json(self.data / "profile.json", profile)

    def advance_origin_main_only(self):
        """A commit with src/other.js reaches origin/main while the local main stays behind."""
        sh("git switch -q main", self.repo)
        (self.repo / "src" / "other.js").write_text("export const other = 2;\n")
        commit_all(self.repo, "other")
        sh("git push -q origin main && git reset -q --hard HEAD~1", self.repo)

    def merge_origin_main_into(self, branch):
        sh(f"git switch -q {branch} && git -c user.email=t@t -c user.name=t merge -q --no-edit origin/main", self.repo)

    def test_two_specs_that_merged_the_same_origin_main_are_not_stacked(self):
        self.add_origin()
        self.add_spec("one")
        self.add_spec("two")
        self.branch_with_file("one")
        sh("git switch -q main", self.repo)
        self.branch_with_file("two")
        self.advance_origin_main_only()
        self.merge_origin_main_into("feat/one")
        self.merge_origin_main_into("feat/two")
        self.assertEqual(self.base(), "main")

    def test_the_reviewer_gets_the_start_the_gate_uses_and_gate_steps_keep_the_branch_name(self):
        self.add_origin()
        self.add_spec("child")
        self.branch_with_file("child")
        self.advance_origin_main_only()
        self.merge_origin_main_into("feat/child")
        start = json.loads(self.run_cli("project").stdout)["change_start"]
        self.assertEqual(sh(f"git diff --name-only {start} HEAD", self.repo).stdout.split(), ["src/child.js"])
        profile = ravend.load_json(self.data / "profile.json")
        profile["gate"]["full"] = [{"name": "coverage", "run": "check origin/{base}"}]
        ravend.save_json(self.data / "profile.json", profile)
        self.assertIn("check origin/main", self.run_cli("gate", "full", "--dry-run").stdout)

    def test_a_clone_without_the_local_base_still_sees_the_branch_commits(self):
        self.add_origin()
        profile = ravend.load_json(self.data / "profile.json")
        ravend.save_json(self.data / "profile.json", {**profile, "git": {"base_branch": "main"}})
        self.branch_with_file("child")
        sh("git branch -q -D main", self.repo)
        self.assertEqual(ravend.changed_files(self.repo, "branch", ravend.load_profile(self.repo)), ["src/child.js"])

    def test_merging_origin_main_with_a_stale_local_main_keeps_the_change_and_its_review(self):
        self.add_origin()
        self.add_spec("child")
        self.branch_with_file("child")
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "child")
        self.run_cli("review", "record", "child", stdin='{"verdict": "APPROVED", "findings": []}')
        self.advance_origin_main_only()
        self.merge_origin_main_into("feat/child")
        self.assertEqual(ravend.changed_files(self.repo, "branch", ravend.load_profile(self.repo)), ["src/child.js"])
        self.run_cli("gate", "full")
        self.run_cli("verify", "record", "child")
        self.assertEqual(ravend.next_action(self.repo, "child")["action"], "ship")


class Ecosystem(FlowBase):
    """Repositories of the same organization cloned next to this one."""

    def setUp(self):
        super().setUp()
        sh("git remote add origin git@github.com:acme/shop.git", self.repo)
        profile = ravend.load_json(self.data / "profile.json")
        self.data = ravend.data_dir(self.repo)  # the project id now comes from the remote
        ravend.save_json(self.data / "profile.json", profile)
        self.billing = self.neighbour("billing", "https://github.com/acme/billing.git")

    def neighbour(self, name, url):
        path = Path(self.tmp.name) / name
        path.mkdir()
        sh(f"git init -q -b main && git remote add origin {url}", path)
        return path

    def ecosystem(self):
        return {r["name"]: r["relation"] for r in ravend.ecosystem(self.repo, ravend.load_profile(self.repo))}

    def record(self, **extra):
        return self.run_cli("review", "record", "s", stdin=json.dumps({"findings": [], **extra}))

    def test_only_repos_of_the_organization_count_and_another_clone_of_this_one_does_not(self):
        self.neighbour("personal", "https://github.com/someone/personal.git")
        self.neighbour("shop-copy", "https://github.com/acme/shop.git")
        (Path(self.tmp.name) / "notes").mkdir()
        self.assertEqual(self.ecosystem(), {"billing": "organization"})

    def test_the_relation_comes_from_either_profile(self):
        ravend.save_json(ravend.data_dir(self.billing) / "profile.json", {"related_repos": [{"path": "../repo"}]})
        self.assertEqual(self.ecosystem(), {"billing": "uses this repository"})
        profile = ravend.load_json(self.data / "profile.json")
        ravend.save_json(self.data / "profile.json", {**profile, "related_repos": ["../billing"]})
        self.assertEqual(self.ecosystem(), {"billing": "used by this repository"})

    def test_a_related_repo_of_another_organization_counts(self):
        self.neighbour("vendor", "https://github.com/other/vendor.git")
        profile = ravend.load_json(self.data / "profile.json")
        ravend.save_json(self.data / "profile.json", {**profile, "related_repos": ["../vendor", "../missing"]})
        self.assertEqual(self.ecosystem(), {"billing": "organization", "vendor": "used by this repository"})

    def test_a_review_that_skipped_a_repo_is_refused(self):
        self.write_spec()
        refused = self.record()
        self.assertEqual(refused.returncode, 2)
        self.assertIn("billing", refused.stderr)
        self.assertEqual(self.record(ecosystem={"billing": " "}).returncode, 2)
        self.assertEqual(self.record(ecosystem={"billing": "no reference to receiptLine"}).returncode, 0)

    def test_the_session_starts_knowing_the_organization(self):
        out = self.hook("session-start").stdout
        self.assertIn("billing", out)
        self.assertIn("organization", out)


MULTI_SPEC = """---
slug: m
title: multi
tier: small
status: approved
branch: feat/m
repos: {repos}
---
## Acceptance criteria
- AC1 [unit]: Given a, when b, then c.
## Tasks
- [ ] T1: lib change — repo: lib — files: src/lib.js — proves: AC1 — deps: none
- [ ] T2: use it — files: src/sum.js — proves: AC1 — deps: T1
"""


def make_repo(path: Path, branch="main"):
    (path / "src").mkdir(parents=True)
    (path / "src" / "lib.js").write_text("export const one = 1;\n")
    (path / "package.json").write_text('{"name":"lib","type":"module"}')
    sh(f"git init -q -b {branch} && git -c user.email=t@t -c user.name=t add -A && "
       "git -c user.email=t@t -c user.name=t commit -qm init", path)


class MultiRepoBase(FlowBase):
    def setUp(self):
        super().setUp()
        self.lib = Path(self.tmp.name) / "lib"
        make_repo(self.lib)
        self.lib_data = ravend.data_dir(self.lib)
        self.lib_profile({})

    def lib_profile(self, extra, repo=None):
        profile = {"version": 1, "protected_paths": ["secret.txt"],
                   "gate": {"fast": [{"name": "t", "run": "true"}], "full": [{"name": "t", "run": "true"}]}}
        profile.update(extra)
        ravend.save_json(ravend.data_dir(repo or self.lib) / "profile.json", profile)

    def write_multi(self, repos="../lib", body=None):
        path = ravend.spec_file(self.data, "m")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body or MULTI_SPEC.format(repos=repos))
        return path

    def nxt(self):
        return ravend.next_action(self.repo, "m")

    def cli_in(self, cwd, *args, stdin=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, input=stdin, capture_output=True,
                              text=True, env=os.environ.copy())


class MultiRepo(MultiRepoBase):
    def test_repos_and_task_meta_are_parsed(self):
        text = MULTI_SPEC.format(repos="../lib, ../x")
        self.assertEqual(ravend.spec_repo_paths(text), ["../lib", "../x"])
        self.assertTrue(ravend.is_multi(text))
        self.assertFalse(ravend.is_multi(SPEC.format(tier="small", status="approved")))
        meta = ravend.task_meta(text)
        self.assertEqual(meta[0], {"id": "T1", "done": False, "title": "lib change", "repo": "lib", "deps": []})
        self.assertEqual((meta[1]["repo"], meta[1]["deps"]), (None, ["T1"]))

    def test_participants_resolve_by_project_id_and_dedupe(self):
        text = self.write_multi("../lib, ../lib/, " + str(self.lib)).read_text()
        repos, errors = ravend.spec_repos(self.repo, text)
        self.assertEqual(errors, [])
        self.assertEqual([r["project_id"] for r in repos], [ravend.project_id(self.repo), ravend.project_id(self.lib)])
        self.assertEqual([r["name"] for r in repos], ["repo", "lib"])
        self.assertTrue(repos[0]["origin"])

    def test_invalid_repos_become_blocking_questions(self):
        self.write_multi("../lib, ../nope")
        info = self.nxt()
        self.assertEqual(info["action"], "answer")
        self.assertTrue(any("../nope" in q for q in info["questions"]))
        self.write_multi()
        (self.lib_data / "profile.json").unlink()
        info = self.nxt()
        self.assertEqual(info["action"], "answer")
        self.assertTrue(any("lib" in q and "init" in q for q in info["questions"]))
        self.lib_profile({})
        self.write_multi(body=MULTI_SPEC.format(repos="../lib") + "- [ ] T3: x — repo: other — files: a — deps: none\n")
        self.assertTrue(any("other" in q for q in self.nxt()["questions"]))

    def test_build_points_to_the_task_repo_and_disables_parallel(self):
        self.write_multi()
        self.run_cli("spec", "approve", "m")
        info = self.nxt()
        self.assertEqual((info["action"], info["task"], info["repo"]), ("build", "T1", "lib"))
        self.assertEqual(info["repo_path"], str(self.lib.resolve()))
        self.assertIs(info["parallel"], False)
        self.assertEqual([r["name"] for r in info["repos"]], ["repo", "lib"])

    def on_branch(self):
        sh("git switch -qc feat/m", self.repo)
        sh("git switch -qc feat/m", self.lib)

    def tasks_done(self):
        self.write_multi()
        self.run_cli("spec", "approve", "m")
        self.run_cli("task", "done", "m", "T1")
        self.run_cli("task", "done", "m", "T2")

    def gate_both(self):
        self.run_cli("gate", "full")
        self.cli_in(self.lib, "gate", "full")

    def test_verify_needs_every_repo_gated_on_the_spec_branch(self):
        self.tasks_done()
        info = self.nxt()
        self.assertEqual((info["action"], info["off_branch"]), ("human", ["repo", "lib"]))
        self.assertIn("switch feat/m", info["command"])
        res = self.run_cli("verify", "record", "m")
        self.assertEqual(res.returncode, 2)
        self.assertIn("feat/m", res.stderr)
        self.on_branch()
        self.run_cli("gate", "full")
        res = self.run_cli("verify", "record", "m")
        self.assertEqual(res.returncode, 2)
        self.assertIn("lib", res.stderr)
        self.cli_in(self.lib, "gate", "full")
        self.assertEqual(self.run_cli("verify", "record", "m").returncode, 0)
        self.assertEqual(self.nxt()["action"], "review")

    def test_neighbour_switched_away_asks_to_switch_back_without_reverifying(self):
        self.tasks_done()
        self.on_branch()
        self.gate_both()
        self.run_cli("verify", "record", "m")
        self.assertEqual(self.nxt()["action"], "review")
        sh("git switch -q main", self.lib)
        info = self.nxt()
        self.assertEqual((info["action"], info["off_branch"]), ("human", ["lib"]))
        self.assertIn("em `main`", info["message"])
        self.assertIn(f"git -C {self.lib} switch feat/m", info["command"])
        sh("git switch -q feat/m", self.lib)
        self.assertEqual(self.nxt()["action"], "review")

    def test_change_only_in_the_neighbour_invalidates_verify_and_review(self):
        self.tasks_done()
        self.on_branch()
        self.gate_both()
        self.run_cli("verify", "record", "m")
        review = '{"findings": [], "lenses": ["contract"]}'
        self.assertEqual(self.run_cli("review", "record", "m", stdin=review).returncode, 0)
        self.assertNotIn(self.nxt()["action"], ("verify", "review"))
        (self.lib / "src" / "lib.js").write_text("export const one = 2;\n")
        self.assertEqual(self.nxt()["action"], "verify")

    def test_project_lists_siblings_with_profile(self):
        siblings = json.loads(self.run_cli("project").stdout)["siblings"]
        lib = next(s for s in siblings if s["name"] == "lib")
        self.assertTrue(lib["has_profile"])

    def test_multi_repo_spec_always_needs_runtime_approval_bound_to_its_repos(self):
        self.write_multi()
        self.assertEqual(self.nxt()["action"], "approve")
        self.run_cli("spec", "approve", "m")
        self.assertEqual(self.nxt()["action"], "build")
        lib2 = Path(self.tmp.name) / "lib2"
        make_repo(lib2)
        self.lib_profile({}, repo=lib2)
        self.write_multi(body=MULTI_SPEC.format(repos="../lib, ../lib2")
                         + "- [ ] T3: more — repo: lib2 — files: src/lib.js — deps: none\n")
        info = self.nxt()
        self.assertEqual(info["action"], "approve")
        self.assertIn("lib2", info["message"])
        self.run_cli("spec", "approve", "m")
        self.assertEqual(self.nxt()["action"], "build")

    def test_risk_uses_each_repos_own_profile_and_base(self):
        sh("git branch -m main master && git switch -qc feat/m", self.lib)
        (self.lib / "src" / "other.js").write_text("x\n")
        sh("git -c user.email=t@t -c user.name=t add -A && git -c user.email=t@t -c user.name=t commit -qm o", self.lib)
        self.lib_profile({"git": {"base_branch": "master"},
                          "risk": [{"name": "dinheiro", "paths": ["src/other.js"], "lenses": ["money"]}]})
        self.write_multi()
        self.run_cli("spec", "approve", "m")
        info = self.nxt()
        self.assertEqual(info["lenses"], ["contract", "money"])
        self.assertEqual((info["risk"][0]["name"], info["risk"][0]["repo"]), ("dinheiro", "lib"))

    def test_ready_multi_repo_spec_hands_off_instead_of_shipping(self):
        self.tasks_done()
        self.on_branch()
        self.gate_both()
        self.run_cli("verify", "record", "m")
        self.run_cli("review", "record", "m", stdin='{"findings": []}')
        info = self.nxt()
        self.assertEqual(info["action"], "review")
        self.assertIn("contract", info["message"])
        self.run_cli("review", "record", "m", stdin='{"findings": [], "lenses": ["contract"]}')
        info = self.nxt()
        self.assertEqual(info["action"], "handoff")
        self.assertIn("#10", info["message"])
        self.assertEqual([r["name"] for r in info["repos"]], ["repo", "lib"])
        self.run_cli("spec", "done", "m")
        self.assertEqual(self.nxt()["action"], "done")

    def test_neighbour_with_empty_gate_is_refused(self):
        self.lib_profile({"gate": {"fast": [], "full": []}})
        self.tasks_done()
        self.on_branch()
        self.gate_both()
        self.assertEqual(self.run_cli("verify", "record", "m").returncode, 2)


class MultiRepoHooks(MultiRepoBase):
    def setUp(self):
        super().setUp()
        profile = json.loads((self.data / "profile.json").read_text())
        profile["related_repos"] = [{"name": "lib", "path": "../lib"}]
        ravend.save_json(self.data / "profile.json", profile)

    def approved(self):
        self.write_multi()
        self.run_cli("spec", "approve", "m")

    def denied(self, path):
        res = self.hook("pre-edit", tool_name="Write", tool_input={"file_path": str(path)})
        return res.stdout if "deny" in res.stdout else ""

    def test_edit_in_an_approved_neighbour_is_allowed_and_uses_its_protected_paths(self):
        self.assertTrue(self.denied(self.lib / "src" / "lib.js"))  # related, no spec yet: read-only
        self.approved()
        self.assertFalse(self.denied(self.lib / "src" / "lib.js"))
        self.assertIn("secret.txt", self.denied(self.lib / "secret.txt"))
        self.assertFalse(self.denied(self.lib / "src" / "new" / "dir" / "x.js"))

    def test_neighbour_outside_the_approved_set_is_denied_only_for_multi_repo_specs(self):
        other = Path(self.tmp.name) / "other"
        make_repo(other)
        self.lib_profile({}, repo=other)
        self.approved()
        self.assertIn("approved repositories", self.denied(other / "src" / "a.js"))
        ravend.spec_file(self.data, "m").unlink()
        self.write_spec()
        self.assertFalse(self.denied(other / "src" / "a.js"))

    def test_neighbours_are_denied_until_the_runtime_approves_the_repo_set(self):
        other = Path(self.tmp.name) / "other"
        make_repo(other)
        self.lib_profile({}, repo=other)
        body = MULTI_SPEC.format(repos="../other").replace("repo: lib", "repo: other")
        self.write_multi(body=body)  # written, not yet approved
        self.assertIn("approved repositories", self.denied(other / "src" / "a.js"))
        ravend.spec_file(self.data, "m").unlink()
        self.write_spec(tier="large", status="draft")
        self.run_cli("spec", "approve", "s")  # an approval without a repo set (single-repo spec)
        path = ravend.spec_file(self.data, "s")
        path.write_text(path.read_text().replace("branch: feat/s\n", "branch: feat/s\nrepos: ../other\n")
                        .replace("— files: src/sum.js — proves: AC1 — deps: T1", "— repo: other — files: src/lib.js — deps: T1"))
        self.assertIn("approved repositories", self.denied(other / "src" / "a.js"))

    def test_stop_still_gates_the_session_repo_when_it_has_no_task(self):
        body = MULTI_SPEC.format(repos="../lib").replace("- [ ] T2: use it — files", "- [ ] T2: use it — repo: lib — files")
        self.write_multi(body=body)
        self.run_cli("spec", "approve", "m")
        self.run_cli("arm", RAVEND_SESSION_ID="s1")
        (self.repo / "src" / "sum.js").write_text("export const sum = (a, b) => a - b;\n")
        self.assertEqual(json.loads(self.hook("stop").stdout).get("decision"), "block")

    def test_post_edit_formats_with_the_neighbours_formatter(self):
        self.lib_profile({"format": [{"glob": "src/*.js", "run": "echo formatted >> {file}"}]})
        self.approved()
        self.hook("post-edit", tool_name="Edit", tool_input={"file_path": str(self.lib / "src" / "lib.js")})
        self.assertIn("formatted", (self.lib / "src" / "lib.js").read_text())

    def test_stop_runs_the_gate_of_each_changed_repo(self):
        self.lib_profile({"gate": {"fast": [{"name": "lint", "run": "false", "when": ["src/*"]}],
                                   "full": [{"name": "t", "run": "true"}]}})
        self.approved()
        self.run_cli("arm", RAVEND_SESSION_ID="s1")
        (self.lib / "src" / "lib.js").write_text("export const one = 3;\n")
        out = json.loads(self.hook("stop").stdout)
        self.assertEqual(out["decision"], "block")
        self.assertIn("lib", out["reason"])
        shutil.rmtree(self.lib)
        res = self.hook("stop")
        self.assertEqual(res.returncode, 0)
        out = json.loads(res.stdout or "{}")
        self.assertNotEqual(out.get("decision"), "block")
        self.assertIn("not found", out.get("systemMessage", ""))

    def test_session_start_lists_the_spec_repos(self):
        self.approved()
        out = self.hook("session-start").stdout
        self.assertIn(str(self.lib.resolve()), out)
        self.assertIn("/add-dir", out)


if __name__ == "__main__":
    unittest.main()
