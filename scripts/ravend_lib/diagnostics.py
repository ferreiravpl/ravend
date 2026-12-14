"""`ravend doctor`: checks the installation and the project setup and says how to fix each problem."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from .core import PLUGIN_ROOT, data_dir, load_json, load_profile, ravend_home, save_json
from .detection import ci_workflows, detect, shell_commands
from .mcp import integrations, mcp_servers

# --------------------------------------------------------------------------- gate × CI
# What CI runs is the team's definition of "green". The local gate.full should run at least the same checks,
# or "green here, red in CI" becomes routine. The comparison is by tool + subcommand, not by exact text.

SETUP_WORDS = {"echo", "cd", "export", "mkdir", "cp", "mv", "rm", "ls", "cat", "curl", "wget", "sudo", "apt", "apt-get",
               "chmod", "set", "source", "printf", "tee", "test", "[", "true", "unzip", "tar", "if", "then", "else", "fi",
               "for", "do", "done", "while", "env", "sleep", "which", "git", "gh", "aws", "docker", "base64", "jq", "sed",
               "awk", "grep", "eval", "kubectl", "pip", "pip3", "python", "python3", "node", "corepack", "sdk", "exit",
               "local", "return", "case", "esac", "elif", "function", "until", "in", "shift", "trap", "wait", "read",
               "declare", "readonly", "exec", "realpath", "dirname", "basename", "sha256sum", "shasum", "touch", "ln",
               "find", "xargs", "sort", "head", "tail", "wc", "tr", "cut", "date", "mktemp", "pwd", "pushd", "popd",
               "break", "continue"}
# Words that only start the real tool: `fvm flutter test` runs `flutter test`.
WRAPPERS = {"npx", "pnpx", "bunx", "fvm"}
# `docker run` options that take a value, to find the image (whose name is the tool it runs) after them.
DOCKER_VALUE_FLAGS = {"-v", "--volume", "-w", "--workdir", "-e", "--env", "--env-file", "--entrypoint", "--network",
                      "--net", "-u", "--user", "--name", "--platform", "-p", "--publish", "--mount", "-l", "--label",
                      "-m", "--memory", "--cpus", "--add-host"}
TOOL_ALIASES = {"mvnw": "mvn", "gradlew": "gradle", "tofu": "terraform"}
VERSION_QUERY = {"--version", "--help"}
CASE_LABEL_RE = re.compile(r"(?:^|;;|\bcase\s+\S+\s+in)\s*\(?[^\s()|;]*(?:\|[^\s()|;]*)*\)")
SKIP_SUBCOMMANDS = {"terraform": {"init", "apply", "plan", "output", "workspace", "version"},
                    "helm": {"upgrade", "install", "package", "push", "registry", "repo", "dependency", "version"},
                    "npm": {"ci", "install", "i", "publish"}, "pnpm": {"install", "i", "publish"},
                    "yarn": {"install", "publish"}}
MAVEN_PHASES = ["validate", "compile", "test-compile", "test", "package", "integration-test", "verify", "install", "deploy"]
# install/deploy check nothing beyond verify: what they add is publishing, which the gate never does.
MAVEN_LAST_CHECK = "verify"
# Plugins that read or change the build itself (version queries, version bumps), not checks.
MAVEN_TOOLING = ("help:", "versions:", "maven-help-plugin:", "versions-maven-plugin:")
GRADLE_COVERS = {"build": {"build", "check", "test", "assemble", "compileJava", "compileTestJava"}, "check": {"check", "test"}}


def _keys(cmd: str) -> set[str]:
    return {k for part in _segments(cmd) for k in _segment_keys(part)}


def _segments(cmd: str) -> list[str]:
    """The commands of a shell line, split at `;`, `|`, `&&` and `||` outside quotes, arithmetic `(( ))` and
    `case` labels (`a|b)`)."""
    parts = re.split(r"""((?:"[^"]*"|'[^']*'))""", CASE_LABEL_RE.sub(" ", re.sub(r"\(\(.*\)\)", " ", cmd)))
    out = [""]
    for i, part in enumerate(parts):
        pieces = [part] if i % 2 else re.split(r"&&|\|\||[|;]", part)
        out[-1] += pieces[0]
        out += pieces[1:]
    return out


def _docker_run_words(args: list[str]) -> list[str]:
    """`docker run [options] image [args]` as the tool the image runs: `alpine/helm:3 lint` → `helm lint`."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in DOCKER_VALUE_FLAGS else 1
    if i >= len(args):
        return []
    image = args[i].rsplit("/", 1)[-1].split("@")[0].split(":")[0]
    return [image, *args[i + 1:]]


def _words(cmd: str) -> list[str]:
    """Shell words: a quoted part, spaces included, stays in its word (`X='a b'` is one word)."""
    return re.findall(r"""(?:[^\s'"]+|'[^']*'|"[^"]*")+""", cmd)


def _command_words(cmd: str) -> list[str]:
    """Words of a command from the tool on: no variable assignments, subshell parentheses or `!`, no wrappers,
    `docker run` unwrapped. A function definition (`name() {`) has none."""
    words = [w for w in _words(cmd) if not re.match(r"^[A-Za-z_]\w*=", w)]
    if words and words[0].endswith("()"):
        return []
    words = [w.lstrip("(").rstrip(")") for w in words]
    words = [w for w in words if w and w != "!"]
    while words and words[0] in WRAPPERS:
        words = words[1:]
    if words[:2] == ["docker", "run"]:
        return _docker_run_words(words[2:])
    return words


def _tool(word: str) -> str:
    """The command name: no quotes, no folder (`"$TMP/x"` → `x`), aliases resolved; "" when not a name."""
    name = word.strip("'\"").rsplit("/", 1)[-1]
    return TOOL_ALIASES.get(name, name) if re.match(r"^[A-Za-z][\w.+-]*$", name) else ""


def _segment_keys(cmd: str) -> set[str]:
    words = _command_words(cmd)
    tool = _tool(words[0]) if words else ""
    if not tool or tool in SETUP_WORDS or VERSION_QUERY & set(words):
        return set()
    rest = [w for w in words[1:] if not w.startswith("-") and "=" not in w]
    if tool == "mvn":
        profiles = sorted({p for w in words if w.startswith("-P") for p in w[2:].split(",") if p}
                          | ({"native"} if any(re.match(r"-D(native|quarkus\.native\.enabled=true|quarkus\.package\.type=native)", w)
                                               for w in words) else set()))
        tag = f" [{','.join(profiles)}]" if profiles else ""
        phases = [_checking_phase(w) for w in rest if w in MAVEN_PHASES]
        keys = {f"mvn {w}{tag}" for w in rest if ":" in w and not w.startswith("$") and not _maven_tooling(w)}
        return keys | ({f"mvn {max(phases, key=MAVEN_PHASES.index)}{tag}"} if phases else set())
    if tool == "gradle":
        return {f"gradle {w.split(':')[-1]}" for w in rest if re.match(r"^[\w:-]+$", w)}
    sub = rest[0] if rest and re.match(r"^[a-z][\w:-]*$", rest[0]) else ""
    if tool in ("npm", "pnpm", "yarn") and sub == "run" and len(rest) > 1:
        sub = rest[1]
    if sub in SKIP_SUBCOMMANDS.get(tool, set()):
        return set()
    return {f"{tool} {sub}".strip()}


def _checking_phase(phase: str) -> str:
    last = MAVEN_PHASES.index(MAVEN_LAST_CHECK)
    return phase if MAVEN_PHASES.index(phase) <= last else MAVEN_LAST_CHECK


def _maven_tooling(goal: str) -> bool:
    return any(goal.startswith(t) or f":{t}" in goal for t in MAVEN_TOOLING)


def _covered(key: str, gate_keys: set[str]) -> bool:
    if key in gate_keys:
        return True
    tool, _, sub = key.partition(" ")
    if tool == "mvn":
        phase, _, tag = sub.partition(" ")
        if phase not in MAVEN_PHASES:
            return False
        for k in gate_keys:
            g_tool, _, g_sub = k.partition(" ")
            g_phase, _, g_tag = g_sub.partition(" ")
            if g_tool == "mvn" and g_tag == tag and g_phase in MAVEN_PHASES \
                    and MAVEN_PHASES.index(g_phase) >= MAVEN_PHASES.index(phase):
                return True
        return False
    if tool == "gradle":
        return any(sub in GRADLE_COVERS.get(k[7:], ()) for k in gate_keys if k.startswith("gradle "))
    return False


def _ci_commands(root: Path) -> list[tuple[str, str]]:
    """(command, where it comes from) of what CI runs. A reusable workflow counts only where a workflow calls it."""
    out = []
    for wf in ci_workflows(root):
        if not wf["reusable"]:
            out += [(cmd, wf["file"]) for cmd in wf["runs"]]
        for called in wf["called"]:
            out += [(cmd, f"{wf['file']} → {called['file']}") for cmd in called["runs"]]
    return out


def _script_keys(cwd: Path, run: str) -> set[str]:
    """Keys of a gate step that runs a script (`bash <file> ...`): what the script runs."""
    words = run.split()
    if len(words) < 2 or words[0] not in ("bash", "sh"):
        return set()
    script = Path(os.path.expanduser(words[1]))
    script = script if script.is_absolute() else cwd / script
    if not script.is_file():
        return set()
    return {k for cmd in shell_commands(script.read_text(errors="replace").splitlines()) for k in _keys(cmd)}


def _gate_full_steps(profile: dict) -> list[dict]:
    return (profile.get("gate") or {}).get("full") or []


def ci_drift(root: Path, profile: dict) -> list[str]:
    """CI commands (tool + subcommand) that no gate.full step runs."""
    gate_keys = {k for step in _gate_full_steps(profile)
                 for k in _keys(step.get("run") or "") | _script_keys(root / step.get("cwd", "."), step.get("run") or "")}
    missing: dict[str, str] = {}
    for cmd, source in _ci_commands(root):
        for key in _keys(cmd):
            if not _covered(key, gate_keys):
                missing.setdefault(key, source)
    return [f"`{k}` ({f})" for k, f in missing.items()]


def unread_ci(root: Path) -> list[str]:
    """Reusable workflows the CI calls that are neither in this repo nor cloned next to it."""
    return [call for wf in ci_workflows(root) for call in wf["unresolved"]]


def native_gap(root: Path, profile: dict) -> list[str]:
    """Modules whose build has a native profile while neither gate.full nor CI builds the native image:
    a failure only the native image has (reflection, resources) would first show in production."""
    shipping = [m for m in detect(root)["modules"] if m.get("native_profiles")]
    native_ids = {"native"} | {p for m in shipping for p in m["native_profiles"]}
    runs = [step.get("run") or "" for step in _gate_full_steps(profile)] + [cmd for cmd, _ in _ci_commands(root)]
    if any(_builds_native(cmd, native_ids) for cmd in runs):
        return []
    return [f"-P{m['native_profiles'][0]} em {m['path']}" for m in shipping]


def _builds_native(cmd: str, native_ids: set[str]) -> bool:
    return any(native_ids & set(key.partition("[")[2].rstrip("]").split(",")) for key in _keys(cmd))

# --------------------------------------------------------------------------- doctor

def _check(name: str, ok: bool | None, detail: str, fix: str = "") -> dict:
    return {"check": name, "status": "ok" if ok else ("warn" if ok is None else "fail"), "detail": detail, "fix": fix}


# Shell syntax and builtins a step may start with: the program it runs comes later, so there is nothing to look up.
SHELL_SYNTAX = {"for", "if", "while", "until", "case", "cd", "[", "[[", "test", "export", "set", "source", ".",
                "true", "false", ":", "exec", "eval", "command", "time", "echo", "printf"}


def _program(run: str) -> str:
    """The program a gate step starts, past `VAR=value` assignments; "" when it starts with shell syntax or a
    placeholder."""
    words = [w for w in _words(_segments(run)[0]) if not re.match(r"^[A-Za-z_]\w*=", w)]
    if not words or words[0] in SHELL_SYNTAX or words[0].startswith(("{", "(")):
        return ""
    return os.path.expandvars(os.path.expanduser(words[0]))


def _ci_checks(root: Path, profile: dict) -> list[dict]:
    drift, unread = ci_drift(root, profile), unread_ci(root)
    checks = []
    if drift or not unread:
        checks.append(_check("gate × CI", not drift or None,
                             "o CI roda e o gate full não: " + ", ".join(drift[:6]) if drift else
                             "o gate full cobre o que o CI roda",
                             "inclua esses passos no gate.full (rode /ravend:init → comandos do gate) para "
                             "não descobrir o vermelho só no PR" if drift else ""))
    if unread:
        checks.append(_check("gate × CI", None, "o CI chama workflows que não dá para ler daqui: " + ", ".join(unread),
                             "clone o repositório deles ao lado deste para o doctor conferir o que eles rodam"))
    return checks


def _plugin_manifest() -> dict:
    return load_json(PLUGIN_ROOT / ".claude-plugin" / "plugin.json", {}) or {}


def _plugin_version() -> str:
    return _plugin_manifest().get("version", "?")


# Update check: the published version and changelog are read from the plugin's repository (main branch),
# at most once per UPDATE_TTL_SECONDS, never blocking a session for more than UPDATE_TIMEOUT_SECONDS.
UPDATE_COMMAND = "claude plugin marketplace update ravend && claude plugin update ravend@ravend"
UPDATE_TTL_SECONDS = 12 * 3600
FAILED_CHECK_TTL_SECONDS = 3600
UPDATE_TIMEOUT_SECONDS = 2
MAX_CHANGE_LINES = 12
_CHANGELOG_HEADING = re.compile(r"^##\s*\[?v?(\d+\.\d+\.\d+)")
_CHANGELOG_ITEM = re.compile(r"^\s*[-*]\s+(.+)")


def _version_key(version: str) -> tuple:
    return tuple(int(part) for part in re.findall(r"\d+", version)[:3])


def _published_base_url() -> str | None:
    """Raw-file URL of the plugin's main branch; RAVEND_UPDATE_URL overrides it (tests, mirrors)."""
    override = os.environ.get("RAVEND_UPDATE_URL")
    if override:
        return override.rstrip("/")

    github = re.match(r"https://github\.com/([^/]+/[^/#?]+?)(?:\.git)?/?$", _plugin_manifest().get("repository", ""))
    if not github:
        return None

    return f"https://raw.githubusercontent.com/{github.group(1)}/main"


def _download_text(url: str) -> str:
    with urllib.request.urlopen(url, timeout=UPDATE_TIMEOUT_SECONDS) as response:
        return response.read().decode("utf-8")


def _fetch_published(base_url: str) -> dict | None:
    try:
        version = json.loads(_download_text(base_url + "/.claude-plugin/plugin.json")).get("version")
    except (OSError, ValueError):
        return None

    try:
        changelog = _download_text(base_url + "/CHANGELOG.md")
    except (OSError, ValueError):
        changelog = ""

    return {"version": version, "changelog": changelog}


def _published_release() -> dict | None:
    """{"version", "changelog"} of the published plugin, cached in RAVEND_HOME; None when it cannot be known."""
    cache_file = ravend_home() / "update-check.json"
    cached = load_json(cache_file, {}) or {}
    ttl = UPDATE_TTL_SECONDS if cached.get("published") else FAILED_CHECK_TTL_SECONDS
    if time.time() - cached.get("checked_at", 0) < ttl:
        return cached.get("published")

    base_url = _published_base_url()
    published = _fetch_published(base_url) if base_url else None
    try:
        save_json(cache_file, {"checked_at": time.time(), "published": published})
    except OSError:
        pass

    return published


def changes_since(changelog: str, installed: str, published: str) -> list[str]:
    """One "<version> — <change>" line per changelog item newer than `installed`, up to `published`."""
    lines, version = [], None
    for line in changelog.splitlines():
        heading = _CHANGELOG_HEADING.match(line)
        if heading:
            version = heading.group(1)
            continue

        item = _CHANGELOG_ITEM.match(line)
        if item and version and _version_key(installed) < _version_key(version) <= _version_key(published):
            lines.append(f"{version} — {item.group(1).strip()}")

    return lines[:MAX_CHANGE_LINES]


def available_update() -> dict | None:
    """{"installed", "published", "changes"} when a newer Ravend is published; None otherwise or when unknown."""
    installed = _plugin_version()
    published = _published_release()
    if not published or not published.get("version"):
        return None

    if _version_key(published["version"]) <= _version_key(installed):
        return None

    changes = changes_since(published.get("changelog") or "", installed, published["version"])
    return {"installed": installed, "published": published["version"], "changes": changes}


def _update_check() -> dict:
    update = available_update()
    if not update:
        return _check("atualização", True, "nenhuma versão mais nova publicada (ou sem rede)")

    detail = f"instalada {update['installed']}, publicada {update['published']}"
    detail += "".join(f"\n          {change}" for change in update["changes"])
    return _check("atualização", None, detail, f"{UPDATE_COMMAND} e reinicie o Claude Code")


def doctor(root: Path | None, probe: bool = True) -> list[dict]:
    checks = [_check("python", sys.version_info >= (3, 8), sys.version.split()[0], "instale Python 3.8+"),
              _check("git", bool(shutil.which("git")), shutil.which("git") or "não encontrado", "instale o git"),
              _check("claude", bool(shutil.which("claude")), shutil.which("claude") or "não encontrado",
                     "necessário para `ravend auto`; instale o Claude Code CLI"),
              _check("plugin", True, f"Ravend {_plugin_version()} em {PLUGIN_ROOT}")]
    if probe:
        checks.append(_update_check())
    if not root:
        checks.append(_check("repositório", False, "fora de um repositório git", "rode dentro do repositório do projeto"))
        return checks
    d = data_dir(root)
    try:
        d.mkdir(parents=True, exist_ok=True)
        probe_file = d / ".write-test"
        probe_file.write_text("x")
        probe_file.unlink()
        checks.append(_check("dados locais", True, str(d)))
    except OSError as exc:
        checks.append(_check("dados locais", False, f"{d}: {exc.strerror}", "verifique permissões ou defina RAVEND_HOME"))
    profile = load_profile(root)
    if not profile:
        checks.append(_check("perfil", False, "este repositório ainda não foi configurado", "rode /ravend:init"))
    else:
        checks.append(_check("perfil", True, str(d / "profile.json")))
        for mode in ("fast", "full"):
            steps = (profile.get("gate") or {}).get(mode) or []
            if not steps:
                checks.append(_check(f"gate {mode}", False, "nenhum passo configurado", "rode /ravend:init"))
                continue
            missing = []
            for step in steps:
                word = _program(step.get("run") or "")
                cwd = root / step.get("cwd", ".")
                if word and not (shutil.which(word) or (cwd / word).exists()):
                    missing.append(f"{step.get('name', 'passo')}: `{word}` não encontrado em ./{step.get('cwd', '.')}")
            checks.append(_check(f"gate {mode}", not missing, "; ".join(missing) or f"{len(steps)} passo(s)",
                                 "corrija o comando no profile.json ou rode /ravend:init" if missing else ""))
        if ci_workflows(root):
            checks += _ci_checks(root, profile)
        native = native_gap(root, profile)
        if native:
            checks.append(_check("native", None, "o build tem perfil native (" + ", ".join(native) +
                                 ") e nem o gate full nem o CI constroem a imagem",
                                 "inclua no gate.full um passo que rode os testes de integração com esse perfil "
                                 "(ex.: `./mvnw verify -P<perfil>`): uma falha só do native aparece em produção"))
        chosen = integrations(profile)
        if chosen:
            known = {r["name"]: r for r in mcp_servers(root, probe=probe)}
            for role, info in chosen.items():
                for server in info["servers"]:
                    row = known.get(server)
                    if not row:
                        checks.append(_check(f"MCP {role}", False, f"`{server}` não está configurado",
                                             "rode /ravend:init e escolha de novo"))
                    elif probe and row.get("status") and "connect" in row["status"].lower() and "fail" not in row["status"].lower():
                        checks.append(_check(f"MCP {role}", True, f"{server} conectado"))
                    else:
                        checks.append(_check(f"MCP {role}", None, f"{server}: {row.get('status') or 'status desconhecido'}",
                                             "confira com `claude mcp list` ou reautentique o servidor"))
        if "git" not in chosen:
            gh = shutil.which("gh")
            authed = gh and subprocess.run(["gh", "auth", "status"], capture_output=True).returncode == 0
            checks.append(_check("gh", bool(authed) or None, "autenticado" if authed else
                                 ("não autenticado" if gh else "não instalado"),
                                 "" if authed else "necessário para abrir PRs: gh auth login"))
    on_path = shutil.which("ravend")
    checks.append(_check("comando ravend", bool(on_path) or None, on_path or "não instalado",
                         "" if on_path else f"opcional: python3 {PLUGIN_ROOT}/scripts/ravend.py install-cli"))
    return checks


def print_doctor(checks: list[dict]) -> int:
    marks = {"ok": " ok  ", "warn": "aviso", "fail": "ERRO "}
    for c in checks:
        print(f"  [{marks[c['status']]}] {c['check']}: {c['detail']}")
        if c["fix"] and c["status"] != "ok":
            print(f"          → {c['fix']}")
    fails = sum(1 for c in checks if c["status"] == "fail")
    warns = sum(1 for c in checks if c["status"] == "warn")
    print("Tudo certo." if not fails and not warns else f"{fails} erro(s), {warns} aviso(s).")
    return 1 if fails else 0
