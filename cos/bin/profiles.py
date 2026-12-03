"""Session profiles: one directory per profile, holding PROFILE.md (frontmatter, then the profile's terms), and
optionally an overlay per harness kind, `on-claude.md` or `on-codex.md`: its keys merge over PROFILE.md's and its terms follow
them when a launch runs on that harness. A profile with overlays runs on their harnesses alone.

`profiles.py resolve [<name>] [--harness <spec>] [--worktree <dir>] [--task -]` prints the launch cos start needs, as
JSON, for profile <name> (the lead when none); `--task -` reads the task's `ledger show --json` from stdin, for the
efforts a human allowed it.
"""
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
DEFAULT_HARNESS = "claude:opus:medium"
LEAD = "lead"  # the profile of a lead whose cos start names none
# shortcut: the profiles open tasks recorded before poteto became the lead, as (profile, harness when the task records
# none); drop one once no open task records it.
ALIASES = {"poteto": (LEAD, None), "poteto-sol": (LEAD, "codex:gpt-6.2-sol:high")}
KINDS = ("claude", "codex")
AGY = ("cos launches agy only as a chief: rex-agents cannot launch, resume or revive an agy session (it takes "
       "only claude-* and gpt-* models); the cos repo's docs/experiments/harness-conformance.md has the probes")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")  # the grammar, and the limits' rank
# The human's caps when ~/.config/cos/limits.json is absent: fnmatch patterns on the resolved model ID. Astra runs at
# max for the packaged reviewer teammate (cos/agents/teammates/reviewer.md).
LIMITS = {"version": 1, "max_effort": {"claude-fable-*": "high", "gpt-6.2-astra*": "max", "*": "xhigh"}}
# shortcut: models their maker no longer serves; add one when it retires.
RETIRED = ("claude-2*", "claude-instant-*", "claude-3-*")
# shortcut: hand map, update when a model ships.
CLAUDE_MODELS = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5",
                 "haiku": "claude-haiku-5-5"}
# Skills every lead may need whatever its profile: the capture skills the lead terms (agents/lead.md) name,
# and `teammates`. A profile's skills list never turns them off.
BASE_SKILLS = ("agent-browser", "agent-browser-core", "teammates")
CLAUDE_ONLY = ("skills", "skills_on", "plugins", "permission_mode")
# shortcut: the choices `claude --help` lists for --permission-mode; update when Claude Code adds one.
PERMISSION_MODES = ("acceptEdits", "auto", "bypassPermissions", "dontAsk", "manual", "plan")


class Error(Exception):
    pass


class ModeError(Error):
    """An unknown permission_mode: profiles.py resolve exits 3, so cos start --recover can refuse it alone."""


class Unavailable(Error):
    """A retired model: profiles.py resolve exits 4, so cos start --recover asks the human before it resumes."""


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
    """Read the frontmatter and terms. Split the skills, skills_on, plugins and inline lists on commas. An overlay may
    hold keys alone; PROFILE.md needs terms."""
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
    # Before the terms and every other field, so cos start --recover tells this error from the rest.
    mode = meta.get("permission_mode")
    if mode and mode not in PERMISSION_MODES:
        raise ModeError(f"profile {path.parent.name}: unknown permission_mode '{mode}': "
                        f"use one of {', '.join(PERMISSION_MODES)}")
    for key in ("skills", "skills_on", "plugins", "inline"):
        if key in meta:
            meta[key] = [v.strip() for v in meta[key].split(",") if v.strip()]
    if path.name == "PROFILE.md" and not body.strip():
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
    if harness in ("agy", "antigravity"):
        raise Error(AGY)
    if harness not in KINDS:
        raise Error(f"unknown harness '{parts[0]}'. Use one of: {', '.join(KINDS)}")
    # `none` and `minimal` are Codex's alone: `claude --effort` takes neither.
    efforts = [e for e in EFFORTS if harness == "codex" or e not in ("none", "minimal")]
    if effort not in efforts:
        raise Error(f"invalid harness spec '{spec}': effort must be one of {', '.join(efforts)}")
    model_id = CLAUDE_MODELS.get(model, model) if harness == "claude" else model
    if harness == "claude" and not model_id.startswith("claude-"):
        raise Error(f"unknown claude model '{model}': use {', '.join(CLAUDE_MODELS)} or a claude-* ID")
    if harness == "codex" and not model_id.startswith("gpt-"):
        raise Error(f"unknown codex model '{model}': use a gpt-* ID")
    return {"harness": f"{harness}:{model}:{effort}", "kind": harness, "model": model_id, "effort": effort}


def retired(model):
    return any(fnmatch.fnmatchcase(model, pattern) for pattern in RETIRED)


def unavailable_text(task, model):
    """The ask to the human when a relaunch's model is retired; cos start --recover and cos revive file it."""
    return (f"{model} is retired, so the relaunch of {task} stopped; reply with the harness to relaunch on, then the "
            f"chief sets model= and effort= on the task and reruns cos start --recover {task}")


def limits():
    """The limits file's path and its caps, {pattern: effort}: the human's file, else LIMITS."""
    path = user_config() / "limits.json"
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        data = LIMITS
    except (OSError, ValueError) as e:
        raise Error(f"cannot read the limits in {path}, so cos launches nothing: {e}")
    version = data.get("version") if isinstance(data, dict) else None
    caps = data.get("max_effort") if type(version) is int and version == 1 else None  # JSON true is no version
    if not isinstance(caps, dict) or not all(cap in EFFORTS for cap in caps.values()):
        raise Error(f"malformed limits in {path}, so cos launches nothing: want "
                    f"{{\"version\": 1, \"max_effort\": {{\"<model pattern>\": \"<{'|'.join(EFFORTS)}>\"}}}}")
    return path, caps


def approved(task):
    """The (pattern, effort) pairs a human allowed for this task: each `limit_override=<pattern>:<effort>` in an ask to
    the human, with no options, that a human decision (cos decide) approved with no reason. A task field grants
    nothing, nor an ask with options (cos queue records picking any of them as an approve), nor an approve with a
    reason (the chief's AskUserQuestion records the human's own text as one)."""
    history = (task or {}).get("history") or []
    asks = {e.get("seq"): e.get("text") or "" for e in history
            if e.get("kind") == "ask" and e.get("to") == "human" and not e.get("options")}
    return [(pattern, effort) for e in history
            if e.get("kind") == "decision" and e.get("by") == "human" and e.get("verdict") == "approve"
            and not e.get("reason") and e.get("n") in asks
            for pattern, effort in re.findall(r"limit_override=(\S+):([a-z]+)", asks[e["n"]]) if effort in EFFORTS]


def check_limits(model, effort, task):
    """Refuses the model at an effort over its cap: the highest effort a human allowed this task for it, else the
    strictest rule that matches it, where a pattern that is exactly `*` caps only a model no other pattern matches."""
    path, caps = limits()
    grants = [(p, cap) for p, cap in approved(task) if fnmatch.fnmatchcase(model, p)]
    if grants:
        pattern, cap = max(grants, key=lambda g: EFFORTS.index(g[1]))
        rules = [(f"limit_override={pattern}:{cap}, approved for this task", pattern, cap)]
    else:
        matched = [p for p in caps if p != "*" and fnmatch.fnmatchcase(model, p)] or [p for p in caps if p == "*"]
        rules = [(f"{p}:{caps[p]}", p, caps[p]) for p in matched]
    broken = sorted((r for r in rules if EFFORTS.index(r[2]) < EFFORTS.index(effort)), key=lambda r: EFFORTS.index(r[2]))
    if broken:
        pattern = model if broken[0][1] == "*" else broken[0][1]
        ask = (f'ledger ask {(task or {}).get("id") or "<task>"} "limit_override={pattern}:{effort} {model} at {effort}: '
               f'<why>" --to human')
        raise Error(f"{model} at effort {effort} is over the limits in {path}: {', '.join(r[0] for r in broken)}; "
                    f"only the human allows more, for one task: {ask}")


def state_root():
    return Path(os.environ.get("COS_STATE") or
                Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / "cos")


def key(url):
    """<owner>-<repo> from a remote URL (git@host:o/r.git, https://host/o/r, ssh://git@host:22/o/r.git), or None."""
    path = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*/|^[^/:]+:", "", url.strip()).rstrip("/").removesuffix(".git")
    parts = [re.sub(r"[^A-Za-z0-9_.-]", "", p) for p in path.split("/")[-2:]]
    return "-".join(parts) if len(parts) == 2 and all(parts) else None


def git(root, *args):
    """git's output in root, stripped; empty when it fails."""
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def main_checkout(root):
    """The main checkout of root's repo, whose path Claude Code keys the memory of each of its worktrees by; root
    itself when git does not say."""
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return str(Path(common).parent) if common.endswith("/.git") else str(root)


def ledger_name(root):
    """The ledger name of the repo checked out at root: cos-<its dir>."""
    return ("cos-" + re.sub(r"[^A-Za-z0-9_-]", "", Path(root).name))[:64]


def repo_memory(root):
    """The memory folder every chief of root's repo shares and its leads read, not made: <state
    root>/memory/<owner>-<repo> by root's origin remote, so each clone and worktree of the repo shares it; with no
    remote that parses, <state root>/memory/<the main checkout's ledger name> (cos-<its dir>), so each worktree shares
    it, never a harness's own (cos-<repo dir>.<harness>)."""
    name = key(git(root, "remote", "get-url", "origin")) or ledger_name(main_checkout(root))
    return (state_root() / "memory" / name).resolve()


def memory_index(folder):
    """MEMORY.md's first 200 lines, as Claude Code loads them; empty when there is none."""
    try:
        return "\n".join((Path(folder) / "MEMORY.md").read_text(errors="replace").splitlines()[:200]).strip()
    except OSError:
        return ""


def config_dir():
    return Path(os.environ.get("COS_LEAD_CONFIG") or os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def installed_plugins():
    try:
        return json.loads((config_dir() / "plugins/installed_plugins.json").read_text()).get("plugins") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def settings(meta, worktree):
    """Claude Code settings to layer over the user's settings for this session, a lead's or `cos profile`'s: no memory
    of Claude Code's own, and no edit to the chiefs' memory or a profile's old one, since only chiefs write memory."""
    out = {}
    if "skills" in meta:
        keep = set(meta["skills"]) | set(BASE_SKILLS)
        skill_dirs = [config_dir() / "skills"]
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
    if "skills_on" in meta:
        # After the skills list, so a name in both stays on. On here beats an off in the user's settings.
        out.setdefault("skillOverrides", {}).update({s: "on" for s in meta["skills_on"]})
    if "plugins" in meta:
        out["enabledPlugins"] = {p: p in meta["plugins"] for p in sorted(set(installed_plugins()) | set(meta["plugins"]))}
    # A deny rule matches the resolved path; `//` starts an absolute one.
    root = state_root().resolve()
    out.update(autoMemoryEnabled=False,
               permissions={"deny": [f"Edit(/{root}/memory/**)", f"Edit(/{root}/profiles/*/memory/**)"]})
    return out


def plugin_dir(name, plugins):
    """The first plugin's user-scope install path, for the terms' PLUGIN; every plugin must be installed."""
    installed, first = installed_plugins(), ""
    for plugin in plugins:
        found = [i.get("installPath") for i in installed.get(plugin) or () if isinstance(i, dict) and i.get("scope") == "user"]
        # The path goes into a sed replacement, where # ends it and & and \ are read.
        if not found or not found[0] or not Path(found[0]).is_dir() or re.search(r"[#&\\]", found[0]):
            raise Error(f"profile {name} needs the Claude Code plugin {plugin}: claude plugin install {plugin}")
        first = first or found[0]
    return first


def codex_plugin_dir(name, plugin, worktree):
    match = re.fullmatch(r"([a-zA-Z0-9][a-zA-Z0-9_-]*)@([a-zA-Z0-9][a-zA-Z0-9_-]*)", plugin)
    if not match:
        raise Error(f"profile {name}: codex_plugin must be plugin@marketplace: {plugin}")
    slug, marketplace = match.groups()
    try:
        result = subprocess.run(["codex", "plugin", "list", "--marketplace", marketplace, "--json"],
                                cwd=worktree, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                check=True, timeout=10)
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
        config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        cache = str((Path(worktree or ".") / config).resolve() / "plugins/cache" / marketplace / slug / version)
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


def overlays(path):
    """The overlay files beside a PROFILE.md, {kind: path}, in KINDS order."""
    return {kind: path.parent / f"on-{kind}.md" for kind in KINDS if (path.parent / f"on-{kind}.md").is_file()}


def fit(name, kind, harness="", worktree=None):
    """What profile `name` needs on a harness kind: PROFILE.md's keys with the kind's overlay merged over them, checked
    for that kind. `harness` names the launch's spec in a refusal, else the kind."""
    path = find(name)
    meta, terms = parse(path)
    out = {"path": str(path), "overlay": "", "plugin_dir": "", "settings": {}}
    found = overlays(path)
    if found:
        if kind not in found:
            raise Error(f"profile {name} runs on {', '.join(found)}; not {kind}")
        keys, body = parse(found[kind])
        meta, terms, out["overlay"] = {**meta, **keys}, terms + body, str(found[kind])
    harness = harness or kind
    if kind != "claude":
        given = [k for k in CLAUDE_ONLY if k in meta]
        if given:
            raise Error(f"profile {name}: {', '.join(given)} apply to claude harnesses only, not {harness}")
        if "codex_plugin" in meta:
            out["plugin_dir"] = codex_plugin_dir(name, meta["codex_plugin"], worktree)
    else:
        if "codex_plugin" in meta:
            raise Error(f"profile {name}: codex_plugin applies to codex harnesses only, not {harness}")
        out["plugin_dir"] = plugin_dir(name, meta.get("plugins") or ())
        out["settings"] = settings(meta, worktree)
    out.update(terms=terms, inline=inline_files(name, meta.get("inline") or (), out["plugin_dir"]),
               permission_mode=meta.get("permission_mode", ""))
    return out


def resolve(name=LEAD, harness=None, worktree=None, task=None, launch=True):
    """launch=False resolves only what the terms need (cos terms): a retired model or one over the limits is no
    reason to refuse them."""
    def launchable(spec):
        out = parse_harness(spec)
        if launch and retired(out["model"]):
            raise Unavailable(unavailable_text((task or {}).get("id") or "<task>", out["model"]))
        return out
    name = name or LEAD  # a task recorded before every lead ran a profile records none
    if name in ALIASES and not any((root / name / "PROFILE.md").is_file() for root, _ in roots()):
        name, harness = ALIASES[name][0], harness or ALIASES[name][1]
    # A given harness before the profile, so a retired model stops a recover whose profile is gone.
    out = launchable(harness) if harness else None
    meta = parse(find(name))[0]
    out = out or launchable(meta.get("harness") or DEFAULT_HARNESS)
    if launch:
        check_limits(out["model"], out["effort"], task)
    out.update(fit(name, out["kind"], out["harness"], worktree), name=name)
    return out


def main(argv):
    usage = "usage: profiles.py resolve [<name>] [--harness <spec>] [--worktree <dir>] [--task -]"
    if not argv or argv[0] != "resolve":
        print(usage, file=sys.stderr)
        return 2
    name, opts, rest, task = "", {}, argv[1:], None
    while rest:
        if rest[:2] == ["--task", "-"]:
            try:
                task = json.loads(sys.stdin.read() or "null")
            except ValueError:
                task = None
            # A new task's ledger show prints {"error": "unknown_task"}: no task yet.
            if not isinstance(task, dict) or "error" in task:
                task = None
            rest = rest[2:]
        elif rest[0] in ("--harness", "--worktree") and len(rest) >= 2:
            opts[rest[0][2:]], rest = rest[1], rest[2:]
        elif not name and not rest[0].startswith("-"):
            name, rest = rest[0], rest[1:]
        else:
            print(usage, file=sys.stderr)
            return 2
    try:
        print(json.dumps(resolve(name, opts.get("harness"), opts.get("worktree"), task)))
    except ModeError as e:
        print(e, file=sys.stderr)
        return 3
    except Unavailable as e:
        print(e, file=sys.stderr)
        return 4
    except (Error, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
