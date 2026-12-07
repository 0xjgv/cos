import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
FRAGMENT = """fragment pr on PullRequest{
  state number title url author{login} headRefName headRefOid baseRefName baseRefOid updatedAt mergeable mergeStateStatus
  baseRef{target{oid}} headRepository{nameWithOwner} mergedAt mergedBy{login}
  additions deletions changedFiles files(first:100){nodes{path additions deletions}}
  reviewDecision latestReviews(first:50){nodes{author{__typename login} state commit{oid}}}
  latestOpinionatedReviews(first:50){nodes{author{login} state commit{oid}}}
  reviewRequests(first:50){nodes{requestedReviewer{... on User{login} ... on Team{slug} ... on Bot{login} ... on Mannequin{login}}}}
  comments(last:5){nodes{id author{__typename login} body url createdAt}}
  reviews(last:5){nodes{id author{__typename login} state body url submittedAt}}
  reviewThreads(first:100){nodes{id isResolved path line originalLine comments(first:1){nodes{author{login} body url}}
    replies: comments(last:5){nodes{id author{login} body}}}}
  commits(last:1){nodes{commit{committedDate statusCheckRollup{state contexts(first:100){totalCount nodes{
    ... on CheckRun{name status conclusion detailsUrl annotations(first:2){nodes{message}}} ... on StatusContext{context state targetUrl}}}}}}}}"""
# A branch's open PRs are read only far enough to match one to a push (watches.find_pr): at the full fragment
# ten of them cost 21 points a read.
HEAD = "state number url headRefName headRefOid headRepository{nameWithOwner}"
# shortcut: 20 PRs per query keeps each well under GitHub's node limit (~1k nodes per PR);
# raise it if a ledger holds many more open PRs per owner.
CHUNK = 20
FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}
# A job GitHub Actions never started for the account's billing reads FAILURE with this as its only annotation. It is
# the account owner's to fix, not the lead's: the PR reads CI BLOCKED, gated as one with no checks (derive's grace),
# and clears itself once a job runs. The annotations cost one point of the read's three per PR.
BILLING = ("The job was not started because recent account payments have failed or your spending limit needs to be "
           "increased")
PENDING = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
FLAGS = ("conflict", "ci-failed", "changes-requested", "review-threads", "pr-comments")
# A change's facts: what each source of them returns (github_facts from a PR's GraphQL node), derive's one input, and
# a subset of the state it derives, so a reader of either reads one name.
FACTS = ("state", "number", "url", "branch", "sha", "head_repo", "title", "base", "base_sha", "base_oid", "mergeable",
         "merge_state", "review", "requested", "threads", "rerequest", "changes_on_head", "checks", "updated_at",
         "committed_at", "merged_at", "merged_by", "diff", "comments")
STUCK = {"idle": "lead idle", "hung": "lead hung", "error": "lead error"}  # the board's next for a no-PR lead's pane
# shortcut: the query reads 50 reviews and review requests, 100 threads, the last 5
# comments of each and 100 checks; raise the counts if a PR outgrows them.
# shortcut: the query reads the last 5 PR conversation comments and review bodies; a
# person's comment older than all of them is not seen. Raise the counts if that bites.
# shortcut: diff.top ranks only the first 100 changed files; the totals cover them all.
DIFF_TOP = 5
LOG_LINES = 15
MAX_THREADS = 10
SINCE_S = 24 * 3600
NO_CHECKS_S = int(os.environ.get("COS_NO_CHECKS_S") or 120)
SETTLE_MAX_S = float(os.environ.get("COS_SETTLE_MAX_MIN") or 10) * 60
POLL_S = max(1, int(os.environ.get("COS_POLL_S") or 330))  # seconds between the poller's reads of an owner's PRs
PR_STATES = ("OPEN", "CLOSED", "MERGED")
URL = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/([0-9]+)")
CSI = r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
OSC = r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)"
TREE = re.compile(r"github\.com/([^/]+)/([^/]+)/tree/(.+)$")
PR_KEY = re.compile(r"https://github\.com/([A-Za-z0-9_-]+)/([A-Za-z0-9._-]+)/pull/([0-9]{1,10})(/[^?#\s]*)?(?:[?#].*)?",
                    re.IGNORECASE | re.ASCII)
# base and branch are git refs from a strict charset; ledger is a ledger's directory name (when.py's) and task the
# ledger's task name (cos/ledger/cli.py's NAME).
COMPARE_KEY = re.compile(r"https://github\.com/([a-z0-9_-]+)/([a-z0-9._-]+)/compare/([A-Za-z0-9._/-]+?)\.\.\."
                         r"([A-Za-z0-9._/-]+)#([A-Za-z0-9][A-Za-z0-9._-]{0,254})/([a-z0-9][a-z0-9_-]{0,62})", re.ASCII)


# partial keeps the stdout of a failed call: a GraphQL error on one alias fails gh.
def gh(url, *args, timeout=60, partial=False):
    try:
        done = subprocess.run([str(HERE / "cos-gh"), url, *args], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 or partial else None


def head(pr):
    return {"state": pr.get("state"), "number": pr.get("number"), "url": pr.get("url") or "",
            "branch": pr.get("headRefName") or "", "sha": pr.get("headRefOid") or "",
            "head_repo": (pr.get("headRepository") or {}).get("nameWithOwner") or ""}


def github_facts(pr):
    """The FACTS of a PR's GraphQL node, parsed and judged nowhere: derive makes its state from them. number may be
    None; changes_on_head is whether a review requested changes on the head (each reviewer's latest opinion, else
    the PR's review decision); base_oid is GitHub's baseRefOid, which covers.py takes as the base of cos evidence."""
    author = (pr.get("author") or {}).get("login")
    commit = (((pr.get("commits") or {}).get("nodes") or [{}])[0] or {}).get("commit") or {}
    rollup = commit.get("statusCheckRollup") or {}
    passed, failed, pending, blocked = 0, [], [], []
    for c in ((rollup.get("contexts") or {}).get("nodes") or []):
        name = c.get("name") or c.get("context") or "?"
        result = c.get("conclusion") or c.get("state")
        notes = (c.get("annotations") or {}).get("nodes") or [] if result == "FAILURE" else []
        if len(notes) == 1 and str((notes[0] or {}).get("message") or "").startswith(BILLING):
            blocked.append({"name": name, "url": c.get("detailsUrl") or "", "why": "billing"})
        elif result in FAILED:
            failed.append({"name": name, "url": c.get("detailsUrl") or c.get("targetUrl") or ""})
        elif result in PENDING or ("status" in c and c.get("status") != "COMPLETED") or not result:
            pending.append(name)
        else:
            passed += 1
    ci = (rollup.get("state") or "SUCCESS") if rollup else "NONE"
    unread = ((rollup.get("contexts") or {}).get("totalCount") or 0) > passed + len(failed) + len(pending) + len(blocked)
    if ci in ("FAILURE", "ERROR") and blocked and not failed and not unread:
        ci = "PENDING" if pending else "BLOCKED"
    if ci in ("FAILURE", "ERROR") and not failed:
        failed.append({"name": "checks failed", "url": ""})
    threads = []
    for t in ((pr.get("reviewThreads") or {}).get("nodes") or []):
        if t.get("isResolved"):
            continue
        first = ((t.get("comments") or {}).get("nodes") or [{}])[0]
        reviewer_reply = ([c for c in (t.get("replies") or {}).get("nodes") or []
                           if (c.get("author") or {}).get("login") != author] or [{}])[-1]
        threads.append({"id": t.get("id") or "", "path": t.get("path") or "",
                        "line": t.get("line") or t.get("originalLine"),
                        "author": (first.get("author") or {}).get("login") or "",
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
    return {**head(pr), "title": pr.get("title") or "",
            "base": pr.get("baseRefName") or "", "base_sha": base_sha, "base_oid": pr.get("baseRefOid") or "",
            "mergeable": pr.get("mergeable"), "merge_state": pr.get("mergeStateStatus"),
            "review": review or "NONE", "requested": [r for r in requested if r], "threads": threads,
            "rerequest": rerequest if pr.get("state") == "OPEN" else [],
            "changes_on_head": any(changes_on_head) if changes_on_head else review == "CHANGES_REQUESTED",
            "checks": {"rollup": ci, "pass": passed, "failed": failed, "pending": pending, "blocked": blocked},
            "updated_at": pr.get("updatedAt"), "committed_at": commit.get("committedDate"),
            "merged_at": pr.get("mergedAt"), "merged_by": (pr.get("mergedBy") or {}).get("login") or "",
            "diff": diff(pr), "comments": unanswered(pr, author, commit.get("committedDate"))}


def derive(facts, prior, now):
    """A change's state from its facts (FACTS), prior, its last state ({} for none: its object's last as stored, an
    earlier build's lifecycle-only read with no sha included), and now, the read's time in epoch seconds: its flags,
    settle's ready and next, the no-checks grace, flags_since and wake_key. The grace: an open change whose head has no
    checks, or only checks GitHub never started (BLOCKED), counts as green NO_CHECKS_S after that head was first read
    so; no_checks_since holds when, kept while each read of the head since was so. flags_since holds when the head was
    first read with flags, kept while it keeps flags; neither is set without its condition."""
    s, at = dict(facts), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    ci, same = s["checks"]["rollup"], prior.get("sha") == s["sha"]
    on = {"conflict": s["mergeable"] == "CONFLICTING", "ci-failed": ci in ("FAILURE", "ERROR"),
          "changes-requested": s["changes_on_head"], "review-threads": bool(s["threads"]),
          "pr-comments": bool(s["comments"])}
    s["flags"] = [f for f in FLAGS if on[f]]
    settle(s, ci == "SUCCESS")
    if s["state"] == "OPEN" and ci in ("NONE", "BLOCKED"):
        s["no_checks_since"] = (same and prior.get("no_checks_since")) or at
        if now - (epoch(s["no_checks_since"]) or now) >= NO_CHECKS_S:
            settle(s, True)
    if s["flags"]:
        s["flags_since"] = (same and prior.get("flags") and prior.get("flags_since")) or at
    s["wake_key"] = wake_key(s)
    return s


def diff(pr):
    files = [f for f in (pr.get("files") or {}).get("nodes") or [] if isinstance(f, dict) and f.get("path")]
    top = sorted(files, key=lambda f: -((f.get("additions") or 0) + (f.get("deletions") or 0)))[:DIFF_TOP]
    return {"additions": pr.get("additions") or 0, "deletions": pr.get("deletions") or 0,
            "files": pr.get("changedFiles") or len(files),
            "top": [{"path": f["path"], "additions": f.get("additions") or 0, "deletions": f.get("deletions") or 0}
                    for f in top]}


def unanswered(pr, author, pushed):
    seen = []
    for kind, field, at in (("comment", "comments", "createdAt"), ("review", "reviews", "submittedAt")):
        for c in (pr.get(field) or {}).get("nodes") or []:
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
        s["next"] = "lead fixing"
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
    return (text or "").strip().split("\n")[0][:200]


def own(nodes, repo):
    """The PRs of a `pullRequests(headRefName:)` read whose head is in repo: a fork's PR from a branch of the same
    name (or a deleted fork's) is not one."""
    return [n for n in nodes if isinstance(n, dict) and
            str((n.get("headRepository") or {}).get("nameWithOwner")).lower() == repo.lower()]


def states(urls, timeout=60):
    """{url: facts or None}: a PR URL's FACTS (github_facts), a tree URL's open PR's head (head), from one GraphQL read
    per CHUNK URLs of an owner whose partial reply keeps each PR that parsed; None for one unread, or one that does not
    parse, which stderr names."""
    found = dict.fromkeys(urls)
    owners = {}
    for url in found:
        m = URL.search(url) or TREE.search(url)
        if m:
            owners.setdefault(m[1].lower(), []).append((url, m))
    for prs in owners.values():
        for start in range(0, len(prs), CHUNK):
            batch = prs[start:start + CHUNK]
            args, decl, aliases = [], [], []
            for i, (url, m) in enumerate(batch):
                args += ["-f", f"o{i}={m[1]}", "-f", f"r{i}={m[2]}"]
                if m.re is TREE:
                    args += ["-f", f"h{i}={m[3]}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$h{i}:String!")
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{"
                                   f"pullRequests(headRefName:$h{i},states:OPEN,first:10){{nodes{{{HEAD}}}}}}}")
                else:
                    args += ["-F", f"n{i}={m[3]}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$n{i}:Int!")
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{pullRequest(number:$n{i}){{...pr}}}}")
            query = f"query({','.join(decl)}){{v:viewer{{login}} {' '.join(aliases)}}}"
            if any(m.re is URL for _, m in batch):
                query += f"\n{FRAGMENT}"
            out = gh(batch[0][0], "api", "graphql", *args, "-f", f"query={query}", timeout=timeout, partial=True)
            try:
                data = json.loads(out)["data"]
            except (TypeError, ValueError, KeyError):
                if len(batch) > 1:
                    found.update((url, state(url, timeout)) for url, _ in batch)
                continue
            viewer = ((data or {}).get("v") or {}).get("login") or ""
            for i, (url, m) in enumerate(batch):
                try:
                    repo = data[f"p{i}"]
                    if m.re is TREE:
                        pr = next(iter(own(repo["pullRequests"]["nodes"], f"{m[1]}/{m[2]}")), None)
                    else:
                        pr = repo["pullRequest"]
                except (TypeError, KeyError):
                    continue
                if not isinstance(pr, dict) or not pr.get("headRefOid"):
                    continue
                try:
                    s = head(pr) if m.re is TREE else github_facts(pr)
                except Exception as exc:
                    print(f"prstate: {url}: {exc!r}", file=sys.stderr)
                    continue
                s["url"] = s["url"] or url
                s["viewer"] = viewer
                found[url] = s
    return found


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
    """Why a PR's last read s (its PR object's last as stored; None for none) is not current: "never read" (a
    lifecycle-only read, with no sha, is no full read), or "not read <age>" once it is two of the poller's reads
    (POLL_S) old; None while current or once a read, a lifecycle-only one included, found it merged or closed."""
    if (s or {}).get("state") in ("MERGED", "CLOSED"):
        return None
    at = epoch(s.get("read_at") or "") if (s or {}).get("sha") else None
    if at is None:
        return "never read"
    return f"not read {ago(now - at)}" if now - at >= 2 * POLL_S else None


def change_ref(url):
    """(kind, parts) of a change key, owner and repo lowercase: ("pr", (owner, repo, number)) for a PR URL as any caller
    takes one (any case, with a trailing /, a sub-path such as /files, a ?query or a #fragment; a . or .. segment
    refused, %2e too, since a browser resolves it), ("compare", (owner, repo, base, branch, ledger, task)) for a compare
    key in its canonical form alone, https://github.com/<owner>/<repo>/compare/<base>...<branch>#<ledger>/<task>; else
    None."""
    m = PR_KEY.fullmatch(url) if isinstance(url, str) else None
    if m and int(m[3]) and not any(unquote(seg) in (".", "..") for seg in (m[2] + (m[4] or "")).split("/")):
        return "pr", (m[1].lower(), m[2].lower(), int(m[3]))
    m = COMPARE_KEY.fullmatch(url) if isinstance(url, str) else None
    if m and m[2] not in (".", "..") and all(
            ".." not in ref and "//" not in ref and ref[0] not in "/." and ref[-1] not in "/." for ref in (m[3], m[4])):
        return "compare", m.groups()
    return None


def change_key(url):
    """url's change key, the one form every reader and writer keeps a change by: change_ref's parts written back; None
    when change_ref refuses url."""
    ref = change_ref(url)
    if not ref:
        return None
    kind, p = ref
    return f"https://github.com/{p[0]}/{p[1]}/pull/{p[2]}" if kind == "pr" else \
        f"https://github.com/{p[0]}/{p[1]}/compare/{p[2]}...{p[3]}#{p[4]}/{p[5]}"


def owner_marks(state, url):
    prs = state.get("prs") if isinstance(state, dict) else None
    e = prs.get(change_key(url)) if isinstance(prs, dict) else None
    return e if isinstance(e, dict) else {}


def log_tail(url, check_url, budget):
    m = re.search(r"/actions/runs/([0-9]+)/job/([0-9]+)", check_url or "")
    ref = change_ref(url)
    if not m or not ref or ref[0] != "pr" or budget <= 0:
        return []
    out = gh(url, "run", "view", m[1], "--job", m[2], "--log-failed", "-R", "{}/{}".format(*ref[1][:2])) or ""
    lines = [re.sub(r"^\S+Z ", "", line.split("\t")[-1]).rstrip() for line in out.splitlines()]
    return [line for line in lines if line.strip()][-budget:]


def wake_header(s):
    return f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}"


def todo(s):
    """What the lead does about each of s's flags, in FLAGS order."""
    do = {"conflict": f"merge {s.get('base')} in and resolve the conflicts", "ci-failed": "fix the failed checks",
          "changes-requested": "address the requested changes", "review-threads": "reply to and resolve each thread",
          "pr-comments": "answer each PR comment on the PR"}
    return [do[f] for f in s["flags"] if f in do]


def packet(s, ci_round=0):
    lines = [wake_header(s)]
    if ci_round >= 2:
        lines.append(round_line(ci_round))
    if "conflict" in s["flags"]:
        lines.append(f"conflict: {s['branch']} conflicts with {s['base']} @ {s['base_sha'][:7]}")
    if "ci-failed" in s["flags"]:
        budget = LOG_LINES
        for c in s["checks"]["failed"]:
            lines.append(f"failed: {c['name']} {c['url']}".rstrip())
            tail = log_tail(s["url"], c["url"], budget)
            budget -= len(tail)
            lines += ["  " + line for line in tail]
    if "changes-requested" in s["flags"]:
        lines.append("review: CHANGES_REQUESTED")
    if "review-threads" in s["flags"]:
        for t in s["threads"][:MAX_THREADS]:
            lines.append(f"thread: {t['path']}:{t['line']} {t['author']}: {t['body']} {t['url']}"
                         + (f" · latest {t['reply']}" if t.get("reply") else ""))
        if len(s["threads"]) > MAX_THREADS:
            lines.append(f"thread: {len(s['threads']) - MAX_THREADS} more (cos pr)")
    if "pr-comments" in s["flags"]:
        lines += [f"{c['kind']}: {c['author']}: {c['body']} {c['url']}" for c in s["comments"]]
    lines.append(f"do: {'; '.join(todo(s))}; push once, then end your turn.")
    return "\n".join(lines)


def round_line(k):
    return f"round {k}: the same checks failed on your last head too; reproduce the failure locally before the next push"


def pending(s):
    checks = s["checks"]
    return bool(checks.get("pending")) or checks.get("rollup") in ("PENDING", "EXPECTED")


def wake_due(s, seen, now):
    """Whether s's wake_key is due at now (epoch seconds), and the settle record {"key", "first_seen"} to keep for
    the next read; seen is the record the last read kept while holding a wake, cleared once one goes out. One burst
    of activity can span two reads, so a key is due once a later read finds it again with no checks pending, or
    SETTLE_MAX_S after the hold began, however often the key changed since; a conflict alone is due at once."""
    key = s["wake_key"]
    again = bool(seen) and seen["key"] == key
    record = {"key": key, "first_seen": seen["first_seen"] if seen else now}
    due = s["flags"] == ["conflict"] or again and not pending(s) or now - record["first_seen"] >= SETTLE_MAX_S
    return due, record


def wake_key(s):
    key = f"{s['sha']}/{'+'.join(s['flags'])}/{','.join(sorted(t['id'] + t['seen'] for t in s['threads']))}"
    key += f"/{s['base_sha']}" if "conflict" in s["flags"] else ""
    return key + "".join(f"/{c['kind'][0]}:{c['id']}" for c in s["comments"])


def pr_link(s):
    return f"[#{s['number']} {s['title']}]({s['url']})"


def inbox_line(inbox):
    counts = sorted(inbox.items()) if isinstance(inbox, dict) else []
    return "inbox: " + (", ".join(f"{k} {v}" for k, v in counts) or "empty")


def one_line(text):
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
    for t, after, wait_for, wait_status in rows:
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
        elif not s or s.get("read_failed") or not s.get("sha") or s.get("task_url", url) != url:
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
                elif nxt == "human merges" and after:
                    nxt += f" after {after}"
                elif nxt == "waiting on review":
                    pushed = epoch(s.get("committed_at") or "")
                    nxt += f" (head {ago(time.time() - pushed)} old)" if pushed else ""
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
    lines += [f"  {t['path']}:{t['line']} {t['author']}: {t['body']} {t['url']}" for t in s["threads"]]
    lines += [f"  {c['kind']}: {c['author']}: {c['body']} {c['url']}" for c in s["comments"]]
    if task:
        f = task.get("fields") or {}
        ledger = f"ledger: {task.get('id')} state={task.get('state')}"
        if f.get("sha"):
            ledger += f" sha={f['sha']}"
            if re.fullmatch(r"[0-9a-f]{7,40}", f["sha"]):
                ledger += " (matches head)" if s["sha"].startswith(f["sha"]) else " (not the head)"
        if f.get("after"):
            ledger += f" · after={f['after']}"
        lines.append(ledger)
    lines.append(f"state: {'+'.join(s['flags']) or s['next']}")
    return "\n".join(lines)
