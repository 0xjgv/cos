#!/usr/bin/env python3
"""cos merge-verified: merge each PR the human approved to merge when verified, at a later head once it is verified,
with no further question; or end that approval and tell the human why.

usage: cos merge-verified [--auto] [--dry-run]

A standing approval is the human's `ledger decide <task> approve --kind ready --sha H --standing` (cos decide
--standing, cos queue --serve's Merge when verified, the chief's question): the task's latest decision event with
standing true, live while the task is open, its PR reads open, and no standing-lapsed:<seq> note on the task (ledger
say) ends it. cos queue hides the task's PR while it is live. For each ledger and each open task with a live one, at
the head H' Restate last read on its PR (PR.last), after `git fetch origin pull/<n>/head <base>` in the task's
worktree:
  lapse  H not in H', a commit of the lead's own in H..H' (git rev-list --no-merges H..H' ^origin/<base>), a merge
         there whose tree differs from git merge-tree's of its parents outside the paths that conflict, the check log
         at H' failed, cos evidence failing at H', held= at H', open review threads or changes requested, the PR
         closed
  wait   the PR read stale or behind the fetched head, after= on a task whose PR has not merged, GitHub CONFLICTING
         or UNKNOWN, checks pending or failed, the review not done, the check log or the evidence not written at H'
         yet, a git, gh or ledger call that failed (one stderr line)
  merge  none of these, the PR ready: cos decide's merge at H' (--match-head-commit H'), then a standing-merged:<seq>
         note on the task, an item for its lead (sent to its session as cos decide sends one) and one for the human,
         each naming H, H', the method and the paths whose conflicts a merge resolved, with their lines changed from the PR's side
A lapse wins over a wait, but for a stale read, a head past it or a check log not yet written. A lapse asks the human (key standing-lapsed:<seq>), then writes its note; the PR returns to
cos queue. Evidence and the check log are read, never rerun. Bare, it acts and prints each verdict; --auto (cos serve
on the orchestrator, each minute, unless machine.json's auto_merge is off) prints only what it did; --dry-run prints
each verdict and writes and merges nothing. It refuses inside an agent (an agent marker set, human.py).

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
MERGED = "standing-merged:"
ACTOR = "merge-verified"
PASSED = re.compile(r"# exit: 0 wall_seconds: [0-9]+")
# cos evidence's lines for a read that failed, not for evidence that fails: the next run reads again.
UNREAD = re.compile(r": gh pr view \S+ failed$|: stale: evidence at ", re.M)


class Wait(Exception):
    """A git, gh or ledger call that failed: the task waits for the next run."""


def git(wt, *args, codes=(0,), timeout=effects.GIT_S):
    """(git's exit code, its stdout) in the worktree wt; Wait for an exit code not in codes."""
    try:
        done = subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                              env=dict(os.environ, GIT_TERMINAL_PROMPT="0"), timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Wait(f"git {args[0]} failed: {exc}") from None
    if done.returncode not in codes:
        raise Wait(f"git {args[0]} failed: {' '.join(done.stderr.split())[-300:] or f'exit {done.returncode}'}")
    return done.returncode, done.stdout


def commits(wt, s, head):
    """(lapse, wait or None, why; [(path, added, deleted)] of each conflict a merge of the PR's base resolved) for the
    commits since head at the PR's head s["sha"], fetched with its base into the worktree wt."""
    sha, base = s["sha"], s.get("base") or ""
    if not (wt and Path(wt).is_dir() and base):
        raise Wait(f"no worktree ({wt or 'none'}) or base ({base or 'none'}) to read its commits in")
    git(wt, "fetch", "--quiet", "origin", f"pull/{s['number']}/head", base, timeout=120)
    fetched = git(wt, "rev-parse", "FETCH_HEAD")[1].strip()
    if fetched != sha:
        return "wait", f"its PR's head is {fetched[:7]} now, past {sha[:7]}, its last read", []
    if git(wt, "merge-base", "--is-ancestor", head, sha, codes=(0, 1))[0]:
        return "lapse", f"{head[:7]}, the head approved, is not in {sha[:7]}: its branch was rewritten", []
    since = (f"{head}..{sha}", f"^refs/remotes/origin/{base}")
    own = git(wt, "rev-list", "--no-merges", *since)[1].split()
    if own:
        return "lapse", f"its lead committed {own[-1][:7]}" + (f" and {len(own) - 1} more" if len(own) > 1 else ""), []
    resolved = []
    for line in git(wt, "rev-list", "--merges", "--parents", *since)[1].splitlines():
        merge, *parents = line.split()
        if len(parents) != 2:
            return "lapse", f"merge {merge[:7]} has {len(parents)} parents", []
        tree, *conflicted = git(wt, "merge-tree", "--write-tree", "--name-only", "--no-messages", "-z", *parents,
                                codes=(0, 1))[1].split("\0")
        changed = set(git(wt, "diff", "--name-only", "--no-renames", "-z", tree, merge)[1].split("\0")) - {""}
        evil = sorted(changed - set(conflicted))
        if evil:
            return "lapse", f"merge {merge[:7]} changes {evil[0]}, which merging its parents does not", []
        if changed:
            stat = git(wt, "diff", "--numstat", "--no-renames", "-z", parents[0], merge, "--", *sorted(changed))[1]
            for row in filter(None, stat.split("\0")):
                added, deleted, path = row.split("\t", 2)
                resolved.append((path, added, deleted))
    return None, "", resolved


def verified(ledger, t, sha):
    """None when the task's check log (for its check field, if any) and its evidence pass at sha, else (lapse or
    wait, why); Wait when cos evidence could not read the PR."""
    f = t["fields"]
    wt = f.get("worktree") or ""
    if f.get("check"):
        log = Path(wt) / ".cos" / "check" / f"{sha}.log"
        try:
            last = log.read_text().splitlines()[-1]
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
    ok, out, err = run(str(HERE / "cos-evidence"), t["id"], env=dict(os.environ, LEDGER_DIR=ledger), timeout=300)
    if ok:
        return None
    if UNREAD.search(err):
        raise Wait(f"cos evidence could not read the PR: {err.strip().splitlines()[-1]}")
    return "lapse", f"cos evidence fails at {sha[:7]}: {(err.strip().splitlines() or ['no output'])[0]}"


def judge(ledger, t, after, d, s, objects):
    """(lapse, wait or merge, why, the conflicts resolved) for task t's standing approval d at its PR's last read s;
    Wait when a read failed."""
    f, head, sha = t["fields"], d["sha"], s["sha"]
    flags = s.get("flags") or []
    stale = prstate.stale(board.raw_last(objects, f["pr"]), time.time())
    if stale:
        return "wait", f"its PR read is stale ({stale})", []
    if s.get("state") == "CLOSED":
        return "lapse", "its PR was closed", []
    if review_queue.held(f, sha):
        return "lapse", f"its chief sent it back at {sha[:7]} (held)", []
    if {"review-threads", "changes-requested"} & set(flags) or s.get("review") == "CHANGES_REQUESTED":
        return "lapse", "a review opened threads or requested changes", []
    verdict, why, resolved = commits(f.get("worktree") or "", s, head)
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
    return "merge", f"verified at {sha[:7]}", resolved


def lines_of(resolved):
    return ", ".join(f"{path} (+{added} -{deleted})" for path, added, deleted in resolved)


def act(ledger, env, t, d, s, verdict, why, resolved):
    """Lapse or merge task t's standing approval d at s; the line saying what it did."""
    url, head, sha, seq = t["fields"]["pr"], d["sha"][:7], s["sha"][:7], d["seq"]
    if verdict == "lapse":
        if effects.ask("-", f"{url}: your merge-when-verified approval at {head} lapsed at {sha}: {why}; it is back "
                            "in cos queue", "human", f"{review_queue.LAPSED}{seq}", env) is None:
            raise Wait("ledger ask failed, so nothing lapsed: the next run tries again")
        ok, _, err = run("ledger", "say", t["id"], f"{review_queue.LAPSED}{seq}: {why}", "--as", ACTOR, env=env)
        if not ok:
            raise Wait(f"ledger say failed, so the next run lapses it again: {err.strip()}")
        return f"lapsed {url} at {sha}: {why}"
    merged, method = review_queue.merge({"pr": url, "sha": s["sha"]})
    if not merged:
        raise Wait(f"{url} was not merged at {sha}: {method}")
    text = (f"cos merge-verified merged {url} at {sha} ({method}) on the human's approval at {head}"
            + (f"; conflicts resolved: {lines_of(resolved)}" if resolved else ""))
    ok, _, err = run("ledger", "say", t["id"], f"{MERGED}{seq}: {text}", "--as", ACTOR, env=env)
    lead = t.get("lead") or t["id"]
    n = effects.ask(t["id"], text, lead, f"{MERGED}{seq}:lead", env)
    if n is not None:
        with review_queue.in_ledger(ledger):
            review_queue.deliver(ledger, n, t, text, effects.live_workers())
    effects.ask("-", text, "human", f"{MERGED}{seq}", env)
    return f"merged {url} at {sha} ({method})" + ("" if ok else f"; ledger say failed: {err.strip()}")


def main(argv):
    p = argparse.ArgumentParser(prog="cos merge-verified", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--auto", action="store_true", help="print only what it did (cos serve)")
    p.add_argument("--dry-run", action="store_true", help="print each verdict; write and merge nothing")
    a = p.parse_args(argv)
    marked = next((f"{key} is set ({who})" for key, who in human.MARKERS if os.environ.get(key)), None)
    if marked:
        print(f"cos merge-verified: only cos serve or the human runs it, and {marked}; nothing merged", file=sys.stderr)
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
            events = review_queue.history(t["id"], env)
            d = review_queue.live_standing(events)
            if d is None or any(e.get("kind") == "say" and str(e.get("text")).startswith(f"{MERGED}{d['seq']}:")
                                for e in events):
                continue
            where = f"{name} {t['id']} {t['fields']['pr']}"
            try:
                verdict, why, resolved = judge(ledger, t, after, d, s, objects)
                if a.dry_run or verdict == "wait":
                    if not a.auto or a.dry_run:
                        print(f"{where}: {verdict}: {why}" + (f"; conflicts resolved: {lines_of(resolved)}"
                                                              if resolved else ""))
                    continue
                print(f"{where}: {act(ledger, env, t, d, s, verdict, why, resolved)}")
            except Wait as exc:
                print(f"cos merge-verified: {where}: wait: {exc}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
