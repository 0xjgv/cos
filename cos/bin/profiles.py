"""Session profiles: one directory per profile, holding PROFILE.md (frontmatter, then the profile's terms).

`profiles.py resolve [<name>] [--harness <spec>] [--worktree <dir>]` prints the launch cos start needs, as JSON.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
DEFAULT_HARNESS = "claude:opus:medium"
EFFORTS = ("low", "medium", "high", "xhigh", "max")
# shortcut: hand map, update when a model ships.
CLAUDE_MODELS = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5",
                 "haiku": "claude-haiku-5-5"}
# Skills every lead may need whatever its profile: the capture skills the lead terms (agents/lead.md) name,
# and `teammates`. A profile's skills list never turns them off.
BASE_SKILLS = ("agent-browser", "agent-browser-core", "teammates")
CLAUDE_ONLY = ("skills", "plugins", "memory", "permission_mode")


class Error(Exception):
    pass


def user_config():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "cos"


def roots():
    """The profile directories, the user's first: a user profile wins on a name clash."""
    return [(user_config() / "profiles", True), (PKG / "agents/profiles", False)]


def find(name):
    if NAME.fullmatch(name):
        for root, _ in roots():
            if (root / name / "PROFILE.md").is_file():
                return root / name / "PROFILE.md"
    raise Error(f"no profile '{name}': cos profiles lists them")


def parse(path):
    """Read the frontmatter and terms. Split skill, plugin and inline lists on commas."""
    text = path.read_text()
    head, sep, body = text.partition("\n---\n")
    if not text.startswith("---\n") or not sep:
        raise Error(f"no frontmatter between --- lines in {path}")
    meta = {}
    for line in head.splitlines()[1:]:
        key, sep, value = line.partition(":")
        if not sep:
            raise Error(f"frontmatter line is not 'key: value' in {path}: {line}")
        meta[key.strip()] = value.strip()
    for key in ("skills", "plugins", "inline"):
        if key in meta:
            meta[key] = [v.strip() for v in meta[key].split(",") if v.strip()]
    if not body.strip():
        raise Error(f"no terms in {path}")
    return meta, body


def listing():
    """Every profile, sorted by name; a user profile hides a packaged one of the same name."""
    seen = {}
    for root, user in roots():
        for path in sorted(root.glob("*/PROFILE.md")) if root.is_dir() else ():
            name = path.parent.name
            if NAME.fullmatch(name) and name not in seen:
                seen[name] = {"name": name, "path": str(path), "user": user}
    return [seen[n] for n in sorted(seen)]


def parse_harness(spec):
    """`harness:model[:effort]`, as dx-go's agent specs without the `@`; effort defaults to medium."""
    parts = [p.strip() for p in spec.split(":")]
    if not 2 <= len(parts) <= 3:
        raise Error(f"invalid harness spec '{spec}': expected harness:model[:effort]")
    if "" in parts:
        raise Error(f"invalid harness spec '{spec}': empty segment")
    harness, model, effort = parts[0].lower(), parts[1], parts[2] if len(parts) == 3 else "medium"
    if harness not in ("claude", "codex"):
        raise Error(f"unknown harness '{parts[0]}'. Use one of: claude, codex")
    if effort not in EFFORTS:
        raise Error(f"invalid harness spec '{spec}': effort must be one of {', '.join(EFFORTS)}")
    model_id = CLAUDE_MODELS.get(model, model) if harness == "claude" else model
    if harness == "claude" and not model_id.startswith("claude-"):
        raise Error(f"unknown claude model '{model}': use {', '.join(CLAUDE_MODELS)} or a claude-* ID")
    if harness == "codex" and not model_id.startswith("gpt-"):
        raise Error(f"unknown codex model '{model}': use a gpt-* ID")
    return {"harness": f"{harness}:{model}:{effort}", "kind": harness, "model": model_id, "effort": effort}


def state_root():
    return Path(os.environ.get("COS_STATE") or
                Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def config_dir():
    return Path(os.environ.get("COS_LEAD_CONFIG") or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def installed_plugins(config):
    try:
        return json.loads((config / "plugins/installed_plugins.json").read_text()).get("plugins") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def settings(meta, name, path, worktree, config):
    """Claude Code settings to layer over the user's settings for this session."""
    out = {}
    if "skills" in meta:
        keep = set(meta["skills"]) | set(BASE_SKILLS)
        skill_dirs = [config / "skills"]
        if worktree:
            cwd = Path(worktree).resolve()
            parents = (cwd, *cwd.parents)
            root = next((p for p in parents if (p / ".git").exists()), cwd)
            skill_dirs.extend(p / ".claude/skills" for p in parents[:parents.index(root) + 1])
        found = set()
        for directory in skill_dirs:
            if directory.is_dir():
                found |= {p.name for p in directory.iterdir() if (p / "SKILL.md").is_file()}
        out["skillOverrides"] = {s: "off" for s in sorted(found - keep)}
    if "plugins" in meta:
        out["enabledPlugins"] = {p: p in meta["plugins"]
                                 for p in sorted(set(installed_plugins(config)) | set(meta["plugins"]))}
    memory = Path(meta["memory"]).expanduser() if meta.get("memory") else state_root() / "profiles" / name / "memory"
    if meta.get("memory", "").startswith("./") and path.parent.parent == roots()[0][0]:
        memory = path.absolute().parent / memory
    if not memory.is_absolute():
        raise Error(f"profile {name}: memory must be an absolute path: {meta['memory']}")
    # shortcut: sessions of one profile running at once write this memory unlocked; add a lock if their writes collide.
    out["autoMemoryDirectory"] = str(memory)
    return out


def plugin_dir(name, plugins, config):
    """The first plugin's user-scope install path, for the terms' PLUGIN; every plugin must be installed."""
    installed, first = installed_plugins(config), ""
    for plugin in plugins:
        found = [i.get("installPath") for i in installed.get(plugin) or () if isinstance(i, dict) and i.get("scope") == "user"]
        # The path goes into a sed replacement, where # ends it and & and \ are read.
        if not found or not found[0] or not Path(found[0]).is_dir() or re.search(r"[#&\\]", found[0]):
            raise Error(f"profile {name} needs the Claude Code plugin {plugin}: claude plugin install {plugin}")
        first = first or found[0]
    return first


def codex_plugin_dir(name, plugin, worktree, config):
    match = re.fullmatch(r"([a-zA-Z0-9][a-zA-Z0-9_-]*)@([a-zA-Z0-9][a-zA-Z0-9_-]*)", plugin)
    if not match:
        raise Error(f"profile {name}: codex_plugin must be plugin@marketplace: {plugin}")
    slug, marketplace = match.groups()
    config = Path(config or os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    config = (Path(worktree or ".") / config).resolve()
    try:
        result = subprocess.run(["codex", "plugin", "list", "--marketplace", marketplace, "--json"],
                                cwd=worktree, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                check=True, timeout=10, env=dict(os.environ, CODEX_HOME=str(config)))
        installed = json.loads(result.stdout)["installed"]
        if not isinstance(installed, list):
            raise ValueError("expected an installed plugin list")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise Error(f"profile {name}: cannot read installed plugins; check `codex plugin list --marketplace {marketplace}`")
    for entry in installed:
        if not isinstance(entry, dict) or entry.get("pluginId") != plugin or entry.get("enabled") is not True:
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", version):
            raise Error(f"profile {name}: no valid installed version for Codex plugin {plugin}")
        # The CLI's source.path is the marketplace checkout. Codex loads the versioned cache.
        cache = str(config / "plugins/cache" / marketplace / slug / version)
        if re.search(r"[#&\\\n]", cache):
            raise Error(f"profile {name}: cannot substitute Codex plugin path: {cache!r}")
        if not Path(cache).is_dir():
            raise Error(f"profile {name}: Codex plugin {plugin} is missing its installed cache at {cache}")
        return cache
    raise Error(f"profile {name} needs the installed and enabled Codex plugin {plugin}")


def inline_files(name, entries, plugin):
    """The files whose text follows the terms, so it rides the system prompt and outlasts a context summary."""
    found = []
    for entry in entries:
        if entry.startswith("PLUGIN/") and not plugin:
            raise Error(f"profile {name}: {entry} requires a plugin")
        file = Path(plugin + entry[len("PLUGIN"):] if entry.startswith("PLUGIN/") else entry)
        if not file.is_absolute() or not file.is_file():
            raise Error(f"profile {name}: no file {file} to inline")
        found.append(str(file))
    return found


def resolve(name="", harness=None, worktree=None, *, config=None):
    meta, path, terms = {}, None, ""
    if name:
        path = find(name)
        meta, terms = parse(path)
    out = parse_harness(harness or meta.get("harness") or DEFAULT_HARNESS)
    out.update(name=name, path=str(path or ""), terms=terms, plugin_dir="", settings={}, inline=[],
               permission_mode=meta.get("permission_mode", ""))
    if not name:
        return out
    if out["kind"] != "claude":
        given = [k for k in CLAUDE_ONLY if k in meta]
        if given:
            raise Error(f"profile {name}: {', '.join(given)} apply to claude harnesses only, not {out['harness']}")
        if "codex_plugin" in meta:
            out["plugin_dir"] = codex_plugin_dir(name, meta["codex_plugin"], worktree, config)
    else:
        if "codex_plugin" in meta:
            raise Error(f"profile {name}: codex_plugin applies to codex harnesses only, not {out['harness']}")
        config = Path(config) if config else config_dir()
        out["plugin_dir"] = plugin_dir(name, meta.get("plugins") or (), config)
        out["settings"] = settings(meta, name, path, worktree, config)
    out["inline"] = inline_files(name, meta.get("inline") or (), out["plugin_dir"])
    return out


def trust_claude(worktree, config):
    path = Path(config or Path.home()).expanduser() / ".claude.json"
    try:
        settings = json.loads(path.read_text())
    except FileNotFoundError:
        settings = {}
    if not isinstance(settings, dict) or not isinstance(settings.get("projects", {}), dict):
        raise Error(f"invalid Claude Code settings in {path}")
    project = settings.setdefault("projects", {}).setdefault(worktree, {})
    if not isinstance(project, dict):
        raise Error(f"invalid Claude Code project settings in {path}: {worktree}")
    if project.get("hasTrustDialogAccepted"):
        return
    project["hasTrustDialogAccepted"] = True
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as tmp:
        try:
            json.dump(settings, tmp, indent=2, ensure_ascii=False)
            tmp.close()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def toml_string(value):
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


CLAIM_EVENTS = ("SessionStart", "SessionEnd", "Stop", "PostToolUse")
LEAD_ENV_OVERRIDES = ("COS_RESTATE_INGRESS", "COS_RESTATE_ADMIN", "COS_STATE",
                      "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
                      "SSH_AUTH_SOCK", "GH_CONFIG_DIR", "GH_HOST", "GH_REPO", "REASON_NETWORK", "REASON_NETWORK_HOME")


def claude_lead_hooks():
    command = {"type": "command", "command": "cos claim-hook"}
    hooks = {event: [{"hooks": [command]}] for event in CLAIM_EVENTS}
    hooks["PostToolUse"][0]["matcher"] = "Bash"
    return hooks


def hc_argv(spec, worktree, name, native, resume, packet, terms, env):
    """Launch a native interactive harness from a Herdr terminal with the lead's own environment."""
    kind = spec["kind"]
    executable = shutil.which(kind, path=env["PATH"])
    if not executable:
        raise Error(f"{kind} is required on PATH")
    command = [executable]
    if kind == "claude":
        settings = dict(spec["settings"], crossSessionInbound="accept", hooks=claude_lead_hooks())
        if settings.get("autoMemoryDirectory"):
            Path(settings["autoMemoryDirectory"]).mkdir(parents=True, exist_ok=True)
        trust_claude(worktree, env.get("CLAUDE_CONFIG_DIR"))
        command += ["--name", name, "--resume" if resume else "--session-id", native, "--model", spec["model"],
                    "--effort", spec["effort"], "--settings", json.dumps(settings),
                    "--permission-mode", "bypassPermissions"]
        if terms:
            command += [f"--append-system-prompt={terms}"]
        command += ["--disallowedTools", "Artifact", "Workflow", "ScheduleWakeup", "AskUserQuestion", "SendFeedback"]
    else:
        if resume:
            command.append("resume")
        command += ["--no-daemon", "--dangerously-bypass-hook-trust", "-m", spec["model"],
                    "-c", "model_reasoning_effort=" + toml_string(spec["effort"]),
                    "-c", "projects={" + toml_string(worktree) + '={trust_level="trusted"}}']
        for event in CLAIM_EVENTS:
            matcher = 'matcher="Bash",' if event == "PostToolUse" else ""
            command += ["-c", f'hooks.{event}=[{{{matcher}hooks=[{{type="command",command="cos claim-hook codex"}}]}}]']
        if terms:
            command += ["-c", "developer_instructions=" + toml_string(terms)]
        for key, value in env.items():
            command += ["-c", f"shell_environment_policy.set.{key}=" + toml_string(value)]
    command += ["--"]
    if kind == "codex" and resume:
        command.append(native)
    command.append(packet)
    # Start with the caller's routing and account choices. GitHub credentials come from the repo-aware gh shim.
    unset = (*LEAD_ENV_OVERRIDES, "HC_SESSION", "HC_SOCKET", "GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN",
             "GITHUB_ENTERPRISE_TOKEN", "COS_GH", "COS_LEAD_CONFIG", "COS_RUNNER", "REX_BLOCK", "REX_SESSION", "REX_SERVER",
             "REX_AGENTS_RECORD", "CLAUDECODE",
             "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "CLAUDE_CONFIG_DIR",
             "CODEX_HOME", "CLAUDE_CODE_EXPERIMENTAL_CODE_MODE")
    # Herdr supplies HC_TERMINAL_ID once it allocates the terminal. Pass it to Codex's tool shells at exec.
    if kind == "codex":
        wrapper = 'harness=$1; shift; exec "$harness" -c "shell_environment_policy.set.HC_TERMINAL_ID=\\\"$HC_TERMINAL_ID\\\"" "$@"'
        command = ["/bin/sh", "-c", wrapper, "cos", *command]
    return ["/usr/bin/env", *(part for key in unset for part in ("-u", key)),
            *(f"{key}={value}" for key, value in env.items()), *command]


def main(argv):
    usage = "usage: profiles.py resolve [<name>] [--harness <spec>] [--worktree <dir>]"
    if not argv or argv[0] != "resolve":
        print(usage, file=sys.stderr)
        return 2
    name, opts, rest = "", {}, argv[1:]
    while rest:
        if rest[0] in ("--harness", "--worktree") and len(rest) >= 2:
            opts[rest[0][2:]], rest = rest[1], rest[2:]
        elif not name and not rest[0].startswith("-"):
            name, rest = rest[0], rest[1:]
        else:
            print(usage, file=sys.stderr)
            return 2
    try:
        print(json.dumps(resolve(name, opts.get("harness"), opts.get("worktree"))))
    except (Error, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
