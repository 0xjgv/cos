"""Covers `cos cost` (cos/bin/cost.py) on hand-written transcripts in temp config homes, a temp state root with
ledgers and stops.jsonl, a stub admin /query and a stub gh: each call charged once by its own cwd and branch, the
createdAt and wake-window splits, prompts, decisions, wakes, nudges, acks, the GitHub lookup by repository and
branch (a worktree's own branch for a call recorded on the default one, a repository GitHub does not have answered
with no PR), the summary and the cohort line with its uncharged places."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/o/r/pull/{}"
WAKE1 = "WAKE review-threads · PR #1 @ abcdef0\nthread: a.py:1 rev: fix\ndo: reply; push once, then end your turn."


def iso(ago_h):
    return datetime.fromtimestamp(time.time() - ago_h * 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def call(mid, cwd, branch, ago_h, side=False, inp=0, cr=0, cw=0, out=0):
    return {"type": "assistant", "isSidechain": side, "cwd": cwd, "gitBranch": branch, "timestamp": iso(ago_h),
            "message": {"id": mid, "role": "assistant", "usage": {
                "input_tokens": inp, "cache_read_input_tokens": cr, "cache_creation_input_tokens": cw,
                "output_tokens": out}}}


def user(text, cwd, branch, ago_h, kind="human", side=False, **extra):
    return {"type": "user", "isSidechain": side, "cwd": cwd, "gitBranch": branch, "timestamp": iso(ago_h),
            "message": {"role": "user", "content": text}, **({"origin": {"kind": kind}} if kind else {}), **extra}


def queued(text, cwd, branch, ago_h, kind):
    return {"type": "attachment", "isSidechain": False, "cwd": cwd, "gitBranch": branch, "timestamp": iso(ago_h),
            "attachment": {"type": "queued_command", "prompt": text, "origin": {"kind": kind}}}


def reason(frm, mid, text):
    return f'<reason-message from="{frm}" agent="cli" id="{mid}">\n{text}\n</reason-message>'


def pr_node(state, opened_h, ended_h=None):
    ended = iso(ended_h) if ended_h is not None else None
    return {"state": state, "createdAt": iso(opened_h), "mergedAt": ended if state == "MERGED" else None,
            "closedAt": ended}


def node(n, *args, head="O/G"):
    return dict(pr_node(*args), url=f"https://github.com/O/G/pull/{n}", headRepository={"nameWithOwner": head})


def repo(d, origin):
    d.mkdir(parents=True, exist_ok=True)
    for args in (["init", "-q"], ["remote", "add", "origin", origin]):
        subprocess.run(["git", "-C", str(d), *args], check=True)


def rows(kind, key, **values):
    return [{"service_name": kind, "service_key": key, "key": k, "value_utf8": json.dumps(v)}
            for k, v in values.items()]


def tokens(calls=0, input=0, cache_read=0, cache_write=0, output=0, units=0):
    return {"calls": calls, "input": input, "cache_read": cache_read, "cache_write": cache_write, "output": output,
            "units": round(units, 2)}


class Admin(BaseHTTPRequestHandler):
    def do_POST(self):
        q = json.loads(self.rfile.read(int(self.headers["content-length"])))["query"]
        self.server.seen.append(q)
        keys = re.findall(r"'([^']*)'", re.search(r"key IN \(([^)]*)\)", q)[1])
        data = json.dumps({"rows": [r for r in self.server.rows if r["key"] in keys]}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Cost(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(t)]))
        self.admin = ThreadingHTTPServer(("127.0.0.1", 0), Admin)
        self.admin.rows, self.admin.seen = [], []
        threading.Thread(target=self.admin.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(self.admin.server_close)
        self.addCleanup(self.admin.shutdown)
        bin_ = t / "bin"
        bin_.mkdir()
        gh = bin_ / "gh"
        gh.write_text(f"""#!{sys.executable}
import json, os, re, sys
with open({str(t / 'calls')!r}, "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
if sys.argv[1:3] != ["api", "graphql"] or os.path.exists({str(t / 'gh-fails')!r}):
    sys.exit(1)
prs = json.load(open({str(t / 'prs.json')!r}))
heads = json.load(open({str(t / 'branches.json')!r})) if os.path.exists({str(t / 'branches.json')!r}) else {{}}
errs = json.load(open({str(t / 'errors.json')!r})) if os.path.exists({str(t / 'errors.json')!r}) else {{}}
kv = dict(a.split("=", 1) for a in sys.argv if re.fullmatch(r"[orhn][0-9]+=.*", a))
data, errors = {{}}, []
for k, v in kv.items():
    i = k[1:]
    if k[0] in "nh" and (errs.get(kv["o" + i] + "/" + kv["r" + i]) or errs.get("*")):
        data["p" + i] = None
        errors.append({{"type": errs.get(kv["o" + i] + "/" + kv["r" + i]) or errs["*"], "path": ["p" + i]}})
    elif k[0] == "n":
        data["p" + i] = {{"pullRequest": prs.get(v)}}
    elif k[0] == "h":
        data["p" + i] = {{"pullRequests": {{"nodes": heads.get(kv["o" + i] + "/" + kv["r" + i] + "/" + v, [])}}}}
print(json.dumps({{"data": None if "*" in errs else data, **({{"errors": errors}} if errors else {{}})}}))
sys.exit(1 if errors else 0)
""")
        gh.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        # A lead's cos/shims git would exec the git stub again: the stubs wrap the real tools, never the shims.
        self.path = os.pathsep.join(p for p in os.environ["PATH"].split(os.pathsep)
                                    if not p.rstrip("/").endswith("/cos/shims"))
        self.env.update(PATH=f"{bin_}:{self.path}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        HOME=str(t / "home"), PYTHONDONTWRITEBYTECODE="1",  # macOS python3 caches under HOME
                        CLAUDE_CONFIG_DIR=str(t / "claude"), COS_LEAD_CONFIG=str(t / "lead"),
                        COS_RESTATE_ADMIN=f"http://127.0.0.1:{self.admin.server_port}")
        (t / "state").mkdir()

    def ledger(self, name, tasks, extra=()):
        d = self.tmp / "state" / name
        d.mkdir()
        events = []
        for task, ago_h, fields in tasks:
            events += [{"v": 3, "at": iso(ago_h), "actor": "driver", "kind": "new", "task": task, "title": task},
                       {"v": 3, "at": iso(ago_h), "actor": "driver", "kind": "set", "task": task, "fields": fields}]
        events += list(extra)
        (d / "events.jsonl").write_text("".join(json.dumps(dict(e, seq=i + 1)) + "\n" for i, e in enumerate(events)))

    def transcript(self, home, session, records, subagents=None, mtime=None):
        f = self.tmp / home / "projects" / "-repo" / f"{session}.jsonl"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("".join(json.dumps(r) + "\n" for r in records))
        for name, recs in (subagents or {}).items():
            s = f.parent / session / "subagents" / f"{name}.jsonl"
            s.parent.mkdir(parents=True, exist_ok=True)
            s.write_text("".join(json.dumps(r) + "\n" for r in recs))
        if mtime is not None:
            os.utime(f, (mtime, mtime))

    def cos(self, *args):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env)

    def files(self):
        return {p: p.read_bytes() for p in self.tmp.rglob("*") if p.is_file() and p.name != "calls"}

    def world(self):
        """A chief on main that launched leads a, b and d; one lead session that worked PR 1 in worktree A and PR 2
        in worktree B, with a subagent in C (a Restate-only PR 3) and in A; a lead under COS_LEAD_CONFIG on PR 4."""
        t = self.tmp
        R = str(t / "repo")
        A, B, C, D = f"{R}/.worktrees/a", f"{R}/.worktrees/b", str(t / "elsewhere" / "c"), f"{R}/.worktrees/d"
        chief = "claude-code:chief"
        self.ledger("cos-x", [
            ("a", 12, {"state": "done", "owner": chief, "worktree": A, "branch": "a", "pr": URL.format(1)}),
            ("b", 12, {"state": "active", "owner": chief, "worktree": B, "branch": "b",
                       "pr": "https://github.com/O/R/pull/2"}),
            ("d", 12, {"state": "dropped", "owner": chief, "worktree": D, "branch": "d", "pr": URL.format(4)})],
            extra=[{"v": 3, "at": iso(1), "actor": "human", "kind": "decision", "by": "human", "task": "a",
                    "item": "cos-x:ready:a", "verdict": "approve"},
                   {"v": 3, "at": iso(1), "actor": "human", "kind": "decision", "by": "human", "task": None,
                    "item": "x", "verdict": "note"}])
        self.ledger("cos-y", [("q", 2, {"state": "active", "lead_conversation": "codex:x2"}),
                              ("old", 24 * 30, {"state": "done", "lead_conversation": "codex:x3"})])
        self.admin.rows = (
            rows("PR", URL.format(1), last={"branch": "a", "state": "MERGED", "sha": "1" * 40},
                 subscribers=[{"conv": chief, "worktree": R, "status": "active", "via": "watch"}],
                 decisions=[{"sha": "1" * 40, "verdict": "note"}, {"sha": "1" * 40, "verdict": "approve"}],
                 acks=[{"key": "k1", "conv": "claude-code:lead", "reason": "done", "ask": None, "at": iso(3)},
                       {"key": "k2", "conv": "claude-code:lead", "reason": "done", "ask": None, "at": iso(2)}],
                 secret={"not": "read"})
            + rows("PR", URL.format(3), last={"branch": "c", "state": "MERGED", "sha": "3" * 40},
                   subscribers=[{"conv": "claude-code:lead", "worktree": C, "status": "active", "via": "push"},
                                {"conv": "codex:x1", "worktree": C, "status": "active", "via": "watch"}]))
        (t / "prs.json").write_text(json.dumps({"1": pr_node("MERGED", 5, 1), "2": pr_node("OPEN", 10),
                                                "3": pr_node("MERGED", 9, 2), "4": pr_node("CLOSED", 8, 3)}))
        sessions = t / "state" / ".sessions"
        sessions.mkdir()
        stop = {"v": 1, "at": iso(2), "conv": "claude-code:lead", "key": "k", "flags": ["review-threads"]}
        (sessions / "stops.jsonl").write_text("".join(json.dumps(dict(stop, pr=pr, blocked=b)) + "\n" for pr, b in (
            (URL.format(1), True), (URL.format(1), False), (URL.format(1) + "/", False), (URL.format(2), False))
        ) + '{"torn')
        self.transcript("claude", "chief", [
            user("start leads a, b and d", R, "main", 11),
            call("c1", R, "main", 10.9, inp=100, out=10),
            call("c2", R, "main", 10.8, inp=50)])
        wake = reason("me/cos-actions", "w1", WAKE1)
        self.transcript("claude", "lead", [
            user("work on a", A, "a", 6),
            call("m1", A, "a", 5.5, inp=1000, out=100),
            call("m2", A, "a", 4, inp=10, cr=2000, cw=400, out=5),
            call("m2", A, "a", 4, inp=10, cr=2000, cw=400, out=50),
            queued(wake, A, "a", 3.9, "peer"),
            call("m3", A, "a", 3.8, cr=5000, out=20),
            user(wake, A, "a", 3.79, kind="peer", isMeta=True),
            user(reason("me/cos", "n1", "cos: PR #1 is green"), A, "a", 3.78, kind="peer"),
            user("<task-notification>\n<task-id>x</task-id>", A, "a", 3.77, kind="task-notification"),
            user("Stop hook feedback: run the tests", A, "a", 3.76, kind=None, isMeta=True),
            call("m4", B, "b", 3.7, inp=300),
            user("now b", B, "b", 3.6),
            call("m5", B, "b", 3.5, out=40),
            user(reason("me/chief", "p1", "please rebase"), B, "b", 3.4, kind="peer")],
            subagents={"agent-s": [
                user(WAKE1, C, "c", 3.86, kind=None, side=True),
                call("s1", C, "c", 3.85, side=True, inp=7, out=3),
                call("s2", A, "a", 3, side=True, cw=800),
                call("s3", C, "main", 3, side=True, inp=1)]})
        self.transcript("claude", "old", [call("o1", A, "a", 24 * 30, inp=99999)], mtime=time.time() - 30 * 86400)
        (t / "claude" / "projects" / "-repo" / "bad.jsonl").mkdir()
        self.transcript("lead", "dlead", [call("d1", D, "d", 7, inp=200),
                                          call("d2", D + "/sub", "HEAD", 6.9, inp=20, out=2)])

    def test_each_call_is_charged_once_by_its_own_cwd_and_branch(self):
        self.world()
        t = self.tmp
        before = self.files()
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        out = json.loads(got.stdout)
        by = {r["pr"]: r for r in out["rows"]}
        self.assertEqual([r["pr"] for r in out["rows"]], [URL.format(n) for n in (1, 2, 4, 3)], "most units first")
        self.assertEqual(by[URL.format(1)], {
            "pr": URL.format(1), "state": "MERGED",
            "opened_at": json.loads((self.tmp / "prs.json").read_text())["1"]["createdAt"],
            "ended_at": by[URL.format(1)]["ended_at"], "sessions": ["claude-code:lead"],
            "tokens": {"before_open": tokens(1, input=1000, output=100, units=1000 + 5 * 100),
                       "after_open": tokens(3, input=10, cache_read=2000 + 5000, cache_write=400 + 800, output=50 + 20,
                                            units=10 + 0.1 * 7000 + 1.25 * 1200 + 5 * 70),
                       "in_wakes": tokens(1, cache_read=5000, output=20, units=0.1 * 5000 + 5 * 20)},
            "prompts": {"human": 1, "peer": 0}, "decisions": 1 + 2, "wakes": 1, "nudges": 1, "would_nudge": 2,
            "acks": 2})
        two = by[URL.format(2)]
        self.assertEqual((two["state"], two["tokens"], two["prompts"], two["decisions"], two["wakes"], two["nudges"],
                          two["would_nudge"], two["acks"]), ("OPEN", {
                              "before_open": tokens(),
                              "after_open": tokens(2, input=300, output=40, units=300 + 5 * 40),
                              "in_wakes": tokens(1, input=300, units=300)}, {"human": 1, "peer": 1}, 0, 0, 0, 1, 0))
        self.assertEqual(by[URL.format(3)]["acks"], 0, "a PR object with no acks")
        three = by[URL.format(3)]
        self.assertEqual((three["tokens"]["after_open"], three["tokens"]["in_wakes"], three["wakes"], three["prompts"],
                          three["sessions"]), (tokens(1, input=7, output=3, units=7 + 15), tokens(1, input=7, output=3,
                                                                                               units=7 + 15), 0,
                                               {"human": 0, "peer": 0}, ["claude-code:lead"]))
        self.assertEqual((by[URL.format(4)]["state"], by[URL.format(4)]["tokens"]["after_open"]),
                         ("CLOSED", tokens(2, input=220, output=2, units=220 + 10)))
        self.assertEqual(out["summary"], {
            "merged": 2, "units": {"median": (4060 + 22) / 2, "p90": 4060},
            "human_prompts": {"median": 0.5, "p90": 1}, "decisions": {"median": 1.5, "p90": 3},
            "in_wakes_share": round((600 + 22) / (4060 + 22), 3), "closed_unmerged": {"prs": 1, "units": 230}})
        cohort = out["cohort"]
        self.assertEqual(cohort, {
            "calls": 12, "units": 4812 + 201,
            "charged": tokens(9, input=1000 + 10 + 300 + 7 + 200 + 20, cache_read=2000 + 5000, cache_write=400 + 800,
                              output=100 + 50 + 20 + 40 + 3 + 2, units=1537 + 700 + 1500 + 5 * 215),
            "no_pr": tokens(3, input=100 + 50 + 1, output=10, units=151 + 5 * 10),
            "no_pr_top": [{"dir": str(t / "repo"), "branch": "main", "calls": 2, "units": 200},
                          {"dir": str(t / "elsewhere" / "c"), "branch": "main", "calls": 1, "units": 1}],
            "unreadable_transcripts": 1, "unsupported_sessions": 2})
        self.assertEqual(cohort["charged"]["calls"] + cohort["no_pr"]["calls"], cohort["calls"],
                         "the parts add up to every call read")
        for k in ("calls", "units"):
            self.assertEqual(sum(r["tokens"][s][k] for r in out["rows"] for s in ("before_open", "after_open")),
                             cohort["charged"][k], "each charged call on one PR's row, once")
        graphql = [c for c in (self.tmp / "calls").read_text().splitlines() if c.startswith("api graphql")]
        self.assertEqual(len(graphql), 1, "one GraphQL call for one owner")
        self.assertEqual(len(self.admin.seen), 1)
        self.assertTrue(self.admin.seen[0].startswith("SELECT "))
        self.assertEqual(self.files(), before, "nothing written")
        every = json.loads(self.cos("cost", "--json", "--since", "2000-01-01").stdout)
        self.assertEqual(every["cohort"]["calls"], 13, "an older transcript is read once the date reaches it")

    def test_the_text_report(self):
        self.world()
        self.env["HOME"] = str(self.tmp)
        got = self.cos("cost")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        day = datetime.fromtimestamp(time.time() - 7 * 86400, timezone.utc).strftime("%Y-%m-%d")
        self.assertEqual(got.stdout.splitlines(), [
            f"{URL.format(1)} MERGED units 4,060 (before open 1,500, in wakes 600) calls 4 prompts 1 human 0 peer "
            "decisions 3 wakes 1 nudges 1 would 2 acks 2 sessions 1",
            f"{URL.format(2)} OPEN units 500 (before open 0, in wakes 300) calls 2 prompts 1 human 1 peer "
            "decisions 0 wakes 0 nudges 0 would 1 acks 0 sessions 1",
            f"{URL.format(4)} CLOSED units 230 (before open 0, in wakes 0) calls 2 prompts 0 human 0 peer "
            "decisions 0 wakes 0 nudges 0 would 0 acks 0 sessions 1",
            f"{URL.format(3)} MERGED units 22 (before open 0, in wakes 22) calls 1 prompts 0 human 0 peer "
            "decisions 0 wakes 0 nudges 0 would 0 acks 0 sessions 1",
            f"merged since {day}: PRs 2, units per PR median 2,041 p90 4,060, human prompts median 0.5 p90 1, "
            "decisions median 1.5 p90 3, in wakes 15.2% of their units",
            f"closed unmerged since {day}: PRs 1, units 230",
            "cohort: calls read 12 (5,013 units) = charged to a PR 9 (4,812 units) + on no PR's branch 3 (201 units); "
            "not counted: unreadable transcripts 1, sessions in an unsupported harness 2",
            "on no PR's branch: ~/repo main, calls 2 (200 units)",
            "on no PR's branch: ~/elsewhere/c main, calls 1 (1 units)"])

    def test_a_worktree_and_branch_reused_for_a_later_pr_split_by_time(self):
        E = str(self.tmp / "repo" / ".worktrees" / "e")
        self.ledger("cos-x", [("e1", 12, {"worktree": E, "branch": "e", "pr": URL.format(5)}),
                              ("e2", 4, {"worktree": E, "branch": "e", "pr": URL.format(6)})])
        (self.tmp / "prs.json").write_text(json.dumps({"5": pr_node("MERGED", 10, 5), "6": pr_node("OPEN", 3)}))
        self.transcript("claude", "s", [call("x1", E, "e", 7, inp=1), call("x2", E, "e", 4, inp=2),
                                        call("x3", E, "e", 1, inp=4)])
        got = self.cos("cost", "--json")
        self.assertEqual(got.returncode, 0, got.stderr)
        by = {r["pr"]: r["tokens"] for r in json.loads(got.stdout)["rows"]}
        self.assertEqual(by[URL.format(5)], {"before_open": tokens(), "after_open": tokens(1, input=1, units=1),
                                            "in_wakes": tokens()})
        self.assertEqual(by[URL.format(6)], {"before_open": tokens(1, input=2, units=2),
                                            "after_open": tokens(1, input=4, units=4), "in_wakes": tokens()})

    def test_a_transcript_under_an_account_no_variable_names_is_read(self):
        # A lead on ~/.claude-work, while CLAUDE_CONFIG_DIR and COS_LEAD_CONFIG name other homes.
        E = str(self.tmp / "repo" / ".worktrees" / "e")
        self.ledger("cos-x", [("e", 12, {"worktree": E, "branch": "e", "pr": URL.format(5)})])
        (self.tmp / "prs.json").write_text(json.dumps({"5": pr_node("OPEN", 10)}))
        self.transcript("home/.claude-work", "s", [call("x1", E, "e", 4, inp=2)])
        (self.tmp / "home/.claude-work/.claude.json").write_text("{}")
        got = self.cos("cost", "--json")
        self.assertEqual(got.returncode, 0, got.stderr)
        by = {r["pr"]: r["tokens"] for r in json.loads(got.stdout)["rows"]}
        self.assertEqual(by[URL.format(5)]["after_open"], tokens(1, input=2, units=2))

    def test_a_transcript_under_an_orca_profile_is_read_with_no_claude_config_dir(self):
        # A session Orca launched, while this process's environment names no config home.
        E = str(self.tmp / "repo" / ".worktrees" / "e")
        self.ledger("cos-x", [("e", 12, {"worktree": E, "branch": "e", "pr": URL.format(5)})])
        (self.tmp / "prs.json").write_text(json.dumps({"5": pr_node("OPEN", 10)}))
        self.transcript("home/.orca/claude-profiles/p1/home", "s", [call("x1", E, "e", 4, inp=2)])
        del self.env["CLAUDE_CONFIG_DIR"]
        got = self.cos("cost", "--json")
        self.assertEqual(got.returncode, 0, got.stderr)
        by = {r["pr"]: r["tokens"] for r in json.loads(got.stdout)["rows"]}
        self.assertEqual(by[URL.format(5)]["after_open"], tokens(1, input=2, units=2))

    def test_an_orca_profile_is_a_transcript_home_but_never_a_home_cos_resumes_under(self):
        # deliver, restart, revive and close walk homes(): an Orca session is never resumed, restarted or stopped.
        orca = self.tmp / "home/.orca/claude-profiles"
        (orca / "p1/home/projects").mkdir(parents=True)
        (orca / "p2/home").mkdir(parents=True)  # no transcripts
        code = (f"import json, sys; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import actions; "
                "print(json.dumps([actions.homes(), actions.transcript_homes()]))")
        got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=self.env)
        self.assertEqual(got.returncode, 0, got.stderr)
        homes, transcript_homes = json.loads(got.stdout)
        self.assertEqual(homes, [str(self.tmp / h) for h in ("claude", "lead", "home/.claude")])
        self.assertEqual(transcript_homes, [*homes, str(orca / "p1/home")])

    def test_a_ledger_task_worktree_holds_calls_on_its_branch_or_none_of_its_own(self):
        R = self.tmp / "repo" / ".worktrees"
        A, N = str(R / "a"), str(R / "n")
        self.ledger("cos-x", [("a", 900, {"state": "done", "worktree": A, "branch": "a", "pr": URL.format(1)}),
                              ("n", 4, {"state": "active", "worktree": N, "branch": "n", "pr": URL.format(6)})])
        self.admin.rows = rows("PR", URL.format(5), last={"branch": "x", "state": "OPEN", "sha": "5" * 40},
                               subscribers=[{"conv": "claude-code:s", "worktree": A, "status": "active", "via": "push"}])
        (self.tmp / "prs.json").write_text(json.dumps({"1": pr_node("MERGED", 900, 800), "5": pr_node("OPEN", 2),
                                                       "6": pr_node("OPEN", 2)}))
        self.transcript("claude", "s", [call("x1", A, "x", 1, inp=1), call("a1", A, "a", 1, inp=2),
                                        call("n1", N, "main", 3, inp=4), call("n2", N, "", 2.5, inp=8),
                                        call("n3", N, "n", 1, inp=16), call("n4", N, "other", 1, inp=32)])
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        out = json.loads(got.stdout)
        self.assertEqual({r["pr"]: r["tokens"] for r in out["rows"]}, {
            URL.format(5): {"before_open": tokens(), "after_open": tokens(1, input=1, units=1), "in_wakes": tokens()},
            URL.format(6): {"before_open": tokens(2, input=12, units=12), "after_open": tokens(1, input=16, units=16),
                            "in_wakes": tokens()}},
            "another branch in an old task's worktree is not its PR; a lead's default branch or none is its task's")
        self.assertEqual(out["cohort"]["no_pr"], tokens(2, input=34, units=34),
                         "a1, 799 hours after its PR merged, and n4 on a branch of its own")

    def test_a_call_long_after_each_pr_of_its_branch_ended_is_on_no_prs_branch(self):
        G = self.tmp / "g"
        repo(G, "git@github.com:O/G.git")
        (self.tmp / "prs.json").write_text("{}")
        (self.tmp / "branches.json").write_text(json.dumps({
            "o/g/fix": [node(3, "MERGED", 40, 30)], "o/g/two": [node(11, "MERGED", 200, 100), node(12, "MERGED", 90, 50)]}))
        self.transcript("claude", "s", [call("f1", str(G), "fix", 35, inp=1), call("f2", str(G), "fix", 7, inp=2),
                                        call("f3", str(G), "fix", 2, inp=4), call("t1", str(G), "two", 99, inp=8),
                                        call("t2", str(G), "two", 49, inp=16), call("t3", str(G), "two", 2, inp=32)])
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        out = json.loads(got.stdout)
        self.assertEqual({r["pr"]: r["tokens"] for r in out["rows"]}, {
            "https://github.com/o/g/pull/3": {"before_open": tokens(), "after_open": tokens(2, input=3, units=3),
                                              "in_wakes": tokens()},
            "https://github.com/o/g/pull/12": {"before_open": tokens(1, input=8, units=8),
                                               "after_open": tokens(1, input=16, units=16), "in_wakes": tokens()}},
            "a call within a day after its PR ended is that PR's; t1, after 11 merged, is 12's before it opened")
        self.assertEqual(out["cohort"]["no_pr"], tokens(2, input=36, units=36), "f3 and t3, a day or more after")
        self.assertEqual(out["cohort"]["no_pr_top"], [{"dir": str(G), "branch": "two", "calls": 1, "units": 32},
                                                     {"dir": str(G), "branch": "fix", "calls": 1, "units": 4}])

    def test_a_forked_transcript_counts_its_copied_prompts_and_wakes_once(self):
        A = str(self.tmp / "repo" / ".worktrees" / "a")
        self.ledger("cos-x", [("a", 12, {"state": "active", "worktree": A, "branch": "a", "pr": URL.format(1)})])
        (self.tmp / "prs.json").write_text(json.dumps({"1": pr_node("OPEN", 10)}))
        wake = dict(user(reason("me/cos-actions", "w1", WAKE1), A, "a", 5, kind="peer", isMeta=True), uuid="u-2")
        history = [dict(user("work on a", A, "a", 6), uuid="u-1"), call("m1", A, "a", 5.5, inp=1), wake,
                   call("m2", A, "a", 4.9, inp=2)]
        self.transcript("claude", "orig", history)
        self.transcript("claude", "fork", history + [call("m3", A, "a", 1, inp=4)])
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        (one,) = json.loads(got.stdout)["rows"]
        self.assertEqual((one["prompts"], one["wakes"], one["tokens"]["after_open"], one["tokens"]["in_wakes"]),
                         ({"human": 1, "peer": 0}, 1, tokens(3, input=7, units=7), tokens(2, input=6, units=6)),
                         "the copied prompt and receipt once; the fork's own call still in the copied wake window")

    def test_a_failed_gh_and_an_unreachable_admin_api_cost_one_line_each(self):
        self.world()
        (self.tmp / "gh-fails").write_text("")
        self.admin.shutdown()
        self.admin.server_close()
        got = self.cos("cost", "--json")
        self.assertEqual(got.returncode, 1)
        errors = got.stderr.splitlines()
        self.assertEqual(len(errors), 2, got.stderr)
        self.assertRegex(errors[0], r"^cos cost: restate: unreachable: POST \S+/query: ")
        self.assertEqual(errors[1], f"cos cost: gh: 3 of 3 PRs not read, first {URL.format(1)}")
        out = json.loads(got.stdout)
        by = {r["pr"]: r for r in out["rows"]}
        self.assertEqual(sorted(by), [URL.format(n) for n in (1, 2, 4)], "PR 3 was known from Restate alone")
        one = by[URL.format(1)]
        self.assertEqual((one["state"], one["opened_at"], one["tokens"]["before_open"], one["tokens"]["after_open"]),
                         (None, None, tokens(), tokens(4, input=1000 + 10, cache_read=2000 + 5000,
                                                       cache_write=400 + 800, output=100 + 50 + 20,
                                                       units=1010 + 700 + 1500 + 850)),
                         "all after open, unread")
        self.assertEqual(one["decisions"], 1, "the ledger's decision; the PR object's were not read")
        self.assertEqual(out["cohort"], {
            "calls": 12, "units": 4790 + 223,
            "charged": tokens(8, input=1537 - 7, cache_read=7000, cache_write=1200, output=215 - 3,
                              units=1530 + 700 + 1500 + 5 * 212),
            "no_pr": tokens(4, input=151 + 7, output=10 + 3, units=158 + 5 * 13),
            "no_pr_top": [{"dir": str(self.tmp / "repo"), "branch": "main", "calls": 2, "units": 200},
                          {"dir": str(self.tmp / "elsewhere" / "c"), "branch": "c", "calls": 1, "units": 22},
                          {"dir": str(self.tmp / "elsewhere" / "c"), "branch": "main", "calls": 1, "units": 1}],
            "unreadable_transcripts": 1, "unsupported_sessions": 1}, "s1 on no PR's branch without Restate")
        self.assertEqual(one["acks"], 0, "the PR object was not read")
        self.assertEqual(out["summary"]["merged"], 0)
        text = self.cos("cost")
        self.assertEqual((text.returncode, text.stderr.count("\n")), (1, 2))
        self.assertEqual(text.stdout.splitlines()[-1],
                         "incomplete: 2 reads failed, so PRs or their state are missing above; stderr names each")
        self.assertIn("cohort: calls read 12 (5,013 units) = charged to a PR 8 (4,790 units) + on no PR's branch 4 "
                      "(223 units)", text.stdout)

    def gitworld(self):
        """Checkout G (a GitHub origin, origin/HEAD at trunk) and P (a GitLab origin); sessions that no PR object
        names in them, in a removed worktree of G, in a directory gone with no worktree, and in a ledger task's
        worktree of G on the same branch."""
        t = self.tmp
        G, P = t / "g", t / "p"
        for d, origin in ((G, "git@github.com:O/G.git"), (P, "https://gitlab.com/o/p.git")):
            (d / "sub").mkdir(parents=True)
            repo(d, origin)
        subprocess.run(["git", "-C", str(G), "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk"],
                       check=True)
        self.ledger("cos-x", [("l", 12, {"worktree": f"{G}/.worktrees/led", "branch": "feat", "pr": URL.format(10)})])
        (t / "prs.json").write_text(json.dumps({"10": pr_node("OPEN", 11)}))
        self.feat = [node(7, "MERGED", 10, 5), node(8, "OPEN", 3, head="o/g"), node(9, "OPEN", 12, head="fork/G")]
        (t / "branches.json").write_text(json.dumps({"o/g/feat": self.feat, "o/g/nopr": []}))
        gone = str(t / "gone" / "y")
        self.transcript("claude", "git", [
            call("g1", f"{G}/.worktrees/gone/x", "feat", 7, inp=1),
            call("g2", f"{G}/sub", "feat", 2, inp=2),
            call("g3", str(G), "trunk", 2, inp=4),
            call("g4", f"{G}/sub", "nopr", 2, inp=8),
            call("g5", f"{P}/sub", "feat", 2, inp=16),
            call("g6", gone, "feat", 2, inp=32),
            call("g7", gone, "feat", 2, inp=32),
            call("g8", f"{G}/.worktrees/led", "feat", 2, inp=64),
            call("g9", str(G), "HEAD", 2, inp=1),
            call("g10", str(t / "gone" / "z"), "feat", 2)])
        return G, P, gone

    def test_a_call_no_ledger_task_or_pr_object_names_is_looked_up_by_repository_and_branch(self):
        G, P, gone = self.gitworld()
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        out = json.loads(got.stdout)
        seven, eight = (f"https://github.com/o/g/pull/{n}" for n in (7, 8))
        by = {r["pr"]: r for r in out["rows"]}
        self.assertEqual([r["pr"] for r in out["rows"]], [URL.format(10), eight, seven],
                         "the ledger task's worktree wins; a fork's PR of the same branch name is not this one")
        self.assertEqual((by[seven]["state"], by[seven]["opened_at"], by[seven]["ended_at"],
                          by[seven]["tokens"]["after_open"]),
                         ("MERGED", self.feat[0]["createdAt"], self.feat[0]["mergedAt"], tokens(1, input=1, units=1)),
                         "a removed worktree's call goes to the branch's PR open then, read in the same answer")
        self.assertEqual((by[eight]["state"], by[eight]["tokens"]["after_open"]), ("OPEN", tokens(1, input=2, units=2)))
        self.assertEqual(by[URL.format(10)]["tokens"]["after_open"], tokens(1, input=64, units=64))
        cohort = out["cohort"]
        self.assertEqual((cohort["calls"], cohort["charged"]["units"], cohort["no_pr"]["units"]), (10, 67, 93))
        self.assertEqual(cohort["no_pr_top"], [
            {"dir": gone, "branch": "feat", "calls": 2, "units": 64},
            {"dir": str(P), "branch": "feat", "calls": 1, "units": 16},
            {"dir": str(G), "branch": "nopr", "calls": 1, "units": 8},
            {"dir": str(G), "branch": "trunk", "calls": 1, "units": 4},
            {"dir": str(G), "branch": "HEAD", "calls": 1, "units": 1}], "five places, most uncharged units first")
        graphql = [c for c in (self.tmp / "calls").read_text().splitlines() if c.startswith("api graphql")]
        self.assertEqual(len(graphql), 1, "the PR and the branches of one owner in one GraphQL call")
        self.assertEqual(sorted(re.findall(r"-f h[0-9]+=(\S+)", graphql[0])), ["feat", "nopr"],
                         "not the default branch, a detached HEAD, a GitLab origin or a missing directory")

    def test_a_failed_branch_read_costs_one_line(self):
        self.gitworld()
        (self.tmp / "gh-fails").write_text("")
        got = self.cos("cost", "--json")
        self.assertEqual(got.returncode, 1)
        self.assertEqual(got.stderr.splitlines(), [
            f"cos cost: gh: 1 of 1 PRs not read, first {URL.format(10)}",
            "cos cost: gh: 2 of 2 branches not read, first https://github.com/o/g/tree/feat"])
        out = json.loads(got.stdout)
        self.assertEqual([r["pr"] for r in out["rows"]], [URL.format(10)])
        self.assertEqual((out["cohort"]["charged"]["units"], out["cohort"]["no_pr"]["units"]), (64, 96))

    def test_a_repository_github_does_not_have_is_an_answer_with_no_pr(self):
        self.gitworld()
        M = self.tmp / "missing"
        repo(M, "git@github.com:O/missing.git")
        self.transcript("claude", "lost", [call("l1", str(M), "fix-greeting", 2, inp=128)])
        (self.tmp / "errors.json").write_text(json.dumps({"o/missing": "NOT_FOUND"}))
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""), "NOT_FOUND on one alias, the rest of the query read")
        out = json.loads(got.stdout)
        self.assertEqual([r["pr"] for r in out["rows"]], [URL.format(10)] + [f"https://github.com/o/g/pull/{n}"
                                                                             for n in (8, 7)])
        self.assertEqual(out["cohort"]["no_pr_top"][0], {"dir": str(M), "branch": "fix-greeting", "calls": 1,
                                                         "units": 128})
        tree = "https://github.com/o/missing/tree/fix-greeting"
        for errs, lost in (({"o/missing": "FORBIDDEN"}, f"1 of 3 branches not read, first {tree}"),
                           ({"*": "NOT_FOUND"}, "3 of 3 branches not read, first https://github.com/o/g/tree/feat"),
                           ({"*": "RATE_LIMITED"}, "3 of 3 branches not read, first https://github.com/o/g/tree/feat")):
            (self.tmp / "errors.json").write_text(json.dumps(errs))
            got = self.cos("cost", "--json")
            self.assertEqual(got.returncode, 1, errs)
            self.assertIn(f"cos cost: gh: {lost}", got.stderr.splitlines(), errs)

    def test_a_worktree_call_recorded_on_the_default_branch_is_looked_up_by_the_worktrees_own(self):
        G, _, _ = self.gitworld()
        t = self.tmp
        git = t / "bin" / "git"
        git.write_text(f"#!/bin/sh\necho \"$*\" >> {t / 'git-calls'}\nexec {shutil.which('git', path=self.path)} \"$@\"\n")
        git.chmod(0o755)
        live, gone = f"{G}/.worktrees/feat/live", f"{G}/.worktrees/feat/agent-review"
        subprocess.run(["git", "-C", str(G), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q",
                        "--allow-empty", "-m", "x"], check=True)
        subprocess.run(["git", "-C", str(G), "worktree", "add", "-q", "-b", "feat/live", live], check=True)
        Path(live, "sub").mkdir()
        heads = json.loads((t / "branches.json").read_text())
        heads.update({"o/g/feat/live": [node(20, "OPEN", 3)], "o/g/feat/agent-review": [node(21, "MERGED", 10, 1)]})
        (t / "branches.json").write_text(json.dumps(heads))
        self.transcript("claude", "moved", [
            call("w1", f"{live}/sub", "trunk", 2, inp=1), call("w2", live, "", 2, inp=2),
            call("w3", live, "trunk", 2, inp=4), call("w4", f"{gone}/deep", "trunk", 2, inp=8),
            call("w5", f"{G}/.worktrees/feat/zzz", "", 2, inp=16),
            call("w6", f"{G}/.worktrees/led", "trunk", 2, inp=32)])
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        by = {r["pr"]: r["tokens"]["after_open"]["units"] for r in json.loads(got.stdout)["rows"]}
        self.assertEqual(by, {URL.format(10): 64 + 32, "https://github.com/o/g/pull/20": 1 + 2 + 4,
                              "https://github.com/o/g/pull/21": 8, "https://github.com/o/g/pull/8": 2 + 16,
                              "https://github.com/o/g/pull/7": 1},
                         "git's branch while the worktree exists; once gone the longest path prefix with a PR; the "
                         "ledger task's worktree as before")
        shows = [c for c in (t / "git-calls").read_text().splitlines() if c.endswith("branch --show-current")]
        self.assertEqual(sorted(shows), sorted(f"-C {d} branch --show-current" for d in (live, f"{live}/sub")),
                         "one git call per live directory")
        (graphql,) = [c for c in (t / "calls").read_text().splitlines() if c.startswith("api graphql")]
        self.assertEqual(sorted(re.findall(r"-f h[0-9]+=(\S+)", graphql)), [
            "feat", "feat/agent-review", "feat/agent-review/deep", "feat/live", "feat/zzz", "nopr"])

    def test_bad_usage(self):
        for args in (("x",), ("--since",), ("--since", "2026-13-01"), ("--json", "--json"),
                     ("--since", "2026-11-01", "--since", "2026-11-02")):
            got = self.cos("cost", *args)
            self.assertEqual((got.returncode, got.stdout, got.stderr),
                             (2, "", "usage: cos cost [--since <YYYY-MM-DD>] [--json]\n"), args)
        self.assertEqual(self.admin.seen, [])


if __name__ == "__main__":
    unittest.main()
