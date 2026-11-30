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
sys.path.insert(0, str(ROOT / "tests"))
import prstate  # noqa: E402
from herdr_harness import herdr_server  # noqa: E402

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
            "LEDGER_DIR", "LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID")}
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
            + rows("Owner", "codex:o", prs={URL.format(1): {"wake": {"key": "x@y", "at": int(time.time()) - 5}}}))
        # Panes in Rex: a, b, c, g and m live (c on a prompt, g hung); d and e gone.
        (self.tmp / "workers.json").write_text(json.dumps({"workers": [
            {"name": n, "owner": H, "session": "s", "block": f"b-{n}"} for n in ("a", "b", "c", "g", "m")]}))
        for n, state, ago_s, msg in (("a", "working", 5, ""), ("b", "idle", 5, ""), ("c", "blocked", 5, "Allow edit\nof x.py?"),
                                     ("g", "working", 3600, ""), ("m", "working", 5, "")):
            (self.tmp / f"b-{n}.status").write_text(json.dumps({"records": [
                {"state": state, "msg": msg, "updated_at": iso(ago_s)}]}))

    def cos(self, *args, env=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                              env=dict(self.env, **(env or {})))

    def calls(self):
        f = self.tmp / "calls"
        return f.read_text() if f.exists() else ""

    def files(self):
        return {p: p.read_bytes() for p in (self.tmp / "state").rglob("*") if p.is_file()}

    def gh_calls(self):
        return [c for c in self.calls().splitlines() if not c.startswith("rex")]

    def test_the_board_from_restate_and_rex_with_no_gh_call(self):
        self.restate()
        before = self.files()
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout.splitlines(), [
            "restate: oldest PR read 2m ago",
            "inbox: human 1",
            "needs the human:",
            f"  b b2 active [#2 PR 2]({URL.format(2)}) ci=SUCCESS review=APPROVED threads=0 worker=idle "
            "next: human merges",
            "  c - active no PR worker=waiting_input next: human answers prompt: Allow edit of x.py?",
            "leads working:",
            f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=FAILURE review=REVIEW_REQUIRED threads=0 worker=working "
            "next: lead fixing ci-failed",
            "  g - active no PR worker=working (no Rex status update for 30+ min) next: lead working",
            f"  m - active [#7 PR 7]({URL.format(7)}) ci=FAILURE review=APPROVED threads=0 worker=working "
            "next: lead fixing ci-failed",
            "quiet:",
            "  d - active no PR worker=gone (no rex pane) next: resume",
            f"  e - active {URL.format(5)} (not read yet) worker=gone (no rex pane) next: resume",
            "since last look (24h):",
            f"  f [#6 PR 6]({URL.format(6)}) merged",
        ])
        self.assertEqual(len(self.admin.seen), 1, "one admin query")
        self.assertTrue(self.admin.seen[0].startswith("SELECT "))
        self.assertEqual(self.gh_calls(), [], "no gh call")
        self.assertEqual(self.files(), before, "nothing written")

    def test_a_herdr_lead_is_a_row_with_its_terminals_state_gone_or_unknown(self):
        core, launch = "a" * 32, "b" * 32
        ledger = self.make("cos-h", [("h", {"branch": "bh", "runner": "hc", "lead_machine": core, "lead_terminal": "t1",
                                            "lead_launch": launch})])
        (self.tmp / "workers.json").write_text('{"workers": []}')
        endpoint, herdr = herdr_server(self)
        env = {"LEDGER_DIR": str(ledger), "HC_SOCKET": endpoint}
        labels = {"cos.ledger": hashlib.sha256(os.path.realpath(ledger).encode()).hexdigest()[:16], "cos.task": "h",
                  "cos.launch": launch}
        herdr.results.update({"server.status": {"core": {"id": core}}, "terminal.get": {
            "address": "t1", "name": "h", "state": "live", "labels": labels, "status": {"state": "working"}}})
        got = self.cos("board", env=env)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertIn("h bh active no PR worker=working next: lead working", got.stdout)
        del herdr.results["terminal.get"]
        got = self.cos("board", env=env)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertIn("h bh active no PR worker=gone (no Herdr terminal) next: resume", got.stdout)
        got = self.cos("board", env=dict(env, HC_SOCKET=str(self.tmp / "no-core.sock")))
        self.assertEqual((got.returncode, got.stderr), (1, "cos board: Herdr terminal for h is unknown\n"))
        self.assertIn("h bh active no PR worker=unknown next: check Herdr", got.stdout)
        self.assertNotIn("terminal.send", {r["method"] for r in herdr.requests})
        # What the rollback note in changes/herdr-core.md lists: the open tasks a Herdr terminal runs.
        listed = subprocess.run(["ledger", "board", "--json"], capture_output=True, text=True, env=dict(self.env, **env))
        self.assertEqual([t["id"] for t in json.loads(listed.stdout)["tasks"] if t["fields"].get("runner") == "hc"], ["h"])

    def test_all_prints_a_section_per_ledger_from_one_query(self):
        self.restate()
        self.make("cos-y", [("z", {})])
        self.make("cos-z", [("q", {"state": "done"})])
        got = self.cos("board", "--all")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(re.findall(r"^== (\S+) \((.*)\)$", got.stdout, re.M),
                         [(n, str(self.tmp / "state" / n)) for n in ("cos-x", "cos-y", "cos-z")])
        y = got.stdout.split("== cos-y")[1].split("== cos-z")[0]
        self.assertIn("quiet:\n  z - active no PR worker=gone (no rex pane) next: resume", y)
        self.assertEqual(got.stdout.split("== cos-z")[1].splitlines()[1:], ["no open tasks"])
        self.assertEqual(len(self.admin.seen), 1)
        self.assertEqual(self.gh_calls(), [])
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
        self.assertEqual(lines[0], "live: PRs from GitHub, read now")
        self.assertIn(f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=SUCCESS review=APPROVED threads=0 "
                      "worker=working next: human merges", lines)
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
        self.assertEqual(down.stdout.splitlines()[0], "live: PRs from GitHub, read now")
        self.assertNotIn(" merged", down.stdout)
        self.assertRegex(down.stderr, r"\Acos board: restate: unreachable: [^\n]*\n\Z")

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
