"""The canary: the installed `cos check` contract, `make test` as a lead's check runs it, on a clean checkout of the cos
repo's main, once per installed cos version and main SHA. `cos serve` runs a pass every 15 minutes on the orchestrator;
a failed check's units (its last `FAILED:` line, scripts/test.py's) are each rerun alone up to RERUNS times, so `cos
doctor` can tell a defect from load, and `--alert` files it once for the cos ledger's chief.

It keeps everything in <state root>/.canary/, a dot dir, so retro and the ledger readers skip its ledger: repo/, its
own clone of COS_SRC (~/Code/cos), which it never writes in, fetching main from COS_SRC's origin; ledger/, made anew
each pass with the one task `canary`; logs/<version>-<sha7>.log, and logs/<version>-<sha7>.<unit>.log per rerun unit;
result.json, the last pass's {version, sha, exit, log, at, load, triage}; lock, held by the pass that runs; running,
the process group of the command a pass runs and the pass's deadline, which a pass killed with `cos serve` leaves
behind; and unfetched, the first failure to fetch main since the last fetch."""

import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from . import __version__
from .bin import profiles

# The longest a pass runs, its git and ledger steps, the check and its reruns together.
TIMEOUT_S = 3600
# scripts/test.py's last line on a failed run, its summary of a run interrupted before every unit ran, its summary of
# a run that ran one unit to the end, and a name it gives a unit: only such a name reaches make.
FAILED = re.compile(r"^FAILED: (.+)$", re.M)
INTERRUPTED = re.compile(r"^\d+ units \(interrupted\),", re.M)
RAN = re.compile(r"^1 units, ", re.M)
UNIT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
# How many times triage reruns a failed unit alone: a defect fails every one, a flake passes one.
RERUNS = 3
# How long main goes unfetched before `cos doctor` reports it: a pass that clones or fetches nothing records no result.
UNFETCHED_S = 3600
TASK = "canary"


class Failed(Exception):
    pass


def home():
    return profiles.state_root() / ".canary"


def src():
    return os.environ.get("COS_SRC") or os.path.expanduser("~/Code/cos")


def command(argv, cwd, end, env=None):
    """argv's exit and its stdout and stderr together; past end (a time.monotonic()) its process group is killed and
    the exit is None. The group's id and end, on the wall clock, are in <.canary>/running while it runs: a pass killed
    with `cos serve` leaves the group running in its own session, and the file says so to the next pass (`orphan`)."""
    running = home() / "running"
    with tempfile.TemporaryFile() as out:
        try:
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            return 127, f"{argv[0]}: {e}\n"
        try:
            running.write_text(f"{proc.pid} {time.time() + end - time.monotonic():.0f}\n")
            code = proc.wait(max(end - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            code = None
        finally:
            running.unlink(missing_ok=True)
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


def orphan():
    """The process group <.canary>/running names while it still runs before its pass's end, else None, the file
    removed: past that end it is killed, since its pass is gone and nothing else holds it to TIMEOUT_S."""
    path = home() / "running"
    if not path.exists():
        return None
    # PermissionError: the id now names another user's group, so the canary's own is gone.
    with contextlib.suppress(ValueError, ProcessLookupError, PermissionError):
        pgid, end = map(int, path.read_text().split())
        if pgid <= 1:
            raise ValueError(pgid)
        live = time.time() < end
        os.killpg(pgid, 0 if live else signal.SIGKILL)
        if live:
            return pgid
    path.unlink()
    return None


def unfetched():
    """The first failure to fetch main since the last fetch, as (when, its line), or None."""
    path = home() / "unfetched"
    try:
        return path.stat().st_mtime, path.read_text().strip()
    except OSError:
        return None


def load():
    """This machine's load average over the last minute."""
    return round(os.getloadavg()[0], 2)


def triage(text, repo, env, end, log):
    """Each unit the last FAILED: line in text names, rerun alone in repo, one after another, through `make test
    UNITS=<unit>` so make test's environment applies, until a rerun passes or RERUNS have run: {unit, load before its
    first rerun, exits, exit, log}, each rerun's output appended to <log's stem>.<unit>.log. exits holds each rerun's
    exit, None for one that did not run its unit to the end (no RAN summary: interrupted or killed); exit is 0 when one
    passed (a flake), the last exit when all RERUNS ran and failed (a defect), else None (no verdict). A unit past end,
    or a name no unit has, is not rerun (load, exit and log None, exits empty)."""
    found = FAILED.findall(text)
    out = []
    for unit in found[-1].split() if found else []:
        if not UNIT.fullmatch(unit) or time.monotonic() >= end:
            out.append({"unit": unit, "load": None, "exit": None, "exits": [], "log": None})
            continue
        before, exits, path = load(), [], log.with_name(f"{log.stem}.{unit}.log")
        with path.open("w") as f:
            while len(exits) < RERUNS and 0 not in exits and time.monotonic() < end:
                code, rerun = command(["make", "test", f"UNITS={unit}"], repo, end, env)
                f.write(f"canary: rerun {len(exits) + 1} of {RERUNS}\n{rerun}")
                exits.append(code if RAN.search(rerun) else None)
        failed = len(exits) == RERUNS and not {0, None} & set(exits)
        out.append({"unit": unit, "load": before, "exit": 0 if 0 in exits else exits[-1] if failed else None,
                    "exits": exits, "log": str(path)})
    return out


def result():
    """The last pass's record, {version, sha, exit, log, at, load, triage}, or None."""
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
        if pgid := orphan():
            print(f"canary: process group {pgid}, an earlier pass's command, still runs; skipping this pass",
                  file=sys.stderr, flush=True)
            return
        try:
            if not (repo / ".git").is_dir():
                git("clone", "-q", src(), str(repo), cwd=root, end=end)
            git("remote", "set-url", "origin", git("remote", "get-url", "origin", cwd=src(), end=end), cwd=repo,
                end=end)
            git("fetch", "-q", "origin", "main", cwd=repo, end=end)
            sha = git("rev-parse", "FETCH_HEAD", cwd=repo, end=end)
        except Failed as e:
            line = str(e).splitlines()[0]
            # Its mtime is the first failure's, which `cos doctor` reports after an hour.
            with contextlib.suppress(FileExistsError):
                with (root / "unfetched").open("x") as first:
                    first.write(line + "\n")
            print(f"canary: no main from {src()}: {line}", file=sys.stderr, flush=True)
            return
        (root / "unfetched").unlink(missing_ok=True)
        last = result() or {}
        if (last.get("version"), last.get("sha")) == (__version__, sha):
            return
        env = dict(os.environ, LEDGER_DIR=str(root / "ledger"), LEDGER_AS=TASK)
        (root / "logs").mkdir(exist_ok=True)
        path, started = root / "logs" / f"{__version__}-{sha[:7]}.log", None
        try:
            git("checkout", "-q", "--detach", "-f", sha, cwd=repo, end=end)
            git("clean", "-q", "-ffdx", cwd=repo, end=end)
            shutil.rmtree(root / "ledger", ignore_errors=True)
            ledger("new", TASK, "canary", env=env, end=end)
            ledger("set", TASK, "check=make test", f"worktree={repo}", env=env, end=end)
        except Failed as e:
            code, text = 1, f"canary: a setup step failed: {e}"
        else:
            started = load()
            code, text = check(env, end)
            log = repo / ".cos/check" / f"{sha}.log"
            text += log.read_text(errors="replace") if log.is_file() else ""
        path.write_text(text)
        reruns = triage(text, repo, env, end, path) if code else []
        record = {"version": __version__, "sha": sha, "exit": code, "log": str(path),
                  "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "load": started, "triage": reruns}
        (root / "result.json.tmp").write_text(json.dumps(record) + "\n")
        os.replace(root / "result.json.tmp", root / "result.json")
        print(f"canary: cos check {__version__} on main @ {sha[:7]}: exit {code}; log {path}", file=sys.stderr,
              flush=True)
