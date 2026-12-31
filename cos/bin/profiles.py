"""The launch of the one kind of lead, the poteto lead, and the helpers every launch shares: the harness grammar, the
human's limits, the state root and a repo's memory.

The lead's files are in cos/agents/poteto/: one overlay per harness kind, `on-claude.md` and `on-codex.md`, each its
frontmatter keys then its terms, and LEAD.md, the lead-only terms that follow them (`cos profile` opens the same shape
without them). `profiles.py resolve [--harness <spec>] [--worktree <dir>] [--task -]` prints the launch cos start
needs, as JSON, on the harness given, else its repo's (lead_harness); `--task -` reads the task's `ledger show --json` from stdin,
for the efforts a human allowed it.
"""
import fnmatch
import json
import os
import re
import subprocess
import sys
from pathlib import Path

PKG = Path(__file__).resolve().parent.parent
LEAD = PKG / "agents/poteto"  # the lead's overlays and LEAD.md
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
DEFAULT_HARNESS = "claude:opus:medium"  # a teammate's
LEAD_HARNESS = "claude:opus:low"
KINDS = ("claude", "codex")
AGY = ("cos runs no lead on agy, only a teammate: rex-agents cannot launch, resume or revive an agy session (it takes "
       "only claude-* and gpt-* models); the cos repo's docs/experiments/harness-conformance.md has the probes")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")  # the grammar, and the limits' rank
# The human's caps when ~/.config/cos/limits.json is absent: fnmatch patterns on the resolved model ID. Astra runs at
# max for the packaged reviewer teammate (cos/agents/teammates/reviewer.md).
LIMITS = {"version": 1, "max_effort": {"claude-fable-*": "high", "gpt-6.2-astra*": "max", "*": "xhigh"}}
# The repos whose PRs the human alone merges when ~/.config/cos/merges.json is absent.
KEPT = {"version": 1, "human": ["Corgea/*"]}
# shortcut: models their maker no longer serves; add one when it retires.
RETIRED = ("claude-2*", "claude-instant-*", "claude-3-*")
# shortcut: hand map, update when a model ships.
CLAUDE_MODELS = {"fable": "claude-fable-5-2", "opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-5",
                 "haiku": "claude-haiku-5-5"}


class Error(Exception):
    pass


class Unavailable(Error):
    """A retired model: profiles.py resolve exits 4, so cos start --recover asks the human before it resumes."""


def user_config():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "cos"


def parse(path):
    """Read the frontmatter and terms. Split the skills_on, skills_keep, skills_off, plugins and inline lists on
    commas. A PROFILE.md (a teammate's) needs terms."""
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
    for key in ("skills_on", "skills_keep", "skills_off", "plugins", "inline"):
        if key in meta:
            meta[key] = [v.strip() for v in meta[key].split(",") if v.strip()]
    if path.name == "PROFILE.md" and not body.strip():
        raise Error(f"no terms in {path}")
    return meta, body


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


def lead_harnesses():
    """The human's leads.json, {pattern: harness spec}, each spec parsed; {} with no file. A file cos cannot read or
    parse refuses every launch, as the limits do."""
    path = user_config() / "leads.json"
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Error(f"cannot read the lead harnesses in {path}, so cos launches nothing: {e}")
    version = data.get("version") if isinstance(data, dict) else None
    specs = data.get("harness") if type(version) is int and version == 1 else None  # JSON true is no version
    if not isinstance(specs, dict) or not all(isinstance(spec, str) for spec in specs.values()):
        raise Error(f"malformed lead harnesses in {path}, so cos launches nothing: want "
                    '{"version": 1, "harness": {"<owner/repo pattern>": "<harness:model[:effort]>"}}')
    for pattern, spec in specs.items():
        try:
            parse_harness(spec)
        except Error as e:
            raise Error(f"malformed lead harness for {pattern} in {path}, so cos launches nothing: {e}")
    return specs


def kept_repos():
    """The patterns in the human's merges.json of the repos whose PRs the human alone merges, KEPT's with no file. A
    file cos cannot read, or a pattern that is neither `*` nor <owner>/<repo>, refuses every chief's merge."""
    path = user_config() / "merges.json"
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        broken = next((p for p in (path, *path.parents) if p.is_symlink() and not p.exists()), None)
        if broken:
            raise Error(f"cannot read the repos kept for the human in {path}, so no chief merges: {broken} links to "
                        "nothing")
        data = KEPT
    except (OSError, ValueError) as e:
        raise Error(f"cannot read the repos kept for the human in {path}, so no chief merges: {e}")
    version = data.get("version") if isinstance(data, dict) else None
    kept = data.get("human") if type(version) is int and version == 1 else None  # JSON true is no version
    if not isinstance(kept, list) or not all(isinstance(p, str) and re.fullmatch(r"\*|[^/\s]+/[^/\s]+", p) for p in kept):
        raise Error(f"malformed repos kept for the human in {path}, so no chief merges: want "
                    '{"version": 1, "human": ["<owner/repo pattern>"]}')
    return kept


def kept_for_human(name, kept):
    """Whether one of kept_repos' patterns matches the repo name, <owner>/<repo>, in either case."""
    return any(fnmatch.fnmatchcase(name.lower(), pattern.lower()) for pattern in kept)


def origin_name(root):
    """<owner>/<repo> of root's origin remote, lowercased; "" with no root, no origin or an origin on no host (a path,
    file://). Error when git cannot say."""
    try:
        done = subprocess.run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True, text=True,
                              timeout=10)
    except (OSError, subprocess.SubprocessError) as e:
        raise Error(f"cannot read the origin remote of {root}: {e}")
    if done.returncode == 2:  # no such remote
        return ""
    if done.returncode:
        raise Error(f"cannot read the origin remote of {root}: {done.stderr.strip() or f'git exited {done.returncode}'}")
    url = done.stdout.strip()
    hosted = re.match(r"[A-Za-z][A-Za-z0-9+.-]*://[^/]+/|[^/:]+:", url) and not url.startswith("file:")
    return (repo_name(url) or "").lower() if hosted else ""


def lead_harness(root):
    """The harness a lead in root's repo runs on when none is given: the value lead_harnesses gives the first pattern
    in file order that matches origin_name(root), where a pattern that is exactly `*` matches only a repo no other
    pattern matches, or one with no hosted origin; LEAD_HARNESS with no file or no match."""
    specs = lead_harnesses()
    name = origin_name(root) if root and specs else ""
    for pattern, spec in specs.items():
        if name and pattern != "*" and fnmatch.fnmatchcase(name, pattern.lower()):
            return spec
    return specs.get("*", LEAD_HARNESS)


def approved(task):
    """The (pattern, effort) pairs a human allowed for this task: each `limit_override=<pattern>:<effort>` in an ask to
    the human, with no options, that a human decision (cos decide) approved with no reason. A task field grants
    nothing, nor an ask with options (cos queue records picking any of them as an approve), nor an approve with a
    reason (the asker's AskUserQuestion records the human's own text as one)."""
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


def repo_name(url):
    """<owner>/<repo> from a remote URL (git@host:o/r.git, https://host/o/r, ssh://git@host:22/o/r.git), or None."""
    path = re.sub(r"^[A-Za-z][A-Za-z0-9+.-]*://[^/]*/|^[^/:]+:", "", url.strip()).rstrip("/").removesuffix(".git")
    parts = [re.sub(r"[^A-Za-z0-9_.-]", "", p) for p in path.split("/")[-2:]]
    return "/".join(parts) if len(parts) == 2 and all(parts) else None


def key(url):
    """<owner>-<repo> from a remote URL, or None."""
    name = repo_name(url)
    return name and name.replace("/", "-")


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


def settings(meta):
    """Claude Code settings to layer over the user's settings for a Claude session of the lead, a lead's or `cos
    profile`'s: its skills_on on and every other skill off, its plugins, no claude.ai connectors, no memory of Claude
    Code's own, and no edit to the chiefs' memory or a profile's old one, since only chiefs write memory."""
    out = {}
    if "skills_on" in meta or "skills_off" in meta:
        # Every skill but skills_on and skills_keep is off, the user's by folder; on beats the user's off.
        # shortcut: skills_off names the bundled and claude.ai skills by hand (Claude Code ignores a wildcard, and
        # disableBundledSkills drops code-review too), so one a new Claude Code adds stays on until listed there.
        on = meta.get("skills_on", [])
        off = {p.parent.name for p in (config_dir() / "skills").glob("*/SKILL.md")} | set(meta.get("skills_off", []))
        off -= set(on) | set(meta.get("skills_keep", []))
        out["skillOverrides"] = {**{s: "off" for s in sorted(off)}, **{s: "on" for s in on}}
    if "plugins" in meta:
        out["enabledPlugins"] = {p: p in meta["plugins"] for p in sorted(set(installed_plugins()) | set(meta["plugins"]))}
    root = state_root().resolve()
    # The account's own MCP servers, reason-network among them, stay. A deny rule matches the resolved path; `//`
    # starts an absolute one.
    out.update(disableClaudeAiConnectors=True, autoMemoryEnabled=False,
               permissions={"deny": [f"Edit(/{root}/memory/**)", f"Edit(/{root}/profiles/*/memory/**)"]})
    return out


def plugin_dir(plugins):
    """The first plugin's user-scope install path, for the terms' PLUGIN; every plugin must be installed."""
    installed, first = installed_plugins(), ""
    for plugin in plugins:
        found = [i.get("installPath") for i in installed.get(plugin) or () if isinstance(i, dict) and i.get("scope") == "user"]
        # The path goes into a sed replacement, where # ends it and & and \ are read.
        if not found or not found[0] or not Path(found[0]).is_dir() or re.search(r"[#&\\]", found[0]):
            raise Error(f"the lead needs the Claude Code plugin {plugin}: claude plugin install {plugin}")
        first = first or found[0]
    return first


def codex_plugin_dir(plugin, worktree):
    slug, marketplace = plugin.split("@")
    try:
        result = subprocess.run(["codex", "plugin", "list", "--marketplace", marketplace, "--json"],
                                cwd=worktree, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                check=True, timeout=10)
        installed = json.loads(result.stdout)["installed"]
        if not isinstance(installed, list):
            raise ValueError("expected an installed plugin list")
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        raise Error(f"cannot read installed Codex plugins; check `codex plugin list --marketplace {marketplace}`")
    for entry in installed:
        if not isinstance(entry, dict) or entry.get("pluginId") != plugin or entry.get("enabled") is not True:
            continue
        version = entry.get("version")
        if not isinstance(version, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._+-]*", version):
            raise Error(f"no valid installed version of Codex plugin {plugin}")
        # The CLI's source.path is the marketplace checkout. Codex loads the versioned cache.
        config = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        cache = str((Path(worktree or ".") / config).resolve() / "plugins/cache" / marketplace / slug / version)
        if re.search(r"[#&\\\n]", cache):
            raise Error(f"cannot substitute Codex plugin path: {cache!r}")
        if not Path(cache).is_dir():
            raise Error(f"Codex plugin {plugin} is missing its installed cache at {cache}")
        return cache
    raise Error(f"the lead needs the installed and enabled Codex plugin {plugin}")


def inline_files(entries, plugin):
    """The files whose text follows the terms, so it rides the system prompt and outlasts a context summary."""
    found = []
    for entry in entries:
        file = Path(plugin + entry[len("PLUGIN"):] if entry.startswith("PLUGIN/") else entry)
        if not file.is_file():
            raise Error(f"the lead has no file {file} to inline")
        found.append(str(file))
    return found


def fit(kind, worktree=None):
    """What the lead needs on a harness kind: its overlay's keys, checked, and its terms."""
    path = LEAD / f"on-{kind}.md"
    meta, terms = parse(path)
    out = {"path": str(path), "plugin_dir": "", "settings": {}}
    if kind == "claude":
        out["plugin_dir"] = plugin_dir(meta.get("plugins") or ())
        out["settings"] = settings(meta)
    elif "codex_plugin" in meta:
        out["plugin_dir"] = codex_plugin_dir(meta["codex_plugin"], worktree)
    out.update(terms=terms, inline=inline_files(meta.get("inline") or (), out["plugin_dir"]),
               permission_mode=meta.get("permission_mode", ""))
    return out


def resolve(harness=None, worktree=None, task=None, launch=True):
    """The lead's launch on harness, else on its repo's (lead_harness of worktree). launch=False resolves only what the terms need (cos terms):
    a retired model or one over the limits is no reason to refuse them."""
    out = parse_harness(harness or lead_harness(worktree))
    if launch:
        if retired(out["model"]):
            raise Unavailable(unavailable_text((task or {}).get("id") or "<task>", out["model"]))
        check_limits(out["model"], out["effort"], task)
    out.update(fit(out["kind"], worktree))
    return out


def main(argv):
    usage = "usage: profiles.py resolve [--harness <spec>] [--worktree <dir>] [--task -]"
    if not argv or argv[0] != "resolve":
        print(usage, file=sys.stderr)
        return 2
    opts, rest, task = {}, argv[1:], None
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
        else:
            print(usage, file=sys.stderr)
            return 2
    try:
        print(json.dumps(resolve(opts.get("harness"), opts.get("worktree"), task)))
    except Unavailable as e:
        print(e, file=sys.stderr)
        return 4
    except (Error, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
