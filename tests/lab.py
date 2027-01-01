"""A scratch machine for tests/test_twice.py: a home of its own, this checkout's cos and ledger on PATH, and each outside
tool a stub that keeps its state in <root>/ext. Lab.run can kill a run at its nth change, and Lab.snap is what the machine
holds, for a run twice, or killed and run again, to be compared with one clean run."""
import atexit
import getpass
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import stubs

ROOT = Path(__file__).resolve().parents[1]
TIMES = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:?\d\d)?|\b1[789]\d{8}(\.\d+)?\b")
# Bytecode every lab of this process shares, outside each home, whose files are compared: without it each run compiles cos
# anew, about half of what a short command takes.
PYCACHE = tempfile.mkdtemp(prefix="cos-lab-pycache-")
atexit.register(shutil.rmtree, PYCACHE, True)
RANDOM = re.compile(r'(?<=COS_TERMS=)\w{16}|(?<=\\"gen\\": \\")[0-9a-f]{16}')

# Loaded by every Python process of a run (PYTHONPATH). It numbers each change the run makes under the lab's home and each
# call of a stub, appends it to LAB_TRACE, and at number LAB_KILL kills the run's process group: before the change, but for
# an open that truncates, which it performs first, so the file is left empty as a cut write leaves it.
HOOK = r'''
import fcntl, json, os, signal, sys
ROOT, TRACE, KILL = os.environ.get("LAB_ROOT"), os.environ.get("LAB_TRACE"), int(os.environ.get("LAB_KILL") or 0)
WRITES = os.O_WRONLY | os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_TRUNC
busy = False

def hit(kind, what, flags=0):
    global busy
    busy = True
    try:
        fd = os.open(TRACE, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
        n = os.pread(fd, 1 << 30, 0).count(b"\n") + 1
        os.write(fd, (json.dumps([n, kind, what]) + "\n").encode())
        os.close(fd)
        if n == KILL:
            if flags & os.O_TRUNC:
                os.close(os.open(what, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644))
            os.killpg(os.getpgrp(), signal.SIGKILL)
            signal.pause()
    finally:
        busy = False

def under(p):
    if isinstance(p, int) or p is None:
        return None
    p = os.path.realpath(os.path.dirname(os.path.abspath(os.fsdecode(p)))) + "/" + os.path.basename(os.fsdecode(p))
    return p if p.startswith(ROOT + "/home/") and not p.endswith(("-wal", "-shm")) else None

def hook(event, args):
    if busy:
        return
    if event == "open":
        path, mode, flags = args
        if (flags or 0) & WRITES and (p := under(path)):
            hit("open", p, flags)
    elif event in ("os.rename", "os.link", "os.symlink"):
        if p := under(args[1]):
            hit(event, p)
    elif event in ("os.remove", "os.mkdir", "os.rmdir", "os.truncate", "sqlite3.connect"):
        if p := under(args[0]):
            hit(event, p)

if ROOT and TRACE:
    sys.addaudithook(hook)
    import builtins
    builtins.lab_hit = hit
'''

# What each stub starts with, after E, its state's folder: its arguments a, and its state in get and put.
HEAD = r'''
import json, os, sys
HOME, a = os.environ["HOME"], sys.argv[1:]
def get(n, d): return json.loads((E / n).read_text()) if (E / n).exists() else d
def put(n, v): (E / n).write_text(json.dumps(v))
def add(n, v): put(n, get(n, []) + [v])
def opt(n): return a[a.index(n) + 1] if n in a else ""
'''
STUBS = {
    "rex-agents": r'''
import hashlib, subprocess
me = hashlib.sha256(("claude-code:" + os.environ.get("CLAUDE_CODE_SESSION_ID", "")).encode()).hexdigest()[:16]
name, rec = opt("--name"), pathlib.Path(HOME) / ".local/state/rex-agents/workers" / me / (opt("--name") + ".json")
pane = {"name": name, "owner": me, "session": "s"}
if a[:1] == ["status"]: print(json.dumps({"workers": get("panes", [])}))
elif "--help" in a: print("--with W\n--new-session [L]\n--append-system-prompt-file F\n--settings J\n--config K=V")
elif a[0] == "launch":
    add("launches", name)
    r = {"kind": "claude", "id": f"conv-{len(get('launches', []))}", "cwd": opt("--cwd"), "model": opt("--model"),
         "effort": opt("--effort"), "permission_mode": opt("--permission-mode"),
         "env": [a[i + 1] for i, x in enumerate(a) if x == "--env"]}
    subprocess.run(["/bin/sh", "-c", 'mkdir -p "${1%/*}"; cat > "$1"', "x", str(rec)], input=json.dumps(r).encode())
    add("panes", dict(pane, block="b1"))
elif a[0] == "resume": add("resumes", name); add("panes", dict(pane, block="b2"))
elif a[0] == "cleanup": put("panes", [p for p in get("panes", []) if (p["name"], p["owner"]) != (name, me)])
''',
    "rex": r'''
if "ls" in a: print('{"sessions": []}')
elif "program_status" in a: print('{"records": []}')
elif "process" in a: print(json.dumps({"foreground": {"name": "zsh" if (E / "husk").exists() else "claude"}}))
elif "close" in a: put("panes", []); (E / "husk").unlink(missing_ok=True)
else: sys.exit(1)
''',
    "wt-impl": r'''
import subprocess
g = lambda *x: subprocess.run(["git", *x], stdout=sys.stderr).returncode
if a[0] == "rm": sys.exit(g("worktree", "remove", ".worktrees/" + a[1]) or g("branch", "-d", a[1]))
wt = os.getcwd() + "/.worktrees/" + a[0]
if not os.path.isdir(wt) and g("worktree", "add", "-q", "-b", a[0], wt) and g("worktree", "add", "-q", wt, a[0]): sys.exit(1)
print(wt)
''',
    # Each batched read answers with <ext>/pr, a PR node.
    "gh": r'''
if a[:2] == ["auth", "status"]: print(json.dumps({"hosts": {"github.com": [{"login": "me", "state": "success"}]}}))
elif a[:2] == ["auth", "token"]: print("t")
elif "graphql" in a:
    vals, nodes = dict(x.split("=", 1) for x in a if "=" in x and not x.startswith("query=")), [get("pr", None)] * (E / "pr").exists()
    data, i = {"v": {"login": "me"}, "p0": {"pullRequest": get("pr", None)}, "repository": {"pullRequests": {"nodes": nodes}}}, 0
    while f"o{i}" in vals:
        data[f"p{i}"] = {"pullRequest": get("pr", None)} if f"n{i}" in vals else {"pullRequests": {"nodes": nodes}}
        i += 1
    print(json.dumps({"data": data}))
else: sys.exit(1)
''',
    # A session is online once <ext>/who-<its id> names its address; a send lands in <ext>/sent unless <ext>/down exists.
    "reason-network": r'''
if a[:1] == ["who"]:
    at = get("who-" + os.environ.get("CLAUDE_CODE_SESSION_ID", ""), None)
    print(json.dumps({"machine": "m", "person": "me", "sessions": [{"is_me": True, "status": "online", "address": at, "since": 1}] if at else []}))
elif a[:1] == ["send"] and not (E / "down").exists(): add("sent", a[1:])
else: sys.exit("reason is down")
''',
    # What launchd has loaded (label -> the plist's text when it was), in <ext>/jobs; a label in <ext>/stuck never leaves,
    # and with <ext>/no-screen nobody is logged in at the screen.
    # A job it starts or restarts is cos serve: a pid of its own in <ext>/pid, named with its build in serve.lock.
    "launchctl": r'''
import plistlib, subprocess
def serve():
    put("pid", get("pid", 100) + 1)
    build = subprocess.run(["cos", "version"], capture_output=True, text=True, env={**os.environ, "LAB_TRACE": ""}).stdout
    lock = pathlib.Path(HOME) / ".local/state/cos/serve.lock"
    subprocess.run(["/bin/sh", "-c", 'cat > "$1"', "x", str(lock)], text=True, input=f"{get('pid', 0)} " + build.strip().replace("(", "").replace(")", "") + (" \n" if "(" not in build else "\n"))
jobs, label = get("jobs", {}), os.path.basename(a[2])[:-6] if len(a) > 2 else a[-1].rsplit("/", 1)[-1]
if a[0] == "print" and a[1].startswith("gui/") and a[1].count("/") == 1: sys.exit(113 if (E / "no-screen").exists() else 0)
elif a[0] == "print":
    if label not in jobs: sys.exit(113)
    if (E / "pid").exists(): print(f"\tpid = {get('pid', 0)}")
elif a[0] == "bootout":
    if label not in jobs: sys.exit(3)
    if label in get("stuck", []): sys.exit(5)
    del jobs[label]; put("jobs", jobs)
elif a[0] == "bootstrap":
    text = pathlib.Path(a[2]).read_bytes()
    try: plistlib.loads(text)
    except Exception: sys.exit(5)
    if label in jobs: sys.exit(5)
    jobs[label] = text.decode(); put("jobs", jobs); serve()
elif a[0] == "kickstart": serve()
''',
    "claude": r'''
import subprocess
conv = opt("--session-id") or opt("--resume")
if not conv: sys.exit()
add("convs", conv)
if (E / "nest").exists():
    (E / "nest").unlink()
    got = subprocess.run(["cos", os.environ["COS_ROLE"]], capture_output=True, text=True)
    put("second", [got.returncode, got.stderr])
''',
    **dict.fromkeys(("codex", "agy", "sudo", "osascript"), "sys.exit(1)\n"),
}
BRIEF = """## Goal
Ship.

## Done criteria
- It works. proof: a test.

## Open choices
(none)

## Scope
This repo.
files: notes.md
"""


class Lab:
    """A machine whose ledger cos-repo is the repo's, with a chief, conversation `chief` at CHIEF, that is this process."""
    CHIEF = "me/cos-repo@m"

    def __init__(self, src=ROOT):
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="cos-lab-")))
        self.home, self.bin, self.ext = self.root / "home", self.root / "bin", self.root / "ext"
        self.state, self.trace = self.home / ".local/state/cos", self.root / "trace"
        self.ledger, self.repo = self.state / "cos-repo", self.home / "repo"
        for d in (self.home, self.bin, self.ext, self.root / "tmp", self.root / "hook"):
            d.mkdir()
        (self.root / "hook/sitecustomize.py").write_text(HOOK)
        for name, args in (("cos", ""), ("ledger", "sys.argv.insert(1, 'ledger'); ")):
            self.exe(name, f"import os, sys; sys.argv[0] = os.path.abspath(__file__); {args}from cos.cli import main; sys.exit(main())\n")
        for name, body in STUBS.items():
            self.stub(name, body)
        self.env = {"PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.home), "USER": getpass.getuser(),
                    "PYTHONPYCACHEPREFIX": PYCACHE, "LAB_ROOT": str(self.root), "LAB_TRACE": str(self.trace),
                    "TMPDIR": str(self.root / "tmp"), "ZDOTDIR": str(self.root / "tmp"), "LANG": "en_US.UTF-8",
                    "REASON_NETWORK": str(self.bin / "reason-network"), "REX_SERVER": "unix:///r", "COS_LOAD_MAX": "99999",
                    "COS_RESTATE_ADMIN": "http://127.0.0.1:9", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_DATE": "@1700000000 +0000", "GIT_COMMITTER_DATE": "@1700000000 +0000",
                    **{f"GIT_{who}_{what}": "t@t" for who in ("AUTHOR", "COMMITTER") for what in ("NAME", "EMAIL")},
                    "CLAUDE_CODE_SESSION_ID": "chief", "LEDGER_DIR": str(self.ledger)}
        self.runs(src)
        self.ledger.mkdir(parents=True)
        (self.ledger / "events.jsonl").write_text("")
        self.sh("git", "init", "-q", "-b", "main", str(self.repo))
        self.sh("git", "-C", str(self.repo), "commit", "-q", "--allow-empty", "-m", "init")
        self.sh("git", "-C", str(self.repo), "remote", "add", "origin", "git@github.com:o/repo.git")
        (self.home / "brief.md").write_text(BRIEF)
        pstack = self.root / "pstack"
        for f in ("skills/poteto-mode/SKILL.md", "docs/harness/claude-code.md"):
            (pstack / f).parent.mkdir(parents=True)
            (pstack / f).write_text("---\nname: x\n---\nbody\n")
        (self.home / ".claude/plugins").mkdir(parents=True)
        (self.home / ".claude/plugins/installed_plugins.json").write_text(json.dumps(
            {"plugins": {"pstack@cursor-plugins": [{"scope": "user", "installPath": str(pstack)}]}}))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.root, ignore_errors=True)

    def save(self):
        """Keep the machine as it stands, for restore to put back."""
        self.kept = Path(f"{self.root}-kept")
        stubs.copytree(self.root, self.kept)

    def restore(self):
        """The machine as save found it, at the same path, so each path it holds still names its own files."""
        shutil.rmtree(self.root)
        stubs.copytree(self.kept, self.root)

    def exe(self, name, text):
        stubs.link(self.bin / name, f"#!{sys.executable}\n{text}")

    def wrap(self, name, extra=""):
        """A minimal passthrough stub that logs the call and execs the real binary after lab.bin."""
        self.exe(name, f"import os, sys\na = sys.argv[1:]\n"
                       f"if 'lab_hit' in dir(__builtins__): lab_hit('call', [{name!r}, *a])\n{extra}"
                       f"b = os.path.dirname(os.path.abspath(__file__))\n"
                       f"os.environ['PATH'] = ':'.join(p for p in os.environ['PATH'].split(':') if p != b)\n"
                       f"os.execvp({name!r}, [{name!r}, *a])\n")

    def stub(self, name, body):
        self.exe(name, f"import os, pathlib; E = pathlib.Path(os.path.abspath(__file__)).parent.parent / 'ext'\n"
                       f"{HEAD}if 'lab_hit' in dir(__builtins__): lab_hit('call', [{name!r}, *a])\n{body}")

    def runs(self, src):
        """From now on cos is the one in the tree src."""
        self.env["PYTHONPATH"] = f"{self.root / 'hook'}:{src}"

    def chief(self):
        """A live chief on the ledger, this process, online at CHIEF."""
        pid, config = os.getpid(), self.root / "chief"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, check=True,
                               env={**os.environ, "TZ": "UTC", "LC_ALL": "C"}).stdout.strip()
        (config / "sessions").mkdir(parents=True)
        (config / "sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": "chief"}))
        (self.ledger / "chief.json").write_text(json.dumps(
            {"cwd": str(self.repo), "procs": [{"pid": pid, "start": start, "config": str(config)}]}))
        self.put("who-chief", self.CHIEF)

    def run(self, *argv, kill=0, input="", cwd=None, **env):
        self.trace.unlink(missing_ok=True)
        return subprocess.run(argv, env={**self.env, "LAB_KILL": str(kill), **env}, cwd=cwd or self.repo, input=input,
                              capture_output=True, text=True, start_new_session=True, timeout=300)

    def sh(self, *argv):
        return subprocess.run(argv, env=self.env, cwd=self.home, capture_output=True, text=True, check=True).stdout

    def events(self):
        """What the last run changed or called, in order: [n, kind, path or argv]."""
        return [json.loads(line) for line in self.trace.read_text().splitlines()] if self.trace.exists() else []

    def calls(self, name):
        return [what for _, kind, what in self.events() if kind == "call" and what[0] == name]

    def get(self, name, default=None):
        return json.loads((self.ext / name).read_text()) if (self.ext / name).exists() else default

    def put(self, name, value):
        (self.ext / name).write_text(json.dumps(value))

    def log(self, kind):
        """The ledger's events of one kind."""
        return [e for e in map(json.loads, (self.ledger / "events.jsonl").read_text().splitlines()) if e["kind"] == kind]

    def task(self, name):
        return json.loads(self.sh("ledger", "show", "--json", name))

    def norm(self, text):
        return RANDOM.sub("<id>", TIMES.sub("<t>", text.replace(str(self.root), "<lab>")))

    def snap(self):
        """{path under home, or a stub's state: what it holds}, with times, ids and this lab's own path left out; a
        ledger is its events less seq and at, wakes.db its rows, the repo its worktrees and branches."""
        found = {}
        for p in sorted(self.home.rglob("*")):
            rel = os.fsencode(p.relative_to(self.home)).decode(errors="backslashreplace")
            if p.name.endswith(("-wal", "-shm")) or ".git" in p.parts:
                continue
            if p.is_symlink():
                found[rel] = "-> " + self.norm(os.readlink(p))
            elif p.is_dir():
                found[rel] = "dir"
            elif p.name == "wakes.db":
                db = sqlite3.connect(p)
                names = [n for n, in db.execute("select name from sqlite_master where type='table'")]
                found[rel] = self.norm(json.dumps({n: sorted(map(repr, db.execute(f'select * from "{n}"'))) for n in names}))
                db.close()
            elif p.name == "events.jsonl":
                rows = [json.loads(line) for line in p.read_text().splitlines()]
                found[rel] = self.norm("\n".join(
                    json.dumps({k: v for k, v in r.items() if k not in ("seq", "at")}, sort_keys=True) for r in rows))
            else:
                data = p.read_bytes()
                found[rel] = self.norm(data.decode(errors="backslashreplace")) if len(data) < 20000 else \
                    hashlib.sha256(data).hexdigest()
        found.update({f"outside: {p.name}": self.norm(p.read_text()) for p in self.ext.iterdir()})
        found["outside: git"] = self.norm(self.sh("git", "-C", str(self.repo), "worktree", "list", "--porcelain")
                                          + self.sh("git", "-C", str(self.repo), "for-each-ref"))
        return found


def diff(a, b):
    """Each path or stub that differs between two snaps, by name, with the first place where the two part."""
    def part(k):
        x, y = a.get(k, "(absent)"), b.get(k, "(absent)")
        at = max(len(os.path.commonprefix([x, y])) - 60, 0)
        return f"{k}: {x[at:at + 200]!r} => {y[at:at + 200]!r}"
    return [part(k) for k in sorted({*a, *b}) if a.get(k) != b.get(k)]
