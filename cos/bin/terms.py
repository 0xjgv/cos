#!/usr/bin/env python3
"""cos terms: the one renderer of cos's terms, and the SessionStart hook that hands a session changed ones.

`terms.py lead ...` prints a lead's terms, which cos start writes to <brief>.terms.md. `terms.py --hook`, a Claude
Code SessionStart hook that cos chief and cos start pass, renders the session's terms as the installed cos would now.
When they differ from the ones it launched on (COS_TERMS, their digest), it writes them to
<state root>/.sessions/terms/<digest>.md and points the session at that file: /restart and /compact replay the terms
appended at launch, so this note is how new ones arrive without a fresh launch.
"""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import profiles
    from claim import state_root
except ImportError:
    from . import profiles
    from .claim import state_root

PKG = Path(__file__).resolve().parent.parent
USAGE = ("usage: cos terms lead --parent <addr> [--profile <name>] [--harness <spec>] [--worktree <dir>] [--code-mode]\n"
         "       cos terms --hook")


def read(name):
    return (PKG / "agents" / name).read_text()


def ended(text):
    """text as sed or awk prints it: each line, the last too, ends with a newline."""
    return text if not text or text.endswith("\n") else text + "\n"


def chief(kind):
    """A chief's terms on harness kind: its preface, then cos.md."""
    return "\n\n".join(read(p).rstrip("\n") for p in (f"harness/{kind}.md", "cos.md"))


def lead(parent, profile="", harness="", worktree="", codemode=False):
    """A lead's terms: its harness's preface, lead.md, the profile's terms (PROFILE.md's body and its harness overlay's,
    then LEAD.md) and its inline files, each after an empty line, then the Code Mode terms and, given a worktree, its
    repo's memory. The profile is the lead's when none is given, as for cos start. CHIEF is the parent's address
    (`none` with none), PLUGIN the profile's plugin directory."""
    out = profiles.resolve(profile, harness or None, worktree or None, launch=False)
    chief_at = parent or "none"
    preface = "codex.md" if out["kind"] == "codex" else "claude-code.md"
    parts = [read(f"harness/{preface}") + "\n", ended(read("lead.md")).replace("CHIEF", chief_at)]
    beside = Path(out["path"]).parent / "LEAD.md"
    for text in (out["terms"], beside.read_text() if beside.is_file() else ""):
        parts.append(ended(text).replace("CHIEF", chief_at).replace("PLUGIN", out["plugin_dir"]))
    parts += ["\n" + ended(text) for text in (Path(f).read_text() for f in out["inline"]) if text]
    if codemode:
        parts.append(ended(read("lead-codemode.md")).replace("CHIEF", chief_at))
    if worktree:
        parts.append("\n" + ended(repo_memory(worktree)))
    return "".join(parts)


def repo_memory(worktree):
    """The memory of worktree's repo, read-only, last: it changes most, and the terms before it stay as they were. The
    folder its chiefs share, by origin, else by the main checkout's ledger name, never made here."""
    # cos start --dry-run names a worktree not made yet: git reads the repo from the nearest folder that exists.
    at = next(p for p in (Path(worktree), *Path(worktree).parents) if p.is_dir())
    folder = profiles.repo_memory(at, profiles.ledger_name(profiles.main_checkout(at)))
    index = profiles.memory_index(folder)
    return "\n".join(("## Repo memory", "", f"This repo's memory is in `{folder}`, read-only to you.", "",
                      f"MEMORY.md now:\n\n{index}" if index else "MEMORY.md is empty."))


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def current(role):
    """The terms the installed cos gives this session now: a lead's from its task's fields."""
    if role == "chief":
        return chief("claude-code")
    shown = subprocess.run(["ledger", "show", "--json", os.environ["LEDGER_AS"]], capture_output=True, text=True,
                           check=True, timeout=20, stdin=subprocess.DEVNULL)
    fields = json.loads(shown.stdout)["fields"]
    return lead(fields.get("parent", ""), fields.get("profile", ""), fields.get("harness", ""),
                fields.get("worktree", ""), fields.get("mode") == "codemode")


def hook():
    launched, role = os.environ.get("COS_TERMS"), os.environ.get("COS_ROLE")
    if not launched or role not in ("chief", "lead"):
        return
    # Any failure prints nothing: the session keeps the terms it launched on, and its start is never held up.
    try:
        text = current(role)
        name = digest(text)
        if name == launched:
            return
        path, data = Path(state_root()) / ".sessions" / "terms" / f"{name}.md", text.encode()
        if not (path.is_file() and path.read_bytes() == data):
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".", suffix=".tmp")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            os.replace(tmp, path)
    except Exception:
        return
    note = (f"cos's terms changed since this session launched. Before anything else, read {path} in full: it "
            "holds the current cos terms and replaces the terms appended to your system prompt at "
            "launch. Where they differ, follow the file. This note comes back after each restart or compaction until "
            "the session is launched anew.")
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": note}}))


def main(argv):
    if argv == ["--hook"]:
        hook()
        return 0
    opts, rest = {}, argv[1:]
    while argv[:1] == ["lead"] and rest:
        if rest[0] == "--code-mode":
            opts["codemode"], rest = True, rest[1:]
        elif rest[0] in ("--parent", "--profile", "--harness", "--worktree") and len(rest) >= 2:
            opts[rest[0][2:]], rest = rest[1], rest[2:]
        else:
            break
    if argv[:1] != ["lead"] or rest or "parent" not in opts:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        text = lead(**opts)
    except (profiles.Error, OSError) as e:
        print(f"cos terms: {e}", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(text.encode())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
