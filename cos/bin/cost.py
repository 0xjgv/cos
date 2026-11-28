#!/usr/bin/env python3
"""cos cost: what each PR cost in tokens and in your touches, from this machine's Claude Code transcripts.

  cos cost [--since <YYYY-MM-DD>] [--json]

It reads, whole, each transcript changed since the date (default: 7 days ago): <home>/projects/*/<session>.jsonl
and its <session>/subagents/*.jsonl, for each config home cos knows (CLAUDE_CONFIG_DIR or ~/.claude, and
COS_LEAD_CONFIG). Each API call, one per message id, is charged to the PR of the worktree and branch it ran in, from
its own record's cwd and gitBranch: a cwd inside a ledger task's worktree goes to that task's PR; any other needs a
cwd inside a known worktree on that PR's branch. The worktrees come from every ledger under the state root, done
tasks too, and from the PR objects in Restate (each subscriber's worktree, the branch of the PR's last read; one
admin SQL query). When two PRs share a worktree and branch, a call goes to the first opened that had not ended when
it ran. A call that matches no PR is counted in the cohort line, never guessed.

Per PR: its state, createdAt and merge or close from GitHub (one GraphQL call per owner); its tokens before and after
createdAt (all after when GitHub was not read) and inside wake windows (a WAKE receipt to the next human or peer
prompt, as cos distill's actions count them), in units (input 1, cache write 1.25, cache read 0.1, output 5); the
human and peer prompts charged the same way, WAKE packets, cos notices and task notifications left out; your
decisions (ledger decision events on its task, its PR object's); its WAKE receipts; and its rows in
<state root>/.sessions/stops.jsonl, blocked (nudges) or not (would_nudge). Then, over the PRs merged since the date:
median and p90 units, human prompts and decisions per PR, and the in-wakes share of their units; the units on PRs
closed unmerged since the date; and the cohort: every call read and its units, charged or on no PR's branch, then
the transcripts that could not be read and the codex sessions (a ledger task's lead_conversation or a PR subscriber),
whose calls are not counted.

An unreachable admin API, an unreadable ledger or stops.jsonl, or a failed gh read is one line each on stderr and
exit 1; the rest still prints. It writes nothing.

Runs under the system python3 (3.9); stdlib only.
"""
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
import effects
import ingress
import prstate

USAGE = "usage: cos cost [--since <YYYY-MM-DD>] [--json]"
FIELDS = {"input": "input_tokens", "cache_read": "cache_read_input_tokens",
          "cache_write": "cache_creation_input_tokens", "output": "output_tokens"}
WEIGHTS = {"input": 1, "cache_read": 0.1, "cache_write": 1.25, "output": 5}
# shortcut: 50 PRs per GraphQL query; raise it if one owner's PRs in a window outgrow a few queries.
CHUNK = 50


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
    """The rows (worktree, branch, pr, a ledger task's), decisions per PR, codex sessions and problems."""
    rows, decisions, codex, problems = [], Counter(), set(), []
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
                tasks.setdefault(t, {}).update(e["fields"])  # a cleared field is "", read as unset below
            elif e.get("kind") == "decision" and e.get("by") == "human":
                decided[t] += 1
        for t, f in tasks.items():
            conv = f.get("lead_conversation")
            if isinstance(conv, str) and conv.startswith("codex:") and (touched[t] or 0) >= since:
                codex.add(conv)
            pr = prstate.pr_key(f.get("pr"))
            if pr:
                decisions[pr] += decided[t]
                if worktree(f.get("worktree")):
                    rows.append((worktree(f["worktree"]), f.get("branch") or "", pr, True))
    for (kind, key), st in objects.items():
        pr = prstate.pr_key(key)
        if kind != "PR" or not pr:
            continue
        decisions[pr] += len(st["decisions"]) if isinstance(st.get("decisions"), list) else 0
        branch = (st.get("last") or {}).get("branch") if isinstance(st.get("last"), dict) else None
        for s in ingress.subscribers(st):
            if s["conv"].startswith("codex:"):
                codex.add(s["conv"])
            if worktree(s.get("worktree")) and isinstance(branch, str) and branch:
                rows.append((worktree(s["worktree"]), branch, pr, False))
    return rows, decisions, codex, problems


def lookup(rows, cwd, branch):
    """The PRs a record in cwd on branch ran for: the deepest ledger task worktree holding cwd, else the deepest
    known worktree holding cwd on this branch."""
    inside = [r for r in rows if cwd == r[0] or cwd.startswith(r[0] + "/")]
    for hits in ([r for r in inside if r[3]], [r for r in inside if r[1] == branch]):
        if hits:
            deep = max(len(r[0]) for r in hits)
            return sorted({r[2] for r in hits if len(r[0]) == deep})
    return []


def resolve(prs, at, gh):
    """The PR of prs a record at `at` ran for: with several, the first opened that had not ended by then."""
    if len(prs) < 2:
        return prs[0] if prs else None
    order = sorted(prs, key=lambda u: gh.get(u, {}).get("opened_at") or "")
    return next((u for u in order if at is None or (prstate.epoch(gh.get(u, {}).get("ended_at")) or math.inf) >= at),
                order[-1])


def transcripts(since):
    """Each session transcript changed since `since`, once."""
    found = {}
    for home in actions.homes():
        for f in sorted(glob.glob(os.path.join(glob.escape(home), "projects", "*", "*.jsonl"))):
            try:
                if os.path.getmtime(f) >= since:
                    found.setdefault(os.path.realpath(f), f)
            except OSError:
                continue
    return list(found.values())


def read(paths):
    """Each call by message id ({conv, cwd, branch, at, wake, usage}); the prompts that end a wake window and the
    WAKE receipts, each (cwd, branch, at, origin kind or PR number); and how many transcripts raised on read."""
    calls, prompts, receipts, unreadable = {}, [], [], 0
    for path in paths:
        conv, base = "claude-code:" + os.path.basename(path)[:-6], path[:-6]
        windows, waking, start, ids = [], False, None, set()
        for f in [path] + sorted(glob.glob(os.path.join(glob.escape(base), "subagents", "*.jsonl"))):
            try:
                recs = actions.lines(f)
            except OSError:
                unreadable += 1
                continue
            for r in recs:
                cwd, branch = str(r.get("cwd") or ""), str(r.get("gitBranch") or "")
                at = prstate.epoch(r.get("timestamp"))
                if f != path:  # a subagent's call is in a wake window by time; the main chain's by file order
                    wake = at is not None and any(s is not None and s <= at and (e is None or at < e)
                                                  for s, e in windows)
                else:
                    p = actions.prompt(r) if r.get("isSidechain") is not True else None
                    hdr = actions.WAKE.search(p[0]) if p else None
                    msg = actions.MESSAGE_ID.search(p[0]) if hdr else None
                    if hdr and (msg is None or msg[1] not in ids):  # one delivery shown twice is one receipt
                        ids.add(msg and msg[1])
                        receipts.append((cwd, branch, at, int(hdr[2])))
                        waking, start = True, start if waking else at
                    elif p and not hdr and actions.classify(p[0], p[1], None) == "end":
                        prompts.append((cwd, branch, at, p[1]))
                        if waking:
                            windows.append((start, at))
                        waking = False
                    wake = waking
                m = r.get("message")
                u = m.get("usage") if r.get("type") == "assistant" and isinstance(m, dict) else None
                if isinstance(u, dict) and isinstance(m.get("id"), str):
                    u = {k: u[v] if isinstance(u.get(v), int) else 0 for k, v in FIELDS.items()}
                    old = calls.setdefault(m["id"], {"conv": conv, "cwd": cwd, "branch": branch, "at": at,
                                                     "wake": wake, "usage": u})
                    if u["output"] > old["usage"]["output"]:  # an older Claude Code streamed partial counts
                        old["usage"] = u
            if f == path and waking:
                windows.append((start, None))
    return calls, prompts, receipts, unreadable


def github(urls):
    """{url: {state, opened_at, ended_at}} for each PR GitHub answered: one GraphQL call per owner and CHUNK PRs."""
    found, owners = {}, {}
    for url in sorted(urls):
        m = prstate.URL.search(url)
        owners.setdefault(m[1], []).append((url, m))
    for prs in owners.values():
        for first in range(0, len(prs), CHUNK):
            batch = prs[first:first + CHUNK]
            args = [a for i, (_, m) in enumerate(batch)
                    for a in ("-f", f"o{i}={m[1]}", "-f", f"r{i}={m[2]}", "-F", f"n{i}={m[3]}")]
            decl = ",".join(f"$o{i}:String!,$r{i}:String!,$n{i}:Int!" for i in range(len(batch)))
            body = " ".join(f"p{i}:repository(owner:$o{i},name:$r{i}){{pullRequest(number:$n{i})"
                            "{state createdAt mergedAt closedAt}}" for i in range(len(batch)))
            out = prstate.gh(batch[0][0], "api", "graphql", *args, "-f", f"query=query({decl}){{{body}}}",
                             partial=True)
            try:
                data = json.loads(out)["data"]
            except (TypeError, ValueError, KeyError):
                continue
            for i, (url, _) in enumerate(batch):
                try:
                    pr = data[f"p{i}"]["pullRequest"]
                    if pr["state"] in prstate.PR_STATES:
                        found[url] = {"state": pr["state"], "opened_at": pr.get("createdAt"),
                                      "ended_at": pr.get("mergedAt") or pr.get("closedAt")}
                except (TypeError, ValueError, KeyError, AttributeError):
                    continue
    return found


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


def show(rows, s, cohort, day):
    out = []
    for r in rows:
        t, p = r["tokens"], r["prompts"]
        out.append(f"{r['pr']} {r['state'] or 'unread'} units {units(r):,.0f} (before open "
                   f"{t['before_open']['units']:,.0f}, in wakes {t['in_wakes']['units']:,.0f}) calls "
                   f"{t['before_open']['calls'] + t['after_open']['calls']} prompts {p['human']} human {p['peer']} "
                   f"peer decisions {r['decisions']} wakes {r['wakes']} nudges {r['nudges']} would "
                   f"{r['would_nudge']} sessions {len(r['sessions'])}")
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
    rows, decisions, codex, bad = table(dirs, objects, since)
    problems += bad
    calls, prompts, receipts, unreadable = read(transcripts(since))
    places = {(c["cwd"], c["branch"]) for c in calls.values()} | {x[:2] for x in prompts + receipts}
    cands = {p: lookup(rows, *p) for p in places}
    wanted = {u for us in cands.values() for u in us}
    gh = github(wanted) if wanted else {}
    if wanted - set(gh):
        problems.append(f"gh: {len(wanted - set(gh))} of {len(wanted)} PRs not read, first {min(wanted - set(gh))}")
    out = {}

    def row(url):
        if url not in out:
            s = gh.get(url, {})
            out[url] = {"pr": url, "state": s.get("state"), "opened_at": s.get("opened_at"),
                        "ended_at": s.get("ended_at"), "sessions": set(),
                        "tokens": {k: tokens() for k in ("before_open", "after_open", "in_wakes")},
                        "prompts": {"human": 0, "peer": 0}, "decisions": decisions[url], "wakes": 0, "nudges": 0,
                        "would_nudge": 0}
        return out[url]
    cohort = {"calls": len(calls), "charged": tokens(), "no_pr": tokens()}
    for c in calls.values():
        url = resolve(cands[(c["cwd"], c["branch"])], c["at"], gh)
        add(cohort["charged" if url else "no_pr"], c["usage"])
        if url is None:
            continue
        r = row(url)
        opened = prstate.epoch(r["opened_at"])
        before = opened is not None and c["at"] is not None and c["at"] < opened
        add(r["tokens"]["before_open" if before else "after_open"], c["usage"])
        if c["wake"]:
            add(r["tokens"]["in_wakes"], c["usage"])
        r["sessions"].add(c["conv"])
    for cwd, branch, at, kind in prompts:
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
                  unreadable_transcripts=unreadable, unsupported_sessions=len(codex))
    day = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%d")
    s = summary(rows, since)
    print(json.dumps({"since": day, "rows": rows, "summary": s, "cohort": cohort, "problems": problems}, indent=2)
          if as_json else show(rows, s, cohort, day))
    for p in problems:
        print(f"cos cost: {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
