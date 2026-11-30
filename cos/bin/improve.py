#!/usr/bin/env python3
"""cos improve: Phase 0's instruments from docs/recursive-self-improvement.md, from this machine's transcripts.

usage: cos improve metrics [--weeks <n>]
       cos improve mine [--days <n>] [--max-budget-usd <usd>] [--batch <n>]
       cos improve sample [--seed <n>]
       cos improve score <sample file>

A typed turn is a human prompt as cos cost counts it (cost.read: origin kind human, not a tool result, a WAKE packet,
a cos notice or a task notification), its text not empty once <system-reminder> and <reason-message> blocks are cut;
peer prompts are not. One accepted from Claude Code's suggestion (promptSource suggestion_accepted) is a typed turn
too, counted apart as well. Transcripts come from cos cost's homes plus ~/.claude.

A turn or call is product when its repository (the nearest ancestor of its cwd, before /.worktrees/, holding .git,
else that path) is named in the product list and it ran off the default branch: a branch other than main, master,
HEAD or none, or a cwd under /.worktrees/ (Claude Code keeps the branch a session started on). The list is
${XDG_CONFIG_HOME:-~/.config}/cos/improve.json, {"product": ["<owner>/<repo>", ...]}, default Corgea/doghouse and
Corgea/test-doghouse; a local repository matches by its directory name.

metrics writes <state root>/improve/metrics/<ISO week>.json for each of the last n complete ISO weeks (UTC, default
4): how much of the week the transcripts cover (full, partial or none, from the first API call read), product turns,
overhead turns, accepted suggestions, merged product changes and PRs, product turns per change for the week and the
4 weeks to it (none unless the transcripts cover all 4), and the guardrails: product PRs reverted or hot-fixed within
14 days of merging, reviews requesting changes per merged product PR, and token units (cos cost's weights) on product
and overhead calls.
A change is one merged task: merged product PRs join when one's body links another in a different repository (a
test-doghouse PR naming its doghouse PR) or their titles or branches share a ticket key (COR-123); it lands in the
week its last PR merged. The PRs come from one paginated GitHub search per product repository, as its owner's gh
user (cos-gh).

mine labels each typed turn of the last n days (default 14) not yet in <state root>/improve/turns.jsonl, and each
`ledger say "lesson: ..."` not yet in lessons.jsonl, with one `claude -p` per batch on Sonnet: a type (new-task,
question, approval, correction, other), and for a correction or lesson what the agent did, what was wanted, the rule
broken (file:line from the global and repository CLAUDE.md and AGENTS.md shown to it, else none), a theme and a
draft replay case. It stops before a batch once the run spent --max-budget-usd (default 5), passing what is left to
each call, and prints the counts by type and theme over the window and the run's cost.

sample writes <state root>/improve/sample-<date>.jsonl: 50 turns the miner labeled correction and 50 it did not
(fewer when there are fewer), each with its stratum's size, and an empty `label` for you to set to a type. score reads
one and prints precision and recall on corrections, recall weighted by stratum size, since the sample oversamples
corrections; the gate passes only once every sampled row has a label.

Everything it writes stays under <state root>/improve/, since turns quote customer code. Runs under the system
python3 (3.9); stdlib only.
"""
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import actions
import claim
import cost
import effects
import identities
import prstate

USAGE = __doc__.split("\n\n")[1]
DEFAULT_PRODUCT = ["Corgea/doghouse", "Corgea/test-doghouse"]
TYPES = ("new-task", "question", "approval", "correction", "other")
THEMES = ("Misread intent or requirement", "UI defects Juan found himself", "Wrong cost, quality or scope tradeoff",
          "Claimed without reading or verifying", "PR body or evidence missing", "Wrong workflow step",
          "Wrong judgment in output", "Broken query, or asked Juan to run it", "Stopped with CI red", "Too verbose")
MODEL = "claude-sonnet-5-5"
INJECTED = re.compile(r"<(system-reminder|reason-message)\b[^>]*>.*?</\1>", re.S)
LINEAR = re.compile(r"linear\.app/[\w.-]+/issue/([A-Za-z]{2,6}-\d+)")
TITLE_KEY = re.compile(r"^\[?([A-Z]{2,6}-\d{3,})\b")
BRANCH_KEY = re.compile(r"^(?:[\w.-]+/)?([A-Za-z]{2,6}-\d{3,})(?:-|$)")
LINK = re.compile(r"(?:github\.com/|\b)([\w.-]+/[\w.-]+)(?:/pull/|#)(\d+)")
REVERTS = re.compile(r"\bReverts? ([\w.-]+/[\w.-]+)?#(\d+)")
HOTFIX = re.compile(r"hot-?fix", re.I)
WEEK_S, AFTER = 7 * 86400, 14 * 86400
MIN_USD = 0.01  # a call passed less than this would stop before labeling anything
TEXT_MAX, PREV_MAX, RULE_LINES = 3000, 1500, 300
SEARCH = """query($q:String!,$after:String){search(query:$q,type:ISSUE,first:100,after:$after){
pageInfo{hasNextPage endCursor} nodes{... on PullRequest{url number title body headRefName mergedAt
repository{nameWithOwner} reviews(states:CHANGES_REQUESTED){totalCount}}}}}"""


def state():
    return os.path.join(claim.state_root(), "improve")


def product_repos():
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "cos", "improve.json")
    try:
        with open(path) as fh:
            listed = json.load(fh)["product"]
    except FileNotFoundError:
        return DEFAULT_PRODUCT
    except (ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"cos improve: {path}: {exc!r}")
    if not isinstance(listed, list) or not all(isinstance(x, str) and x.count("/") == 1 for x in listed):
        raise SystemExit(f"cos improve: {path}: product must be a list of <owner>/<repo>")
    return listed


def repo_name(cwd):
    base = cwd.split("/.worktrees/")[0]
    return os.path.basename(cost.checkout(base) or base)


def is_product(cwd, branch, names):
    return repo_name(cwd).lower() in names and (branch not in ("", "HEAD", "main", "master") or "/.worktrees/" in cwd)


def homes():
    return sorted(set(actions.homes()) | {os.path.expanduser("~/.claude")})


def read(since):
    """(the typed turns since `since`, each {uuid, at, conv, cwd, branch, text, prev, suggestion}, the calls since
    then, and the time of the earliest call read at all, where the transcripts begin)."""
    calls, prompts, _, _ = cost.read(cost.transcripts(since, homes()))
    turns = []
    for cwd, branch, at, kind, t in prompts:
        text = INJECTED.sub("", t["text"]).strip()
        if kind == "human" and text and isinstance(t["uuid"], str) and at is not None and at >= since:
            turns.append(dict(t, at=at, cwd=cwd, branch=branch, text=text))
    times = [c["at"] for c in calls.values() if c["at"] is not None]
    return turns, [c for c in calls.values() if c["at"] is not None and c["at"] >= since], min(times, default=None)


def week_of(at):
    y, w, _ = datetime.fromtimestamp(at, timezone.utc).isocalendar()
    return f"{y}-W{w:02d}"


def week_starts(n, now):
    """The Monday 00:00 UTC of each of the last n complete ISO weeks, oldest first."""
    today = datetime.fromtimestamp(now, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    return [(monday - timedelta(weeks=k)).timestamp() for k in range(n, 0, -1)]


def merged_prs(repos, since):
    """Every PR merged in repos since `since`: {url, repo, number, title, body, branch, merged_at,
    changes_requested}."""
    day = datetime.fromtimestamp(since, timezone.utc).strftime("%Y-%m-%d")
    out = []
    for full in repos:
        after = None
        while True:
            args = ["api", "graphql", "-f", f"query={SEARCH}", "-f", f"q=repo:{full} is:pr is:merged merged:>={day}"]
            raw = prstate.gh(f"https://github.com/{full}", *args, *(["-f", f"after={after}"] if after else []))
            if raw is None:
                raise SystemExit(f"cos improve: gh search of {full} failed")
            try:
                page = json.loads(raw)["data"]["search"]
            except (ValueError, KeyError, TypeError):
                raise SystemExit(f"cos improve: gh search of {full}: {raw.strip()[-300:]}")
            for n in page["nodes"]:
                if n and n.get("mergedAt"):
                    out.append({"url": n["url"], "repo": n["repository"]["nameWithOwner"].lower(),
                                "number": n["number"], "title": n.get("title") or "", "body": n.get("body") or "",
                                "branch": n.get("headRefName") or "",
                                "merged_at": datetime.strptime(n["mergedAt"], "%Y-%m-%dT%H:%M:%SZ")
                                .replace(tzinfo=timezone.utc).timestamp(),
                                "changes_requested": n["reviews"]["totalCount"]})
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
    return out


def links(pr):
    """The (repo, number) PRs a PR's body names, its own repository's for a bare #n."""
    found = {(r.lower(), int(n)) for r, n in LINK.findall(pr["body"])}
    return found | {(pr["repo"], int(n)) for n in re.findall(r"(?<![\w/])#(\d+)", pr["body"])}


def tickets_of(pr):
    """The ticket keys a PR names: a Linear issue link in its body, a key leading its title or its branch's name."""
    found = LINEAR.findall(pr["body"]) + TITLE_KEY.findall(pr["title"]) + BRANCH_KEY.findall(pr["branch"])
    return {k.upper() for k in found}


def changes(prs):
    """The merged changes: groups of PRs joined by a cross-repository body link or a shared ticket key."""
    parent = {p["url"]: p["url"] for p in prs}

    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u
    by_num = {(p["repo"], p["number"]): p["url"] for p in prs}
    tickets = {}
    for p in prs:
        for r, n in links(p):
            if r != p["repo"] and (r, n) in by_num:
                parent[find(p["url"])] = find(by_num[(r, n)])
        for key in tickets_of(p):
            parent[find(p["url"])] = find(tickets.setdefault(key, p["url"]))
    groups = {}
    for p in prs:
        groups.setdefault(find(p["url"]), []).append(p)
    return list(groups.values())


def broken(prs):
    """The URLs of PRs reverted or hot-fixed within 14 days of merging: a later merged PR says Reverts #n, or has
    hotfix in its title or branch and names the PR."""
    by_num = {(p["repo"], p["number"]): p for p in prs}
    hit = set()
    for p in prs:
        named = {((r or p["repo"]).lower(), int(n)) for r, n in REVERTS.findall(p["body"])}
        if HOTFIX.search(p["title"] + " " + p["branch"]):
            named |= links(p)
        for key in named:
            t = by_num.get(key)
            if t and t is not p and 0 <= p["merged_at"] - t["merged_at"] <= AFTER:
                hit.add(t["url"])
    return hit


def ratio(a, b, digits=2):
    return round(a / b, digits) if b else None


def metrics(args):
    n = int(flags(args, {"--weeks": "4"})["--weeks"])
    now = time.time()
    starts = week_starts(n + 3, now)
    repos = product_repos()
    names = {r.split("/")[1].lower() for r in repos}
    turns, calls, first = read(starts[0])
    prs = merged_prs(repos, starts[0])
    weeks = {}
    for s in starts:
        weeks[week_of(s)] = {"start": s, "product_turns": 0, "overhead_turns": 0,
                             "accepted_suggestions": {"product": 0, "overhead": 0}, "changes": 0, "prs": [],
                             "units": {"product": cost.tokens(), "overhead": cost.tokens()}}
    for t in turns:
        w = weeks.get(week_of(t["at"]))
        if w:
            side = "product" if is_product(t["cwd"], t["branch"], names) else "overhead"
            w[f"{side}_turns"] += 1
            w["accepted_suggestions"][side] += t["suggestion"]
    for c in calls:
        w = weeks.get(week_of(c["at"]))
        if w:
            cost.add(w["units"]["product" if is_product(c["cwd"], c["branch"], names) else "overhead"], c["usage"])
    for group in changes(prs):
        w = weeks.get(week_of(max(p["merged_at"] for p in group)))
        if w:
            w["changes"] += 1
    for p in prs:
        w = weeks.get(week_of(p["merged_at"]))
        if w:
            w["prs"].append(p)
    reverted = broken(prs)
    for w in weeks.values():
        end = w["start"] + WEEK_S
        w["transcripts"] = "none" if first is None or first >= end else "partial" if first > w["start"] else "full"
    keys = list(weeks)
    out = os.path.join(state(), "metrics")
    os.makedirs(out, exist_ok=True)
    for i in range(3, len(keys)):
        k, w = keys[i], weeks[keys[i]]
        span = [weeks[x] for x in keys[i - 3:i + 1]]
        rt, rc = sum(x["product_turns"] for x in span), sum(x["changes"] for x in span)
        end, covered = w["start"] + WEEK_S, w["transcripts"]
        whole = all(x["transcripts"] == "full" for x in span)
        doc = {"week": k, "from": day(w["start"]), "to": day(end), "product_repos": repos,
               "transcripts": covered,
               "product_turns": w["product_turns"], "overhead_turns": w["overhead_turns"],
               "accepted_suggestions": w["accepted_suggestions"],
               "merged_product_changes": w["changes"], "merged_product_prs": len(w["prs"]),
               "product_turns_per_change": ratio(w["product_turns"], w["changes"]) if covered != "none" else None,
               "rolling_4w": {"weeks": keys[i - 3:i + 1], "transcripts_full": whole, "product_turns": rt,
                              "merged_product_changes": rc,
                              "product_turns_per_change": ratio(rt, rc) if whole else None},
               "guardrails": {
                   "reverted_or_hotfixed": {"prs": sum(p["url"] in reverted for p in w["prs"]),
                                            "window_complete": end + AFTER <= now},
                   "changes_requested_per_pr": ratio(sum(p["changes_requested"] for p in w["prs"]), len(w["prs"])),
                   "units": {s: w["units"][s]["units"] for s in ("product", "overhead")}},
               "skipped_guardrails": [],
               "notes": ["turns and calls from this machine's transcripts only",
                         "a change joins PRs by a cross-repository body link or a shared ticket key"]}
        with open(os.path.join(out, f"{k}.json"), "w") as fh:
            json.dump(doc, fh, indent=2)
        print(f"{k} (transcripts {covered}): product turns {doc['product_turns']} overhead {doc['overhead_turns']} "
              f"(accepted suggestions {w['accepted_suggestions']['product']}+"
              f"{w['accepted_suggestions']['overhead']}), changes "
              f"{doc['merged_product_changes']} ({doc['merged_product_prs']} PRs), per change "
              f"{doc['product_turns_per_change']}, rolling 4w {doc['rolling_4w']['product_turns_per_change']}")
    print(f"wrote {out}")
    return 0


def day(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d")


def cached(path):
    return {r["id"]: r for r in actions.lines(path) if isinstance(r.get("id"), str)}


def lessons(since):
    """Each `ledger say "lesson: ..."` since `since`: {id, at, cwd, branch, text, prev}."""
    out = []
    for d in effects.ledgers()[1]:
        for e in actions.lines(os.path.join(d, "events.jsonl")):
            text, at = e.get("text"), prstate.epoch(e.get("at"))
            if e.get("kind") == "say" and isinstance(text, str) and text.startswith("lesson:") and at and at >= since:
                out.append({"id": f"{os.path.basename(d)}:{e.get('seq')}", "at": at, "cwd": "", "branch": "",
                            "text": text, "prev": "", "task": e.get("task")})
    return out


def rules(cwd):
    """The global and repository CLAUDE.md and AGENTS.md, line-numbered, as one block of text."""
    paths = [os.path.join(h, "CLAUDE.md") for h in homes()]
    root = cost.checkout(cwd) if cwd else ""
    paths += [os.path.join(root, f) for f in ("CLAUDE.md", "AGENTS.md")] if root else []
    seen, out = set(), []
    for p in paths:
        real = os.path.realpath(p)
        if real in seen or not os.path.isfile(real):
            continue
        seen.add(real)
        with open(real, errors="replace") as fh:
            lines = fh.read().splitlines()[:RULE_LINES]
        out.append(f"=== {cost.tilde(p)}\n" + "\n".join(f"{i}: {x}" for i, x in enumerate(lines, 1)))
    return "\n\n".join(out) or "(none)"


def prompt(items, rule_text, lesson):
    what = ("Each item is a lesson an agent recorded after a correction." if lesson else
            "Each item is one message the user typed to a coding agent, with `prev`, the agent's last reply before "
            "it.")
    shown = [{"id": f"t{i}", "prev": x["prev"][-PREV_MAX:], "text": x["text"][:TEXT_MAX]} for i, x in
             enumerate(items)]
    return f"""You label items for an audit of how often the user has to correct coding agents. {what}

For each item give its type: new-task (asks for new work), question (asks for information or status), approval
(says yes, go ahead, or picks an option the agent offered), correction (says the agent did something wrong or
should have done it differently), other.{" Every lesson is a correction." if lesson else ""}
For a correction also give: did (what the agent did, one line), wanted (what the user wanted, one line), rule (the
file:line below the agent broke, or "none"), theme (one of the themes below; a new short theme only when none fits),
replay (a draft replay case in one or two lines: the setup, what is wanted and what is forbidden; paraphrase, quote
no code or names).

Themes: {json.dumps(THEMES)}

Rules the agent had:
{rule_text}

Items:
{json.dumps(shown, indent=1)}

Answer with only a JSON array, one object per item: {{"id", "type", and for a correction "did", "wanted", "rule",
"theme", "replay"}}."""


def ask(text, budget):
    """(the parsed JSON array, the cost in USD) of one claude -p on MODEL with no tools, in a scratch directory."""
    env = {k: v for k, v in os.environ.items() if k not in identities.SESSION_ENV}
    with tempfile.TemporaryDirectory() as tmp:
        try:  # the prompt rides stdin, since one argv string has a size limit
            done = subprocess.run(["claude", "-p", "--output-format", "json", "--model", MODEL, "--tools", "",
                                   "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands",
                                   "--max-budget-usd", f"{budget:.2f}"],
                                  input=text, cwd=tmp, env=env, capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, 0.0, type(exc).__name__
    try:
        result = json.loads(done.stdout)
    except ValueError:
        result = {}
    spent = float(result.get("total_cost_usd") or 0)
    body = result.get("result") if isinstance(result.get("result"), str) else ""
    body = body[body.find("["):body.rfind("]") + 1]
    try:
        labels = json.loads(body) if body else None
    except ValueError:
        labels = None
    return (labels if isinstance(labels, list) else None), spent, done.returncode


def label(items, path, cap, size, lesson, spent):
    """Label each item not in path in batches (one repository's per call), appending a row per labeled item; returns
    (labeled, failed batches, spent, left unlabeled)."""
    groups = {}
    for x in sorted(items, key=lambda x: x["at"]):
        groups.setdefault(cost.checkout(x["cwd"]) if x["cwd"] else "", []).append(x)
    batches = [g[i:i + size] for g in groups.values() for i in range(0, len(g), size)]
    labeled, failed = 0, 0
    for n, batch in enumerate(batches):
        if cap - spent < MIN_USD:
            return labeled, failed, spent, sum(len(b) for b in batches[n:])
        got, paid, code = ask(prompt(batch, rules(batch[0]["cwd"]), lesson), cap - spent)
        spent += paid
        by = {x.get("id"): x for x in got or [] if isinstance(x, dict)}
        rows = []
        for i, item in enumerate(batch):
            x = by.get(f"t{i}")
            if not x or x.get("type") not in TYPES:
                continue
            corr = {k: str(x.get(k) or "") for k in ("did", "wanted", "rule", "theme", "replay")} \
                if x["type"] == "correction" else None
            rows.append({"id": item["uuid"] if not lesson else item["id"], "at": day_time(item["at"]),
                         "conv": item.get("conv"), "task": item.get("task"), "repo": repo_name(item["cwd"])
                         if item["cwd"] else "", "branch": item["branch"], "product": item.get("product"),
                         "accepted_suggestion": item.get("suggestion", False), "type": x["type"],
                         "correction": corr, "text": item["text"], "prev": item["prev"][-PREV_MAX:],
                         "model": MODEL, "labeled_at": day_time(time.time())})
        if len(rows) < len(batch):
            failed += 1
            print(f"cos improve: batch {n + 1}: {len(batch) - len(rows)} of {len(batch)} items unlabeled "
                  f"(claude exit {code})", file=sys.stderr)
        if rows:
            actions.append(path, rows)
            labeled += len(rows)
    return labeled, failed, spent, 0


def day_time(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def counts(rows):
    types = Counter(r["type"] for r in rows)
    themes = Counter(r["correction"]["theme"] for r in rows if r.get("correction"))
    return ", ".join(f"{t} {types[t]}" for t in TYPES), \
        ", ".join(f"{k} {v}" for k, v in themes.most_common()) or "none"


def mine(args):
    got = flags(args, {"--days": "14", "--max-budget-usd": "5", "--batch": "25"})
    since = time.time() - int(got["--days"]) * 86400
    cap, size = float(got["--max-budget-usd"]), int(got["--batch"])
    if size < 1:
        raise ValueError(size)
    os.makedirs(state(), exist_ok=True)
    names = {r.split("/")[1].lower() for r in product_repos()}
    turns, _, _ = read(since)
    for t in turns:
        t["product"] = is_product(t["cwd"], t["branch"], names)
    tpath, lpath = os.path.join(state(), "turns.jsonl"), os.path.join(state(), "lessons.jsonl")
    have, had = cached(tpath), cached(lpath)
    found = lessons(since)
    new_t = [t for t in turns if t["uuid"] not in have]
    new_l = [x for x in found if x["id"] not in had]
    lt, ft, spent, left_t = label(new_t, tpath, cap, size, False, 0.0)
    ll, fl, spent, left_l = label(new_l, lpath, cap, size, True, spent)
    have, had = cached(tpath), cached(lpath)
    window = [have[t["uuid"]] for t in turns if t["uuid"] in have]
    by_type, by_theme = counts(window)
    sugg = sum(1 for r in window if r.get("accepted_suggestion"))
    print(f"typed turns {len(turns)} (accepted suggestions {sugg}, product {sum(t['product'] for t in turns)}): "
          f"labeled now {lt}, cached {len(turns) - len(new_t)}, unlabeled {len(turns) - len(window)}"
          f"{f' ({left_t} left by the budget cap)' if left_t else ''}")
    print(f"types: {by_type}")
    print(f"correction themes: {by_theme}")
    lw = [had[x["id"]] for x in found if x["id"] in had]
    print(f"ledger lessons {len(found)}: labeled now {ll}, unlabeled {len(found) - len(lw)}"
          f"{f' ({left_l} left by the budget cap)' if left_l else ''}; themes: {counts(lw)[1]}")
    print(f"cost ${spent:.2f} of ${cap:.2f} cap")
    return 1 if ft or fl else 0


def sample(args):
    rng = random.Random(int(flags(args, {"--seed": "0"})["--seed"]))
    rows = list(cached(os.path.join(state(), "turns.jsonl")).values())
    flagged = [r for r in rows if r["type"] == "correction"]
    rest = [r for r in rows if r["type"] != "correction"]
    out = []
    for stratum, pool in (("flagged", flagged), ("unflagged", rest)):
        for r in rng.sample(pool, min(50, len(pool))):
            out.append({"id": r["id"], "at": r["at"], "repo": r["repo"], "prev": r["prev"], "text": r["text"],
                        "miner_type": r["type"], "stratum": stratum, "stratum_size": len(pool), "label": None})
    path = os.path.join(state(), f"sample-{day(time.time())}.jsonl")
    if os.path.exists(path):  # it may hold your labels
        print(f"cos improve: {path} exists; label and score it, or move it away", file=sys.stderr)
        return 1
    with open(path, "x") as fh:
        fh.writelines(json.dumps(r) + "\n" for r in out)
    print(f"wrote {path}: {sum(r['stratum'] == 'flagged' for r in out)} flagged of {len(flagged)}, "
          f"{sum(r['stratum'] == 'unflagged' for r in out)} unflagged of {len(rest)}; "
          f"set each `label` to one of {', '.join(TYPES)}, then run cos improve score {path}")
    return 0


def score(args):
    if len(args) != 1:
        return usage()
    sampled = [r for r in actions.lines(args[0]) if r.get("stratum") in ("flagged", "unflagged")]
    rows = [r for r in sampled if r.get("label") in TYPES]
    if not rows:
        print(f"cos improve: {args[0]}: no labeled rows", file=sys.stderr)
        return 1
    # Each stratum's rows stand for its stratum_size turns, so recall counts a miss in the rarer unflagged stratum
    # at its weight in the population.
    sizes = {s: Counter() for s in ("flagged", "unflagged")}
    for r in rows:
        sizes[r["stratum"]]["n"] += 1
        sizes[r["stratum"]]["size"] = r["stratum_size"]
        sizes[r["stratum"]]["hit"] += r["label"] == "correction"
    f, u = sizes["flagged"], sizes["unflagged"]
    precision = ratio(f["hit"], f["n"], 3)
    tp = f["hit"] * f["size"] / f["n"] if f["n"] else 0
    fn = u["hit"] * u["size"] / u["n"] if u["n"] else 0
    recall = ratio(tp, tp + fn, 3) if f["n"] and u["n"] else None  # no unflagged label, no evidence of misses
    gate = "incomplete" if len(rows) < len(sampled) else \
        "pass" if precision is not None and recall is not None and precision >= 0.8 and recall >= 0.8 else "fail"
    print(f"labeled {len(rows)} of {len(sampled)}: precision {precision} ({f['hit']}/{f['n']} flagged are corrections), recall "
          f"{recall} weighted (raw {f['hit']}/{f['hit'] + u['hit']}; {u['hit']}/{u['n']} unflagged are "
          f"corrections, of {u['size']}); gate (both >= 0.8, every row labeled) {gate}")
    return 0


def flags(args, defaults):
    """{flag: value} for flags given once each with a value, defaults for the rest; ValueError on anything else."""
    got, seen, args = dict(defaults), set(), list(args)
    while args:
        k = args.pop(0)
        if k not in defaults or k in seen or not args:
            raise ValueError(k)
        seen.add(k)
        got[k] = args.pop(0)
    return got


def usage():
    print(USAGE, file=sys.stderr)
    return 2


def main(argv):
    verbs = {"metrics": metrics, "mine": mine, "sample": sample, "score": score}
    if not argv or argv[0] not in verbs:
        return usage()
    try:
        return verbs[argv[0]](argv[1:])
    except ValueError:
        return usage()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
