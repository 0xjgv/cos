import hashlib
import json
import os
import re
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
sys.path.insert(0, str(ROOT / "cos/bin"))
import prstate  # noqa: E402

ME = "claude-code:me"
H = hashlib.sha256(ME.encode()).hexdigest()[:16]
URL = "https://github.com/o/r/pull/{}"


def iso(ago_s):
    return datetime.fromtimestamp(time.time() - ago_s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def node(n, ci="SUCCESS", review="APPROVED", state="OPEN", threads=()):
    """A GitHub GraphQL pullRequest node, as the poller reads it."""
    return {"state": state, "number": n, "title": f"PR {n}", "url": URL.format(n), "author": {"login": "me"},
            "headRefName": f"b{n}", "headRefOid": f"{n}" * 40, "baseRefName": "main", "baseRefOid": "f" * 40,
            "updatedAt": iso(60), "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "reviewDecision": review,
            "latestReviews": {"nodes": []}, "reviewRequests": {"nodes": []},
            "reviewThreads": {"nodes": [{"id": t, "isResolved": False, "path": "a.py", "line": 1,
                                         "comments": {"nodes": [{"author": {"login": "rev"}, "body": "fix"}]}}
                                        for t in threads]},
            "commits": {"nodes": [{"commit": {"committedDate": iso(3600), "statusCheckRollup": {
                "state": ci, "contexts": {"nodes": [{"name": "unit", "status": "COMPLETED",
                                                     "conclusion": "FAILURE" if ci == "FAILURE" else "SUCCESS"}]}}}}]}}


def last(n, read_s=30, **kw):
    """PR.last: the derived state of node(n) and when the poller read it."""
    return dict(prstate.derive(node(n, **kw)), read_at=iso(read_s))


def rows(kind, key, **values):
    return [{"service_name": kind, "service_key": key, "key": k, "value_utf8": json.dumps(v)} for k, v in values.items()]


def seen(where="live", activity="working", prompt="", ago_s=20):
    return {"where": where, "activity": activity, "prompt": prompt, "conv": "claude-code:l", "at": time.time() - ago_s}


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


class Board(unittest.TestCase):
    """cos board from Restate's PR, Owner and Ledger state (a stub admin /query), and --live from GitHub and Rex."""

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
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "gh", f'echo "$*" >>{t}/calls; case "$1 $2" in "api graphql") cat {t}/graphql.json ;; *) exit 1 ;; esac')
        stub(bin_, "rex-agents", f'echo "rex-agents $*" >>{t}/calls; cat {t}/workers.json')
        stub(bin_, "rex", f'echo "rex $*" >>{t}/calls; [ -e {t}/$7.status ] && exec cat {t}/$7.status; exit 1')
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "COS_CHIEF_TOKEN", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        COS_RESTATE_ADMIN=f"http://127.0.0.1:{self.admin.server_port}")
        self.ledger = self.make("cos-x", [
            ("a", {"pr": URL.format(1), "branch": "b1"}), ("b", {"pr": URL.format(2), "branch": "b2"}),
            ("c", {}), ("d", {}), ("e", {"pr": URL.format(5)}), ("g", {}), ("m", {"pr": URL.format(7)}),
            ("f", {"pr": URL.format(6), "state": "done"})],
            asks=[{"task": None, "to": "human", "text": "Which port?"}])

    def make(self, name, tasks, asks=()):
        d = self.tmp / "state" / name
        d.mkdir(parents=True)
        events = []

        def ev(kind, actor="driver", **f):
            events.append({"seq": len(events) + 1, "v": 3, "at": iso(600), "actor": actor, "kind": kind, **f})
        for task, fields in tasks:
            ev("new", task=task, title=f"Task {task}", lead=task)
            ev("set", task=task, fields=dict({"state": "active", "owner": ME}, **fields))
        for a in asks:
            ev("ask", options=[], **a)
        (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        return d

    def restate(self):
        a = last(1, read_s=120, ci="FAILURE", review="REVIEW_REQUIRED")
        b = last(2)
        self.admin.rows = (
            rows("PR", URL.format(1), last=a) + rows("PR", URL.format(2), last=b)
            + rows("PR", URL.format(5), last={"url": URL.format(5), "state": "OPEN", "read_at": iso(5), "full": False})
            + rows("PR", URL.format(6), last=dict(last(6, state="MERGED"), read_at=iso(3600)))
            + rows("PR", URL.format(7), last=last(7, ci="FAILURE"))
            + rows("Owner", "cos-x/a", seen=seen(), prs={URL.format(1): {
                   "wake": {"key": f"{a['wake_key']}@{ME}", "id": "w1", "open": True, "at": int(time.time()) - 720},
                   "ci": {"pr": URL.format(1), "owner": ME, "sha": a["sha"], "failed": ["unit"], "round": 2},
                   "rerequested": {"rev": f"{a['sha'][:7]} {int(time.time()) - 60}"}}})
            + rows("Owner", "cos-x/b", seen=seen(activity="idle", ago_s=50), prs={URL.format(2): {
                   "evidence": {"key": "k", "sha": b["sha"], "ok": False, "lines": ["criterion 1 fails"], "review": [],
                                "unproven": [], "told": None}}})
            + rows("Owner", "cos-x/c", seen=seen(activity="waiting_input", prompt="Allow edit of x.py?"))
            + rows("Owner", "cos-x/d", seen=seen(where="gone", activity="unknown"))
            + rows("Owner", "cos-x/g", seen=seen(activity="hung"))
            # m's Owner marks belong to the PR its task led before: they are not shown for PR 7.
            + rows("Owner", "cos-x/m", seen=seen(),
                   prs={URL.format(3): {"wake": {"key": "x@y", "id": "w0", "open": True, "at": int(time.time()) - 60}}})
            + rows("Owner", "cos-y/a", seen=seen(where="gone"))
            # A session's Owner (keyed by its conversation) holding the same PR is no task's: nothing of it shows.
            + rows("Owner", "codex:cos-x/a", prs={URL.format(1): {
                   "wake": {"key": "x@y", "at": int(time.time()) - 5}, "rerequested": {"other": a["sha"]}}})
            + rows("Ledger", "cos-x", alerts={f"unresolved:a@{a['sha'][:7]}": {"count": 1, "item": 4, "rang": True},
                                             "waiting:c": {"count": 1, "item": "?", "rang": False}}))

    def cos(self, *args, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env=dict(self.env, **(env or {})))

    def calls(self):
        f = self.tmp / "calls"
        return f.read_text() if f.exists() else ""

    def files(self):
        return {p: p.read_bytes() for p in (self.tmp / "state").rglob("*") if p.is_file()}

    def test_the_board_from_restate_with_no_gh_or_rex_call(self):
        self.restate()
        before = self.files()
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        out = re.sub(r"woken \d+m ago", "woken Nm ago", got.stdout)
        self.assertEqual(out.splitlines(), [
            "restate: oldest PR read 2m ago, oldest pane read 50s ago",
            "inbox: human 1",
            "needs the human:",
            f"  b b2 active [#2 PR 2]({URL.format(2)}) ci=SUCCESS review=APPROVED threads=0 worker=idle "
            "next: human merges, evidence ✗",
            "  c - active no PR worker=waiting_input next: human answers prompt: Allow edit of x.py?",
            "leads working:",
            f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=FAILURE review=REVIEW_REQUIRED threads=0 worker=working "
            "next: lead fixing ci-failed, lead woken Nm ago, no push since, ci round 2, chief told: unresolved",
            "  g - active no PR worker=working (no Rex status update for 30+ min) next: lead working",
            f"  m - active [#7 PR 7]({URL.format(7)}) ci=FAILURE review=APPROVED threads=0 worker=working "
            "next: lead fixing ci-failed",
            "quiet:",
            "  d - active no PR worker=gone (no rex pane) next: resume",
            f"  e - active {URL.format(5)} (not read yet) worker=gone (no rex pane) next: resume",
            "since last look (24h):",
            f"  f [#6 PR 6]({URL.format(6)}) merged",
            f"  a [#1 PR 1]({URL.format(1)}) re-requested review from rev",
        ])
        self.assertEqual(len(self.admin.seen), 1, "one admin query")
        self.assertTrue(self.admin.seen[0].startswith("SELECT "))
        self.assertEqual(self.calls(), "", "no gh, rex or rex-agents call")
        self.assertEqual(self.files(), before, "nothing written")

    def test_all_prints_a_section_per_ledger_from_one_query(self):
        self.restate()
        self.make("cos-y", [("a", {})])
        self.make("cos-z", [("q", {"state": "done"})])
        got = self.cos("board", "--all")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(re.findall(r"^== (\S+) \((.*)\)$", got.stdout, re.M),
                         [(n, str(self.tmp / "state" / n)) for n in ("cos-x", "cos-y", "cos-z")])
        y = got.stdout.split("== cos-y")[1].split("== cos-z")[0]
        self.assertIn("quiet:\n  a - active no PR worker=gone (no rex pane) next: resume", y)
        self.assertEqual(got.stdout.split("== cos-z")[1].splitlines()[1:], ["no open tasks"])
        self.assertEqual(len(self.admin.seen), 1)
        self.assertEqual(self.calls(), "")
        none = self.cos("board", "--all", env={"COS_STATE": str(self.tmp / "nowhere")})
        self.assertEqual((none.returncode, none.stdout), (0, f"no ledgers under {self.tmp / 'nowhere'}\n"))

    def test_an_unreachable_restate_is_one_line_and_exit_1(self):
        self.admin.shutdown()
        self.admin.server_close()
        for args in (("board",), ("board", "--all")):
            got = self.cos(*args, env={"LEDGER_DIR": str(self.ledger)})
            self.assertEqual((got.returncode, got.stdout), (1, ""), args)
            self.assertRegex(got.stderr, r"\Acos board: restate: unreachable: POST \S+/query: [^\n]*\n\Z")

    def test_live_reads_github_and_rex_and_writes_nothing(self):
        self.restate()
        (self.tmp / "graphql.json").write_text(json.dumps({"data": {f"p{i}": {"pullRequest": node(n)}
                                                                    for i, n in enumerate((1, 2, 5, 7))}}))
        (self.tmp / "workers.json").write_text(json.dumps({"workers": [
            {"name": n, "owner": H, "session": "s", "block": f"b-{n}"} for n in ("a", "c")]}))
        (self.tmp / "b-c.status").write_text(json.dumps({"records": [
            {"state": "blocked", "msg": "Run\nmake?", "updated_at": iso(5)}]}))
        before = self.files()
        got = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        lines = got.stdout.splitlines()
        self.assertEqual(lines[0], "live: PRs from GitHub and panes from Rex, read now")
        self.assertIn(f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=SUCCESS review=APPROVED threads=0 "
                      "worker=live (rex pane) next: human merges", lines)
        self.assertIn("  c - active no PR worker=waiting_input next: human answers prompt: Run make?", lines)
        self.assertIn(f"  e - active [#5 PR 5]({URL.format(5)}) ci=SUCCESS review=APPROVED threads=0 "
                      "worker=gone (no rex pane) next: resume", lines)
        self.assertIn(f"  f [#6 PR 6]({URL.format(6)}) merged", lines, "ended tasks still come from Restate")
        calls = self.calls().splitlines()
        self.assertEqual([c.split(" -f query=")[0][:12] for c in calls if c.startswith("api graphql")], ["api graphql "])
        self.assertIn("rex-agents status --all", calls)
        self.assertEqual(self.files(), before, "nothing written")
        # With Restate down it still prints the board, says what it left out, and exits 1.
        self.admin.shutdown()
        self.admin.server_close()
        down = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual(down.returncode, 1)
        self.assertEqual(down.stdout.splitlines()[0], "live: PRs from GitHub and panes from Rex, read now")
        self.assertNotIn(" merged", down.stdout)
        self.assertRegex(down.stderr, r"\Acos board: restate: unreachable: [^\n]*: wake, CI round and evidence marks "
                                      r"are left out\n\Z")

    def test_bad_usage_and_no_ledger_dir(self):
        for args in (("board", "--now"), ("board", "--all", "--all"), ("board", "x")):
            got = self.cos(*args, env={"LEDGER_DIR": str(self.ledger)})
            self.assertEqual((got.returncode, got.stderr), (2, "usage: cos board [--live] [--all]\n"), args)
        got = self.cos("board")
        self.assertEqual((got.returncode, got.stderr), (
            2, "cos board: LEDGER_DIR is not set; run it from the chief's shell, or pass --all\n"))
        self.assertEqual(self.admin.seen, [])


if __name__ == "__main__":
    unittest.main()
