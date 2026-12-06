#!/usr/bin/env python3
"""cos merge-verified: merge each PR the human approved to merge when verified, at a later head once it is verified,
with no further question; or end that approval and tell the human why.

usage: cos merge-verified [--auto] [--dry-run]

An approval is the human's `ledger decide <task> approve --kind ready --sha H --pr <url> --base <branch> --standing`
(cos decide --standing <id>@<whole head>, cos queue --serve's Merge when verified, the asker's question, each binding
the PR, base and head the human saw) on a PR whose URL is exactly https://github.com/<owner>/<repo>/pull/<n>
(human.pr_ref; any other is never judged) and whose repo is on the merge list in the state root its ledger is found
under (machine.json's merge_repos beside the ledger's path as named, never a symlink's target, human.merge_repos,
which never admits a Corgea repo; the ledger refuses one off it): the task's latest decision event with standing
true, live while its repo stays listed, the task is open and its PR reads open, until a standing-lapsed:<seq> note on
the task (ledger say), its merge's standing-merged:<seq> note or the human's later reject of the PR's ready or stalled
item (one naming another PR by human.pr_id aside) ends it. cos queue lists the task's PR as merging when verified
while it is live. For each ledger and each open task with a live one, at the head H' Restate last read on its PR
(PR.last), after fetching its head (pull/<n>/head) and base branch from GitHub's own repo
(https://github.com/<owner>/<repo>.git, never the lead's origin) into the verifier's own bare repo
(<state root>/.verify/<owner>/<repo>.git, as refs/cos/verify/<n>/head and base), B the base branch's tip it fetched:
  lapse  the task's pr not the PR approved (by human.pr_id: owner and repo in any case), its base not the one approved,
         H' not keeping the approval at H (survives), what H' lands on B holding an empty directory anywhere (git's
         squash drops one, and whether GitHub's keeps it is unverified), no check field, cos verify's record at H'
         failed or of another command than that field (verify.judge), cos evidence --strict H' <url> B failing,
         which passes only on evidence at the whole of H' (a SHA short of it, of any length, fails) and a reviewer's
         answer (its independent review) at exactly that head and PR, or at an earlier head H' keeps against B, never
         the chief's review_waived, held= at H', open review threads or changes requested, the PR closed
  wait   the PR read stale or behind the fetched head, git's merge of H' with B conflicting (nothing lands until the
         lead merges B), after= on an open task whose PR has not merged or that names no task (- among them; one
         resolution, effects.open_rows', for the merger, cos queue and the chief), GitHub CONFLICTING or UNKNOWN,
         checks pending or failed, the review not done, cos verify's record at H' not written yet (or its run in
         progress), as read here or by cos evidence when its verify line alone fails, or the evidence not written
         there yet, cos evidence reading another head or PR, a git, gh or ledger call that failed (one stderr line;
         cos evidence's included), a fault of its own judging the task (an error it did not expect: one stderr line
         naming it, and the run exits 1), which waits that task alone, so the sweep goes on to the next
  merge  none of these, the PR ready, and, read again right before it in this order, GitHub (the PR open, ready and at
         H', in the repo approved, its base the one approved with its tip at B, a PR with no checks ready from
         Restate's no_checks_since at H' as the poller reads it, no merge queue on its base and neither GitHub's
         merge queue nor auto-merge holding the PR, a squash merge allowed, its review threads resolved on every
         page, read a page at a time while each page's cursor is new and at most THREAD_PAGES of them; a failed gh
         call or an answer with errors waits), cos verify's record at H' (passing, of the check field judged), cos
         evidence --strict H' <url> B, run here alone when nothing else waits (with a wait it runs in the judgment,
         so a lapse wins; and here the two are judged before GitHub's readiness once GitHub reads H' and B, so their
         lapse wins over GitHub's wait), then the ledger last: its board, for the task's after as resolved, then the
         task's fields and history from one read (ledger show: the task open, its held, pr, after, worktree,
         evidence, check, model, harness, review_waived, mode and lead_conversation fields and its live approval,
         its repo still listed, as judged): nothing is read between that and cos decide's merge at H' by squash
         (--squash --match-head-commit H'). A change waits,
         but for another repo (a moved one), the PR closed or merged (one that reopens before Restate reads it
         closed lapses all the same), another base, an open review thread or changes requested, more review
         thread pages than it reads, a merge queue or auto-merge, a repo that allows no squash merge (a merge commit
         lands H''s merges of B as history, and a rebase replays its commits, so either can land other than git's
         merge of H' with B, which a squash lands alone), or cos verify's record at H' now failed or of another
         command, or cos evidence failing, which lapse. Then, once GitHub reads the PR merged at H', a
         standing-merged:<seq> note on the task, an item for its lead (sent to its session as cos decide sends one)
         and one for the human, each naming H, H' and the method.
After the merge exits 0 GitHub is read once: a PR not merged at H' (its merge queue took it, say) lapses the approval
at once, saying "GitHub queued #<n> to merge at <H' sha7>; watch it or dequeue it": no run waits on it or submits it
again.
A lapse wins over a wait, but for a stale read, a head past it, a merge of H' with B that conflicts or a cos verify
record not yet written. A lapse first writes its standing-lapsed:<seq>: why note, which ends the approval whatever
fails next (a failed write lapses nothing: the next run tries again), then asks the human, naming the approval's PR (key
standing-lapsed:<seq>), and notes standing-told:<seq>: once asked; a run that finds a lapse note with no told note asks
again, so a failed ask is retried and never merges, from the ledger alone, with no read of the PR or Restate down
(which judges nothing and exits 1). The PR returns to cos queue to decide, its row saying why until the human decides
that PR (human.pr_id; a decision of another PR on the task ends no lapse), read of it or not. A
wait notes what it waits on, standing-waits:<seq>@<H' sha7>: why (a failed call's why without its own words, which
change from run to run), only when that differs from the latest such note; cos queue and cos board show it. Evidence
and cos verify's record are read, never rerun.

H' keeps the approval at H by covers.py's rule (survives), judged in the verifier's own bare repo, which holds
only what it fetched from GitHub, which git hashed as it came. cos evidence takes a review at an earlier head by the
same rule.

Bare, it acts and
prints each verdict; --auto (cos serve on the orchestrator, each minute, unless machine.json's auto_merge is off)
prints only what it did; --dry-run reads all a bare run reads, the reads right before the merge included, prints each
verdict and writes and merges nothing (no note, no ask), so anyone may run it (it still fetches each PR into the
verifier's repo, and runs cos evidence). Bare or --auto, it refuses unless the human runs it (human.py's check: no
agent marker, no agent CLI above it, a terminal); --auto, which cos serve runs with no terminal, skips the terminal
alone.

Open risk: GitHub's merge takes no base precondition, so a base branch that moves or is retargeted between the read
right before the merge and the merge itself lands on a base this run did not judge.

Runs under the system python3 (3.9); stdlib only.
"""
import argparse
import json
import os
import re
import shlex
import sys
import time
from pathlib import Path

import board
import effects
import human
import ingress
import prstate
import review_queue
import verify
from covers import EMPTY_TREE, Wait, git, landing, survives, verifier
from effects import run

HERE = Path(__file__).resolve().parent
ACTOR = "merge-verified"
# Its note that the human was asked about a lapse: standing-told:<seq>: (a lapse note with none is asked again).
TOLD = "standing-told:"
# cos evidence's lines for a read that failed, not for evidence that fails: the next run reads again. It judges only a
# task the merger's own ledger read found open, so its "no open task" is a ledger read that failed too; "could not
# judge" is git failing on a review at an earlier head (--covers' exit 2).
UNREAD = re.compile(r": gh pr view \S+ failed$|: stale: evidence at |: no open task$|: independent review: could not "
                    r"judge ", re.M)
# cos evidence --strict's line for a head or PR other than the one it was asked to judge: GitHub's head moved, or the
# task names another PR, since this run judged them.
MOVED = re.compile(r"^cos-evidence: \S+: (?:head|pr): .*$", re.M)
# cos evidence's verify line for a record not written yet or a run in progress (verify.judge's NO_RECORD, RUNNING).
PENDING = re.compile(rf"cos-evidence: \S+: verify: ({verify.NO_RECORD}|{verify.RUNNING}); run cos verify")
# The PR as the poller reads it, read again right before the merge and after it, with its repo's merge method and
# whether it allows a squash merge, its base's merge queue and tip ($b, $q), whether GitHub's merge queue or auto-merge
# holds it, and where more review threads follow the page it reads: the same field as the fragment's, so the same
# page.
PR = ("query($o:String!,$r:String!,$n:Int!,$b:String!,$q:String!){repository(owner:$o,name:$r){"
      "viewerDefaultMergeMethod squashMergeAllowed mergeQueue(branch:$b){id} ref(qualifiedName:$q){target{oid}} "
      "pullRequest(number:$n){...pr isInMergeQueue autoMergeRequest{enabledAt} "
      "reviewThreads(first:100){pageInfo{hasNextPage endCursor}}}}}\n" + prstate.FRAGMENT)
# The PR's review threads after cursor $c, a page at a time, THREAD_PAGES at most after the first.
THREADS = ("query($o:String!,$r:String!,$n:Int!,$c:String!){repository(owner:$o,name:$r){pullRequest(number:$n){"
           "reviewThreads(first:100,after:$c){pageInfo{hasNextPage endCursor} nodes{isResolved}}}}}")
THREAD_PAGES = 10
OPENED = "a review opened threads or requested changes"
# The one merge method cos uses: a squash lands one commit, git's merge of H' with the base, where a merge commit lands
# the PR's merges of its base as history and a rebase replays its commits.
SQUASH = "squash"


def fetch(v, ref, *refspecs):
    """Fetch refspecs into the verifier's repo v from GitHub's own repo of ref, the PR's (owner, repo, number):
    https://github.com/<owner>/<repo>.git (COS_GITHUB_URL in place of https://github.com, the tests' local repos),
    as the owner's gh account (cos-gh's git credential), with this process's environment but no git variable, no system
    or global config and no hooks."""
    o, r, _ = ref
    helper = " ".join(shlex.quote(x) for x in (str(HERE / "cos-gh"), f"https://github.com/{o}/{r}", "auth",
                                                "git-credential"))
    env = {k: x for k, x in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_DIR=v["GIT_DIR"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0",
               GIT_CONFIG_COUNT="2", GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull,
               GIT_CONFIG_KEY_1="credential.helper", GIT_CONFIG_VALUE_1=f"!{helper}")
    git(env, "fetch", "--quiet", "--no-tags", "--no-write-fetch-head",
        f"{os.environ.get('COS_GITHUB_URL') or 'https://github.com'}/{o}/{r}.git", *refspecs, timeout=120)


def store(ledger, url):
    """The verifier's own bare repo of PR url's repo, beside the ledger directory ledger: what it fetched from GitHub
    alone, <state root>/.verify/<owner>/<repo>.git."""
    o, r, _ = human.pr_ref(url)
    return Path(ledger).parent / ".verify" / o.lower() / f"{r.lower()}.git"


def commits(ledger, url, s, head):
    """(lapse, wait or None, why, the base branch's tip it judged against) for whether the PR's head s["sha"], fetched
    with its base branch s["base"] from GitHub into the verifier's own repo beside the ledger
    (<state root>/.verify/<owner>/<repo>.git, refs/cos/verify/<n>/head and base), keeps the approval at head
    (survives) against that branch's tip as fetched: what GitHub's merge lands on; a lapse too when what it lands
    there holds an empty directory, which a squash may drop. Wait when git fails."""
    ref, sha, base = human.pr_ref(url), s["sha"], s["base"]
    to = f"refs/cos/verify/{ref[2]}"
    with verifier(store(ledger, url)) as v:
        fetch(v, ref, f"+refs/pull/{ref[2]}/head:{to}/head", f"+refs/heads/{base}:{to}/base")
        fetched, tip = git(v, "rev-parse", f"{to}/head", f"{to}/base")[1].split()
        if fetched != sha:
            return "wait", f"its PR's head is {fetched[:7]} now, past {sha[:7]}, its last read", tip
        why = survives(v, tip, head, sha, base)
        # What lands is git's merge (survives), but git's squash of it drops an empty directory, and whether GitHub's
        # keeps one is unverified: the empty tree's id anywhere under it.
        if not why and EMPTY_TREE in git(v, "ls-tree", "-r", "-t", "-z", "--object-only",
                                         landing(v, sha, tip, base))[1].split("\0"):
            why = "an empty directory may not survive the squash; merge it yourself"
    return ("lapse", why, tip) if why else (None, "", tip)


def checked(sha, cmd):
    """None when cos verify's record at sha passed cmd, the task's check field (verify.judge); else (lapse or wait,
    why), waiting while no record is written or a run at sha is in progress."""
    why, _ = verify.judge(sha, cmd)
    if why in (verify.NO_RECORD, verify.RUNNING):
        return "wait", f"not verified at {sha[:7]} yet: {why}"
    return None if why is None else ("lapse", f"not verified at {sha[:7]}: {why}")


def verified(t, sha):
    """None when cos verify's record for the task's check field (checked) passes at sha and its evidence file is
    written at sha or a SHA short of it; else (lapse or wait, why). cos evidence judges the evidence itself in the read
    right before the merge (evidenced), and fails one short of sha."""
    f = t["fields"]
    wt = f.get("worktree") or ""
    if not f.get("check"):
        return "lapse", "no check configured, so nothing verifies it"
    if not (wt and Path(wt).is_dir()):
        raise Wait(f"no worktree ({wt or 'none'}) to read its evidence in")
    got = checked(sha, f["check"])
    if got:
        return got
    ev = f.get("evidence") or ""
    try:
        at = json.loads((Path(wt) / ev).read_text()).get("sha") if ev else ""
    except (OSError, ValueError, AttributeError):
        at = ""
    # A SHA short of sha, of any length, is no stale file to wait on: cos evidence --strict lapses it.
    if not (isinstance(at, str) and at and sha.startswith(at)):
        return "wait", f"no evidence at {sha[:7]} yet"
    return None


def evidenced(ledger, t, sha, tip):
    """None when cos evidence --strict passes task t at sha, which takes a reviewer's answer (its independent review)
    and never the chief's review_waived (the human, not cos, merges on a waiver), judges exactly sha and the task's
    PR, and a review at an earlier head against tip, the base's tip the merger fetched. Else (lapse, why); Wait when
    cos evidence could not read the PR, the task or the repo, or read another head or PR."""
    # A review at an earlier head is judged in the verifier's repo, from what it fetched from GitHub, not the lead's.
    url = t["fields"]["pr"]
    ok, _, err = run(str(HERE / "cos-evidence"), "--strict", sha, url, tip, t["id"],
                     env=dict(os.environ, LEDGER_DIR=ledger, COS_VERIFY_REPO=str(store(ledger, url))), timeout=300)
    if ok:
        return None
    moved = MOVED.search(err)
    if moved:
        raise Wait("cos evidence read another head or PR than the one judged", moved[0])
    if UNREAD.search(err):
        raise Wait("cos evidence could not read the PR, the task or the repo", err.strip().splitlines()[-1])
    # A record not written yet, or a run at sha since checked read it, and nothing else failing: waited on, as checked.
    pending = PENDING.fullmatch(err.strip())
    if pending:
        raise Wait(f"not verified at {sha[:7]} yet: {pending[1]}")
    return "lapse", f"cos evidence fails at {sha[:7]}: {(err.strip().splitlines() or ['no output'])[0]}"


def pull(url, query, why, *args):
    """The repository in GitHub's answer to the GraphQL query ($o, $r and $n the owner, repo and number of PR url,
    exactly https://github.com/<owner>/<repo>/pull/<n>; args more of gh api graphql's fields), its pullRequest a dict;
    Wait, with why first, when gh fails or the answer holds errors: either may come with partial data, and none of it
    is read."""
    o, r, n = human.pr_ref(url)
    ok, out, err = run(str(HERE / "cos-gh"), url, "api", "graphql", "-f", f"o={o}", "-f", f"r={r}", "-F", f"n={n}",
                       "-f", f"query={query}", *args, timeout=60)
    try:
        data = json.loads(out)
        repo = data["data"]["repository"]
        if ok and "errors" not in data and isinstance(repo.get("pullRequest"), dict):
            return repo
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise Wait(why, (err or out).strip()[-300:] or "no output")


def read_pr(url, base, why):
    """GitHub's repository answer to PR (pull), its base the branch base."""
    return pull(url, PR, why, "-f", f"b={base}", "-f", f"q=refs/heads/{base}")


def objection(d, s):
    """Why the PR read s, Restate's or GitHub's right before the merge, ends approval d: its base not the one
    approved, or a review's open threads or changes requested; else None."""
    if s.get("base") != d.get("base"):
        return f"its PR's base is {s.get('base') or 'none'}, not {d.get('base') or 'none'}, which the human approved"
    if {"review-threads", "changes-requested"} & set(s.get("flags") or []) or s.get("review") == "CHANGES_REQUESTED":
        return OPENED
    return None


def queued(url, sha):
    """Why a merge GitHub took but has not made (its merge queue's, or auto-merge's) ends the approval to merge PR url
    at head sha: the human, told, follows it from there."""
    return f"GitHub queued #{human.pr_ref(url)[2]} to merge at {sha[:7]}; watch it or dequeue it"


def threads(url, page):
    """OPENED when a review thread of PR url after its first page, whose pageInfo is page, is open, as one on the first
    page is; why the human checks them when more pages follow THREAD_PAGES of them; None once every page reads
    resolved. Wait when a page cannot be read, or when GitHub's pages do not advance (a cursor empty or given before):
    the sweep goes on to the next task."""
    seen = set()
    try:
        while page["hasNextPage"] is not False:
            cursor = page.get("endCursor")
            if not isinstance(cursor, str) or not cursor or cursor in seen:
                raise Wait("not merged: GitHub's review thread pages do not advance")
            if len(seen) == THREAD_PAGES:
                return "more review threads than cos reads; check them yourself"
            seen.add(cursor)
            got = pull(url, THREADS, "not merged: GitHub could not be read", "-f", f"c={cursor}")["pullRequest"]
            page = got["reviewThreads"]["pageInfo"]
            if not all(x.get("isResolved") for x in got["reviewThreads"]["nodes"]):
                return OPENED
    except (KeyError, TypeError, AttributeError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    return None


def judge(ledger, t, after, d, s, objects, known):
    """(lapse, wait or merge, why, the base branch's tip it was judged against or None) for task t's approval d at its
    PR's last read s, after what it waits for (effects.open_rows' after: an open task whose PR has not merged, or a
    name no task has, else None), known the ledger's task ids; Wait when a read failed. cos evidence judges the
    evidence here only when the rest waits (a lapse wins over a wait), else in the read right before the merge."""
    f, sha = t["fields"], s["sha"]
    flags = s.get("flags") or []
    if human.pr_id(d.get("pr")) != human.pr_id(f["pr"]):
        return "lapse", f"the human approved {d.get('pr') or 'no PR'}, not this one", None
    raw = board.raw_last(objects, f["pr"])
    stale = prstate.stale(raw, time.time())
    if stale:
        # When it was read, not how long ago: the note of a wait changes only with what it waits on.
        return "wait", f"its PR read is stale ({stale if stale == 'never read' else 'read at ' + raw['read_at']})", None
    if s.get("state") == "CLOSED":
        return "lapse", "its PR was closed", None
    if review_queue.held(f, sha):
        return "lapse", f"its chief sent it back at {sha[:7]} (held)", None
    objected = objection(d, s)
    if objected:
        return "lapse", objected, None
    verdict, why, tip = commits(ledger, f["pr"], s, d["sha"])
    if verdict:
        return verdict, why, tip
    got = verified(t, sha)
    if got:
        return (*got, tip)
    if after:
        waits = f"after {after}, {'whose PR has not merged' if after in known else 'which names no task'}"
    elif s.get("mergeable") != "MERGEABLE":
        waits = f"GitHub reads it {s.get('mergeable') or 'UNKNOWN'}"
    elif not s.get("ready"):
        waits = f"not ready: checks {s['checks']['rollup']}, review {s.get('review') or 'NONE'}" \
            + (f", {'+'.join(flags)}" if flags else "")
    else:
        return "merge", f"verified at {sha[:7]}", tip
    return (*(evidenced(ledger, t, sha, tip) or ("wait", waits)), tip)


def recheck(ledger, env, t, after, d, s, objects, tip):
    """None, to merge by squash, when, read again right before the merge, GitHub, cos verify's record, the evidence and
    then the ledger are as judge read them: GitHub's PR (in the repo approved, open, ready, at s["sha"], its base's tip
    at tip, no merge queue on its base, neither GitHub's merge queue nor auto-merge holding it, a squash merge allowed,
    every page of its review threads resolved), cos verify's record at s["sha"] for the check field judged (checked),
    cos evidence at s["sha"] (evidenced), both before GitHub's open state and readiness once GitHub reads s["sha"] and
    tip, then the ledger last, the task's fields and history from one read (t's after as the board resolves it, its
    open state, its held, pr, after, worktree, evidence, check, model, harness, review_waived, mode and
    lead_conversation fields, and the live approval d that covers it). (lapse, why) when GitHub names the PR in another
    repo, reads it closed or merged, reads an objection to d (objection), holds it to merge later (queued), merges its
    base through a merge queue or allows no squash merge, a later page holds an open review thread or more pages than
    it reads (threads), or cos verify's record or cos evidence now lapses it; else Wait."""
    f, url = t["fields"], t["fields"]["pr"]
    # Read whole, unlike the poller's read, which keeps the rest of an answer with a GraphQL error (on its review
    # threads, say).
    repo = read_pr(url, d["base"], "not merged: GitHub could not be read")
    pr = repo["pullRequest"]
    try:
        live, page = prstate.derive(pr), pr["reviewThreads"]["pageInfo"]
        method, at = str(repo["viewerDefaultMergeMethod"]).lower(), ((repo["ref"] or {}).get("target") or {})["oid"]
        squash = repo["squashMergeAllowed"]
    except (KeyError, TypeError, AttributeError, ValueError):
        raise Wait("not merged: GitHub's answer is not a PR as asked") from None
    # A PR with no checks reads ready as the poller reads it: from when Restate first read this head with none.
    prstate.no_checks(live, board.last(objects, url) or {}, time.time())
    # GitHub follows a moved repo's old name to its PR and names the repo it is in now, which the merge list and
    # Corgea's exclusion, judged on the task's URL, never saw.
    if review_queue.repo_of(live["url"]) != review_queue.repo_of(url):
        return "lapse", f"GitHub reads its PR as {live['url'] or 'no URL'}, in another repo than " \
                        f"{review_queue.repo_of(url)}, the one approved"
    # judge's closed-PR rule, here too: closed now lapses though the PR reopens before Restate reads it closed, and a
    # PR merged now was merged by another than this run.
    if live["state"] in ("CLOSED", "MERGED"):
        return "lapse", f"its PR was {live['state'].lower()}"
    objected = objection(d, live)
    if objected:
        return "lapse", objected
    # A merge GitHub will make later, which the human queued, or gh pr merge took on a run that died before its note.
    if pr.get("isInMergeQueue") or pr.get("autoMergeRequest"):
        return "lapse", queued(url, live["sha"])
    # cos never creates GitHub work that merges later, out of reach of a lapse.
    if repo.get("mergeQueue"):
        return "lapse", (f"its base {d['base']} merges through GitHub's merge queue, which cos never submits to; "
                         f"merge #{human.pr_ref(url)[2]} yourself")
    # A merge commit lands H''s merges of the base as history, and a rebase replays its commits: either can land other
    # than git's merge of H' with B judged here, which a squash lands alone.
    if squash is not True:
        method = "a merge commit" if method == "merge" else method
        return "lapse", f"the repo allows no squash merge, and cos merges by squash alone, never by {method}; merge " \
                        "it yourself"
    objected = threads(url, page)
    if objected:
        return "lapse", objected
    if at != tip:
        raise Wait(f"not merged: GitHub reads {d['base']} at {str(at)[:7] or 'none'}, not {tip[:7]}, which it was "
                   "judged against")
    unready = Wait(f"not merged: GitHub reads it {live['state']} at {live['sha'][:7]}, "
                   f"{'ready' if live['ready'] else 'not ready'}"
                   + (f" ({'+'.join(live['flags'])})" if live["flags"] else ""))
    if live["sha"] != s["sha"]:
        raise unready
    # At the head and base judged, a lapse wins over GitHub's readiness: cos verify's record and the evidence first.
    got = checked(s["sha"], f.get("check") or "")
    if got and got[0] == "wait":
        raise Wait(f"not merged: {got[1]}")
    if got:
        return got
    got = evidenced(ledger, t, s["sha"], tip)
    if got:
        return got
    if (live["state"], live["ready"]) != ("OPEN", True):
        raise unready
    # The ledger last, the task's fields and history from one read: nothing is read between it and the merge. The
    # board first, for what the task waits on, which other tasks' states give.
    found = effects.read_board(env)
    if found is None:
        raise Wait("not merged: the ledger read failed")
    gone = object()
    now = next((a for x, a, _, _ in effects.open_rows(found, board.reads(objects, found["tasks"]))
                if x.get("id") == t["id"]), gone)
    task = review_queue.show_task(t["id"], env)
    if task is None:
        raise Wait("not merged: its task's history could not be read")
    # Each field judge or cos evidence judged by: mode and lead_conversation pick the brief check's transcript.
    kept = lambda x: [(x.get("fields") or {}).get(k) for k in ("held", "pr", "after", "worktree", "evidence", "check",
                                                                 "model", "harness", "review_waived", "mode",
                                                                 "lead_conversation")]
    if now != after or task.get("state") in ("done", "dropped") or kept(task) != kept(t):
        raise Wait("not merged: its task changed since it was judged")
    if (review_queue.covering(ledger, task, task["history"]) or {}).get("seq") != d["seq"]:
        raise Wait("not merged: its standing approval changed since it was judged")
    return None


def note(env, t, d, sha, why, events):
    """Note on task t what approval d waits on at head sha (standing-waits:<seq>@<sha7>: why), what cos queue shows,
    unless its latest such note among events says so already. An error line, else None."""
    head = f"{review_queue.WAITS}{d['seq']}@"
    text = f"{head}{sha[:7]}: {why}"
    if review_queue.noted(events, head) == text:
        return None
    ok, _, err = run("ledger", "say", t["id"], text, "--as", ACTOR, env=env)
    return None if ok else f"ledger say failed: {err.strip()}"


def tell(ledger, env, t, text, key):
    """Give text to task t's lead: an inbox item keyed key, sent to its session as cos decide sends one."""
    n = effects.ask(t["id"], text, t.get("lead") or t["id"], key, env)
    if n is not None:
        with review_queue.in_ledger(ledger):
            review_queue.deliver(ledger, n, t, text, effects.live_workers())


def untold(events):
    """(the task's latest standing approval, why it lapsed) while its lapse is noted (standing-lapsed:<seq>:), the
    human has not decided its PR since (review_queue.lapsed), and no run has asked the human about it (no
    standing-told:<seq>:); else None."""
    why, d = review_queue.lapsed(events), review_queue.latest_standing(events)
    if why is None or review_queue.noted(events, f"{TOLD}{d['seq']}:"):
        return None
    return d, why


def told(env, t, d, why):
    """Ask the human about the lapse of approval d on task t, why, naming d's PR (key standing-lapsed:<seq>, reusing
    an item still open), then note standing-told:<seq>: on t so no later run asks again: the text asked, or None when
    the ask failed (effects.ask's stderr line), which the next run asks again (untold)."""
    text = (f"{d.get('pr') or t['fields']['pr']}: your merge-when-verified approval at {d['sha'][:7]} lapsed: {why}; "
            "it is back in cos queue")
    if effects.ask("-", text, "human", f"{review_queue.LAPSED}{d['seq']}", env) is None:
        return None
    ok, _, err = run("ledger", "say", t["id"], f"{TOLD}{d['seq']}: the human was asked", "--as", ACTOR, env=env)
    if not ok:
        print(f"cos merge-verified: {t['id']}: ledger say failed, so the next run asks again: {err.strip()}",
              file=sys.stderr)
    return text


def lapse(env, t, d, sha, why, durable=True):
    """End approval d on task t at head sha: its standing-lapsed:<seq>: why note first, so no run merges on d whatever
    fails next, then the human asked (told). A note that cannot be written ends nothing (Wait: the next run tries
    again), but after a merge GitHub took (durable False), when nothing waits and the human is asked anyway. The line
    saying what it did."""
    url = t["fields"]["pr"]
    ok, _, err = run("ledger", "say", t["id"], f"{review_queue.LAPSED}{d['seq']}: {why}", "--as", ACTOR, env=env)
    if not ok and durable:
        raise Wait("ledger say failed, so nothing lapsed: the next run tries again", err.strip())
    done = f"lapsed {url} at {sha[:7]}: {why}" + ("" if ok else f"; ledger say failed: {err.strip()}")
    return done + ("" if told(env, t, d, why) else "; the human is not told yet: the next run asks")


def landed(url, base, sha):
    """Whether GitHub reads PR url, its base the branch base, merged at head sha; None when the read fails."""
    try:
        pr = read_pr(url, base, "")["pullRequest"]
    except Wait:
        return None
    return pr.get("state") == "MERGED" and pr.get("headRefOid") == sha


def act(ledger, env, t, d, s, verdict, why):
    """Lapse or merge task t's approval d at s by squash, a merge recorded only once GitHub reads the PR merged at
    s["sha"]. A merge GitHub took but has not made (its merge queue's, say) lapses d at once, so no run waits on it or
    submits it again. The line saying what it did."""
    url, head, sha, seq, method = t["fields"]["pr"], d["sha"][:7], s["sha"][:7], d["seq"], SQUASH
    if verdict == "lapse":
        return lapse(env, t, d, s["sha"], why)
    merged, said = review_queue.merge({"pr": url, "sha": s["sha"]}, method)
    if not merged:
        raise Wait("not merged: the merge failed", said)
    # gh pr merge exits 0 too when the branch's merge queue takes the PR, which may merge it later or evict it.
    done = landed(url, d["base"], s["sha"])
    if not done:
        return lapse(env, t, d, s["sha"], queued(url, s["sha"]) if done is False else
                     f"gh pr merge took #{human.pr_ref(url)[2]} at {sha}, and GitHub could not be read after it; "
                     "watch it or dequeue it", durable=False)
    key = f"{review_queue.MERGED}{seq}"
    text = f"cos merge-verified merged {url} at {sha} ({method}) on the human's approval at {head}"
    ok, _, err = run("ledger", "say", t["id"], f"{key}: {text}", "--as", ACTOR, env=env)
    tell(ledger, env, t, text, f"{key}:lead")
    effects.ask("-", text, "human", key, env)
    return f"merged {url} at {sha} ({method})" + ("" if ok else f"; ledger say failed: {err.strip()}")


def main(argv):
    p = argparse.ArgumentParser(prog="cos merge-verified", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--auto", action="store_true", help="print only what it did (cos serve)")
    p.add_argument("--dry-run", action="store_true",
                   help="read all a run reads and print each verdict; write and merge nothing; anyone may run it")
    a = p.parse_args(argv)
    # cos serve's --auto run has no terminal; every other check holds for it too.
    why = None if a.dry_run else human.not_human(terminal=not a.auto)
    if why:
        print(f"cos merge-verified: only cos serve or the human runs it, and {why}; nothing merged", file=sys.stderr)
        return 3
    code = 0
    try:
        objects = board.read()
    except ingress.Error as exc:
        # Nothing is judged, but a lapse whose ask failed is asked again from the ledger alone.
        print(f"cos merge-verified: restate unreachable, nothing merged: {exc}", file=sys.stderr)
        objects, code = None, 1
    for ledger in effects.ledgers()[1]:
        env, name = dict(os.environ, LEDGER_DIR=ledger), Path(ledger).name
        found = effects.read_board(env)
        if found is None:
            print(f"cos merge-verified: {name}: ledger read failed", file=sys.stderr)
            code = 1
            continue
        prs, known = board.reads(objects or {}, found["tasks"]), {x.get("id") for x in found["tasks"]}
        for t, after, _, _ in effects.open_rows(found, prs):
            url = (t.get("fields") or {}).get("pr")
            if not human.pr_ref(url):
                continue
            s = review_queue.matched(prs.get(t["id"]), url)
            where = f"{name} {t['id']} {url}"
            events = review_queue.history(t["id"], env)
            if events is None:
                # Unread is not empty: an approval in it may rule out the one the board alone shows.
                print(f"cos merge-verified: {where}: wait: its task's history could not be read", file=sys.stderr)
                continue
            d = review_queue.covering(ledger, t, events)
            if d is None:
                # A lapse noted while the human's ask failed: asked again, never merged on, read of its PR or not.
                pending = None if a.dry_run else untold(events)
                text = pending and told(env, t, *pending)
                if text:
                    print(f"{where}: told the human: {text}")
                continue
            # Judged only on a good read of its PR. A PR merged without a standing-merged note on d is the human's or
            # GitHub's merge, not d's.
            if objects is None or s.get("state") not in prstate.PR_STATES or s["state"] == "MERGED" \
                    or review_queue.noted(events, f"{review_queue.MERGED}{d['seq']}:"):
                continue
            try:
                verdict, why, tip = judge(ledger, t, after, d, s, objects, known)
                if verdict == "merge":
                    verdict, why = recheck(ledger, env, t, after, d, s, objects, tip) or (verdict, why)
                if a.dry_run or verdict == "wait":
                    if not a.auto or a.dry_run:
                        print(f"{where}: {verdict}: {why}")
                else:
                    print(f"{where}: {act(ledger, env, t, d, s, verdict, why)}")
                    continue
            except Wait as exc:
                print(f"cos merge-verified: {where}: wait: {exc}", file=sys.stderr)
                why = exc.why
            except Exception as exc:
                # A fault of its own judging one task (an answer of git's it cannot read, say) waits that task alone:
                # nothing merges on it, and the sweep goes on to the next.
                print(f"cos merge-verified: {where}: wait: {type(exc).__name__}: {exc}", file=sys.stderr)
                why, code = f"an error in cos merge-verified ({type(exc).__name__})", 1
            failed = None if a.dry_run else note(env, t, d, s["sha"], why, events)
            if failed:
                print(f"cos merge-verified: {where}: {failed}", file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
