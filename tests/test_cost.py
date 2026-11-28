"""Covers `cos cost` (cos/bin/cost.py) on hand-written transcripts in temp config homes, a temp state root with
ledgers and stops.jsonl, a stub admin /query and a stub gh: each call charged once by its own cwd and branch, the
createdAt and wake-window splits, prompts, decisions, wakes, nudges, the summary and the cohort line."""
import json
import os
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


def rows(kind, key, **values):
    return [{"service_name": kind, "service_key": key, "key": k, "value_utf8": json.dumps(v)}
            for k, v in values.items()]


def tokens(calls=0, input=0, cache_read=0, cache_write=0, output=0, units=0):
    return {"calls": calls, "input": input, "cache_read": cache_read, "cache_write": cache_write, "output": output,
            "units": round(units, 2)}


class Admin(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.seen.append(json.loads(self.rfile.read(int(self.headers["content-length"])))["query"])
        data = json.dumps({"rows": self.server.rows}).encode()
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
        threading.Thread(target=self.admin.serve_forever, daemon=True).start()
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
args = [re.fullmatch(r"n([0-9]+)=([0-9]+)", a) for a in sys.argv]
print(json.dumps({{"data": {{"p" + m[1]: {{"pullRequest": prs.get(m[2])}} for m in args if m}}}}))
""")
        gh.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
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
                 decisions=[{"sha": "1" * 40, "verdict": "note"}, {"sha": "1" * 40, "verdict": "approve"}])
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
        before = self.files()
        got = self.cos("cost", "--json")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        out = json.loads(got.stdout)
        by = {r["pr"]: r for r in out["rows"]}
        self.assertEqual([r["pr"] for r in out["rows"]], [URL.format(n) for n in (1, 2, 4, 3)], "most units first")
        # PR 1: m1 before createdAt; m2 once at its larger output, m3 in the wake window, the subagent's s2 after it.
        self.assertEqual(by[URL.format(1)], {
            "pr": URL.format(1), "state": "MERGED",
            "opened_at": json.loads((self.tmp / "prs.json").read_text())["1"]["createdAt"],
            "ended_at": by[URL.format(1)]["ended_at"], "sessions": ["claude-code:lead"],
            "tokens": {"before_open": tokens(1, input=1000, output=100, units=1000 + 5 * 100),
                       "after_open": tokens(3, input=10, cache_read=2000 + 5000, cache_write=400 + 800, output=50 + 20,
                                            units=10 + 0.1 * 7000 + 1.25 * 1200 + 5 * 70),
                       "in_wakes": tokens(1, cache_read=5000, output=20, units=0.1 * 5000 + 5 * 20)},
            "prompts": {"human": 1, "peer": 0}, "decisions": 1 + 2, "wakes": 1, "nudges": 1, "would_nudge": 2})
        # PR 2, in the same session: m4 still in the wake window, m5 after the human prompt that ended it.
        two = by[URL.format(2)]
        self.assertEqual((two["state"], two["tokens"], two["prompts"], two["decisions"], two["wakes"], two["nudges"],
                          two["would_nudge"]), ("OPEN", {
                              "before_open": tokens(),
                              "after_open": tokens(2, input=300, output=40, units=300 + 5 * 40),
                              "in_wakes": tokens(1, input=300, units=300)}, {"human": 1, "peer": 1}, 0, 0, 0, 1))
        # PR 3 from Restate alone: the subagent's call in C on branch c, inside the main chain's wake window.
        three = by[URL.format(3)]
        self.assertEqual((three["tokens"]["after_open"], three["tokens"]["in_wakes"], three["wakes"], three["prompts"],
                          three["sessions"]), (tokens(1, input=7, output=3, units=7 + 15), tokens(1, input=7, output=3,
                                                                                               units=7 + 15), 0,
                                               {"human": 0, "peer": 0}, ["claude-code:lead"]))
        # PR 4 under COS_LEAD_CONFIG: a cwd inside a task's worktree wins on any branch.
        self.assertEqual((by[URL.format(4)]["state"], by[URL.format(4)]["tokens"]["after_open"]),
                         ("CLOSED", tokens(2, input=220, output=2, units=220 + 10)))
        self.assertEqual(out["summary"], {
            "merged": 2, "units": {"median": (4060 + 22) / 2, "p90": 4060},
            "human_prompts": {"median": 0.5, "p90": 1}, "decisions": {"median": 1.5, "p90": 3},
            "in_wakes_share": round((600 + 22) / (4060 + 22), 3), "closed_unmerged": {"prs": 1, "units": 230}})
        # 12 calls read: the chief's c1 and c2 and the subagent's s3 in C on main match no PR; old.jsonl is not read.
        cohort = out["cohort"]
        self.assertEqual(cohort, {
            "calls": 12, "units": 4812 + 201,
            "charged": tokens(9, input=1000 + 10 + 300 + 7 + 200 + 20, cache_read=2000 + 5000, cache_write=400 + 800,
                              output=100 + 50 + 20 + 40 + 3 + 2, units=1537 + 700 + 1500 + 5 * 215),
            "no_pr": tokens(3, input=100 + 50 + 1, output=10, units=151 + 5 * 10),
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
        got = self.cos("cost")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        day = datetime.fromtimestamp(time.time() - 7 * 86400, timezone.utc).strftime("%Y-%m-%d")
        self.assertEqual(got.stdout.splitlines(), [
            f"{URL.format(1)} MERGED units 4,060 (before open 1,500, in wakes 600) calls 4 prompts 1 human 0 peer "
            "decisions 3 wakes 1 nudges 1 would 2 sessions 1",
            f"{URL.format(2)} OPEN units 500 (before open 0, in wakes 300) calls 2 prompts 1 human 1 peer "
            "decisions 0 wakes 0 nudges 0 would 1 sessions 1",
            f"{URL.format(4)} CLOSED units 230 (before open 0, in wakes 0) calls 2 prompts 0 human 0 peer "
            "decisions 0 wakes 0 nudges 0 would 0 sessions 1",
            f"{URL.format(3)} MERGED units 22 (before open 0, in wakes 22) calls 1 prompts 0 human 0 peer "
            "decisions 0 wakes 0 nudges 0 would 0 sessions 1",
            f"merged since {day}: PRs 2, units per PR median 2,041 p90 4,060, human prompts median 0.5 p90 1, "
            "decisions median 1.5 p90 3, in wakes 15.2% of their units",
            f"closed unmerged since {day}: PRs 1, units 230",
            "cohort: calls read 12 (5,013 units) = charged to a PR 9 (4,812 units) + on no PR's branch 3 (201 units); "
            "not counted: unreadable transcripts 1, sessions in an unsupported harness 2"])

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
            "unreadable_transcripts": 1, "unsupported_sessions": 1}, "s1 on no PR's branch without Restate")
        self.assertEqual(out["summary"]["merged"], 0)
        text = self.cos("cost")
        self.assertEqual((text.returncode, text.stderr.count("\n")), (1, 2))
        self.assertIn("cohort: calls read 12 (5,013 units) = charged to a PR 8 (4,790 units) + on no PR's branch 4 "
                      "(223 units)", text.stdout)

    def test_bad_usage(self):
        for args in (("x",), ("--since",), ("--since", "2026-13-01"), ("--json", "--json"),
                     ("--since", "2026-11-01", "--since", "2026-11-02")):
            got = self.cos("cost", *args)
            self.assertEqual((got.returncode, got.stdout, got.stderr),
                             (2, "", "usage: cos cost [--since <YYYY-MM-DD>] [--json]\n"), args)
        self.assertEqual(self.admin.seen, [])


if __name__ == "__main__":
    unittest.main()
