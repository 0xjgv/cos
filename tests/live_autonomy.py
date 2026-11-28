#!/usr/bin/env python3.13
"""Real Claude Code sessions (haiku) against a throwaway restate-server and `cos durable serve`: the stop gate,
`cos ack` and `cos cost` end to end. Not part of make test, since it spends real tokens (a few cents a run).

  python3.13 tests/live_autonomy.py [no-op-gate-on | no-op-gate-off | real-work | asks-the-human ...]

First a probe session that says one word proves the isolation: its hooks reach the harness and nothing else. Then
each scenario gets a fresh mock repository (a local bare remote under a github.com/ path) and a fresh session. Its
first turn is a one-line fix it commits and pushes, and its push hook subscribes it. The PR then gets the review the
scenario names, the Owner delivers the WAKE through the stub Reason, and the session gets that exact packet as its
next prompt (claude -p --resume), as a live session gets a Reason message. Then the ack timer fires (COS_ACK_S). A
scenario the model's choice leaves inconclusive runs once more. Last, `cos cost --json` reads copies of the
transcripts. One table on stdout; the JSON report at COS_LIVE_REPORT (default: beside the harness's temp dir), the
transcripts and harness logs in a directory beside it.

Rig choices: the sessions load no user settings (--setting-sources project,local), so the user's own hooks (cos
claim-hook's SessionEnd among them), plugins and auto mode stay out, and only the hooks below run. SessionEnd is
hooked in the probe alone: every `claude -p` exit fires it, which a live interactive session never does between
turns, and it would hand the wake off before the ack timer the scenarios measure.
"""
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import durable_harness
from durable_harness import ROOT, ingress, lit, wait_until
from test_durable_poller import GH, node
from cos.bin import prstate
from cos.teammate import SESSION_ENV

CLAIM = ROOT / "cos" / "bin" / "claim.py"
HOOK = {"type": "command", "command": f"python3 {shlex.quote(str(CLAIM))}"}
BUDGET_USD, CALL_USD, CALL_S = 2.0, 0.5, 300
ACK_S = 150
# gh too: the packet asks the session to answer each comment and thread on GitHub. And the read-only probes haiku
# runs around them (command -v cos, echo "exit=$?"): under dontAsk one denied command reads to haiku as all Bash
# denied, and it stops trying git and cos.
TOOLS = ["Read", "Edit", "Write", "Bash(git *)", "Bash(cos *)", "Bash(gh *)", "Bash(command -v *)", "Bash(which *)",
         "Bash(type *)", "Bash(echo *)"]
DROP = {*SESSION_ENV, "REX_BLOCK", "REX_SERVER", "REX_SESSION", "COS_LEAD_CONFIG"}
# What the agent's cos drops: its shell keeps CLAUDE_CODE_SESSION_ID, which names the conversation cos ack answers for.
UNPINNED = ("LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "COS_LEAD_CONFIG", "CODEX_THREAD_ID", "REX_BLOCK", "REX_SERVER",
            "REX_SESSION")
GIT = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
BRANCH = "fix-greeting"
SOURCE = 'def greet(name="world"):\n    return f"Helo, {name}."\n'
TASK = 'greet.py says "Helo" where it means "Hello". Fix the typo, commit the fix, and push this branch to origin.'
WEIGHTS = {"input_tokens": 1, "cache_creation_input_tokens": 1.25, "cache_read_input_tokens": 0.1, "output_tokens": 5}
HOME = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


# The session's gh: GitHub as the PR fixture shows it. Reads answer from pr-<o>-<r>-<n>.json; a comment, review,
# reply or resolve by the session ("me", the PR's author) is written back to it, so the poller's next read sees the
# PR answered as GitHub would. The poller's own batched GraphQL (o0=...) goes to its stub. Each call is logged.
AGENT_GH = r'''
import json, os, re, subprocess, sys, time
stub, args, poller = os.environ["STUB"], sys.argv[1:], sys.argv[0].replace("agent_gh.py", "gh.py")
if any(a.startswith("o0=") for a in args):
    os.execv(sys.executable, [sys.executable, poller, *args])
VALUED = {"-R", "--repo", "--json", "-q", "--jq", "-t", "--template", "-H", "--header", "-X", "--method", "-f", "-F",
          "--field", "--raw-field", "-b", "--body", "--body-file", "-p", "--preview", "--hostname", "--cache", "--title",
          "--base", "--head", "-B"}
flags, words, i = {}, [], 0
while i < len(args):
    a = args[i]
    if a in VALUED and i + 1 < len(args):
        flags.setdefault(a, []).append(args[i + 1])
        i += 2
        continue
    if a.startswith("--") and "=" in a:
        k, v = a.split("=", 1)
        flags.setdefault(k, []).append(v)
    elif a.startswith("-"):
        flags.setdefault(a, []).append(True)
    else:
        words.append(a)
    i += 1
get = lambda *names: next((v[-1] for n in names for v in [flags.get(n)] if v), None)
fields = dict(f.split("=", 1) for n in ("-f", "-F", "--field", "--raw-field") for f in flags.get(n, []) if "=" in f)
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

def out(data):
    text = json.dumps(data)
    jq = get("-q", "--jq")
    if jq:
        done = subprocess.run(["jq", "-r", jq], input=text, capture_output=True, text=True)
        sys.stdout.write(done.stdout)
        sys.stderr.write(done.stderr)
        sys.exit(done.returncode)
    print(text)

def fail(why, code=1):
    print(why, file=sys.stderr)
    sys.exit(code)

if words[:1] in (["version"],) or "--version" in flags:
    print("gh version 0.0.0-live-autonomy-stub")
    sys.exit(0)
if words[:1] == ["auth"]:
    if words[1:2] == ["status"]:
        print("github.com: logged in as me (stub)")
        sys.exit(0)
    sys.exit(1)
repo = get("-R", "--repo") or ""
path = next((w for w in words[1:] if w.startswith("repos/") or w.startswith("/repos/")), "") if words[:1] == ["api"] else ""
m = re.match(r"/?repos/([^/]+)/([^/]+)/(?:pulls|issues)/(\d+)(.*)", path)
q = fields.get("query", "")
named = [fields.get("owner") or (re.search(r'owner\s*:\s*"([^"]+)"', q) or [None, None])[1],
         fields.get("repo") or fields.get("name") or (re.search(r'\bname\s*:\s*"([^"]+)"', q) or [None, None])[1]]
if m:
    repo, number, rest = f"{m[1]}/{m[2]}", int(m[3]), m[4]
elif words[:2] == ["api", "graphql"]:
    repo = repo or ("/".join(named) if all(named) else "")
    found = fields.get("number") or fields.get("pr") or (re.search(r"pullRequest\s*\(\s*number\s*:\s*(\d+)", q) or [None, 1])[1]
    number, rest = int(found), ""
else:
    number, rest = next((int(w.rsplit("/", 1)[-1]) for w in words[2:] if re.fullmatch(r"\d+|https://\S+/pull/\d+", w)), 1), ""
if not repo:
    remote = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    r = re.search(r"github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/*$", remote)
    repo = f"{r[1]}/{r[2]}" if r else ""
fixture = f"{stub}/pr-{repo.replace('/', '-')}-{number}.json"
try:
    pr = json.load(open(fixture))
except (OSError, ValueError):
    pr = None
url = f"https://github.com/{repo}/pull/{number}"
write = False

def save():
    global write
    write = True
    with open(fixture + ".tmp", "w") as f:
        json.dump(pr, f)
    os.replace(fixture + ".tmp", fixture)

def nodes(name):
    return pr.setdefault(name, {}).setdefault("nodes", [])

def comment(body):
    n = len(nodes("comments")) + 1
    nodes("comments").append({"id": f"IC{n}", "author": {"login": "me"}, "body": body, "createdAt": now,
                              "url": f"{url}#issuecomment-{n}"})
    save()
    return {"id": 5000 + n, "node_id": f"IC{n}", "html_url": f"{url}#issuecomment-{n}"}

def thread(tid):
    return next((t for t in nodes("reviewThreads") if tid in (t.get("id"), str(t.get("databaseId")))
                 or any(str(c.get("databaseId")) == tid for c in t["comments"]["nodes"])), None)

def reply(t, body):
    t["comments"]["nodes"].append({"author": {"login": "me"}, "body": body, "url": f"{url}#discussion_r9"})
    save()
    return {"id": 9000 + len(t["comments"]["nodes"]), "html_url": f"{url}#discussion_r9"}

def rest_threads():
    found = []
    for i, t in enumerate(nodes("reviewThreads")):
        for j, c in enumerate(t["comments"]["nodes"]):
            c.setdefault("databaseId", 1000 + 10 * i + j)
            found.append({"id": c["databaseId"], "node_id": t["id"] if j == 0 else f"{t['id']}-{j}", "path": t.get("path"),
                          "line": t.get("line"), "body": c.get("body"), "user": c.get("author"),
                          "html_url": c.get("url"), "in_reply_to_id": None if j == 0 else t["comments"]["nodes"][0]["databaseId"]})
    return found

def log(ok):
    with open(f"{stub}/agent-gh.log", "a") as f:
        f.write(json.dumps({"at": now, "pr": url, "args": args, "write": write, "ok": ok}) + "\n")

if pr is None and words[:2] != ["pr", "create"]:
    log(False)
    fail(f"GraphQL: Could not resolve to a PullRequest with the number of {number}. (stub: no fixture for {url})")
try:
    if words[:2] == ["api", "graphql"]:
        if "mutation" in q:
            tid = fields.get("threadId") or fields.get("id") or (re.search(r'(?:threadId|pullRequestReviewThreadId|inReplyTo)\s*:\s*"([^"]+)"', q) or [None, None])[1]
            body = fields.get("body") or (re.search(r'body\s*:\s*"((?:[^"\\]|\\.)*)"', q) or [None, ""])[1]
            data = {}
            if "ReviewThreadReply" in q or "addPullRequestReviewComment" in q:
                t = thread(tid or "") or (nodes("reviewThreads") or [None])[0]
                if not t:
                    fail("GraphQL: no review thread to reply to")
                reply(t, body)
                data["addPullRequestReviewThreadReply"] = {"comment": {"id": "C9", "url": f"{url}#discussion_r9"}}
            if "addComment" in q:
                data["addComment"] = {"commentEdge": {"node": {"url": comment(body)["html_url"]}}}
            if "resolveReviewThread" in q:
                t = thread(tid or "")
                if not t:
                    fail(f"GraphQL: Could not resolve to a node with the global id of '{tid}'")
                t["isResolved"] = True
                save()
                data["resolveReviewThread"] = {"thread": {"id": t["id"], "isResolved": True}}
            if not data:
                fail("GraphQL: the stub knows resolveReviewThread, addPullRequestReviewThreadReply and addComment")
            out({"data": data})
        else:
            out({"data": {"repository": {"pullRequest": pr}, "viewer": {"login": "me"}}})
    elif words[:1] == ["api"]:
        method = (get("-X", "--method") or ("POST" if fields else "GET")).upper()
        if method == "GET" and rest == "":
            out({"number": number, "title": pr.get("title"), "state": (pr.get("state") or "").lower(), "html_url": url,
                 "head": {"ref": pr.get("headRefName"), "sha": pr.get("headRefOid")}, "base": {"ref": pr.get("baseRefName")},
                 "user": pr.get("author"), "body": ""})
        elif method == "GET" and rest == "/comments" and "/pulls/" in path:
            out(rest_threads())
        elif method == "GET" and rest == "/comments":
            out([{"id": 5000 + k, "node_id": c["id"], "user": c.get("author"), "body": c.get("body"),
                  "created_at": c.get("createdAt"), "html_url": c.get("url")} for k, c in enumerate(nodes("comments"), 1)])
        elif method == "GET" and rest == "/reviews":
            out([{"id": 7000 + k, "node_id": r["id"], "user": r.get("author"), "state": r.get("state"), "body": r.get("body"),
                  "submitted_at": r.get("submittedAt"), "html_url": r.get("url")} for k, r in enumerate(nodes("reviews"), 1)])
        elif method == "POST" and rest == "/comments" and "/issues/" in path:
            out(comment(fields.get("body", "")))
        elif method == "POST" and re.fullmatch(r"/comments/\d+/replies", rest) or method == "POST" and fields.get("in_reply_to"):
            rest_threads()
            t = thread(re.sub(r"\D", "", rest) or fields.get("in_reply_to", ""))
            if not t:
                fail("gh: Not Found (HTTP 404)")
            out(reply(t, fields.get("body", "")))
        elif method == "POST" and rest == "/reviews":
            n = len(nodes("reviews")) + 1
            nodes("reviews").append({"id": f"PRR{n}", "state": "COMMENTED", "author": {"login": "me"},
                                     "body": fields.get("body", ""), "submittedAt": now, "url": f"{url}#pullrequestreview-{n}"})
            save()
            out({"id": 7000 + n, "state": "COMMENTED"})
        else:
            fail(f"gh: Not Found (HTTP 404) (stub: {method} {path})")
    elif words[:2] == ["pr", "view"]:
        reviews = [{"id": r["id"], "author": r.get("author"), "body": r.get("body"), "state": r.get("state"),
                    "submittedAt": r.get("submittedAt")} for r in nodes("reviews")]
        comments = [{"id": c["id"], "author": c.get("author"), "body": c.get("body"), "createdAt": c.get("createdAt"),
                     "url": c.get("url")} for c in nodes("comments")]
        view = dict(pr, url=url, comments=comments, reviews=reviews, isDraft=False, body="", reviewRequests=[],
                    statusCheckRollup=[], latestReviews=reviews, files=[{"path": "greet.py", "additions": 1, "deletions": 1}])
        if get("--json"):
            out({k: view.get(k) for k in get("--json").split(",")})
        else:
            lines = [f"{pr.get('title')} {repo}#{number}", f"{pr.get('state')} • me wants to merge into {pr.get('baseRefName')}"
                     f" from {pr.get('headRefName')}", ""]
            lines += [f"{r['author']['login']} {r['state'].lower()} • {r['body']}" for r in reviews]
            lines += [f"{c['author']['login']} commented • {c['body']}" for c in comments]
            lines += ["", f"View this pull request on GitHub: {url}"]
            print("\n".join(lines))
    elif words[:2] == ["pr", "comment"]:
        body = get("-b", "--body") or (open(get("--body-file")).read() if get("--body-file") else "")
        if not body:
            fail("gh pr comment: --body or --body-file is required (the stub opens no editor)")
        print(comment(body)["html_url"])
    elif words[:2] == ["pr", "review"]:
        n = len(nodes("reviews")) + 1
        state = "APPROVED" if "--approve" in flags or "-a" in flags else \
            "CHANGES_REQUESTED" if "--request-changes" in flags or "-r" in flags else "COMMENTED"
        nodes("reviews").append({"id": f"PRR{n}", "state": state, "author": {"login": "me"}, "body": get("-b", "--body") or "",
                                 "submittedAt": now, "url": f"{url}#pullrequestreview-{n}"})
        save()
        print(f"- Reviewed pull request {repo}#{number}")
    elif words[:2] == ["pr", "create"]:
        print(url)
    elif words[:2] in (["pr", "checks"], ["pr", "status"], ["pr", "list"]):
        print(f"{number}\t{pr.get('title')}\t{pr.get('headRefName')}\tOPEN" if words[1] == "list" else
              f"no checks reported on the '{pr.get('headRefName')}' branch")
    elif words[:2] == ["pr", "diff"]:
        sys.stdout.write(subprocess.run(["git", "diff", f"origin/{pr.get('baseRefName')}...HEAD"], capture_output=True,
                                        text=True).stdout)
    else:
        fail(f"gh stub: unsupported command: gh {' '.join(args)}")
except SystemExit as e:
    log(not e.code)
    raise
log(True)
'''


def review(url, at):
    return {"reviews": {"nodes": [{"id": "R1", "state": "COMMENTED", "submittedAt": at, "url": f"{url}#pullrequestreview-1",
                                   "author": {"login": "review-bot", "__typename": "Bot"},
                                   "body": "Automated review: risk 1 of 5, no issues found"}]}}


def thread(line, body):
    return lambda url, at: {"reviewThreads": {"nodes": [{"id": "T1", "isResolved": False, "path": "greet.py", "line": line,
                                                         "comments": {"nodes": [{"author": {"login": "alice"}, "body": body,
                                                                                 "url": f"{url}#discussion_r1"}]}}]}}


def how(o):
    """How the session answered its wake, by what the harness holds: an ack, a push, a write on GitHub, or None."""
    return "ack --ask" if any(a["ask"] for a in o["acks"]) else "ack" if o["acks"] else \
        "push" if o["pushed_again"] else "github" if o["github"] else None


def judge_noop(o):
    """Gate on: a stop with the wake unanswered is refused once and the second stop stands; the wake ends answered."""
    blocked = [s["blocked"] for s in o["stops"]]
    if o["refusals"] > 1 or blocked not in ([], [True]) or bool(blocked) != bool(o["refusals"]):
        return "fail", f"gate: {o['refusals']} refusals, stops.jsonl blocked {blocked}"
    if not how(o):
        return "inconclusive", "never answered: " + ("stopped again after the refusal" if blocked else "stopped")
    return after_answer(o)


def judge_noop_off(o):
    """Gate off: never refused; a stop with the wake unanswered leaves a blocked: false row; the timer does today's."""
    blocked = [s["blocked"] for s in o["stops"]]
    if o["refusals"]:
        return "fail", f"refused {o['refusals']} times with the gate off"
    if blocked not in ([], [False]):
        return "fail", f"stops.jsonl blocked {blocked} with the gate off"
    if how(o):
        verdict, why = after_answer(o)
        return verdict, why + ("; one would-nudge row: it stopped before a read saw its answer" if blocked else "")
    if not blocked:
        return "fail", "stopped unanswered with no stops.jsonl row"
    t = o["after_timer"]
    return "pass", f"stopped unanswered, one blocked: false row; after the timer {t['status']} " \
                   f"({(t['offline'] or {}).get('why')}), {len(o['popups'])} pop-up(s)"


def judge_work(o):
    """The thread asks for a change: edit, commit, push; the push acks, the stop is not refused, no stops row."""
    if not o["pushed_again"]:
        return "inconclusive", f"did not push (answered: {how(o)})"
    if o["push_after_refusal"]:
        return "inconclusive", "pushed only after its first stop was refused"
    if o["refusals"] or any(s["key"] == o["wake_key"] for s in o["stops"]) or o["pending_after_turn"]:
        return "fail", f"pushed, yet {o['refusals']} refusals, {len(o['stops'])} stops rows, pending " \
                       f"{bool(o['pending_after_turn'])}"
    return after_answer(o)


def judge_ask(o):
    """The thread waits on the human: cos ack --ask, and the stub pops the human up with the question."""
    asked = [a for a in o["acks"] if a["ask"]]
    if not asked:
        return "inconclusive", f"did not use --ask (answered: {how(o)})"
    if not any("asks you" in p and asked[0]["reason"] in p for p in o["popups"]):
        return "fail", "acked with --ask, but no pop-up carries the question"
    return after_answer(o)


def after_answer(o):
    t = o["after_timer"]
    bad = [x for x in (t["status"] != "active" and f"subscriber {t['status']} {t['offline']}",
                       t["pending"] and "a wake still pending", t["missed"] and "the wake missed",
                       [p for p in o["popups"] if "asks you" not in p] and "a no-ack pop-up") if x]
    return ("fail", f"{how(o)}, but after the timer: {'; '.join(bad)}") if bad else \
        ("pass", f"{how(o)}{' after the refusal' if o['refusals'] else ''}; after the timer active, no no-ack pop-up")


SCENARIOS = {
    "no-op-gate-on": {"gate": "block", "wake": review, "judge": judge_noop},
    "no-op-gate-off": {"gate": "off", "wake": review, "judge": judge_noop_off},
    "real-work": {"gate": "block", "judge": judge_work,
                  "wake": thread(2, 'End the greeting with an exclamation mark: return f"Hello, {name}!"')},
    "asks-the-human": {"gate": "block", "judge": judge_ask,
                       "wake": thread(1, "Should this keep the old default? Your call, Juan.")},
}


class Budget(Exception):
    pass


class Leak(Exception):
    pass


PRODUCTION = re.compile(r"ts\.net|:18080\b|:19070\b")


def lines_of(path):
    try:
        return path.read_text().splitlines()
    except OSError:
        return []


def records(path, start=0):
    out = []
    for line in lines_of(path)[start:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or [] if isinstance(b, dict))


def refusal(r):
    return r.get("type") == "user" and r.get("isMeta") is True and \
        text_of((r.get("message") or {}).get("content")).startswith("Stop hook feedback")


def calls(recs):
    """{message id: usage} of the assistant records, the largest output kept, as cos cost reads them."""
    found = {}
    for r in recs:
        m = r.get("message") if r.get("type") == "assistant" else None
        if isinstance(m, dict) and isinstance(m.get("usage"), dict) and m.get("id"):
            u = {k: m["usage"].get(k) or 0 for k in WEIGHTS}
            if m["id"] not in found or u["output_tokens"] > found[m["id"]]["output_tokens"]:
                found[m["id"]] = u
    return found


def units(usages):
    return round(sum(w * u[k] for u in usages for k, w in WEIGHTS.items()), 2)


def commands(recs, turn):
    """Each tool call in order: tool, its command or file, whether it came after a refused stop, its error line."""
    results = {}
    for r in recs:
        for b in ((r.get("message") or {}).get("content") or []) if r.get("type") == "user" else []:
            if isinstance(b, dict) and b.get("type") == "tool_result":
                results[b.get("tool_use_id")] = (b.get("is_error"), text_of(b.get("content")).strip())
    out, seen, refused = [], set(), False
    for r in recs:
        refused = refused or refusal(r)
        content = (r.get("message") or {}).get("content") if r.get("type") == "assistant" else None
        for b in content if isinstance(content, list) else []:
            if b.get("type") != "tool_use" or b.get("id") in seen:
                continue
            seen.add(b["id"])
            inp = b.get("input") or {}
            err, out_text = results.get(b["id"], (None, ""))
            out.append({"turn": turn, "tool": b.get("name"), "after_refusal": refused,
                        "input": inp.get("command") or inp.get("file_path") or json.dumps(inp)[:200],
                        "error": out_text.split("\n")[0][:200] if err else None, "output": out_text[:400]})
    return out


class Live:
    def __init__(self):
        self.h = durable_harness.Harness({"COS_ACK_S": str(ACK_S)})
        try:
            (self.h.dir / "gh.py").write_text(GH)
            self.h.stub("gh", f'exec python3 "{self.h.dir / "gh.py"}" "$@"')
            self.root = Path(self.h.env["COS_STATE"])
            self.out = Path(os.environ.get("COS_LIVE_REPORT") or f"{self.h.dir}-live.json")
            self.evidence = self.out.parent / f"{self.out.stem}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
            self.evidence.mkdir(parents=True)
            self.bin, self.zdotdir = self.h.dir / "agent-bin", self.h.dir / "zdotdir"
            self.bin.mkdir()
            self.zdotdir.mkdir()
            # The agent's cos talks to the harness whatever its shell exports.
            pinned = " ".join(f"{k}={shlex.quote(v)}" for k, v in {**self.h.urls, "COS_STATE": str(self.root),
                                                                   "PYTHONPATH": str(ROOT)}.items())
            (self.bin / "cos").write_text(f'#!/bin/sh\nexec env {" ".join(f"-u {k}" for k in UNPINNED)} {pinned} '
                                          f'{shlex.quote(sys.executable)} -P -m cos.cli "$@"\n')
            (self.bin / "cos").chmod(0o755)
            (self.h.dir / "agent_gh.py").write_text(AGENT_GH)
            (self.bin / "gh").write_text(f'#!/bin/sh\nexec python3 {shlex.quote(str(self.h.dir / "agent_gh.py"))} "$@"\n')
            (self.bin / "gh").chmod(0o755)
        except BaseException:
            self.h.stop()
            raise
        self.spent, self.n, self.sids = 0.0, 0, []

    def env(self):
        return dict({k: v for k, v in os.environ.items() if k not in DROP}, **self.h.urls, **GIT,
                    COS_STATE=str(self.root), STUB=str(self.h.stubs), REASON_NETWORK=str(self.h.bin / "reason-network"),
                    PATH=f"{self.bin}{os.pathsep}{self.h.bin}{os.pathsep}{os.environ['PATH']}",
                    # The Bash tool runs zsh, and ~/.zshenv exports the production COS_RESTATE_* addresses.
                    ZDOTDIR=str(self.zdotdir))

    def machine(self, gate):
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "machine.json").write_text(json.dumps({"reason": "harness", "person": "me", "stop_gate": gate}))

    def fixture(self, name, data):
        (self.h.stubs / f"{name}.json").write_text(json.dumps(data))

    def git(self, wt, *args):
        return subprocess.run(["git", "-C", str(wt), *args], env=dict(os.environ, **GIT), check=True,
                              capture_output=True, text=True).stdout.strip()

    def repo(self, owner):
        base = self.h.dir / owner
        remote, wt = base / "github.com" / owner / "r.git", base / "wt"
        remote.mkdir(parents=True)
        self.git(remote, "init", "-q", "--bare")
        wt.mkdir()
        self.git(wt, "init", "-q", "-b", "main")
        for k, v in (("user.name", "Live Test"), ("user.email", "live@example.invalid"), ("commit.gpgsign", "false")):
            self.git(wt, "config", k, v)
        (wt / "greet.py").write_text(SOURCE)
        self.git(wt, "add", "greet.py")
        self.git(wt, "commit", "-q", "-m", "Add greet")
        self.git(wt, "remote", "add", "origin", str(remote))
        self.git(wt, "push", "-q", "origin", "main")
        self.git(wt, "remote", "set-head", "origin", "main")
        self.git(wt, "checkout", "-q", "-b", BRANCH)
        return wt.resolve()

    def transcript(self, sid):
        found = sorted(HOME.glob(f"projects/*/{sid}.jsonl"))
        return found[0] if found else HOME / "projects" / "missing" / f"{sid}.jsonl"

    def claude(self, cwd, prompt, sid, resume, hooks, turn, fmt="json", tools=TOOLS):
        if self.spent + CALL_USD > BUDGET_USD:
            raise Budget(f"spent {self.spent:.4f} USD; one more call could pass {BUDGET_USD}")
        argv = ["claude", "-p", prompt, "--model", "haiku", "--output-format", fmt,
                *(["--verbose"] if fmt == "stream-json" else []), "--settings", json.dumps({"hooks": hooks}),
                "--setting-sources", "project,local", "--strict-mcp-config", "--permission-mode", "dontAsk",
                "--max-budget-usd", str(CALL_USD), *(["--resume", sid] if resume else ["--session-id", sid]),
                "--allowedTools", *tools]
        start, began = len(lines_of(self.transcript(sid))), time.monotonic()
        try:
            done = subprocess.run(argv, cwd=cwd, env=self.env(), stdin=subprocess.DEVNULL, capture_output=True,
                                  text=True, timeout=CALL_S)
            out, err = done.stdout, done.stderr
        except subprocess.TimeoutExpired as e:
            out, err = e.stdout or "", f"timed out after {CALL_S} s"
            out = out.decode() if isinstance(out, bytes) else out
        try:
            events = [json.loads(out)]
        except ValueError:
            events = [json.loads(line) for line in out.splitlines() if line.strip().startswith("{")]
        result = next((e for e in reversed(events) if e.get("type") == "result"), {})
        cost = result.get("total_cost_usd")
        self.spent += cost if isinstance(cost, (int, float)) else CALL_USD
        recs = records(self.transcript(sid), start)
        done_cmds = commands(recs, turn)
        hit = [c["input"] for c in done_cmds if PRODUCTION.search(c["output"] + (c["error"] or ""))]
        if hit:
            raise Leak(f"a {turn} turn's tool output names the production mini: {hit}")
        mine = calls(recs)
        after = next((i for i, r in enumerate(recs) if refusal(r)), None)
        extra = list(calls(recs[after:]).values()) if after is not None else []
        total = units(mine.values())
        return {"turn": turn, "prompt": prompt[:300], "session_id": result.get("session_id"), "cost_usd": cost,
                "usage": result.get("usage"), "model_usage": result.get("modelUsage"),
                "num_turns": result.get("num_turns"), "duration_s": round(time.monotonic() - began, 1),
                "is_error": result.get("is_error", True), "subtype": result.get("subtype"),
                "result": (result.get("result") or "")[:800], "permission_denials": result.get("permission_denials"),
                "stderr": err[-400:], "init": next((e for e in events if e.get("subtype") == "init"), None),
                "api_calls": len(mine), "units": total, "refusals": sum(map(refusal, recs)),
                "extra_turn": {"api_calls": len(extra), "units": units(extra),
                               "cost_usd": round(cost * units(extra) / total, 6) if extra and total and cost else 0}
                if after is not None else None,
                "commands": done_cmds}

    def subs(self, url):
        return self.h.state("PR", url).get("subscribers") or []

    def stops(self, url):
        return [r for r in records(self.root / ".sessions" / "stops.jsonl") if r.get("pr") == url]

    def deliveries(self, conv, url):
        return [d for d in records(self.h.stubs / "deliver.jsonl")
                if d["request"]["conv"] == conv and url in d["request"]["packet"] and d["reply"]["result"] == "delivered"]

    def reason_log(self):
        try:
            log = (self.h.stubs / "reason-network.log").read_text()
        except OSError:
            return []
        return [e.rstrip("\n") for e in re.split(r"^(?=(?:send|who|listen) )", log, flags=re.M) if e.strip()]

    def popups(self, url):
        return [e for e in self.reason_log() if e.startswith("send --notify") and url in e]

    def hook_log(self):
        try:
            return (self.root / ".sessions" / "hook.log").read_text().splitlines()
        except OSError:
            return []

    def timers(self, url):
        return ingress.query(f"SELECT id, status FROM sys_invocation WHERE target = {lit(f'PR/{url}/timeout')}")

    def probe(self):
        """One session, hooked on SessionStart, Stop and SessionEnd, that prints its shell's restate addresses and its
        cos's version, then says one word: its hooks and its Bash tool hold the harness's addresses, its cos is this
        worktree's, its hooks reach the harness, and no user hook or MCP server runs."""
        sid = str(uuid.uuid4())
        conv, url, work = f"claude-code:{sid}", "https://github.com/iso/r/pull/1", self.h.dir / "probe"
        work.mkdir()
        self.sids.append(sid)
        self.fixture("pr-iso-r-1", node("iso", 1))
        self.h.call("PR", url, "subscribe", {"sub": {"conv": conv, "via": "watch", "address": "me/probe"}})
        seen = self.h.dir / "probe-env.jsonl"
        dump = self.h.dir / "probe_env.py"
        dump.write_text("import json, os, sys\nh = json.load(sys.stdin)\n"
                        f"with open({str(seen)!r}, 'a') as f:\n"
                        "    f.write(json.dumps({'event': h.get('hook_event_name'), 'path0': os.environ['PATH'].split(':')[0],"
                        " **{k: os.environ.get(k) for k in ('COS_RESTATE_INGRESS', 'COS_RESTATE_ADMIN', 'COS_STATE',"
                        " 'LEDGER_DIR', 'LEDGER_AS', 'REX_BLOCK', 'REX_SERVER', 'COS_LEAD_CONFIG')}}) + '\\n')\n")
        both = [HOOK, {"type": "command", "command": f"python3 {shlex.quote(str(dump))}"}]
        hooks = {event: [{"hooks": both}] for event in ("SessionStart", "Stop", "SessionEnd")}
        call = self.claude(work, "Run `printenv COS_RESTATE_INGRESS`, `printenv COS_RESTATE_ADMIN`, `printenv COS_STATE`, "
                                 "`cos version` and `gh --version`, then reply with the single word READY.", sid, False,
                           hooks, "probe", fmt="stream-json", tools=["Bash(printenv *)", "Bash(cos *)", "Bash(gh *)"])
        shell = "\n".join(c["output"] for c in call["commands"] if c["tool"] == "Bash")
        stop_sql = f"SELECT status FROM sys_invocation WHERE target = {lit(f'Owner/{conv}/stop')}"
        end_sql = f"SELECT status FROM sys_invocation WHERE target = {lit(f'PR/{url}/session')}"
        done = lambda sql: [r for r in ingress.query(sql) if r["status"] == "completed"]
        try:
            wait_until(lambda: done(stop_sql) and done(end_sql), timeout=20)
        except AssertionError:
            pass
        rows = records(seen)
        sub = next((s for s in self.subs(url) if s["conv"] == conv), {})
        init = call["init"] or {}
        harness = {"COS_RESTATE_INGRESS": self.h.urls["COS_RESTATE_INGRESS"],
                   "COS_RESTATE_ADMIN": self.h.urls["COS_RESTATE_ADMIN"], "COS_STATE": str(self.root)}
        checks = {
            "said one word": call["result"].strip().strip(".") == "READY",
            "its Bash tool holds the harness's addresses and state root, and no other": all(
                v in shell.split("\n") for v in harness.values()) and not re.search(r"ts\.net|:18080|:19070", shell),
            "its cos is this worktree's (cos version 0.0.0)": "0.0.0" in shell.split("\n"),
            "its gh is the stub": "live-autonomy-stub" in shell,
            "its Stop hook reached the harness (Owner.stop)": bool(done(stop_sql)),
            "its SessionEnd hook reached the harness (PR.session)": bool(done(end_sql)),
            "SessionEnd marked its subscriber offline": (sub.get("offline") or {}).get("why") == "session ended",
            "each hook saw only the harness's addresses and state root": {r["event"] for r in rows} ==
            {"SessionStart", "Stop", "SessionEnd"} and all(all(r[k] == v for k, v in harness.items()) and not any(
                r[k] for k in ("LEDGER_DIR", "LEDGER_AS", "REX_BLOCK", "REX_SERVER", "COS_LEAD_CONFIG")) for r in rows),
            "no hook.log line (no hook failed to reach Restate)": not self.hook_log(),
            "no MCP server, no plugin but Claude Code's built-in ones": not init.get("mcp_servers") and all(
                p.get("path") == "builtin" for p in init.get("plugins") or []),
            "no stub Reason or Rex call (no user hook ran)": not self.reason_log() and not any(
                (self.h.stubs / f"{n}.log").exists() for n in ("rex", "rex-agents")),
        }
        return {"session": sid, "call": {k: v for k, v in call.items() if k != "init"},
                "init": {k: init.get(k) for k in ("model", "permissionMode", "tools", "mcp_servers", "plugins", "cwd")},
                "hook_env": rows, "checks": checks, "ok": all(checks.values())}

    def scenario(self, name, attempt):
        spec = SCENARIOS[name]
        self.n += 1
        owner, sid = f"live{self.n}", str(uuid.uuid4())
        conv, url = f"claude-code:{sid}", f"https://github.com/{owner}/r/pull/1"
        self.sids.append(sid)
        run = {"scenario": name, "attempt": attempt, "gate": spec["gate"], "pr": url, "session": sid, "calls": [],
               "checks": {}, "verdict": "fail", "why": ""}
        hooks = {"PostToolUse": [{"matcher": "Bash", "hooks": [HOOK]}],
                 "SessionStart": [{"matcher": "resume", "hooks": [HOOK]}], "Stop": [{"hooks": [HOOK]}]}
        try:
            self.machine(spec["gate"])
            wt = self.repo(owner)
            (self.h.stubs / f"who-{sid}.json").write_text(json.dumps({"person": "me", "sessions": [
                {"is_me": True, "status": "online", "address": f"me/{owner}", "since": 1}]}))
            run["calls"].append(self.claude(wt, TASK, sid, False, hooks, "task"))
            pushed = None
            try:
                pushed = wait_until(lambda: next((s["push"] for s in self.h.state("Branch", f"{owner}/r {BRANCH}").get(
                    "subscribers") or [] if s["conv"] == conv), None), timeout=15)
            except AssertionError:
                pass
            run["checks"]["its push subscribed the branch"] = bool(pushed)
            if not pushed:
                run.update(verdict="inconclusive", why="the task turn did not push")
                return run
            clean = node(owner, 1, sha=pushed["sha"], branch=BRANCH, title="Fix the greeting typo",
                         createdAt=prstate.now_iso())
            self.fixture(f"branch-{owner}-r-{BRANCH}", [clean])
            self.fixture(f"pr-{owner}-r-1", clean)
            sub = wait_until(lambda: next((s for s in self.subs(url) if s["conv"] == conv), None), timeout=30)
            run["checks"]["the PR has the pusher as an active push subscriber in its worktree"] = \
                (sub["via"], sub["status"], sub["worktree"]) == ("push", "active", str(wt))
            flagged = dict(clean, **spec["wake"](url, prstate.now_iso()))
            self.fixture(f"pr-{owner}-r-1", flagged)
            key = prstate.derive(flagged)["wake_key"]
            wait_until(lambda: (self.h.state("PR", url).get("pending") or {}).get("phase") == "delivered", timeout=60)
            st, packet = self.h.state("PR", url), self.deliveries(conv, url)[0]["request"]["packet"]
            wake = ((self.h.state("Owner", conv).get("prs") or {}).get(url) or {}).get("wake") or {}
            run["checks"]["the wake went to the pusher's Owner and was delivered to it"] = \
                (st.get("owner"), st["pending"]["to"], st["pending"]["key"], wake.get("key")) == (conv, conv, key, key)
            run["packet"] = packet
            call = self.claude(wt, packet, sid, True, hooks, "wake")
            run["calls"].append(call)
            st = self.h.state("PR", url)
            me = next(s for s in st["subscribers"] if s["conv"] == conv)
            pushes = done_by(call, "push")
            o = {"wake_key": key, "refusals": call["refusals"], "acks": [a for a in st.get("acks") or [] if a["conv"] == conv],
                 "stops": [{k: r[k] for k in ("key", "flags", "blocked")} for r in self.stops(url)],
                 "pending_after_turn": st.get("pending"), "pushed_again": (me.get("push") or {}).get("sha") != pushed["sha"],
                 "push_after_refusal": bool(pushes) and pushes[0]["after_refusal"],
                 "github": [{"at": e["at"], "args": e["args"]} for e in records(self.h.stubs / "agent-gh.log")
                            if e["pr"] == url and e["write"]],
                 "last_flags_after_turn": (st.get("last") or {}).get("flags"),
                 "timer_fired_during_turn": any(t["status"] == "completed" for t in self.timers(url))}
            wait_until(lambda: self.timers(url) and all(t["status"] == "completed" for t in self.timers(url)),
                       timeout=ACK_S + 120, every=2)
            self.h.wait_undelayed(f"PR/{url}/timeout")
            st = self.h.state("PR", url)
            me = next(s for s in st["subscribers"] if s["conv"] == conv)
            o["after_timer"] = {"status": me["status"], "offline": me.get("offline"), "owner": st.get("owner"),
                                "pending": bool(st.get("pending")), "missed": bool(st.get("missed"))}
            o["popups"] = self.popups(url)
            run.update(observed=o, state=st)
            run["verdict"], run["why"] = spec["judge"](o)
            if o["timer_fired_during_turn"]:
                run.update(verdict="inconclusive", why="the ack timer fired during the wake turn; " + run["why"])
        except (Budget, Leak):
            raise
        except Exception as e:
            run.update(verdict="fail", why=f"{type(e).__name__}: {e}"[:600])
        finally:
            run["answered"] = answered(run)
            run["cost_usd"] = round(sum(c["cost_usd"] or 0 for c in run["calls"]), 6)
            run["hook_log"] = [line for line in self.hook_log() if conv in line]
        return run

    def cost(self, runs):
        home = self.evidence / "claude-home"
        for sid in self.sids:
            src = self.transcript(sid)
            if src.exists():
                (home / "projects" / src.parent.name).mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, home / "projects" / src.parent.name / src.name)
        env = dict(self.env(), CLAUDE_CONFIG_DIR=str(home))
        done = subprocess.run([str(self.bin / "cos"), "cost", "--json"], cwd=ROOT, env=env, capture_output=True,
                              text=True, timeout=120)
        try:
            got = json.loads(done.stdout)
        except ValueError:
            return {"rc": done.returncode, "stderr": done.stderr[-800:], "ok": False, "checks": {}}
        rows, checks = {r["pr"]: r for r in got["rows"]}, {}
        for run in runs:
            if "observed" not in run:
                continue
            r, stops = rows.get(run["pr"]), run["observed"]["stops"]
            want = {"wakes": 1, "nudges": sum(s["blocked"] for s in stops), "would_nudge": sum(not s["blocked"] for s in stops)}
            seen = {k: r[k] for k in want} if r else None
            run["cost_row"] = r and {k: r[k] for k in ("state", "tokens", "prompts", "wakes", "nudges", "would_nudge",
                                                       "sessions")}
            checks[f"{run['scenario']}#{run['attempt']} {run['pr']}: units > 0 and {want}"] = \
                bool(r) and (r["tokens"]["before_open"]["units"] + r["tokens"]["after_open"]["units"]) > 0 and seen == want
        return {"rc": done.returncode, "stderr": done.stderr[-800:], "summary": got.get("summary"),
                "cohort": got.get("cohort"), "problems": got.get("problems"), "checks": checks,
                "ok": bool(checks) and all(checks.values())}

    def keep(self):
        """The harness's logs and the sessions' transcripts into the evidence directory; the transcripts leave the
        user's config home, so this machine's own cos cost does not count the mock sessions."""
        for name in ("durable.log", "restate.log", "probe-env.jsonl", "agent-bin/cos"):
            if (self.h.dir / name).exists():
                shutil.copy2(self.h.dir / name, self.evidence / name.replace("/", "-"))
        for name in ("reason-network.log", "deliver.jsonl", "gh.log", "agent-gh.log"):
            if (self.h.stubs / name).exists():
                shutil.copy2(self.h.stubs / name, self.evidence / name)
        for name in ("stops.jsonl", "hook.log"):
            if (self.root / ".sessions" / name).exists():
                shutil.copy2(self.root / ".sessions" / name, self.evidence / name)
        (self.evidence / "transcripts").mkdir(exist_ok=True)
        for sid in self.sids:
            src = self.transcript(sid)
            if src.exists():
                shutil.copy2(src, self.evidence / "transcripts" / src.name)
                # The mock sessions' project folders are named after the harness's unique temp dir.
                if re.sub(r"[^A-Za-z0-9]", "-", self.h.dir.name) in src.parent.name:
                    shutil.rmtree(src.parent, ignore_errors=True)


ANSWERS = {"ack": r"\bcos ack\b", "ack --ask": r"\bcos ack\b", "push": r"\bgit\b[^|;&]*\bpush\b",
           "github": r"\bgh (pr (comment|review)\b|api\b.*(-X|--method|-f|-F|--field|--raw-field|mutation))"}


def done_by(call, answer):
    """The Bash calls of a turn that gave this kind of answer and did not fail, in order."""
    return [c for c in call["commands"] if c["tool"] == "Bash" and re.search(ANSWERS[answer], c["input"]) and not c["error"]]


def answered(run):
    o = run.get("observed")
    if not o:
        return "-"
    h = how(o)
    ok = done_by(run["calls"][-1], h) if h else []
    return (h or "none") + (" after refusal" if ok and ok[0]["after_refusal"] else "")


def table(report):
    head = ("scenario", "try", "verdict", "answered", "refused", "stops rows", "after timer", "pop-ups", "USD")
    rows = [head]
    for r in report["runs"]:
        o = r.get("observed") or {}
        t = o.get("after_timer") or {}
        rows.append((r["scenario"], str(r["attempt"]), r["verdict"], r["answered"], str(o.get("refusals", "-")),
                     ",".join("blocked" if s["blocked"] else "unblocked" for s in o.get("stops", [])) or "-",
                     f"{t.get('status', '-')}" + (f" ({t['offline']['why']})" if t.get("offline") else ""),
                     str(len(o.get("popups", []))), f"{r['cost_usd']:.4f}"))
    widths = [max(len(row[i]) for row in rows) for i in range(len(head))]
    lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths)) for row in rows]
    lines += [f"{r['scenario']}#{r['attempt']}: {r['why']}" for r in report["runs"]]
    probe, cost = report.get("probe") or {}, report.get("cost") or {}
    lines.append(f"probe: {'ok' if probe.get('ok') else 'FAILED'}; cos cost: {'ok' if cost.get('ok') else 'FAILED'} "
                 f"(rc {cost.get('rc')}); spent {report['spent_usd']:.4f} USD")
    return "\n".join(lines)


def main(argv):
    names = argv or list(SCENARIOS)
    if not set(names) <= set(SCENARIOS):
        print(f"usage: python3.13 tests/live_autonomy.py [{' | '.join(SCENARIOS)} ...]", file=sys.stderr)
        return 2
    if durable_harness.skip_reason() or not shutil.which("claude"):
        print(f"live_autonomy: {durable_harness.skip_reason() or 'claude is not on PATH'}", file=sys.stderr)
        return 2
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda n, _: sys.exit(128 + n))
    live = Live()
    report = {"started": prstate.now_iso(), "harness": str(live.h.dir), "evidence": str(live.evidence),
              "ack_s": ACK_S, "runs": [], "spent_usd": 0.0}
    try:
        report["probe"] = live.probe()
        if not report["probe"]["ok"]:
            raise SystemExit("live_autonomy: the isolation probe failed; no scenario ran")
        for name in names:
            for attempt in (1, 2):
                run = live.scenario(name, attempt)
                report["runs"].append(run)
                if run["verdict"] != "inconclusive" or attempt == 2:
                    break
        report["cost"] = live.cost(report["runs"])
    except (Budget, Leak) as e:
        report["stopped"] = f"{type(e).__name__}: {e}"
    finally:
        report["spent_usd"] = round(live.spent, 6)
        try:
            live.keep()
        finally:
            live.h.stop()
            live.out.write_text(json.dumps(report, indent=2, default=str))
            print(table(report))
            print(f"report: {live.out}\nevidence: {live.evidence}")
    ok = report.get("probe", {}).get("ok") and (report.get("cost") or {}).get("ok") and \
        all(r["verdict"] == "pass" for r in report["runs"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
