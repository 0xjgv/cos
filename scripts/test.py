"""Run every tests/*.sh and each unittest TestCase class in tests/test_*.py as its own process, -j at a time.

Every runner on the machine shares one budget of a slot per core: a unit starts only once it holds a free slot.
A unit still running --timeout seconds after it started is killed, its whole process group, and fails as timed out.

Usage: scripts/test.py [-j N] [--timeout SECONDS] [FILTER ...]
       scripts/test.py --list [--root DIR] [FILTER ...]  (print each unit's name, of DIR's tests, and run nothing)
A FILTER keeps the unit it names, else the units whose name contains it; one that keeps no unit is an error.
"""
import argparse
import fcntl
import json
import math
import os
import re
import select
import shutil
import signal
import site
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A unit's whole environment is base() and a temp HOME of its own: only these of the runner's variables, then junk
# where a forgotten stub would reach real state (a chief's ledger, the admin of this machine's restate-server, which
# scripts/restate_cutover.py reads, Reason's pop-ups).
PASSED = ("PATH", "LANG", "LC_ALL", "TMPDIR")
JUNK = {"LEDGER_AS": "leaked-ledger-as", "LEDGER_DIR": "/nonexistent/leaked-ledger-dir",
        "COS_RESTATE_ADMIN": "http://127.0.0.1:9",
        "BUMP": "leaked-bump", "COS_ROLE": "leaked-cos-role", "REASON_NETWORK": "/nonexistent/leaked-reason-network"}
# A unit may run TIMEOUT seconds: room for a slow machine (the slowest healthy unit, test_queue.Decide, took 95 s in a
# full run on a 10-core Mac, and longer while other runners share its slots), and short enough that CI, whose whole run
# takes about 6 of its job's 30 minutes, names a unit that hangs before the job is cut. A unit stopped gets GRACE
# seconds between SIGTERM and SIGKILL.
TIMEOUT, GRACE = 900, 5
COLLECT = """
import collections, contextlib, json, sys, unittest
def ids(suite):
    for t in suite:
        yield from ids(t) if isinstance(t, unittest.TestSuite) else [t.id()]
found = {}
with contextlib.redirect_stdout(sys.stderr):
    for f in sys.argv[1:]:
        found[f] = collections.Counter(i.rsplit(".", 1)[0] for i in ids(unittest.TestLoader().discover("tests", f)))
print(json.dumps(found))
"""


def base():
    """Every unit's environment but HOME: a unit finds packages and uv's cache where the runner would, never downloads
    them."""
    env = {k: os.environ[k] for k in PASSED if k in os.environ}
    env["PYTHONUSERBASE"] = site.getuserbase()
    if uv := shutil.which("uv"):  # a unit whose uv lookup failed resolves packages into its temp HOME instead
        if cache := os.environ.get("UV_CACHE_DIR"):
            env["UV_CACHE_DIR"] = os.path.abspath(cache)
        else:
            done = subprocess.run([uv, "cache", "dir", "--color", "never"], stdout=subprocess.PIPE, text=True)
            if done.returncode == 0 and done.stdout.strip():
                env["UV_CACHE_DIR"] = os.path.abspath(done.stdout.strip())
    return {**env, **JUNK}


def timings_path():
    return Path.home() / ".cache" / "cos-test-times.json"


def load_timings():
    """{unit name: last elapsed seconds} cached under HOME, or {} when absent or unreadable."""
    try:
        data = json.loads(timings_path().read_text())
        if not isinstance(data, dict):
            return {}
        found = {}
        for k, v in data.items():
            if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool):
                secs = float(v)
                if math.isfinite(secs):
                    found[k] = secs
        return found
    except (OSError, ValueError, OverflowError):
        return {}


def save_timings(done):
    """Merge passing units' elapsed times into the HOME cache atomically under a lock; ignore cache I/O failures."""
    passed = [(name, secs) for name, why, secs, _ in done if why is None]
    if not passed:
        return
    path = timings_path()
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(f"{path.name}.lock"), "a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                merged = load_timings()
                for name, secs in passed:
                    merged[name] = round(secs, 3)
                tmp.write_text(json.dumps(merged, sort_keys=True))
                os.replace(tmp, path)
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass


def units(env, root=ROOT, times=None):
    found = [(p.name, ["bash", f"tests/{p.name}"]) for p in sorted(root.glob("tests/*.sh"))]
    files = sorted(p.name for p in root.glob("tests/test_*.py"))
    # Discovery imports every test module, and writes no bytecode beside it: cos verify lists a tree before its check.
    with tempfile.TemporaryDirectory(prefix="cos-test-home-") as home:
        classes = json.loads(subprocess.run([sys.executable, "-B", "-c", COLLECT, *files], cwd=root, check=True,
                                            env={**env, "HOME": home}, stdout=subprocess.PIPE, text=True).stdout)
    for f, names in classes.items():
        discover = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", f]
        if any(n.startswith("unittest.") for n in names):
            found.append((f.removesuffix(".py"), discover))
        else:
            found += [(n, [*discover, "-k", n + "."]) for n in names]
    tests = {n: count for names in classes.values() for n, count in names.items()}
    known = times or {}
    return sorted(found, key=lambda u: (u[0] not in known, -known.get(u[0], 0.0),
                                        not u[0].endswith(".sh"), -tests.get(u[0], 0), u[0]))


def slot():
    """The fd of a free one of the machine's slots, one per core, locked until it closes (or this process dies);
    None while every runner's units hold them all. They live under HOME, which every lead shares and
    a runner inside a unit, with that unit's temp HOME, does not."""
    slots = Path.home() / ".cache" / "cos-test-slots"
    slots.mkdir(parents=True, exist_ok=True)
    for i in range(os.cpu_count()):
        fd = os.open(slots / str(i), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            os.close(fd)
    return None


class Unit:
    """A unit running in a process group of its own, so a kill of the group ends what the unit started too. The group's
    leader outlives the unit, so nothing else takes the group's id while it is signalled; it ignores SIGTERM and blocks
    on a pipe only the runner holds, and when that closes, as it does when the runner dies (by SIGKILL too, as
    `cos verify` ends a check that outlives its SIGTERM), it kills the group."""

    def __init__(self, name, argv, env, held):
        self.name, self.held, self.start = name, held, time.monotonic()
        self.out, self.home = tempfile.TemporaryFile(), tempfile.mkdtemp(prefix="cos-test-home-")
        # preexec_fn, which this single-threaded runner may use: Popen's process_group needs Python 3.11, and the
        # runner runs under the system python3 (3.9) too.
        self.leader = subprocess.Popen(["/bin/sh", "-c", 'trap "" TERM; read -r x; kill -KILL 0'], cwd="/", env={},
                                       stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       preexec_fn=os.setpgrp)
        self.proc = subprocess.Popen(argv, cwd=ROOT, env={**env, "HOME": self.home}, stdout=self.out,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                     preexec_fn=lambda: os.setpgid(0, self.leader.pid))

    def signal(self, sig):
        try:
            os.killpg(self.leader.pid, sig)
        except (ProcessLookupError, PermissionError):  # macOS refuses a group of zombies
            pass

    def kill(self):
        self.signal(signal.SIGKILL)
        self.proc.kill()  # had it left the group
        self.proc.wait()

    def close(self):
        """Its output, once nothing of its group is left, its slot is free and its HOME is gone."""
        self.kill()
        self.leader.stdin.close()
        self.leader.wait()
        os.close(self.held)
        shutil.rmtree(self.home, ignore_errors=True)
        self.out.seek(0)
        data = self.out.read().decode(errors="replace")
        self.out.close()
        return data


def stop(units):
    """End units: SIGTERM to each one's group, so a unit's EXIT trap runs, then SIGKILL to what GRACE seconds leave."""
    for unit in units:
        unit.signal(signal.SIGTERM)
    end = time.monotonic() + GRACE
    for unit in units:
        try:
            unit.proc.wait(max(end - time.monotonic(), 0))
        except subprocess.TimeoutExpired:
            pass
        unit.kill()


def run(todo, jobs, done, cut, env, timeout, told):
    """Run todo's units, each to done as (name, why it failed or None, seconds, output); one running past timeout
    seconds is stopped and fails. Once told holds a signal, no unit starts: one that has ended goes to done all the
    same, and the units still running are stopped, each to cut as (name, seconds, output)."""
    running = []
    sig_r, sig_w = os.pipe()
    os.set_blocking(sig_r, False)
    os.set_blocking(sig_w, False)

    def wake(_signum, _frame):
        try:
            os.write(sig_w, b"\0")
        except OSError:
            pass

    prev_chld = signal.signal(signal.SIGCHLD, wake)

    def settle(late=()):
        for unit in [u for u in running if u.proc.poll() is not None]:
            secs = time.monotonic() - unit.start
            why = (f"timed out after {timeout:g} s" if unit in late
                   else f"exit {unit.proc.returncode}" if unit.proc.returncode else None)
            done.append((unit.name, why, secs, unit.close()))
            running.remove(unit)
            print(f"{'FAIL' if why else 'ok  '} {secs:6.1f}s {unit.name}{f' ({why})' if unit in late else ''}",
                  flush=True)

    try:
        while (todo or running) and not told:
            while todo and not told and len(running) < jobs and (held := slot()) is not None:
                running.append(Unit(*todo.pop(0), env, held))
            if not told and not any(u.proc.poll() is not None for u in running):
                try:
                    select.select([sig_r], [], [], 0.1)
                except InterruptedError:
                    pass
                try:
                    while os.read(sig_r, 4096):
                        pass
                except BlockingIOError:
                    pass
            late = [u for u in running if u.proc.poll() is None and time.monotonic() - u.start > timeout]
            stop(late)
            settle(late)
        settle()
    finally:
        signal.signal(signal.SIGCHLD, prev_chld)
        os.close(sig_r)
        os.close(sig_w)
        stop(running)
        for unit in running:
            cut.append((unit.name, time.monotonic() - unit.start, unit.close()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-j", type=int, default=os.cpu_count(), metavar="N", help="units at a time (default: cores)")
    parser.add_argument("--timeout", type=float, default=TIMEOUT, metavar="SECONDS",
                        help=f"a unit running longer is killed and fails (default: {TIMEOUT})")
    parser.add_argument("--list", action="store_true", help="print each unit's name, one a line, and run nothing")
    parser.add_argument("--root", type=Path, metavar="DIR", help="with --list, list DIR's tests (default: this repo's)")
    parser.add_argument("filters", nargs="*", metavar="FILTER")
    args = parser.parse_args()
    if args.j < 1:
        parser.error("-j must be at least 1")
    if not args.timeout > 0:
        parser.error("--timeout must be over 0")
    if args.root and not args.list:
        parser.error("--root needs --list")
    env = base()
    found = units(env, args.root.resolve() if args.root else ROOT, None if args.list else load_timings())
    names = {name for name, _ in found}
    keeps = {f: [u for u in found if (u[0] == f if f in names else f in u[0])] for f in args.filters}
    if unmatched := [f for f, kept in keeps.items() if not kept]:
        parser.error(f"no unit matches {' '.join(unmatched)}")
    todo = [u for u in found if not keeps or any(u in kept for kept in keeps.values())]
    if args.list:
        print("".join(f"{name}\n" for name in sorted(name for name, _ in todo)), end="")
        return
    if not todo:
        sys.exit("no unit to run")
    # A signal is kept, never raised: a second one, as a terminal's SIGHUP after a SIGTERM, must not cut short the
    # report of what the first one stopped. An interrupt (Ctrl-C) ignored when the runner started stays ignored.
    told = []
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        if sig != signal.SIGINT or signal.getsignal(sig) != signal.SIG_IGN:
            signal.signal(sig, lambda signum, frame: told.append(signum))
    start, done, cut = time.monotonic(), [], []
    run(todo, args.j, done, cut, env, args.timeout, told)
    save_timings(done)
    interrupted = bool(told)
    failed = [d for d in done if d[1]]
    for name, why, _, output in failed:
        print(f"\n===== FAIL {name} ({why})\n{output}", end="")
    for name, secs, output in cut:
        print(f"\n===== INTERRUPTED {name} (after {secs:.1f}s)\n{output}", end="")
    skipped = sum(int(n) for d in done for n in re.findall(r"skipped=(\d+)", d[3]))
    stopped = f" (interrupted: {len(cut)} running, {len(todo)} not started)" if interrupted else ""
    print(f"\n{len(done)} units{stopped}, {len(failed)} failed, {skipped} tests skipped, "
          f"{time.monotonic() - start:.1f}s wall; slowest:")
    for name, _, secs, _ in sorted(done, key=lambda d: -d[2])[:10]:
        print(f"  {secs:6.1f}s {name}")
    if failed:
        print("FAILED: " + " ".join(d[0] for d in failed))
    if cut:
        print("INTERRUPTED: " + " ".join(c[0] for c in cut))
    sys.exit(130 if interrupted else 1 if failed else 0)


if __name__ == "__main__":
    main()
