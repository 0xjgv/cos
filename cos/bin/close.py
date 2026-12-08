#!/usr/bin/env python3
"""cos close <task>: close what is left of a task whose PR merged or closed, and set its state to done or dropped.

Runs under the system python3 (3.9); stdlib only."""
import contextlib
import functools
import io
import json
import os
import subprocess
import sys
import traceback

import change
import identities
import restart


# Commands start as the shell started them: with the fds it was given and the signals it was told to ignore.
run = functools.partial(subprocess.run, close_fds=False, restore_signals=False)


def die(text):
    print(f"cos-close: {text}", file=sys.stderr)
    sys.exit(1)


def raw(value):
    """value as text: null as "null", a string as is, else its JSON."""
    return "null" if value is None else value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)


def text(value, default=""):
    """value as text (raw), default in its place when it is null or false; its last newlines cut, as the shell cut
    them."""
    return (raw(default) if value is None or value is False else raw(value)).rstrip("\n")


def worker_owners(lead):
    """The owner of each live rex-agents worker named lead, as lines, or None when the status cannot be read."""
    try:
        done = run(["rex-agents", "status", "--all"], stdin=subprocess.DEVNULL, capture_output=True)
        if done.returncode == 0 and not done.stdout.strip(b" \t\r\n"):  # JSON's whitespace
            return []  # no status to read: no worker
        workers = json.loads(done.stdout)["workers"] if done.returncode == 0 else None
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not isinstance(workers, list) or not all(w is None or isinstance(w, dict) for w in workers):
        return None
    owners = "\n".join(raw(w.get("owner")) for w in workers if w and w.get("name") == lead).rstrip("\n")
    return owners.split("\n") if owners else []


def git(wt, *args):
    """(ok, stdout) of git in wt, its bytes as a path's (os.fsdecode), its last newlines cut."""
    try:
        done = run(["git", "-C", wt, *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except OSError:
        return False, ""
    return done.returncode == 0, os.fsdecode(done.stdout).rstrip("\n")


def quiet(argv, **kw):
    """Whether argv ran and exited 0, its output discarded."""
    try:
        return run(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw).returncode == 0
    except OSError:
        return False


def main(argv):
    if len(argv) != 1:
        die("usage: cos close <task>")
    tid = argv[0]
    try:
        done = run(["ledger", "show", "--json", tid], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        t = json.loads(done.stdout) if done.returncode == 0 else None
    except (OSError, ValueError):
        t = None
    if not isinstance(t, dict) or t.get("id") != tid:
        die(f"{tid}: no such task")
    fields = t.get("fields") if isinstance(t.get("fields"), dict) else {}
    lead, state = text(t.get("lead"), t.get("id")), text(t.get("state"))
    conv, pr, branch = text(fields.get("lead_conversation")), text(fields.get("pr")), text(fields.get("branch"))
    wt, owner = text(fields.get("worktree")), text(fields.get("owner"))
    # rex-agents closes only the panes of the conversation that launched them.
    # shortcut: acts as that conversation through its id variable; switch to
    # `rex-agents cleanup --owner` once rex-agents has it.
    as_owner = identities.as_conversation(owner) if identities.conversation(owner) else None
    rex_owner = identities.owner_hash(owner)
    # What is left of the lead, by restart.close: `leftovers` gives kept, {pid: start}, read while its pane is open,
    # since closing the pane leaves the lead's children to PID 1, where only kept finds them; `stop` stops it with kept
    # and gives how many it stopped. refusal ends the refusal.
    kept, stopped = "{}", ""

    def processes(verb, refusal):
        nonlocal kept, stopped
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                status = restart.close(verb, conv, wt, kept)
        except Exception:
            traceback.print_exc()
            status = 1
        out = out.getvalue().rstrip("\n")
        if status == 2:
            die(f"{tid}: ps or lsof could not list processes{refusal}")
        if status == 3:
            die(f"{tid}: processes {out} still run after a KILL{refusal}")
        if status != 0:
            die(f"{tid}: restart.close {verb} failed (exit {status}){refusal}")
        if verb == "leftovers":
            kept = out
        elif out != "0":
            stopped = out

    if state in ("done", "dropped"):
        # Its worktree once removed holds only what its lead left; one still there can be a later task's, or a human's.
        if os.path.isdir(wt):
            wt = ""
        processes("stop", "")
        print(f"{tid} is already {state}; " + (f"stopped processes: {stopped}" if stopped else
                                               "no process of its lead runs"))
        return 0
    if not (pr and branch and wt):
        die(f"{tid}: needs fields pr, branch and worktree")
    if as_owner is None:
        die(f"{tid}: no owner field; record the conversation that launched {lead}: "
            f"ledger set {tid} owner=claude-code:<id>")
    found = worker_owners(lead)
    if found is None:
        die(f"{tid}: rex-agents status --all failed")
    others = "\n".join(o for o in found if o != rex_owner).rstrip("\n")
    if others:
        die(f"{tid}: a live worker {lead} belongs to another conversation ({others}), not {owner}")
    if found.count(rex_owner) > 1:
        die(f"{tid}: {owner} has more than one live worker named {lead}")

    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = change.main(["read", pr])
        except SystemExit as exc:  # argparse's usage or help
            status = exc.code or 0
        except Exception:
            traceback.print_exc()
            status = 1
    if status != 0:
        why = err.getvalue().rstrip("\n").split("\n")[-1]
        die(f"{tid}: {why}")
    try:
        read = json.loads(out.getvalue())
    except ValueError:
        read = None
    pr_state = raw(read.get("state")) if isinstance(read, dict) else ""
    to = {"MERGED": "done", "CLOSED": "dropped"}.get(pr_state) or die(f"{tid}: PR {pr} is {pr_state}")
    repo = None
    if os.path.isdir(wt):
        ok, dirty = git(wt, "status", "--porcelain")
        if not ok:
            die(f"{tid}: git status failed in {wt}")
        if dirty:
            die(f"{tid}: worktree {wt} has uncommitted changes")
        ok, repo = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if not ok:
            die(f"{tid}: no repo for {wt}")

    if found:
        try:
            kept_identity = identities.remember(t, owner)
        except Exception:
            traceback.print_exc()
            kept_identity = False
        if not kept_identity:
            die(f"{tid}: could not preserve the lead identity before cleanup")
    processes("leftovers", "; its worktree stays")
    if not quiet(["rex-agents", "cleanup", "--name", lead], env=as_owner):
        die(f"{tid}: rex-agents cleanup --name {lead} failed")
    left = worker_owners(lead)
    if left is None:
        die(f"{tid}: rex-agents status --all failed after cleanup")
    if left:
        die(f"{tid}: worker {lead} is still open after cleanup; its worktree stays")
    processes("stop", "; its worktree stays")
    if os.path.isdir(wt) and repo:  # a worktree that appeared since its checks names no checked repo: left alone
        top = os.path.dirname(repo)
        if not quiet(["wt-impl", "rm", branch], cwd=top, env=dict(os.environ, PWD=top)):
            die(f"{tid}: wt-impl rm {branch} failed")
    if not quiet(["ledger", "set", tid, f"state={to}"]):
        die(f"{tid}: ledger set state={to} failed")
    print(f"closed {tid}: {pr} {pr_state}, state={to}" + (f", stopped processes: {stopped}" if stopped else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
