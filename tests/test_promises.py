"""`cos promises` (cos/bin/promises.py): a held promise, a ledger request with a `when`, fires once its terms hold, as
one inbox item for the driver and a ring to the ledger's live chief; a blocked task's wait_for fires the same way. The
ledger is the real one on temp ledgers; Reason, the chief's session registry and Restate's ingress are faked, and the
clock, the load average and the queue are patched."""
import calendar
import fcntl
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "cos" / "bin"))
import board  # noqa: E402
import effects  # noqa: E402
import identities  # noqa: E402
import ingress  # noqa: E402
import promises  # noqa: E402
import review_queue  # noqa: E402

PR = "https://github.com/o/r/pull/7"
AT_1500 = calendar.timegm((2026, 12, 3, 15, 0, 0))


class Restate(BaseHTTPRequestHandler):
    """restate-server's ingress: PR.get answers the PR's state from prs ({} for one never read), HTTP 500 for one in
    fail."""

    def do_POST(self):
        self.rfile.read(int(self.headers.get("content-length") or 0))
        url = unquote(self.path)[len("/restate/call/PR/"):-len("/get")]
        status, data = (500, b"boom") if url in self.server.fail else \
            (200, json.dumps(self.server.prs.get(url, {})).encode())
        self.send_response(status)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def stub(folder, name, body):
    path = Path(folder) / name
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


class Promises(unittest.TestCase):
    def setUp(self):
        t = self.tmp = Path(tempfile.mkdtemp(prefix="cos promises ")).resolve()
        self.addCleanup(shutil.rmtree, t)
        self.bin = t / "bin"
        self.bin.mkdir()
        stub(self.bin, "ledger", f"PYTHONPATH={shlex.quote(str(ROOT))} exec {shlex.quote(sys.executable)} -c "
                                 f"'import sys; from cos.ledger.cli import main; sys.exit(main())' \"$@\"")
        # who answers per conversation (who-<native id>); send logs "<address> <text>".
        stub(self.bin, "reason-network", f'case $1 in who) f={shlex.quote(str(t))}/who-$CLAUDE_CODE_SESSION_ID; '
                                         f'[ -e "$f" ] && cat "$f" || echo \'{{"person":"me","sessions":[]}}\' ;; '
                                         f'send) shift; echo "$*" >>{shlex.quote(str(t))}/sent ;; esac')
        self.restate = ThreadingHTTPServer(("127.0.0.1", 0), Restate)
        self.restate.prs, self.restate.fail = {}, set()
        threading.Thread(target=self.restate.serve_forever, daemon=True).start()
        self.addCleanup(self.restate.server_close)
        self.addCleanup(self.restate.shutdown)
        self.state = t / "state"
        self.env = {"COS_STATE": str(self.state), "PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(t / "home"),
                    "XDG_STATE_HOME": str(t / "xdg"), "REASON_NETWORK": str(self.bin / "reason-network"),
                    "COS_RESTATE_INGRESS": f"http://127.0.0.1:{self.restate.server_port}",
                    "COS_RESTATE_ADMIN": "http://127.0.0.1:9"}
        env = mock.patch.dict(os.environ, self.env)
        env.start()
        self.addCleanup(env.stop)
        for k in ("LEDGER_DIR", "LEDGER_AS", "COS_ROLE", "CLAUDECODE",
                  *(h["env"] for h in identities.HARNESSES.values())):
            os.environ.pop(k, None)
        self.t, self.load, self.queue = AT_1500 - 3600, 1.0, []
        for p in (mock.patch.object(promises, "now", lambda: self.t),
                  mock.patch.object(promises.os, "getloadavg", lambda: (self.load, 0.0, 0.0)),
                  mock.patch.object(effects, "REASON", str(self.bin / "reason-network")),
                  mock.patch.object(board, "read", lambda: {}),
                  mock.patch.object(review_queue, "queue", lambda *a, **kw: (self.queue, [], [], {}))):
            p.start()
            self.addCleanup(p.stop)
        self.x = self.ledger("cos-x")

    def ledger(self, name):
        where = self.state / name
        where.mkdir(parents=True)
        (where / "events.jsonl").write_text("")
        (where / "chief.json").write_text(json.dumps({"cwd": str(self.tmp), "procs": []}))
        return where

    def l(self, *args, ledger=None):
        got = subprocess.run(["ledger", *args], capture_output=True, text=True,
                             env=dict(os.environ, LEDGER_DIR=str(ledger or self.x), LEDGER_AS="driver"))
        self.assertEqual(got.returncode, 0, got.stderr)
        return got.stdout

    def promise(self, text, terms, ledger=None):
        return json.loads(self.l("request", "--promise", "--when", terms, "--json", "--", text, ledger=ledger))["task"]

    def chief(self, conv="conv-chief", address="me/cos-x-2@m"):
        """A live chief on cos-x: this test's own process, whose session registry names conv, at address."""
        pid, config = os.getpid(), self.tmp / "claude"
        start = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                               env=dict(os.environ, TZ="UTC", LC_ALL="C")).stdout.strip()
        (config / "sessions").mkdir(parents=True, exist_ok=True)
        (config / "sessions" / f"{pid}.json").write_text(json.dumps(
            {"pid": pid, "sessionId": conv, "startedAt": int(time.time() * 1000)}))
        rec = json.loads((self.x / "chief.json").read_text())
        (self.x / "chief.json").write_text(json.dumps(
            dict(rec, procs=[{"pid": pid, "start": start, "config": str(config)}], conv=conv)))
        (self.tmp / f"who-{conv}").write_text(json.dumps({"person": "me", "sessions": [
            {"is_me": True, "status": "online", "address": address, "since": 1}]}))

    def sweep(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = promises.main(list(args))
        self.assertEqual(code, 0)
        return out.getvalue()

    def fired(self, task, ledger=None):
        """The items cos filed on task, open or not, as (n, to, from, key, text)."""
        shown = json.loads(self.l("show", task, "--json", ledger=ledger))
        return [(e["seq"], e["to"], e["actor"], e.get("key"), e["text"]) for e in shown["history"]
                if e["kind"] == "ask" and e["actor"] == "cos"]

    def sends(self):
        sent = self.tmp / "sent"
        return sent.read_text().splitlines() if sent.exists() else []

    def board(self):
        return effects.read_board(dict(os.environ, LEDGER_DIR=str(self.x)))

    def stale(self, board):
        """The pass reads board, as one that read it before the changes since."""
        return mock.patch.object(effects, "read_board", lambda env=None: board)

    def status(self, rid):
        r = next(r for r in json.loads(self.l("board", "--all", "--json"))["requests"] if r["id"] == rid)
        return r["status"], r["owner"]

    def test_a_promise_on_a_task_fires_once_when_the_task_ends(self):
        self.chief()
        self.l("new", "build", "Build it", "--lead", "ana")
        rid = self.promise("Write the docs once build lands", "build")
        self.assertEqual(self.status(rid), ("held", ["cos"]))
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired(rid), self.sends()), ([], []))
        self.l("set", "build", "state=active")
        self.l("set", "build", "state=done")
        first = self.sweep("--auto")
        self.assertEqual(self.sweep("--auto"), "", "a fired promise is held no more")
        [(n, to, actor, key, text)] = self.fired(rid)
        self.assertEqual((to, actor, key, text),
                         ("driver", "cos", f"fired:{rid}",
                          f"FIRED {rid}: Write the docs once build lands (when build)"))
        self.assertEqual(first, f"cos-x/{rid}: build holds (done); fired: filed #{n} in cos-x; rang its chief\n")
        self.assertEqual(self.sends(), [f"me/cos-x-2@m FIRED {rid}: Write the docs once build lands (when build) "
                                        f"(inbox #{n})"])
        self.assertEqual(self.status(rid), ("waiting", ["driver"]))
        # The item is the once-record: answered, the request goes back to the chief and never fires again.
        self.l("answer", str(n), "started cos-docs")
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((len(self.fired(rid)), len(self.sends()), self.status(rid)), (1, 1, ("pending", ["chief"])))

    def test_a_pass_that_read_the_board_before_another_fired_files_and_rings_nothing(self):
        self.chief()
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Write the docs", "build")
        before = effects.read_board(dict(os.environ, LEDGER_DIR=str(self.x)))
        self.assertIn("fired: ", self.sweep("--auto"))
        with mock.patch.object(effects, "read_board", lambda env=None: before):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((len(self.fired(rid)), len(self.sends())), (1, 1))

    def test_a_promise_on_a_time_fires_at_that_time_and_not_before(self):
        self.chief()
        rid = self.promise("Check back on the release", "2026-12-03T15:00Z")
        self.t = AT_1500 - 1
        self.sweep("--auto")
        self.assertEqual(self.fired(rid), [])
        self.t = AT_1500
        self.assertIn("2026-12-03T15:00Z holds (passed); fired: filed #", self.sweep("--auto"))
        self.assertEqual(len(self.fired(rid)), 1)

    def test_with_no_live_chief_it_waits_as_an_open_inbox_item_and_is_not_fired_again(self):
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Rerun when build ends", "build")
        out = self.sweep("--auto")
        [(n, *_)] = self.fired(rid)
        self.assertIn(f"fired: filed #{n} in cos-x; no live chief reached, so it waits in cos-x's inbox", out)
        inbox = json.loads(self.l("inbox", "--json"))
        self.assertEqual([(i["n"], i["task"], i["to"], i["status"]) for i in inbox], [(n, rid, "driver", "open")])
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((len(self.fired(rid)), self.sends()), (1, []))

    def test_a_chief_restart_between_filing_and_firing_loses_nothing(self):
        # Each pass is its own `cos promises --auto` process: nothing of a promise lives outside the ledger.
        def cos_promises():
            code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); from cos import cli; "
                    f"sys.exit(cli.main(['promises', '--auto']))")
            got = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=dict(os.environ))
            self.assertEqual((got.returncode, got.stderr), (0, ""))
            return got.stdout
        self.chief("conv-before", "me/cos-x@m")
        self.l("new", "build", "Build it", "--lead", "ana")
        rid = self.promise("Ship it after build", "build")
        self.assertEqual(cos_promises(), "")
        self.chief("conv-after", "me/cos-x-2@m")
        self.l("set", "build", "state=dropped")
        self.assertIn("rang its chief", cos_promises())
        [(n, *_)] = self.fired(rid)
        self.assertEqual(self.sends(), [f"me/cos-x-2@m FIRED {rid}: Ship it after build (when build) (inbox #{n})"])

    def test_a_pr_term_fires_once_its_pr_object_reads_it_merged_or_closed(self):
        self.chief()
        merged = self.promise("Start the follow-up", PR)
        closed = self.promise("Drop the follow-up", "https://github.com/O/R/pull/8")
        self.sweep("--auto")
        self.restate.prs[PR] = {"last": {"state": "OPEN"}}
        self.restate.fail.add("https://github.com/o/r/pull/8")
        out = self.sweep("--auto")
        self.assertEqual((self.fired(merged), self.fired(closed)), ([], []))
        self.assertRegex(out, rf"\Acos-x/{closed}: https://github.com/o/r/pull/8 unread "
                              r"\(restate: [^\n]*HTTP 500[^\n]*\); waits\n\Z",
                         "a term that cannot be read does not hold, and its line says why; the ledger keeps its key")
        self.restate.prs[PR] = {"last": {"state": "MERGED"}}
        self.restate.fail.clear()
        self.restate.prs["https://github.com/o/r/pull/8"] = {"last": {"state": "CLOSED"}}
        out = self.sweep("--auto")
        self.assertIn(f"cos-x/{merged}: {PR} holds (merged); fired: ", out)
        self.assertEqual((len(self.fired(merged)), len(self.fired(closed))), (1, 1))

    def test_a_pr_with_no_pr_object_is_unread_and_says_to_watch_it(self):
        # No lead pushed it and no one ran cos watch, or its object was pruned: PR.get reads no state.
        self.chief()
        rid = self.promise("Release once it merges", PR)
        self.assertEqual(self.sweep("--auto"),
                         f"cos-x/{rid}: {PR} unread (no PR object: run cos watch {PR} so cos reads it); waits\n")
        self.restate.prs[PR] = {"subscribers": []}
        self.assertIn("unread (no PR object: run cos watch", self.sweep("--auto"))
        self.assertEqual(self.fired(rid), [])

    def test_queue_leads_and_load_terms_fire_on_their_condition(self):
        self.chief()
        q = self.promise("Start the guard lead", "queue<3")
        leads = self.promise("Start the reflow lead", "leads<2")
        # A request with a lead is no lead's task, as the pass and the ledger's write both count.
        self.l("set", leads, "lead=sam")
        load = self.promise("Rerun the flaky check", "load<4")
        self.l("new", "a", "A", "--lead", "ana")
        self.l("new", "b", "B", "--lead", "bo")
        self.l("new", "c", "C")
        self.queue = [{"kind": k} for k in ("ready", "stalled", "ready", "ask", "prompt")]
        self.load = 4.0
        out = self.sweep()
        self.assertEqual(out, f"cos-x/{q}: queue<3 waits (3 wait on the human); waits\n"
                              f"cos-x/{leads}: leads<2 waits (2 open with a lead); waits\n"
                              f"cos-x/{load}: load<4 waits (load 4.0); waits\n")
        self.sweep("--auto")
        self.assertEqual([self.fired(r) for r in (q, leads, load)], [[], [], []])
        self.queue = self.queue[1:]
        self.l("set", "b", "state=dropped")
        self.load = 3.9
        out = self.sweep("--auto")
        self.assertIn(f"cos-x/{q}: queue<3 holds (2 wait on the human); fired: ", out)
        self.assertIn(f"cos-x/{leads}: leads<2 holds (1 open with a lead); fired: ", out)
        self.assertIn(f"cos-x/{load}: load<4 holds (load 3.9); fired: ", out)
        self.assertEqual([len(self.fired(r)) for r in (q, leads, load)], [1, 1, 1])

    def test_every_term_must_hold(self):
        self.chief()
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Ship it", "build load<4")
        self.load = 9.0
        self.assertEqual(self.sweep(), f"cos-x/{rid}: build holds (dropped), load<4 waits (load 9.0); waits\n")
        self.sweep("--auto")
        self.assertEqual(self.fired(rid), [])
        self.load = 1.0
        self.sweep("--auto")
        self.assertEqual(len(self.fired(rid)), 1)

    def test_a_task_in_another_ledger_fires_once_it_ends_there(self):
        self.chief()
        # A second harness's chief has a dotted ledger name.
        y = self.ledger("cos-y.codex")
        self.l("new", "qa", "QA teammate", ledger=y)
        rid = self.promise("Check the tested revision", "cos-y.codex/qa")
        # Filing needs the ledger and its task here; a ledger removed since reads unread.
        z = self.ledger("cos-z")
        self.l("new", "qa", "QA teammate", ledger=z)
        gone = self.promise("Never here", "cos-z/qa")
        shutil.rmtree(z)
        out = self.sweep("--auto")
        self.assertEqual(out, f"cos-x/{gone}: cos-z/qa unread (no ledger cos-z here); waits\n")
        self.l("set", "qa", "state=active", ledger=y)
        self.l("set", "qa", "state=done", ledger=y)
        self.assertIn(f"cos-x/{rid}: cos-y.codex/qa holds (done); fired: ", self.sweep("--auto"))
        self.assertEqual((len(self.fired(rid)), self.fired(gone)), (1, []))

    def test_a_blocked_tasks_wait_for_fires_once_its_task_ends(self):
        self.chief()
        self.l("new", "dep", "Dep", "--lead", "ana")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "dep", "state=active")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=dep")
        self.assertEqual(self.sweep(), "cos-x/next: wait_for=dep waits (active); waits\n")
        self.assertEqual(self.sweep("--auto"), "")
        self.l("set", "dep", "state=done")
        self.assertEqual(self.sweep(), "cos-x/next: wait_for=dep holds (done); would fire\n")
        first = self.sweep("--auto")
        self.sweep("--auto")
        [(n, to, actor, key, text)] = self.fired("next")
        self.assertEqual((to, actor, key, text), ("driver", "cos", "fired:next",
                                                  "FIRED next: dep is done; set next active, clear wait_for and tell "
                                                  "its lead."))
        self.assertEqual(first, f"cos-x/next: wait_for=dep holds (done); fired: filed #{n} in cos-x; rang its chief\n")
        self.assertEqual(self.sends(), [f"me/cos-x-2@m {text} (inbox #{n})"])
        self.assertEqual(self.sweep(), "cos-x/next: wait_for=dep holds (done); fired already\n",
                         "a fired wait_for is the chief's now")

    def test_a_wait_for_on_a_task_not_blocked_never_fires(self):
        self.chief()
        self.l("new", "dep", "Dep", "--lead", "ana")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=dep")
        blocked = effects.read_board(dict(os.environ, LEDGER_DIR=str(self.x)))
        # Unblocked by hand with wait_for left behind: stale, as cos board reads it.
        self.l("set", "next", "state=active")
        self.l("set", "dep", "state=dropped")
        self.assertEqual((self.sweep(), self.sweep("--auto")), ("", ""))
        # A pass that read the board while it was blocked files nothing once it is not.
        with mock.patch.object(effects, "read_board", lambda env=None: blocked):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired("next"), self.sends()), ([], []))

    def test_a_wait_for_between_two_long_task_names_fires_under_a_key_the_ledger_takes(self):
        self.chief()
        dep, task = "d" * 63, "t" * 63
        self.l("new", dep, "Dep")
        self.l("new", task, "Task", "--lead", "bo")
        self.l("set", task, "state=active")
        self.l("set", task, "state=blocked", f"wait_for={dep}")
        self.l("set", dep, "state=dropped")
        self.assertIn("; fired: filed #", self.sweep("--auto"))
        [(_, _, _, key, _)] = self.fired(task)
        self.assertEqual(key, f"fired:{task}")
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual(len(self.fired(task)), 1)

    def test_a_dropped_wait_for_asks_the_chief_whether_the_task_still_applies(self):
        self.chief()
        self.l("new", "dep", "Dep")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=dep")
        self.l("set", "dep", "state=dropped")
        self.assertIn("cos-x/next: wait_for=dep holds (dropped); fired: ", self.sweep("--auto"))
        [(*_, text)] = self.fired("next")
        self.assertEqual(text, "FIRED next: dep was dropped; decide whether next still applies, and tell its lead.")

    def test_a_task_named_by_digits_fires(self):
        self.chief()
        self.l("new", "dep", "Dep")
        self.l("new", "123", "Next", "--lead", "bo")
        self.l("set", "123", "state=active")
        self.l("set", "123", "state=blocked", "wait_for=dep")
        self.l("set", "dep", "state=dropped")
        self.assertIn("cos-x/123: wait_for=dep holds (dropped); fired: ", self.sweep("--auto"))
        self.assertEqual(self.sweep("--auto"), "")
        inbox = json.loads(self.l("inbox", "--json"))
        self.assertEqual([(i["task"], i["key"]) for i in inbox], [("123", "fired:123")])

    def test_a_when_set_again_just_before_the_write_does_not_fire_the_one_the_pass_read(self):
        self.chief()
        self.t = AT_1500
        rid = self.promise("Check back on the release", "2026-12-03T15:00Z")
        run = effects.run

        def later_first(*command, **kw):
            # The chief sets a new when as the pass writes: after its every read, before its write lands.
            if command[:1] == ("ledger",) and command[1] not in ("board", "show") and not self.fired(rid):
                self.l("set", rid, "when=2099-01-01T00:00Z")
            return run(*command, **kw)
        with mock.patch.object(effects, "run", later_first):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired(rid), self.sends(), self.status(rid)), ([], [], ("held", ["cos"])))
        self.t = calendar.timegm((2099, 1, 1, 0, 0, 0))
        self.assertIn("2099-01-01T00:00Z holds (passed); fired: ", self.sweep("--auto"))
        [(*_, text)] = self.fired(rid)
        self.assertEqual(text, f"FIRED {rid}: Check back on the release (when 2099-01-01T00:00Z)")

    def test_a_when_set_again_to_the_same_terms_before_the_write_is_judged_anew(self):
        self.chief()
        rid = self.promise("Rerun the flaky check", "load<4")
        run = effects.run

        def rearm_first(*command, **kw):
            # As the pass writes, after it judged load<4 held at load 1: the load rose to 10, and the chief cleared
            # the when and set it again to the same terms, which have not held since.
            if command[:2] == ("ledger", "fire") and self.load < 4:
                self.load = 10.0
                self.l("set", rid, "when=")
                self.l("set", rid, "when=load<4")
            return run(*command, **kw)
        with mock.patch.object(effects, "run", rearm_first):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired(rid), self.sends(), self.status(rid)), ([], [], ("held", ["cos"])))
        self.assertEqual(self.sweep("--auto"), "")
        self.load = 1.0
        self.assertIn(f"cos-x/{rid}: load<4 holds (load 1.0); fired: ", self.sweep("--auto"))
        self.assertEqual(len(self.fired(rid)), 1)

    def test_the_fired_text_is_what_the_ledger_holds_as_it_writes(self):
        self.chief()
        self.l("new", "dep", "Dep")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=dep")
        self.l("set", "dep", "state=active")
        self.l("set", "dep", "state=done")
        rid = self.promise("Deploy A", "load<4")
        run, edited = effects.run, []

        def edit_first(*command, **kw):
            # As the pass writes, after it read the board: the request's text edited, dep reopened and dropped.
            if command[:2] == ("ledger", "fire") and not edited:
                edited.append(command)
                self.l("set", rid, "text=Deploy B")
                self.l("set", "dep", "state=active")
                self.l("set", "dep", "state=dropped")
            return run(*command, **kw)
        with mock.patch.object(effects, "run", edit_first):
            out = self.sweep("--auto")
        self.assertEqual(out.count("; fired: "), 2, out)
        fired = self.fired(rid) + self.fired("next")
        self.assertEqual([text for *_, text in fired],
                         [f"FIRED {rid}: Deploy B (when load<4)",
                          "FIRED next: dep was dropped; decide whether next still applies, and tell its lead."])
        self.assertEqual(self.sends(), [f"me/cos-x-2@m {text} (inbox #{n})" for n, *_, text in fired])

    def test_one_ledgers_reads_never_stand_for_the_next_ledgers(self):
        self.chief()
        a = self.ledger("cos-a")
        self.promise("Start the guard lead", "queue<1", ledger=a)
        rid = self.promise("Start the docs lead", "queue<2")
        self.queue = [{"kind": "ready"}]

        def rising(*args, **kw):
            # cos-a's pass reads one PR waiting on the human; by cos-x's, three wait.
            got = list(self.queue)
            self.queue = [{"kind": "ready"}] * 3
            return got, [], [], {}
        with mock.patch.object(review_queue, "queue", rising):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired(rid), self.sends()), ([], []))

    def test_a_wait_for_set_again_closes_its_open_fired_item(self):
        self.chief()
        for dep in ("build", "qa"):
            self.l("new", dep, dep)
            self.l("set", dep, "state=active")
        self.l("set", "build", "state=done")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=build")
        self.assertIn("fired: ", self.sweep("--auto"))
        # Waiting on qa now, the build item unanswered: the set closes it, so following it never erases the qa wait.
        self.l("set", "next", "wait_for=qa")
        [(old, *_)] = self.fired("next")
        item = json.loads(self.l("show", f"#{old}", "--json"))
        self.assertEqual((item["status"], item["answer"], json.loads(self.l("inbox", "--json"))),
                         ("closed", "superseded: wait_for set again", []))
        self.assertEqual(self.sweep("--auto"), "")
        self.l("set", "qa", "state=done")
        self.assertIn("fired: ", self.sweep("--auto"))
        [_, (new, *_)] = self.fired("next")
        self.assertEqual([(i["n"], i["key"]) for i in json.loads(self.l("inbox", "--json"))], [(new, "fired:next")])
        # A keyed retry finds the open one.
        self.assertEqual(json.loads(self.l("ask", "next", "x", "--key", "fired:next", "--json"))["seq"], new)

    def test_an_item_another_task_holds_the_key_on_stays_open_and_the_ledgers_others_fire(self):
        self.chief()
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=active")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=build")
        self.l("set", "build", "state=done")
        rid = self.promise("Deploy it", "build")
        # An item on next holds the key the promise fires under; the pass reaches the promise first.
        approval = json.loads(self.l("ask", "next", "Deploy now?", "--to", "human", "--key", f"fired:{rid}", "--json"))
        out = self.sweep("--auto")
        self.assertIn(f"cos-x/{rid}: build holds (done); not fired: Key fired:{rid} is on open item "
                      f"#{approval['seq']} for task next to human.\n", out)
        self.assertIn("cos-x/next: wait_for=build holds (done); fired: ", out)
        self.assertEqual((json.loads(self.l("show", f"#{approval['seq']}", "--json"))["status"], self.fired(rid),
                          len(self.fired("next"))), ("open", [], 1))

    def test_each_fire_reads_its_terms_afresh(self):
        self.chief()
        first = self.promise("Start the guard lead", "queue<2")
        second = self.promise("Start the docs lead", "queue<2 2026-12-03T15:00Z")
        self.t = AT_1500
        reads = [[{"kind": "ready"}]] * 2 + [[{"kind": "ready"}] * 3]

        def rising(*args, **kw):
            # The pass judges both on one PR waiting on the human, which holds; by the second's fire three wait.
            return (reads.pop(0) if len(reads) > 1 else reads[0]), [], [], {}
        with mock.patch.object(review_queue, "queue", rising):
            out = self.sweep("--auto")
        self.assertEqual((len(self.fired(first)), self.fired(second), len(self.sends())), (1, [], 1), out)
        self.assertNotIn(second, out)

    def test_a_request_a_child_finished_since_the_pass_read_it_does_not_fire(self):
        self.chief()
        rid = self.promise("Write the docs", "load<4")
        before = self.board()
        self.l("new", "docs", "Docs", "--lead", "ana")
        self.l("set", "docs", f"request={rid}", "state=active")
        self.l("set", "docs", "state=done")
        with self.stale(before):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired(rid), self.sends(), self.status(rid)), ([], [], ("done", [])))

    def test_a_task_term_reopened_since_the_pass_read_it_does_not_fire(self):
        self.chief()
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Ship it", "build 2026-12-03T15:00Z")
        # A term naming the task by this ledger's own name is a task here too, and by that name in another case on a
        # volume that finds its directory by it.
        own = [self.promise("Ship it too", f"{name}/build 2026-12-03T15:00Z")
               for name in ("cos-x", "cos-X") if (self.state / name).exists()]
        before = self.board()
        self.l("set", "build", "state=todo")
        self.t = AT_1500
        with self.stale(before):
            self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual((self.fired(rid), [self.fired(r) for r in own], self.sends()), ([], [[]] * len(own), []))

    def test_a_term_on_the_ledger_beside_a_symlinked_one_waits_on_that_ledger(self):
        # cos-app.codex is a symlink to another disk's cos-app, whose build was dropped; cos-app/build names the
        # cos-app beside the symlink, whose build is active.
        app, codex = self.ledger("cos-app"), self.state / "cos-app.codex"
        codex.symlink_to(self.ledger("../disk/cos-app").resolve())
        self.l("new", "build", "Build it", ledger=app)
        self.l("set", "build", "state=active", ledger=app)
        self.l("new", "build", "Old build", ledger=codex)
        self.l("set", "build", "state=dropped", ledger=codex)
        rid = self.promise("Deploy", "cos-app/build", ledger=codex)
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual(self.fired(rid, ledger=codex), [])
        self.l("set", "build", "state=done", ledger=app)
        self.assertIn(f"cos-app.codex/{rid}: cos-app/build holds (done); fired: ", self.sweep("--auto"))
        self.assertEqual(len(self.fired(rid, ledger=codex)), 1)

    def test_a_term_naming_this_ledger_in_another_case_reads_no_second_board(self):
        if not (self.state / "cos-X").exists():
            self.skipTest("a case-sensitive volume finds no cos-X")
        self.l("new", "build", "Build it")
        rid = self.promise("Ship it", "cos-X/build")
        boards, read = [], effects.read_board

        def counted(env=None):
            boards.append(env["LEDGER_DIR"])
            return read(env)
        with mock.patch.object(effects, "read_board", counted):
            self.assertEqual(self.sweep(), f"cos-x/{rid}: cos-X/build waits (todo); waits\n")
        self.assertEqual(boards, [str(self.x)])

    def test_a_task_blocked_again_on_the_same_wait_for_fires_again(self):
        self.chief()
        self.l("new", "dep", "Dep", "--lead", "ana")
        self.l("new", "next", "Next", "--lead", "bo")
        self.l("set", "dep", "state=active")
        self.l("set", "next", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=dep")
        self.l("set", "dep", "state=done")
        self.assertIn("fired: ", self.sweep("--auto"))
        [(n, *_)] = self.fired("next")
        self.l("answer", str(n), "unblocked")
        self.l("set", "next", "--if", "wait_for=dep", "--if", "state=blocked", "state=active", "wait_for=")
        self.l("set", "dep", "state=active")
        self.l("set", "next", "state=blocked", "wait_for=dep")
        self.assertEqual((self.sweep(), self.sweep("--auto")), ("cos-x/next: wait_for=dep waits (active); waits\n", ""))
        self.l("set", "dep", "state=done")
        self.assertIn("cos-x/next: wait_for=dep holds (done); fired: ", self.sweep("--auto"))
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual([key for _, _, _, key, _ in self.fired("next")], ["fired:next", "fired:next"])
        self.assertEqual(len(self.sends()), 2)

    def test_a_request_given_a_new_when_after_it_fired_fires_again_once(self):
        self.chief()
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Write the docs", "build")
        self.assertIn("fired: ", self.sweep("--auto"))
        [(n, *_)] = self.fired(rid)
        self.l("answer", str(n), "not yet: after the load drops")
        self.l("set", rid, "when=load<4")
        self.assertEqual(self.status(rid), ("held", ["cos"]))
        self.assertIn(f"cos-x/{rid}: load<4 holds (load 1.0); fired: ", self.sweep("--auto"))
        self.assertEqual(self.sweep("--auto"), "")
        self.assertEqual([text for *_, text in self.fired(rid)],
                         [f"FIRED {rid}: Write the docs (when build)", f"FIRED {rid}: Write the docs (when load<4)"])

    def test_a_ledger_whose_lock_another_process_holds_does_not_hold_up_the_others(self):
        self.chief()
        a = self.ledger("cos-a")
        for where in (a, self.x):
            self.l("new", "build", "Build it", ledger=where)
            self.l("set", "build", "state=dropped", ledger=where)
        stuck = [self.promise("Write the docs", "build", ledger=a), self.promise("Ship the docs", "build", ledger=a)]
        rid = self.promise("Write the docs", "build")
        held = open(a / "lock", "a")
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX)
        # Let go in any case, so a pass that waits on the lock ends and fails the test rather than hang it.
        release = threading.Timer(15, fcntl.flock, (held, fcntl.LOCK_UN))
        release.start()
        self.addCleanup(release.cancel)
        fires, run = [], effects.run

        def counted(*command, **kw):
            if command[:2] == ("ledger", "fire"):
                fires.append(Path(kw["env"]["LEDGER_DIR"]).name)
            return run(*command, **kw)
        began = time.monotonic()
        with mock.patch.object(promises, "LEDGER_S", 1), mock.patch.object(effects, "run", counted):
            out = self.sweep("--auto")
        self.assertLess(time.monotonic() - began, 10, out)
        # One wait on the stuck ledger, not one per due item: its second waits for the next pass untried.
        self.assertEqual(fires, ["cos-a", "cos-x"], out)
        self.assertIn(f"cos-a/{stuck[0]}: build holds (dropped); ledger fire failed, so cos-a's other fires wait for "
                      "the next pass: ", out)
        self.assertNotIn(f"cos-a/{stuck[1]}", out)
        self.assertIn(f"cos-x/{rid}: build holds (dropped); fired: ", out)
        self.assertEqual(([self.fired(r, ledger=a) for r in stuck], len(self.fired(rid))), ([[], []], 1))
        fcntl.flock(held, fcntl.LOCK_UN)
        out = self.sweep("--auto")
        for r in stuck:
            self.assertIn(f"cos-a/{r}: build holds (dropped); fired: ", out)

    def test_the_read_only_pass_prints_what_it_would_fire_and_writes_and_sends_nothing(self):
        self.chief()
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Write the docs", "build")
        before = (self.x / "events.jsonl").read_text()
        self.assertEqual(self.sweep(), f"cos-x/{rid}: build holds (dropped); would fire\n")
        self.assertEqual(((self.x / "events.jsonl").read_text(), self.sends()), (before, []))

    def test_an_unreadable_ledger_never_stops_the_others(self):
        self.chief()
        bad = self.ledger("cos-a")
        (bad / "events.jsonl").write_text("not json\n")
        self.l("new", "build", "Build it")
        self.l("set", "build", "state=dropped")
        rid = self.promise("Write the docs", "build")
        out = self.sweep("--auto")
        self.assertTrue(out.startswith("cos-a: ledger read failed\n"), out)
        self.assertIn(f"cos-x/{rid}: build holds (dropped); fired: ", out)

    def test_an_unreadable_queue_does_not_hold(self):
        self.chief()
        rid = self.promise("Start the guard lead", "queue<5")

        def down():
            raise ingress.Error("POST http://127.0.0.1:9/query: unreachable")
        with mock.patch.object(board, "read", down):
            out = self.sweep("--auto")
        self.assertEqual(out, f"cos-x/{rid}: queue<5 unread (restate: POST http://127.0.0.1:9/query: unreachable); "
                              "waits\n")
        self.assertEqual(self.fired(rid), [])

    def test_bad_usage(self):
        for args in (["--bogus"], ["--auto", "x"]):
            err = io.StringIO()
            with mock.patch.object(sys, "stderr", err):
                self.assertEqual(promises.main(args), 2)
            self.assertEqual(err.getvalue(), "usage: cos promises [--auto]\n")


class Grammar(unittest.TestCase):
    def test_each_term_parses_to_its_kind_and_value(self):
        import when
        got = when.parse("build  cos-y/qa https://github.com/O/r.js/pull/12 2026-12-03T15:00Z 2026-12-03T15:00:30Z "
                         "queue<5 leads<10 load<2.5")
        self.assertEqual([(t.kind, t.text, t.value) for t in got], [
            ("task", "build", (None, "build")),
            ("task", "cos-y/qa", ("cos-y", "qa")),
            ("pr", "https://github.com/o/r.js/pull/12", "https://github.com/o/r.js/pull/12"),
            ("time", "2026-12-03T15:00Z", AT_1500),
            ("time", "2026-12-03T15:00:30Z", AT_1500 + 30),
            ("queue", "queue<5", 5), ("leads", "leads<10", 10), ("load", "load<2.5", 2.5)])

    def test_a_bad_term_is_refused_by_name(self):
        import when
        for text, why in (("", "no term"), ("#215", "#215"), ("Build", "Build"), ("req-4", "req-4 is a request"),
                          ("2026-13-03T15:00Z", "2026-13-03T15:00Z"), ("2026-12-03 15:00", "15:00"),
                          ("2026-12-03T15:00+01:00", "2026-12-03T15:00+01:00"),
                          ("https://github.com/o/r/issues/7", "issues/7"), ("http://github.com/o/r/pull/7", "http:"),
                          ("queue<0", "queue<0"), ("leads<1.5", "leads<1.5"), ("queue<x", "queue<x"),
                          ("load<0", "load<0"), ("load>4", "load>4"), ("cos-y/", "cos-y/"), ("a/b/c", "a/b/c"),
                          ("../qa", "../qa"), (".cos-y/qa", ".cos-y/qa"), ("c" * 256 + "/qa", "c" * 256),
                          # A dot segment would make the URL another PR's (/pull/12/../13 is #13): no guess.
                          ("https://github.com/o/r/pull/12/../13", "pull/12/../13"),
                          ("https://github.com/o/r/pull/12/./files", "pull/12/./files"),
                          ("https://github.com/o/r/pull/12/%2E%2e/13", "pull/12/%2E%2e/13"),
                          # Its owner or repo too (/o/../pull/12 is /pull/12), and percent-encoded, no term at all.
                          ("https://github.com/o/../pull/12", "o/../pull"), ("https://github.com/../r/pull/12", "../r"),
                          ("https://github.com/./r/pull/12", "./r"), ("https://github.com/o/./pull/12", "o/./pull"),
                          ("https://github.com/o/%2e%2e/pull/12", "%2e%2e")):
            with self.subTest(text):
                with self.assertRaises(ValueError) as caught:
                    when.parse(text)
                self.assertIn(why, str(caught.exception))

    def test_a_pr_url_with_a_dot_segment_a_backslash_or_pr_0_says_so(self):
        import when
        for text, why in (("https://github.com/o/r/pull/12/../13", "a PR URL holds no . or .. segment"),
                          ("https://github.com/o/r/pull/12/%2E%2e/13", "a PR URL holds no . or .. segment"),
                          ("https://github.com/o/../pull/12", "a PR URL holds no . or .. segment"),
                          ("https://github.com/o/r/pull/12#notes\\text", "a PR URL holds no backslash"),
                          ("https://github.com/o/r/pull/12\\files", "a PR URL holds no backslash"),
                          ("https://github.com/o/r\\pull\\12", "a PR URL holds no backslash"),
                          ("https://github.com/o/r/pull/0", "no PR is numbered 0")):
            with self.subTest(text), self.assertRaises(ValueError) as caught:
                when.parse(text)
            self.assertEqual(str(caught.exception), f"{text}: {why}")

    def test_a_term_an_earlier_build_stored_still_parses(self):
        # It kept a PR URL as written: up to 20 digits, leading zeros included, and a dotted owner.
        import when
        for text, key in (("https://github.com/o/r/pull/00000000001", "https://github.com/o/r/pull/1"),
                          ("https://github.com/o.x/r/pull/7", "https://github.com/o.x/r/pull/7")):
            with self.subTest(text):
                self.assertEqual(when.parse(text)[0].value, key)

    def test_a_ledger_name_may_hold_a_dot(self):
        import when
        self.assertEqual(when.parse("cos-app.codex/qa")[0].value, ("cos-app.codex", "qa"))

    def test_a_ledger_name_may_be_as_long_as_its_directory_name(self):
        # cos chief's second harness ledger: a 64-character cos-<repo dir>, then .claude.
        import when
        for name in ("cos-" + "r" * 60 + ".claude", "c" * 255):
            with self.subTest(len(name)):
                self.assertEqual(when.parse(f"{name}/qa")[0].value, (name, "qa"))

    def test_a_pr_url_pasted_with_more_is_kept_as_the_prs_own_key(self):
        import when
        pr = "https://github.com/O/r.js/pull/12"
        for text in (pr, pr + "/", pr + "/files", pr + "#issuecomment-1", pr + "/files#diff-1", pr + "?w=1"):
            with self.subTest(text):
                [t] = when.parse(text)
                self.assertEqual((t.kind, t.text, t.value), ("pr", pr.lower(), pr.lower()))
        with self.assertRaises(ValueError, msg="a change's compare key is no PR term"):
            when.parse("https://github.com/o/r/compare/main...feat#l/x")

    def test_counts_parse_whole_and_exact(self):
        import when
        huge = "9" * 309
        got = when.parse(f"queue<9007199254740993 leads<{huge}")
        self.assertEqual([(t.text, t.value) for t in got],
                         [("queue<9007199254740993", 9007199254740993), (f"leads<{huge}", int(huge))])


if __name__ == "__main__":
    unittest.main()
