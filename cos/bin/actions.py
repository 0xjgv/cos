"""The Claude Code config homes cos knows and their transcripts: accounts(), account_dir(), account_names() and
homes() for the accounts and config dirs a session can run on, transcript() and unwritten() for a conversation's
transcript, and session_files() and numbered() to read one with its subagents'."""
import glob
import json
import os
import re

WAKE = re.compile(r"WAKE ([a-z+-]+) · PR #(\d+) @ ([0-9a-f]{7})")
CONV = re.compile(r"claude-code:([0-9A-Za-z-]+)")
ACCOUNT = r"[a-z0-9][a-z0-9_-]*"  # an account's name, as `cos start --account` and a teammate's `account:` take it


def accounts():
    """Each Claude Code account but the default: a ~/.claude-<name> directory holding .claude.json, whose name
    `cos start --account` takes, ACCOUNT in any case (APFS folds it, so --account work runs ~/.claude-Work): a copy
    such as ~/.claude-work.bak, .old, ~ or .2026-12-02 is no account."""
    home = os.path.expanduser("~/.claude-")
    return sorted(d for d in glob.glob(glob.escape(home) + "*")
                  if re.fullmatch(ACCOUNT, d[len(home):], re.I) and os.path.isfile(os.path.join(d, ".claude.json")))


def account_dir(name):
    """The config dir of the account name, ~/.claude-<name> as typed while it holds .claude.json (the filesystem
    resolving its case, as `cos start --account` does), else None."""
    d = os.path.expanduser(f"~/.claude-{name}")
    # A harness runs in another cwd, so a relative HOME is anchored here; never normalized, as link/.. is not ..
    d = d if os.path.isabs(d) else os.path.join(os.getcwd(), d)
    return d if os.path.isfile(os.path.join(d, ".claude.json")) else None


def account_names():
    """default, then each name of accounts() that account_dir() takes, as one types it (work for ~/.claude-Work on a
    disk that folds case), each once: none for ~/.claude-\u0131, which re.I matches."""
    names = (os.path.basename(d)[len(".claude-"):].lower() for d in accounts())
    return list(dict.fromkeys(["default", *(n for n in names if re.fullmatch(ACCOUNT, n) and account_dir(n))]))


def homes():
    """The Claude Code config homes that hold transcripts: CLAUDE_CONFIG_DIR (else ~/.claude), COS_LEAD_CONFIG,
    ~/.claude, then each of accounts() (an account a lead runs on, such as ~/.claude-work, which this process's
    environment may not name)."""
    home = os.path.expanduser("~/.claude")
    found = [os.environ.get("CLAUDE_CONFIG_DIR") or home, os.environ.get("COS_LEAD_CONFIG"), home, *accounts()]
    # normpath: CLAUDE_CONFIG_DIR=~/.claude/ is ~/.claude, so deliver.transcript_home never resumes under the slash form.
    return list(dict.fromkeys(os.path.normpath(h) for h in found if h))


def transcript(conv, *more):
    """The newest transcript of the Claude Code conversation conv in homes() and the config homes more, or None."""
    m = CONV.fullmatch(conv)
    if not m:
        return None
    found = [f for h in [*homes(), *more]
             for f in glob.glob(os.path.join(glob.escape(h), "projects", "*", m.group(1) + ".jsonl"))]
    return max(found, key=os.path.getmtime) if found else None


def unwritten(conv, account=""):
    """Whether conv is a Claude Code conversation with no transcript in homes() nor in account, its task's config
    home ("default" is ~/.claude): its lead was killed before its first turn, so a resume reopens nothing and claude
    exits at once."""
    more = [account] if account not in ("", "default") else []
    return bool(CONV.fullmatch(conv)) and transcript(conv, *more) is None


def session_files(path):
    return [path] + sorted(glob.glob(os.path.join(glob.escape(os.path.splitext(path)[0]), "subagents", "*.jsonl")))


def numbered(path):
    """A torn line, as the tail of a transcript still being written, is skipped."""
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return []
    out = []
    for n, line in enumerate(data.split(b"\n")[:-1], 1):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict):
            out.append((n, r))
    return out
