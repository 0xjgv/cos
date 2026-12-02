"""`cos restart-me` (cos/bin/restart.py's me) and the restart-stale pass that acts on its requests. Rex, the Claude
session registry, the process tree, Reason, the ledgers and the clock are faked by test_restart's pane model."""
import io
import json
import os
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_restart import NEW, RC_REFUSAL, Base  # noqa: E402  (it puts cos/bin on the path)
import effects  # noqa: E402
import restart  # noqa: E402

CONV = "claude-code:5e551011-0000-4000-8000-000000000001"
NOTE = "run make test, then push"
LINE = f"cos: restarted onto {NEW}; continue: {NOTE}"


class Me(Base):
    def setUp(self):
        super().setUp()
        self.env = {"CLAUDE_CODE_SESSION_ID": self.c.sid}
        self.here = {"session": "session:s", "block": "block:b"}
        # launchd, the Bash tool's shell and Claude Code
        for p in (mock.patch.object(restart, "ancestors", lambda: {1, 77, self.c.pid}),
                  mock.patch.object(restart, "whoami", lambda: self.here)):
            p.start()
            self.addCleanup(p.stop)

    def path(self):
        return Path(os.environ["COS_STATE"]) / ".sessions" / "restart-me" / f"{self.c.sid}.json"

    def ask(self, *argv):
        """(exit code, stdout, stderr) of cos restart-me in self.env, with no other agent id inherited."""
        with mock.patch.dict(os.environ, self.env), redirect_stdout(io.StringIO()) as out, \
                redirect_stderr(io.StringIO()) as err:
            for key in {"CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID"} - set(self.env):
                os.environ.pop(key, None)
            code = restart.me(list(argv))
        return code, out.getvalue(), err.getvalue()

    def request(self):
        return json.loads(self.path().read_text())


class Ask(Me):
    def test_a_request_is_written_with_its_shape_and_a_second_replaces_it(self):
        code, out, err = self.ask(NOTE)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("End your turn now", out)
        self.assertEqual(self.request(), {"conv": CONV, "pid": self.c.pid, "started": self.c.started, "pane": self.here,
                                          "note": NOTE, "at": self.t, "tries": [], "why": ""})
        self.assertEqual(self.ask("other\nthing")[0], 0)
        self.assertEqual(self.request()["note"], "other thing")  # one line: it is typed into a prompt
        self.assertEqual(len(list(self.path().parent.iterdir())), 1)
        self.assertEqual(self.ask()[0], 0)
        self.assertEqual(self.request()["note"], "")

    def test_refused_with_nothing_written(self):
        cases = {
            "outside an agent": ({}, {}, "not inside an agent session"),
            "on Codex": ({"CODEX_THREAD_ID": "019a"}, {},
                         "codex cannot restart a session in place; a chief exits, then runs `cos chief --resume`"),
            "on agy": ({"ANTIGRAVITY_CONVERSATION_ID": "a1"}, {}, "agy cannot restart a session in place"),
            "outside Rex": (self.env, {"whoami": lambda: None}, "not in a Rex pane"),
            "no Claude Code above it": (self.env, {"ancestors": lambda: {1, 77}}, "no Claude Code process above"),
            "another program in the pane": (self.env, {"foreground": lambda pane: 999}, "foreground process is not"),
        }
        for case, (env, fakes, want) in cases.items():
            with self.subTest(case), ExitStack() as stack:
                for name, fake in fakes.items():
                    stack.enter_context(mock.patch.object(restart, name, fake))
                self.env = env
                code, _, err = self.ask(NOTE)
                self.assertEqual(code, 2)
                self.assertIn(want, err)
                self.assertFalse(self.path().parent.exists())

    def test_bad_usage_and_a_long_note_are_refused(self):
        for argv in (["a", "b"], ["--help"], ["x" * (restart.NOTE_MAX + 1)]):
            with self.subTest(argv=argv[0][:10]):
                self.assertEqual(self.ask(*argv)[0], 2)
        self.assertFalse(self.path().parent.exists())


class Pass(Me):
    def setUp(self):
        super().setUp()
        self.c.rc = False

    def as_chief(self, stack):
        """Make the pane's session the ledger's chief, and no rex-agents worker."""
        ledger = self.tmp / "state" / "cos-x"
        ledger.mkdir(parents=True)
        (ledger / "events.jsonl").write_text("")
        (ledger / "chief.json").write_text(json.dumps({"procs": [{"pid": self.c.pid, "start": "s"}], "conv": "ch1",
                                                       "pane": None, "session": None, "cwd": "/", "config": None}))
        stack.enter_context(mock.patch.object(effects, "ledgers", lambda: (str(self.tmp / "state"), [str(ledger)])))
        stack.enter_context(mock.patch.object(effects, "live_workers", lambda env=None: []))
        stack.enter_context(mock.patch.object(restart, "alive", lambda pid, start: True))

    def test_a_request_restarts_an_idle_chief_then_types_its_note(self):
        self.assertEqual(self.ask(NOTE)[0], 0)
        with ExitStack() as stack:
            self.as_chief(stack)
            code, out = self.run_main("--auto")
        self.assertEqual((code, self.c.restarts, self.c.entered, self.told), (0, 1, [LINE], []))
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter"), ("send", LINE), ("key", "enter")])
        self.assertIn("lead-a: restarted on request", out)
        self.assertFalse(self.path().exists())

    def test_a_chief_with_a_request_is_not_told_to_restart_by_hand(self):
        self.ask(NOTE)
        self.c.status = "busy"
        with ExitStack() as stack:
            self.as_chief(stack)
            _, out = self.run_main("--auto")
        self.assertEqual((self.told, self.c.keys), ([], []))
        self.assertIn("lead-a: restart-me waits: mid-turn", out)

    def test_a_request_on_the_installed_version_restarts_and_lands_by_started_at(self):
        self.c.version = NEW
        self.ask(NOTE)
        self.run_main("--auto")
        self.assertEqual((self.c.restarts, self.c.entered), (1, [LINE]))
        self.assertFalse(self.path().exists())

    def test_on_the_installed_version_only_a_new_started_at_counts_as_restarted(self):
        self.c.version = NEW
        self.c.key = lambda name: self.c.keys.append(("key", name))  # /restart is never entered
        self.ask(NOTE)
        _, out = self.run_main("--auto")
        self.assertIn("not restarted on request: still not restarted after", out)
        self.assertEqual((self.c.entered, self.told, len(self.request()["tries"])), ([], [], 1))

    def test_busy_or_idle_under_5_s_waits_and_types_nothing(self):
        self.ask(NOTE)
        self.c.status = "busy"
        self.run_main("--auto")
        self.c.status, self.c.idle_since = "idle", self.t - (restart.REQUEST_IDLE_S - 1)
        _, out = self.run_main("--auto")
        self.assertIn("restart-me waits: idle 4 s of 5", out)
        self.assertEqual(self.c.keys, [])
        self.t += 1
        self.run_main("--auto")
        self.assertEqual(self.c.restarts, 1)

    def test_a_human_draft_is_never_typed_into_and_uses_no_try(self):
        self.ask(NOTE)
        self.c.composer = "half a thought"
        for _ in range(restart.CAP + 1):
            _, out = self.run_main("--auto")
            self.t += 60
        self.assertIn("its prompt holds other text", out)
        self.assertEqual((self.c.keys, self.c.composer, self.request()["tries"]), ([], "half a thought", []))

    def test_a_note_that_cannot_be_typed_goes_over_reason(self):
        real = self.c.key

        def key(name):  # the human starts typing the moment the session is back
            real(name)
            if self.c.restarts and not self.c.composer:
                self.c.composer = "my draft"
        self.c.key = key
        self.ask(NOTE)
        _, out = self.run_main("--auto")
        self.assertEqual((self.c.restarts, self.c.entered, self.c.composer), (1, [], "my draft"))
        self.assertEqual(self.told, [(CONV, LINE)])
        self.assertIn("note sent over Reason", out)
        self.assertFalse(self.path().exists())

    def test_a_note_too_long_for_the_prompt_row_goes_over_reason_untyped(self):
        note = "x" * 300  # it would wrap, and a wrapped prompt can be neither read back nor erased
        self.ask(note)
        self.run_main("--auto")
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])
        self.assertEqual(self.told, [(CONV, f"cos: restarted onto {NEW}; continue: {note}")])

    def test_no_note_types_that_it_restarted(self):
        self.ask()
        self.run_main("--auto")
        self.assertEqual(self.c.entered, [f"cos: restarted onto {NEW}."])

    def test_a_restart_that_landed_after_its_pass_stopped_waiting_gets_its_note_next_pass(self):
        self.ask(NOTE)
        self.c.started, self.c.version = self.c.started + 1, NEW  # /restart landed after the pass gave up waiting
        self.run_main("--auto")
        self.assertEqual(self.c.keys, [("send", LINE), ("key", "enter")])
        self.assertFalse(self.path().exists())

    def test_a_refusal_the_transcript_gains_once_the_restart_landed_is_no_reply(self):
        real = self.c.key

        def key(name):
            real(name)
            if self.c.restarts == 1 and not self.c.log.read_text():  # the resumed session writes an old reply anew
                self.c.record({"type": "system", "content": RC_REFUSAL})
        self.c.key = key
        self.ask(NOTE)
        self.run_main("--auto")
        self.assertEqual((self.c.restarts, self.c.entered), (1, [LINE]))
        self.assertNotIn(("send", "/remote-control"), self.c.keys)

    def test_cap_failed_tries_clear_the_request_and_alert_once(self):
        self.c.key = lambda name: self.c.keys.append(("key", name))  # /restart is never entered
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None: []):  # no stale pass once it is dropped
            for _ in range(restart.CAP + 3):
                self.run_main("--auto")
                self.t += 60
        self.assertEqual(self.c.keys.count(("key", "enter")), restart.CAP)
        self.assertEqual(len(self.popped), 1)
        self.assertIn(f"cos restart-me: lead-a ({CONV}) asked to restart and cos could not: {restart.CAP} tries",
                      self.popped[0])
        self.assertIn("still not restarted after", self.popped[0])
        self.assertFalse(self.path().exists())

    def test_a_request_older_than_its_ttl_is_dropped_and_its_chief_told(self):
        self.lead = ("/state/cos-x", {"id": "t1", "lead": "lead-a"})
        self.ask(NOTE)
        self.c.status = "busy"
        self.t += restart.REQUEST_TTL_S
        self.run_main("--auto")
        self.assertEqual((len(self.chief), self.popped, self.c.keys), (1, [], []))
        self.assertIn("not restarted within 30 min", self.chief[0][1])
        self.assertFalse(self.path().exists())

    def test_nobody_reached_keeps_the_request_for_the_next_pass(self):
        self.ask(NOTE)
        self.c.status, self.popup_ok = "busy", False
        self.t += restart.REQUEST_TTL_S
        self.run_main("--auto")
        self.assertTrue(self.path().exists())
        self.popup_ok = True
        self.run_main("--auto")
        self.assertFalse(self.path().exists())

    def test_a_gone_session_or_a_new_conversation_clears_its_request(self):
        for gone in ("registry", "conversation"):
            with self.subTest(gone), ExitStack() as stack:
                stack.enter_context(mock.patch.object(effects, "live_workers", lambda env=None: []))
                self.ask(NOTE)
                path = self.path()
                if gone == "registry":
                    stack.enter_context(mock.patch.object(restart, "registry", lambda pid, config=None: None))
                else:
                    stack.callback(setattr, self.c, "sid", self.c.sid)
                    self.c.sid = "5e551011-0000-4000-8000-00000000c1ea"  # a /clear
                _, out = self.run_main("--auto")
                self.assertIn("dropped its restart-me request", out)
                self.assertFalse(path.exists())
        self.assertEqual(self.c.keys, [])

    def test_dry_run_and_another_name_type_and_write_nothing(self):
        self.ask(NOTE)
        before = self.path().read_text()
        _, out = self.run_main("--dry-run")
        self.assertIn("lead-a: would restart on request", out)
        _, out = self.run_main("--name", "someone-else")
        self.assertEqual((self.c.keys, self.path().read_text()), ([], before))

    def test_without_rex_agents_requests_are_still_answered(self):
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None: None), mock.patch("sys.stderr", io.StringIO()):
            code, _ = self.run_main("--auto")
        self.assertEqual((code, self.c.restarts), (1, 1))

if __name__ == "__main__":
    import unittest
    unittest.main()
