#!/usr/bin/env python3
"""cos verify: run a task's check on its worktree's HEAD merged onto the default branch's tip, in a clean worktree of
cos's own, audit the units it ran by the default branch's test runner, and record the verdict at that HEAD: the record
cos evidence and cos queue read.

usage: cos verify [<task>]
       verify.py --judge <sha> <command>

The task, $LEDGER_AS by default, is read with ledger show --json: its check and worktree fields. It refuses a done or
dropped task, one with no check field (nothing to verify: cos evidence stays its gate), and a dirty worktree (commit
first; .cos/ is added to the repo's info/exclude, as cos check adds it). At the worktree's HEAD H, under
<state root>/verify/ (COS_STATE, else ${XDG_STATE_HOME:-~/.local/state}/cos), it:
  - holds an exclusive flock on H.running while it runs (the file stays after): a second run at H refuses once a
    second of tries fails (a judge's shared lock lasts one read), and a marker no live run locks, as a SIGKILLed run
    leaves it, is no run;
  - fetches origin's default branch (origin/HEAD, else main) into a ref of its own: its tip B is the base, and M,
    the merge-base of B and H, is where H forked from it;
  - makes C, the commit the check runs on, what landing H on B lands: H itself when H holds B or B holds H, else H
    merged into B, as GitHub merges a PR into its base: git merge-tree --write-tree B H, which reads B's
    .gitattributes, not the checkout's (GIT_ATTR_SOURCE), its tree committed by git commit-tree with B the first
    parent and H the second, a fixed author and committer (MERGER) dated a second after the newer parent's committer
    date, and no signature, so the same H and B make the same C. A merge that conflicts fails H with no check run
    (conflicts with <default>@<B sha7>: <paths>, a path's bytes that are not UTF-8 escaped; exit, merged and log
    null);
  - checks C out with git worktree add --detach under work/ (hooks and sparse checkout off) for the check, and, when B
    has a scripts/test.py, B, M and C again, one checkout per commit, for the listings, and removes each with git
    worktree remove --force when it ends, interrupted or not; no git command, nor ledger show, nor the check, sees
    the caller's repository-local git variables (git rev-parse --local-env-vars: GIT_DIR, GIT_INDEX_FILE,
    GIT_SHALLOW_FILE, ...) or GIT_NAMESPACE, and replace objects are off;
  - lists the units with B's own scripts/test.py, run from B's checkout beside the modules it imports, before the
    check runs: required, its list of M's tree, so a unit B gained after H forked is not required (it runs all the
    same once C holds it); listed, its list of C's own checkout, not the check's, so nothing discovery writes reaches
    the check; and its list of B's own checkout. A runner that predates --list (exit 2, its stderr's last line
    argparse's `<prog>: error: unrecognized arguments: --list ...`), or none at B, leaves units null, and the exit
    alone judges; one that cannot list a tree otherwise fails H, units null (the base's runner could not list the
    merge-base's|the head's|the base's units: <its stderr's last line>);
  - runs the check in its checkout as cos check does (bash -o pipefail -c, stdin /dev/null), in its own process
    group, its output to H.<attempt>.log (attempt: the UTC time and the pid), which only this run's record names: a
    run that publishes no record deletes it, so an interrupted run leaves an earlier record and its log as they were;
  - fails when the check exits non-zero, moves HEAD from C or changes tracked files, or leaves a checkout whose HEAD
    or status git cannot read or cannot start on (could not read the checkout after the check: <the error>); and,
    when units were listed, when no unit ran while M requires some, a listed unit has no `ok <secs>s <unit>` line (not
    run or failed: <unit>), or a required unit is not listed while the diff M..H (renames as a delete and an add)
    leaves its file alone, and either M..B does too or B lists it (dropped: <unit>; x.sh is tests/x.sh, test_m and
    test_m.Class are tests/test_m.py); a required unit whose file M..H changes or deletes is removed in diff, which
    passes, and one B does not list, whose file M..B alone changes or deletes, is B's to drop;
  - writes H.json through a temp file: sha (H), base (B), default_branch (its name), merge_base (M), merged (C),
    verifier (<cos version>@<commit>), command, exit, verdict (pass or fail), why (each failure), units ({required,
    listed, ok} counts and {not_run, dropped, removed} names, or null), skipped (the tests every runner summary in the
    log counts as skipped, else null), wall_s, load (the 1-minute load average before and after the check), log (its
    path) and at (UTC).
It prints `verify: pass|fail at <sha7> in <n>s: <record>`, then each why, the units removed in diff and the tests it
skipped, one a line, and exits 0 on a pass, 1 on a fail, 2 when it refuses or cannot run, 130 when interrupted (no
record, unless one was published right before the interrupt).

run_at runs cos land's check at the commit it lands (cos/bin/land.py): in a checkout of its own, in a session of its own
whose group it kills at a bound in minutes and once the check's leader exits, without the GitHub token or ssh agent
variables, the leader held on a pipe until its caller records it; it writes the record a run writes, at that commit,
in the store its caller names (cos land's own, which no PR gate reads), failing a check that moves HEAD from it, changes
tracked files or leaves a checkout git cannot read, as a run does. It removes the checkout once killed reads the group
gone, and leaves it, saying so, when the group outlives GONE_S seconds after its SIGKILL.

read is the one reader of a record file: judge, which cos evidence runs as --judge and review_queue.py imports,
cos/cli.py's doctor, which reads wall_s, and cos land, which reads its own store's. judge reads no record at a sha with no marker, which a run makes before it
writes one; else it reads the record once, holding a shared flock on the marker that no run can take
meanwhile, and hands back the record a pass read, from which its notes (the units removed in diff and the tests
skipped) and cos queue's verified_on (the base it was verified on) come.
--judge exits 0 printing the record's path and its notes when no run holds the marker's lock at sha and the record at
exactly sha is a pass of command throughout (verdict pass, exit 0, no why, and no unit not run or dropped), else 1
printing why: running (a run holds the lock, whatever the record says), no record, for another head, for another
command, the record's first why (failed when it is empty), failed, or not a consistent pass.

Runs under the system python3 (3.9); stdlib only.
"""
import fcntl
import functools
import json
import locale
import os
import re
import shutil
import signal
import subprocess
import sys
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
# argparse's refusal of --list itself, the last line of a runner that predates it (exit 2); an option that only begins
# with --list is another's.
REFUSES_LIST = re.compile(r"\S+: error: unrecognized arguments: --list(?: |$)")
PREDATES = "the base's runner predates --list"
# How long a check's group may take to go once SIGKILLed before run_at leaves its checkout in place.
GONE_S = 10
# shortcut: python3.13 is the interpreter cos's Makefile runs scripts/test.py with, and a module an older python cannot
# import lists as one unit, not its classes; read the base's own choice once another repo adopts the runner.
PYTHON = shutil.which("python3.13") or sys.executable
# No hook of the lead's repo runs in a checkout or fetch of cos verify's, and a checkout holds the whole commit,
# whatever sparse checkout the lead's repo sets: a unit outside its cone is required all the same.
GIT = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.sparseCheckout=false")
# The author and committer of cos verify's merge commit, dated by its parents: the same head and base make the same
# commit.
MERGER = {"GIT_AUTHOR_NAME": "cos verify", "GIT_AUTHOR_EMAIL": "cos-verify@localhost",
          "GIT_COMMITTER_NAME": "cos verify", "GIT_COMMITTER_EMAIL": "cos-verify@localhost"}


class Refused(Exception):
    """Why this run cannot verify (exit 2)."""


@functools.lru_cache(maxsize=None)
def env():
    """The environment of every git command, of ledger show and of the check: without the caller's repository-local
    git variables, git's own list of them, or GIT_NAMESPACE, which would aim them at the caller's repo, index or
    history (a hook's GIT_DIR or GIT_INDEX_FILE, a GIT_SHALLOW_FILE), and with replace objects off, which would check
    out other contents than the SHA recorded."""
    done = subprocess.run(["git", "rev-parse", "--local-env-vars"], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    if done.returncode:
        raise Refused("git rev-parse --local-env-vars failed")
    local = {*done.stdout.split(), "GIT_NAMESPACE"}
    return {**{k: v for k, v in os.environ.items() if k not in local}, "GIT_NO_REPLACE_OBJECTS": "1"}


def records():
    return profiles.state_root() / "verify"


def read(sha, root=None):
    """The record at sha in root, cos verify's store (records()) by default, else None."""
    try:
        r = json.loads(((root or records()) / f"{sha}.json").read_text()) if SHA.fullmatch(sha) else None
    except (OSError, ValueError):
        return None
    return r if isinstance(r, dict) else None


def judge(sha, command):
    """(why, record) of one read of the record at sha, under a shared lock on sha's marker that no run can take while
    it reads, and no record with no marker: why is None when no run holds the marker and the record at exactly sha is
    a pass of command throughout, and record is that pass, else why is one line and record None."""
    try:
        fd = os.open(records() / f"{sha}.running", os.O_RDONLY) if SHA.fullmatch(sha) else None
    except OSError:
        fd = None
    if fd is None:  # a run makes its marker before its record: read with none, a record could be a run's mid-way
        return NO_RECORD, None
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        r = read(sha)
    except BlockingIOError:
        return RUNNING, None
    finally:
        os.close(fd)
    if r is None:
        return NO_RECORD, None
    if r.get("sha") != sha:
        return "for another head", None
    if r.get("command") != command:
        return "for another command", None
    why, units = r.get("why"), r.get("units")
    if isinstance(why, list) and why:
        return str(why[0]) or "failed", None
    if r.get("verdict") == "pass" and r.get("exit") == 0 and why == [] and (
            units is None or isinstance(units, dict) and not units.get("not_run") and not units.get("dropped")):
        return None, r
    return ("failed" if r.get("verdict") == "fail" else "not a consistent pass"), None


def notes(r):
    """What record r passed with that weakens a test, for the human to see: the units removed in diff and the tests
    the run skipped."""
    units, skipped = r.get("units"), r.get("skipped")
    removed = [str(u) for u in units.get("removed") or []] if isinstance(units, dict) else []
    return ([f"removed in diff: {', '.join(removed)}"] if removed else []) + \
        ([f"{skipped} tests skipped"] if isinstance(skipped, int) and skipped > 0 else [])


def verified_on(r, wt):
    """`verified on <default>@<base sha7>` of record r, `, <n> behind` after it while origin's default branch, as
    worktree wt's clone last fetched it, is n > 0 commits past that base (omitted when git cannot answer); None for a
    record that names no default branch, one written before cos verify ran the merge onto the base."""
    base, branch = r.get("base"), r.get("default_branch")
    if not isinstance(base, str) or not SHA.fullmatch(base) or not isinstance(branch, str) or not branch:
        return None
    n = 0
    try:
        if wt:  # git -C "" would count in the caller's own directory
            # The range starts with the SHA, so no field of the record reads as an option.
            done = subprocess.run([*GIT, "-C", wt, "rev-list", "--count", f"{base}..refs/remotes/origin/{branch}"],
                                  capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env(), timeout=10)
            n = int(done.stdout) if done.returncode == 0 else 0
    except (OSError, ValueError, subprocess.TimeoutExpired, Refused):
        pass
    return f"verified on {branch}@{base[:7]}" + (f", {n} behind" if n > 0 else "")


def git(*args, extra=None, raw=False):
    """git's stdout, stripped, its environment env() and extra; its bytes unstripped when raw; Refused naming its
    stderr's last line when it fails."""
    done = subprocess.run([*GIT, *args], capture_output=True, text=not raw, stdin=subprocess.DEVNULL,
                          env={**env(), **(extra or {})})
    if done.returncode:
        err = done.stderr.decode(locale.getpreferredencoding(False), "replace") if raw else done.stderr
        raise Refused(f"git {' '.join(args[2:4])} failed: {(err.strip().splitlines() or ['no output'])[-1]}")
    return done.stdout if raw else done.stdout.strip()


def task(name):
    try:
        done = subprocess.run(["ledger", "show", "--json", name], capture_output=True, text=True, env=env())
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
    if git("-C", wt, "status", "--porcelain", "-z", "--untracked-files=all", raw=True):
        raise Refused(f"{name}: {wt} has uncommitted changes: commit first")
    return sha


def claim(marker):
    """marker's descriptor, holding its exclusive lock until it is closed or this process ends, else None while
    another run holds it. The file stays: unlinked, a run could lock its old inode while the next locks a new one.
    A judge's shared lock lasts one read, so a second of tries outlasts it."""
    fd = os.open(marker, os.O_RDWR | os.O_CREAT, 0o644)
    for _ in range(20):
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except BlockingIOError:
            time.sleep(0.05)
    os.close(fd)
    return None


def base_tip(wt):
    """(the tip of origin's default branch, fetched now into a ref of this run's own, which no other fetch moves, that
    branch's name)."""
    ref = subprocess.run([*GIT, "-C", wt, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
                         capture_output=True, text=True, env=env()).stdout.strip()
    default = ref[len("origin/"):] if ref.startswith("origin/") else "main"
    mine = f"refs/cos-verify/base-{os.getpid()}"
    try:
        # No FETCH_HEAD: the lead's own, of a fetch of its own, stays what it merges next.
        git("-C", wt, "fetch", "-q", "--no-write-fetch-head", "origin", f"+refs/heads/{default}:{mine}")
        return git("-C", wt, "rev-parse", "--verify", f"{mine}^{{commit}}"), default
    finally:
        subprocess.run([*GIT, "-C", wt, "update-ref", "-d", mine], capture_output=True, env=env())


def merge_tree(wt, base, sha):
    """(the tree of sha merged into base, []): git merge-tree --write-tree's tree of base, then sha, by base's own
    attributes (GIT_ATTR_SOURCE), not a checkout's, read in wt; (None, the paths the merge conflicts on, a byte that is
    not UTF-8 escaped) when it conflicts. Only objects are written; Refused when git fails."""
    done = subprocess.run([*GIT, "-C", wt, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", base,
                           sha], capture_output=True, stdin=subprocess.DEVNULL, env={**env(), "GIT_ATTR_SOURCE": base})
    # The tree, then, on a conflict (exit 1), each path it conflicts on once, each NUL-terminated, as git stores it.
    tree, *paths = [p.decode(errors="backslashreplace") for p in done.stdout.split(b"\0")[:-1]] or [""]
    if done.returncode not in (0, 1) or not SHA.fullmatch(tree):
        err = done.stderr.decode(errors="replace").strip().splitlines() or ["no output"]
        raise Refused(f"git merge-tree failed: {err[-1]}")
    return (None, paths) if done.returncode else (tree, [])


def merge(wt, sha, base, fork):
    """(the commit that landing sha on base lands, []): base when it holds sha already, sha when sha holds base (fork,
    their merge-base, is one of them), else sha merged into base, as GitHub merges a PR into its base: merge_tree's
    tree committed by git commit-tree with base the first parent, by MERGER, unsigned, dated a second after the newer
    parent's committer date; (None, the paths the merge conflicts on) when it conflicts. No worktree is touched: only
    objects are written."""
    if fork == sha:
        return base, []
    if fork == base:
        return sha, []
    tree, paths = merge_tree(wt, base, sha)
    if tree is None:
        return None, paths
    # A second after both parents, so a check that reads recent history (git log --since) finds the merge.
    when = max(map(int, git("-C", wt, "rev-list", "--no-walk", "--no-commit-header", "--format=%ct", sha,
                            base).split())) + 1
    return git("-C", wt, "commit-tree", "--no-gpg-sign", "-p", base, "-p", sha, "-m", "cos verify: the head merged",
               tree, extra=dict(MERGER, GIT_AUTHOR_DATE=f"@{when} +0000", GIT_COMMITTER_DATE=f"@{when} +0000")), []


def remove(wt, trees):
    """Remove each checkout of trees from wt's repo, git worktree remove --force, naming each it cannot."""
    for tree in trees:
        gone = subprocess.run([*GIT, "-C", wt, "worktree", "remove", "--force", str(tree)], capture_output=True,
                              text=True, env=env())
        if gone.returncode:
            print(f"cos verify: could not remove {tree}: {gone.stderr.strip()}", file=sys.stderr)


def check_out(wt, tree, commit, added):
    tree.parent.mkdir(parents=True, exist_ok=True)
    git("-C", wt, "worktree", "add", "-q", "--detach", str(tree), commit)
    added.append(tree)


def execute(check, tree, log):
    """The check's exit, run in tree in its own process group, its output to log; an interrupt ends the group."""
    with open(log, "wb") as out:
        proc = subprocess.Popen(["bash", "-o", "pipefail", "-c", check], cwd=tree, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, start_new_session=True, env=env())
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


def lstart(pid):
    """When process pid started, as ps -o lstart= prints it; "" when ps shows no such process."""
    done = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL)
    return done.stdout.strip() if done.returncode == 0 else ""


def killed(group, seconds):
    """Whether process group group is gone within seconds of a SIGKILL to it: os.killpg(group, 0) raises
    ProcessLookupError. A zombie in the group reads alive (macOS raises PermissionError while the group holds only
    zombies their new parent has not reaped yet), so a caller reaps its own child in the group first."""
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    end = time.monotonic() + seconds
    while True:
        try:
            os.killpg(group, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            pass
        if time.monotonic() >= end:
            return False
        time.sleep(0.1)


def bounded(check, tree, log, minutes, started):
    """(the exit of check run in tree, None when it runs past minutes; None once its group is gone, else the group,
    which outlived GONE_S seconds after its SIGKILL). Its leader, sh, waits on a pipe while
    started({pid, start, group}) records it (start: lstart), then execs bash -o pipefail -c check with stdin /dev/null,
    so a caller that dies first closes the pipe and nothing runs. Refused, the leader killed unreleased and nothing
    run, when lstart cannot read its start, which no recovery could then tell from another process's. It runs in a
    session of its own; however it ends, its leader is killed if it still runs and is reaped, then its group, the
    leader's pid, is SIGKILLed and waited for (killed), so no child it leaves outlives it unseen; its environment is
    env() without GH_TOKEN, GITHUB_TOKEN, SSH_AUTH_SOCK and GIT_ASKPASS; its output goes to log."""
    bare = {k: v for k, v in env().items() if k not in ("GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "GIT_ASKPASS")}
    with open(log, "wb") as out:
        proc = subprocess.Popen(["sh", "-c", 'read _ || exit 1; exec bash -o pipefail -c "$0" </dev/null', check],
                                cwd=tree, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True, env=bare)
        try:
            start = lstart(proc.pid)
            if not start:
                proc.stdin.close()
                raise Refused(f"ps cannot read when the check's leader {proc.pid} started")
            started({"pid": proc.pid, "start": start, "group": proc.pid})
            try:
                proc.stdin.write(b"\n")
                proc.stdin.close()
            except BrokenPipeError:
                pass
            try:
                code = proc.wait(minutes * 60)
            except subprocess.TimeoutExpired:
                code = None
        finally:
            proc.kill()
            proc.wait()
            gone = killed(proc.pid, GONE_S)
    return code, None if gone else proc.pid


def altered(tree, commit):
    """Why the check run in tree, a checkout of commit, did not leave commit as it found it: it moved HEAD from commit,
    changed tracked files, or left a checkout git cannot read or cannot start on; [] when it left it intact. A file it
    writes that git does not track (a build, a cache) is its output, not the commit's. A git that fails is a why, never
    raised: raising would leave an earlier record standing."""
    try:
        now = git("-C", tree, "rev-parse", "--verify", "HEAD")
        return ([f"the check moved HEAD from {commit[:7]} to {now[:7]}"] if now != commit else []) \
            + (["the check changed tracked files"]
               if git("-C", tree, "status", "--porcelain", "-z", "--untracked-files=no", raw=True) else [])
    except (Refused, OSError) as e:
        return [f"could not read the checkout after the check: {e}"]


def run_at(repo, sha, base, default, check, work, minutes, started, root):
    """(record, its path) of check run at commit sha of git repo repo, as bounded runs it, by minutes and started, in
    a checkout of sha at work, git worktree add --detach, removed once the check's group is gone, and left, said on
    stderr, when bounded names the group that outlived its SIGKILL. In root, a directory of records as records() is
    cos verify's, it holds sha's marker as run does and publishes the record run writes, with base (also the
    merge-base: sha's first parent) and default, the branch sha lands on, units, skipped and load empty: exit null
    and why `the check ran past <minutes> min` at the bound, then altered's whys, as run's, with exit the check's own.
    Refused, with no record, while another run holds sha and when bounded refuses.
    shortcut: a raise out of bounded (an interrupt while the check runs) removes the checkout even when the group
    outlived its SIGKILL; carry the group out with the raise once such a group is seen."""
    root.mkdir(parents=True, exist_ok=True)
    held = claim(root / f"{sha}.running")
    if held is None:
        raise Refused(f"a run at {sha[:7]} is in progress")
    log = root / f"{sha}.{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{os.getpid()}.log"
    added = []
    try:
        check_out(repo, work, sha, added)
        start = time.monotonic()
        code, lingering = bounded(check, work, log, minutes, started)
        if lingering:
            added.remove(work)
            print(f"cos verify: the check's group {lingering} outlived SIGKILL; {work} is left", file=sys.stderr)
        why = ([] if code == 0 else [f"the check ran past {minutes:g} min" if code is None else
                                     f"the check exited {code}"]) + altered(work, sha)
        return publish(root / f"{sha}.json", {
            "sha": sha, "base": base, "default_branch": default, "merge_base": base, "merged": sha,
            "verifier": verifier(), "command": check, "exit": code, "verdict": "fail" if why else "pass", "why": why,
            "units": None, "skipped": skipped(log.read_text(errors="replace")),
            "wall_s": round(time.monotonic() - start), "load": [], "log": str(log)})
    except BaseException:
        if (read(sha, root) or {}).get("log") != str(log):
            log.unlink(missing_ok=True)
        raise
    finally:
        remove(repo, added)
        os.close(held)


def listed(runner, tree, whose):
    """(the unit names runner, B's checkout, lists in tree, None), else (None, why it cannot, naming whose units they
    are): PREDATES when its scripts/test.py refuses --list as argparse does."""
    done = subprocess.run([PYTHON, str(runner / "scripts/test.py"), "--list", "--root", str(tree)], cwd=runner,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env())
    last = (done.stderr.strip().splitlines() or ["no output"])[-1]
    if done.returncode == 2 and REFUSES_LIST.match(last):
        return None, PREDATES
    if done.returncode:
        return None, f"the base's runner could not list {whose} units: {last}"
    return done.stdout.split(), None


def unit_file(unit):
    return f"tests/{unit}" if unit.endswith(".sh") else f"tests/{unit.split('.')[0]}.py"


def audit(lists, changed, theirs, output):
    """(units, why): the run's units judged by lists, listed's of the merge-base's tree (required), of the tree the
    check ran and of the base's, changed and theirs, the files the diffs from the merge-base to the head and to the base
    change or delete; (None, each why) when a tree could not be listed."""
    (required, _), (heads, _), (bases, _) = lists
    unread = [w for _, w in lists if w]
    if unread:
        return None, unread
    ok = set(OK.findall(output))
    gone = [u for u in required if u not in heads]
    units = {"required": len(required), "listed": len(heads), "ok": len(ok),
             "not_run": [u for u in heads if u not in ok],
             # One whose file the base's diff alone touches is the base's to drop only while the base lacks it too.
             "dropped": [u for u in gone if unit_file(u) not in changed and (unit_file(u) not in theirs or u in bases)],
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
    path = root / f"{sha}.json"
    held = claim(root / f"{sha}.running")
    if held is None:
        raise Refused(f"{name}: a run at {sha[:7]} is in progress")
    # This attempt's own log, which only its record names: no rerun at sha writes over the log of a record standing.
    log = root / f"{sha}.{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{os.getpid()}.log"
    added, lists, changed, theirs = [], None, set(), set()
    try:
        base, default = base_tip(wt)
        fork = git("-C", wt, "merge-base", base, sha)
        merged, conflicts = merge(wt, sha, base, fork)
        record = {"sha": sha, "base": base, "default_branch": default, "merge_base": fork, "merged": merged,
                  "verifier": verifier(), "command": check}
        if merged is None:  # nothing lands to run the check on
            return publish(path, dict(record, exit=None, verdict="fail",
                                      why=[f"conflicts with {default}@{base[:7]}: {', '.join(conflicts)}"],
                                      units=None, skipped=None, wall_s=0, load=[], log=None))
        work = root / "work" / f"{sha[:7]}-{os.getpid()}"
        check_out(wt, work, merged, added)
        # B's own runner judges the units: the default branch's tip is never a commit of the lead's and holds the newest
        # policy, so a head forked before the runner took --list is audited all the same. Run from B's checkout, beside
        # the modules it imports, it lists the merge-base's tree, the merged one and its own, each a checkout of its
        # own, so nothing discovery writes reaches the check's. One that predates --list, or none, lists nothing, and
        # the exit alone judges.
        if git("-C", wt, "ls-tree", "--name-only", base, "--", "scripts/test.py"):
            trees = {c: work.with_name(f"{work.name}-{i}") for i, c in enumerate(dict.fromkeys((base, fork, merged)))}
            for commit, tree in trees.items():
                check_out(wt, tree, commit, added)
            runner = trees[base]
            required = listed(runner, trees[fork], "the merge-base's")
            if required[1] != PREDATES:
                lists = [required, listed(runner, trees[merged], "the head's"), listed(runner, runner, "the base's")]
                changed, theirs = ({os.fsdecode(p) for p in git("-C", wt, "diff", "--name-only", "-z", "--no-renames",
                                                                 fork, c, raw=True).split(b"\0")[:-1]}
                                   for c in (sha, base))
        load = [os.getloadavg()[0]]
        start = time.monotonic()
        code = execute(check, work, log)
        wall = round(time.monotonic() - start)
        load.append(os.getloadavg()[0])
        text = log.read_text(errors="replace")
        units, audited = audit(lists, changed, theirs, text) if lists else (None, [])
        # The units were listed before the check ran, so a file it writes that git does not track adds none.
        why = ([f"the check exited {code}"] if code else []) + altered(work, merged) + audited
        return publish(path, dict(record, exit=code, verdict="fail" if why else "pass", why=why, units=units,
                                  skipped=skipped(text), wall_s=wall, load=[round(x, 2) for x in load], log=str(log)))
    except BaseException:
        # The log goes unless the record names it: an interrupt can land right after this run published it.
        if (read(sha) or {}).get("log") != str(log):
            log.unlink(missing_ok=True)
        raise
    finally:
        remove(wt, added)
        os.close(held)


def publish(path, record):
    """(record, stamped with the UTC time, path) once it is written to path through a temp file."""
    record = dict(record, at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    tmp.write_text(json.dumps(record, indent=1) + "\n")
    os.replace(tmp, path)
    return record, path


def skipped(text):
    """The tests the run's scripts/test.py summaries count as skipped, summed over every runner the check ran, else
    None."""
    found = SKIPPED.findall(text)
    return sum(int(n) for n in found) if found else None


def main(argv):
    # A path this locale cannot encode prints escaped, not as a traceback after the record is published.
    sys.stdout.reconfigure(errors="backslashreplace")
    if argv[:1] == ["--judge"]:
        if len(argv) != 3:
            print("usage: verify.py --judge <sha> <command>", file=sys.stderr)
            return 2
        why, r = judge(argv[1], argv[2])
        print("; ".join([str(records() / f"{argv[1]}.json"), *notes(r)]) if why is None else why)
        return 0 if why is None else 1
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
    for line in record["why"] + notes(record):
        print(line)
    return 0 if record["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
