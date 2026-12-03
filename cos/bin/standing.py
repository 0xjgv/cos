#!/usr/bin/env python3
"""cos merge-verified: merge each PR the human approved to merge when verified, at a later head once it is verified,
with no further question; or end that approval and tell the human why.

usage: cos merge-verified [--auto] [--dry-run]
       cos merge-verified --covers <worktree> <base> <C> <H'>

A standing approval is the human's `ledger decide <task> approve --kind ready --sha H --pr <url> --base <branch>
--standing` (cos decide --standing, cos queue --serve's Merge when verified, the chief's question): the task's latest
decision event with standing true, live while the task is open and its PR reads open, until a standing-lapsed:<seq>
note on the task (ledger say), its merge's standing-merged:<seq> note or the human's later reject of the same queue
item ends it. cos queue lists the task's PR as merging when verified while it is live. For each ledger and each open
task with a live one, at the head H' Restate last read on its PR (PR.last), after fetching its head and base into the
task's worktree as refs/cos/verify/<n>/head and base (no FETCH_HEAD, origin/* untouched):
  lapse  the task's pr not the PR approved, its base not the one approved, H not in H', a commit of the lead's own
         in H..H' (git rev-list --no-merges H..H' ^base), a merge there whose second parent is not in the base or
         whose first parent is off the first-parent chain from H' back to H, or whose tree differs from git
         merge-tree's of its parents outside the paths that conflict (paths compared as bytes), no check field, the
         check log at H' failed, cos evidence failing at H', held= at H', open review threads or changes requested,
         the PR closed
  wait   the PR read stale or behind the fetched head, the base fetched not the tip GitHub reads now of its branch,
         after= on a task whose PR has not merged, GitHub CONFLICTING or UNKNOWN, checks pending or failed, the
         review not done, the check log or the evidence not written at H' yet, a git, gh or ledger call that failed
         (one stderr line; cos evidence's included)
  merge  none of these, the PR ready, and, read again right before it, the task's held, pr and after, its live
         approval and its PR on GitHub (open, ready, at H', a PR with no checks ready from Restate's no_checks_since
         at H' as the poller reads it; a failed gh call or an answer with errors waits) as judged, else a wait, or a
         lapse when GitHub reads another base, open review threads or changes requested: cos decide's merge at H'
         (--match-head-commit H'), then a standing-merged:<seq> note on the task, an item for its lead (sent to its
         session as cos decide sends one) and one for the human, each naming H, H', the method and the paths whose
         conflicts a merge resolved, with their lines changed from the PR's side
A lapse wins over a wait, but for a stale read, a head past it or a check log not yet written. A lapse asks the human
(key standing-lapsed:<seq>), then writes its note, which ends the approval: a failed ask ends nothing, so the next
run asks again. The PR returns to cos queue to decide. A wait notes what it waits on, standing-waits:<seq>@<H' sha7>:
why (a failed call's why without its own words, which change from run to run), only when that differs from the latest
such note; cos queue and cos board show it. Evidence and the check log are read, never rerun.

A repo's grant is the human's `ledger decide - approve --kind repo --id <ledger>:repo:<owner>/<repo> --standing-repo
<owner>/<repo>` (cos decide --standing-repo, the chief's question's Merge every <repo> PR when verified): the repo's
latest such event being an approve, until a reject (--off) withdraws it; one whose id names another ledger is none.
It covers each open task of its ledger whose PR is in the repo and that has no live standing approval, which wins;
cos queue lists the PR as merging when verified. A covered PR has no approved head, base or PR: it is judged as above
but for the rules about H, at the base Restate read, and nothing lapses: every lapse is a wait, whose note, when new,
follows a task-less ask of the human once per PR and head, whose answer reaches the chief (key the note's
standing-waits:<seq>:#<PR number>@<H' sha7>, marked asked, answered or not, by a standing-asked:<key> note on the
task); the human's reject of its ready
item at H' waits too. Last, once all else passes, gh reads every page of
the PR's comments, 100 a page; of the Codex bot's (chatgpt-codex-connector) with <!-- codex-review-state:v1 {json}
--> in it, which Codex makes early and edits in place, the one GitHub updated last must have a code_review at a
commit C covering H': H' is C, or adds to it along its first-parent line only clean merges of the base (as from H
above, but each merge's tree exactly what git merge-tree makes of its parents, with no conflict: a resolution is code
Codex did not review). No such C, whatever its review's state, waits and asks the lead once per PR and head to
comment "@codex review" (key codex-unreviewed:<task>:#<PR number>:<sha7>); C's review not completed, or with
unresolved findings, waits; a failed gh call, or an answer with errors, waits whatever it holds. The read right
before the merge reads the task's history and Codex's review again, and waits unless both still pass. A merge notes
and tells as above, naming the standing approval for <repo> instead of H, its note and items keyed
standing-merged:<seq>:#<PR number>, its waits' standing-waits:<seq>:#<PR number>@, so the task's next PR is judged
afresh.

--covers runs that rule alone, from git alone (no restate-server, ledger or human check), in the repo at <worktree>:
exit 0, printing nothing, when commit C covers H' with <base> (a ref or oid) as the base; else exit 1, or 2 on bad
usage or a git failure, with one line on stderr. Bare, it acts and prints each verdict; --auto (cos serve on the
orchestrator, each minute, unless machine.json's auto_merge is off) prints only what it did; --dry-run prints each
verdict and writes (no note, no ask) and merges nothing, so anyone may run it (it still fetches each PR into
refs/cos/verify/ of its task's worktree, and runs cos evidence). Bare or --auto, it refuses unless the human runs it
(human.py's check: no agent marker, no agent CLI above it, a terminal); --auto, which cos serve runs with no
terminal, skips the terminal alone.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import board
import effects
import human
import ingress
import prstate
import review_queue
from effects import run

HERE = Path(__file__).resolve().parent
ACTOR = "merge-verified"
ASKED = "standing-asked:"  # its note on a task that it asked the human, task-less, about it: standing-asked:<ask key>
PASSED = re.compile(r"# exit: 0 wall_seconds: [0-9]+")
# cos evidence's lines for a read that failed, not for evidence that fails: the next run reads again. It judges only a
# task the merger's own ledger read found open, so its "no open task" is a ledger read that failed too.
UNREAD = re.compile(r": gh pr view \S+ failed$|: stale: evidence at |: no open task$", re.M)
CODEX = "chatgpt-codex-connector"  # the Codex bot's login; GitHub's REST API adds [bot]
CODEX_STATE = re.compile(r"<!-- codex-review-state:v1 (\{.*?\})\s*-->", re.S)
COMMENTS = ("query($o:String!,$r:String!,$n:Int!,$c:String){repository(owner:$o,name:$r){pullRequest(number:$n){"
            "comments(first:100,after:$c){pageInfo{hasNextPage endCursor} nodes{author{login} body updatedAt}}}}}")
# The PR as the poller reads it, read again right before the merge.
PR = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){...pr}}}\n"
      + prstate.FRAGMENT)
# The tip of the PR's base branch now.
BASE = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){"
        "baseRef{target{oid}}}}}")


class Wait(Exception):
    """A git, gh or ledger call that failed, or a read that changed right before the merge: the task waits for the
    next run. why, what failed, is noted (note); detail, the call's own words, is printed alone, since it changes from
    run to run (a timing, a request id)."""

    def __init__(self, why, detail=None):
        super().__init__(why if detail is None else f"{why}: {detail}")
        self.why = why


def git(wt, *args, codes=(0,), timeout=effects.GIT_S, raw=False):
    """(git's exit code, its stdout: bytes when raw, else text, a byte not UTF-8 replaced) in the worktree wt; Wait
    for an exit code not in codes."""
    try:
        done = subprocess.run(["git", "-C", wt, *args], capture_output=True, stdin=subprocess.DEVNULL,
                              env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1",
                                       GIT_GRAFT_FILE=os.devnull), timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Wait(f"git {args[0]} failed", exc) from None
    if done.returncode not in codes:
        err = " ".join(done.stderr.decode(errors="replace").split())
        raise Wait(f"git {args[0]} failed", err[-300:] or f"exit {done.returncode}")
    return done.returncode, done.stdout if raw else done.stdout.decode(errors="replace")


def commits(wt, s, head, clean=False):
    """(lapse, wait or None, why; [(path, added, deleted)] of each conflict a merge of the PR's base resolved) for the
    commits since head at the PR's head s["sha"], fetched with its base into the worktree wt's refs/cos/verify/<n>/,
    as walk judges them; wait unless the base fetched is the tip GitHub reads now of the PR's base branch, Wait when
    that read fails."""
    sha, base = s["sha"], s.get("base") or ""
    if not (wt and Path(wt).is_dir() and base):
        raise Wait(f"no worktree ({wt or 'none'}) or base ({base or 'none'}) to read its commits in")
    # Private refs alone: no FETCH_HEAD, and --refmap= keeps git from moving origin/<base> as well.
    ref = f"refs/cos/verify/{s['number']}"
    git(wt, "fetch", "--quiet", "--no-write-fetch-head", "--refmap=", "origin",
        f"+pull/{s['number']}/head:{ref}/head", f"+{base}:{ref}/base", timeout=120)
    fetched, at = git(wt, "rev-parse", f"{ref}/head", f"{ref}/base")[1].split()
    if fetched != sha:
        return "wait", f"its PR's head is {fetched[:7]} now, past {sha[:7]}, its last read", []
    # The lead's origin could hold a commit GitHub's base does not, which subtracting it would hide. The tip is read
    # live, since GitHub moves a PR's baseRefOid only when the PR itself is updated, not when its base moves.
    why = f"GitHub's {base} could not be read"
    try:
        tip = pull(s["url"], BASE, why)["baseRef"]["target"]["oid"]
    except (KeyError, TypeError):
        raise Wait(f"{why}: its answer holds no branch tip") from None
    if at != tip:
        return "wait", f"the base fetched from origin is not GitHub's {base} ({at[:7]}, not {str(tip)[:7]})", []
    return walk(wt, f"{ref}/base", head, sha, clean, base)


def walk(wt, base, head, sha, clean=False, name=None):
    """(lapse or None, why; [(path, added, deleted)] of each conflict a merge resolved) for whether head covers sha in
    the repo at wt: sha is head, or adds to it along its first-parent line only merges whose second parent is in base
    (name, else base, in why) and whose tree is what git merge-tree makes of their parents, but, unless clean, in the
    paths that conflict. Wait when git fails. A standing approval at head takes those resolutions; Codex's review of
    head, and cos merge-verified --covers, take none (clean)."""
    name = name or base
    # A commit the repo does not hold is in no head: merge-base would fail on it (exit 128) rather than say so.
    missing, found = git(wt, "rev-parse", "--verify", "--quiet", f"{head}^{{commit}}", codes=(0, 1))
    if missing or git(wt, "merge-base", "--is-ancestor", found.strip(), sha, codes=(0, 1))[0]:
        return "lapse", f"{head[:7]} is not in {sha[:7]}: its branch was rewritten", []
    head = found.strip()
    since = (f"{head}..{sha}", f"^{base}")
    own = git(wt, "rev-list", "--no-merges", *since)[1].split()
    if own:
        return "lapse", f"its lead committed {own[-1][:7]}" + (f" and {len(own) - 1} more" if len(own) > 1 else ""), []
    merges = [line.split() for line in git(wt, "rev-list", "--merges", "--parents", *since)[1].splitlines()]
    # No commit since head is the lead's own, so each merge's first parent must be another of them or head: the
    # first-parent chain from H' back to H.
    chain = {head, *(m[0] for m in merges)}
    resolved = []
    for merge, *parents in merges:
        if len(parents) != 2:
            return "lapse", f"merge {merge[:7]} has {len(parents)} parents", []
        if parents[0] not in chain or git(wt, "merge-base", "--is-ancestor", parents[1], base, codes=(0, 1))[0]:
            return "lapse", f"merge {merge[:7]} merges something other than {name}", []
        # Paths as bytes: as text a CR reads as a newline, so two paths could compare equal, and a byte that is not
        # UTF-8 could not be read at all. Its output: the tree, then each conflicted path, each ending in a NUL.
        tree, *conflicted = git(wt, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *parents,
                                codes=(0, 1), raw=True)[1].split(b"\0")
        conflicted = sorted(set(conflicted) - {b""})
        changed = set(git(wt, "diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", tree.decode(),
                          merge, raw=True)[1].split(b"\0")) - {b""}
        evil = sorted(changed - set(conflicted))
        if evil:
            return "lapse", (f"merge {merge[:7]} changes {evil[0].decode(errors='replace')}, which merging its "
                             "parents does not"), []
        if clean and conflicted:
            return "lapse", f"merge {merge[:7]} resolves a conflict in {conflicted[0].decode(errors='replace')}", []
        if changed:
            stat = git(wt, "diff", "--numstat", "--no-renames", "--ignore-submodules=none", "-z", parents[0], merge,
                       "--", *sorted(changed))[1]
            for row in filter(None, stat.split("\0")):
                added, deleted, path = row.split("\t", 2)
                resolved.append((path, added, deleted))
    return None, "", resolved


def verified(ledger, t, sha):
    """None when the task's check log for its check field and its evidence pass at sha, else (lapse or wait, why);
    Wait when cos evidence could not read the PR or the task."""
    f = t["fields"]
    wt = f.get("worktree") or ""
    if not f.get("check"):
        return "lapse", "no check configured, so nothing verifies it"
    log = Path(wt) / ".cos" / "check" / f"{sha}.log"
    try:
        # As bytes: a byte that is not UTF-8 in the command's output must not end the sweep.
        last = log.read_bytes().splitlines()[-1].decode("ascii", "replace")
    except (OSError, IndexError):
        return "wait", f"no check log at {sha[:7]} yet"
    if not PASSED.fullmatch(last):
        return "lapse", f"its check failed at {sha[:7]} ({log})"
    ev = f.get("evidence") or ""
    try:
        at = json.loads((Path(wt) / ev).read_text()).get("sha") if ev else ""
    except (OSError, ValueError, AttributeError):
        at = ""
    if not (isinstance(at, str) and len(at) >= 7 and sha.startswith(at)):
        return "wait", f"no evidence at {sha[:7]} yet"
    ok, _, err = run(str(HERE / "cos-evidence"), t["id"], env=dict(os.environ, LEDGER_DIR=ledger), timeout=300)
    if ok:
        return None
    if UNREAD.search(err):
        raise Wait("cos evidence could not read the PR or the task", err.strip().splitlines()[-1])
    return "lapse", f"cos evidence fails at {sha[:7]}: {(err.strip().splitlines() or ['no output'])[0]}"


def pull(url, query, why, *args):
    """PR url's pullRequest in GitHub's answer to the GraphQL query ($o, $r and $n its owner, repo and number; args
    more of gh api graphql's fields); Wait, with why first, when gh fails or the answer holds errors: either may come
    with partial data, and none of it is read."""
    m = prstate.URL.search(url)
    ok, out, err = run(str(HERE / "cos-gh"), url, "api", "graphql", "-f", f"o={m[1]}", "-f", f"r={m[2]}", "-F",
                       f"n={m[3]}", "-f", f"query={query}", *args, timeout=60)
    try:
        data = json.loads(out)
        pr = data["data"]["repository"]["pullRequest"]
        if ok and "errors" not in data and isinstance(pr, dict):
            return pr
    except (ValueError, KeyError, TypeError):
        pass
    raise Wait(why, (err or out).strip()[-300:] or "no output")


def codex(url):
    """Codex's code review of PR url, as the comment of the Codex bot's holding codex-review-state:v1 that GitHub
    updated last records it: Codex makes it early and edits it in place, so every page of the PR's comments is read,
    100 a page; {} for none; Wait when a page cannot be read."""
    cursor, states, why = None, [], "Codex's review state could not be read"
    while True:
        page = pull(url, COMMENTS, why, *(["-f", f"c={cursor}"] if cursor else [])).get("comments")
        try:
            nodes, more, cursor = page["nodes"], page["pageInfo"]["hasNextPage"], page["pageInfo"].get("endCursor")
            if not (isinstance(nodes, list) and isinstance(more, bool) and (isinstance(cursor, str) or not more)):
                raise TypeError
        except (KeyError, TypeError, AttributeError):
            raise Wait(f"{why}: a page of its comments is not as asked") from None
        for c in nodes:
            mine = isinstance(c, dict) and str((c.get("author") or {}).get("login")).removesuffix("[bot]") == CODEX
            state = CODEX_STATE.search(str(c.get("body") or "")) if mine else None
            if state:
                states.append((str(c.get("updatedAt") or ""), state[1]))
        if not more:
            break
    if not states:
        return {}
    # GitHub's ISO 8601 times sort as text; on a tie the later comment wins.
    try:
        review = json.loads(sorted(states, key=lambda s: s[0])[-1][1]).get("code_review")
    except (ValueError, AttributeError):
        review = None
    return review if isinstance(review, dict) else {}


def reviewed(wt, s, url):
    """(merge, wait or unreviewed, why) for the PR read s by Codex's code review (codex): unreviewed when its commit is
    neither s's head nor one that head adds only clean merges of the base to (commits), whatever its state; else merge
    once it completed with no unresolved findings; else wait. Wait when a read failed."""
    sha, review = s["sha"], codex(url)
    status, at = review.get("status"), review.get("commit_sha")
    if status is None or not (isinstance(at, str) and re.fullmatch(r"[0-9a-f]{40}", at)):
        return "unreviewed", f"Codex has not reviewed {sha[:7]} (no code review of Codex's on its PR)"
    if at != sha:
        verdict, why, _ = commits(wt, s, at, clean=True)
        if verdict == "wait":
            return verdict, why
        if verdict:
            return "unreviewed", f"Codex has not reviewed {sha[:7]} (it reviewed {at[:7]}, and {why})"
    if status != "completed":
        return "wait", f"Codex's review is {status}"
    unresolved = review.get("has_unresolved_findings")
    if not (unresolved is False or unresolved is None and review.get("has_any_findings") is False):
        return "wait", f"Codex has unresolved findings at {at[:7]}"
    return "merge", f"verified at {sha[:7]}, Codex-clean at {at[:7]}"


def objection(d, s):
    """Why the PR read s, Restate's or GitHub's right before the merge, ends standing approval d: its base not the one
    approved (for a repo's grant, the one Restate read), or a review's open threads or changes requested; else None."""
    if s.get("base") != d.get("base"):
        return f"its PR's base is {s.get('base') or 'none'}, not {d.get('base') or 'none'}, " + \
            ("as Restate read it" if d.get("standing_repo") else "which the human approved")
    if {"review-threads", "changes-requested"} & set(s.get("flags") or []) or s.get("review") == "CHANGES_REQUESTED":
        return "a review opened threads or requested changes"
    return None


def judge(ledger, t, after, d, s, objects, events):
    """(lapse, wait, merge or unreviewed, why, the conflicts resolved) for task t's standing approval d at its PR's
    last read s, t's ledger events read; Wait when a read failed. A repo's grant (d's standing_repo, its pr and base
    the task's PR's) has no head of its own: the human's reject at s's head waits, and Codex's review stands in for
    the head (reviewed), read last, once all else passes."""
    f, sha, repo = t["fields"], s["sha"], d.get("standing_repo")
    flags = s.get("flags") or []
    if d.get("pr") != f["pr"]:
        return "lapse", f"the human approved {d.get('pr') or 'no PR'}, not this one", []
    raw = board.raw_last(objects, f["pr"])
    stale = prstate.stale(raw, time.time())
    if stale:
        # When it was read, not how long ago: the note of a wait changes only with what it waits on.
        return "wait", f"its PR read is stale ({stale if stale == 'never read' else 'read at ' + raw['read_at']})", []
    if s.get("state") == "CLOSED":
        return "lapse", "its PR was closed", []
    if review_queue.held(f, sha):
        return "lapse", f"its chief sent it back at {sha[:7]} (held)", []
    if repo and "reject" in review_queue.verdicts(t["id"], sha, None, events):
        return "wait", f"the human sent it back at {sha[:7]}", []
    objected = objection(d, s)
    if objected:
        return "lapse", objected, []
    verdict, why, resolved = (None, "", []) if repo else commits(f.get("worktree") or "", s, d["sha"])
    if verdict:
        return verdict, why, []
    got = verified(ledger, t, sha)
    if got:
        return (*got, [])
    if after != "-":
        return "wait", f"after {after}, whose PR has not merged", []
    if s.get("mergeable") != "MERGEABLE":
        return "wait", f"GitHub reads it {s.get('mergeable') or 'UNKNOWN'}", []
    if not s.get("ready"):
        return "wait", f"not ready: checks {s['checks']['rollup']}, review {s.get('review') or 'NONE'}" \
            + (f", {'+'.join(flags)}" if flags else ""), []
    if repo:
        return (*reviewed(f.get("worktree") or "", s, f["pr"]), [])
    return "merge", f"verified at {sha[:7]}", resolved


def recheck(env, t, after, d, s, objects):
    """None when task t (its held and pr fields, its after), the live approval d that covers it and its PR on GitHub
    (open, ready, at s["sha"]), read again right before the merge, are as judge read them, and for a repo's grant the
    human has not sent it back at that head and Codex's review still passes (reviewed); why it lapses when GitHub
    reads an objection to d (objection), a repo's grant's included; else Wait."""
    found = effects.read_board(env)
    if found is None:
        raise Wait("not merged: the ledger read failed")
    rows = effects.open_rows(found, board.reads(objects, found["tasks"]))
    now = next(((x, a) for x, a, _, _ in rows if x.get("id") == t["id"]), None)
    kept = lambda x: [(x.get("fields") or {}).get(k) for k in ("held", "pr")]
    if now is None or kept(now[0]) != kept(t) or now[1] != after:
        raise Wait("not merged: its task changed since it was judged")
    events = review_queue.history(t["id"], env)
    if events is None:
        raise Wait("not merged: its task's history could not be read")
    if (review_queue.covering(found, t, events, Path(env["LEDGER_DIR"]).name) or {}).get("seq") != d["seq"]:
        raise Wait("not merged: its standing approval changed since it was judged")
    if d.get("standing_repo") and "reject" in review_queue.verdicts(t["id"], s["sha"], None, events):
        raise Wait(f"not merged: the human sent it back at {s['sha'][:7]}")
    url = t["fields"]["pr"]
    # Read whole, unlike the poller's read, which keeps the rest of an answer with a GraphQL error (on its review
    # threads, say).
    try:
        live = prstate.derive(pull(url, PR, "not merged: GitHub could not be read"))
    except (KeyError, TypeError, AttributeError, ValueError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    # A PR with no checks reads ready as the poller reads it: from when Restate first read this head with none.
    prstate.no_checks(live, board.last(objects, url) or {}, time.time())
    objected = objection(d, live)
    if objected:
        return objected
    if (live["sha"], live["state"], live["ready"]) != (s["sha"], "OPEN", True):
        raise Wait(f"not merged: GitHub reads it {live['state']} at {live['sha'][:7]}, "
                   f"{'ready' if live['ready'] else 'not ready'}"
                   + (f" ({'+'.join(live['flags'])})" if live["flags"] else ""))
    if d.get("standing_repo"):
        verdict, why = reviewed(t["fields"].get("worktree") or "", s, url)
        if verdict != "merge":
            raise Wait(f"not merged: {why}")


def lines_of(resolved):
    return ", ".join(f"{path} (+{added} -{deleted})" for path, added, deleted in resolved)


def asked(events, key):
    """Whether a task's events hold an ask keyed key, or the note of a task-less one (ASKED), answered or not."""
    return any(e.get("kind") == "ask" and e.get("key") == key or
               e.get("kind") == "say" and e.get("text") == f"{ASKED}{key}" for e in events)


def note(env, t, d, sha, why, events, ask=None):
    """Note on task t what approval d waits on at head sha (standing-waits:<approval_key>@<sha7>: why), what cos queue
    shows, unless its latest such note among events says so already; with ask, ask the human that first, once per
    head: task-less, so the human's answer reaches the chief as every merge-verified ask's does, keyed by the note's
    head and marked on t (ASKED) for asked; note nothing unless the ask is in, so the next run asks again. An error
    line, else None."""
    head = f"{review_queue.WAITS}{review_queue.approval_key(t, d)}@"
    text = f"{head}{sha[:7]}: {why}"
    if review_queue.noted(events, head) == text:
        return None
    key = f"{head}{sha[:7]}"
    if ask and not asked(events, key):
        if effects.ask("-", ask, "human", key, env) is None:
            return None  # effects.ask printed why
        ok, _, err = run("ledger", "say", t["id"], f"{ASKED}{key}", "--as", ACTOR, env=env)
        if not ok:
            return f"ledger say failed: {err.strip()}"
    ok, _, err = run("ledger", "say", t["id"], text, "--as", ACTOR, env=env)
    return None if ok else f"ledger say failed: {err.strip()}"


def tell(ledger, env, t, text, key):
    """Give text to task t's lead: an inbox item keyed key, sent to its session as cos decide sends one."""
    n = effects.ask(t["id"], text, t.get("lead") or t["id"], key, env)
    if n is not None:
        with review_queue.in_ledger(ledger):
            review_queue.deliver(ledger, n, t, text, effects.live_workers())


def act(ledger, env, t, d, s, verdict, why, resolved):
    """Lapse or merge task t's standing approval d at s, or merge it on its ledger's grant d for its repo; the line
    saying what it did."""
    url, head, sha, seq, repo = t["fields"]["pr"], d["sha"][:7], s["sha"][:7], d["seq"], d.get("standing_repo")
    if verdict == "lapse":
        # The human is told first, the note that ends the approval written next: a failed ask (effects.ask's stderr
        # line) leaves it live, so the next run asks again (the ask's key reuses an item still open).
        key = f"{review_queue.LAPSED}{seq}"
        if effects.ask("-", f"{url}: your merge-when-verified approval at {head} lapsed at {sha}: {why}; it is back "
                            "in cos queue", "human", key, env) is None:
            raise Wait("ledger ask failed, so nothing lapsed: the next run asks again")
        ok, _, err = run("ledger", "say", t["id"], f"{key}: {why}", "--as", ACTOR, env=env)
        if not ok:
            raise Wait("ledger say failed, so nothing lapsed: the next run tries again", err.strip())
        return f"lapsed {url} at {sha}: {why}"
    merged, method = review_queue.merge({"pr": url, "sha": s["sha"]})
    if not merged:
        raise Wait("not merged: the merge failed", method)
    key = f"{review_queue.MERGED}{review_queue.approval_key(t, d)}"
    done = f"cos merge-verified merged {url} at {sha} ({method}) on"
    basis = (f"standing approval for {repo}" if repo else f"approval at {head}") \
        + (f"; conflicts resolved: {lines_of(resolved)}" if resolved else "")
    text = f"{done} the human's {basis}"
    ok, _, err = run("ledger", "say", t["id"], f"{key}: {text}", "--as", ACTOR, env=env)
    tell(ledger, env, t, text, f"{key}:lead")
    effects.ask("-", f"{done} your {basis}" if repo else text, "human", key, env)
    return f"merged {url} at {sha} ({method})" + ("" if ok else f"; ledger say failed: {err.strip()}")


def covers(wt, base, c, head):
    """cos merge-verified --covers: 0 when c covers head (walk, clean), printing nothing; else 1, or 2 when git fails,
    with one stderr line."""
    try:
        if not Path(wt).is_dir():
            raise Wait(f"no worktree {wt}")
        sha = git(wt, "rev-parse", "--verify", f"{head}^{{commit}}")[1].strip()
        verdict, why, _ = walk(wt, base, c, sha, clean=True)
    except Wait as exc:
        print(f"cos merge-verified --covers: {exc}", file=sys.stderr)
        return 2
    if verdict:
        print(f"cos merge-verified --covers: {c[:7]} does not cover {sha[:7]}: {why}", file=sys.stderr)
        return 1
    return 0


def main(argv):
    p = argparse.ArgumentParser(prog="cos merge-verified", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--auto", action="store_true", help="print only what it did (cos serve)")
    p.add_argument("--dry-run", action="store_true", help="print each verdict; write and merge nothing; anyone may run it")
    p.add_argument("--covers", nargs=4, metavar=("WORKTREE", "BASE", "C", "HEAD"),
                   help="exit 0 when commit C covers HEAD in WORKTREE's repo (HEAD is C, or adds to it along its "
                        "first-parent line only clean merges of BASE), 1 when not, 2 when git fails; git alone")
    a = p.parse_args(argv)
    if a.covers:
        if a.auto or a.dry_run:
            p.error("--covers takes neither --auto nor --dry-run")
        return covers(*a.covers)
    # cos serve's --auto run has no terminal; every other check holds for it too.
    why = None if a.dry_run else human.not_human(terminal=not a.auto)
    if why:
        print(f"cos merge-verified: only cos serve or the human runs it, and {why}; nothing merged", file=sys.stderr)
        return 3
    try:
        objects = board.read()
    except ingress.Error as exc:
        print(f"cos merge-verified: restate unreachable, nothing merged: {exc}", file=sys.stderr)
        return 1
    code = 0
    for ledger in effects.ledgers()[1]:
        env, name = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
        found = effects.read_board(env)
        if found is None:
            print(f"cos merge-verified: {name}: ledger read failed", file=sys.stderr)
            code = 1
            continue
        prs = board.reads(objects, found["tasks"])
        for t, after, _, _ in effects.open_rows(found, prs):
            s = review_queue.matched(prs.get(t["id"]), (t.get("fields") or {}).get("pr"))
            if s.get("state") not in ("OPEN", "CLOSED"):
                continue
            url = t["fields"]["pr"]
            where = f"{name} {t['id']} {url}"
            events = review_queue.history(t["id"], env)
            if events is None:
                # Unread is not empty: an approval in it may rule out the one the board alone shows.
                print(f"cos merge-verified: {where}: wait: its task's history could not be read", file=sys.stderr)
                continue
            d = review_queue.covering(found, t, events, name)
            if d is None or review_queue.noted(events, f"{review_queue.MERGED}{review_queue.approval_key(t, d)}:"):
                continue
            repo = d.get("standing_repo")
            if repo:
                # A grant ends on nothing: a closed PR has nothing to merge, and the base is the one Restate read.
                if s["state"] != "OPEN":
                    continue
                d = dict(d, pr=url, base=s.get("base"))
            told = None
            try:
                verdict, why, resolved = judge(ledger, t, after, d, s, objects, events)
                if verdict == "unreviewed":
                    verdict, key = "wait", f"codex-unreviewed:{t['id']}:#{s['number']}:{s['sha'][:7]}"
                    if not a.dry_run and not asked(events, key):
                        tell(ledger, env, t, f"cos merge-verified merges {url} on the human's standing approval for "
                                             f"{repo} once Codex's review of its head is clean, but {why}: comment "
                                             '"@codex review" on your PR, then end your turn', key)
                        print(f"{where}: asked its lead for a Codex review of {s['sha'][:7]}")
                if verdict == "merge" and not a.dry_run:
                    objected = recheck(env, t, after, d, s, objects)
                    if objected:
                        verdict, why, resolved = "lapse", objected, []
                if repo and verdict == "lapse":
                    # A grant has nothing to end: it waits, and the human is told what would have lapsed one.
                    verdict, told = "wait", (f"{url}: your standing approval for {repo} waits at {s['sha'][:7]}: "
                                             f"{why}; cos queue lists it as merging when verified until that changes")
                if a.dry_run or verdict == "wait":
                    if not a.auto or a.dry_run:
                        print(f"{where}: {verdict}: {why}" + (f"; conflicts resolved: {lines_of(resolved)}"
                                                              if resolved else ""))
                else:
                    print(f"{where}: {act(ledger, env, t, d, s, verdict, why, resolved)}")
                    continue
            except Wait as exc:
                print(f"cos merge-verified: {where}: wait: {exc}", file=sys.stderr)
                why = exc.why
            failed = None if a.dry_run else note(env, t, d, s["sha"], why, events, told)
            if failed:
                print(f"cos merge-verified: {where}: {failed}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
