"""Run every tests/*.sh and each unittest TestCase class in tests/test_*.py as its own process, -j at a time.

Every runner on the machine shares one budget of a slot per core: a unit starts only once it holds a free slot.

Usage: scripts/test.py [-j N] [FILTER ...]  (a FILTER keeps the unit it names, else the units whose name contains it)
       scripts/test.py --list [--root DIR] [FILTER ...]  (print each unit's name, of DIR's tests, and run nothing)
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import site
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A unit's whole environment is base() and a temp HOME of its own: only these of the runner's variables (CI's
# COS_REQUIRE_DURABLE turns a durable skip into a failure), then junk
# where a forgotten stub would reach real state (a chief's ledger, this machine's restate-server, Reason's pop-ups).
PASSED = ("PATH", "LANG", "LC_ALL", "TMPDIR", "COS_REQUIRE_DURABLE")
JUNK = {"LEDGER_AS": "leaked-ledger-as", "LEDGER_DIR": "/nonexistent/leaked-ledger-dir",
        "COS_RESTATE_INGRESS": "http://127.0.0.1:9", "COS_RESTATE_ADMIN": "http://127.0.0.1:9",
        "BUMP": "leaked-bump", "COS_ROLE": "leaked-cos-role", "REASON_NETWORK": "/nonexistent/leaked-reason-network"}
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
    """Every unit's environment but HOME: a durable unit finds restate-sdk where the runner would, never downloads it."""
    env = {k: os.environ[k] for k in PASSED if k in os.environ}
    env["COS_TEST_PYTHON"] = sys.executable
    env["PYTHONUSERBASE"] = site.getuserbase()
    if uv := shutil.which("uv"):  # a unit whose uv lookup failed resolves packages into its temp HOME instead
        done = subprocess.run([uv, "cache", "dir", "--color", "never"], stdout=subprocess.PIPE, text=True)
        if done.returncode == 0 and done.stdout.strip():
            env["UV_CACHE_DIR"] = os.path.abspath(done.stdout.strip())
    return {**env, **JUNK}


def units(env, root=ROOT):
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
    first = lambda name: name.endswith(".sh") or name.startswith("test_durable")
    return sorted(found, key=lambda u: (not first(u[0]), -tests.get(u[0], 0), u[0]))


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


def run(todo, jobs, done, env):
    """Units stay in this process's group, so `cos verify`'s group kill ends them; an interrupt ends them here."""
    running = []
    try:
        while todo or running:
            while todo and len(running) < jobs and (held := slot()) is not None:
                name, argv = todo.pop(0)
                out, home = tempfile.TemporaryFile(), tempfile.mkdtemp(prefix="cos-test-home-")
                running.append((name, out, home, held, time.monotonic(), subprocess.Popen(
                    argv, cwd=ROOT, env={**env, "HOME": home}, stdout=out, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL)))
            time.sleep(0.1)
            for unit in [u for u in running if u[5].poll() is not None]:
                running.remove(unit)
                name, out, home, held, start, proc = unit
                os.close(held)
                shutil.rmtree(home, ignore_errors=True)
                secs = time.monotonic() - start
                out.seek(0)
                done.append((name, proc.returncode, secs, out.read().decode(errors="replace")))
                print(f"{'ok  ' if proc.returncode == 0 else 'FAIL'} {secs:6.1f}s {name}", flush=True)
    finally:
        for *_, proc in running:
            proc.terminate()
        end = time.monotonic() + 5
        for _, _, home, held, _, proc in running:
            try:
                proc.wait(max(end - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                proc.kill()
            os.close(held)
            shutil.rmtree(home, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-j", type=int, default=os.cpu_count(), metavar="N", help="units at a time (default: cores)")
    parser.add_argument("--list", action="store_true", help="print each unit's name, one a line, and run nothing")
    parser.add_argument("--root", type=Path, metavar="DIR", help="with --list, list DIR's tests (default: this repo's)")
    parser.add_argument("filters", nargs="*", metavar="FILTER")
    args = parser.parse_args()
    if args.j < 1:
        parser.error("-j must be at least 1")
    if args.root and not args.list:
        parser.error("--root needs --list")
    env = base()
    found = units(env, args.root.resolve() if args.root else ROOT)
    names = {name for name, _ in found}
    todo = [u for u in found if not args.filters or any(u[0] == f if f in names else f in u[0] for f in args.filters)]
    if args.list:
        print("".join(f"{name}\n" for name in sorted(name for name, _ in todo)), end="")
        return
    if not todo:
        sys.exit(f"no unit matches {' '.join(args.filters)}")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    start, done, interrupted = time.monotonic(), [], False
    try:
        run(todo, args.j, done, env)
    except KeyboardInterrupt:
        interrupted = True
    failed = [d for d in done if d[1] != 0]
    for name, code, _, output in failed:
        print(f"\n===== FAIL {name} (exit {code})\n{output}", end="")
    skipped = sum(int(n) for d in done for n in re.findall(r"skipped=(\d+)", d[3]))
    print(f"\n{len(done)} units{' (interrupted)' if interrupted else ''}, {len(failed)} failed, {skipped} tests skipped, "
          f"{time.monotonic() - start:.1f}s wall; slowest:")
    for name, _, secs, _ in sorted(done, key=lambda d: -d[2])[:10]:
        print(f"  {secs:6.1f}s {name}")
    if failed:
        print("FAILED: " + " ".join(d[0] for d in failed))
    sys.exit(130 if interrupted else 1 if failed else 0)


if __name__ == "__main__":
    main()
