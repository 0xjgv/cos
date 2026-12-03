"""Run every tests/*.sh and each unittest TestCase class in tests/test_*.py as its own process, -j at a time.

Usage: scripts/test.py [-j N] [FILTER ...]  (a FILTER keeps the unit it names, else the units whose name contains it)
"""
import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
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


def units():
    found = [(p.name, ["bash", f"tests/{p.name}"]) for p in sorted(ROOT.glob("tests/*.sh"))]
    files = sorted(p.name for p in ROOT.glob("tests/test_*.py"))
    classes = json.loads(subprocess.run([sys.executable, "-c", COLLECT, *files], cwd=ROOT, check=True,
                                        stdout=subprocess.PIPE, text=True).stdout)
    for f, names in classes.items():
        discover = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", f]
        if any(n.startswith("unittest.") for n in names):
            found.append((f.removesuffix(".py"), discover))
        else:
            found += [(n, [*discover, "-k", n + "."]) for n in names]
    tests = {n: count for names in classes.values() for n, count in names.items()}
    first = lambda name: name.endswith(".sh") or name.startswith("test_durable")
    return sorted(found, key=lambda u: (not first(u[0]), -tests.get(u[0], 0), u[0]))


def run(todo, jobs, done):
    """Units stay in this process's group, so the canary's group kill ends them; an interrupt ends them here."""
    running = []
    try:
        while todo or running:
            while todo and len(running) < jobs:
                name, argv = todo.pop(0)
                out = tempfile.TemporaryFile()
                running.append((name, out, time.monotonic(), subprocess.Popen(
                    argv, cwd=ROOT, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)))
            time.sleep(0.1)
            for unit in [u for u in running if u[3].poll() is not None]:
                running.remove(unit)
                name, out, start, proc = unit
                secs = time.monotonic() - start
                out.seek(0)
                done.append((name, proc.returncode, secs, out.read().decode(errors="replace")))
                print(f"{'ok  ' if proc.returncode == 0 else 'FAIL'} {secs:6.1f}s {name}", flush=True)
    finally:
        for *_, proc in running:
            proc.terminate()
        end = time.monotonic() + 5
        for *_, proc in running:
            try:
                proc.wait(max(end - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                proc.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-j", type=int, default=os.cpu_count(), metavar="N", help="units at a time (default: cores)")
    parser.add_argument("filters", nargs="*", metavar="FILTER")
    args = parser.parse_args()
    if args.j < 1:
        parser.error("-j must be at least 1")
    found = units()
    names = {name for name, _ in found}
    todo = [u for u in found if not args.filters or any(u[0] == f if f in names else f in u[0] for f in args.filters)]
    if not todo:
        sys.exit(f"no unit matches {' '.join(args.filters)}")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    start, done, interrupted = time.monotonic(), [], False
    try:
        run(todo, args.j, done)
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
