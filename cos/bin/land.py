#!/usr/bin/env python3
"""cos land: land a change the human approved on the default branch of the one repo machine.json's land_repos
enrolls (0xjgv/cos), with no PR. Approved is the human's decision in the land ledger; landed is the approved head being
an ancestor of the remote's default branch. The ledger holds what git cannot say, one field per decision q:
land_<q>, its outcome, and told_<q>, the outcome the human was told.

usage: cos land [--pass | --retry <task>]

  cos land                 touch <state root>/land/wake, which has cos serve run a pass within seconds, then print
                           each candidate's state, one line each, from one git ls-remote and this machine's clone;
                           it builds, checks, pushes and writes nothing
  cos land --pass          one pass, as cos serve runs it on the orchestrator each minute and on a wake; it refuses
                           on another machine and with no valid land_repos entry
  cos land --retry <task>  the human's alone: release the task's newest failed landing (failed:check or
                           failed:conflict) as `retry <n> <head>`, n one past the #<n> that failure ends in, written
                           only while land_<q> still holds that failure, and clear told_<q>, so its next outcome pops
                           up

A candidate is a decision q in the entry's ledger (LEDGER_DIR set to it for the ledger CLI, which it reads with ledger
board --all --json and ledger show --json): by the human, not standing, on a ready item, approve, at a full head H,
its own pr a canonical compare key that names the entry's repo, the entry's default branch as its base, the ledger's
directory and the decision's task, whatever that task's pr is now; it is live while the task is open and its pr is
that key. Candidates go in q's order. A pass, under an exclusive flock on
<state root>/land/0xjgv-cos/land.lock (a second pass leaves at once), in its own bare clone there (repo.git):
  1. stops, touching nothing, unless machine.json, read again under the lock, still names this machine the
     orchestrator and holds the entry main() read, and when COS_LAND_CHECK_MIN is set to no positive number whose
     seconds are finite;
  2. kills a check a killed pass left running when attempt.json's leader is alive with its recorded start time and
     its recorded group is the leader's pid, by its group (verify.killed), then removes its checkout; any other leader
     is left alone with its checkout and named; a checkout goes only while it is a worktree of the clone directly in
     work/, by git worktree remove alone, and any other is left and named;
  3. pops up each outcome whose told_<q> differs, closed tasks included, while q is an approval of that task's change
     at the head the outcome names, then reads the candidates, so the ledger is read before the remote;
  4. stops when a url.*.insteadOf or url.*.pushInsteadOf value prefixes the remote, or git's config defines a remote
     named by it, when one git ls-remote --symref of HEAD and every branch fails or names another HEAD branch, or
     when its default branch cannot be fetched;
  5. for each candidate whose land_<q> is unset or `retry <n> <H>`:
     - H in the default branch is `landed <H>`, a candidate that is not live too; nothing else is ever done for one
       that is not live;
     - no branch waits; a tip not H is `superseded <H>`;
     - held at H, an after= task not done, dropped or landed, or a task not in review waits;
     - a row of gh pr list --head <branch> --limit PR_LIMIT (through cos-gh) that shows a PR of the repo itself is
       `refused:pr <H>`, whatever the other rows hold; else a failed read, or one that cannot say (a row with no
       boolean isCrossRepository, PR_LIMIT rows), waits; a failed fetch of H waits;
     - each of those three outcomes is written only through the guard, which reads again one advertisement of the
       remote, then the task's board row, machine.json and the url rewrites: a default branch moved from B, a changed
       entry or orchestrator, a rewrite or another remote HEAD stops the pass, and a row changed since the pass read
       it writes nothing; the next pass decides either;
     - L is commit-tree -p B -p H of merge-tree B H, the task's title as of q (its id once a set emptied it) and
       trailers, by `cos land` dated at q, its first parent checked to be B; a conflict merge-tree names its
       paths for is `failed:conflict:<paths> <H> <B>`, one it names no path for (exit 1 with a tree: a directory
       rename split) `failed:conflict:git:<its first CONFLICT message, quoted> <H> <B>`, a head with no history in
       common with B (merge-base exits 1) `failed:conflict:git:<git's error, quoted> <H> <B>`, and any other
       merge-tree failure (a B git cannot read, a full disk) stops the pass;
     - the check, the entry's, runs in verify.run_at in a checkout under work/, bounded by COS_LAND_CHECK_MIN minutes,
       attempt.json recording its leader, its record kept in checks/<n>/<L>.json, n the retry land_<q> answers
       (attempt), never in cos verify's store, so no PR gate reads it; a record of the entry's check there already is
       taken whatever its verdict, so a failure whose outcome a ledger write lost is written by the next pass with no
       rerun, and only a --retry runs a fresh check; a fail is `failed:check:<exit-N|timeout|altered> <H> <B> <L>`
       (altered: it exited 0 but left L's checkout at another HEAD or with a tracked file changed, verify.altered); a
       check that cannot start (another run at L, a leader whose start ps cannot read, never released) waits;
     - the final gate reads GitHub's PRs of the branch again, then goes through the guard: what the guard stops
       stops the pass, a changed row or a missing branch waits, and only then is a moved tip superseded and a PR
       refuses;
     - then git push --no-follow-tags --force-with-lease=refs/heads/<default>:<B> <remote> <L>:refs/heads/<default>,
       a compare-and-swap of the branch from B to L, is `landed <H> <B> <L>`, and B is L for the next candidate; a
       refused push ends the pass.
Each outcome is written with ledger set land_<q>=<outcome> and an --if on each field of the task's row as the pass read
it (row(): its pr and land_<q>, and while the candidate is live its state, held and after), so a field changed since
writes nothing and the next pass decides, before its pop-up (deliver.popup), then told_<q>=<outcome>; every outcome ends
in #<n>, the retry it answers (#0 before any), so a --retry, bound to the failure it read, never releases a later one.
Every git call takes full OIDs and verify.env(), every remote call a bound.

It prints each outcome, each wait and each reason a pass stops, any text from outside on one line, quoted and escaped
when it holds a character not printable. It exits 0; 1 when a pass stops, a read fails or a retry finds no failed
landing; 2 for bad usage, a pass off the orchestrator or with no entry, and a retry from an agent.

facts is the source of a compare key's facts, which prstate.states hands it, as github_facts is a PR's. Runs under the
system python3 (3.9); stdlib only."""
import fcntl
import json
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
from calendar import timegm
from pathlib import Path
from urllib.parse import quote, unquote

import deliver
import effects
import human
import keys
import machine
import prstate
import review_queue
import verify

HERE = Path(__file__).resolve().parent
USAGE = "usage: cos land [--pass | --retry <task>]"
# Twice make test's wall time on the orchestrator (345 s on 2026-12-08), rounded up.
CHECK_MIN = 12
REMOTE_S, GH_S, LEDGER_S = 300, 30, 60
# gh pr list pages up to its --limit: a reply this long may not hold every PR of the branch.
PR_LIMIT = 1000
OUTCOMES = ("landed", "superseded", "refused:pr", "failed:conflict", "failed:check")
FAILED = ("failed:conflict", "failed:check")
FIELD = re.compile(r"land_([0-9]+)")
RETRY = re.compile(r"retry ([0-9]+) [0-9a-f]+")
TRIED = re.compile(r".* #([0-9]+)")
FULL = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# The author and committer of every L, dated at its decision: the same decision on the same base makes the same L.
LANDER = {"GIT_AUTHOR_NAME": "cos land", "GIT_AUTHOR_EMAIL": "cos-land@localhost",
          "GIT_COMMITTER_NAME": "cos land", "GIT_COMMITTER_EMAIL": "cos-land@localhost"}


class Stop(Exception):
    """Why this pass ends: a remote it must not or cannot use, a read that failed."""


def kill_at(point):
    """End this process by SIGKILL at point when COS_LAND_KILL_AT names it, as only the tests set it."""
    if os.environ.get("COS_LAND_KILL_AT") == point:
        os.kill(os.getpid(), signal.SIGKILL)


def minutes():
    """COS_LAND_CHECK_MIN, the check's bound in minutes, CHECK_MIN while it is unset or empty; Stop when it is no
    positive number whose seconds are finite."""
    raw = os.environ.get("COS_LAND_CHECK_MIN") or ""
    try:
        bound = float(raw) if raw else CHECK_MIN
    except ValueError:
        bound = math.nan
    if not math.isfinite(bound * 60) or bound <= 0:
        raise Stop(f"COS_LAND_CHECK_MIN is {shown(raw)}, not a positive number of minutes whose seconds are finite")
    return bound


def entry():
    """machine.json's land_repos entry for machine.LAND_KEY while it is valid, else None."""
    return ((machine.read() or {}).get("land_repos") or {}).get(machine.LAND_KEY)


def still(e, when):
    """Stop, naming when, unless machine.json still names this machine the orchestrator and holds e as its entry."""
    m = machine.read() or {}
    if not machine.orchestrating(m):
        raise Stop(f"machine.json no longer names this machine the orchestrator {when}")
    if (m.get("land_repos") or {}).get(machine.LAND_KEY) != e:
        raise Stop(f"land_repos changed {when}")


def clone_of(home):
    return home / "repo.git"


def git(clone, *args, timeout=None, extra=None, data=None):
    """git's CompletedProcess, its output bytes, run in the bare clone with verify.env() and extra; a git that
    cannot start or runs past timeout comes back as exit -1 with the cause as its stderr."""
    try:
        return subprocess.run([*verify.GIT, "-C", str(clone), *args], capture_output=True, timeout=timeout,
                              input=data, stdin=None if data is not None else subprocess.DEVNULL,
                              env={**verify.env(), **(extra or {})})
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(args, -1, b"", str(exc).encode())


def shown(text):
    """text on one line: quoted and escaped when it holds a character not printable."""
    return text if text.isprintable() else json.dumps(text)


def why(done):
    return shown((done.stderr.decode(errors="backslashreplace").strip().splitlines() or
                  [f"exit {done.returncode}"])[-1])


def ensure_clone(home):
    clone = clone_of(home)
    if not (clone / "HEAD").exists():
        clone.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(["git", "init", "-q", "--bare", str(clone)], capture_output=True, env=verify.env())
        if done.returncode:
            raise Stop(f"git init {clone} failed: {why(done)}")
    return clone


def pinned(clone, e):
    """Stop when the config git reads in clone, any scope, would fetch from or push to another repo than the one e's
    remote names: a url.*.insteadOf or url.*.pushInsteadOf value prefixes it, or a remote's whole name is it, whose url
    or pushurl git would use in its place."""
    done = git(clone, "config", "-z", "--get-regexp", r"^(url\..*\.(insteadof|pushinsteadof)|remote\..*)$")
    if done.returncode not in (0, 1):
        raise Stop(f"git config cannot list url rewrites: {why(done)}")
    found = [item.decode(errors="surrogateescape").partition("\n") for item in done.stdout.split(b"\0") if item]
    named = [key for key, _, _ in found if key.startswith("remote.") and key[7:].rpartition(".")[0] == e["remote"]]
    if named:
        raise Stop(f"git config defines a remote named {e['remote']!r}: {named[0]}")
    stopped = [v for key, _, v in found if key.startswith("url.") and e["remote"].startswith(v)]
    if stopped:
        raise Stop(f"git rewrites the remote by url.*.insteadOf or pushInsteadOf {stopped[0]!r}")


def remote(clone, e, timeout=REMOTE_S):
    """{branch: tip} of e's remote from one git ls-remote (advertised), once pinned() takes the remote and its HEAD
    names e's default branch; Stop else, before any caller acts on or shows a tip."""
    pinned(clone, e)
    head, tips = advertised(clone, e, timeout)
    if head != f"refs/heads/{e['default']}":
        raise Stop(f"the remote's HEAD is {head}, not refs/heads/{e['default']}")
    return tips


def advertised(clone, e, timeout=REMOTE_S):
    """(the ref the remote's HEAD names, {branch: tip}) from one git ls-remote --symref of HEAD and every branch, in
    timeout seconds; Stop naming git's error when it fails."""
    done = git(clone, "ls-remote", "--symref", e["remote"], "HEAD", "refs/heads/*", timeout=timeout,
               extra={"GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise Stop(f"the remote cannot be read: {why(done)}")
    head, tips = None, {}
    for line in done.stdout.split(b"\n"):
        if line.startswith(b"ref: ") and line.endswith(b"\tHEAD"):
            head = line[5:-5].decode(errors="surrogateescape")
        oid, _, ref = line.partition(b"\t")
        if ref.startswith(b"refs/heads/"):
            tips[ref[len(b"refs/heads/"):].decode(errors="surrogateescape")] = oid.decode()
    return head, tips


def has(clone, oid):
    """Whether clone holds commit oid; Stop when git cannot say."""
    done = git(clone, "cat-file", "--batch-check=%(objecttype)", data=f"{oid}\n".encode())
    if done.returncode:
        raise Stop(f"git cannot read {clone}: {why(done)}")
    return done.stdout == b"commit\n"


def fetch(clone, e, oid, ref, timeout=REMOTE_S):
    """Whether oid of the remote is in clone, fetched into ref in timeout seconds; why it is not."""
    if has(clone, oid):
        done = git(clone, "update-ref", ref, oid)
    else:
        done = git(clone, "fetch", "-q", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules",
                   e["remote"], f"+{oid}:{ref}", timeout=timeout, extra={"GIT_TERMINAL_PROMPT": "0"})
    return done.returncode == 0, None if done.returncode == 0 else why(done)


def in_main(clone, head, main):
    """Whether commit head is in main, both by full OID, main a commit clone holds; Stop when git cannot say."""
    if not has(clone, head):
        return False  # the clone holds all of main, so a head it lacks is no part of it
    done = git(clone, "merge-base", "--is-ancestor", head, main)
    if done.returncode not in (0, 1):
        raise Stop(f"git cannot say whether {head[:7]} is in {main[:7]}: {why(done)}")
    return done.returncode == 0


def ledger(e, *args, actor="cos"):
    """(ok, ledger's --json output parsed, its error) of ledger run on e's ledger as actor."""
    env = {k: v for k, v in os.environ.items() if k != "LEDGER_AS"}
    env["LEDGER_DIR"] = e["ledger"]
    ok, out, err = effects.run("ledger", *args, "--as", actor, "--json", env=env, timeout=LEDGER_S)
    try:
        return ok, json.loads(out) if ok else None, shown(err.strip())
    except ValueError:
        return False, None, f"ledger {args[0]} printed no JSON"


def board(e):
    ok, data, err = ledger(e, "board", "--all")
    if not ok or not isinstance(data, dict) or not isinstance(data.get("tasks"), list):
        raise Stop(f"ledger board cannot be read: {err}")
    return data


def show(e, task):
    """The task with its history, else None (its error printed)."""
    ok, data, err = ledger(e, "show", task)
    if not ok or not isinstance(data, dict) or data.get("id") != task:
        print(f"cos land: {task}: ledger show failed: {err}", file=sys.stderr)
        return None
    return data


def keyed(e, t):
    """(t's pr as its canonical compare key, the branch) while that key is a change of e's repo onto e's default
    branch, filed in e's ledger for t itself; else None."""
    pr = (t.get("fields") or {}).get("pr")
    ref = keys.change_ref(pr)
    if not ref or ref[0] != "compare":
        return None
    owner, repo, base, branch, led, task = ref[1]
    if f"{owner}/{repo}" != machine.LAND_KEY or base != e["default"] or led != Path(e["ledger"]).name \
            or task != t.get("id"):
        return None
    return keys.change_key(pr), branch


def title_at(history, q):
    """The task's title as of event q, "" while it has none: a set that empties it clears it, as the ledger folds it."""
    title = ""
    for ev in history:
        if ev.get("seq", 0) > q:
            break
        if ev.get("kind") == "new":
            title = ev.get("title") or ""
        elif ev.get("kind") == "set" and "title" in (ev.get("fields") or {}):
            title = ev["fields"]["title"] or ""
    return title


def approvals(e, t):
    """{q: {task, q, head, key, branch, at, title}} of each decision q in task t's history (ledger show's) that
    approves a change of t's as the ledger recorded it: by the human, not standing, on a ready item, approve, at a full
    head, its own pr a compare key keyed() takes for t, whatever t's pr is now."""
    return {ev["seq"]: {"task": t["id"], "q": ev["seq"], "head": ev["sha"], "key": k[0], "branch": k[1],
                        "at": ev["at"], "title": title_at(t["history"], ev["seq"])}
            for ev in t.get("history") or []
            if ev.get("kind") == "decision" and ev.get("by") == "human" and not ev.get("standing")
            and ev.get("item_kind") == "ready" and ev.get("verdict") == "approve"
            and isinstance(ev.get("sha"), str) and FULL.fullmatch(ev["sha"])
            and (k := keyed(e, {"id": t["id"], "fields": {"pr": ev.get("pr")}}))}


def candidates(e, data):
    """[{task, q, head, key, branch, at, title, live}] of each approval (approvals) of a task a compare key ever set
    as a pr in the ledger names (board --all's pr_urls), done and dropped tasks' included, in q's order; live while the
    task is open and its pr is the approval's key, which new work (build, check, push) needs."""
    named = {ref[1][5] for url in data.get("pr_urls") or [] if (ref := keys.change_ref(url)) and ref[0] == "compare"}
    found = []
    # shortcut: one ledger show per land task each pass, closed ones included; bound the closed ones (by when each was
    # last updated, say) once they number in the hundreds.
    for t in data["tasks"]:
        full = show(e, t["id"]) if t["id"] in named else None
        k = keyed(e, t)
        found += [dict(c, live=t.get("state") not in ("done", "dropped") and k is not None and k[0] == c["key"])
                  for c in approvals(e, full).values()] if full else []
    return sorted(found, key=lambda c: c["q"])


def outcome(value):
    """The outcome land_<q>'s value records, one of OUTCOMES; None for none."""
    word = (value or "").split(" ", 1)[0]
    kind = ":".join(word.split(":")[:2])
    return kind if kind in OUTCOMES else None


def attempt(value):
    """The number of the retry land_<q>'s value answers: n of `retry <n> <H>` or of an outcome's trailing #<n>; 0 for
    none."""
    found = RETRY.fullmatch(value or "") or TRIED.fullmatch(value or "")
    return int(found[1]) if found else 0


def waits(t, c, after):
    """Why candidate c of task t waits on the human or the chief, else None."""
    f = t.get("fields") or {}
    if review_queue.held(f, c["head"]):
        return f"held at {c['head'][:7]}"
    if after:
        return f"after {after}"
    if t.get("state") != "review":
        return f"the task is {t.get('state')}, not in review"
    return None


def assess(clone, c, t, tips, main, after):
    """(what candidate c is now, detail): ("done", land_<q>) for a value that is no retry; ("landed", None) once its
    head is in main; ("wait", why); ("superseded", None); ("ready", None) to build."""
    value = (t.get("fields") or {}).get(f"land_{c['q']}") or ""
    if value and not RETRY.fullmatch(value):
        return "done", value
    if in_main(clone, c["head"], main):
        return "landed", None
    tip = tips.get(c["branch"])
    if tip is None:
        return "wait", f"no branch {c['branch']} on the remote"
    if tip != c["head"]:
        return "superseded", None
    waiting = waits(t, c, after)
    return ("wait", waiting) if waiting else ("ready", None)


def row(c, t):
    """The fields of candidate c's task t that every outcome of c is written on (ledger set --if), as read: its pr and
    land_<q>, and while c is live its state, held and after, "" for one absent; None for no t."""
    if t is None:
        return None
    f = t.get("fields") or {}
    seen = {"pr": f.get("pr") or "", f"land_{c['q']}": f.get(f"land_{c['q']}") or ""}
    return dict(seen, state=t.get("state"), held=f.get("held") or "", after=f.get("after") or "") if c["live"] else seen


def guard(e, clone, c, base, seen):
    """The one gate of every outcome a pass observes (landed by ancestry, superseded, refused:pr) and of the push: it
    reads again one advertisement of the remote (remote()), then c's task in one board read, machine.json (still())
    and, last, the url rewrites (pinned()). Stop when still() or pinned() refuses or the default branch is no longer
    at base, the B the pass assessed (so a head in base is in it still); (None, why) when the task's row (row()) is not
    seen, as the pass read it; else (the tips, None)."""
    tips = remote(clone, e)
    data = board(e)
    t = next((t for t in data["tasks"] if t.get("id") == c["task"]), None)
    still(e, "during the pass")
    pinned(clone, e)
    if tips.get(e["default"]) != base:
        raise Stop(f"{e['default']} moved from {base[:7]} during the pass")
    now = row(c, t)
    if now != seen:
        changed = ", ".join(k for k in seen if (now or {}).get(k) != seen[k])
        after = after_of(e, clone, data, tips, base).get(c["task"]) if c["live"] and t else None
        return None, (c["live"] and t and waits(t, c, after)) or f"{changed} changed during the pass"
    return tips, None


def after_of(e, clone, data, tips, main):
    """{task: what its PR waits on} for each open task, by effects.open_rows' rule, then met by a change whose branch
    tip is in main."""
    landed = {t["id"] for t in data["tasks"]
              if (k := keyed(e, t)) and tips.get(k[1]) and in_main(clone, tips[k[1]], main)}
    return {t["id"]: None if after in landed else after for t, after, *_ in effects.open_rows(data)}


def pull_requests(branch):
    """Whether GitHub shows a PR whose head is branch of the cos repo, any state: True for a row with
    isCrossRepository false, whatever the other rows hold or how many there are; else None when gh cannot say: a
    failed read, a row with no boolean isCrossRepository, or PR_LIMIT rows, which may not be all."""
    url = f"https://github.com/{machine.LAND_KEY}"
    ok, out, err = effects.run(str(HERE / "cos-gh"), url, "pr", "list", "--repo", machine.LAND_KEY, "--head", branch,
                               "--state", "all", "--json", "number,isCrossRepository", "--limit", str(PR_LIMIT),
                               timeout=GH_S)
    try:
        prs = json.loads(out) if ok else None
    except ValueError:
        prs = None
    if isinstance(prs, list) and any(isinstance(p, dict) and p.get("isCrossRepository") is False for p in prs):
        return True
    if not isinstance(prs, list) or not all(isinstance(p, dict) for p in prs):
        print(f"cos land: gh pr list --head {branch} failed: {shown((err.strip().splitlines() or ['no list'])[-1])}")
        return None
    if not all(isinstance(p.get("isCrossRepository"), bool) for p in prs) or len(prs) >= PR_LIMIT:
        print(f"cos land: gh pr list --head {branch} cannot say: {len(prs)} rows, the limit {PR_LIMIT}, or a row with "
              f"no boolean isCrossRepository")
        return None
    return False


def describe(e, c, value):
    """The pop-up for outcome value of candidate c."""
    words = value.split()
    head, kind = c["head"][:7], outcome(value)
    detail = words[0][len(kind) + 1:]
    conflict = f"git cannot merge it onto {e['default']}: {unquote(detail[len('git:'):])}" \
        if detail.startswith("git:") else f"it conflicts with {e['default']} on {detail}"
    what = {"landed": f"landed on {e['default']}" + (f" as {words[3][:7]}" if len(words) > 3 else ""),
            "superseded": "not landed: its branch moved past it, so its new head needs your approval",
            "refused:pr": "not landed: a pull request has its branch, so it goes by the pull request",
            "failed:conflict": f"not landed: {conflict}",
            "failed:check": f"not landed: the check failed at {words[3][:7] if len(words) > 3 else '?'} "
                            f"({detail}); `cos land --retry {c['task']}` runs it again"}
    return shown(f"cos land: {Path(e['ledger']).name}/{c['task']}, your approval #{c['q']} of {head}: {what[kind]}")


def tell(e, c, value):
    """Pop up the human with outcome value of c, then record it in told_<q>; whether both went."""
    if not deliver.popup(describe(e, c, value)):
        print(f"cos land: {c['task']}: the pop-up for land_{c['q']} did not go; the next pass sends it")
        return False
    ok, _, err = ledger(e, "set", c["task"], "--if", f"land_{c['q']}={value}", f"told_{c['q']}={value}")
    if not ok:
        print(f"cos land: {c['task']}: told_{c['q']} not written: {err}")
    return ok


def record(e, c, seen, value):
    """Write outcome value in c's land_<q>, ending in #<n>, the retry its land_<q> in seen releases (#0 for none), while
    each field of c's task's row seen (row()) holds as the pass read it, then pop it up; whether it was written."""
    field = f"land_{c['q']}"
    value = f"{value} #{attempt(seen[field])}"
    ok, _, err = ledger(e, "set", c["task"], *(arg for k, v in seen.items() for arg in ("--if", f"{k}={v}")),
                        f"{field}={value}")
    if not ok:
        print(f"cos land: {c['task']}: {field} not written: {err}")
        return False
    print(f"cos land: {c['task']}: {field}={value}")
    kill_at("recorded")
    tell(e, c, value)
    return True


def untold(e, tasks):
    """Pop up each outcome whose told_<q> differs, closed tasks included, while q is an approval of its task's change
    (approvals) at the head the outcome names; name any other."""
    for t in tasks:
        f = t.get("fields") or {}
        due = {int(found[1]): value for name, value in f.items()
               if (found := FIELD.fullmatch(name)) and outcome(value) and f.get(f"told_{found[1]}") != value}
        full = show(e, t["id"]) if due else None
        made = approvals(e, full) if full else {}
        for q, value in sorted(due.items()):
            c = made.get(q)
            if c and value.split()[1:2] == [c["head"]]:
                tell(e, c, value)
            else:
                print(f"cos land: {t['id']}: land_{q} answers no approval of its change at that head; not popped up")


def write_attempt(home, attempt):
    path = home / "attempt.json"
    tmp = path.with_name(f".attempt.{os.getpid()}")
    tmp.write_text(json.dumps(attempt, sort_keys=True) + "\n")
    os.replace(tmp, path)


def owned(home, clone, checkout):
    """Whether checkout is one this lander made: directly in <home>/work and a worktree git lists in clone, each
    compared by the file it names."""
    done = git(clone, "worktree", "list", "--porcelain", "-z")
    listed = [field[len(b"worktree "):] for field in done.stdout.split(b"\0") if field.startswith(b"worktree ")] \
        if done.returncode == 0 else []
    try:
        return os.path.samefile(os.path.dirname(os.path.realpath(checkout)), home / "work") \
            and any(os.path.exists(tree) and os.path.samefile(tree, checkout) for tree in listed)
    except OSError:
        return False


def remove_checkout(home, checkout):
    """Remove checkout, a path attempt.json names, while owned() takes it: None once it is gone (or was), else why it
    stays. Nothing but git worktree remove deletes it."""
    clone = clone_of(home)
    if checkout is None or not os.path.lexists(checkout):
        git(clone, "worktree", "prune")
        return None
    if not owned(home, clone, checkout):
        return f"it is no checkout of {clone} in {home / 'work'}"
    done = git(clone, "worktree", "remove", "--force", checkout)
    git(clone, "worktree", "prune")
    return f"git worktree remove failed: {why(done)}" if os.path.lexists(checkout) else None


def recover(home):
    """End what a killed pass left of its check, from attempt.json: a checkout whose leader was never released goes;
    a leader alive with its recorded start, whose group is its own pid, is killed by its group, and its checkout goes
    once the group is gone; any other is left alone, with its checkout, and named. A checkout goes only while owned()
    takes it."""
    path = home / "attempt.json"
    try:
        a = json.loads(path.read_text())
    except FileNotFoundError:
        return
    except (OSError, ValueError) as exc:
        print(f"cos land: {path} cannot be read ({exc}); its check and checkout, if any, are left alone")
        path.unlink(missing_ok=True)
        return
    a = a if isinstance(a, dict) else {}
    checkout = a.get("checkout") if isinstance(a.get("checkout"), str) else None
    pid, group = a.get("pid"), a.get("group")
    if not isinstance(pid, int):
        stays = remove_checkout(home, checkout)
        if stays:
            print(shown(f"cos land: {checkout}, the checkout of a check a killed pass never released, is left: "
                        f"{stays}"))
    elif group != pid:
        print(shown(f"cos land: the check a killed pass left names group {group}, not its leader {pid}'s; its group "
                    f"and its checkout {checkout} are left as they are"))
    elif a.get("start") and verify.lstart(pid) == a["start"]:
        if not verify.killed(group, verify.GONE_S):
            print(shown(f"cos land: the check group {group} a killed pass left outlived SIGKILL; {checkout} is left"))
            path.unlink()
            return
        stays = remove_checkout(home, checkout)
        print(shown(f"cos land: killed the check a killed pass left running (group {group}); " +
                    (f"left {checkout}: {stays}" if stays else f"removed {checkout}")))
    else:
        print(shown(f"cos land: the check a killed pass left, leader {pid}, is gone or is another process now; its "
                    f"group and its checkout {checkout} are left as they are"))
    path.unlink()


def check(e, home, clone, c, base, sha, n):
    """The record of the entry's check at L sha for retry n, in the lander's own store, <home>/checks/<n>/, which no PR
    gate reads: the one recorded there already, whatever its verdict, else a new run's."""
    root = home / "checks" / str(n)
    recorded = verify.read(sha, root)
    if recorded and recorded.get("sha") == sha and recorded.get("command") == e["check"]:
        return recorded
    work = home / "work" / f"{sha[:12]}-{os.getpid()}"
    attempt = {"task": c["task"], "q": c["q"], "sha": sha, "checkout": str(work)}
    write_attempt(home, attempt)

    def started(leader):
        write_attempt(home, dict(attempt, **leader))
        if os.environ.get("COS_LAND_KILL_AT") == "check":
            threading.Timer(0.5, kill_at, ("check",)).start()
    try:
        return verify.run_at(clone, sha, base, e["default"], e["check"], work, minutes(), started, root)[0]
    finally:
        (home / "attempt.json").unlink(missing_ok=True)


def build(e, clone, c, base):
    """(L, None), else (None, the conflict's outcome token): failed:conflict:<paths> for a conflict merge-tree names
    its paths for, failed:conflict:git:<git's first CONFLICT message, quoted> for one it names none for (exit 1 with a
    tree: a directory rename split), and failed:conflict:git:<git's error, quoted> for a head with no history in common
    with base (merge-base exits 1); Stop for any other failure (base unreadable, a full disk), which may fail every
    candidate."""
    try:
        tree, paths = verify.merge_tree(str(clone), base, c["head"])
    except verify.Refused as exc:
        if not has(clone, base):
            raise Stop(f"{e['default']} {base[:7]} cannot be read: {exc}") from None
        if git(clone, "merge-base", base, c["head"]).returncode != 1:
            raise Stop(f"git cannot merge {c['head'][:7]} onto {e['default']} {base[:7]}: {exc}") from None
        return None, f"failed:conflict:git:{quote(str(exc), safe='')}"
    if tree is None and not paths:
        # Its messages, which follow the tree and a blank line, say what the conflict is.
        said = git(clone, "merge-tree", "--write-tree", "--name-only", base, c["head"], extra={"GIT_ATTR_SOURCE": base})
        told = [line for line in said.stdout.decode(errors="backslashreplace").split("\n\n", 1)[-1].splitlines()
                if line.startswith("CONFLICT")]
        return None, f"failed:conflict:git:{quote(told[0] if told else why(said), safe='')}"
    if tree is None:
        named = ",".join(quote(p, safe="/") for p in paths[:5]) + (f",+{len(paths) - 5}" if len(paths) > 5 else "")
        return None, f"failed:conflict:{named}"
    when = timegm(time.strptime(c["at"], "%Y-%m-%dT%H:%M:%SZ"))
    message = (f"{' '.join(c['title'].split()) or c['task']}\n\nLand-Task: {Path(e['ledger']).name}/{c['task']}\n"
               f"Land-Decision: {c['q']}\nLand-Head: {c['head']}\n")
    done = git(clone, "commit-tree", "--no-gpg-sign", "-p", base, "-p", c["head"], "-F", "-", tree,
               data=message.encode(), extra=dict(LANDER, GIT_AUTHOR_DATE=f"@{when} +0000",
                                                  GIT_COMMITTER_DATE=f"@{when} +0000"))
    sha = done.stdout.decode().strip()
    if done.returncode or not FULL.fullmatch(sha):
        raise Stop(f"git commit-tree failed: {why(done)}")
    return sha, None


def final(e, c, clone, base, seen):
    """The gate right before the push of candidate c, its task's row seen (row()) when the pass read it: GitHub's PRs of
    the branch, then guard(), so H in main or a row changed meanwhile writes nothing. (None, why it waits) for what
    guard() says no to, then for a missing branch; ("superseded", None) for a moved tip, ("refused:pr", None) for a PR
    of the branch; (None, None) to push."""
    found = pull_requests(c["branch"])
    tips, waiting = guard(e, clone, c, base, seen)
    tip = (tips or {}).get(c["branch"])
    if waiting or tip is None:
        return None, waiting or f"no branch {c['branch']} on the remote"
    if tip != c["head"]:
        return "superseded", None
    if found is None:
        return None, "gh cannot say whether a pull request has its branch"
    return ("refused:pr" if found else None), None


def land_one(e, home, clone, c, base, seen):
    """Build, check and push candidate c, its task's row seen (row()), onto base; the new base when it landed, else
    None. Stop when the push is refused, since base is stale."""
    sha, conflict = build(e, clone, c, base)
    if conflict:
        record(e, c, seen, f"{conflict} {c['head']} {base}")
        return None
    parent = git(clone, "rev-parse", "--verify", f"{sha}^1").stdout.decode().strip()
    if parent != base:
        raise Stop(f"L {sha} has first parent {parent}, not {base}")
    kill_at("built")
    try:
        r = check(e, home, clone, c, base, sha, attempt(seen[f"land_{c['q']}"]))
    except verify.Refused as exc:
        print(f"cos land: {c['task']}: the check at {sha[:7]} cannot run: {exc}")
        return None
    if r.get("verdict") != "pass":
        token = "timeout" if r.get("exit") is None else f"exit-{r['exit']}" if r["exit"] else "altered"
        record(e, c, seen, f"failed:check:{token} {c['head']} {base} {sha}")
        return None
    return push(e, clone, c, base, sha, seen)


def push(e, clone, c, base, sha, seen):
    """Push L sha onto base after the final read; L once it landed, else None."""
    kind, waiting = final(e, c, clone, base, seen)
    if kind:
        record(e, c, seen, f"{kind} {c['head']}")
        return None
    if waiting:
        print(f"cos land: {c['task']}: not pushed: {shown(waiting)}")
        return None
    done = git(clone, "push", "--no-follow-tags", f"--force-with-lease=refs/heads/{e['default']}:{base}",
               e["remote"], f"{sha}:refs/heads/{e['default']}", timeout=REMOTE_S, extra={"GIT_TERMINAL_PROMPT": "0"})
    if done.returncode:
        raise Stop(f"the push of {sha[:7]} onto {e['default']}@{base[:7]} was refused: {why(done)}")
    kill_at("pushed")
    record(e, c, seen, f"landed {c['head']} {base} {sha}")
    return sha


def run_pass(e):
    """One pass under the land lock; 0, else 1 when it stopped."""
    home = machine.land_dir(machine.LAND_KEY)
    home.mkdir(parents=True, exist_ok=True)
    with open(home / "land.lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("cos land: another pass runs")
            return 0
        try:
            still(e, "before the pass took the land lock")
            minutes()
            recover(home)
            data = board(e)
            untold(e, data["tasks"])
            found = candidates(e, data)
            clone = ensure_clone(home)
            tips = remote(clone, e)
            base = tips.get(e["default"])
            if base is None:
                raise Stop(f"the remote has no {e['default']}")
            ok, failed = fetch(clone, e, base, "refs/land/main")
            if not ok:
                raise Stop(f"{e['default']} cannot be fetched: {failed}")
            tasks = {t["id"]: t for t in data["tasks"]}
            for t in tasks.values():
                k = keyed(e, t)
                if k and t.get("state") not in ("done", "dropped") and tips.get(k[1]):
                    fetched, failed = fetch(clone, e, tips[k[1]], f"refs/land/tip/{t['id']}")
                    if not fetched:
                        print(f"cos land: {t['id']}: {k[1]} cannot be fetched: {failed}")
            after = after_of(e, clone, data, tips, base)
            for c in found:
                t = tasks[c["task"]]
                kind, detail = assess(clone, c, t, tips, base, after.get(c["task"]))
                if not c["live"] and kind != "landed":
                    continue
                seen = row(c, t)
                if kind == "wait":
                    print(f"cos land: {c['task']} #{c['q']}: waits: {shown(detail)}")
                elif kind == "ready":
                    prs = pull_requests(c["branch"])
                    kind = "refused:pr" if prs else kind
                    if prs is False and not has(clone, c["head"]):
                        print(f"cos land: {c['task']} #{c['q']}: waits: {c['head'][:7]} is not fetched")
                    elif prs is False:
                        base = land_one(e, home, clone, c, base, seen) or base
                if kind in ("landed", "superseded", "refused:pr"):
                    _, waiting = guard(e, clone, c, base, seen)
                    if waiting:
                        print(f"cos land: {c['task']} #{c['q']}: not recorded: {shown(waiting)}")
                    else:
                        record(e, c, seen, f"{kind} {c['head']}")
        except (Stop, verify.Refused, OSError) as exc:
            print(f"cos land: stopped: {shown(str(exc))}")
            return 1
    return 0


def status(e):
    """Print each candidate's state as one git ls-remote and this machine's clone show it, unknown while the clone
    lacks the remote's default branch; 1, with why and no state, when the ledger, the remote or git cannot be read or
    remote() refuses the remote."""
    clone = clone_of(machine.land_dir(machine.LAND_KEY))
    try:
        data = board(e)
        found = candidates(e, data)
        base = None
        if (clone / "HEAD").exists():
            tips = remote(clone, e)
            base = tips.get(e["default"])
        if base is None or not has(clone, base):
            for c in found:
                if c["live"]:
                    print(f"{c['task']} #{c['q']} {c['head'][:7]}: unknown until the next pass fetches {e['default']}")
            return 0
        after = after_of(e, clone, data, tips, base)
        tasks = {t["id"]: t for t in data["tasks"]}
        for c in found:
            kind, detail = assess(clone, c, tasks[c["task"]], tips, base, after.get(c["task"]))
            if not c["live"] and kind != "landed":
                continue
            what = {"done": detail, "landed": f"in {e['default']}: the next pass records it",
                     "superseded": "superseded: the next pass records it", "wait": f"waits: {detail}",
                     "ready": "lands at the next pass, unless GitHub shows a pull request for its branch"}[kind]
            print(f"{c['task']} #{c['q']} {c['head'][:7]}: {shown(what)}")
    except Stop as exc:
        print(f"cos land: {shown(str(exc))}")
        return 1
    return 0


def retry(e, task):
    """The human releases the task's newest failed landing as retry <n> <H>."""
    why_not = human.not_human()
    if why_not:
        print(f"cos land: only the human retries a landing, and {why_not}; nothing written", file=sys.stderr)
        return 2
    t = show(e, task)
    if t is None:
        return 1
    made = approvals(e, t)
    failed = sorted((q, v) for k, v in (t.get("fields") or {}).items() if (found := FIELD.fullmatch(k))
                    and outcome(v) in FAILED and (q := int(found[1])) in made and v.split()[1:2] == [made[q]["head"]])
    if not failed:
        print(f"cos land: {task} has no failed landing to retry", file=sys.stderr)
        return 1
    q, value = failed[-1]
    head, n = value.split()[1], attempt(value) + 1
    ok, _, err = ledger(e, "set", task, "--if", f"land_{q}={value}", f"land_{q}=retry {n} {head}", f"told_{q}=",
                        actor="human")
    if not ok:
        print(f"cos land: {task}: land_{q} not released: {err}", file=sys.stderr)
        return 1
    wake()
    print(shown(f"cos land: {task}: land_{q} was {value}; now retry {n} {head}, for the next pass"))
    return 0


def facts(urls, timeout=REMOTE_S):
    """{url: its change's prstate.FACTS, else None} for compare keys, read with no gh call: one git ls-remote, the
    branch's tip and the default branch fetched into this machine's clone under refs of this read's own, deleted after,
    so no pass's fetch meets them, the task's ledger show, and the record of the task's check at the tip (verify.judge).
    A url is read while machine.json enrolls the repo, it names a change of this repo onto the entry's default branch in
    the entry's ledger, and the task ledger show returns for it holds it as its own pr (keyed()). state is MERGED once
    the tip, the branch's current head, is in the default branch, CLOSED for a dropped task's tip that is not, else
    OPEN; mergeable is merge-tree's of the tip onto the default branch (UNKNOWN when git fails); checks are SUCCESS for
    a pass, EXPECTED for no record or a run at the tip, so the no-checks grace never makes it green, and FAILURE for any
    other record; review is REVIEW_REQUIRED, so derive never reads it ready; merged_at and merged_by are when cos land
    wrote that it pushed the tip (land_<q> `landed <tip> <B> <L> #<n>`, q an approval of the task's change at the tip)
    and `cos land`, else "" for a tip in the default branch another way. None, which stderr names, for a repo not
    enrolled, a url keyed() refuses, a task whose pr is another change, a remote remote() refuses (a url rewrite, a HEAD
    naming another branch), an unreadable remote or ledger, a missing branch and a failed fetch or git read; for every
    url while this machine has no clone and a pass holds the land lock, which a read takes to install one. Each git call
    to the remote may take timeout seconds, as gh may for a PR."""
    found, asked, e = dict.fromkeys(urls), {}, entry()

    def unread(url, why):
        print(shown(f"cos land: {url}: {why}"), file=sys.stderr)
    for url in found:
        ref = keys.change_ref(url)
        if e and ref and ref[0] == "compare" and keyed(e, {"id": ref[1][5], "fields": {"pr": url}}):
            asked[url] = ref[1]
        else:
            unread(url, "machine.json enrolls no repo (land_repos)" if e is None else
                   f"not a change of {machine.LAND_KEY} onto {e['default']} in {Path(e['ledger']).name}")
    if not asked:
        return found
    home = machine.land_dir(machine.LAND_KEY)
    clone, mine = clone_of(home), f"refs/land-read/{os.getpid()}-{threading.get_ident()}"
    try:
        if not (clone / "HEAD").exists():
            home.mkdir(parents=True, exist_ok=True)
            with open(home / "land.lock", "a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Stop("no clone here yet, and a pass holds the land lock") from None
                ensure_clone(home)
        tips = remote(clone, e, timeout)
        base = tips.get(e["default"])
        if base is None:
            raise Stop(f"the remote has no {e['default']}")
        ok, failed = fetch(clone, e, base, f"{mine}/main", timeout)
        if not ok:
            raise Stop(f"{e['default']} cannot be fetched: {failed}")
    except (Stop, verify.Refused, OSError) as exc:
        for url in asked:
            unread(url, exc)
        return found
    try:
        for i, (url, ref) in enumerate(asked.items()):
            try:
                found[url] = change_facts(e, clone, url, ref, tips, base, f"{mine}/{i}", timeout)
            except Stop as exc:
                unread(url, exc)
            except Exception as exc:
                unread(url, repr(exc))
    finally:
        git(clone, "update-ref", "--stdin", data="".join(
            f"delete {mine}/{name}\n" for name in ("main", *map(str, range(len(asked))))).encode())
    return found


def change_facts(e, clone, url, ref, tips, base, into, timeout):
    """The FACTS of compare key url, its parts ref, from the remote's tips, its default branch's tip base, fetched, and
    the branch's tip fetched into ref into; Stop naming what cannot be read."""
    owner, repo, _, branch, _, task = ref
    t = show(e, task)
    if t is None:
        raise Stop("its task cannot be read")
    if (keyed(e, t) or ("",))[0] != keys.change_key(url):
        raise Stop(f"its task {task}'s pr is another change")
    tip = tips.get(branch)
    if tip is None:
        raise Stop(f"no branch {branch} on the remote")
    ok, failed = fetch(clone, e, tip, into, timeout)
    if not ok:
        raise Stop(f"{branch} cannot be fetched: {failed}")
    committed = git(clone, "rev-list", "--no-walk", "--no-commit-header", "--format=%ct", tip)
    numstat = git(clone, "diff", "--numstat", "-z", "--no-renames", f"{base}...{tip}")
    for done in (committed, numstat):
        if done.returncode:
            raise Stop(f"git cannot read {tip[:7]}: {why(done)}")
    fields, merged = t.get("fields") or {}, in_main(clone, tip, base)
    try:
        mergeable = "MERGEABLE" if verify.merge_tree(str(clone), base, tip)[0] else "CONFLICTING"
    except verify.Refused:
        mergeable = "UNKNOWN"
    unchecked = verify.judge(tip, fields["check"])[0] if fields.get("check") else verify.NO_RECORD
    rollup = "SUCCESS" if unchecked is None else \
        "EXPECTED" if unchecked in (verify.NO_RECORD, verify.RUNNING) else "FAILURE"
    files = []
    for line in numstat.stdout.split(b"\0"):
        if line:
            added, deleted, path = line.split(b"\t", 2)
            files.append({"path": path.decode(errors="backslashreplace"), "additions": int(added) if added.isdigit()
                          else 0, "deletions": int(deleted) if deleted.isdigit() else 0})
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(int(committed.stdout)))
    landed = landed_at(e, t, tip) if merged else None
    return prstate.check_facts({
        "state": "MERGED" if merged else "CLOSED" if t.get("state") == "dropped" else "OPEN", "number": None,
        "url": url, "branch": branch, "sha": tip, "head_repo": f"{owner}/{repo}", "title": t.get("title") or "",
        "base": e["default"], "base_sha": base, "base_oid": base, "mergeable": mergeable, "merge_state": None,
        "review": "REVIEW_REQUIRED", "requested": [], "threads": [], "rerequest": [], "changes_on_head": False,
        "checks": {"rollup": rollup, "pass": int(rollup == "SUCCESS"),
                   "failed": [{"name": "cos verify", "url": ""}] if rollup == "FAILURE" else [],
                   "pending": ["cos verify"] if rollup == "EXPECTED" else [], "blocked": []},
        "updated_at": landed or at, "committed_at": at, "merged_at": (landed or "") if merged else None,
        "merged_by": "cos land" if landed else "", "comments": [],
        "diff": prstate.diff({"additions": sum(f["additions"] for f in files), "changedFiles": len(files),
                              "deletions": sum(f["deletions"] for f in files), "files": {"nodes": files}})})


def landed_at(e, t, tip):
    """When task t's history wrote the land_<q> that holds `landed <tip> <B> <L> #<n>`, cos land's push of tip, for a
    q that approves t's change at tip (approvals); None for none."""
    fields = t.get("fields") or {}
    held = {f"land_{q}": value for q, c in approvals(e, t).items() if c["head"] == tip
            and isinstance(value := fields.get(f"land_{q}"), str) and len(value.split()) == 5
            and value.split()[:2] == ["landed", tip]}
    return next((ev.get("at") for ev in reversed(t.get("history") or []) if ev.get("kind") == "set"
                 and any((ev.get("fields") or {}).get(name) == value for name, value in held.items())), None)


def wake():
    path = machine.path().parent / "land" / "wake"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def main(argv):
    sys.stdout.reconfigure(errors="backslashreplace", line_buffering=True)
    if argv not in ([], ["--pass"]) and not (len(argv) == 2 and argv[0] == "--retry" and argv[1]
                                            and not argv[1].startswith("-")):
        print(USAGE, file=sys.stderr)
        return 2
    e = entry()
    if argv == ["--pass"]:
        if not machine.orchestrating(machine.read() or {}):
            print("cos land: a pass runs on the orchestrator alone", file=sys.stderr)
            return 2
        if e is None:
            print("cos land: machine.json enrolls no repo (land_repos)", file=sys.stderr)
            return 2
        return run_pass(e)
    if not argv:
        wake()
    if e is None:
        print("cos land: machine.json enrolls no repo (land_repos)", file=sys.stderr)
        return 1
    return status(e) if not argv else retry(e, argv[1])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
