#!/usr/bin/env python3
"""The gh shim's hold on a lead's gh pr create and gh pr ready (README's PR hold): prhold.py <gh's arguments>.

It answers on stdout alone, so the shim can tell a refusal from a check that failed: `scope` once the call is in a
lead's own worktree (in_scope), then one verdict, `held` and the lines that refuse gh (exit HELD), `ok`, or
`error <cause>` when the readiness check cannot finish. Out of scope, or when it cannot tell, it prints nothing.
Each line is escaped to one printable line, and the whole check ends within BOUND_S seconds. Up to `scope` it needs
only the standard library: review_queue, which reads cos's settings as it loads, loads after it, so a fault there is
an `error` line."""
import json
import os
import re
import signal
import subprocess
import sys

# A task's states before done and dropped; gh pr create's arguments that name a repo or head (-R/--repo, -H/--head,
# alone, after = or in a short cluster) or create nothing (--dry-run, help); what a lead runs for each gate readiness
# fails, by the start of its reason; a full object id; the exit after `held`; and the bound on the whole check.
OPEN = ("todo", "active", "blocked", "review")
ELSEWHERE = re.compile(r"--(repo|head|dry-run|help)(=|$)|-[^-]*[RHh]")
RUNS = (("not verified", "cos verify"), ("rules not checked", "the brief check (step 3 of your terms)"))
OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
HELD = 3
BOUND_S = 30


class Late(BaseException):
    """BOUND_S seconds passed: no handler of Exception on the way takes it."""


def late(signum, frame):
    raise Late


def in_scope(args, lead):
    """The fields of lead's task when gh, run with args (those after gh) by $LEDGER_AS lead in the cwd, is gh pr create
    (gh pr new) or a bare gh pr ready in that task's worktree as cos start made it, else None: ledger show --json
    names the task lead, led by lead, in an open state and not a request, and its worktree field is an absolute path
    naming, by os.path.samefile, the worktree root git finds in the cwd. gh pr create that names a repo or head
    (ELSEWHERE, or GH_REPO set) or creates nothing is out of scope, and so is any gh run with GIT_DIR, GIT_WORK_TREE or
    GIT_COMMON_DIR set, which can point gh at another repository than the root git reports. Raises when it cannot
    tell."""
    create = args[:2] in (["pr", "create"], ["pr", "new"]) and not any(map(ELSEWHERE.match, args[2:]))
    if not (create or args == ["pr", "ready"]) or not lead or any(
            os.environ.get(v) for v in ("GH_REPO", "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
        return None
    shown = subprocess.run(["ledger", "show", "--json", lead], capture_output=True, stdin=subprocess.DEVNULL)
    t = json.loads(shown.stdout) if shown.returncode == 0 else None
    fields = t.get("fields") if isinstance(t, dict) else None
    if not (isinstance(fields, dict) and t.get("id") == lead and t.get("lead") == lead and t.get("state") in OPEN
            and fields.get("kind") != "request"):
        return None
    worktree = fields.get("worktree")
    if not isinstance(worktree, str) or not os.path.isabs(worktree):
        return None
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, stdin=subprocess.DEVNULL)
    # git prints the root, bytes as the file system has them, and a line end
    here = top.returncode == 0 and top.stdout.endswith(b"\n") and os.path.samefile(top.stdout[:-1], worktree)
    return fields if here else None


def refusal(args, fields):
    """The lines that refuse gh, run with args at the HEAD git finds for gh, of a task with fields: [] when
    review_queue.readiness gives no reason against that head. Raises, naming the cause, when git gives no full object
    id for HEAD."""
    done = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], capture_output=True, stdin=subprocess.DEVNULL)
    sha = done.stdout.decode(errors="replace").removesuffix("\n")
    if done.returncode or not OID.fullmatch(sha):
        raise RuntimeError("git gave no HEAD")
    import review_queue
    why = review_queue.readiness(fields, sha)[0]
    if not why:
        return []
    command = f"gh {' '.join(args[:2])}"
    runs = " and ".join(r for gate, r in RUNS if any(w.startswith(gate) for w in why))
    return [f"{command}: HEAD {sha[:7]} is not ready, and cos holds a lead's PR until it is:",
            *(f"  {w}" for w in why), f"Run {runs} at HEAD, then {command} again."]


def main(argv):
    signal.signal(signal.SIGALRM, late)
    signal.alarm(BOUND_S)
    try:
        fields = in_scope(argv, os.environ.get("LEDGER_AS") or "")
    except (Exception, Late):  # what it cannot place in scope is out of it
        fields = None
    if fields is None:
        return 0
    print("scope", flush=True)
    try:
        lines = refusal(argv, fields)
        signal.alarm(0)
        said = ["held", *lines] if lines else ["ok"]
    except Late:
        said = [f"error gave no answer in {BOUND_S} s"]
    except Exception as exc:
        signal.alarm(0)
        said = [f"error {str(exc) or type(exc).__name__}"]
    for line in said:
        print("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in line))
    return HELD if said[0] == "held" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
