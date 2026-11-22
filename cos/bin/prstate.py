"""PR state for cos: GraphQL reads of PRs, their actionable flags and next action.

states(urls) is the one state function. cos heartbeat (heartbeat.py) runs it each cycle
for every open task's PR, batched per repo owner, and keeps the result in
$LEDGER_DIR/pr-state.json (the snapshot); cos board renders that snapshot without a
network call; cos pr runs state(url) live.

Runs under the system python3 (3.9) from cos heartbeat; stdlib only.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The fields read for each PR; states() asks for many PRs in one query, one alias each.
FRAGMENT = """fragment pr on PullRequest{
  state number title url author{login} headRefName headRefOid baseRefName baseRefOid updatedAt mergeable mergeStateStatus
  headRepository{nameWithOwner} mergedAt mergedBy{login}
  reviewDecision latestReviews(first:50){nodes{author{__typename login} state commit{oid}}}
  latestOpinionatedReviews(first:50){nodes{author{login} state commit{oid}}}
  reviewRequests(first:50){nodes{requestedReviewer{... on User{login} ... on Team{slug} ... on Bot{login} ... on Mannequin{login}}}}
  comments(last:5){nodes{id author{__typename login} body url createdAt}}
  reviews(last:5){nodes{id author{__typename login} state body url submittedAt}}
  reviewThreads(first:100){nodes{id isResolved path line originalLine comments(first:1){nodes{author{login} body url}}
    replies: comments(last:5){nodes{id author{login} body}}}}
  commits(last:1){nodes{commit{committedDate statusCheckRollup{state contexts(first:100){nodes{
    ... on CheckRun{name status conclusion detailsUrl} ... on StatusContext{context state targetUrl}}}}}}}}"""
# shortcut: 20 PRs per query keeps each well under GitHub's node limit (~1k nodes per PR);
# raise it if a ledger holds many more open PRs per owner.
CHUNK = 20
FAILED = {"FAILURE", "ERROR", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED"}
PENDING = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
FLAGS = ("conflict", "ci-failed", "changes-requested", "review-threads", "pr-comments")
# shortcut: the query reads 50 reviews and review requests, 100 threads, the last 5
# comments of each and 100 checks; raise the counts if a PR outgrows them.
# shortcut: the query reads the last 5 PR conversation comments and review bodies; a
# person's comment older than all of them is not seen. Raise the counts if that bites.
CI_ROUNDS_ALERT = 3  # the ci round that tells the chief (heartbeat's ci-rounds: alert)
LOG_LINES = 15  # log tail lines per packet, across all failed checks
MAX_THREADS = 10  # thread lines per packet; cos pr lists them all
SINCE_S = 24 * 3600
# A head with no checks counts as green once it has had none this long: long enough for
# CI to register after a push, so a repo with no CI still reaches ready.
NO_CHECKS_S = 120
ENDED_KEPT_S = 7 * 24 * 3600
SCHEMA = 1  # pr-state.json's format, documented in README.md; bump on an incompatible change
URL = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/([0-9]+)")
# A branch's open PR is read by its tree URL: the open PR whose head is that branch of that repo.
TREE = re.compile(r"github\.com/([^/]+)/([^/]+)/tree/(.+)$")


def gh(url, *args, timeout=60, partial=False):
    """gh's stdout as the owner of url's repo (cos-gh), or None when it fails.
    partial keeps the stdout of a failed call: a GraphQL error on one alias fails gh."""
    try:
        done = subprocess.run([str(HERE / "cos-gh"), url, *args], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 or partial else None


def derive(pr):
    """The state of one GraphQL pullRequest node: what cos needs, flags and next action."""
    author = (pr.get("author") or {}).get("login")
    commit = (((pr.get("commits") or {}).get("nodes") or [{}])[0] or {}).get("commit") or {}
    rollup = commit.get("statusCheckRollup") or {}
    passed, failed, pending = 0, [], []
    for c in ((rollup.get("contexts") or {}).get("nodes") or []):
        name = c.get("name") or c.get("context") or "?"
        result = c.get("conclusion") or c.get("state")
        if result in FAILED:
            failed.append({"name": name, "url": c.get("detailsUrl") or c.get("targetUrl") or ""})
        elif result in PENDING or ("status" in c and c.get("status") != "COMPLETED") or not result:
            pending.append(name)
        else:
            passed += 1
    # No rollup: no check has registered on the head yet, which is not green (refresh decides when it counts).
    ci = (rollup.get("state") or "SUCCESS") if rollup else "NONE"
    if ci in ("FAILURE", "ERROR") and not failed:
        failed.append({"name": "checks failed", "url": ""})
    threads = []
    for t in ((pr.get("reviewThreads") or {}).get("nodes") or []):
        if t.get("isResolved"):
            continue
        first = ((t.get("comments") or {}).get("nodes") or [{}])[0]
        # The newest comment not from the PR's author: a reviewer's answer re-wakes the
        # lead, the lead's own reply does not.
        reply = ([c for c in (t.get("replies") or {}).get("nodes") or []
                  if (c.get("author") or {}).get("login") != author] or [{}])[-1]
        threads.append({"id": t.get("id") or "", "path": t.get("path") or "",
                        "line": t.get("line") or t.get("originalLine"),
                        "author": (first.get("author") or {}).get("login") or "",
                        "body": first_line(first.get("body")), "url": first.get("url") or "",
                        "seen": reply.get("id") or "",
                        "reply": "" if reply.get("body") in (None, first.get("body")) else
                        f"{(reply.get('author') or {}).get('login')}: {first_line(reply.get('body'))}"})
    review = pr.get("reviewDecision")
    requested = [r.get("login") or r.get("slug") for r in
                 (n.get("requestedReviewer") or {} for n in (pr.get("reviewRequests") or {}).get("nodes") or [])]
    sha, opened_by = pr.get("headRefOid") or "", {t["author"] for t in threads}
    opinion = {(r.get("author") or {}).get("login"): r
               for r in (pr.get("latestOpinionatedReviews") or {}).get("nodes") or []}
    # Changes were requested on this head; once the lead pushes, the reviewer is re-requested.
    changes_at = [(r.get("commit") or {}).get("oid") == sha for r in opinion.values()
                  if r.get("state") == "CHANGES_REQUESTED"]
    # A reviewer to re-request: their latest review commented or requested changes on an
    # older head, they have not approved, every thread they opened is resolved, and no
    # request is pending for them.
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
    s = {"state": pr.get("state"), "number": pr.get("number"), "title": pr.get("title") or "",
         "url": pr.get("url") or "", "branch": pr.get("headRefName") or "", "sha": sha,
         "base": pr.get("baseRefName") or "", "base_sha": pr.get("baseRefOid") or "",
         "mergeable": pr.get("mergeable"), "merge_state": pr.get("mergeStateStatus"),
         "review": review or "NONE", "requested": [r for r in requested if r], "threads": threads,
         "rerequest": rerequest if pr.get("state") == "OPEN" else [],
         "checks": {"rollup": ci, "pass": passed, "failed": failed, "pending": pending},
         "updated_at": pr.get("updatedAt"), "committed_at": commit.get("committedDate"),
         "head_repo": (pr.get("headRepository") or {}).get("nameWithOwner") or "",
         "merged_at": pr.get("mergedAt"), "merged_by": (pr.get("mergedBy") or {}).get("login") or ""}
    on = {"conflict": s["mergeable"] == "CONFLICTING", "ci-failed": ci in ("FAILURE", "ERROR"),
          "changes-requested": any(changes_at) if changes_at else review == "CHANGES_REQUESTED",
          "review-threads": bool(threads)}
    s["comments"] = unanswered(pr, author, commit.get("committedDate"))
    on["pr-comments"] = bool(s["comments"])
    s["flags"] = [f for f in FLAGS if on[f]]
    settle(s, ci == "SUCCESS")
    s["wake_key"] = wake_key(s)
    return s


def unanswered(pr, author, pushed):
    """The newest conversation comment and the newest review body, each from someone but
    the PR's author, that the lead has not answered: newer than the head commit and than
    the author's own newest comment or review body. A bot's conversation comment (coverage,
    CI status, posted on every push) is not one, nor is an approval's body; a bot's review
    body is, as its threads are."""
    seen = []  # (time, kind, who is the author, note)
    for kind, field, at in (("comment", "comments", "createdAt"), ("review", "reviews", "submittedAt")):
        for c in (pr.get(field) or {}).get("nodes") or []:
            who = c.get("author") or {}
            when = epoch(c.get(at)) if c.get("id") and who.get("login") and (c.get("body") or "").strip() else None
            if kind == "review" and c.get("state") == "APPROVED":
                continue  # an approval's body ("LGTM") asks for nothing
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
    """Set ready and next from a state, given whether its checks count as green."""
    ci = s["checks"]["rollup"]
    # Ready means nothing is left for the lead: no flag (open threads and unanswered comments included).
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
    elif s["ready"]:
        s["next"] = "human merges"
    else:
        s["next"] = "waiting on review"


def first_line(text):
    return (text or "").strip().split("\n")[0][:200]


def states(urls):
    """{url: the PR's state, or None when the URL or its read fails}: one gh api graphql
    call per repo owner (as that owner, cos-gh) and CHUNK PRs. A tree URL
    (github.com/<owner>/<repo>/tree/<branch>) reads the open PR whose head is that branch
    of that repo; None when there is none. Each state carries viewer, the login the call
    ran as. A failed alias fails only its own PR; a call that fails whole is retried one
    PR per call."""
    found = dict.fromkeys(urls)
    owners = {}
    for url in found:
        m = URL.search(url) or TREE.search(url)
        if m:
            owners.setdefault(m[1], []).append((url, m))
    for prs in owners.values():
        for start in range(0, len(prs), CHUNK):
            batch = prs[start:start + CHUNK]
            args, decl, aliases = [], [], []
            for i, (_, m) in enumerate(batch):
                args += ["-f", f"o{i}={m[1]}", "-f", f"r{i}={m[2]}"]
                if m.re is TREE:
                    args += ["-f", f"h{i}={m[3]}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$h{i}:String!")
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{"
                                   f"pullRequests(headRefName:$h{i},states:OPEN,first:10){{nodes{{...pr}}}}}}")
                else:
                    args += ["-F", f"n{i}={m[3]}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$n{i}:Int!")
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{pullRequest(number:$n{i}){{...pr}}}}")
            query = f"query({','.join(decl)}){{v:viewer{{login}} {' '.join(aliases)}}}\n{FRAGMENT}"
            out = gh(batch[0][0], "api", "graphql", *args, "-f", f"query={query}", partial=True)
            try:
                data = json.loads(out)["data"]
            except (TypeError, ValueError, KeyError):
                if len(batch) > 1:  # a batch that times out or fails whole: read each PR alone
                    found.update((url, state(url)) for url, _ in batch)
                continue
            viewer = ((data or {}).get("v") or {}).get("login") or ""
            for i, (url, m) in enumerate(batch):
                try:
                    repo = data[f"p{i}"]
                    if m.re is TREE:  # a fork's PR from a branch of the same name (or a deleted fork's) is not this one
                        pr = next((n for n in repo["pullRequests"]["nodes"] if isinstance(n, dict) and
                                   str((n.get("headRepository") or {}).get("nameWithOwner")).lower()
                                   == f"{m[1]}/{m[2]}".lower()), None)
                    else:
                        pr = repo["pullRequest"]
                except (TypeError, KeyError):
                    continue
                if not isinstance(pr, dict) or not pr.get("headRefOid"):
                    continue
                try:
                    s = derive(pr)
                except Exception as exc:  # one odd PR must not stop the others
                    print(f"prstate: {url}: {exc!r}", file=sys.stderr)
                    continue
                s["url"] = s["url"] or url
                s["viewer"] = viewer
                found[url] = s
    return found


def state(url):
    """One PR's state (cos pr), or None when the URL or gh fails."""
    return states([url])[url]


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def epoch(iso):
    """Seconds since the epoch of an ISO timestamp; None when it is not one. The fraction
    is padded or cut to 6 digits first: Rex trims its trailing zeros, which 3.9 rejects."""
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


def load(path):
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def refresh(snapshot, board, read=None):
    """Read every open task's PR into the snapshot; return the snapshot written.

    Entries read now carry the snapshot's cycle; a caller reads from the snapshot returned,
    so a concurrent cos board --live cannot swap the file under it.

    read: PR states already read (states() over several ledgers' PRs), else read here.
    A failed read keeps the task's last entry, marked read_failed, under its old cycle.
    Entries of ended tasks stay a week, so the board can show what merged or closed.
    """
    old = load(snapshot).get("prs") or {}
    cycle = f"{time.time():.6f}"
    checked = now_iso()
    prs = {}
    tasks = [t for t in board.get("tasks") or []
             if t.get("state") not in ("done", "dropped") and (t.get("fields") or {}).get("pr")]
    urls = [t["fields"]["pr"] for t in tasks]
    read = dict(read or {})
    read.update(states([u for u in urls if u not in read]) if any(u not in read for u in urls) else {})
    for t in tasks:
        tid, url = t.get("id"), t["fields"]["pr"]
        s = read.get(url)
        if s is None:
            prs[tid] = dict(old.get(tid) or {"url": url}, read_failed=True)
        else:
            prs[tid] = s = dict(s, task=tid, lead=t.get("lead") or tid, task_url=url, cycle=cycle, checked_at=checked)
            if s["checks"]["rollup"] == "NONE":
                prev = old.get(tid) or {}
                s["no_checks_since"] = (prev.get("sha") == s["sha"] and prev.get("no_checks_since")) or checked
                if time.time() - (epoch(s["no_checks_since"]) or time.time()) >= NO_CHECKS_S:
                    settle(s, True)
    for tid, entry in old.items():
        at = epoch(entry.get("checked_at") or "")
        if tid not in prs and at and time.time() - at < ENDED_KEPT_S:
            prs[tid] = entry
    snap = {"schema": SCHEMA, "checked_at": checked, "cycle": cycle, "prs": prs}
    save(snapshot, snap)
    return snap


def save(path, data):
    """Write data to path as JSON atomically (a temp file, then a rename)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=Path(path).parent, prefix=f".{Path(path).stem}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(data, indent=1) + "\n")
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def log_tail(url, check_url, budget):
    """The last lines of a failed Actions job's log, timestamps dropped; [] when not an Actions job."""
    m = re.search(r"/actions/runs/([0-9]+)/job/([0-9]+)", check_url or "")
    repo = URL.search(url)
    if not m or not repo or budget <= 0:
        return []
    out = gh(url, "run", "view", m[1], "--job", m[2], "--log-failed", "-R", f"{repo[1]}/{repo[2]}") or ""
    lines = [re.sub(r"^\S+Z ", "", line.split("\t")[-1]).rstrip() for line in out.splitlines()]
    return [line for line in lines if line.strip()][-budget:]


def packet(s, ci_round=0):
    """The WAKE message: everything the lead would otherwise fetch, then one do: line.
    ci_round (from 2): how many heads in a row the same checks failed on."""
    lines = [f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}"]
    if ci_round >= 2:
        lines.append(round_line(ci_round))
    todo = []
    if "conflict" in s["flags"]:
        lines.append(f"conflict: {s['branch']} conflicts with {s['base']} @ {s['base_sha'][:7]}")
        todo.append(f"merge {s['base']} in and resolve the conflicts")
    if "ci-failed" in s["flags"]:
        budget = LOG_LINES
        for c in s["checks"]["failed"]:
            lines.append(f"failed: {c['name']} {c['url']}".rstrip())
            tail = log_tail(s["url"], c["url"], budget)
            budget -= len(tail)
            lines += ["  " + line for line in tail]
        todo.append("fix the failed checks")
    if "changes-requested" in s["flags"]:
        lines.append("review: CHANGES_REQUESTED")
        todo.append("address the requested changes")
    if "review-threads" in s["flags"]:
        for t in s["threads"][:MAX_THREADS]:
            lines.append(f"thread: {t['path']}:{t['line']} {t['author']}: {t['body']} {t['url']}"
                         + (f" · latest {t['reply']}" if t.get("reply") else ""))
        if len(s["threads"]) > MAX_THREADS:
            lines.append(f"thread: {len(s['threads']) - MAX_THREADS} more (cos pr)")
        todo.append("reply to and resolve each thread")
    if "pr-comments" in s["flags"]:
        lines += [f"{c['kind']}: {c['author']}: {c['body']} {c['url']}" for c in s["comments"]]
        todo.append("answer each PR comment on the PR")
    lines.append(f"do: {'; '.join(todo)}; push once, then end your turn.")
    return "\n".join(lines)


def round_line(k):
    """The packet's line for ci round k (2 or more)."""
    return (f"round {k}: the same checks failed on your last head too; reproduce the failure locally before "
            "the next push" + ("; the chief has been told" if k >= CI_ROUNDS_ALERT else ""))


def ci_rounds(sent, task, url):
    """The task's ci-rounds mark ({pr, owner, sha, failed, round}) when it is one for url, else None."""
    try:
        m = json.loads(sent.get(f"ci-rounds:{task}") or "null")
    except ValueError:
        return None
    ok = isinstance(m, dict) and m.get("pr") == url and isinstance(m.get("round"), int) \
        and isinstance(m.get("sha"), str) and isinstance(m.get("failed"), list)
    return m if ok else None


def evidence(sent, url):
    """The PR's evidence mark ({pr, key, sha, ok, lines}: the heartbeat's last cos evidence
    verdict) when it is one for url, else None."""
    try:
        m = json.loads(sent.get(f"{url}:evidence") or "null")
    except ValueError:
        return None
    ok = isinstance(m, dict) and m.get("pr") == url and isinstance(m.get("key"), str) \
        and isinstance(m.get("sha"), str) and isinstance(m.get("ok"), bool) and isinstance(m.get("lines"), list)
    return m if ok else None


def escalated(s, sent, task, url):
    """', ci round 3, chief told: unresolved ci-rounds' for the board's lead fixing line, or ''
    (told: the alert's inbox item is open)."""
    m, sha = ci_rounds(sent, task, url), s["sha"][:7]
    told = [kind for kind in ("unresolved", "ci-rounds")
            if any(k.startswith(f"alert:{kind}:{task}@") and str(v).isdigit() for k, v in sent.items())]
    return (f", ci round {m['round']}" if m and m["round"] >= 2 and m["sha"][:7] == sha else "") + \
        (f", chief told: {' '.join(told)}" if told else "")


def wake_key(s):
    """What a lead was woken for: the head, the flags, the open threads and the newest
    reviewer comment in each, with a conflict the base's head (a base that moved
    and conflicts again after the lead merged it re-wakes), and the ids of the unanswered
    PR comment and review body. A change re-wakes."""
    key = f"{s['sha']}/{'+'.join(s['flags'])}/{','.join(sorted(t['id'] + t['seen'] for t in s['threads']))}"
    key += f"/{s['base_sha']}" if "conflict" in s["flags"] else ""
    return key + "".join(f"/{c['kind'][0]}:{c['id']}" for c in s["comments"])


def woken(s, sent, url):
    """'lead woken 12m ago, no push since' when the lead was woken for the PR at url
    (the task's pr field, which keys heartbeat-sent.json), else ''."""
    key, at = sent.get(f"{url}:wake") or "", sent.get(f"{url}:woken-at") or ""
    if not key or not at.isdigit():
        return ""
    since = "no push since" if key.split("/")[0] == s["sha"] else "pushed since"
    return f"lead woken {ago(time.time() - int(at))} ago, {since}"


def pr_link(s):
    return f"[#{s['number']} {s['title']}]({s['url']})"


def inbox_line(inbox):
    """`inbox: driver 2, human 1`, or `inbox: empty`; inbox is the ledger's open items by recipient."""
    counts = sorted(inbox.items()) if isinstance(inbox, dict) else []
    return "inbox: " + (", ".join(f"{k} {v}" for k, v in counts) or "empty")


def one_line(text):
    """Pane text as one board field: terminal escape sequences (CSI; OSC, 7- or 8-bit,
    to the end when it has no terminator) and other control characters are dropped, whitespace
    runs become one space, and it is cut to 200."""
    text = re.sub(r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)", "", str(text or ""))
    return " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())[:200]


def board(snapshot, sent, live, rows, inbox=None, activity=None):
    # live: the ids of the open tasks whose worker is live, space-separated.
    # activity: {task id: (state, prompt)} for each live lead whose pane was read.
    """The board: the snapshot's age, the inbox line, then each open task in its group, then
    since last look (24h): PRs that merged or closed and reviewers the heartbeat re-requested."""
    snap, sent, live = load(snapshot), load(sent), f" {live} "
    prs = snap.get("prs") or {}
    at = epoch(snap.get("checked_at") or "")
    out = [f"snapshot: {ago(time.time() - at)} old ({snap['checked_at']})" if at else
           "snapshot: none yet; run cos board --live, or keep cos heartbeat running",
           inbox_line(inbox)]
    groups = {"needs the human": [], "leads working": [], "quiet": []}
    for t, after, wait_for, wait_status in rows:
        lead = t.get("lead") or t["id"]
        fields = t.get("fields") or {}
        head = f"{lead} {fields.get('branch') or '-'} {t['state']}"
        gone = f" {t['id']} " not in live
        state, prompt = (activity or {}).get(t["id"], ("unknown", ""))
        worker = "gone (no rex pane)" if gone else "live (rex pane)" if state == "unknown" else state
        nxt = {"waiting": f"waiting on {wait_for}", "ready": f"continue after {wait_for}",
               "invalid": f"check dependency {wait_for}"}.get(wait_status, "")
        url = fields.get("pr") or ""
        s = prs.get(t["id"])
        group = "quiet"
        if not url:
            if not nxt and not gone:
                group = "leads working"
            nxt = nxt or ("resume" if gone else "human answers" if state == "waiting_input" else "lead working")
            line = f"{head} no PR worker={worker} next: {nxt}"
        elif not s or s.get("read_failed") or not s.get("sha") or s.get("task_url", url) != url:
            nxt = nxt or ("resume" if gone else "-")
            why = "gh read failed" if s and s.get("read_failed") and s.get("task_url", url) == url \
                else "not in snapshot yet"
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
                    w = woken(s, sent, url)
                    nxt += (f", {w}" if w else "") + escalated(s, sent, t["id"], url)
                elif nxt == "human merges" and after != "-":
                    nxt += f" after {after}"
                elif nxt == "human merges" and (ev := evidence(sent, url)) and ev["sha"] == s["sha"] and not ev["ok"]:
                    nxt += ", evidence ✗"
                elif nxt == "waiting on review":
                    pushed = epoch(s.get("committed_at") or "")
                    nxt += f" (head {ago(time.time() - pushed)} old)" if pushed else ""
            line = (f"{head} {pr_link(s)} ci={s['checks']['rollup']} review={s['review']} "
                    f"threads={len(s['threads'])} worker={worker} next: {nxt}")
        if state == "waiting_input" and not gone:
            group = "needs the human"
            line += f" prompt: {one_line(prompt) or '-'}"
        groups[group].append(line)
    open_ids = {r[0]["id"] for r in rows}
    recent = [f"  {s.get('lead') or tid} {pr_link(s)} {s['state'].lower()}" for tid, s in sorted(prs.items())
              if tid not in open_ids and s.get("state") in ("MERGED", "CLOSED")
              and time.time() - (epoch(s.get("checked_at") or "") or 0) < SINCE_S]
    by_url = {(r[0].get("fields") or {}).get("pr"): r[0].get("lead") or r[0]["id"] for r in rows}
    by_url.update({s.get("url"): s.get("lead") or tid for tid, s in prs.items() if s.get("url")})
    links = {s.get("url"): pr_link(s) for s in prs.values() if s.get("sha")}
    asked = {}
    for key, value in sent.items():
        url, _, who = key.partition(":rerequested:")
        at = (value or "").split(" ")[-1]
        if who and at.isdigit() and time.time() - int(at) < SINCE_S:
            asked.setdefault(url, []).append(who)
    recent += [f"  {by_url.get(url, '-')} {links.get(url, url)} re-requested review from {', '.join(sorted(who))}"
               for url, who in sorted(asked.items())]
    for name, lines in groups.items():
        if lines:
            out += [f"{name}:"] + ["  " + line for line in lines]
    if recent:
        out += ["since last look (24h):"] + recent
    return "\n".join(out)


def show(s, task, sent, url):
    """cos pr: a few lines on one PR's live state."""
    c = s["checks"]
    mergeable = f"mergeable: {s['mergeable']}"
    if s["mergeable"] == "CONFLICTING":
        mergeable += f" ({s['base']} @ {s['base_sha'][:7]})"
    lines = [f"{pr_link(s)} {s['branch']} @ {s['sha'][:7]} · {s['state'].lower()} · {mergeable}"]
    checks = f"checks: {c['pass']} pass, {len(c['failed'])} fail"
    if c["failed"]:
        checks += f" ({', '.join(f['name'] for f in c['failed'])})"
    lines.append(checks + f", {len(c['pending'])} pending")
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
            # cos start records the cos version there; compare only a commit SHA.
            if re.fullmatch(r"[0-9a-f]{7,40}", f["sha"]):
                ledger += " (matches head)" if s["sha"].startswith(f["sha"]) else " (not the head)"
        if f.get("after"):
            ledger += f" · after={f['after']}"
        lines.append(ledger)
    w = woken(s, sent, url) if s["flags"] else ""
    lines.append(f"state: {'+'.join(s['flags']) or s['next']}" + (f" → {w}" if w else ""))
    return "\n".join(lines)
