#!/usr/bin/env python3
"""cos verify: run a task's check at its worktree's HEAD in a clean worktree of cos's own, audit the units it ran by
the base branch's test runner, and record the verdict at that commit: the record cos evidence, cos queue and cos
merge-verified read.

usage: cos verify [<task>]
       verify.py --judge <sha> <command>

The task, $LEDGER_AS by default, is read with ledger show --json: its check and worktree fields. It refuses a done or
dropped task, one with no check field (nothing to verify: cos evidence stays its gate), and a dirty worktree (commit
first; .cos/ is added to the repo's info/exclude, as cos check adds it). At the worktree's HEAD H, under
<state root>/verify/ (COS_STATE, else ${XDG_STATE_HOME:-~/.local/state}/cos), it:
  - holds an exclusive flock on H.running while it runs (the file stays after): a second run at H refuses, and a
    marker no live run locks, as a SIGKILLed run leaves it, is no run;
  - fetches origin's default branch (origin/HEAD, else main) into a ref of its own: its tip B is the base, and M,
    the merge-base of B and H, is where H forked from it;
  - checks H out, and M when B's scripts/test.py lists units, with git worktree add --detach under work/ (hooks and
    sparse checkout off), and removes each with git worktree remove --force when it ends, interrupted or not; no git
    command, nor the check, sees the caller's repository-local git variables (GIT_DIR, GIT_INDEX_FILE, ...), and
    replace objects are off;
  - lists the units, before the check can change either tree, when B's scripts/test.py lists them (its text holds
    --list): required, its list of M's tree, so a unit B gained after H forked is not H's to run; listed, its list of
    H's tree. A runner that holds --list and cannot list a tree fails H, units null (the base's runner could not
    list the merge-base's|the head's units: <its stderr's last line>); one with no --list, or none at B, leaves units
    null, and the exit alone judges;
  - runs the check there as cos check does (bash -o pipefail -c, stdin /dev/null), in its own process group, its
    output to a temp file of this run's, which becomes H.log only beside a record, so an interrupted run leaves an
    earlier record's log as it was;
  - fails when the check exits non-zero, moves HEAD or changes tracked files; and, when units were listed, when no
    unit ran while M requires some, a listed unit has no `ok <secs>s <unit>` line (not run or failed: <unit>), or a
    required unit is not listed while the diff M..H (renames as a delete and an add) neither changes nor deletes its
    file (dropped: <unit>; x.sh is tests/x.sh, test_m and test_m.Class are tests/test_m.py); a required unit whose
    file the diff changes or deletes is removed in diff, which passes;
  - writes H.log, then H.json through a temp file: sha, base (B), merge_base (M), verifier (<cos version>@<commit>),
    command, exit, verdict (pass or fail), why (each failure), units ({required, listed, ok} counts and {not_run,
    dropped, removed} names, or null), skipped (the tests every runner summary in the log counts as skipped, else
    null), wall_s, load (the 1-minute load average before and after the check), log and at (UTC).
It prints `verify: pass|fail at <sha7> in <n>s: <record>`, then each why, the units removed in diff and the tests it
skipped, one a line, and exits 0 on a pass, 1 on a fail, 2 when it refuses or cannot run, 130 when interrupted (no
record).

read is the one reader of a record file: judge, which cos evidence runs as --judge and review_queue.py and standing.py
import, notes, which review_queue.py imports, and cos/cli.py's doctor, which reads wall_s. --judge exits 0 printing
the record's path and its notes when no run holds the marker's lock at sha and the record at exactly sha is a pass of
command throughout (verdict pass, exit 0, no why, and no unit not run or dropped), else 1 printing why: running (a run
holds the lock, whatever the record says), no record, for another head, for another command, the record's first why,
failed, or not a consistent pass.

Runs under the system python3 (3.9); stdlib only.
"""
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import profiles

HERE = Path(__file__).resolve().parent
USAGE = "usage: cos verify [<task>]"
NO_RECORD, RUNNING = "no record", "running"
# scripts/test.py's summary line: a skipped test prints ok like a passing one, so its count is shown, never judged.
SKIPPED = re.compile(r"^\d+ units(?: \(interrupted\))?, \d+ failed, (\d+) tests skipped,", re.M)
SHA = re.compile(r"[0-9a-f]{40,64}")
# The runner's line for a unit that passed: ok, its seconds, its name.
OK = re.compile(r"^ok\s+[0-9.]+s (\S+)$", re.M)
# shortcut: python3.13 is the interpreter cos's Makefile runs scripts/test.py with, and a module an older python cannot
# import lists as one unit, not its classes; read the base's own choice once another repo adopts the runner.
PYTHON = shutil.which("python3.13") or sys.executable
# No hook of the lead's repo runs in a checkout or fetch of cos verify's, and a checkout holds the whole commit,
# whatever sparse checkout the lead's repo sets: a unit outside its cone is required all the same.
GIT = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.sparseCheckout=false")
# The environment of every git command and of the check: a caller's repository-local git variables (a hook's GIT_DIR
# or GIT_INDEX_FILE) would aim them at the caller's repo or index, and a replace object would check out other contents
# than the SHA recorded.
ENV = {k: v for k, v in os.environ.items() if k not in (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")}
ENV["GIT_NO_REPLACE_OBJECTS"] = "1"


class Refused(Exception):
    """Why this run cannot verify (exit 2)."""


def records():
    return profiles.state_root() / "verify"


def read(sha):
    """The record at sha, else None."""
    try:
        r = json.loads((records() / f"{sha}.json").read_text()) if SHA.fullmatch(sha) else None
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def locked(marker):
    """Whether a run holds marker's lock now: this one could not take it, and holds none after."""
    try:
        fd = os.open(marker, os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        return False
    except BlockingIOError:
        return True
    finally:
        os.close(fd)


def judge(sha, command):
    """None when no run holds sha's marker and the record at exactly sha is a pass of command throughout; else why,
    one line. The lock first: a run at sha may yet replace a passing record with a failing one."""
    if SHA.fullmatch(sha) and locked(records() / f"{sha}.running"):
        return RUNNING
    r = read(sha)
    if r is None:
        return NO_RECORD
    if r.get("sha") != sha:
        return "for another head"
    if r.get("command") != command:
        return "for another command"
    why, units = r.get("why"), r.get("units")
    if isinstance(why, list) and why:
        return str(why[0])
    if r.get("verdict") == "pass" and r.get("exit") == 0 and why == [] and (
            units is None or isinstance(units, dict) and not units.get("not_run") and not units.get("dropped")):
        return None
    return "failed" if r.get("verdict") == "fail" else "not a consistent pass"


def notes(sha):
    """What the record at sha passed with that weakens a test, for the human to see: the units removed in diff and the
    tests the run skipped."""
    r = read(sha) or {}
    units, skipped = r.get("units"), r.get("skipped")
    removed = [str(u) for u in units.get("removed") or []] if isinstance(units, dict) else []
    return ([f"removed in diff: {', '.join(removed)}"] if removed else []) + \
        ([f"{skipped} tests skipped"] if isinstance(skipped, int) and skipped > 0 else [])


def git(*args):
    """git's stdout, stripped; Refused naming its stderr's last line when it fails."""
    done = subprocess.run([*GIT, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=ENV)
    if done.returncode:
        raise Refused(f"git {' '.join(args[2:4])} failed: {(done.stderr.strip().splitlines() or ['no output'])[-1]}")
    return done.stdout.strip()


def task(name):
    try:
        done = subprocess.run(["ledger", "show", "--json", name], capture_output=True, text=True)
        t = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError):
        t = None
    if not isinstance(t, dict) or t.get("id") != name or t.get("state") in ("done", "dropped"):
        raise Refused(f"{name}: no open task")
    return t


def clean(name, wt):
    """HEAD of worktree wt, refusing a dirty one. .cos/ goes in the repo's info/exclude first, as cos check adds it, so
    the lead's evidence there is no dirt."""
    try:
        sha = git("-C", wt, "rev-parse", "--verify", "-q", "HEAD")
    except Refused:
        raise Refused(f"{name}: {wt} is not a git worktree with a commit") from None
    x = Path(git("-C", wt, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "info" / "exclude"
    try:
        if ".cos/" not in (x.read_text().splitlines() if x.exists() else []):
            x.parent.mkdir(parents=True, exist_ok=True)
            with x.open("a") as f:
                f.write(".cos/\n")
    except OSError:
        raise Refused(f"{name}: cannot write {x}") from None
    if git("-C", wt, "status", "--porcelain", "--untracked-files=all"):
        raise Refused(f"{name}: {wt} has uncommitted changes: commit first")
    return sha


def claim(marker):
    """marker's descriptor, holding its exclusive lock until it is closed or this process ends, else None while
    another run holds it. The file stays: unlinked, a run could lock its old inode while the next locks a new one."""
    fd = os.open(marker, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return fd
    except BlockingIOError:
        os.close(fd)
        return None


def base_tip(wt):
    """The tip of origin's default branch, fetched now into a ref of this run's own, which no other fetch moves."""
    ref = subprocess.run([*GIT, "-C", wt, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
                         capture_output=True, text=True, env=ENV).stdout.strip()
    default = ref[len("origin/"):] if ref.startswith("origin/") else "main"
    mine = f"refs/cos-verify/base-{os.getpid()}"
    try:
        # No FETCH_HEAD: the lead's own, of a fetch of its own, stays what it merges next.
        git("-C", wt, "fetch", "-q", "--no-write-fetch-head", "origin", f"+refs/heads/{default}:{mine}")
        return git("-C", wt, "rev-parse", "--verify", f"{mine}^{{commit}}")
    finally:
        subprocess.run([*GIT, "-C", wt, "update-ref", "-d", mine], capture_output=True, env=ENV)


def check_out(wt, tree, commit, added):
    tree.parent.mkdir(parents=True, exist_ok=True)
    git("-C", wt, "worktree", "add", "-q", "--detach", str(tree), commit)
    added.append(tree)


def execute(check, tree, log):
    """The check's exit, run in tree in its own process group, its output to log; an interrupt ends the group."""
    with open(log, "wb") as out:
        proc = subprocess.Popen(["bash", "-o", "pipefail", "-c", check], cwd=tree, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=ENV)
        try:
            return proc.wait()
        finally:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()


def listed(runner, tree, whose):
    """(the unit names runner lists in tree, None), else (None, why it cannot, naming whose units they are)."""
    done = subprocess.run([PYTHON, str(runner), "--list", "--root", str(tree)], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, env=ENV)
    if done.returncode:
        last = (done.stderr.strip().splitlines() or ["no output"])[-1]
        return None, f"the base's runner could not list {whose} units: {last}"
    return done.stdout.split(), None


def unit_file(unit):
    return f"tests/{unit}" if unit.endswith(".sh") else f"tests/{unit.split('.')[0]}.py"


def audit(wt, fork, sha, lists, output):
    """(units, why): the run's units judged by lists, listed's of the merge-base fork's tree (required) and of sha's;
    (None, each why) when either could not be listed."""
    (required, unlisted), (heads, unread) = lists
    if unlisted or unread:
        return None, [w for w in (unlisted, unread) if w]
    ok = set(OK.findall(output))
    changed = set(git("-C", wt, "diff", "--name-only", "--no-renames", fork, sha).splitlines())
    gone = [u for u in required if u not in heads]
    units = {"required": len(required), "listed": len(heads), "ok": len(ok),
             "not_run": [u for u in heads if u not in ok],
             "dropped": [u for u in gone if unit_file(u) not in changed],
             "removed": [u for u in gone if unit_file(u) in changed]}
    why = ([f"no unit ran, and the base requires {len(required)}"] if required and not ok else []) \
        + [f"not run or failed: {u}" for u in units["not_run"]] + [f"dropped: {u}" for u in units["dropped"]]
    return units, why


def verifier():
    """<cos version>@<commit> of the package this file is in."""
    found = dict(re.findall(r'^(__version__|__commit__) = "(.*)"$', (HERE.parent / "__init__.py").read_text(), re.M))
    return f"{found.get('__version__', '')}@{found.get('__commit__', '')}"


def run(name):
    """(record, its path) of a run at task name's HEAD."""
    f = task(name).get("fields") or {}
    check, wt = f.get("check") or "", f.get("worktree") or ""
    if not check:
        raise Refused(f"{name}: no check field, so nothing to verify: cos evidence stays its gate")
    if not wt:
        raise Refused(f"{name}: no worktree field")
    sha = clean(name, wt)
    root = records()
    root.mkdir(parents=True, exist_ok=True)
    path, log = root / f"{sha}.json", root / f"{sha}.log"
    held = claim(root / f"{sha}.running")
    if held is None:
        raise Refused(f"{name}: a run at {sha[:7]} is in progress")
    added, out, lists = [], root / f".{sha}.log.{os.getpid()}", None
    try:
        base = base_tip(wt)
        fork = git("-C", wt, "merge-base", base, sha)
        work = root / "work" / f"{sha[:7]}-{os.getpid()}"
        check_out(wt, work, sha, added)
        with tempfile.TemporaryDirectory(prefix="cos-verify-") as tmp:
            runner = Path(tmp) / "test.py"
            with runner.open("wb") as blob:
                subprocess.run([*GIT, "-C", wt, "cat-file", "blob", f"{base}:scripts/test.py"], stdout=blob,
                               stderr=subprocess.DEVNULL, env=ENV)
            # A runner whose text has no --list predates cos verify, and none at all lists nothing: the exit alone
            # judges. One that has it lists both trees before the check runs in one of them.
            if b"--list" in runner.read_bytes():
                fork_tree = work.with_name(work.name + "-base")
                check_out(wt, fork_tree, fork, added)
                lists = [listed(runner, fork_tree, "the merge-base's"), listed(runner, work, "the head's")]
        load = [os.getloadavg()[0]]
        start = time.monotonic()
        code = execute(check, work, out)
        wall = round(time.monotonic() - start)
        load.append(os.getloadavg()[0])
        text = out.read_text(errors="replace")
        units, audited = audit(wt, fork, sha, lists, text) if lists else (None, [])
        # The check ran sha only if it left the commit as it found it. A file it writes that git does not track (a
        # build, a cache) is its output, not the commit's: the units it had to run were listed before it ran.
        now = git("-C", work, "rev-parse", "HEAD")
        why = ([f"the check exited {code}"] if code else []) \
            + ([f"the check moved HEAD from {sha[:7]} to {now[:7]}"] if now != sha else []) \
            + (["the check changed tracked files"] if git("-C", work, "status", "--porcelain", "--untracked-files=no")
               else []) + audited
        record = {"sha": sha, "base": base, "merge_base": fork, "verifier": verifier(), "command": check, "exit": code,
                  "verdict": "fail" if why else "pass", "why": why, "units": units, "skipped": skipped(text),
                  "wall_s": wall,
                  "load": [round(x, 2) for x in load], "log": str(log),
                  "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        # The log, then its record: an interrupted run leaves an earlier record's log as it was.
        os.replace(out, log)
        tmp = path.with_name(f".{path.name}.{os.getpid()}")
        tmp.write_text(json.dumps(record, indent=1) + "\n")
        os.replace(tmp, path)
        return record, path
    finally:
        for tree in added:
            gone = subprocess.run([*GIT, "-C", wt, "worktree", "remove", "--force", str(tree)], capture_output=True,
                                  text=True, env=ENV)
            if gone.returncode:
                print(f"cos verify: could not remove {tree}: {gone.stderr.strip()}", file=sys.stderr)
        out.unlink(missing_ok=True)
        os.close(held)


def skipped(text):
    """The tests the run's scripts/test.py summaries count as skipped, summed over every runner the check ran, else
    None."""
    found = SKIPPED.findall(text)
    return sum(int(n) for n in found) if found else None


def main(argv):
    if argv[:1] == ["--judge"]:
        if len(argv) != 3:
            print("usage: verify.py --judge <sha> <command>", file=sys.stderr)
            return 2
        why = judge(argv[1], argv[2])
        print(why or "; ".join([str(records() / f"{argv[1]}.json"), *notes(argv[1])]))
        return 1 if why else 0
    name = argv[0] if argv else os.environ.get("LEDGER_AS") or ""
    if len(argv) > 1 or not name or name.startswith("-"):
        print(USAGE, file=sys.stderr)
        return 2
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    try:
        record, path = run(name)
    except Refused as e:
        print(f"cos verify: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print(f"cos verify: {name}: interrupted; no record written", file=sys.stderr)
        return 130
    print(f"verify: {record['verdict']} at {record['sha'][:7]} in {record['wall_s']}s: {path}")
    for line in record["why"] + notes(record["sha"]):
        print(line)
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
