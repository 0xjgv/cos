"""The canary: the installed `cos check` contract, `make test` as a lead's check runs it, on a clean checkout of the cos
repo's main, once per installed cos version and main SHA. `cos serve` runs a pass every 15 minutes on the orchestrator;
`cos doctor` reports a failed one, and `--alert` pops it up once.

It keeps everything in <state root>/.canary/, a dot dir, so retro and the ledger readers skip its ledger: repo/, its
own clone of COS_SRC (~/Code/cos), which it never writes in, fetching main from COS_SRC's origin; ledger/, made anew
each pass with the one task `canary`; logs/<version>-<sha7>.log; result.json, the last pass's {version, sha, exit,
log, at}; and lock, held by the pass that runs."""

import fcntl
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from . import __version__
from .bin import profiles

# The longest a pass runs, its git and ledger steps and the check together.
TIMEOUT_S = 3600
TASK = "canary"


class Failed(Exception):
    pass


def home():
    return profiles.state_root() / ".canary"


def src():
    return os.environ.get("COS_SRC") or os.path.expanduser("~/Code/cos")


def command(argv, cwd, end, env=None):
    """argv's exit and its stdout and stderr together; past end (a time.monotonic()) its process group is killed and
    the exit is None."""
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            return 127, f"{argv[0]}: {e}\n"
        try:
            code = proc.wait(max(end - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            code = None
        out.seek(0)
        text = out.read().decode(errors="replace")
    return code, text if code is not None else text + f"canary: killed at the pass's {TIMEOUT_S} s limit\n"


def step(argv, cwd, end, env=None):
    """argv's output, stripped; Failed, naming it, when it exits non-zero."""
    code, out = command(argv, cwd, end, env)
    if code != 0:
        raise Failed(f"{shlex.join(argv)}: exit {code}\n{out}")
    return out.strip()


def git(*args, cwd, end):
    return step(["git", *args], cwd, end)


def ledger(*args, env, end):
    """The installed cos's ledger, run from the canary's own dir, so it never imports the checkout's cos."""
    return step([sys.executable, "-m", "cos.cli", "ledger", *args], home(), end, env)


def check(env, end):
    """The installed `cos check` on the canary task, run as `cos serve` runs cos (serve.cos) from the canary's own
    dir: its exit and output."""
    return command([sys.executable, "-m", "cos.cli", "check", TASK], home(), end, env)


def result():
    """The last pass's record, {version, sha, exit, log, at}, or None."""
    try:
        record = json.loads((home() / "result.json").read_text())
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def run():
    """One pass: fetch main into the canary's clone and, unless the record holds this version and main's SHA, check
    it out clean, make the ledger task and run the check, then record it. A setup step that fails is recorded with its
    output; with no main fetched, or the lock held, it records nothing and prints one line."""
    root, end = home(), time.monotonic() + TIMEOUT_S
    repo = root / "repo"
    root.mkdir(parents=True, exist_ok=True)
    with (root / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"canary: another pass holds {root / 'lock'}", file=sys.stderr, flush=True)
            return
        try:
            if not (repo / ".git").is_dir():
                git("clone", "-q", src(), str(repo), cwd=root, end=end)
            git("remote", "set-url", "origin", git("remote", "get-url", "origin", cwd=src(), end=end), cwd=repo,
                end=end)
            git("fetch", "-q", "origin", "main", cwd=repo, end=end)
            sha = git("rev-parse", "FETCH_HEAD", cwd=repo, end=end)
        except Failed as e:
            print(f"canary: no main from {src()}: {str(e).splitlines()[0]}", file=sys.stderr, flush=True)
            return
        last = result() or {}
        if (last.get("version"), last.get("sha")) == (__version__, sha):
            return
        env = dict(os.environ, LEDGER_DIR=str(root / "ledger"), LEDGER_AS=TASK)
        try:
            git("checkout", "-q", "--detach", "-f", sha, cwd=repo, end=end)
            git("clean", "-q", "-ffdx", cwd=repo, end=end)
            shutil.rmtree(root / "ledger", ignore_errors=True)
            ledger("new", TASK, "canary", env=env, end=end)
            ledger("set", TASK, "check=make test", f"worktree={repo}", env=env, end=end)
        except Failed as e:
            code, text = 1, f"canary: a setup step failed: {e}"
        else:
            code, text = check(env, end)
            log = repo / ".cos/check" / f"{sha}.log"
            text += log.read_text(errors="replace") if log.is_file() else ""
        (root / "logs").mkdir(exist_ok=True)
        path = root / "logs" / f"{__version__}-{sha[:7]}.log"
        path.write_text(text)
        record = {"version": __version__, "sha": sha, "exit": code, "log": str(path),
                  "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        (root / "result.json.tmp").write_text(json.dumps(record) + "\n")
        os.replace(root / "result.json.tmp", root / "result.json")
        print(f"canary: cos check {__version__} on main @ {sha[:7]}: exit {code}; log {path}", file=sys.stderr,
              flush=True)
