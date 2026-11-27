import contextlib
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
FRAGMENT = """fragment pr on PullRequest{
  state number title url author{login} headRefName headRefOid baseRefName baseRefOid updatedAt mergeable mergeStateStatus
  headRepository{nameWithOwner} mergedAt mergedBy{login}
  additions deletions changedFiles files(first:100){nodes{path additions deletions}}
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
# shortcut: diff.top ranks only the first 100 changed files; the totals cover them all.
DIFF_TOP = 5
CI_ROUNDS_ALERT = 3
LOG_LINES = 15
MAX_THREADS = 10
SINCE_S = 24 * 3600
NO_CHECKS_S = int(os.environ.get("COS_NO_CHECKS_S") or 120)
SETTLE_MAX_S = float(os.environ.get("COS_SETTLE_MAX_MIN") or 10) * 60
ENDED_KEPT_S = 7 * 24 * 3600
SCHEMA = 1
DIRECTORY_FILE = "directory-prs.json"
PR_STATES = ("OPEN", "CLOSED", "MERGED")
URL = re.compile(r"github\.com/([^/]+)/([^/]+)/pull/([0-9]+)")
CSI = r"(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]"
OSC = r"(?:\x1b\]|\x9d)[^\x07\x1b\x9c]*(?:\x07|\x1b\\|\x9c|$)"
TREE = re.compile(r"github\.com/([^/]+)/([^/]+)/tree/(.+)$")


# partial keeps the stdout of a failed call: a GraphQL error on one alias fails gh.
def gh(url, *args, timeout=60, partial=False):
    try:
        done = subprocess.run([str(HERE / "cos-gh"), url, *args], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 or partial else None


def derive(pr):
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
    ci = (rollup.get("state") or "SUCCESS") if rollup else "NONE"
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
    s = {"state": pr.get("state"), "number": pr.get("number"), "title": pr.get("title") or "",
         "url": pr.get("url") or "", "branch": pr.get("headRefName") or "", "sha": sha,
         "base": pr.get("baseRefName") or "", "base_sha": pr.get("baseRefOid") or "",
         "mergeable": pr.get("mergeable"), "merge_state": pr.get("mergeStateStatus"),
         "review": review or "NONE", "requested": [r for r in requested if r], "threads": threads,
         "rerequest": rerequest if pr.get("state") == "OPEN" else [],
         "checks": {"rollup": ci, "pass": passed, "failed": failed, "pending": pending},
         "updated_at": pr.get("updatedAt"), "committed_at": commit.get("committedDate"),
         "head_repo": (pr.get("headRepository") or {}).get("nameWithOwner") or "",
         "merged_at": pr.get("mergedAt"), "merged_by": (pr.get("mergedBy") or {}).get("login") or "",
         "diff": diff(pr)}
    on = {"conflict": s["mergeable"] == "CONFLICTING", "ci-failed": ci in ("FAILURE", "ERROR"),
          "changes-requested": any(changes_on_head) if changes_on_head else review == "CHANGES_REQUESTED",
          "review-threads": bool(threads)}
    s["comments"] = unanswered(pr, author, commit.get("committedDate"))
    on["pr-comments"] = bool(s["comments"])
    s["flags"] = [f for f in FLAGS if on[f]]
    settle(s, ci == "SUCCESS")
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
    elif s["ready"]:
        s["next"] = "human merges"
    else:
        s["next"] = "waiting on review"


def first_line(text):
    return (text or "").strip().split("\n")[0][:200]


def states(urls, lifecycle=()):
    full = dict.fromkeys(urls)
    found = dict.fromkeys([*full, *lifecycle])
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
                                   f"pullRequests(headRefName:$h{i},states:OPEN,first:10){{nodes{{...pr}}}}}}")
                else:
                    args += ["-F", f"n{i}={m[3]}"]
                    decl.append(f"$o{i}:String!,$r{i}:String!,$n{i}:Int!")
                    fields = "...pr" if url in full else "state url"
                    aliases.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{pullRequest(number:$n{i}){{{fields}}}}}")
            query = f"query({','.join(decl)}){{v:viewer{{login}} {' '.join(aliases)}}}"
            if any(url in full for url, _ in batch):
                query += "\n" + FRAGMENT
            out = gh(batch[0][0], "api", "graphql", *args, "-f", f"query={query}", partial=True)
            try:
                data = json.loads(out)["data"]
            except (TypeError, ValueError, KeyError):
                if len(batch) > 1:
                    for url, _ in batch:
                        found.update(states([url]) if url in full else states([], [url]))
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
                if url not in full:
                    if (isinstance(pr, dict) and pr.get("state") in PR_STATES
                            and pr_key(pr.get("url")) == pr_key(url)):
                        found[url] = {"url": pr["url"], "state": pr["state"]}
                    continue
                if not isinstance(pr, dict) or not pr.get("headRefOid"):
                    continue
                try:
                    s = derive(pr)
                except Exception as exc:
                    print(f"prstate: {url}: {exc!r}", file=sys.stderr)
                    continue
                s["url"] = s["url"] or url
                s["viewer"] = viewer
                found[url] = s
    return found


def state(url):
    return states([url])[url]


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


def load(path):
    try:
        data = json.loads(Path(path).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def pr_key(url):
    if not isinstance(url, str):
        return None
    match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/pull/([0-9]{1,20})/?(?:[?#].*)?", url,
                         re.IGNORECASE | re.ASCII)
    if match:
        return "https://github.com/{}/{}/pull/{}".format(match[1].lower(), match[2].lower(), int(match[3]))
    return None


def directory_cache(ledger):
    try:
        data = json.loads((Path(ledger) / DIRECTORY_FILE).read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or any(
            key != pr_key(key) or not isinstance(entry, dict)
            or ("state" in entry and (entry["state"] not in PR_STATES or epoch(entry.get("checked_at")) is None))
            for key, entry in data.items()):
        raise ValueError("invalid directory PR cache")
    return data


def snapshot_observations(snapshot):
    seen = {}
    for entry in (snapshot.get("prs") or {}).values():
        if not isinstance(entry, dict):
            continue
        key = pr_key(entry.get("task_url") or entry.get("url"))
        if (key and key == pr_key(entry.get("url")) and entry.get("state") in PR_STATES
                and epoch(entry.get("checked_at")) is not None):
            prior = seen.get(key, {})
            if entry["checked_at"] >= prior.get("checked_at", ""):
                seen[key] = {k: entry[k] for k in ("state", "checked_at")}
                seen[key]["read_failed"] = bool(entry.get("read_failed"))
    return seen


def directory_urls(board, cache):
    # Merges are final. Keep checking closes, including those whose tasks ended.
    return list(dict.fromkeys(key for url in board.get("pr_urls", ()) if (key := pr_key(url))
                              and cache.get(key, {}).get("state") != "MERGED"))


def observe_directory(ledger, cache, urls, read, snapshot):
    old = dict(cache)
    legacy = snapshot_observations(snapshot) if isinstance(snapshot.get("prs"), dict) else {}
    now = now_iso()
    for url in urls:
        key = pr_key(url)
        if key is None:
            continue
        observed = read.get(url) or read.get(key) or {}
        entry = cache.get(key, legacy.get(key, {}))
        confirmed = observed.get("state") in PR_STATES and pr_key(observed.get("url")) == key
        if confirmed:
            entry = {"state": observed["state"], "checked_at": now}
        cache[key] = dict(entry, attempted_at=now, read_failed=not confirmed)
    if cache != old:
        save(Path(ledger) / DIRECTORY_FILE, cache)


def refresh(snapshot, board, read=None):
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
            no_checks(s, old.get(tid) or {}, time.time())
    for tid, entry in old.items():
        at = epoch(entry.get("checked_at") or "")
        if tid not in prs and at and time.time() - at < ENDED_KEPT_S:
            prs[tid] = entry
    snap = {"schema": SCHEMA, "checked_at": checked, "cycle": cycle, "prs": prs}
    save(snapshot, snap)
    return snap


def no_checks(s, prev, now):
    """A PR with no checks counts as green NO_CHECKS_S after its head was first read with none; prev is the
    last read of it, now the read's time. Sets no_checks_since, kept while the head stays."""
    if (s.get("checks") or {}).get("rollup") != "NONE":
        return
    s["no_checks_since"] = (prev.get("sha") == s["sha"] and prev.get("no_checks_since")) or \
        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    if now - (epoch(s["no_checks_since"]) or now) >= NO_CHECKS_S:
        settle(s, True)


def save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=Path(path).parent, prefix=f".{Path(path).stem}.")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(data, indent=1) + "\n")
        os.replace(tmp, path)
    except BaseException:
        # A stop's SystemExit can land just after the rename; a failed unlink must not replace it.
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def log_tail(url, check_url, budget):
    m = re.search(r"/actions/runs/([0-9]+)/job/([0-9]+)", check_url or "")
    repo = URL.search(url)
    if not m or not repo or budget <= 0:
        return []
    out = gh(url, "run", "view", m[1], "--job", m[2], "--log-failed", "-R", f"{repo[1]}/{repo[2]}") or ""
    lines = [re.sub(r"^\S+Z ", "", line.split("\t")[-1]).rstrip() for line in out.splitlines()]
    return [line for line in lines if line.strip()][-budget:]


def wake_header(s):
    return f"WAKE {'+'.join(s['flags'])} · PR #{s['number']} @ {s['sha'][:7]}"


def packet(s, ci_round=0):
    lines = [wake_header(s)]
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
    return (f"round {k}: the same checks failed on your last head too; reproduce the failure locally before "
            "the next push" + ("; the chief has been told" if k >= CI_ROUNDS_ALERT else ""))


def ci_rounds(sent, task, url):
    try:
        m = json.loads(sent.get(f"ci-rounds:{task}") or "null")
    except ValueError:
        return None
    ok = isinstance(m, dict) and m.get("pr") == url and isinstance(m.get("round"), int) \
        and isinstance(m.get("sha"), str) and isinstance(m.get("failed"), list)
    return m if ok else None


def evidence(sent, url):
    try:
        m = json.loads(sent.get(f"{url}:evidence") or "null")
    except ValueError:
        return None
    ok = isinstance(m, dict) and m.get("pr") == url and isinstance(m.get("key"), str) \
        and isinstance(m.get("sha"), str) and isinstance(m.get("ok"), bool) and isinstance(m.get("lines"), list)
    return m if ok else None


def focus(ev):
    ev = ev or {}
    return "".join(f"; review {x}" for x in ev.get("review") or []) + \
        "".join(f"; unproven: {x}" for x in ev.get("unproven") or [])


def escalated(s, sent, task, url):
    m, sha = ci_rounds(sent, task, url), s["sha"][:7]
    told = [kind for kind in ("unresolved", "ci-rounds")
            if any(k.startswith(f"alert:{kind}:{task}@") and str(v).isdigit() for k, v in sent.items())]
    return (f", ci round {m['round']}" if m and m["round"] >= 2 and m["sha"][:7] == sha else "") + \
        (f", chief told: {' '.join(told)}" if told else "")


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


def woken(s, sent, url):
    key, at = sent.get(f"{url}:wake") or "", sent.get(f"{url}:woken-at") or ""
    if not key or not at.isdigit():
        return ""
    since = "no push since" if key.split("/")[0] == s["sha"] else "pushed since"
    return f"lead woken {ago(time.time() - int(at))} ago, {since}"


def pr_link(s):
    return f"[#{s['number']} {s['title']}]({s['url']})"


def inbox_line(inbox):
    counts = sorted(inbox.items()) if isinstance(inbox, dict) else []
    return "inbox: " + (", ".join(f"{k} {v}" for k, v in counts) or "empty")


def one_line(text):
    text = re.sub(f"{CSI}|{OSC}", "", str(text or ""))
    return " ".join("".join(c for c in text if c.isprintable() or c.isspace()).split())[:200]


def snapshot_line(snap):
    at = epoch(snap.get("checked_at") or "")
    return (f"snapshot: {ago(time.time() - at)} old ({snap['checked_at']})" if at else
            "snapshot: none yet; run cos board --live, or keep cos heartbeat running")


def board(prs, sent, live, rows, inbox=None, activity=None):
    """The board after its header: prs maps a task to its PR's read (with task_url and checked_at), sent holds the
    heartbeat's marks, live names the tasks whose lead has a pane, activity maps a task to (pane state, prompt)."""
    live = f" {live} "
    out = [inbox_line(inbox)]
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
            if re.fullmatch(r"[0-9a-f]{7,40}", f["sha"]):
                ledger += " (matches head)" if s["sha"].startswith(f["sha"]) else " (not the head)"
        if f.get("after"):
            ledger += f" · after={f['after']}"
        lines.append(ledger)
    w = woken(s, sent, url) if s["flags"] else ""
    lines.append(f"state: {'+'.join(s['flags']) or s['next']}" + (f" → {w}" if w else ""))
    return "\n".join(lines)
