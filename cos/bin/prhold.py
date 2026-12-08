#!/usr/bin/env python3
"""The gh shim's hold on a lead's gh pr create and gh pr ready (README's PR hold): python3 -I -S prhold.py <gh's
arguments>, run by the shim before gh, which it then refuses on exit HELD and runs on any other.

It exits HELD at a head that is not ready once the call is in a lead's own worktree (in_scope), after printing the
lines that refuse gh, each reason among them. Else it exits 0: with one line naming the cause when the check cannot
finish once the call is in scope, and with nothing printed out of scope or when it cannot tell. It prints on stdout,
which the shim points at gh's stderr, each line escaped to one printable line, and the check ends within BOUND_S
seconds. -I leaves its own directory off sys.path, so it puts it there for review_queue, which loads once the call is
in scope: up to then it needs only the standard library."""
import contextlib
import json
import os
import re
import signal
import subprocess
import sys

# A task's states before done and dropped; gh pr create's arguments that name a repo or head (-R/--repo, -H/--head,
# alone, after = or in a short cluster) or create nothing (--dry-run, help); what a lead runs for each gate readiness
# fails, by the start of its reason; a full object id; the exit that refuses gh; and the bound on the whole check.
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


def git_path(*args):
    """The one path git, run with args, prints: its bytes as the file system has them. Raises when git fails or
    prints no line."""
    done = subprocess.run(["git", *args], capture_output=True, stdin=subprocess.DEVNULL)
    if done.returncode or not done.stdout.endswith(b"\n"):
        raise OSError(f"git {' '.join(args)} gave no path")
    return done.stdout[:-1]


def in_scope(args, lead):
    """The fields of lead's task when gh, run with args (those after gh) by $LEDGER_AS lead in the cwd, is gh pr create
    (gh pr new) or a bare gh pr ready in that task's worktree as cos start made it, else None: ledger show --json
    names the task lead, led by lead, in an open state and not a request, and its worktree field is an absolute path
    naming, by os.path.samefile, the worktree root git finds in the cwd, where git finds the git directory it finds in
    that worktree, so the HEAD it reads is the worktree's. gh pr create that names a repo or head (ELSEWHERE, or
    GH_REPO set) or creates nothing is out of scope, and so is any gh run with GIT_DIR, GIT_WORK_TREE or GIT_COMMON_DIR
    set, even empty, which can point gh at another repository than the root git reports. Raises when it cannot
    tell."""
    create = args[:2] in (["pr", "create"], ["pr", "new"]) and not any(map(ELSEWHERE.match, args[2:]))
    if not (create or args == ["pr", "ready"]) or not lead or any(
            v in os.environ for v in ("GH_REPO", "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")):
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
    here = os.path.samefile(git_path("rev-parse", "--show-toplevel"), worktree) and os.path.samefile(
        git_path("rev-parse", "--absolute-git-dir"), git_path("-C", worktree, "rev-parse", "--absolute-git-dir"))
    return fields if here else None


def refusal(args, fields):
    """The lines that refuse gh, run with args at the HEAD git finds for gh, of a task with fields: [] when
    review_queue.readiness gives no reason against that head. Raises when git gives no full object id for HEAD,
    naming git's last line on stderr that is not blank, else saying git gave none."""
    done = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], capture_output=True, stdin=subprocess.DEVNULL)
    sha = done.stdout.decode(errors="replace").removesuffix("\n")
    if done.returncode or not OID.fullmatch(sha):
        said = [line for line in done.stderr.decode(errors="backslashreplace").split("\n") if line.strip()]
        raise RuntimeError(said[-1] if said else "git gave no HEAD")
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import review_queue
    why = review_queue.readiness(fields, sha)[0]
    if not why:
        return []
    command = f"gh {' '.join(args[:2])}"
    runs = " and ".join(r for gate, r in RUNS if any(w.startswith(gate) for w in why))
    return [f"{command}: HEAD {sha[:7]} is not ready, and cos holds a lead's PR until it is:",
            *(f"  {w}" for w in why), f"Run {runs} at HEAD, then {command} again."]


def check(args):
    """(the lines to print, whether they refuse gh) for gh run with args, within BOUND_S seconds: ([], False) out of
    scope, when it cannot tell, or at a ready head; (the refusal, True) at a head that is not ready; and ([the line
    naming the cause], False) when the check cannot finish once the call is in scope. An interrupt (SIGINT) raises
    again, after printing that line as interrupted once the call is in scope."""
    fields = None
    signal.alarm(BOUND_S)
    try:
        with contextlib.suppress(Exception):  # what it cannot place in scope is out of it
            fields = in_scope(args, os.environ.get("LEDGER_AS") or "")
        lines = refusal(args, fields) if fields is not None else []
        return lines, bool(lines)
    except Late:
        cause = f"gave no answer in {BOUND_S} s"
    except KeyboardInterrupt:  # said, then raised again, so an interrupt still stops a caller that waits on it
        if fields is not None:
            print(f"cos: gh pr {args[1]} not checked for readiness: interrupted", flush=True)
        raise
    except Exception as exc:
        cause = str(exc) or type(exc).__name__
    finally:
        signal.alarm(0)
    return ([f"cos: gh pr {args[1]} not checked for readiness: {cause}"] if fields is not None else []), False


def main(args):
    signal.signal(signal.SIGALRM, late)
    lines, held = check(args)
    for line in lines:
        print("".join(c if c.isprintable() else c.encode("unicode_escape").decode() for c in line))
    return HELD if held else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
