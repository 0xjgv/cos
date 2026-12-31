import contextlib
import hashlib
import json
import os
import pty
import re
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos/bin"))
import board  # noqa: E402
import prstate  # noqa: E402
import stubs  # noqa: E402
import waiting  # noqa: E402
from wake_harness import seed  # noqa: E402

ME = "claude-code:me"
H = hashlib.sha256(ME.encode()).hexdigest()[:16]
URL = "https://github.com/o/r/pull/{}"


def iso(ago_s):
    return datetime.fromtimestamp(time.time() - ago_s, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stub(folder, name, body):
    stubs.link(Path(folder) / name, "#!/bin/sh\n" + body + "\n")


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
    """A PR doc's last: the derived state of node(n) and when cos serve's loop read it."""
    return dict(prstate.derive(prstate.github_facts(node(n, **kw)), {}, time.time() - read_s), read_at=iso(read_s))


class Board(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(t)]))
        self.db = t / "state" / "wakes.db"
        bin_ = t / "bin"
        bin_.mkdir()
        stub(bin_, "ledger", f'exec {sys.executable} -c "import sys; sys.path.insert(0, {str(ROOT)!r}); '
                             f'from cos.ledger.cli import main; sys.exit(main())" "$@"')
        stub(bin_, "gh", 't=${0%/bin/*}; echo "$*" >>"$t/calls"; case "$1 $2" in "api graphql") cat "$t/graphql.json" ;; *) exit 1 ;; esac')
        stub(bin_, "rex-agents", 't=${0%/bin/*}; echo "rex-agents $*" >>"$t/calls"; cat "$t/workers.json"')
        stub(bin_, "rex", 't=${0%/bin/*}; echo "rex $*" >>"$t/calls"; [ -e "$t/$7.status" ] && exec cat "$t/$7.status"; exit 1')
        self.env = {k: v for k, v in os.environ.items() if k not in (
            "LEDGER_DIR", "LEDGER_AS", "CLAUDECODE", "CODEX_THREAD_ID", "CLAUDE_CODE_SESSION_ID",
            "ANTIGRAVITY_CONVERSATION_ID")}
        self.env.update(PATH=f"{bin_}:{os.environ['PATH']}", COS_STATE=str(t / "state"), XDG_STATE_HOME=str(t / "xdg"),
                        COLUMNS="80")
        self.ledger = self.make("cos-x", [
            ("a", {"pr": URL.format(1), "branch": "b1"}), ("b", {"pr": URL.format(2), "branch": "b2"}),
            ("c", {}), ("d", {}), ("e", {"pr": URL.format(5)}), ("g", {}), ("m", {"pr": URL.format(7)}),
            ("f", {"pr": URL.format(6), "state": "done"}), ("h", {}), ("k", {})],
            asks=[{"task": None, "to": "human", "text": "Which port?"}])

    def make(self, name, tasks, asks=(), leads=None):
        """A ledger of tasks, each led by its namesake unless leads names another."""
        d = self.tmp / "state" / name
        d.mkdir(parents=True)
        events = []

        def ev(kind, actor="driver", **f):
            events.append({"seq": len(events) + 1, "v": 3, "at": iso(600), "actor": actor, "kind": kind, **f})
        for task, fields in tasks:
            ev("new", task=task, title=f"Task {task}", lead=(leads or {}).get(task, task))
            ev("set", task=task, fields=dict({"state": "active", "owner": ME}, **fields))
        for a in asks:
            ev("ask", options=[], **a)
        (d / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
        return d

    def unreadable(self):
        """wakes.db made bytes that are not SQLite; returns what cos board then prints on stderr."""
        self.db.write_bytes(b"not a database\n")
        return f"cos board: {self.db}: file is not a database\n"

    def fixture(self):
        # Each task's PR as the loop last read it; a's PR doc also holds a session's wake, which the board never shows.
        seed(self.tmp / "state", {
            ("PR", URL.format(1)): {"last": last(1, read_s=120, ci="FAILURE", review="REVIEW_REQUIRED"),
                                    "sessions": {"codex:o": {"wake": {"key": "x@y", "at": int(time.time()) - 5}}}},
            ("PR", URL.format(2)): {"last": last(2)},
            ("PR", URL.format(5)): {"last": {"url": URL.format(5), "state": "OPEN", "read_at": iso(5), "full": False}},
            ("PR", URL.format(6)): {"last": dict(last(6, state="MERGED"), read_at=iso(3600))},
            ("PR", URL.format(7)): {"last": last(7, ci="FAILURE")}})
        # Panes in Rex: a, b, c, g, h, k and m live (c on a prompt, g hung, h idle, k in error); d and e gone.
        (self.tmp / "workers.json").write_text(json.dumps({"workers": [
            {"name": n, "owner": H, "session": "s", "block": f"b-{n}"} for n in ("a", "b", "c", "g", "h", "k", "m")]}))
        for n, state, ago_s, msg in (("a", "working", 5, ""), ("b", "idle", 5, ""), ("c", "blocked", 5, "Allow edit\nof x.py?"),
                                     ("g", "working", 3600, ""), ("h", "done", 5, ""), ("k", "error", 5, ""),
                                     ("m", "working", 5, "")):
            (self.tmp / f"b-{n}.status").write_text(json.dumps({"records": [
                {"state": state, "msg": msg, "updated_at": iso(ago_s)}]}))

    def cos(self, *args, env=None, stdout=subprocess.PIPE, cwd=None):
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        return subprocess.run([sys.executable, "-c", code], stdout=stdout, stderr=subprocess.PIPE, text=True,
                              env=dict(self.env, **(env or {})), cwd=cwd)

    def on_a_terminal(self, *args, env=None):
        """What cos prints with its stdout on a pseudo-terminal."""
        code = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; sys.exit(cli.main({list(args)!r}))"
        main, sub = pty.openpty()
        p = subprocess.Popen([sys.executable, "-c", code], stdout=sub, stderr=subprocess.DEVNULL,
                             env=dict(self.env, **(env or {})))
        os.close(sub)
        out = b""
        while True:
            try:
                chunk = os.read(main, 65536)
            except OSError:  # Linux: EIO once the child has closed its end
                break
            if not chunk:
                break
            out += chunk
        p.wait(timeout=30)
        os.close(main)
        return out.decode().replace("\r\n", "\n")

    def calls(self):
        f = self.tmp / "calls"
        return f.read_text() if f.exists() else ""

    def files(self):
        """Each file under the state root and its bytes, but an empty wakes.db-wal and its wakes.db-shm: macOS's
        SQLite keeps both after a read, and a write still changes wakes.db, which its close checkpoints."""
        found = {p: p.read_bytes() for p in (self.tmp / "state").rglob("*") if p.is_file()}
        wal = self.db.with_name("wakes.db-wal")
        if not found.get(wal):
            found.pop(wal, None)
            found.pop(self.db.with_name("wakes.db-shm"), None)
        return found

    def gh_calls(self):
        return [c for c in self.calls().splitlines() if not c.startswith("rex")]

    def test_the_board_from_wakes_db_and_rex_with_no_gh_call(self):
        self.fixture()
        before = self.files()
        self.assertIn(self.db, before)
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger), "CLAUDE_CODE_SESSION_ID": "c-1"})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout.splitlines(), [
            "wakes: oldest PR read 2m ago; e never read",
            "inbox: human 1",
            "needs the human:",
            "  1 ask for the human, oldest 10m: Which port?; run: cos queue --next",
            f"  b b2 active [#2 PR 2]({URL.format(2)}) ci=SUCCESS review=APPROVED threads=0 worker=idle "
            "next: human merges",
            "  c - active no PR worker=waiting_input next: human answers prompt: Allow edit of x.py?",
            "leads stuck:",
            "  g - active no PR worker=working (no Rex status update for 30+ min) next: lead hung",
            "  h - active no PR worker=idle next: lead idle",
            "  k - active no PR worker=error next: lead error",
            "leads working:",
            f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=FAILURE review=REVIEW_REQUIRED threads=0 worker=working "
            "next: lead fixing ci-failed",
            f"  m - active [#7 PR 7]({URL.format(7)}) ci=FAILURE review=APPROVED threads=0 worker=working "
            "next: lead fixing ci-failed",
            "quiet:",
            "  d - active no PR worker=gone (no rex pane) next: resume",
            f"  e - active {URL.format(5)} (not read yet) worker=gone (no rex pane) next: resume",
            "merged or closed in the last 24h:",
            f"  f [#6 PR 6]({URL.format(6)}) merged",
        ])
        self.assertEqual(self.gh_calls(), [], "no gh call")
        # Nothing written, from a conversation's shell too: only --delta keeps a cursor, and wakes.db keeps its bytes.
        self.assertEqual((self.files(), (self.ledger / "board-cursor").exists()), (before, False))

    def test_after_and_beside_fields_an_earlier_cos_stored_change_nothing(self):
        self.fixture()
        plain = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.run_ledger("set", "b", "after=d", "beside=g")  # b's PR waits on the human to merge it
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stdout, got.stderr), (0, plain.stdout, ""))

    def test_a_lead_waiting_on_a_teammate_shows_its_wait_and_is_not_stuck(self):
        # g's pane reads hung: it sits in a `cos teammate ask` of the reviewer, behind cos-y/z's.
        self.fixture()
        other, since = self.make("cos-y", [("z", {})]), time.time() - 600
        with contextlib.ExitStack() as asks:
            for lead, ledger, at in (("z", other, since - 300), ("g", self.ledger, since)):
                with mock.patch("time.time", return_value=at):
                    asks.enter_context(waiting.hold(ledger, "reviewer", lead))
            wait = f"waiting on reviewer since {time.strftime('%H:%M', time.gmtime(since))}Z (queue 1)"
            for worker in ("working, " + wait, wait):
                got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
                self.assertEqual((got.returncode, got.stderr), (0, ""))
                lines = got.stdout.splitlines()
                stuck, working, quiet = (lines.index(group) for group in ("leads stuck:", "leads working:", "quiet:"))
                self.assertEqual(lines[stuck + 1:working], ["  h - active no PR worker=idle next: lead idle",
                                                            "  k - active no PR worker=error next: lead error"])
                self.assertIn(f"  g - active no PR worker={worker} next: lead working", lines[working + 1:quiet])
                (self.tmp / "b-g.status").unlink(missing_ok=True)  # then Rex reads nothing of its pane

    def test_a_wait_is_its_leads_so_it_shows_on_the_task_that_lead_runs_not_on_the_task_named_like_it(self):
        # login is led by ana and the task ana by bea; both panes read hung, and ana asks the reviewer. A row names
        # its lead: ana's row is login, bea's is the task ana.
        self.fixture()
        ledger, since = self.make("cos-l", [("login", {}), ("ana", {})], leads={"login": "ana", "ana": "bea"}), time.time()
        (self.tmp / "workers.json").write_text(json.dumps({"workers": [
            {"name": n, "owner": H, "session": "s", "block": f"b-{n}"} for n in ("ana", "bea")]}))
        for n in ("ana", "bea"):
            (self.tmp / f"b-{n}.status").write_text(json.dumps({"records": [
                {"state": "working", "msg": "", "updated_at": iso(3600)}]}))
        with contextlib.ExitStack() as ask:
            with mock.patch("time.time", return_value=since):
                ask.enter_context(waiting.hold(ledger, "reviewer", "ana"))
            got = self.cos("board", env={"LEDGER_DIR": str(ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        wait = f"waiting on reviewer since {time.strftime('%H:%M', time.gmtime(since))}Z (queue 0)"
        self.assertEqual(got.stdout.splitlines(), [
            "wakes: oldest PR read never",
            "inbox: empty",
            "leads stuck:",
            "  bea - active no PR worker=working (no Rex status update for 30+ min) next: lead hung",
            "leads working:",
            f"  ana - active no PR worker=working, {wait} next: lead working",
        ])

    def test_a_task_with_no_lead_is_the_chiefs_never_a_gone_worker_to_resume(self):
        # The chief's own tasks (ledger new with no --lead): no pane of their own, so none is gone.
        self.fixture()
        mine = self.make("cos-y", [("n", {"lead": ""}), ("p", {"lead": "", "pr": URL.format(2)}),
                                   ("u", {"lead": "", "pr": URL.format(5)})])
        got = self.cos("board", env={"LEDGER_DIR": str(mine)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout.splitlines()[2:], [
            "needs the human:",
            f"  p - active [#2 PR 2]({URL.format(2)}) ci=SUCCESS review=APPROVED threads=0 worker=chief "
            "next: human merges",
            "quiet:",
            "  n - active no PR worker=chief next: chief working",
            f"  u - active {URL.format(5)} (not read yet) worker=chief next: -",
        ])

    def test_the_wakes_line_names_each_open_task_whose_pr_is_not_read(self):
        self.fixture()
        seed(self.tmp / "state", {("PR", URL.format(1)): {"last": last(1, read_s=3 * 330)}})  # read 3 polls ago
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.splitlines()[0], "wakes: oldest PR read 16m ago; a not read 16m; e never read")
        # An earlier build's lifecycle-only read (no sha) of e's PR, merged.
        seed(self.tmp / "state", {("PR", URL.format(5)): {"last": {"url": URL.format(5), "state": "MERGED",
                                                                   "read_at": iso(5), "full": False}}})
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual(got.stdout.splitlines()[0], "wakes: oldest PR read 16m ago; a not read 16m")

    def test_a_state_root_with_no_wakes_db_reads_each_pr_as_never_read_and_creates_none(self):
        # Before cos serve's loop first writes it.
        (self.tmp / "workers.json").write_text('{"workers": []}')
        got = self.cos("board", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertEqual(got.stdout.splitlines()[0],
                         "wakes: oldest PR read never; a never read; b never read; e never read; m never read")
        self.assertEqual(sorted(p.name for p in self.db.parent.iterdir()), ["cos-x"])

    def test_an_undelivered_answer_and_a_dash_ask_show_with_no_open_task(self):
        self.fixture()
        self.make("cos-y", [("z", {"state": "done"})], asks=[
            {"task": None, "to": "human", "text": "Older?"}, {"task": None, "to": "human", "text": "Newer?"},
            {"task": None, "to": "driver", "actor": "heartbeat", "text": "an older build's", "key": "decision:cos-y:ready:z#2"},
            {"actor": "human", "task": "z", "to": "z", "text": "cos decide: the human decided cos-y:ask:#9: approve",
             "key": "decision:cos-y:ask:#9#10"}])
        got = self.cos("board", "--all")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(got.stdout.split("== cos-y")[1].splitlines()[1:], [
            "no open tasks",
            "inbox: driver 1, human 2, z 1",
            "needs the human:",
            "  2 asks for the human, oldest 10m: Older?; run: cos queue --next",
            "  1 answer not delivered, oldest 10m, to z: cos decide: the human decided cos-y:ask:#9: approve; "
            "run: cos queue --next to retry"])

    def test_all_prints_a_section_per_ledger(self):
        self.fixture()
        self.make("cos-y", [("z", {})])
        self.make("cos-z", [("q", {"state": "done"})])
        got = self.cos("board", "--all")
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertEqual(re.findall(r"^== (\S+) \((.*)\)$", got.stdout, re.M),
                         [(n, str(self.tmp / "state" / n)) for n in ("cos-x", "cos-y", "cos-z")])
        y = got.stdout.split("== cos-y")[1].split("== cos-z")[0]
        self.assertIn("quiet:\n  z - active no PR worker=gone (no rex pane) next: resume", y)
        self.assertEqual(got.stdout.split("== cos-z")[1].splitlines()[1:], ["no open tasks"])
        self.assertEqual(self.gh_calls(), [])
        none = self.cos("board", "--all", env={"COS_STATE": str(self.tmp / "nowhere")})
        self.assertEqual((none.returncode, none.stdout), (0, f"no ledgers under {self.tmp / 'nowhere'}\n"))

    def test_an_unreadable_wakes_db_is_one_line_and_exit_1(self):
        why = self.unreadable()
        for args, out in ((("board",), ""), (("board", "--all"), f"== cos-x ({self.ledger})\n")):
            got = self.cos(*args, env={"LEDGER_DIR": str(self.ledger)})
            self.assertEqual((got.returncode, got.stdout, got.stderr), (1, out, why), args)

    def run_ledger(self, verb, *argv):
        got = subprocess.run(["ledger", verb, "--json", *argv], capture_output=True, text=True,
                             env=dict(self.env, LEDGER_DIR=str(self.ledger)))
        self.assertEqual(got.returncode, 0, got.stderr)
        return json.loads(got.stdout)

    def test_requests_lines_group_the_open_requests_by_owner_within_width(self):
        found = {"tasks": [], "requests": [
            {"id": "req-3", "title": "Fix the login page", "status": "working", "owner": ["a"]},
            {"id": "req-5", "title": "Write the docs", "status": "pending", "owner": ["chief"]},
            {"id": "req-7", "title": "Which port?", "status": "waiting", "owner": ["human"]},
            {"id": "req-8", "title": "Ship \x1b[31mit\x1b[0m", "status": "pending", "owner": ["chief"]},
            {"id": "req-9", "title": "Closed", "status": "done", "owner": []},
            {"id": "req-10", "title": "Dropped", "status": "dropped", "owner": []},
            {"id": "req-11", "title": "Two leads", "status": "working", "owner": ["a", "b"]},
            {"id": "req-12", "title": "Start the guard lead", "status": "held", "owner": ["cos"], "when": "a queue<5"},
            {"id": "req-13", "title": "Fired", "status": "pending", "owner": ["chief"], "when": "a"}]}
        self.assertEqual(board.requests_lines(found, 60), [
            "a:", "  req-3 working Fix the login page",
            "a, b:", "  req-11 working Two leads",
            "chief:", "  req-5 pending Write the docs", "  req-8 pending Ship it", "  req-13 pending Fired",
            "cos:", "  req-12 held Start the guard lead  when a queue<5",
            "human:", "  req-7 waiting Which port?"])
        self.assertEqual(board.requests_lines({"requests": found["requests"][7:8]}, 40),
                         ["cos:", "  req-12 held Start the guard lead  whe…"], "the when is cut with the title")
        long = {"requests": [{"id": "req-123", "title": "x" * 80, "status": "waiting",
                              "owner": ["cos-a-long-lead-name"]}]}
        self.assertEqual(board.requests_lines(long, 20), ["cos-a-long-lead-nam…", "  req-123 waiting x…"])
        for width in range(20, 61):
            lines = board.requests_lines(long, width) + board.requests_lines(found, width)
            self.assertEqual([len(line) <= width for line in lines], [True] * len(lines), width)
            self.assertIn("  req-123 waiting ", lines[1])
        self.assertEqual(board.requests_lines({"tasks": [], "requests": found["requests"][4:6]}, 60), [])
        self.assertEqual(board.requests_lines({"tasks": []}, 60), [], "a ledger with no requests key")

    def test_the_requests_print_last_from_the_ledger_even_when_wakes_db_or_rex_cannot_be_read(self):
        self.fixture()
        fix = self.run_ledger("request", "--", "Fix the login page\nIt 500s after the cookie expires.")["task"]
        self.run_ledger("set", "a", f"request={fix}")
        docs = self.run_ledger("request", "--promise", "--", "Write the docs for the login fix once it merges")["task"]
        self.run_ledger("set", self.run_ledger("request", "--", "Done already")["task"], "state=done")
        section = ["requests:", "  a:", f"    {fix} working Fix the login page",
                   "  chief:", f"    {docs} pending Write the docs for the login fix once it merges"]
        env = {"LEDGER_DIR": str(self.ledger), "COLUMNS": "50"}
        # Only the human's terminal cuts a title to its width.
        self.assertEqual(self.on_a_terminal("board", env=env).splitlines()[-5:],
                         section[:-1] + [f"    {docs} pending Write the docs for the login f…"])
        # A chief's own run on a terminal (agy runs commands on one) keeps the whole title.
        self.assertEqual(self.on_a_terminal("board", env=dict(env, COS_ROLE="chief")).splitlines()[-5:], section)
        got = self.cos("board", env=env)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        lines = got.stdout.splitlines()
        self.assertEqual(lines[-5:], section)
        self.assertEqual(lines[-6], f"  f [#6 PR 6]({URL.format(6)}) merged", "after the other groups")
        every = self.cos("board", "--all", env=env)
        self.assertEqual(every.stdout.splitlines()[-5:], section)
        # Rex does not answer: the requests, why, the line and exit 1.
        (self.tmp / "workers.json").unlink()
        got = self.cos("board", env=env)
        self.assertEqual((got.returncode, got.stdout.splitlines(), got.stderr),
                         (1, section, f"cos: rex-agents status --all exit status 1: cat: {self.tmp}/workers.json: No "
                                      "such file or directory\ncos board: Rex read failed\n"))
        # wakes.db cannot be read: the requests from the ledger alone, no Rex call, the line and exit 1.
        why = self.unreadable()
        (self.tmp / "calls").unlink()
        got = self.cos("board", env=env)
        self.assertEqual((got.returncode, got.stdout.splitlines(), got.stderr), (1, section, why))
        every = self.cos("board", "--all", env=env)
        self.assertEqual((every.returncode, every.stdout.splitlines()),
                         (1, [f"== cos-x ({self.ledger})", *section]))
        self.assertEqual(self.calls(), "", "no Rex or gh call")

    def test_live_reads_github_and_rex_and_writes_nothing(self):
        self.fixture()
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
        self.assertIn(f"  f [#6 PR 6]({URL.format(6)}) merged", lines, "ended tasks still come from wakes.db")
        calls = self.calls().splitlines()
        self.assertEqual([c.split(" -f query=")[0][:12] for c in calls if c.startswith("api graphql")], ["api graphql "])
        self.assertIn("rex-agents status --all", calls)
        self.assertEqual(self.files(), before, "nothing written")
        # --delta reads GitHub too: a second read with nothing changed leaves out all but needs the human.
        self.delta("c-1", "--live")
        since = self.since("c-1")
        again = self.delta("c-1", "--live").stdout.splitlines()
        self.assertEqual((again[:2], again[-1]), (lines[:2], f"8 tasks and 0 requests unchanged since {since}"))
        self.assertEqual(again[2:-1], lines[lines.index("needs the human:"):lines.index("quiet:")])
        why = self.unreadable()
        down = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((down.returncode, down.stderr), (1, why))
        self.assertEqual(down.stdout.splitlines()[0], "live: PRs from GitHub, read now")
        self.assertNotIn(" merged", down.stdout)

    def test_live_derives_each_pr_from_its_docs_last_read_and_no_checks_wait(self):
        # PR 1 waited an hour with no checks at its head, then read closed at another: open at that head again, it is
        # ready, as cos serve's loop derives it from the same last read, wait and clock (wakes.observed: derive of
        # prstate.object_prior(doc)).
        self.fixture()
        bare = dict(node(1), commits={"nodes": [{"commit": {"committedDate": iso(3600), "statusCheckRollup": None}}]})
        closed, wait = dict(last(1, state="CLOSED"), sha="9" * 40), {"sha": "1" * 40, "no_checks_since": iso(3600)}
        seed(self.tmp / "state", {("PR", URL.format(1)): {"last": closed, "no_checks": wait}})
        (self.tmp / "graphql.json").write_text(json.dumps({"data": {f"p{i}": {"pullRequest": bare if n == 1 else node(n)}
                                                                    for i, n in enumerate((1, 2, 5, 7))}}))
        got = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        derived = prstate.derive(prstate.github_facts(bare), prstate.prior(closed, wait), time.time())
        self.assertEqual((derived["ready"], derived["next"]), (True, "human merges"))
        self.assertIn(f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=NONE review=APPROVED threads=0 "
                      "worker=working next: human merges", got.stdout.splitlines())

    def test_live_counts_the_accounts_a_bots_rule_names_as_bots(self):
        # PR 1 is under a rule that names the account its four rounds came from, PR 2 is not.
        self.fixture()
        opened = [{"id": f"T{h}", "isResolved": h < 4, "comments": {"nodes": [
            {"author": {"__typename": "User", "login": "Scan-Bot"}, "body": "x", "createdAt": iso(900 - h),
             "originalCommit": {"oid": f"h{h}"}}]}} for h in range(1, 5)]
        seed(self.tmp / "state", {("Rules", "rules"): {"o/r#1": {"bots": {"value": "scan-bot", "expires": None}}}})
        (self.tmp / "graphql.json").write_text(json.dumps({"data": {
            f"p{i}": {"pullRequest": dict(node(n), reviewThreads={"nodes": opened if n < 3 else []})}
            for i, n in enumerate((1, 2, 5, 7))}}))
        lines = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)}).stdout.splitlines()
        self.assertEqual([line.split(" next: ")[1] for n in (1, 2) for line in lines if f"[#{n} " in line],
                         ["4 bot review rounds, lead not woken", "lead fixing review-threads"])

    def test_live_keeps_a_merged_last_read_over_a_later_one_that_is_not_and_a_closed_one_reopens(self):
        # The loop read b's PR merged an hour ago, then GitHub reads it open: a merged PR never reopens, so that open
        # read was taken before the merge, and the board shows the merged read, as wakes.observe keeps it. a's read
        # closed, then open: it reopened, and shows open.
        self.fixture()
        merged, closed = last(2, read_s=3600, state="MERGED"), last(1, read_s=3600, state="CLOSED")
        seed(self.tmp / "state", {("PR", URL.format(1)): {"last": closed}, ("PR", URL.format(2)): {"last": merged}})
        (self.tmp / "graphql.json").write_text(json.dumps({"data": {f"p{i}": {"pullRequest": node(n)}
                                                                    for i, n in enumerate((1, 2, 5, 7))}}))
        got = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        lines = got.stdout.splitlines()
        self.assertIn(f"  b b2 active [#2 PR 2]({URL.format(2)}) ci=SUCCESS review=APPROVED threads=0 "
                      "worker=idle next: close", lines)
        self.assertIn(f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=SUCCESS review=APPROVED threads=0 "
                      "worker=working next: human merges", lines)

    def test_live_keeps_a_lifecycle_only_merged_last_read_over_a_later_one_that_is_not(self):
        # e's PR doc holds an earlier build's merged read, its lifecycle alone (no sha), then GitHub reads it open:
        # the merged read stays, as wakes.observe keeps it, so e's gone lead is closed, not resumed.
        self.fixture()
        seed(self.tmp / "state", {("PR", URL.format(5)): {"last": {"url": URL.format(5), "state": "MERGED",
                                                                   "read_at": iso(3600), "full": False}}})
        (self.tmp / "graphql.json").write_text(json.dumps({"data": {f"p{i}": {"pullRequest": node(n)}
                                                                    for i, n in enumerate((1, 2, 5, 7))}}))
        got = self.cos("board", "--live", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        self.assertIn(f"  e - active {URL.format(5)} (merged) worker=gone (no rex pane) next: close",
                      got.stdout.splitlines())

    def delta(self, conv, *args, ledger=None):
        """cos board --delta from conversation conv's shell."""
        return self.cos("board", "--delta", *args,
                        env={"LEDGER_DIR": str(ledger or self.ledger), "CLAUDE_CODE_SESSION_ID": conv})

    def plain(self, ledger=None):
        return self.cos("board", env={"LEDGER_DIR": str(ledger or self.ledger)}).stdout.splitlines()

    def cursor(self, conv, ledger=None):
        """Where conv's --delta reads of ledger keep their cursor."""
        key = hashlib.sha256(f"claude-code:{conv}".encode()).hexdigest()[:16]
        return (ledger or self.ledger) / "board-cursor" / f"{key}.json"

    def since(self, conv, ledger=None):
        """The count line's time: conv's last --delta read of ledger, from its cursor."""
        return time.strftime("%H:%MZ", time.gmtime(json.loads(self.cursor(conv, ledger).read_text())["at"]))

    def test_delta_prints_needs_the_human_and_the_rows_that_changed_since_the_conversations_last_read(self):
        self.fixture()
        fix = self.run_ledger("request", "--", "Fix the login page")["task"]
        self.run_ledger("set", "a", f"request={fix}")
        self.run_ledger("request", "--", "Write the docs")
        # A conversation's first read is the whole board.
        board = self.plain()
        first = self.delta("c-1")
        self.assertEqual((first.returncode, first.stdout.splitlines(), first.stderr), (0, board, ""))
        # Nothing changed: the header lines, needs the human in full, then how many rows it left out.
        needs, since = board[:board.index("leads stuck:")], self.since("c-1")
        second = self.delta("c-1")
        self.assertEqual((second.returncode, second.stderr), (0, ""))
        self.assertEqual(second.stdout.splitlines(), needs + [f"8 tasks and 2 requests unchanged since {since}"])
        # a's PR got a review thread and a request came in: only those rows, each under its group or owner.
        seed(self.tmp / "state", {("PR", URL.format(1)): {"last": last(1, read_s=120, ci="FAILURE",
                                                                        review="REVIEW_REQUIRED", threads=("t-1",))}})
        new = self.run_ledger("request", "--", "Rename the flag")["task"]
        board, since = self.plain(), self.since("c-1")
        third = self.delta("c-1")
        self.assertEqual(third.stdout.splitlines(), board[:board.index("leads stuck:")] + [
            "leads working:",
            f"  a b1 active [#1 PR 1]({URL.format(1)}) ci=FAILURE review=REVIEW_REQUIRED threads=1 worker=working "
            "next: lead fixing ci-failed+review-threads",
            "requests:", "  chief:", f"    {new} pending Rename the flag",
            f"7 tasks and 2 requests unchanged since {since}"])

    def test_delta_prints_an_ended_pr_once_and_no_other_conversations_cursor_hides_a_row(self):
        self.fixture()
        self.delta("c-1")
        # m's PR merged and its task is done: it leaves leads working for the ended PRs, at the next read only.
        seed(self.tmp / "state", {("PR", URL.format(7)): {"last": last(7, state="MERGED")}})
        self.run_ledger("set", "m", "state=done")
        board, since = self.plain(), self.since("c-1")
        needs = board[:board.index("leads stuck:")]
        self.assertEqual(self.delta("c-1").stdout.splitlines(), needs + [
            "merged or closed in the last 24h:", f"  m [#7 PR 7]({URL.format(7)}) merged",
            f"7 tasks and 0 requests unchanged since {since}"])
        # Another conversation's first read is the whole board, and leaves c-1's cursor as it was.
        self.assertEqual(self.delta("c-2").stdout.splitlines(), board)
        since = self.since("c-1")
        self.assertEqual(self.delta("c-1").stdout.splitlines(),
                         needs + [f"8 tasks and 0 requests unchanged since {since}"])

    def test_delta_names_once_what_is_no_longer_open(self):
        self.fixture()
        docs = self.run_ledger("request", "--", "Write the docs")["task"]
        self.run_ledger("request", "--", "Rename the flag")
        self.delta("c-1")
        # d (no PR) and the docs request are done, and m's PR merged: d and the docs leave the board, named once; m
        # prints under the ended PRs instead.
        for task in ("d", docs, "m"):
            self.run_ledger("set", task, "state=done")
        seed(self.tmp / "state", {("PR", URL.format(7)): {"last": last(7, state="MERGED")}})
        board, since = self.plain(), self.since("c-1")
        needs = board[:board.index("leads stuck:")]
        self.assertEqual(self.delta("c-1").stdout.splitlines(), needs + [
            "merged or closed in the last 24h:", f"  m [#7 PR 7]({URL.format(7)}) merged",
            f"no longer open: d, {docs}", f"6 tasks and 1 request unchanged since {since}"])
        since = self.since("c-1")
        self.assertEqual(self.delta("c-1").stdout.splitlines(),
                         needs + [f"7 tasks and 1 request unchanged since {since}"])
        # A day on, f's merge leaves the board: its line said so when it ended, so it is not named again.
        seed(self.tmp / "state", {("PR", URL.format(6)): {"last": dict(last(6, state="MERGED"),
                                                                       read_at=iso(prstate.SINCE_S + 60))}})
        since = self.since("c-1")
        self.assertEqual(self.delta("c-1").stdout.splitlines(),
                         needs + [f"6 tasks and 1 request unchanged since {since}"])

    def test_delta_prints_a_row_whose_branch_or_title_changed_only_in_a_number_and_unit(self):
        # A row compares as printed: a branch or title that changed only in a 10m or a 30d prints.
        self.fixture()
        self.run_ledger("set", "d", "branch=cache/10m")
        logs = self.run_ledger("request", "--", "Keep logs 30d")["task"]
        self.delta("c-1")
        self.run_ledger("set", "d", "branch=cache/20m")
        self.run_ledger("set", logs, "title=Keep logs 7d")
        board, since = self.plain(), self.since("c-1")
        self.assertEqual(self.delta("c-1").stdout.splitlines(), board[:board.index("leads stuck:")] + [
            "quiet:", "  d cache/20m active no PR worker=gone (no rex pane) next: resume",
            "requests:", "  chief:", f"    {logs} pending Keep logs 7d",
            f"7 tasks and 0 requests unchanged since {since}"])

    def test_delta_keeps_no_cursor_for_output_no_one_read_and_takes_one_it_cannot_read_for_none(self):
        self.fixture()
        # Its stdout a pipe whose reader is gone: no cursor, so the next read prints the whole board.
        r, w = os.pipe()
        os.close(r)
        try:
            self.cos("board", "--delta", env={"LEDGER_DIR": str(self.ledger), "CLAUDE_CODE_SESSION_ID": "c-1"},
                     stdout=w)
        finally:
            os.close(w)
        self.assertFalse(self.cursor("c-1").parent.exists())
        # A cursor whose time it cannot print is none: the whole board, then a cursor the next read uses.
        self.cursor("c-1").parent.mkdir()
        self.cursor("c-1").write_text('{"at": 1e308, "lines": {}}')
        got = self.delta("c-1")
        self.assertEqual((got.returncode, got.stdout.splitlines(), got.stderr), (0, self.plain(), ""))
        since = self.since("c-1")
        self.assertEqual(self.delta("c-1").stdout.splitlines()[-1], f"8 tasks and 0 requests unchanged since {since}")
        # Nor is one whose lines are not text keyed by text.
        self.cursor("c-1").write_text('{"at": 1, "lines": [[1, "old"]]}')
        self.assertEqual(self.delta("c-1").stdout.splitlines(), self.plain())

    def test_delta_prints_again_the_rows_a_read_could_not_reach(self):
        self.fixture()
        self.run_ledger("request", "--", "Write the docs")
        self.delta("c-1")
        # Rex does not answer: the requests (unchanged), the count, and no task kept.
        workers = (self.tmp / "workers.json").read_text()
        (self.tmp / "workers.json").unlink()
        since = self.since("c-1")
        down = self.delta("c-1")
        self.assertEqual((down.returncode, down.stdout.splitlines()),
                         (1, [f"0 tasks and 1 request unchanged since {since}"]))
        # d ends while Rex is down: the read after it still names d, and prints every open task's row again (f's
        # ended PR, which the first read showed, stays left out).
        self.run_ledger("set", "d", "state=done")
        (self.tmp / "workers.json").write_text(workers)
        board, since = self.plain(), self.since("c-1")
        self.assertEqual(self.delta("c-1").stdout.splitlines(),
                         board[:board.index("merged or closed in the last 24h:")] + [
                             "no longer open: d", f"1 task and 1 request unchanged since {since}"])

    def test_delta_keeps_a_cursor_per_ledger_and_prints_the_whole_board_when_it_keeps_none(self):
        self.fixture()
        other = self.make("cos-y", [("z", {})])
        # No conversation in the shell: the whole board, one line on why, and no cursor.
        none = self.cos("board", "--delta", env={"LEDGER_DIR": str(self.ledger)})
        self.assertEqual((none.returncode, none.stdout.splitlines()), (0, self.plain()))
        why = ("cos board: --delta: no single conversation id in this shell (CODEX_THREAD_ID, CLAUDE_CODE_SESSION_ID, "
               "ANTIGRAVITY_CONVERSATION_ID): the full board, and no cursor written\n")
        self.assertEqual(none.stderr, why)
        self.assertFalse((self.ledger / "board-cursor").exists())
        # A session that inherited another harness's id names no one conversation: the same.
        two = self.cos("board", "--delta", env={"LEDGER_DIR": str(self.ledger), "CLAUDE_CODE_SESSION_ID": "c-1",
                                                "CODEX_THREAD_ID": "t-1"})
        self.assertEqual((two.returncode, two.stdout.splitlines(), two.stderr), (0, self.plain(), why))
        self.assertFalse((self.ledger / "board-cursor").exists())
        # --all: a cursor in each ledger, each section with its own count.
        self.delta("c-1", "--all")
        since = self.since("c-1"), self.since("c-1", other)
        got = self.delta("c-1", "--all")
        self.assertEqual(got.returncode, 0, got.stderr)
        x, y = got.stdout.split("== cos-y")
        self.assertEqual(x.splitlines()[-2], f"8 tasks and 0 requests unchanged since {since[0]}")
        self.assertEqual(y.splitlines()[1:], ["wakes: oldest PR read never", "inbox: empty",
                                              f"1 task and 0 requests unchanged since {since[1]}"])
        # A cursor it cannot write: the board still prints, with one line on why.
        broken = self.make("cos-w", [("w", {})])
        (broken / "board-cursor").write_text("")
        got = self.delta("c-1", ledger=broken)
        self.assertEqual((got.returncode, got.stdout.splitlines()), (0, self.plain(broken)))
        self.assertRegex(got.stderr, r"\Acos board: --delta cursor not written: [^\n]*board-cursor[^\n]*\n\Z")
        # One it cannot put in place (a folder where the cursor goes): the same, and no temp file left behind.
        blocked = self.make("cos-v", [("v", {})])
        cursor = self.cursor("c-1", blocked)
        cursor.mkdir(parents=True)
        got = self.delta("c-1", ledger=blocked)
        self.assertEqual((got.returncode, got.stdout.splitlines()), (0, self.plain(blocked)))
        self.assertRegex(got.stderr, r"\Acos board: --delta cursor not written: [^\n]*\n\Z")
        self.assertEqual(list(cursor.parent.iterdir()), [cursor])

    def test_bad_usage_and_no_ledger_dir(self):
        for args in (("board", "--now"), ("board", "--all", "--all"), ("board", "x")):
            got = self.cos(*args, env={"LEDGER_DIR": str(self.ledger)})
            self.assertEqual((got.returncode, got.stderr), (2, "usage: cos board [--live] [--all] [--delta]\n"), args)
        got = self.cos("board", cwd=self.tmp)
        self.assertEqual((got.returncode, got.stderr), (
            2, f"cos board: LEDGER_DIR is not set and not exactly one ledger's chief works in this repo; set it to "
               f"one in {self.tmp / 'state'} (cos-x), or pass --all\n"))
        self.assertFalse(self.db.exists(), "refused before wakes.db is read")

    def chief_in(self, ledger, name):
        """A git repo named name whose chief.json in ledger records it as its chief's cwd, by its resolved path."""
        repo = self.tmp / name
        (repo / "sub").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (ledger / "chief.json").write_text(json.dumps({"cwd": str(repo.resolve())}))
        return repo

    def test_without_ledger_dir_a_read_takes_the_ledger_whose_chief_works_in_this_repo(self):
        self.fixture()
        a, b = self.make("cos-a", [("ta", {})]), self.make("cos-b", [("tb", {})])
        self.chief_in(a, "a")
        self.chief_in(b, "b")
        # b's subfolder, spelled through a link and the temp dir as mkdtemp names it, not as chief.json records it.
        (self.tmp / "link").symlink_to(self.tmp / "b")
        here = self.tmp / "link" / "sub"
        for args in (("board",), ("board", "--live")):
            got = self.cos(*args, cwd=here)
            self.assertEqual((got.returncode, got.stderr), (0, ""), args)
            self.assertIn("  tb - active no PR", got.stdout, args)
            self.assertNotIn("ta - ", got.stdout, args)
        self.assertIn("  ta - active no PR", self.cos("board", cwd=self.tmp / "a").stdout)
        # LEDGER_DIR still decides when set, whatever folder the board runs in.
        got = self.cos("board", cwd=here, env={"LEDGER_DIR": str(a)})
        self.assertIn("  ta - active no PR", got.stdout)
        self.assertNotIn("tb - ", got.stdout)
        # ... and lists no other ledger: a state root it may search but not list still reads LEDGER_DIR's.
        (self.tmp / "state").chmod(0o311)
        self.addCleanup((self.tmp / "state").chmod, 0o755)
        got = self.cos("board", cwd=here, env={"LEDGER_DIR": str(a)})
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn("  ta - active no PR", got.stdout)

    def test_without_ledger_dir_no_one_ledger_and_delta_are_refused(self):
        a, b = self.make("cos-a", [("ta", {})]), self.make("cos-b", [("tb", {})])
        self.chief_in(a, "a")
        self.chief_in(b, "b")
        (self.tmp / "nowhere").mkdir()
        two = self.make("cos-b.codex", [("tc", {})])
        (two / "chief.json").write_text((b / "chief.json").read_text())
        refusal = (f"cos board: LEDGER_DIR is not set and {{}}; set it to one in {self.tmp / 'state'} "
                   f"(cos-a, cos-b, cos-b.codex, cos-x), or pass --all\n")
        none = "not exactly one ledger's chief works in this repo"
        for cwd, env, why in ((self.tmp / "nowhere", {}, none), (self.tmp / "b", {}, none),
                              (self.tmp / "a", {"CLAUDE_CODE_SESSION_ID": "c-1"}, "--delta writes its cursor there")):
            args = ("board", "--delta") if "--delta" in why else ("board",)
            got = self.cos(*args, cwd=cwd, env=env)
            self.assertEqual((got.returncode, got.stdout, got.stderr), (2, "", refusal.format(why)), cwd)
        # With no conversation id --delta would write no cursor, and still refuses: only LEDGER_DIR names its ledger.
        got = self.cos("board", "--delta", cwd=self.tmp / "a")
        self.assertEqual((got.returncode, got.stdout, got.stderr),
                         (2, "", refusal.format("--delta writes its cursor there")))
        self.assertEqual(list(self.tmp.glob("state/*/board-cursor")), [])
        self.assertFalse(self.db.exists(), "refused before wakes.db is read")
        # Two repos whose git directories share one folder are two repos.
        self.fixture()
        meta = self.tmp / "meta"
        meta.mkdir()
        for name in ("c", "d"):
            subprocess.run(["git", "init", "-q", f"--separate-git-dir={meta / name}.git", str(self.tmp / name)],
                           check=True)
        c = self.make("cos-c", [("tsep", {})])
        (c / "chief.json").write_text(json.dumps({"cwd": str((self.tmp / "c").resolve())}))
        self.assertIn("  tsep - active no PR", self.cos("board", cwd=self.tmp / "c").stdout)
        got = self.cos("board", cwd=self.tmp / "d")
        self.assertEqual((got.returncode, got.stdout), (2, ""))
        self.assertIn("not exactly one ledger's chief works in this repo", got.stderr)


if __name__ == "__main__":
    unittest.main()
