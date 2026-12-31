import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import keys  # as cos.bin.prstate: its sibling, never a top-level keys module loaded earlier
except ImportError:
    import keys

HERE = Path(__file__).resolve().parent
FRAGMENT = """fragment pr on PullRequest{
  state number title url author{login} headRefName headRefOid baseRefName baseRefOid updatedAt mergeable mergeStateStatus
  baseRef{target{oid}} headRepository{nameWithOwner} mergedAt mergedBy{login}
  additions deletions changedFiles files(first:100){nodes{path additions deletions}}
  reviewDecision latestReviews(first:50){nodes{author{__typename login} state commit{oid}}}
  latestOpinionatedReviews(first:50){nodes{author{login} state commit{oid}}}
  reviewRequests(first:50){nodes{requestedReviewer{... on User{login} ... on Team{slug} ... on Bot{login} ... on Mannequin{login}}}}
  comments(last:100){nodes{id author{__typename login} body url createdAt}}
  reviews(last:100){nodes{id author{__typename login} state body url submittedAt}}
  reviewThreads(first:100){nodes{id isResolved path line originalLine
    comments(first:1){nodes{author{__typename login} body url createdAt originalCommit{oid}}}
    replies: comments(last:5){nodes{id author{__typename login} body}}}}
  commits(last:1){nodes{commit{committedDate statusCheckRollup{state contexts(first:100){totalCount nodes{
    ... on CheckRun{name status conclusion startedAt detailsUrl annotations(first:2){nodes{message}}
      checkSuite{id app{slug} workflowRun{event workflow{id}}}}
    ... on StatusContext{context state targetUrl}}}}}}}}"""
# What the wakes loop's probe asks each pass: 1 point for 20 PRs.
MARK = """fragment pr on PullRequest{headRefOid updatedAt comments(last:1){nodes{id}} reviews(last:1){nodes{id}}}"""
# A branch's open PRs are read only far enough to match one to a push (find_pr): at the full fragment
# ten of them cost 21 points a read.
HEAD = "state number url headRefName headRefOid headRepository{nameWithOwner}"
# shortcut: 20 PRs per query keeps each well under GitHub's node limit (~1.5k nodes per PR);
# raise it if a ledger holds many more open PRs per owner.
CHUNK = 20
FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}
# A job GitHub Actions never started for the account's billing reads FAILURE with this as its only annotation. It is
# the account owner's to fix, not the lead's: the PR reads CI BLOCKED, gated as one with no checks (derive's grace),
# and clears itself once a job runs. The annotations cost one point of the read's three per PR.
BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased")
PENDING = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
FLAGS = ("conflict", "ci-failed", "changes-requested", "review-threads", "pr-comments", "base-moved")
# A change's facts: what each source of them returns (github_facts from a PR's GraphQL node), derive's one input, and
# a subset of the state it derives, so a reader of either reads one name.
FACTS = ("state", "number", "url", "branch", "sha", "head_repo", "title", "base", "base_sha", "base_oid", "mergeable",
         "merge_state", "review", "requested", "threads", "rerequest", "changes_on_head", "checks", "updated_at",
         "mark", "committed_at", "merged_at", "merged_by", "diff", "comments", "feedback")
STUCK = {"idle": "lead idle", "hung": "lead hung", "error": "lead error"}  # the board's next for a no-PR lead's pane
# shortcut: the query reads 50 reviews and review requests, 100 threads, the last 5
# comments of each, the last 100 comments and reviews and 100 checks; raise the counts if a PR outgrows them.
# shortcut: unanswered reads the last UNANSWERED PR conversation comments and review bodies; a
# person's comment older than all of them is not seen. Raise it if that bites.
UNANSWERED = 5
# Rounds of review by bots alone that wake a PR's lead; what bots open in a later one waits for a person (capped).
# shortcut: a bot's CHANGES_REQUESTED review still wakes at each head; hold it too if a bot that sends one loops.
BOT_ROUNDS = 3
# shortcut: diff.top ranks only the first 100 changed files; the totals cover them all.
DIFF_TOP = 5
LOG_LINES = 15
MAX_THREADS = 10
SINCE_S = 24 * 3600
NO_CHECKS_S = int(os.environ.get("COS_NO_CHECKS_S") or 120)
SETTLE_MAX_S = float(os.environ.get("COS_SETTLE_MAX_MIN") or 10) * 60
POLL_S = max(1, int(os.environ.get("COS_POLL_S") or 330))  # seconds between the wakes loop's reads of a PR
PROBE_S = 10  # seconds the wakes loop's probe may take in all, since the reads that are due wait behind it
PR_STATES = ("OPEN", "CLOSED", "MERGED")
CSI = r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
OSC = r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)"
TREE = re.compile(r"https://github\.com/([^/]+)/([^/]+)/tree/(.+)")


class Failed(Exception):
    """A cos-gh call that failed. str() says why: it timed out, it could not start, or its exit status with the last
    line of its stderr, cut to 200 characters. out is what it printed to stdout, "" for none: gh prints a GraphQL
    reply that holds errors whole, then exits 1. Both are outside text."""

    def __init__(self, why, out=""):
        super().__init__(why)
        self.out = out


def gh(url, *args, timeout=60, check=False):
    """cos-gh's stdout for url's owner and args; for a call that fails None, or, with check, Failed, which says why
    and keeps the stdout."""
    try:
        done = subprocess.run([str(HERE / "cos-gh"), url, *args], capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
        last = (done.stderr.strip().splitlines() or ["no output"])[-1][:200]
        failed = Failed(f"gh exited {done.returncode}: {last}", done.stdout) if done.returncode else None
    except subprocess.TimeoutExpired:
        failed = Failed(f"gh timed out after {round(timeout, 1):g} s")
    except OSError as exc:
        failed = Failed(f"gh could not start: {exc}")
    if failed and check:
        raise failed
    return None if failed else done.stdout


def head(pr):
    return {"state": pr.get("state"), "number": pr.get("number"), "url": pr.get("url") or "",
            "branch": pr.get("headRefName") or "", "sha": pr.get("headRefOid") or "",
            "head_repo": (pr.get("headRepository") or {}).get("nameWithOwner") or ""}


def mark(pr):
    """What a PR's GraphQL node, read with FRAGMENT or MARK, shows of its newest activity: [updatedAt, its newest
    comment's id, its newest review's], None for each it lacks. A thread reply is a review of its own. updatedAt alone
    can stay older than the newest review."""
    return [pr.get("updatedAt"), *((((pr.get(field) or {}).get("nodes") or [{}])[-1] or {}).get("id")
                                   for field in ("comments", "reviews"))]


def replaced(check, checks):
    """Whether check, a cancelled run of a GitHub Actions workflow, has a newer run of the same check in checks, all of
    one head: the same name, app, workflow and event, in another check suite (one workflow run is one suite, whose jobs
    may share a name), started later or not started yet. Only a run that passed, was neutral, failed or is pending
    replaces one: a skipped or stale run shows no result."""
    def read(c):
        suite = c.get("checkSuite") or {}
        run = suite.get("workflowRun") or {}
        workflow = (run.get("workflow") or {}).get("id")
        return suite.get("id"), workflow, (c.get("name"), (suite.get("app") or {}).get("slug"), workflow, run.get("event"))
    start, (suite, workflow, same) = check.get("startedAt"), read(check)
    if check.get("conclusion") != "CANCELLED" or not start or not suite or not workflow:
        return False
    return any(read(c)[2] == same and read(c)[0] not in (None, suite)
               and c.get("conclusion") in {None, "SUCCESS", "NEUTRAL", *FAILED}
               and (c["startedAt"] > start if c.get("startedAt") else c.get("status") in PENDING) for c in checks)


def github_facts(pr):
    """The FACTS of a PR's GraphQL node, parsed and judged nowhere: derive makes its state from them. number may be
    None; changes_on_head is whether a review requested changes on the head (each reviewer's latest opinion, else
    the PR's review decision); base_oid is GitHub's baseRefOid, the base verify.judge reads a review's patch id on;
    a cancelled check run that a newer one replaced (replaced) counts nowhere in checks, its rollup included;
    checks.pending_ci_only is whether every pending check is a job of GitHub Actions (the app github-actions), False when
    none is pending or a check went unread.
    ValueError for a node check_facts refuses (no lifecycle, say)."""
    author = (pr.get("author") or {}).get("login")
    commit = (((pr.get("commits") or {}).get("nodes") or [{}])[0] or {}).get("commit") or {}
    rollup = commit.get("statusCheckRollup") or {}
    nodes = (rollup.get("contexts") or {}).get("nodes") or []
    passed, dropped, failed, pending, blocked, ours, apps = 0, 0, [], [], [], [], set()
    for c in nodes:
        if c.get("context") == "cos":  # cos's own verdict (verify.post), which judge already gates the queue on
            ours.append(c.get("state"))
            continue
        if replaced(c, nodes):
            dropped += 1
            continue
        name = c.get("name") or c.get("context") or "?"
        result = c.get("conclusion") or c.get("state")
        notes = (c.get("annotations") or {}).get("nodes") or [] if result == "FAILURE" else []
        if len(notes) == 1 and str((notes[0] or {}).get("message") or "").startswith(BILLING):
            blocked.append({"name": name, "url": c.get("detailsUrl") or "", "why": "billing"})
        elif result in FAILED:
            failed.append({"name": name, "url": c.get("detailsUrl") or c.get("targetUrl") or ""})
        elif result in PENDING or ("status" in c and c.get("status") != "COMPLETED") or not result:
            pending.append(name)
            apps.add(((c.get("checkSuite") or {}).get("app") or {}).get("slug"))
        else:
            passed += 1
    counted = passed + len(failed) + len(pending) + len(blocked)
    unread = ((rollup.get("contexts") or {}).get("totalCount") or 0) > counted + dropped + len(ours)
    ci = (rollup.get("state") or "SUCCESS") if rollup and not (ours and not counted and not unread) else "NONE"
    if ci in ("FAILURE", "ERROR") and (blocked or dropped or FAILED.intersection(ours)) and not failed and not unread:
        ci = "PENDING" if pending else "BLOCKED" if blocked else "SUCCESS"
    if ci in ("FAILURE", "ERROR") and not failed:
        failed.append({"name": "checks failed", "url": ""})
    threads = []
    for t in ((pr.get("reviewThreads") or {}).get("nodes") or []):
        if t.get("isResolved"):
            continue
        first = ((t.get("comments") or {}).get("nodes") or [{}])[0]
        replies = [c for c in (t.get("replies") or {}).get("nodes") or [] if (c.get("author") or {}).get("login") != author]
        reviewer_reply = (replies or [{}])[-1]
        threads.append({"id": t.get("id") or "", "path": t.get("path") or "",
                        "line": t.get("line") or t.get("originalLine"),
                        "author": (first.get("author") or {}).get("login") or "",
                        "people": sorted({(c.get("author") or {}).get("login") or "" for c in (first, *replies)
                                          if (c.get("author") or {}).get("__typename") != "Bot"}),
                        "body": first_line(first.get("body")), "url": first.get("url") or "",
                        "seen": reviewer_reply.get("id") or "",
                        "reply": "" if reviewer_reply.get("body") in (None, first.get("body")) else
                        f"{(reviewer_reply.get('author') or {}).get('login')}: {first_line(reviewer_reply.get('body'))}"})
    review = pr.get("reviewDecision")
    requested = [r.get("login") or r.get("slug") for r in
                 (n.get("requestedReviewer") or {} for n in (pr.get("reviewRequests") or {}).get("nodes") or [])]
    sha, opened_by = pr.get("headRefOid") or "", {t["author"] for t in threads}
    opinion = {(r.get("author") or {}).get("login"): r
               for r in (pr.get("latestOpinionatedReviews") or {}).get("nodes") or []}
    changes_on_head = [(r.get("commit") or {}).get("oid") == sha for r in opinion.values()
                       if r.get("state") == "CHANGES_REQUESTED"]
    # shortcut: a pending team request does not count for its members (they are not
    # listed), so a member may also be requested by name; read team members if that
    # double request bothers anyone.
    rerequest = []
    for r in (pr.get("latestReviews") or {}).get("nodes") or []:
        who = r.get("author") or {}
        login = who.get("login")
        if (r.get("state") in ("COMMENTED", "CHANGES_REQUESTED") and (r.get("commit") or {}).get("oid") != sha
                and login and who.get("__typename") != "Bot" and login != author
                and (opinion.get(login) or {}).get("state") != "APPROVED"
                and login not in requested and login not in opened_by):
            rerequest.append(login)
    # GitHub keeps a conflicting PR's baseRefOid at its last test merge; baseRef (null once deleted) is the base's head.
    base_sha = ((pr.get("baseRef") or {}).get("target") or {}).get("oid") or pr.get("baseRefOid") or ""
    return check_facts({**head(pr), "title": pr.get("title") or "",
            "base": pr.get("baseRefName") or "", "base_sha": base_sha, "base_oid": pr.get("baseRefOid") or "",
            "mergeable": pr.get("mergeable"), "merge_state": pr.get("mergeStateStatus"),
            "review": review or "NONE", "requested": [r for r in requested if r], "threads": threads,
            "rerequest": rerequest if pr.get("state") == "OPEN" else [],
            "changes_on_head": any(changes_on_head) if changes_on_head else review == "CHANGES_REQUESTED",
            "checks": {"rollup": ci, "pass": passed, "failed": failed, "pending": pending, "blocked": blocked,
                       "pending_ci_only": apps == {"github-actions"} and not unread},
            "updated_at": pr.get("updatedAt"), "mark": mark(pr), "committed_at": commit.get("committedDate"),
            "merged_at": pr.get("mergedAt"), "merged_by": (pr.get("mergedBy") or {}).get("login") or "",
            "diff": diff(pr), "comments": unanswered(pr, author, commit.get("committedDate")),
            "feedback": feedback(pr, author)})


def known(row):
    """Whether row, a PR's facts or its head (own's row), reads a lifecycle (state one of PR_STATES) and a head (sha a
    non-empty string): a row that does not could be any PR, an open one included."""
    return row["state"] in PR_STATES and isinstance(row["sha"], str) and bool(row["sha"])


def check_facts(facts):
    """facts as FACTS alone, when they are a change's: an object holding every FACTS key, known (a lifecycle and a
    head); else ValueError. Every source of facts, the loop's read and change.read ask it, so derive trusts its input and
    no derived field an envelope carries (ready, no_checks_since, flags_since) reaches it."""
    if not isinstance(facts, dict) or any(k not in facts for k in FACTS):
        raise ValueError(f"no change's facts in {facts!r}")
    if not known(facts):
        raise ValueError(f"no state of facts with state {facts['state']!r} and sha {facts['sha']!r}")
    return {k: facts[k] for k in FACTS}


def superseded(last, read):
    """Whether last, a PR doc's stored last read (None for none), supersedes read, a later read's facts or state:
    last found it merged and read does not. A merged PR never reopens, so such a read was taken before the merge and
    landed after it (a poll racing cos queue's read); wakes.observe stores nothing for it, and cos board --live shows
    last."""
    return (last or {}).get("state") == "MERGED" and read["state"] != "MERGED"


def prior(last=None, no_checks=None, acks=None):
    """derive's prior: what a change's object keeps for it, as stored, under its state keys' names: last, its last
    state (for the wake key; an earlier build's lifecycle-only read with no sha included), no_checks, its no-checks
    wait ({sha, no_checks_since}, for the grace), and acks, wakes.ack's rows (for the comments they answered); {} or []
    for each when it is none or no object."""
    return {"last": last if isinstance(last, dict) else {},
            "no_checks": no_checks if isinstance(no_checks, dict) else {},
            "acks": acks if isinstance(acks, list) else []}


def object_prior(o, bots=()):
    """derive's prior from o, a PR doc as wakes.read reads it ({} for none), and bots, the logins rules.named gives for
    the PR: what the loop derives with, so a fresh read of the PR (cos board --live, cos pr) reads its flags, ready and
    next as the loop does."""
    o = o if isinstance(o, dict) else {}
    return dict(prior(o.get("last"), o.get("no_checks"), o.get("acks")), bots=set(bots))


def derive(facts, prior, now):
    """A change's state from its facts (as check_facts passes them), prior (prior()'s, or {} for none) and now, the
    read's time in epoch seconds: its flags, settle's ready and next, the no-checks grace and wake_key.
    The grace: an open change whose head has no checks, or only checks GitHub never started (BLOCKED), counts as green
    NO_CHECKS_S after that head was first read so; no_checks_since holds when, the wait's own when it waited on this
    head, else now; it is not set without its condition. acked holds each of comments an ack answered (answered),
    with the ack's reason; only the rest (unacked) set pr-comments and enter the wake key. capped is set only on an open
    change with a hold (capped); the flags of what it holds stay, so the PR does not read ready.
    moved is verify.moved's of this head and base tip (prior's, else last's); one that names paths sets base-moved on a
    state ready but for it, so never beside another flag."""
    last, wait = prior.get("last") or {}, prior.get("no_checks") or {}
    s, at = dict(facts), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    acked = answered(prior.get("acks") or [], s["sha"])
    s["acked"] = [dict(c, reason=acked[token(c)]) for c in s["comments"] if token(c) in acked]
    ci = s["checks"]["rollup"]
    on = {"conflict": s["mergeable"] == "CONFLICTING", "ci-failed": ci in ("FAILURE", "ERROR"),
          "changes-requested": s["changes_on_head"], "review-threads": bool(s["threads"]),
          "pr-comments": bool(unacked(s))}
    s["flags"] = [f for f in FLAGS if on.get(f)]
    held = s["state"] == "OPEN" and capped(s, prior.get("bots") or set())
    if held:
        s["capped"] = held
    settle(s, ci == "SUCCESS")
    if s["state"] == "OPEN" and ci in ("NONE", "BLOCKED"):
        s["no_checks_since"] = (wait.get("sha") == s["sha"] and wait.get("no_checks_since")) or at
        if now - (epoch(s["no_checks_since"]) or now) >= NO_CHECKS_S:
            settle(s, True)
    moved = prior.get("moved", last.get("moved")) or {}
    if s["state"] == "OPEN" and s["ready"] and [moved.get(k) for k in ("sha", "tip", "branch")] == [
            s["sha"], s["base_sha"], s["base"]]:
        s["moved"] = moved
        if moved["paths"]:
            s["flags"] = ["base-moved"]
            settle(s, True)
    s["wake_key"] = wake_key(s, last)
    return s


def diff(pr):
    files = [f for f in (pr.get("files") or {}).get("nodes") or [] if isinstance(f, dict) and f.get("path")]
    top = sorted(files, key=lambda f: -((f.get("additions") or 0) + (f.get("deletions") or 0)))[:DIFF_TOP]
    return {"additions": pr.get("additions") or 0, "deletions": pr.get("deletions") or 0,
            "files": pr.get("changedFiles") or len(files),
            "top": [{"path": f["path"], "additions": f.get("additions") or 0, "deletions": f.get("deletions") or 0}
                    for f in top]}


def feedback(pr, author):
    """What capped counts, as [{"who", "bot", "at", "head"}], the newest of each who and head: each thread by who opened
    it, on the head it was opened on, and with head "" each comment and review by a person (no Bot) other than author,
    the PR's author, whose lead posts with that login too. A thread the author opened is its human's: a lead opens none."""
    found = {}

    def add(c, at, head=""):
        who = c.get("author") or {}
        key = who.get("login") or "", head
        if at and (key not in found or at > found[key]["at"]):
            found[key] = {"who": key[0], "bot": who.get("__typename") == "Bot", "at": at, "head": head}
    for t in (pr.get("reviewThreads") or {}).get("nodes") or []:
        for first in ((t.get("comments") or {}).get("nodes") or [])[:1]:
            add(first, first.get("createdAt"), (first.get("originalCommit") or {}).get("oid") or "")
    for field, at in (("comments", "createdAt"), ("reviews", "submittedAt")):
        for c in (pr.get(field) or {}).get("nodes") or []:
            who = c.get("author") or {}
            if who.get("__typename") != "Bot" and who.get("login") != author:
                add(c, c.get(at))
    return list(found.values())


def capped(s, bots):
    """{"rounds", "ids"} for a PR whose lead is woken for no more bot review, else None: bots opened threads on rounds
    heads, more than BOT_ROUNDS, since a person last wrote on it (feedback), and one no person wrote in is open. ids are
    those open threads and the bots' comments beside them, which no wake shows (only). bots are the logins, in lower
    case, a rule counts as bots beside those GitHub types so."""
    by_bots = [f for f in s["feedback"] if f["bot"] or f["who"].lower() in bots]
    spoke = max((f["at"] for f in s["feedback"] if f not in by_bots), default="")
    heads = {f["head"] for f in by_bots if f["head"] and f["at"] > spoke}
    threads = [t["id"] for t in s["threads"] if bots.issuperset(p.lower() for p in t["people"])]
    if len(heads) <= BOT_ROUNDS or not threads:
        return None
    return {"rounds": len(heads), "ids": threads + [c["id"] for c in s["comments"]
                                                     if c["bot"] or c["author"].lower() in bots]}


def cap_line(s):
    return f"{s['capped']['rounds']} bot review rounds, lead not woken"


def unanswered(pr, author, pushed):
    seen = []
    for kind, field, at in (("comment", "comments", "createdAt"), ("review", "reviews", "submittedAt")):
        for c in ((pr.get(field) or {}).get("nodes") or [])[-UNANSWERED:]:
            who = c.get("author") or {}
            when = epoch(c.get(at)) if c.get("id") and who.get("login") and (c.get("body") or "").strip() else None
            if kind == "review" and c.get("state") == "APPROVED":
                continue
            if when is not None:
                seen.append((when, kind, who["login"] == author, {
                    "kind": kind, "id": c["id"], "author": who["login"], "body": first_line(c["body"]),
                    "url": c.get("url") or "", "bot": who.get("__typename") == "Bot"}))
    cutoff = max([epoch(pushed) or 0] + [t for t, _, mine, _ in seen if mine])
    found = {}
    for when, kind, mine, note in sorted(seen, key=lambda x: x[0]):
        if not mine and when > cutoff and not (kind == "comment" and note["bot"]):
            found[kind] = note
    return [found[k] for k in ("comment", "review") if k in found]


def settle(s, green):
    ci = s["checks"]["rollup"]
    s["ready"] = (s["review"] in ("APPROVED", "NONE") and green and s["mergeable"] == "MERGEABLE"
                  and not s["flags"])
    if s["state"] in ("MERGED", "CLOSED"):
        s["next"] = "close"
    elif s["flags"]:
        s["next"] = "lead fixing" if only(s, set())["flags"] else cap_line(s)
    elif ci in ("PENDING", "EXPECTED"):
        s["next"] = "CI running"
    elif ci == "NONE" and not green:
        s["next"] = "no checks yet"
    elif ci == "BLOCKED" and not green:
        s["next"] = blocked(s)
    elif s["ready"]:
        s["next"] = "human merges"
    else:
        s["next"] = "waiting on review"


def blocked(s):
    """"CI blocked: <why>" for s's checks GitHub never started, else ""."""
    why = sorted({c.get("why") or "?" for c in (s.get("checks") or {}).get("blocked") or []})
    return f"CI blocked: {', '.join(why)}" if why else ""


def first_line(text):
    """The first line of text, a comment's body, that shows something, as one_line shows it: "" when none does. A line
    ends wherever str.splitlines ends one, so a body's \r, U+2028 or form feed starts no line of its own where the
    body is printed (cos pr, the WAKE packet)."""
    return next(filter(None, map(one_line, str(text or "").splitlines())), "")


def own(nodes, repo):
    """The row (head) of each PR of a `pullRequests(headRefName:)` read, in its order, whose head is in repo: a fork's
    PR from a branch of the same name (or a deleted fork's) is not one."""
    return [head(n) for n in nodes if isinstance(n, dict) and
            str((n.get("headRepository") or {}).get("nameWithOwner")).lower() == repo.lower()]


def branch_prs(repo, branch, timeout=60):
    """The row (own's) of each PR from branch whose head is in repo ("owner/name"), newest first, of those `gh pr list
    --head <branch> --state all` lists, read with the query it sends (open, closed and merged, the first 30); [] for
    none, None when the read fails or does not parse, or its nodes are not a list of objects (a null row could be its
    open PR)."""
    owner, _, name = repo.partition("/")
    query = ("query($o:String!,$r:String!,$h:String!){repository(owner:$o,name:$r){pullRequests(headRefName:$h,"
             f"states:[OPEN,CLOSED,MERGED],first:30,orderBy:{{field:CREATED_AT,direction:DESC}}){{nodes{{{HEAD}}}}}}}}}")
    out = gh(f"https://github.com/{repo}", "api", "graphql", "-f", f"o={owner}", "-f", f"r={name}", "-f", f"h={branch}",
             "-f", f"query={query}", timeout=timeout)
    try:
        nodes = json.loads(out)["data"]["repository"]["pullRequests"]["nodes"]
        return own(nodes, repo) if isinstance(nodes, list) and all(isinstance(n, dict) for n in nodes) else None
    except (TypeError, ValueError, KeyError, AttributeError):
        return None


def states(urls, timeout=60):
    """read's {url: facts or None}, for a caller that takes an unread url as None whatever failed."""
    return read(urls, timeout)[0]


def said(error):
    """A GraphQL error as one line of at most 200 characters, its type then its message; outside text."""
    text = ": ".join(str(error[k]) for k in ("type", "message") if error.get(k)) or "an error with no message"
    return (text.strip().splitlines() or [text])[0][:200]


def marks(urls):
    """read's ({url: mark or None}, {url: why its read failed}) for PR urls, within PROBE_S in all: a url it did not
    get to in that time is unread."""
    return read(urls, light_by=time.monotonic() + PROBE_S)


def read(urls, timeout=60, light_by=None):
    """({url: facts or None}, {url: why its read failed}). The facts are the FACTS (github_facts) of a url
    keys.change_ref reads whole as a PR's, the head (head) of the first of its branch's PRs that reads open at a head
    for a url TREE matches whole, from one GraphQL read per CHUNK URLs of an owner; None for a branch with no such PR,
    for a url that is neither (a compare key: nothing reads one yet), and for each url a failure left unread, which the
    second names with its cause. With light_by, a time.monotonic() no call here outlasts, a PR's
    mark stands in for its facts.
    A failure is never read as facts. GitHub answers a query it could run in part with data and errors, each error's
    path starting at the alias it belongs to: a repository it cannot find is a null alias, a PR it cannot find a null
    pullRequest, and a field it cannot read is null alone in a PR node that reads whole beside it, where a null rollup
    reads as no checks. So every url an error's path names is unread, the rest of the batch kept; so is one whose node
    is missing, has no head, does not parse or check_facts refuses (a head with no lifecycle, say), which stderr names
    too. An error with no path, or a path to no url's alias, leaves the whole batch unread, as a reply with no data
    object does. A batch unread as a whole is read again one url at a time only when GitHub refused the query before
    it ran any of it (errors and no data key) and not for a rate limit, since one url can make it do so (a number that
    is no Int, a node limit); every other one fails each url alike, so it costs that one call: no JSON at all (a
    timeout, a gh that could not start, a refused connection), a REST error body (a dead login, a secondary rate
    limit), a query that failed as it ran (data null) and a rate limit (an error of type RATE_LIMITED, or whose
    message names a rate limit)."""
    found, why = dict.fromkeys(urls), {}
    owners = {}
    for url in found:
        ref, m = keys.change_ref(url), isinstance(url, str) and TREE.fullmatch(url)
        if ref and ref[0] == "pr":
            owners.setdefault(ref[1][0], []).append((url, "pr", ref[1]))
        elif m:
            owners.setdefault(m[1].lower(), []).append((url, "tree", m.groups()))
    for prs in owners.values():
        for start in range(0, len(prs), CHUNK):
            batch = prs[start:start + CHUNK]
            args, decl, aliases = [], [], []
            for i, (url, kind, (owner, repo, x)) in enumerate(batch):
                args += ["-f", f"o{i}={owner}", "-f", f"r{i}={repo}"]
                if kind == "tree":
                    args += ["-f", f"h{i}={x}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$h{i}:String!")
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{"
                                   f"pullRequests(headRefName:$h{i},states:OPEN,first:10){{nodes{{{HEAD}}}}}}}")
                else:
                    args += ["-F", f"n{i}={x}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$n{i}:Int!")
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{pullRequest(number:$n{i}){{...pr}}}}")
            query = f"query({','.join(decl)}){{v:viewer{{login}} {' '.join(aliases)}}}"
            if any(kind == "pr" for _, kind, _ in batch):
                query += f"\n{FRAGMENT if light_by is None else MARK}"
            # cos-gh picks the owner's account from the URL it is given, so a PR's goes as its key, in lowercase.
            left = timeout if light_by is None else min(timeout, light_by - time.monotonic())
            try:
                if left <= 0:
                    raise Failed(f"the probe's {PROBE_S} s ran out")
                out, failure = gh(keys.change_key(batch[0][0]) or batch[0][0], "api", "graphql", *args, "-f",
                                  f"query={query}", timeout=left, check=True), None
            except Failed as exc:  # gh exits 1 on a reply that holds errors, and prints it whole
                out, failure = exc.out, str(exc)
            try:
                reply = json.loads(out)
            except (TypeError, ValueError):
                reply = None
            data, errors = (reply.get("data"), reply.get("errors")) if isinstance(reply, dict) else (None, None)
            errors = [e for e in errors if isinstance(e, dict)] if isinstance(errors, list) else []
            asked = {f"p{i}" for i in range(len(batch))}
            named, whole = {}, None
            for e in errors:
                path = e.get("path")
                alias = path[0] if isinstance(path, list) and path and isinstance(path[0], str) else None
                if alias in asked:
                    named.setdefault(alias, said(e))
                else:
                    whole = whole or said(e)
            if whole or not isinstance(data, dict):
                limited = any(e.get("type") == "RATE_LIMITED" or "rate limit" in str(e.get("message")).lower()
                              for e in errors)
                if len(batch) > 1 and errors and "data" not in reply and not limited:
                    for url, _, _ in batch:
                        one, one_why = read([url], timeout, light_by)
                        found[url] = one[url]
                        why.update(one_why)
                else:
                    cause = whole or failure or "gh printed no GraphQL reply"
                    why.update((url, cause) for url, _, _ in batch)
                continue
            v = data.get("v")
            viewer = (v.get("login") or "") if isinstance(v, dict) else ""
            for i, (url, kind, (owner, repo, _)) in enumerate(batch):
                if f"p{i}" in named:
                    why[url] = named[f"p{i}"]
                    continue
                try:
                    got = data[f"p{i}"]
                    if kind == "tree":
                        # The query asks for open PRs: a row that does not read open at a head answers nothing, and
                        # the next may.
                        s = next((r for r in own(got["pullRequests"]["nodes"], f"{owner}/{repo}")
                                  if r["state"] == "OPEN" and known(r)), None)
                    else:
                        pr = got["pullRequest"]
                except (TypeError, KeyError):
                    why[url] = "GitHub's reply holds no node for it"
                    continue
                if kind == "pr":
                    if not isinstance(pr, dict) or not pr.get("headRefOid"):
                        why[url] = "GitHub's reply holds no PR with a head for it"
                        continue
                    if light_by is not None:
                        found[url] = mark(pr)
                        continue
                    try:
                        s = github_facts(pr)
                    except Exception as exc:
                        print(f"prstate: {url}: {exc!r}", file=sys.stderr)
                        why[url] = f"its PR node does not read as a change's facts: {exc!r}"[:200]
                        continue
                if s is None:
                    continue
                s["url"] = s["url"] or url
                s["viewer"] = viewer
                found[url] = s
    return found, why


def state(url, timeout=60):
    return states([url], timeout)[url]


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# The fraction is padded or cut to 6 digits: Rex trims its trailing zeros, which 3.9 rejects.
def epoch(iso):
    try:
        iso = re.sub(r"(:\d\d)\.(\d+)", lambda m: f"{m[1]}.{(m[2] + '00000')[:6]}", iso.replace("Z", "+00:00"))
        return datetime.fromisoformat(iso).timestamp()
    except (AttributeError, ValueError):
        return None


def ago(seconds):
    seconds = max(0, int(seconds))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


def stale(s, now):
    """Why a PR's last read s (its PR doc's last as stored; None for none) is not current: "never read" (a
    lifecycle-only read, with no sha, is no full read), or "not read <age>" once it is two of the loop's reads
    (POLL_S) old; None while current or once a read, a lifecycle-only one included, found it merged or closed."""
    if (s or {}).get("state") in ("MERGED", "CLOSED"):
        return None
    at = epoch(s.get("read_at") or "") if (s or {}).get("sha") else None
    if at is None:
        return "never read"
    return f"not read {ago(now - at)}" if now - at >= 2 * POLL_S else None


def repo_of(url):
    ref = keys.change_ref(url)
    return "{}/{}".format(*ref[1][:2]) if ref else ""


def find_pr(snaps, repo, branch, sha):
    """A branch's PR: the last read of it at the pushed sha, else the newest open one.
    An ended PR at another sha is an older PR on a reused branch."""
    hits = [s for s in snaps if s.get("branch") == branch and (s.get("head_repo") or repo_of(s.get("url"))).lower() == repo
            and (s.get("sha") == sha or s.get("state") == "OPEN")]
    hits.sort(key=lambda s: (s.get("sha") == sha, s.get("state") == "OPEN", s.get("read_at") or ""))
    return hits[-1] if hits else None


UNREAD = "(log not read: "


def log_tail(url, check_url, budget):
    """The last nonblank lines of a failed Actions job's failed steps, at most budget of them: with two or more to
    spend, a cut log's first line says how many lines were cut, and a log gh could not read is one line that says why;
    each names the command that prints the log."""
    m = re.search(r"/actions/runs/([0-9]+)/job/([0-9]+)", check_url or "")
    ref = keys.change_ref(url)
    if not m or not ref or ref[0] != "pr" or budget <= 0:
        return []
    args = ("run", "view", m[1], "--job", m[2], "--log-failed", "-R", "{}/{}".format(*ref[1][:2]))
    try:
        out = gh(url, *args, check=True)
    except Failed as exc:
        return [f"{UNREAD}{one_line(exc)}; run gh {' '.join(args)})"]
    lines = [re.sub(r"^\S+Z ", "", line.split("\t")[-1]).rstrip() for line in out.splitlines()]
    lines = [line for line in lines if line.strip()]
    if len(lines) <= budget or budget < 2:
        return lines[-budget:]
    kept = lines[len(lines) - budget + 1:]
    return [f"({len(lines) - len(kept)} earlier lines cut; gh {' '.join(args)} prints them)", *kept]


def logs(s):
    """{url: its log_tail, or why that broke} for each of s's failed checks, LOG_LINES lines in all."""
    tails, budget = {}, LOG_LINES
    for c in s["checks"]["failed"]:
        if c["url"] not in tails:
            try:
                tails[c["url"]] = log_tail(s["url"], c["url"], budget)
            except Exception as e:
                tails[c["url"]] = [f"{UNREAD}{type(e).__name__}: {one_line(e)})"]
            budget -= len(tails[c["url"]])
    return tails


def wake_header(s):
    return f"WAKE {'+'.join(s['flags'])} · {s['key']} @ {s['sha'][:7]}"


def item_url(s, url):
    """url as a wake's item prints it: its #<fragment> alone under s's key, the header's URL, in any case, else whole."""
    return url[len(s["key"]):] if url.lower().startswith(s["key"].lower() + "#") else url


def todo(s):
    """What the lead does about each of s's flags, in FLAGS order."""
    do = {"conflict": f"merge {s.get('base')} in and resolve the conflicts", "ci-failed": "fix the failed checks",
          "changes-requested": "address the requested changes", "review-threads": "reply to and resolve each thread",
          "pr-comments": "answer each PR comment"}
    return [do[f] for f in s["flags"] if f in do]


def moved_line(m, most=None):
    """What verify.moved's m found, on one line: at most `most` of its paths, then how many more; with no most, all of
    them, then what the lead does, as cos evidence and cos decide refuse the head."""
    paths, n = m["paths"][:most], len(m["paths"])
    return (f"base moved: {one_line(m['branch'])} @ {m['tip'][:7]} changed {n} file{'s' * (n > 1)} this PR changes since cos "
            f"verify ran on {m['base'][:7]}: {', '.join(paths)}" + f" and {n - len(paths)} more" * (n > len(paths))
            + f"; run cos verify; if it fails, merge origin/{one_line(m['branch'])}, fix, push" * (most is None))


def packet(s, ci_round=0):
    lines = [wake_header(s)]
    if ci_round >= 2:
        lines.append(round_line(ci_round))
    if "conflict" in s["flags"]:
        lines.append(f"conflict: {s['branch']} conflicts with {s['base']} @ {s['base_sha'][:7]}")
    if "ci-failed" in s["flags"]:
        tails = dict(s["logs"] if "logs" in s else logs(s))
        for c in s["checks"]["failed"]:
            lines.append(f"failed: {c['name']} {item_url(s, c['url'])}".rstrip())
            lines += ["  " + line for line in tails.pop(c["url"], [])]
    if "changes-requested" in s["flags"]:
        lines.append("review: CHANGES_REQUESTED")
    if "review-threads" in s["flags"]:
        for t in s["threads"][:MAX_THREADS]:
            lines.append(f"thread: {t['path']}:{t['line']} {t['author']}: {t['body']} {item_url(s, t['url'])}"
                         + (f" · latest {t['reply']}" if t.get("reply") else ""))
        if len(s["threads"]) > MAX_THREADS:
            lines.append(f"thread: {len(s['threads']) - MAX_THREADS} more (cos pr)")
    if "pr-comments" in s["flags"]:
        lines += [f"{c['kind']}: {c['author']}: {c['body']} {item_url(s, c['url'])}" for c in unacked(s)]
    if "base-moved" in s["flags"]:  # acked first: a re-check that passes pushes nothing, and may outlast the ack delay
        return "\n".join([*lines, moved_line(s["moved"], DIFF_TOP), 'do: cos ack <url> "re-checking", then cos '
                          "verify, which checks your head merged onto that tip; if it passes, end your turn with no "
                          f"push; if it fails, merge {one_line(s['base'])} in, fix, cos verify, push once."])
    lines.append(f"do: {'; '.join(todo(s))}; push once, end your turn.")
    return "\n".join(lines)


def round_line(k):
    return f"round {k}: the same checks failed on your last head too; reproduce the failure locally before the next push"


def pending(s):
    checks = s["checks"]
    return bool(checks.get("pending")) or checks.get("rollup") in ("PENDING", "EXPECTED")


def check_holds(s):
    """Whether a pending check of s keeps its wake waiting: any check when one failed, else any but a job of GitHub
    Actions (checks.pending_ci_only). A review bot's check ends once its comments are in; CI's end says nothing of them.
    A state stored without pending_ci_only waits for every check."""
    return pending(s) and ("ci-failed" in s["flags"] or not s["checks"].get("pending_ci_only"))


def wake_due(s, seen, now):
    """Whether s's wake_key is due at now (epoch seconds), and the settle record {"key", "first_seen"} to keep for
    the next read; seen is the record the last read kept while holding a wake, cleared once one goes out. One burst
    of activity can span two reads, so a key is due once a later read finds it again with no pending check that holds
    it (check_holds), or SETTLE_MAX_S after the hold began, however often the key changed since; a conflict alone is due at
    once. Which checks failed does not count here (CI_PART): one that fails as the others finish belongs to the burst,
    so the wake that follows names every failure."""
    key = s["wake_key"]
    again = bool(seen) and CI_PART.sub("", seen["key"]) == CI_PART.sub("", key)
    record = {"key": key, "first_seen": seen["first_seen"] if seen else now}
    due = s["flags"] == ["conflict"] or again and not check_holds(s) or now - record["first_seen"] >= SETTLE_MAX_S
    return due, record


CI_PART = re.compile(r"/ci:[0-9a-f]{12}(?=/|$)")  # a wake key's failed checks, as wake_key writes them


def wake_key(s, last=None):
    """State s's wake key, which names what a wake is about, so the state a wake went out for gets no second one: its
    head, its flags, its open threads with each one's last reviewer reply, a conflict's base, a moved base's change (m:,
    verify.moved's, so a tip that changes no shared file further is no new key), the checks that failed
    (ci:, then 12 hex digits of the SHA-256 of each one's name and URL) and each comment no ack answered. A run that
    fails again at one head is a new key, since GitHub's rollup holds each check's latest run alone and a job run again
    has a URL of its own; a read of the same failed run again is the same key.
    With last, the state stored before s (a PR doc's last), s keeps the key last was stored with when today's key of
    last is s's: a key an earlier build wrote in another form stands for as long as its state does, so the stored keys
    it is compared with (delivered, pending, missed) still match and an upgrade wakes nobody again."""
    key = f"{s['sha']}/{'+'.join(s['flags'])}/{','.join(sorted(t['id'] + t['seen'] for t in s['threads']))}"
    key += f"/{s['base_sha']}" if "conflict" in s["flags"] else ""
    key += f"/m:{s['moved']['change']}" if "base-moved" in s["flags"] else ""
    if "ci-failed" in s["flags"]:
        runs = sorted(f"{c.get('name')} {c.get('url')}" for c in s["checks"]["failed"])
        key += "/ci:" + hashlib.sha256("\n".join(runs).encode()).hexdigest()[:12]
    key += "".join(f"/{token(c)}" for c in unacked(s))
    stored = last.get("wake_key") if isinstance(last, dict) else None
    if not isinstance(stored, str) or not stored or stored == key:
        return key
    try:
        return stored if wake_key(last) == key else key
    except (KeyError, TypeError, AttributeError):  # a lifecycle-only read, or one an earlier build stored another way
        return key


def key_flags(key):
    """The flags wake key key names, in FLAGS order as wake_key writes them."""
    return [f for f in (key.split("/") + [""])[1].split("+") if f]


def only(s, dropped):
    """State s as a session sees it: with none of the flags a kinds rule dropped, nor their threads or comments, nor the
    threads and comments s caps (capped), under the wake key of what is left; s itself when it has none of them."""
    ids = (s.get("capped") or {}).get("ids") or ()
    if not ids and not dropped.intersection(s.get("flags") or []):
        return s
    cut = dict(s, threads=[] if "review-threads" in dropped else [t for t in s["threads"] if t["id"] not in ids],
               comments=[] if "pr-comments" in dropped else [c for c in s["comments"] if c["id"] not in ids])
    left = {"review-threads": cut["threads"], "pr-comments": unacked(cut)}
    cut["flags"] = [f for f in s["flags"] if f not in dropped and left.get(f, True)]
    return dict(cut, wake_key=wake_key(cut))


# A wake key of a pr-comments state, as wake_key writes it: its head, its flags in FLAGS order, its threads' ids (none
# without review-threads; a thread GitHub gave no id adds none), a conflict's base, the failed checks' digest (none
# in a key an earlier build wrote), then one token per comment. A key any other way answers nothing.
ACKED = re.compile(r"(?P<sha>[^/]+)/(?:(?P<conflict>conflict\+)?(?P<ci>ci-failed\+)?(?:changes-requested\+)?"
                   r"(?P<threads>review-threads\+)?pr-comments)/(?(threads)[^/]*|)(?(conflict)/[0-9A-Fa-f]*)"
                   r"(?(ci)(?:/ci:[0-9a-f]{12})?)(?P<tokens>(?:/[cr]:[^/]+)+)")


def token(c):
    """Comment c's part of a wake key: its kind's initial and its id, both GraphQL's and free of /."""
    return f"{c['kind'][0]}:{c['id']}"


def answered(acks, sha):
    """{token: reason} for each comment an ack answered at head sha: an ack (wakes.ack's row, as stored, with a reason)
    answers the comments its wake's key names when the key is one wake_key writes for a pr-comments state at sha
    (ACKED); nothing else."""
    found = {}
    for row in acks:
        ok = isinstance(row, dict) and isinstance(row.get("key"), str) and isinstance(row.get("reason"), str) \
            and row["reason"].strip()
        m = ACKED.fullmatch(row["key"]) if ok else None
        if m and m["sha"] == sha:
            for t in m["tokens"].split("/")[1:]:
                found.setdefault(t, row["reason"])
    return found


def unacked(s):
    """s's comments no ack answered: those not in its acked (a state an earlier build derived has none)."""
    acked = {token(c) for c in s.get("acked") or []}
    return [c for c in s["comments"] if token(c) not in acked]


def pr_link(s):
    """s's PR as a Markdown link, its title, which anyone who opens the PR writes, as one_line shows it."""
    return f"[#{s['number']} {one_line(s['title'])}]({s['url']})"


def inbox_line(inbox):
    counts = sorted(inbox.items()) if isinstance(inbox, dict) else []
    return "inbox: " + (", ".join(f"{k} {v}" for k, v in counts) or "empty")


def one_line(text):
    """text on one line, for a terminal or a session's context: its escape sequences and every character that does not
    print (str.isprintable) dropped, each run of whitespace one space, cut to 200 characters. It drops and never
    escapes, so text an earlier one_line made gains nothing from a second."""
    text = re.sub(f"{CSI}|{OSC}", "", str(text or ""))
    return " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())[:200]


def has_lead(t):
    """Whether task t has a lead: a task the chief owns itself (`ledger new` with no --lead) has none, and so no
    pane of its own to lose."""
    return bool(t.get("lead"))


def board_rows(prs, live, rows, inbox=None, activity=None, human=()):
    """The board after its header, as render prints it: its header lines, {group: [(task, line)]} and the recent
    [(task, line)]. prs maps a task to its PR's read (with task_url and checked_at), live names the tasks whose lead
    has a pane, activity maps a task to (its pane's line, prompt, pane state), human holds the lines for asks and
    answers waiting in the inbox, first under needs the human with no task."""
    live = f" {live} "
    groups = {"needs the human": [(None, h) for h in human], "leads stuck": [], "leads working": [], "quiet": []}
    for t, wait_for, wait_status in rows:
        lead = t.get("lead") or t["id"]
        fields = t.get("fields") or {}
        head = f"{lead} {fields.get('branch') or '-'} {t['state']}"
        led = has_lead(t)
        gone = led and f" {t['id']} " not in live
        shown, prompt, state = (activity or {}).get(t["id"], ("unknown", "", "unknown"))
        worker = "chief" if not led else "gone (no rex pane)" if gone else "live (rex pane)" if state == "unknown" \
            else shown
        nxt = {"waiting": f"waiting on {wait_for}", "ready": f"continue after {wait_for}",
               "invalid": f"check dependency {wait_for}"}.get(wait_status, "")
        url = fields.get("pr") or ""
        s = prs.get(t["id"])
        group = "quiet"
        if not url:
            if not nxt and led and not gone:
                nxt = STUCK.get(state, "")
                group = "leads stuck" if nxt else "leads working"
            nxt = nxt or ("chief working" if not led else "resume" if gone else
                          "human answers" if state == "waiting_input" else "lead working")
            line = f"{head} no PR worker={worker} next: {nxt}"
        elif not s or s.get("read_failed") or not (s.get("sha") or s.get("state") == "MERGED") \
                or s.get("task_url", url) != url:
            nxt = nxt or ("resume" if gone else "-")
            why = "gh read failed" if s and s.get("read_failed") and s.get("task_url", url) == url \
                else "not read yet"
            line = f"{head} {url} ({why}) worker={worker} next: {nxt}"
        else:
            if s["state"] in ("MERGED", "CLOSED"):
                nxt = "close"
            elif nxt:
                pass
            elif gone:
                nxt = "resume"
            else:
                nxt = s["next"]
                group = "leads working" if nxt in ("lead fixing", "CI running") else "needs the human"
                if nxt == "lead fixing":
                    nxt += " " + "+".join(s["flags"])
                elif nxt == "waiting on review":
                    pushed = epoch(s.get("committed_at") or "")
                    nxt += f" (head {ago(time.time() - pushed)} old)" if pushed else ""
            if not s.get("sha"):  # a merged read an earlier build kept with its lifecycle alone, which --live shows
                line = f"{head} {url} (merged) worker={worker} next: {nxt}"
            else:
                ci = s["checks"]["rollup"] + (f" ({blocked(s)})" if blocked(s) else "")
                line = (f"{head} {pr_link(s)} ci={ci} review={s['review']} "
                        f"threads={len(s['threads'])} worker={worker} next: {nxt}")
        if state == "waiting_input" and not gone:
            group = "needs the human"
            line += f" prompt: {one_line(prompt) or '-'}"
        groups[group].append((t["id"], line))
    open_ids = {r[0]["id"] for r in rows}
    recent = [(tid, f"{s.get('lead') or tid} {pr_link(s)} {s['state'].lower()}") for tid, s in sorted(prs.items())
              if tid not in open_ids and s.get("state") in ("MERGED", "CLOSED")
              and time.time() - (epoch(s.get("checked_at") or "") or 0) < SINCE_S]
    return [inbox_line(inbox)], groups, recent


def render(header, groups, recent):
    """board_rows' board as printed: each group with a line, then the recent."""
    out = list(header)
    for name, found in groups.items():
        if found:
            out += [f"{name}:"] + ["  " + line for _, line in found]
    if recent:
        out += ["merged or closed in the last 24h:"] + ["  " + line for _, line in recent]
    return "\n".join(out)


def show(s, task):
    c = s["checks"]
    mergeable = f"mergeable: {s['mergeable']}"
    if s["mergeable"] == "CONFLICTING":
        mergeable += f" ({s['base']} @ {s['base_sha'][:7]})"
    lines = [f"{pr_link(s)} {s['branch']} @ {s['sha'][:7]} · {s['state'].lower()} · {mergeable}"]
    checks = f"checks: {c['pass']} pass, {len(c['failed'])} fail"
    if c["failed"]:
        checks += f" ({', '.join(f['name'] for f in c['failed'])})"
    checks += f", {len(c['pending'])} pending"
    if blocked(s):
        checks += f" · {blocked(s)} ({', '.join(b['name'] for b in c['blocked'])})"
    lines.append(checks)
    review = f"review: {s['review']}"
    if s["requested"]:
        review += f" · requested: {', '.join(s['requested'])}"
    lines.append(review + f" · threads: {len(s['threads'])} open")
    if s.get("capped"):
        lines.append(f"{cap_line(s)} for more until someone but the PR's author reviews or comments, or a "
                     "person opens a thread")
    lines += [f"  {t['path']}:{t['line']} {t['author']}: {t['body']} {t['url']}" for t in s["threads"]]
    lines += [f"  {c['kind']}: {c['author']}: {c['body']} {c['url']}" for c in unacked(s)]
    if s.get("acked"):
        lines.append(f"comments acked: {'; '.join(dict.fromkeys(one_line(c['reason']) for c in s['acked']))}")
    if task:
        f = task.get("fields") or {}
        ledger = f"ledger: {task.get('id')} state={task.get('state')}"
        if f.get("sha"):
            ledger += f" sha={f['sha']}"
            if re.fullmatch(r"[0-9a-f]{7,40}", f["sha"]):
                ledger += " (matches head)" if s["sha"].startswith(f["sha"]) else " (not the head)"
        lines.append(ledger)
    lines.append(f"state: {'+'.join(s['flags']) or s['next']}")
    return "\n".join(lines)
