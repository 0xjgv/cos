#!/usr/bin/env python3
"""cos improve: Phase 0's instruments from docs/recursive-self-improvement.md, from this machine's transcripts.

usage: cos improve metrics [--weeks <n>]
       cos improve mine [--days <n>] [--max-budget-usd <usd>] [--batch <n>]
       cos improve sample [--seed <n>]
       cos improve score <sample file>
       cos improve decisions [--weeks <n>]

A typed turn is a human prompt as cos cost counts it (cost.read: origin kind human, not a tool result, a WAKE packet,
a cos notice or a task notification), its text not empty once <system-reminder> and <reason-message> blocks are cut;
peer prompts are not. One accepted from Claude Code's suggestion (promptSource suggestion_accepted) is a typed turn
too, counted apart as well. A lead's brief (any brief file a ledger task named, matched by text) and cos revive's
notice arrive as human prompts and are no typed turns; a human message whose record also carries a WAKE or cos notice
is lost with it (a known limit). Transcripts come from cos cost's homes; a
transcript that cannot be read is reported and exits 1, the rest still counted.

A turn or call is product when its checkout's origin is a GitHub repo in the product list and it ran off that
origin's default branch (origin/HEAD, else main or master), a worktree's own branch counting as cos cost reads it.
The list is ${XDG_CONFIG_HOME:-~/.config}/cos/improve.json, {"product": ["<owner>/<repo>", ...], "tickets":
["<prefix>", ...]}, default Corgea/doghouse and Corgea/test-doghouse, and ticket prefix COR. Turns typed to a chief
on a default branch are overhead, even when they drive product work.

metrics writes <state root>/improve/metrics/<ISO week>.json for each of the last n complete ISO weeks (UTC, default
4): how much of the week the transcripts cover (full, partial, none, or incomplete when one could not be read; from
the earliest call or transcript file kept, but no earlier than Claude Code's cleanupPeriodDays, default 30), product
turns, overhead turns, accepted suggestions, merged product changes and PRs, product turns per change for the week
and the 4 weeks to it (none unless the transcripts cover all 4), and the guardrails: product PRs reverted or
hot-fixed within 14 days of merging, change-request rounds per merged product PR (the distinct commits a review
requested changes on), and token units (cos cost's weights) on product and overhead calls. A change is one merged
task: merged product PRs join when they share a ticket key (a Linear issue link, or a key with a configured prefix
leading the title or branch) or by a companion link, one PR's body naming exactly one PR in another repository that
no other PR names (a test-doghouse PR naming its doghouse PR; a revert links nothing); a shared prerequisite joins
nothing, and ambiguous_links counts such PRs. A change lands in the week its last PR merged; a revert joins nothing.
A hot-fix is a PR with hotfix in its title or branch naming the PR (a known limit). The PRs come from one paginated
GitHub search per product repository, as its owner's gh user (cos-gh).

mine labels each typed turn of the last n days (default 14) not yet in <state root>/improve/turns.jsonl, and each
`ledger say "lesson: ..."` not yet in lessons.jsonl, with one `claude -p` per batch on Sonnet (no tools, MCP servers,
user settings or hooks, or saved session): a type (new-task, question, approval, correction, other), and for a
correction or lesson what the agent did, what was wanted, the rule broken (file:line from the global and repository
CLAUDE.md and AGENTS.md shown to it, else none), a theme and a draft replay case. A repository's rule file counts
only when it resolves inside the repository, and each checkout, a worktree included, gets its own batches and rules.
Only a complete label is kept, its rule none or a file:line within the rules shown; the rest are tried again next
run. It stops before a batch once less than a cent of --max-budget-usd (default 5) is left, passing what is left to
each call rounded down to the cent, and after a call whose cost claude did not report; a run over the cap or with
such a call exits 1. One run at a time: a second exits 1. It prints the counts by type and theme over the window (a
theme the model proposed outside the list counted, not printed) and the run's cost.

sample writes <state root>/improve/sample-<date>.jsonl: 50 turns the miner labeled correction and 50 it did not,
shuffled, each with only its id, the agent's last reply, its text and an empty `label` for you to set to a type, and
beside it sample-<date>.key.jsonl with each turn's miner type, stratum and stratum size, so the labeler sees no
answer; it refuses with fewer than 50 of either, and never writes over an existing sample or key. score reads one and
its key and prints precision and recall on corrections, recall weighted by stratum size, since the sample oversamples
corrections; the gate is provisional until 50 rows of each stratum and every sampled row carry a label, and compares
the unrounded estimates with 0.8.

decisions reads every ledger under the state root and writes decisions/<ISO week>.json for each of the last n ISO
weeks (UTC, default 4, the current one partial): per decision kind and ledger, how often the human took the chief's
recommendation (an ask's first option, a ready PR's merge), with a Wilson 95% interval. A row is a human decision on
an ask or a ready PR, a note none: one per ledger, item and head, and one per key for an ask with a key, the first; a
later decision on it with another answer (class or option) marks it reversed, and later_lesson a `lesson:` said on
its task after it. Its class is agreed, other (another option), free_text (a reason no option names), rejected, or
unclear (an ask with no options, which recommends nothing; an approve with no reason or with an option id two options
share, since cos queue --next sends the id alone; or an ask not found), and agreement is agreed over every class but
unclear. It scores a baseline (always take the recommendation) and the bucket predictor (take it when the human agreed
in its (kind, ledger) bucket, or its kind's when that bucket has under 5 rows, with a Wilson lower bound of at least
0.5) on one chronological 80/20 split into decisions/holdout.json, and appends to decisions/shadow.jsonl the bucket's
guess for each row not in it, trained on the rows decided before its ask was asked. Nothing acts on a guess, and a
merge is protected, never permission: saved counts asks only. One run at a time: a second waits.

Everything it writes stays under <state root>/improve/ (COS_STATE, else ${XDG_STATE_HOME:-~/.local/state}/cos; never
beside a LEDGER_DIR), the directory 0700 and the files that quote turns 0600, since turns quote customer code. Runs
under the system python3 (3.9); stdlib only.
"""
import fcntl
import functools
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from fractions import Fraction

import actions
import claim
import cost
import identities
import prstate
import review_queue
import revive

USAGE = __doc__.split("\n\n")[1]
DEFAULT_PRODUCT = ["Corgea/doghouse", "Corgea/test-doghouse"]
DEFAULT_TICKETS = ["COR"]
RETENTION_DAYS = 30  # Claude Code's cleanupPeriodDays when a home's settings.json sets none
TYPES = ("new-task", "question", "approval", "correction", "other")
THEMES = ("Misread intent or requirement", "UI defects Juan found himself", "Wrong cost, quality or scope tradeoff",
          "Claimed without reading or verifying", "PR body or evidence missing", "Wrong workflow step",
          "Wrong judgment in output", "Broken query, or asked Juan to run it", "Stopped with CI red", "Too verbose")
MODEL = "claude-sonnet-5-5"
INJECTED = re.compile(r"<(system-reminder|reason-message)\b[^>]*>.*?</\1>", re.S)
LINEAR = re.compile(r"linear\.app/[\w.-]+/issue/([A-Za-z]{2,6}-\d+)")
DATED = r"(?!-\d{1,2}-\d{1,2}(?:\D|$))"  # not a date's year: vanta-2026-11-18
TITLE_KEY = re.compile(r"^\[?([A-Z]{2,6}-\d+)" + DATED + r"\b")
BRANCH_KEY = re.compile(r"^(?:[\w.-]+/)?([A-Za-z]{2,6}-\d+)" + DATED + r"(?:-|$)")
LINK = re.compile(r"(?:github\.com/|\b)([\w.-]+/[\w.-]+)(?:/pull/|#)(\d+)")
REVERTS = re.compile(r"\bReverts?\s+(?:https://github\.com/([\w.-]+/[\w.-]+)/pull/|([\w.-]+/[\w.-]+)?#)(\d+)")
HOTFIX = re.compile(r"hot-?fix", re.I)
WEEK_S, AFTER = 7 * 86400, 14 * 86400
MIN_USD = 0.01  # a call passed less than this would stop before labeling anything
SAMPLE = 50  # labels per stratum the Phase 0 gate needs
TEXT_MAX, PREV_MAX, RULE_LINES = 3000, 1500, 300
SEARCH = """query($q:String!,$after:String){search(query:$q,type:ISSUE,first:100,after:$after){
pageInfo{hasNextPage endCursor} nodes{... on PullRequest{url number title body headRefName mergedAt
repository{nameWithOwner} reviews(states:CHANGES_REQUESTED,first:100){nodes{commit{oid}}}}}}}"""
DECIDED = ("agreed", "other", "free_text", "rejected")  # agreement's denominator; unclear is reported apart
ASKED = re.compile(r"#(\d+)$")  # an older decision names its ask's seq only at the end of its item id
Z, FLOOR, MIN_ROWS = 1.96, 0.5, 5  # Wilson's 95%; the bucket predictor's least lower bound and rows
PREDICTOR = "bucket@1"


def state():
    """<state root>/improve, never beside a LEDGER_DIR, since a ledger may sit in a repository."""
    root = os.environ.get("COS_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "cos")
    return os.path.join(root, "improve")


def ledgers():
    """Every ledger under the state root (a folder holding events.jsonl), whatever LEDGER_DIR names."""
    root = os.path.dirname(state())
    names = sorted(os.listdir(root)) if os.path.isdir(root) else []
    return [os.path.join(root, n) for n in names
            if not n.startswith(".") and os.path.isfile(os.path.join(root, n, "events.jsonl"))]


def private(path=None):
    """The improve directory (0700), or a file in it (0600), made or tightened: turns quote customer code."""
    d = state()
    os.makedirs(d, mode=0o700, exist_ok=True)
    os.chmod(d, 0o700)
    if path is None:
        return d
    os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
    os.chmod(path, 0o600)
    return path


def config():
    """(the product repos as <owner>/<repo>, the ticket prefixes) from improve.json, else the defaults."""
    path = os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "cos", "improve.json")
    try:
        with open(path) as fh:
            got = json.load(fh)
        listed, tickets = got["product"], got.get("tickets", DEFAULT_TICKETS)
    except FileNotFoundError:
        return DEFAULT_PRODUCT, DEFAULT_TICKETS
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SystemExit(f"cos improve: {path}: {exc!r}")
    if not isinstance(listed, list) or not all(isinstance(x, str) and x.count("/") == 1 for x in listed):
        raise SystemExit(f"cos improve: {path}: product must be a list of <owner>/<repo>")
    if not isinstance(tickets, list) or not all(isinstance(x, str) and x.isalpha() for x in tickets):
        raise SystemExit(f"cos improve: {path}: tickets must be a list of ticket prefixes like COR")
    return listed, [t.upper() for t in tickets]


@functools.lru_cache(maxsize=None)
def origin(root):
    return claim.github_repo(root, "origin"), tuple(claim.defaults(root, "origin"))


def repo_name(cwd):
    base = cwd.split("/.worktrees/")[0]
    return os.path.basename(cost.checkout(base) or base)


@functools.lru_cache(maxsize=None)
def is_product(cwd, branch, product):
    """Whether a record in cwd on branch is product work: its checkout's origin is in `product` (lowercase
    owner/repo) and it ran off that origin's default branch, by cos cost's rule for a worktree's own branch."""
    root = cost.checkout(cwd)
    repo, default = origin(root) if root else ("", ())
    if repo not in product:
        return False
    if branch == "HEAD":  # detached: no branch to read, as cos cost reads it
        return False
    return branch not in ("", *default) or bool(cost.moved(cwd, root, list(default)))


def launches():
    """The texts cos sent leads as human prompts: every brief any ledger task ever named, read now. Matched by text,
    not conversation, since a fork or a recovery moves a kickoff to another one; a brief deleted since is lost."""
    briefs = set()
    for d in ledgers():
        for e in actions.lines(os.path.join(d, "events.jsonl")):
            f = e.get("fields") if e.get("kind") == "set" else None
            if isinstance(f, dict) and isinstance(f.get("brief"), str):
                briefs.add(f["brief"])
    out = set()
    for brief in briefs:
        try:
            with open(brief, errors="replace") as fh:
                out.add(fh.read().strip())
        except OSError:
            continue
    return out


def sent_by_cos(text, sent):
    return text in sent or text in (revive.TEXT, revive.BOOT_TEXT)


def read(since):
    """(the typed turns since `since`, each {uuid, at, conv, cwd, branch, text, prev, suggestion}, the calls since
    then, the time of the earliest call or turn read, and how many transcripts could not be read). A lead's brief and
    cos revive's notice reach a session as human prompts, so they are no typed turns."""
    calls, prompts, _, unreadable = cost.read(cost.transcripts(since), text=True)
    sent, turns = launches(), []
    for cwd, branch, at, kind, t in prompts:
        text = INJECTED.sub("", t["text"]).strip()
        if kind == "human" and text and isinstance(t["uuid"], str) and at is not None and at >= since \
                and not sent_by_cos(text, sent):
            turns.append(dict(t, at=at, cwd=cwd, branch=branch, text=text))
    times = [c["at"] for c in calls.values() if c["at"] is not None] + [t["at"] for t in turns]
    return turns, [c for c in calls.values() if c["at"] is not None and c["at"] >= since], min(times, default=None), \
        unreadable


def sources(homes):
    """The transcript directories homes hold, resolved: an Orca profile's projects/ may link to ~/.claude/projects."""
    return sorted({os.path.realpath(os.path.join(h, "projects")) for h in homes
                   if os.path.isdir(os.path.join(h, "projects"))})


def retention():
    """The fewest days any home with transcripts keeps them (Claude Code's cleanupPeriodDays)."""
    days = []
    for h in actions.transcript_homes():
        if not os.path.isdir(os.path.join(h, "projects")):
            continue
        try:
            with open(os.path.join(h, "settings.json")) as fh:
                n = json.load(fh).get("cleanupPeriodDays", RETENTION_DAYS)
        except (OSError, ValueError, AttributeError):
            n = RETENTION_DAYS
        days.append(n if isinstance(n, (int, float)) and n > 0 else RETENTION_DAYS)
    return min(days, default=RETENTION_DAYS)


def covered_from(first_call, now):
    """Since when this machine's transcripts are whole: the earliest call read or transcript file kept, but no
    earlier than the retention period, since Claude Code deletes older sessions."""
    mtimes = []
    for f in cost.transcripts(0):
        try:
            mtimes.append(os.path.getmtime(f))
        except OSError:
            continue
    seen = [x for x in (first_call, min(mtimes, default=None)) if x is not None]
    return max(min(seen), now - retention() * 86400) if seen else None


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
    rounds (the distinct commits a review requested changes on)}."""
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
                                "rounds": len({(r.get("commit") or {}).get("oid") for r in n["reviews"]["nodes"]})})
            if not page["pageInfo"]["hasNextPage"]:
                break
            after = page["pageInfo"]["endCursor"]
    return out


def links(pr):
    """The (repo, number) PRs a PR's body names, its own repository's for a bare #n."""
    found = {(r.lower(), int(n)) for r, n in LINK.findall(pr["body"])}
    return found | {(pr["repo"], int(n)) for n in re.findall(r"(?<![\w/])#(\d+)", pr["body"])}


def tickets_of(pr, teams):
    """The ticket keys a PR names: a Linear issue link in its body, or a key leading its title or its branch's name
    whose prefix is one of `teams` (improve.json's tickets), so UTF-8 or CVE-2026 is no ticket."""
    found = TITLE_KEY.findall(pr["title"]) + BRANCH_KEY.findall(pr["branch"])
    return {k.upper() for k in LINEAR.findall(pr["body"])} | \
        {k.upper() for k in found if k.split("-")[0].upper() in teams}


def reverting(pr):
    return pr["title"].lower().startswith("revert")


def changes(prs, teams):
    """(the merged changes, the cross-repository links left ambiguous): groups of PRs joined by a shared ticket key or
    a companion link, a PR's body naming exactly one PR in another repository, found or not, that no other PR found
    names; a PR that names several, or a PR several name, stays its own change, as a shared prerequisite. A revert
    joins nothing."""
    parent = {p["url"]: p["url"] for p in prs}

    def find(u):
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u
    by_num = {(p["repo"], p["number"]): p["url"] for p in prs}
    cross = {p["url"]: {k for k in links(p) if k[0] != p["repo"]} for p in prs if not reverting(p)}
    reverts = {p["url"] for p in prs if reverting(p)}
    by_num = {k: u for k, u in by_num.items() if u not in reverts}  # nor is a revert anyone's companion
    named = Counter(u for targets in cross.values() for u in targets)
    tickets, ambiguous = {}, 0
    for p in prs:
        targets = cross.get(p["url"], set())
        if len(targets) == 1 and named[next(iter(targets))] == 1 and next(iter(targets)) in by_num:
            parent[find(p["url"])] = find(by_num[next(iter(targets))])
        elif targets:
            ambiguous += 1
        for key in () if reverting(p) else tickets_of(p, teams):
            parent[find(p["url"])] = find(tickets.setdefault(key, p["url"]))
    groups = {}
    for p in prs:
        groups.setdefault(find(p["url"]), []).append(p)
    return list(groups.values()), ambiguous


def broken(prs):
    """The URLs of PRs reverted or hot-fixed within 14 days of merging: a later merged PR says Reverts #n, or has
    hotfix in its title or branch and names the PR."""
    by_num = {(p["repo"], p["number"]): p for p in prs}
    hit = set()
    for p in prs:
        named = {((u or r or p["repo"]).lower(), int(n)) for u, r, n in REVERTS.findall(p["body"])}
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
    repos, teams = config()
    read_from = sources(actions.transcript_homes())
    product = frozenset(r.lower() for r in repos)
    turns, calls, first_call, unreadable = read(starts[0])
    first = covered_from(first_call, now)
    prs = merged_prs(repos, starts[0])
    weeks = {}
    for s in starts:
        weeks[week_of(s)] = {"start": s, "product_turns": 0, "overhead_turns": 0,
                             "accepted_suggestions": {"product": 0, "overhead": 0}, "changes": 0, "prs": [],
                             "units": {"product": cost.tokens(), "overhead": cost.tokens()}}
    for t in turns:
        w = weeks.get(week_of(t["at"]))
        if w:
            side = "product" if is_product(t["cwd"], t["branch"], product) else "overhead"
            w[f"{side}_turns"] += 1
            w["accepted_suggestions"][side] += t["suggestion"]
    for c in calls:
        w = weeks.get(week_of(c["at"]))
        if w:
            cost.add(w["units"]["product" if is_product(c["cwd"], c["branch"], product) else "overhead"], c["usage"])
    groups, ambiguous = changes(prs, set(teams))
    for group in groups:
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
        # an unreadable transcript could hold any week's records, so no week is known whole
        w["transcripts"] = "none" if first is None or first >= end else "incomplete" if unreadable else \
            "partial" if first > w["start"] else "full"
    keys = list(weeks)
    out = os.path.join(private(), "metrics")
    os.makedirs(out, exist_ok=True)
    # every week this run read, the earlier weeks of each rolling total too, so a rerun after Claude Code deleted
    # their sessions keeps what an earlier run measured whole and refreshes only what GitHub gives
    store = os.path.join(out, "measured.json")
    try:
        with open(store) as fh:
            measured = json.load(fh)
    except (OSError, ValueError):
        measured = {}
    for k, w in weeks.items():
        old = measured.get(k) if isinstance(measured.get(k), dict) else {}
        # a measurement written before sources were stored read homes()' transcripts
        covered = old["sources"] if isinstance(old.get("sources"), list) else sources(actions.homes())
        if old.get("transcripts") == "full" and w["transcripts"] != "full" and old.get("product_repos") == repos \
                and set(read_from) <= set(covered):
            w.update(transcripts="full", product_turns=old["product_turns"], overhead_turns=old["overhead_turns"],
                     accepted_suggestions=old["accepted_suggestions"], turns_measured=old["turns_measured"],
                     units={s: {"units": old["units"][s]} for s in ("product", "overhead")})
        else:
            w["turns_measured"] = day(now)
            covered = read_from
        measured[k] = {"transcripts": w["transcripts"], "product_repos": repos, "sources": covered,
                       "turns_measured": w["turns_measured"],
                       "product_turns": w["product_turns"], "overhead_turns": w["overhead_turns"],
                       "accepted_suggestions": w["accepted_suggestions"],
                       "units": {s: w["units"][s]["units"] for s in ("product", "overhead")}}
    with open(store + ".tmp", "w") as fh:
        json.dump(measured, fh, indent=2, sort_keys=True)
    os.replace(store + ".tmp", store)
    for i in range(3, len(keys)):
        k, w = keys[i], weeks[keys[i]]
        span = [weeks[x] for x in keys[i - 3:i + 1]]
        rt, rc = sum(x["product_turns"] for x in span), sum(x["changes"] for x in span)
        end, covered = w["start"] + WEEK_S, w["transcripts"]
        whole = all(x["transcripts"] == "full" for x in span)
        doc = {"week": k, "from": day(w["start"]), "to": day(end), "product_repos": repos,
               "transcripts": covered, "turns_measured": w["turns_measured"], "unreadable_transcripts": unreadable,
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
                   "change_request_rounds_per_pr": ratio(sum(p["rounds"] for p in w["prs"]), len(w["prs"])),
                   "units": {s: w["units"][s]["units"] for s in ("product", "overhead")}},
               "ambiguous_links": ambiguous,
               "skipped_guardrails": [],
               "notes": ["turns and calls from this machine's transcripts only",
                         "a change joins PRs by a shared ticket key or a one-to-one cross-repository link; "
                         "ambiguous_links counts the PRs (over the whole search) whose links joined nothing",
                         "a human message whose record also carries a WAKE or cos notice is not counted",
                         "a hot-fix is a PR with hotfix in its title or branch that names the PR",
                         "turns typed to a chief on a default branch count as overhead, even when they drive "
                         "product work"]}
        path = os.path.join(out, f"{k}.json")
        with open(path + ".tmp", "w") as fh:  # replaced whole, since it may hold the only whole-week measure
            json.dump(doc, fh, indent=2)
        os.replace(path + ".tmp", path)
        print(f"{k} (transcripts {covered}): product turns {doc['product_turns']} overhead {doc['overhead_turns']} "
              f"(accepted suggestions {w['accepted_suggestions']['product']}+"
              f"{w['accepted_suggestions']['overhead']}), changes "
              f"{doc['merged_product_changes']} ({doc['merged_product_prs']} PRs), per change "
              f"{doc['product_turns_per_change']}, rolling 4w {doc['rolling_4w']['product_turns_per_change']}")
    print(f"wrote {out}")
    if unreadable:
        print(f"cos improve: incomplete: {unreadable} transcripts could not be read", file=sys.stderr)
    return 1 if unreadable else 0


def day(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d")


def cached(path):
    return {r["id"]: r for r in actions.lines(path) if isinstance(r.get("id"), str)}


def lessons(since):
    """Each `ledger say "lesson: ..."` since `since`: {id, at, cwd, branch, text, prev, task}, cwd and branch its
    task's worktree and branch when the ledger records them."""
    out = []
    for d in ledgers():
        fields = {}
        for e in actions.lines(os.path.join(d, "events.jsonl")):
            text, at, task = e.get("text"), prstate.epoch(e.get("at")), e.get("task")
            if e.get("kind") == "set" and isinstance(e.get("fields"), dict):
                fields.setdefault(task, {}).update(e["fields"])
            if e.get("kind") == "say" and isinstance(text, str) and text.startswith("lesson:") and at and at >= since:
                f = fields.get(task, {})
                out.append({"id": f"{os.path.basename(d)}:{e.get('seq')}", "at": at, "text": text, "prev": "",
                            "cwd": cost.worktree(f.get("worktree")), "branch": str(f.get("branch") or ""),
                            "task": task})
    return out


def rules(root):
    """(the global and repository CLAUDE.md and AGENTS.md, line-numbered, as one block of text, and {name: lines
    shown} for each). A repository's file counts only when it resolves inside the repository, so a symlink a repo
    plants cannot send another local file to the model."""
    paths = [(os.path.join(h, "CLAUDE.md"), True) for h in actions.homes()]
    paths += [(os.path.join(root, f), False) for f in ("CLAUDE.md", "AGENTS.md")] if root else []
    inside = os.path.realpath(root) + os.sep if root else ""
    seen, out, shown = set(), [], {}
    for p, trusted in paths:
        real = os.path.realpath(p)
        if real in seen or not os.path.isfile(real) or not trusted and not real.startswith(inside):
            continue
        seen.add(real)
        with open(real, errors="replace") as fh:
            lines = fh.read().splitlines()[:RULE_LINES]
        shown[cost.tilde(p)] = len(lines)
        out.append(f"=== {cost.tilde(p)}\n" + "\n".join(f"{i}: {x}" for i, x in enumerate(lines, 1)))
    return "\n\n".join(out) or "(none)", shown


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
    """(the parsed JSON array or None, the cost in USD or None when claude reported none, how it ended) of one
    claude -p on MODEL with no tools, MCP servers, hooks or saved session, in a scratch directory."""
    env = {k: v for k, v in os.environ.items() if k not in identities.SESSION_ENV}
    with tempfile.TemporaryDirectory() as tmp:
        try:  # the prompt rides stdin, since one argv string has a size limit
            done = subprocess.run(["claude", "-p", "--output-format", "json", "--model", MODEL, "--tools", "",
                                   "--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands",
                                   "--setting-sources", "project,local", "--max-budget-usd",
                                   f"{math.floor(budget * 100) / 100:.2f}"],
                                  input=text, cwd=tmp, env=env, capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, None, type(exc).__name__
    try:
        result = json.loads(done.stdout)
    except ValueError:
        result = {}
    paid = result.get("total_cost_usd") if isinstance(result, dict) else None
    spent = float(paid) if isinstance(paid, (int, float)) and not isinstance(paid, bool) else None
    body = result.get("result") if isinstance(result, dict) and isinstance(result.get("result"), str) else ""
    body = body[body.find("["):body.rfind("]") + 1]
    try:
        labels = json.loads(body) if body else None
    except ValueError:
        labels = None
    return (labels if isinstance(labels, list) else None), spent, f"exit {done.returncode}"


def valid(x, lesson, shown):
    """Whether one answer is a complete label: a type (a lesson's is correction), and for a correction every field,
    its rule none or a file:line (or file:line-line) within the rules shown."""
    if not isinstance(x, dict) or x.get("type") not in TYPES or lesson and x["type"] != "correction":
        return False
    if x["type"] != "correction":
        return True
    fields = [x.get(k) for k in ("did", "wanted", "rule", "theme", "replay")]
    if not all(isinstance(v, str) and v.strip() for v in fields):
        return False
    m = re.fullmatch(r"(\S+):(\d+)(?:-(\d+))?", x["rule"].strip())
    lines = shown.get(m[1], 0) if m else 0
    return x["rule"].strip() == "none" or bool(m) and 1 <= int(m[2]) <= int(m[3] or m[2]) <= lines


def label(items, path, cap, size, lesson, spent):
    """Label each item in batches (one repository's per call), appending a row per completely labeled item; returns
    (labeled, failed batches, spent, left unlabeled by the budget, calls of unknown cost). It stops before a batch
    once less than MIN_USD of the cap is left, and after a call whose cost claude did not report."""
    groups = {}
    for x in sorted(items, key=lambda x: x["at"]):
        # the rules a turn's agent saw are its own checkout's, a worktree's included
        groups.setdefault(cost.checkout(x["cwd"]) if x["cwd"] else "", []).append(x)
    batches = [(root, g[i:i + size]) for root, g in groups.items() for i in range(0, len(g), size)]
    labeled, failed = 0, 0
    for n, (root, batch) in enumerate(batches):
        if cap - spent < MIN_USD:
            return labeled, failed, spent, sum(len(b) for _, b in batches[n:]), 0
        rule_text, shown = rules(root)
        got, paid, how = ask(prompt(batch, rule_text, lesson), cap - spent)
        spent += paid or 0
        by = {x["id"]: x for x in got or [] if isinstance(x, dict) and isinstance(x.get("id"), str)}
        rows = []
        for i, item in enumerate(batch):
            x = by.get(f"t{i}")
            if not valid(x, lesson, shown):
                continue
            corr = {k: x[k].strip() for k in ("did", "wanted", "rule", "theme", "replay")} \
                if x["type"] == "correction" else None
            rows.append({"id": item["id"] if lesson else item["uuid"], "at": day_time(item["at"]),
                         "conv": item.get("conv"), "task": item.get("task"),
                         "repo": repo_name(item["cwd"]) if item["cwd"] else "", "branch": item["branch"],
                         "product": item.get("product"), "accepted_suggestion": item.get("suggestion", False),
                         "type": x["type"], "correction": corr, "text": item["text"],
                         "prev": item["prev"][-PREV_MAX:], "model": MODEL, "labeled_at": day_time(time.time())})
        if len(rows) < len(batch):
            failed += 1
            print(f"cos improve: batch {n + 1}: {len(batch) - len(rows)} of {len(batch)} items unlabeled "
                  f"(claude {how})", file=sys.stderr)
        if rows:
            actions.append(private(path), rows)
            labeled += len(rows)
        if paid is None:
            print(f"cos improve: batch {n + 1}: claude reported no cost (claude {how}); stopping", file=sys.stderr)
            return labeled, failed, spent, sum(len(b) for _, b in batches[n + 1:]), 1
    return labeled, failed, spent, 0, 0


def day_time(at):
    return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def counts(rows):
    """The counts by type and by theme; a theme the model proposed outside THEMES is free text that may quote a
    turn, so it is counted, not printed (turns.jsonl keeps it)."""
    types = Counter(r["type"] for r in rows)
    themes = Counter(r["correction"]["theme"] for r in rows if r.get("correction"))
    known = [f"{k} {v}" for k, v in themes.most_common() if k in THEMES]
    new = {k: v for k, v in themes.items() if k not in THEMES}
    if new:
        known.append(f"new themes {sum(new.values())} ({len(new)} distinct)")
    return ", ".join(f"{t} {types[t]}" for t in TYPES), ", ".join(known) or "none"


def mine(args):
    got = flags(args, {"--days": "14", "--max-budget-usd": "5", "--batch": "25"})
    since = time.time() - int(got["--days"]) * 86400
    cap, size = float(got["--max-budget-usd"]), int(got["--batch"])
    if size < 1:
        raise ValueError(size)
    with open(private(os.path.join(state(), "mine.lock")), "a") as lock:
        try:  # two runs would pay to label the same turns
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("cos improve: another cos improve mine is running", file=sys.stderr)
            return 1
        return mined(since, cap, size)


def mined(since, cap, size):
    product = frozenset(r.lower() for r in config()[0])
    turns, _, _, unreadable = read(since)
    for t in turns:
        t["product"] = is_product(t["cwd"], t["branch"], product)
    tpath, lpath = os.path.join(state(), "turns.jsonl"), os.path.join(state(), "lessons.jsonl")
    have, had = cached(tpath), cached(lpath)
    found = lessons(since)
    new_t = [t for t in turns if t["uuid"] not in have]
    new_l = [x for x in found if x["id"] not in had]
    lt, ft, spent, left_t, unknown = label(new_t, tpath, cap, size, False, 0.0)
    ll, fl, left_l, unknown_l = 0, 0, len(new_l), 0
    if not unknown:
        ll, fl, spent, left_l, unknown_l = label(new_l, lpath, cap, size, True, spent)
    unknown += unknown_l
    have, had = cached(tpath), cached(lpath)
    window = [have[t["uuid"]] for t in turns if t["uuid"] in have]
    by_type, by_theme = counts(window)
    print(f"typed turns {len(turns)} (accepted suggestions {sum(t['suggestion'] for t in turns)}, product "
          f"{sum(t['product'] for t in turns)}): labeled now {lt}, cached {len(turns) - len(new_t)}, unlabeled "
          f"{len(turns) - len(window)}{f' ({left_t} left by the budget cap)' if left_t else ''}")
    print(f"types: {by_type}")
    print(f"correction themes: {by_theme}")
    lw = [had[x["id"]] for x in found if x["id"] in had]
    print(f"ledger lessons {len(found)}: labeled now {ll}, unlabeled {len(found) - len(lw)}"
          f"{f' ({left_l} left by the budget cap)' if left_l else ''}; themes: {counts(lw)[1]}")
    over = spent > cap
    print(f"cost ${spent:.2f} of ${cap:.2f} cap{f' and {unknown} call of unknown cost' if unknown else ''}"
          f"{'; over the cap' if over else ''}")
    if unreadable:
        print(f"cos improve: incomplete: {unreadable} transcripts could not be read", file=sys.stderr)
    return 1 if ft or fl or unknown or over or unreadable else 0


def sample(args):
    rng = random.Random(int(flags(args, {"--seed": "0"})["--seed"]))
    sent = launches()  # rows cached before kickoffs were told apart
    rows = [r for r in cached(os.path.join(state(), "turns.jsonl")).values()
            if not sent_by_cos(r["text"], sent)]
    flagged = [r for r in rows if r["type"] == "correction"]
    rest = [r for r in rows if r["type"] != "correction"]
    if len(flagged) < SAMPLE or len(rest) < SAMPLE:
        print(f"cos improve: too few labeled turns for a sample: {len(flagged)} flagged and {len(rest)} unflagged, "
              f"{SAMPLE} of each needed; mine more days or another machine first", file=sys.stderr)
        return 1
    key = [{"id": r["id"], "miner_type": r["type"], "stratum": stratum, "stratum_size": len(pool)}
           for stratum, pool in (("flagged", flagged), ("unflagged", rest)) for r in rng.sample(pool, SAMPLE)]
    rng.shuffle(key)  # the labeler sees neither the miner's answer nor its order
    by = {r["id"]: r for r in rows}
    path = os.path.join(private(), f"sample-{day(time.time())}.jsonl")
    made = []
    try:  # never over a sample or key that may hold your labels or their weights
        for p in (path, keyfile(path)):
            made.append((p, os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)))
    except FileExistsError:
        for p, fd in made:
            os.close(fd)
            os.unlink(p)
        print(f"cos improve: {path} or its key exists; label and score them, or move both away", file=sys.stderr)
        return 1
    with os.fdopen(made[0][1], "w") as fh:
        fh.writelines(json.dumps({"id": k["id"], "prev": by[k["id"]]["prev"], "text": by[k["id"]]["text"],
                                  "label": None}) + "\n" for k in key)
    with os.fdopen(made[1][1], "w") as fh:
        fh.writelines(json.dumps(k) + "\n" for k in key)
    print(f"wrote {path}: {SAMPLE} of {len(flagged)} flagged and {SAMPLE} of {len(rest)} unflagged, shuffled; set "
          f"each `label` to one of {', '.join(TYPES)}, then run cos improve score {path}")
    return 0


def keyfile(path):
    return path[:-len(".jsonl")] + ".key.jsonl"


def records(path):
    """Each JSON object in a file you edited by hand, a last line with no newline included; ValueError names a
    line that is not one."""
    out = []
    with open(path) as fh:
        for n, line in enumerate(fh.read().splitlines(), 1):
            if line.strip():
                r = json.loads(line) if line.strip().startswith("{") else None
                if not isinstance(r, dict):
                    raise ValueError(f"{path}:{n}: not a JSON object")
                out.append(r)
    return out


def score(args):
    if len(args) != 1:
        return usage()
    try:
        labels, key = records(args[0]), records(keyfile(args[0]))
    except (OSError, ValueError) as exc:
        print(f"cos improve: {exc}", file=sys.stderr)
        return 1
    meta = {k.get("id"): k for k in key if k.get("stratum") in ("flagged", "unflagged")}
    sampled = [dict(meta[r["id"]], label=r.get("label")) for r in labels if r.get("id") in meta]
    rows = list({r["id"]: r for r in sampled if r["label"] in TYPES}.values())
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
    # exact fractions, so a score of exactly 0.8 meets the gate
    precision = Fraction(f["hit"], f["n"]) if f["n"] else None
    tp = Fraction(f["hit"] * f["size"], f["n"]) if f["n"] else 0
    fn = Fraction(u["hit"] * u["size"], u["n"]) if u["n"] else 0
    recall = tp / (tp + fn) if f["n"] and u["n"] and tp + fn else None  # no unflagged label, no evidence of misses
    if f["n"] < SAMPLE or u["n"] < SAMPLE or len(rows) < len(sampled):
        gate = f"provisional (labeled flagged {f['n']}/{SAMPLE}, unflagged {u['n']}/{SAMPLE})"
    else:
        gate = "pass" if precision is not None and recall is not None and min(precision, recall) >= Fraction(4, 5) \
            else "fail"

    def shown(x):
        return None if x is None else round(float(x), 3)
    print(f"labeled {len(rows)} of {len(sampled)}: precision {shown(precision)} ({f['hit']}/{f['n']} flagged are "
          f"corrections), recall {shown(recall)} weighted (raw {f['hit']}/{f['hit'] + u['hit']}; "
          f"{u['hit']}/{u['n']} unflagged are corrections, of {u['size']}); gate (both >= 0.8 on "
          f"{SAMPLE} labels per stratum) {gate}")
    return 0


def wilson(k, n):
    """The Wilson score interval (z 1.96) of k agreed in n, or None when n is 0."""
    if not n:
        return None
    p, q = k / n, Z * Z / n
    mid, half = p + q / 2, Z * math.sqrt(p * (1 - p) / n + q / (4 * n))
    return [(mid - half) / (1 + q), (mid + half) / (1 + q)]


def classify(kind, verdict, reason, ask):
    """(the class of a human's decision, the option it picked); the chief recommends a ready PR's merge and an ask's
    first option (cos queue's dialog marks it Recommended). An ask with no options recommends nothing (the dialog
    offers plain Approve and Reject), so it is unclear, as is one not found."""
    if kind == "ready":
        return ("agreed" if verdict == "approve" else "rejected"), None
    # the options as cos queue shows them (review_queue.ledger_items): one line each, empty ones dropped
    options = [o for o in (prstate.one_line(x) for x in (ask or {}).get("options") or [] if isinstance(x, str)) if o]
    if not options:
        return "unclear", None
    if verdict == "reject":
        return "rejected", None
    head = reason.partition(":")[0].strip()
    if reason not in options and sum((o.split(":")[0].strip() or o) == head for o in options) > 1:
        return "unclear", None  # cos queue --next sends a shared id alone: which option it meant is lost
    option = review_queue.picked({"options": options}, "approve", reason)[0]
    if option:
        return ("agreed" if option == options[0] else "other"), option
    return ("free_text" if reason else "unclear"), None


def decided():
    """Every human decision on an ask or a ready PR in every ledger, by (at, ledger, seq): {id, at, asked, seq, kind,
    ledger, class, option, reason, later_lesson, reversed}. One per ledger, item and head, and one per key for an ask
    with a key, since a question asked again would leak its answer: the first, which a later one with another answer
    (class or option) marks reversed. asked: when its ask was asked, else when it was decided. later_lesson: a
    `lesson:` said on its task after it."""
    rows = []
    for d in ledgers():
        name, events = os.path.basename(d), actions.lines(os.path.join(d, "events.jsonl"))
        asks = {e.get("seq"): e for e in events if e.get("kind") == "ask"}
        lessons = {}
        for e in events:
            if e.get("kind") == "say" and str(e.get("text")).startswith("lesson:"):
                lessons.setdefault(e.get("task"), []).append(e.get("seq"))
        first = {}
        for e in events:
            kind, at, seq = e.get("item_kind"), prstate.epoch(e.get("at")), e.get("seq")
            if e.get("kind") != "decision" or e.get("by") != "human" or kind not in ("ask", "ready") \
                    or e.get("verdict") not in ("approve", "reject") or at is None:
                continue
            m = ASKED.search(str(e.get("item")))
            n = e["n"] if isinstance(e.get("n"), int) else int(m[1]) if m else None
            ask = asks.get(n) if kind == "ask" else None
            reason = str(e.get("reason") or "")
            cls, option = classify(kind, e["verdict"], reason, ask)
            same = ("key", ask["key"]) if ask and ask.get("key") else (e.get("item"), e.get("sha") or "")
            if same in first:
                first[same]["reversed"] |= (first[same]["class"], first[same]["option"]) != (cls, option)
                continue
            first[same] = {"id": f"{name}:{seq}", "at": at, "seq": seq, "kind": kind, "ledger": name, "class": cls,
                           "asked": (prstate.epoch(ask.get("at")) if ask else None) or at,
                           "option": option, "reason": reason, "reversed": False,
                           "later_lesson": any(s > seq for s in lessons.get(e.get("task"), ()))}
        rows += first.values()
    return sorted(rows, key=lambda r: (r["at"], r["ledger"], r["seq"]))


def group(kind, ledger, rows):
    """One week's counts for a decision kind and ledger; a merge is protected: reported, never permission, so no
    interrupt it would save."""
    c = Counter(r["class"] for r in rows)
    k, n, ready = c["agreed"], sum(c[x] for x in DECIDED), kind == "ready"
    w = wilson(k, n)
    return {"kind": kind, "ledger": ledger, "n": len(rows), **{x: c[x] for x in DECIDED + ("unclear",)},
            "agreement": ratio(k, n, 3), "wilson95": [round(x, 3) for x in w] if w else None,
            "saved": None if ready else k, "later_lesson": sum(r["later_lesson"] for r in rows),
            "reversed": sum(r["reversed"] for r in rows), "protected": ready}


def learn(seen, r):
    """Count a labeled row into the bucket predictor's [agreed, rows], per (kind, ledger) and per kind."""
    for b in ((r["kind"], r["ledger"]), r["kind"]):
        got = seen.setdefault(b, [0, 0])
        got[0] += r["class"] == "agreed"
        got[1] += 1


def bucket(seen, row):
    """"recommended" when the human agreed in row's (kind, ledger) bucket, or its kind's when that one has under
    MIN_ROWS rows, with a Wilson lower bound of at least FLOOR; else "ask"."""
    for b in ((row["kind"], row["ledger"]), row["kind"]):
        k, n = seen.get(b, (0, 0))
        if n >= MIN_ROWS:
            return "recommended" if wilson(k, n)[0] >= FLOOR else "ask"
    return "ask"


PREDICTORS = {"baseline": lambda seen, row: "recommended", PREDICTOR: bucket}


def tally(guesses):
    """Counts over (kind, label, guess): a guess of "recommended" is correct when the human agreed, and a false
    approve, by its consequence, when the human decided otherwise; saved counts correct guesses on asks only."""
    t = {"n": 0, "guessed": 0, "correct": 0, "abstained": 0, "false_approve": {"merge": 0, "ask": 0}, "saved": 0}
    for kind, label, guess in guesses:
        t["n"] += 1
        if guess != "recommended":
            t["abstained"] += 1
            continue
        t["guessed"] += 1
        if label == "agreed":
            t["correct"] += 1
            t["saved"] += kind == "ask"
        elif label != "unclear":
            t["false_approve"]["merge" if kind == "ready" else "ask"] += 1
    return t


def summary(t):
    f = t["false_approve"]
    return f"guessed {t['guessed']}, correct {t['correct']}, false approves {f['merge']} merge {f['ask']} ask"


def save(path, doc):
    """Write doc whole to path, 0600: a tmp file renamed over it."""
    with open(private(path + ".tmp"), "w") as fh:
        json.dump(doc, fh, indent=2)
    os.replace(path + ".tmp", path)


def decisions(args):
    n = int(flags(args, {"--weeks": "4"})["--weeks"])
    out = os.path.join(private(), "decisions")
    os.makedirs(out, 0o700, exist_ok=True)
    with open(private(os.path.join(out, "run.lock")), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one run at a time: two would append the same shadow row twice
        return report(n, out)


def report(n, out):
    now, rows = time.time(), decided()
    for start in week_starts(n, now + WEEK_S):  # the last n weeks, this one included
        k, partial = week_of(start), start + WEEK_S > now
        mine = [r for r in rows if week_of(r["at"]) == k]
        groups = [group(kind, ledger, [r for r in mine if (r["kind"], r["ledger"]) == (kind, ledger)])
                  for kind, ledger in sorted({(r["kind"], r["ledger"]) for r in mine})]
        save(os.path.join(out, f"{k}.json"), {
            "week": k, "from": day(start), "to": day(start + WEEK_S), "partial": partial, "groups": groups,
            "rows": [{"id": r["id"], "at": day_time(r["at"]), **{x: r[x] for x in (
                "kind", "ledger", "class", "option", "reason", "later_lesson", "reversed")}} for r in mine],
            "notes": ["the chief recommends an ask's first option and a ready PR's merge",
                      "agreement is agreed / (agreed + other + free_text + rejected); unclear is reported apart",
                      "saved: the interrupts a predictor at this agreement would have saved, the agreed asks; a "
                      "merge is protected: reported, never treated as permission",
                      "one row per ledger, item and head, and per key for an ask with a key: the first",
                      "a Hold in the asker's question records nothing, so the merge figures cover recorded merges "
                      "and send-backs only",
                      "protected and a false approve's consequence follow the item kind, so an ask whose option "
                      "itself merges counts as an ask",
                      "saved counts decisions, not whole dialogs the human could have skipped"]})
        for g in groups:
            w = g["wilson95"]
            print(f"{k}{' (partial)' if partial else ''} {g['kind']} {g['ledger']}: n {g['n']}, agreed {g['agreed']}, "
                  f"other {g['other']}, free-text {g['free_text']}, rejected {g['rejected']}, unclear "
                  f"{g['unclear']}, agreement {g['agreement']}{f' [{w[0]}, {w[1]}]' if w else ''}, "
                  + ("protected" if g["protected"] else f"saved {g['saved']}"))
        if not groups:
            print(f"{k}{' (partial)' if partial else ''}: no decisions")
    labeled = [r for r in rows if r["class"] != "unclear"]
    cut, seen = len(labeled) * 4 // 5, {}  # floor(0.8 n), the oldest
    for r in labeled[:cut]:
        learn(seen, r)
    test = labeled[cut:]
    scored = {name: tally((r["kind"], r["class"], guess(seen, r)) for r in test) for name, guess in PREDICTORS.items()}
    save(os.path.join(out, "holdout.json"), {
        "rows": len(labeled), "train": cut, "test": len(test), "test_from": day_time(test[0]["at"]) if test else None,
        "predictors": scored,
        "notes": ["both predictors see the same split: the oldest 80% of rows train, the rest test; unclear rows are "
                  "in neither",
                  "a guess is recommended (take the chief's recommendation) or ask (leave it to the human)",
                  "false_approve: a guess the human did not agree with, by consequence; saved: correct guesses on "
                  "asks only, since a merge is protected"]})
    for name, t in scored.items():
        print(f"holdout {name}: test {t['n']} of {len(labeled)}, {summary(t)}, abstained {t['abstained']}, saved "
              f"{t['saved']}")
    path = private(os.path.join(out, "shadow.jsonl"))
    # a predictor's own rows: a new version (bump PREDICTOR whenever its rule changes) guesses every row afresh
    mine = [x for x in actions.lines(path) if x.get("predictor") == PREDICTOR]
    have, seen, guesses, i = {x.get("id") for x in mine}, {}, {}, 0
    # each guess learns only from the rows decided before its ask was asked: a dialog's asks share one state
    for r in sorted(rows, key=lambda r: r["asked"]):
        while i < len(labeled) and labeled[i]["at"] < r["asked"]:
            learn(seen, labeled[i])
            i += 1
        guesses[r["id"]] = bucket(seen, r)
    new = [{"id": r["id"], "at": day_time(r["at"]), "kind": r["kind"], "ledger": r["ledger"], "predictor": PREDICTOR,
            "guess": guesses[r["id"]], "label": r["class"], "recorded_at": day_time(now)}
           for r in rows if r["id"] not in have]
    if new:
        actions.append(path, new)
    t = tally((x.get("kind"), x.get("label"), x.get("guess")) for x in {x.get("id"): x for x in mine + new}.values())
    print(f"shadow {PREDICTOR}: rows {t['n']} (new {len(new)}), {summary(t)}; nothing acts on a guess")
    print(f"wrote {out}")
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
    verbs = {"metrics": metrics, "mine": mine, "sample": sample, "score": score, "decisions": decisions}
    if not argv or argv[0] not in verbs:
        return usage()
    try:
        return verbs[argv[0]](argv[1:])
    except ValueError:
        return usage()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
