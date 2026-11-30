#!/usr/bin/env python3
"""cos cost: what each PR cost in tokens and in your touches, from this machine's Claude Code transcripts.

  cos cost [--since <YYYY-MM-DD>] [--json]

It reads, whole, each transcript changed since the date (default: 7 days ago): <home>/projects/*/<session>.jsonl and its
<session>/subagents/*.jsonl, for each config home cos knows (CLAUDE_CONFIG_DIR or ~/.claude, and COS_LEAD_CONFIG). Each
API call, one per message id, is charged to the PR of the worktree and branch it ran in, from its own record's cwd and
gitBranch: a cwd inside a ledger task's worktree goes to that task's PR when the call ran on the task's branch or on
none of its own (its repository's default, origin/HEAD, else main and master; a detached HEAD; none), as a lead's first
calls do before its branch exists; any other needs a cwd inside a known worktree on that PR's branch. The repository is
the nearest ancestor of the cwd that holds .git (of the path before /.worktrees/ for a worktree since removed). The
worktrees come from every ledger under the state root, done tasks too, and from the PR objects in Restate (each
subscriber's worktree, the branch of the PR's last read; one admin SQL query). A call they do not place, on a branch of
its own, goes to a PR GitHub names for that branch in its repository's origin remote's GitHub repo; a fork's PR from a
branch of the same name is not one. A call they do not place on the default branch or none in a worktree under
<root>/.worktrees/ is looked up by the worktree's branch, since Claude Code keeps the branch a session started on: git's
while the directory exists, else the longest path prefix after .worktrees/ GitHub has a PR for (wt-impl names a worktree
after its branch). Of the PRs that place a call, it goes to the first opened that had not ended when it ran (work before
a PR opens is its own), else to the last that ended within AFTER_END (a day) before it. A call that matches no PR is
counted in the cohort line, never guessed: a directory gone, a repository with no GitHub origin, a branch with no PR or
not read, or a PR that ended longer ago.

Per PR: its state, createdAt and merge or close from GitHub (one GraphQL call per owner and CHUNK PRs and branches, the
branches' PRs read in the same answer); its tokens before and after createdAt (all after when GitHub was not read) and
inside wake windows (a WAKE receipt to the next human or peer prompt, as cos distill's actions count them), in units
(input 1, cache write 1.25, cache read 0.1, output 5); the human and peer prompts charged the same way, WAKE packets,
cos notices and task notifications left out; your decisions (ledger decision events on its task, its PR object's); its
WAKE receipts (a prompt or receipt counted once by its record's uuid, since a forked transcript copies its parent's);
and its rows in <state root>/.sessions/stops.jsonl, blocked (nudges) or not (would_nudge); and its PR object's acks.
Then, over the PRs merged since the date: median and p90 units, human prompts and decisions per PR, and the in-wakes
share of their units; the units on PRs closed unmerged since the date; and the cohort: every call read and its units,
charged or on no PR's branch, then the transcripts that could not be read and the codex sessions (a ledger task's
lead_conversation or a PR subscriber), whose calls are not counted; then the five places (repository root, else cwd, and
branch) with the most units on no PR's branch.

An unreachable admin API, an unreadable ledger or stops.jsonl, or a failed gh read is one line each on stderr and
exit 1 (a repository or PR GitHub says does not exist is an answer with no PR, not a failed read); the rest still
prints, and the text report ends with a line that says it is incomplete. It writes nothing.

Runs under the system python3 (3.9); stdlib only.
"""
import functools
import glob
import json
import math
import os
import statistics
import sys
import time
from collections import Counter
from datetime import datetime, timezone

import actions
import claim
import effects
import ingress
import prstate

USAGE = "usage: cos cost [--since <YYYY-MM-DD>] [--json]"
FIELDS = {"input": "input_tokens", "cache_read": "cache_read_input_tokens",
          "cache_write": "cache_creation_input_tokens", "output": "output_tokens"}
WEIGHTS = {"input": 1, "cache_read": 0.1, "cache_write": 1.25, "output": 5}
# shortcut: 50 PRs or branches per GraphQL query and 10 PRs per branch; raise them if one owner's outgrow a few
# queries or a branch is reused more often.
CHUNK = 50
# shortcut: a session's calls up to a day after its PR ended are that PR's (the merge notice, cos close); a branch
# reused within that day with no PR of its own yet goes to the old one. Shorten it if that shows up in the report.
AFTER_END = 86400


def tokens():
    return dict.fromkeys(("calls", *FIELDS, "units"), 0)


def add(t, usage):
    t["calls"] += 1
    for k in FIELDS:
        t[k] += usage[k]
    t["units"] = round(sum(w * t[k] for k, w in WEIGHTS.items()), 2)


def worktree(path):
    path = path.rstrip("/") if isinstance(path, str) else ""
    return path if os.path.isabs(path) else ""


def table(dirs, objects, since):
    """The rows (worktree, branch, pr, a ledger task's), decisions and acks per PR, codex sessions and problems."""
    rows, decisions, acks, codex, problems = [], Counter(), Counter(), set(), []
    for d in dirs:
        try:
            events = actions.lines(os.path.join(d, "events.jsonl"))
        except OSError as exc:
            problems.append(f"ledger {d}: {exc}")
            continue
        tasks, decided, touched = {}, Counter(), {}
        for e in events:
            t = e.get("task")
            if not isinstance(t, str):
                continue
            touched[t] = prstate.epoch(e.get("at"))
            if e.get("kind") == "set" and isinstance(e.get("fields"), dict):
                tasks.setdefault(t, {}).update(e["fields"])
            elif e.get("kind") == "decision" and e.get("by") == "human":
                decided[t] += 1
        for t, f in tasks.items():
            conv = f.get("lead_conversation")
            if isinstance(conv, str) and conv.startswith("codex:") and (touched[t] or 0) >= since:
                codex.add(conv)
            pr = prstate.pr_key(f.get("pr"))
            if pr:
                decisions[pr] += decided[t]
                if wt := worktree(f.get("worktree")):
                    rows.append((wt, f.get("branch") or "", pr, True))
    for (kind, key), st in objects.items():
        pr = prstate.pr_key(key)
        if kind != "PR" or not pr:
            continue
        decisions[pr] += len(st["decisions"]) if isinstance(st.get("decisions"), list) else 0
        acks[pr] += len(st["acks"]) if isinstance(st.get("acks"), list) else 0
        branch = st["last"].get("branch") if isinstance(st.get("last"), dict) else None
        for s in ingress.subscribers(st):
            if s["conv"].startswith("codex:"):
                codex.add(s["conv"])
            if (wt := worktree(s.get("worktree"))) and isinstance(branch, str) and branch:
                rows.append((wt, branch, pr, False))
    return rows, decisions, acks, codex, problems


def lookup(rows, cwd, branch, bare):
    """The PRs a record in cwd on branch ran for: the deepest ledger task worktree holding cwd on this branch, or on
    any when the record's is bare (its repository's default, a detached HEAD or none, as a lead's first calls before
    its branch exists), else the deepest known worktree holding cwd on this branch."""
    inside = [r for r in rows if cwd == r[0] or cwd.startswith(r[0] + "/")]
    for hits in ([r for r in inside if r[3] and (bare or r[1] == branch)], [r for r in inside if r[1] == branch]):
        if hits:
            deep = max(len(r[0]) for r in hits)
            return sorted({r[2] for r in hits if len(r[0]) == deep})
    return []


def checkout(cwd):
    """The repository root of cwd: its nearest ancestor holding .git, or for a removed worktree that of the path before
    /.worktrees/; "" for a directory gone or in no repository."""
    here = cwd if os.path.isdir(cwd) else cwd.split("/.worktrees/")[0]
    if not os.path.isabs(here) or not os.path.isdir(here):
        return ""
    while not os.path.exists(os.path.join(here, ".git")):
        if here == os.path.dirname(here):
            return ""
        here = os.path.dirname(here)
    return here


@functools.lru_cache(maxsize=None)
def current(cwd):
    return claim.git(cwd, "branch", "--show-current") or ""


def moved(cwd, root, default):
    """The branches, shortest first, a call recorded on its repository's default branch or none ran on in a worktree
    under <root>/.worktrees/, since Claude Code keeps the branch a session started on: git's (one call per directory)
    while the worktree exists, else each path prefix after .worktrees/."""
    if "/.worktrees/" not in cwd:
        return []
    if os.path.isdir(cwd):
        names = [current(cwd)] if "/.worktrees/" in root else []
    else:
        # shortcut: wt-impl's <root>/.worktrees/<branch>; a removed worktree named apart from its branch is not found.
        # Record each worktree's branch when it is made if that shows up in the report.
        parts = cwd.split("/.worktrees/", 1)[1].split("/")
        names = ["/".join(parts[:n]) for n in range(1, len(parts) + 1)]
    return [b for b in names if b not in ("", "HEAD", *default)]


def resolve(prs, at, gh):
    """The PR of prs a record at `at` ran for: the first opened that had not ended by then (work before a PR opens
    is its own), else the last to end within AFTER_END before it; None for a record later than that."""
    ended = {u: prstate.epoch(gh.get(u, {}).get("ended_at")) for u in prs}
    order = sorted(prs, key=lambda u: gh.get(u, {}).get("opened_at") or "")
    live = [u for u in order if at is None or ended[u] is None or ended[u] >= at]
    return live[0] if live else max((u for u in prs if at <= ended[u] + AFTER_END), key=ended.get, default=None)


def transcripts(since, homes=None):
    """Each session transcript changed since `since`, once, under each home (default: actions.homes())."""
    found = {}
    for home in actions.homes() if homes is None else homes:
        for f in sorted(glob.glob(os.path.join(glob.escape(home), "projects", "*", "*.jsonl"))):
            try:
                if os.path.getmtime(f) >= since:
                    found.setdefault(os.path.realpath(f), f)
            except OSError:
                continue
    return list(found.values())


def read(paths, text=False):
    """Each call by message id ({conv, cwd, branch, at, wake, usage}); the prompts that end a wake window, each
    (cwd, branch, at, origin kind, and with `text` {uuid, conv, text, suggestion, prev}, prev the agent's last reply
    before it, else None), and the WAKE receipts, each (cwd, branch, at, PR number), each once by its record's uuid,
    since a forked transcript copies its parent's; and how many transcripts raised on read. A main-chain call is in a wake window by
    file order, a subagent's by its time, since its records sit in a file of their own."""
    calls, prompts, receipts, unreadable, uuids = {}, [], [], 0, set()
    for path in paths:
        conv, base = "claude-code:" + os.path.basename(path)[:-6], path[:-6]
        windows, waking, start, ids, reply, reply_id = [], False, None, set(), "", None
        for f in [path] + sorted(glob.glob(os.path.join(glob.escape(base), "subagents", "*.jsonl"))):
            try:
                recs = actions.lines(f)
            except OSError:
                unreadable += 1
                continue
            subagent = f != path
            for r in recs:
                cwd, branch = str(r.get("cwd") or ""), str(r.get("gitBranch") or "")
                at = prstate.epoch(r.get("timestamp"))
                if subagent:
                    wake = at is not None and any(s is not None and s <= at and (e is None or at < e)
                                                  for s, e in windows)
                else:
                    p = actions.prompt(r) if r.get("isSidechain") is not True else None
                    hdr = actions.WAKE.search(p[0]) if p else None
                    msg = actions.MESSAGE_ID.search(p[0]) if hdr else None
                    uuid = r.get("uuid") if isinstance(r.get("uuid"), str) else None
                    new = uuid is None or uuid not in uuids
                    uuids.add(uuid)
                    if hdr and (msg is None or msg[1] not in ids):  # one delivery shown twice is one receipt
                        ids.add(msg and msg[1])
                        if new:
                            receipts.append((cwd, branch, at, int(hdr[2])))
                        waking, start = True, start if waking else at
                    elif p and not hdr and actions.classify(p[0], p[1], None) == "end":
                        if new:
                            prompts.append((cwd, branch, at, p[1], {
                                "uuid": uuid, "conv": conv, "text": p[0], "prev": reply,
                                "suggestion": r.get("promptSource") == "suggestion_accepted"} if text else None))
                        if waking:
                            windows.append((start, at))
                        waking = False
                    wake = waking
                m = r.get("message")
                if text and not subagent and r.get("type") == "assistant" and r.get("isSidechain") is not True \
                        and isinstance(m, dict) and isinstance(m.get("content"), list):
                    said = [b["text"] for b in m["content"] if isinstance(b, dict) and b.get("type") == "text"
                            and isinstance(b.get("text"), str)]
                    if said:  # one reply streams one record per block, all under its message id
                        reply = (reply + "\n" if m.get("id") == reply_id else "") + "\n".join(said)
                        reply_id = m.get("id")
                u = m.get("usage") if r.get("type") == "assistant" and isinstance(m, dict) else None
                if isinstance(u, dict) and isinstance(m.get("id"), str):
                    u = {k: u[v] if isinstance(u.get(v), int) else 0 for k, v in FIELDS.items()}
                    old = calls.setdefault(m["id"], {"conv": conv, "cwd": cwd, "branch": branch, "at": at,
                                                     "wake": wake, "usage": u})
                    if u["output"] > old["usage"]["output"]:  # an older Claude Code streamed partial counts
                        old["usage"] = u
            if not subagent and waking:
                windows.append((start, None))
    return calls, prompts, receipts, unreadable


def github(keys):
    """{url: {state, opened_at, ended_at}} for each PR GitHub answered ({} for one it says does not exist) and
    {tree: [url, ...]} for each branch it answered ([] in a repository it says does not exist), a key a PR URL or a
    branch's https://github.com/<owner>/<repo>/tree/<branch>: one GraphQL call per owner and CHUNK keys."""
    found, heads, owners = {}, {}, {}
    for key in sorted(keys):
        m = prstate.TREE.search(key) or prstate.URL.search(key)
        owners.setdefault(m[1], []).append((key, m))
    for keyed in owners.values():
        for first in range(0, len(keyed), CHUNK):
            batch = keyed[first:first + CHUNK]
            args, decl, body = [], [], []
            for i, (_, m) in enumerate(batch):
                tree = m.re is prstate.TREE
                args += ["-f", f"o{i}={m[1]}", "-f", f"r{i}={m[2]}", *(("-f", f"h{i}={m[3]}") if tree else
                                                                     ("-F", f"n{i}={m[3]}"))]
                decl.append(f"$o{i}:String!,$r{i}:String!," + (f"$h{i}:String!" if tree else f"$n{i}:Int!"))
                body.append(f"p{i}:repository(owner:$o{i},name:$r{i}){{" + (
                    f"pullRequests(headRefName:$h{i},first:10){{nodes{{url headRepository{{nameWithOwner}} "
                    "state createdAt mergedAt closedAt}}" if tree else
                    f"pullRequest(number:$n{i}){{state createdAt mergedAt closedAt}}") + "}")
            out = prstate.gh(batch[0][0], "api", "graphql", *args, "-f",
                             f"query=query({','.join(decl)}){{{' '.join(body)}}}", partial=True)
            try:
                reply = json.loads(out)
                data = reply["data"]
                missing = {e["path"][0] for e in reply.get("errors") or () if e.get("type") == "NOT_FOUND"
                           and e.get("path")} if isinstance(data, dict) else set()
            except (TypeError, ValueError, KeyError, AttributeError, IndexError):
                continue
            for i, (key, m) in enumerate(batch):
                tree = m.re is prstate.TREE
                try:
                    if f"p{i}" in missing:
                        got = {} if tree else {key: {}}
                    else:
                        repo = data[f"p{i}"]
                        nodes = {prstate.pr_key(n.get("url")): n for n in
                                 prstate.own(repo["pullRequests"]["nodes"], f"{m[1]}/{m[2]}")} \
                            if tree else {key: repo["pullRequest"]}
                        got = {u: {"state": pr["state"], "opened_at": pr.get("createdAt"),
                                   "ended_at": pr.get("mergedAt") or pr.get("closedAt")}
                               for u, pr in nodes.items() if u and pr["state"] in prstate.PR_STATES}
                except (TypeError, ValueError, KeyError, AttributeError):
                    continue
                found.update(got)
                if tree:
                    heads[key] = sorted(got)
    return found, heads


def units(r):
    return round(r["tokens"]["before_open"]["units"] + r["tokens"]["after_open"]["units"], 2)


def spread(xs):
    xs = sorted(xs)
    return {"median": statistics.median(xs), "p90": xs[math.ceil(0.9 * len(xs)) - 1]} if xs else \
        {"median": None, "p90": None}


def summary(rows, since):
    def ended(state):
        return [r for r in rows if r["state"] == state and (prstate.epoch(r["ended_at"]) or 0) >= since]
    merged, closed = ended("MERGED"), ended("CLOSED")
    total = sum(units(r) for r in merged)
    return {"merged": len(merged), "units": spread([units(r) for r in merged]),
            "human_prompts": spread([r["prompts"]["human"] for r in merged]),
            "decisions": spread([r["decisions"] for r in merged]),
            "in_wakes_share": round(sum(r["tokens"]["in_wakes"]["units"] for r in merged) / total, 3)
            if total else None,
            "closed_unmerged": {"prs": len(closed), "units": round(sum(units(r) for r in closed), 2)}}


def num(x, spec="g"):
    return "-" if x is None else format(x, spec)


def tilde(path):
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path == home or path.startswith(home + "/") else path


def show(rows, s, cohort, day, problems):
    out = []
    for r in rows:
        t, p = r["tokens"], r["prompts"]
        out.append(f"{r['pr']} {r['state'] or 'unread'} units {units(r):,.0f} (before open "
                   f"{t['before_open']['units']:,.0f}, in wakes {t['in_wakes']['units']:,.0f}) calls "
                   f"{t['before_open']['calls'] + t['after_open']['calls']} prompts {p['human']} human {p['peer']} "
                   f"peer decisions {r['decisions']} wakes {r['wakes']} nudges {r['nudges']} would "
                   f"{r['would_nudge']} acks {r['acks']} sessions {len(r['sessions'])}")
    u, h, d, share = s["units"], s["human_prompts"], s["decisions"], s["in_wakes_share"]
    c, n = cohort["charged"], cohort["no_pr"]
    out += [f"merged since {day}: PRs {s['merged']}, units per PR median {num(u['median'], ',.0f')} p90 "
            f"{num(u['p90'], ',.0f')}, human prompts median {num(h['median'])} p90 {num(h['p90'])}, decisions median "
            f"{num(d['median'])} p90 {num(d['p90'])}, in wakes {num(share, '.1%')} of their units",
            f"closed unmerged since {day}: PRs {s['closed_unmerged']['prs']}, units "
            f"{s['closed_unmerged']['units']:,.0f}",
            f"cohort: calls read {cohort['calls']} ({cohort['units']:,.0f} units) = charged to a PR {c['calls']} "
            f"({c['units']:,.0f} units) + on no PR's branch {n['calls']} ({n['units']:,.0f} units); not counted: "
            f"unreadable transcripts {cohort['unreadable_transcripts']}, sessions in an unsupported harness "
            f"{cohort['unsupported_sessions']}"]
    out += [f"on no PR's branch: {tilde(p['dir'])} {p['branch'] or '-'}, calls {p['calls']} ({p['units']:,.0f} units)"
            for p in cohort["no_pr_top"]]
    if problems:
        out.append(f"incomplete: {len(problems)} read{'s' * (len(problems) > 1)} failed, so PRs or their state are "
                   "missing above; stderr names each")
    return "\n".join(out)


def parse(argv):
    """(since as epoch seconds, --json), or None for bad usage."""
    since, as_json, args = None, False, list(argv)
    while args:
        a = args.pop(0)
        if a == "--json" and not as_json:
            as_json = True
        elif a == "--since" and since is None and args:
            try:
                since = datetime.strptime(args.pop(0), "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                return None
        else:
            return None
    return (time.time() - 7 * 86400 if since is None else since), as_json


def main(argv):
    parsed = parse(argv)
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return 2
    since, as_json = parsed
    root, dirs = effects.ledgers()
    problems = []
    try:
        objects = ingress.objects("PR")
    except ingress.Error as exc:
        objects = {}
        problems.append(f"restate: unreachable: {exc}")
    rows, decisions, acks, codex, bad = table(dirs, objects, since)
    problems += bad
    calls, prompts, receipts, unreadable = read(transcripts(since))
    places = {(c["cwd"], c["branch"]) for c in calls.values()} | {x[:2] for x in prompts + receipts}
    roots = {cwd: checkout(cwd) for cwd, _ in places}
    origins = {r: (claim.github_repo(r, "origin"), claim.defaults(r, "origin")) for r in set(roots.values()) if r}
    cands, trees = {}, {}
    for cwd, branch in places:
        repo, default = origins.get(roots[cwd], ("", ["main", "master"]))
        bare = branch in ("", "HEAD", *default)
        cands[(cwd, branch)] = lookup(rows, cwd, branch, bare)
        if not cands[(cwd, branch)] and repo:
            names = moved(cwd, roots[cwd], default) if branch in ("", *default) else [] if bare else [branch]
            trees[(cwd, branch)] = [f"https://github.com/{repo}/tree/{b}" for b in names]
    wanted, branches = {u for us in cands.values() for u in us}, {t for ts in trees.values() for t in ts}
    gh, heads = github(wanted | branches)
    for p, ts in trees.items():
        cands[p] = next((heads[t] for t in reversed(ts) if heads.get(t)), [])
    for what, asked, got in (("PRs", wanted, gh), ("branches", branches, heads)):
        lost = asked - set(got)
        if lost:
            problems.append(f"gh: {len(lost)} of {len(asked)} {what} not read, first {min(lost)}")
    out = {}

    def row(url):
        if url not in out:
            s = gh.get(url, {})
            out[url] = {"pr": url, "state": s.get("state"), "opened_at": s.get("opened_at"),
                        "ended_at": s.get("ended_at"), "sessions": set(),
                        "tokens": {k: tokens() for k in ("before_open", "after_open", "in_wakes")},
                        "prompts": {"human": 0, "peer": 0}, "decisions": decisions[url], "wakes": 0, "nudges": 0,
                        "would_nudge": 0, "acks": acks[url]}
        return out[url]
    cohort, nowhere = {"calls": len(calls), "charged": tokens(), "no_pr": tokens()}, {}
    for c in calls.values():
        url = resolve(cands[(c["cwd"], c["branch"])], c["at"], gh)
        add(cohort["charged" if url else "no_pr"], c["usage"])
        if url is None:
            add(nowhere.setdefault((roots.get(c["cwd"]) or c["cwd"], c["branch"]), tokens()), c["usage"])
            continue
        r = row(url)
        opened = prstate.epoch(r["opened_at"])
        before = opened is not None and c["at"] is not None and c["at"] < opened
        add(r["tokens"]["before_open" if before else "after_open"], c["usage"])
        if c["wake"]:
            add(r["tokens"]["in_wakes"], c["usage"])
        r["sessions"].add(c["conv"])
    for cwd, branch, at, kind, _ in prompts:
        url = resolve(cands[(cwd, branch)], at, gh)
        if url:
            row(url)["prompts"][kind] += 1
    for cwd, branch, at, number in receipts:
        url = resolve(cands[(cwd, branch)], at, gh)
        if url and url.endswith(f"/pull/{number}"):
            row(url)["wakes"] += 1
    try:
        stops = actions.lines(os.path.join(root, ".sessions", "stops.jsonl"))
    except OSError as exc:
        stops = []
        problems.append(f"stops.jsonl: {exc}")
    for s in stops:
        url = prstate.pr_key(s.get("pr"))
        if url in out and isinstance(s.get("blocked"), bool):
            out[url]["nudges" if s["blocked"] else "would_nudge"] += 1
    rows = sorted(out.values(), key=lambda r: (-units(r), r["pr"]))
    for r in rows:
        r["sessions"] = sorted(r["sessions"])
    cohort.update(units=round(cohort["charged"]["units"] + cohort["no_pr"]["units"], 2),
                  no_pr_top=[{"dir": d, "branch": b, "calls": t["calls"], "units": t["units"]} for (d, b), t in
                             sorted(nowhere.items(), key=lambda x: (-x[1]["units"], x[0]))[:5]],
                  unreadable_transcripts=unreadable, unsupported_sessions=len(codex))
    day = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%d")
    s = summary(rows, since)
    print(json.dumps({"since": day, "rows": rows, "summary": s, "cohort": cohort, "problems": problems}, indent=2)
          if as_json else show(rows, s, cohort, day, problems))
    for p in problems:
        print(f"cos cost: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
