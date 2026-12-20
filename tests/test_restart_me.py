"""`cos restart-me` (cos/bin/restart.py's me) and the restart-stale pass that acts on its requests. Rex, the Claude
session registry, the process tree, Reason, the ledgers and the clock are faked by test_restart's pane model."""
import errno
import fcntl
import io
import itertools
import json
import os
import shlex
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_restart import NEW, PINNED, REAL_REGISTRY, Base  # noqa: E402  (it puts cos/bin on the path)
import effects  # noqa: E402
import restart  # noqa: E402
import revive  # noqa: E402

REAL_TRANSCRIPT = restart.transcript
REAL_REX_SEND = restart.rex_send
CONV = "claude-code:5e551011-0000-4000-8000-000000000001"
NOTE = "run make test, then push"
LINE = f"cos: restarted onto {NEW}; continue: {NOTE}"
HANDOFF = "merging #263 (task t1); next: cos close t1, then cos queue"
FRESH = "5e551011-0000-4000-8000-00000000f5e5"  # the conversation cos chief --fresh starts
# The variables a harness, cos or launchd sets that restart-me reads; each test starts without them.
READS = {"CLAUDE_CODE_SESSION_ID", "CODEX_THREAD_ID", "ANTIGRAVITY_CONVERSATION_ID", "COS_ROLE", "REX_AGENTS_RECORD",
         "COS_AUTO_RESTART"}


def iso(t):
    """t as a transcript line's timestamp."""
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Me(Base):
    def setUp(self):
        super().setUp()
        self.env = {"CLAUDE_CODE_SESSION_ID": self.c.sid}
        self.here = {"session": "session:s", "block": "block:b"}
        # The config dir holding the session's registry entry, whose settings a restart reloads.
        self.home = self.tmp / "claude"
        (self.home / "sessions").mkdir(parents=True)
        (self.home / "sessions" / f"{self.c.pid}.json").write_text(json.dumps(self.c.registry()))
        (self.home / "settings.json").write_text("{}")
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home)})
        env.start()
        self.addCleanup(env.stop)
        for key in READS:
            os.environ.pop(key, None)
        # launchd, the Bash tool's shell and Claude Code
        for p in (mock.patch.object(restart, "ancestors", lambda: {1, 77, self.c.pid}),
                  mock.patch.object(restart, "whoami", lambda: self.here)):
            p.start()
            self.addCleanup(p.stop)

    def path(self):
        return Path(os.environ["COS_STATE"]) / ".sessions" / "restart-me" / f"{self.c.sid}.json"

    def ask(self, *argv):
        """(exit code, stdout, stderr) of cos restart-me in self.env."""
        with mock.patch.dict(os.environ, self.env), redirect_stdout(io.StringIO()) as out, \
                redirect_stderr(io.StringIO()) as err:
            for key in READS - set(self.env):
                os.environ.pop(key, None)
            code = restart.me(list(argv))
        return code, out.getvalue(), err.getvalue()

    def request(self):
        return json.loads(self.path().read_text())

    def says(self, entry):
        """A line the session's transcript gains."""
        with open(self.c.log, "a") as f:
            f.write(json.dumps(entry) + "\n")


class Ask(Me):
    def test_a_request_is_written_with_its_shape(self):
        self.c.log.write_text('{"type":"user"}\n')
        code, out, err = self.ask("run make test,\nthen push")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("End your turn now", out)
        self.assertIn("plugins, skills, settings files and hook code", out)
        self.assertIn("appended system prompt (your terms) stays as launched", out)
        self.assertEqual(self.request(), {"conv": CONV, "pid": self.c.pid, "started": self.c.started, "pane": self.here,
                                          "note": NOTE, "at": self.t, "offset": 16, "tries": [], "why": "",
                                          "config": str(self.home), "chief": False})

    def test_a_chief_is_told_it_is_exited_and_resumed_with_its_note(self):
        self.env["COS_ROLE"] = "chief"
        code, out, _ = self.ask(NOTE)
        self.assertEqual(code, 0)
        self.assertIn("types /exit here, then `cos chief --resume` in this pane with your note as its first prompt", out)
        self.assertIn("and your terms anew", out)
        self.assertTrue(self.request()["chief"])

    def test_a_second_ask_while_one_is_pending_keeps_the_first_note(self):
        self.ask(NOTE)
        code, out, _ = self.ask("something else")
        self.assertEqual(code, 0)
        self.assertIn(f"one is already pending, and its note stands: {NOTE!r}", out)
        self.assertEqual(self.request()["note"], NOTE)
        self.assertEqual([p.name for p in self.path().parent.iterdir()], [self.path().name])

    def test_a_request_from_before_the_last_restart_is_replaced(self):
        self.ask(NOTE)
        self.c.started += 1  # restarted since, its note not yet sent
        self.assertEqual(self.ask("next")[0], 0)
        self.assertEqual((self.request()["note"], self.request()["started"]), ("next", self.c.started))

    def test_refused_with_nothing_written(self):
        cases = {
            "outside an agent": ({}, {}, "not inside an agent session"),
            "a Codex worker": ({"CODEX_THREAD_ID": "019a", "REX_AGENTS_RECORD": "/s/0123/lead-z.json"}, {},
                               "`rex-agents resume --name lead-z` (or `codex resume 019a` by hand)"),
            "an agy worker": ({"ANTIGRAVITY_CONVERSATION_ID": "a1", "REX_AGENTS_RECORD": "/s/0123/lead-z.json"}, {},
                              "have your chief or the human run `rex-agents resume --name lead-z`"),
            "an agy worker with no record": ({"ANTIGRAVITY_CONVERSATION_ID": "a1"}, {},
                                             "`rex-agents resume --name <this worker>`"),
            "the restart pass off": ({**self.env, "COS_AUTO_RESTART": "0"}, {},
                                     "cos serve's restart pass is off on this machine, so nothing would act on the "
                                     "request: COS_AUTO_RESTART=0 is set; unset it"),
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

    def test_a_codex_or_agy_chief_is_refused_and_not_told_to_exit(self):
        for harness, var in (("codex", "CODEX_THREAD_ID"), ("agy", "ANTIGRAVITY_CONVERSATION_ID")):
            with self.subTest(harness):
                self.env = {var: "t-1", "COS_ROLE": "chief"}
                code, _, err = self.ask(NOTE)
                self.assertEqual((code, err), (2, f"cos restart-me: cos cannot restart this {harness} chief: a chief "
                                                  "runs on Claude Code only, and no cos command reopens this one; "
                                                  "keep running\n"))
                self.assertFalse(self.path().parent.exists())

    def test_the_restart_pass_off_in_machine_json_is_refused_whatever_the_callers_environment_says(self):
        machine = Path(os.environ["COS_STATE"]) / "machine.json"
        machine.parent.mkdir(parents=True)
        machine.write_text(json.dumps({"reason": "mini", "auto_restart": "off"}))
        for env in ({}, {"COS_AUTO_RESTART": "1"}):  # the caller's variable, not cos serve's
            with self.subTest(env=env):
                self.env.update(env)
                code, _, err = self.ask(NOTE)
                self.assertEqual(code, 2)
                self.assertIn("machine.json's auto_restart is off; turn it on with "
                              "`cos machine --write --auto-restart on`", err)
                self.assertFalse(self.path().exists())

    def test_bad_usage_and_a_long_note_are_refused(self):
        for argv in (["a", "b"], ["--help"], ["--force", "a", "b"], ["--force", "--force"],
                     ["x" * (restart.NOTE_MAX + 1)]):
            with self.subTest(argv=argv[0][:10]):
                self.assertEqual(self.ask(*argv)[0], 2)
        self.assertFalse(self.path().parent.exists())

    def test_fresh_writes_a_chief_request_with_its_handoff(self):
        self.env["COS_ROLE"] = "chief"
        code, out, err = self.ask("--fresh", HANDOFF)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("types /exit here, then `cos chief --fresh` in this pane", out)
        self.assertIn("and your terms anew", out)
        self.assertEqual({k: self.request()[k] for k in ("note", "chief", "fresh")},
                         {"note": HANDOFF, "chief": True, "fresh": True})

    def test_fresh_is_refused_with_nothing_written_without_a_handoff_outside_a_chief_or_off_claude_code(self):
        chief, task = {**self.env, "COS_ROLE": "chief"}, "a lead's or worker's context is its task"
        cases = {
            "no handoff": (chief, ["--fresh"], "--fresh needs a handoff"),
            "a blank handoff": (chief, ["--fresh", " \n "], "--fresh needs a handoff"),
            "a session cos did not launch": (self.env, ["--fresh", HANDOFF], task),
            "a lead": ({**self.env, "COS_ROLE": "lead"}, ["--fresh", HANDOFF], task),
            "a Codex worker": ({"CODEX_THREAD_ID": "019a"}, ["--fresh", HANDOFF], task),
            "a Codex chief": ({"CODEX_THREAD_ID": "t-1", "COS_ROLE": "chief"}, ["--fresh", HANDOFF],
                              "a chief runs on Claude Code only"),
            "an agy chief": ({"ANTIGRAVITY_CONVERSATION_ID": "a1", "COS_ROLE": "chief"}, ["--fresh", HANDOFF],
                             "a chief runs on Claude Code only"),
        }
        for case, (env, argv, want) in cases.items():
            with self.subTest(case):
                self.env = env
                code, _, err = self.ask(*argv)
                self.assertEqual(code, 2)
                self.assertIn(want, err)
                self.assertFalse(self.path().parent.exists())

    def test_fresh_takes_force_either_side_of_it(self):
        self.env["COS_ROLE"] = "chief"
        for argv in (["--force", "--fresh", HANDOFF], ["--fresh", "--force", HANDOFF]):
            with self.subTest(argv=argv[0]):
                self.assertEqual(self.ask(*argv)[0], 0)
                self.assertTrue(self.request()["fresh"])
                self.path().unlink()
        self.assertEqual(self.ask("--fresh", "--fresh", HANDOFF)[0], 2)

    def test_fresh_replaces_a_pending_plain_request_and_a_second_fresh_keeps_the_first_handoff(self):
        self.env["COS_ROLE"] = "chief"
        self.ask(NOTE)
        self.assertEqual(self.ask("--fresh", HANDOFF)[0], 0)
        self.assertEqual((self.request()["note"], self.request().get("fresh")), (HANDOFF, True))
        code, out, _ = self.ask("--fresh", "something else")
        self.assertEqual(code, 0)
        self.assertIn(f"one is already pending, and its handoff stands: {HANDOFF!r}", out)
        self.assertEqual(self.request()["note"], HANDOFF)


class Chiefs(Me):
    """The pane's session as a ledger's chief."""

    def as_chief(self, stack):
        """Make the pane's session the ledger's chief, and no rex-agents worker; the ledger."""
        ledger = self.tmp / "state" / "cos-x"
        ledger.mkdir(parents=True)
        (ledger / "events.jsonl").write_text("")
        (ledger / "chief.json").write_text(json.dumps({
            "procs": [{"pid": self.c.pid, "start": "s", "pane": "block:b", "session": None, "config": str(self.home)}],
            "conv": "ch1", "pane": "block:b", "session": None, "cwd": "/", "config": str(self.home)}))
        stack.enter_context(mock.patch.object(effects, "ledgers", lambda: (str(self.tmp / "state"), [str(ledger)])))
        stack.enter_context(mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []))
        return ledger

    def own_config(self, stack):
        """Keep the session's registry entry and transcript on disk under self.home, its own config dir, which only
        the session's environment names, and read them as cos does."""
        self.c.log = self.home / "projects" / "-repo" / f"{self.c.sid}.jsonl"
        self.c.log.parent.mkdir(parents=True)
        self.c.log.write_text("")

        def registry(pid, config=None):  # Claude Code keeps its entry current on disk
            (self.home / "sessions" / f"{self.c.pid}.json").write_text(json.dumps(self.c.registry()))
            return REAL_REGISTRY(pid, config)
        stack.enter_context(mock.patch.object(restart, "registry", registry))
        stack.enter_context(mock.patch.object(restart, "transcript", REAL_TRANSCRIPT))

    def serve(self, *argv):
        """A pass in cos serve's environment, whose homes() do not hold the session's config dir."""
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "serve")}):
            for key in ("CLAUDE_CONFIG_DIR", "COS_LEAD_CONFIG"):
                os.environ.pop(key, None)
            return self.run_main(*argv)

    def fresh(self, stack, runs="fresh"):
        """Make the pane's session the ledger's chief, launched with --model opus in "my repo", its registry entry and
        transcript under its own config dir; its pane's shell, given a line ending in --fresh, runs a Claude Code by
        runs: "fresh" on a new conversation that chief.json records, as cos chief --fresh does, "unrecorded" on one it
        does not, "old" on the old one, or "nothing". The ledger."""
        ledger = self.as_chief(stack)
        rec = json.loads((ledger / "chief.json").read_text())
        (ledger / "chief.json").write_text(json.dumps(dict(
            rec, conv=self.c.sid, cwd=str(self.tmp / "my repo"), args=["--session-id", self.c.sid, "--model", "opus"])))
        self.own_config(stack)
        real = self.c.key

        def key(name):
            run = name == "enter" and self.c.state == "shell" and self.c.shell.endswith(" --fresh")
            if run and runs == "nothing":
                self.c.keys.append(("key", name))
                self.c.typed.append(self.c.shell)
                self.c.shell = ""
                return
            real(name)
            if run and runs in ("fresh", "unrecorded"):
                old, self.c.sid = self.c.sid, FRESH
                rec = json.loads((ledger / "chief.json").read_text())
                if runs == "fresh":
                    (ledger / "chief.json").write_text(json.dumps(dict(
                        rec, conv=FRESH, previous=old, procs=[dict(rec["procs"][0], pid=self.c.pid)])))
        self.c.key = key
        return ledger

    def fresh_line(self, ledger, prompt):
        """The line the chief's pane's shell gets to start it on a new conversation with prompt."""
        return f"cd {shlex.quote(str(self.tmp / 'my repo'))} && " + shlex.join(
            ["env", f"CLAUDE_CONFIG_DIR={self.home}", f"COS_CHIEF_PROMPT={prompt}", f"LEDGER_DIR={ledger}", "cos",
             "chief", "--model", "opus", "--fresh"])


class Pass(Chiefs):
    def test_a_fresh_request_reopens_the_chief_on_a_new_conversation_with_its_handoff(self):
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            ledger = self.fresh(stack)
            sid, log, path = self.c.sid, self.c.log, self.path()
            self.assertEqual(self.ask("--fresh", HANDOFF)[0], 0)
            code, out = self.run_main("--auto")
            self.assertEqual(code, 0, out)
            line = self.fresh_line(ledger, f"cos: fresh start; the conversation before this one is {sid}, transcript "
                                           f"{log}: search it with grep for an id when you need its detail, never read "
                                           f"it whole. Handoff: {HANDOFF}")
            self.assertEqual(self.c.keys, [("send", "/exit"), ("key", "enter"), ("send", line), ("key", "enter")])
            self.assertEqual(self.c.sid, FRESH)
            self.assertIn("lead-a: restarted on request on a new conversation", out)
            self.assertFalse(path.exists())
            self.t += 60
            self.run_main("--auto")
        self.assertEqual((self.told, self.popped, len(self.c.keys)), ([], [], 4))

    def test_a_fresh_start_with_no_transcript_on_disk_names_the_old_conversation_alone(self):
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            ledger = self.fresh(stack)
            sid = self.c.sid
            self.ask("--fresh", HANDOFF)
            self.c.log.unlink()
            self.c.log = None
            code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.c.typed, [self.fresh_line(
            ledger, f"cos: fresh start; the conversation before this one is {sid}. Handoff: {HANDOFF}")])

    def assert_fresh_down(self, runs):
        """A fresh reopen whose pane's shell runs as runs (fresh()'s) fails, and the human gets the line by hand."""
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            ledger = self.fresh(stack, runs)
            sid, log = self.c.sid, self.c.log
            self.ask("--fresh", HANDOFF)
            code, out = self.run_main()
        self.assertEqual(code, 1, out)
        line = self.fresh_line(ledger, f"cos: fresh start; the conversation before this one is {sid}, transcript "
                                       f"{log}: search it with grep for an id when you need its detail, never read "
                                       f"it whole. Handoff: {HANDOFF}")
        self.assertEqual(self.c.typed, [line])
        (text,) = self.popped
        self.assertEqual(text, f"cos restart-me --fresh: lead-a ({CONV}) asked to start on a new conversation; cos "
                               f"typed /exit to start it anew, but cos chief --fresh did not bring it back on a new "
                               f"conversation in {restart.START_S} s. By hand: {line}")

    def test_a_fresh_chief_back_on_its_old_conversation_pops_up_the_line(self):
        self.assert_fresh_down("old")

    def test_a_fresh_chief_on_a_conversation_chief_json_does_not_record_pops_up_the_line(self):
        self.assert_fresh_down("unrecorded")

    def test_a_fresh_chief_that_does_not_come_back_pops_up_the_line(self):
        self.assert_fresh_down("nothing")

    def test_a_fresh_request_after_a_restart_that_left_nothing_to_reload_is_asked(self):
        self.ask(NOTE)
        self.run_main("--auto")
        self.run_main("--auto")
        self.assertIn("nothing it reloads changed since", self.ask("again")[2])
        self.env["COS_ROLE"] = "chief"
        self.assertEqual(self.ask("--fresh", HANDOFF)[0], 0)
        self.assertTrue(self.request()["fresh"])
        self.assertEqual(self.ask("again")[0], 2)  # the receipt refuses a plain one, and the fresh one stays
        self.assertEqual((self.request()["note"], self.request().get("fresh")), (HANDOFF, True))
        self.assertEqual(self.ask("--force", "again")[0], 0)
        self.assertEqual((self.request()["note"], self.request().get("fresh")), ("again", None))

    def test_a_fresh_line_names_no_conversation_a_chief_was_launched_on_with_an_attached_resume(self):
        for spelling in (f"-r{self.c.sid}", f"-r={self.c.sid}"):
            with self.subTest(spelling):
                line = revive.chief_line("/l", {"cwd": "/", "args": [spelling, "--model", "opus"]}, None, "hi", "")
                argv = shlex.split(line.split(" && ", 1)[1])
                self.assertEqual(argv[argv.index("chief") + 1:], ["--model", "opus", "--fresh"])

    def test_a_restart_in_place_after_a_fresh_ask_still_starts_it_on_a_new_conversation(self):
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            ledger = self.fresh(stack)
            sid, log = self.c.sid, self.c.log
            self.ask("--fresh", HANDOFF)
            self.c.send("/restart")  # the human's, in its pane: the same process and conversation, a later startedAt
            self.c.key("enter")
            self.assertEqual(self.c.restarts, 1)
            code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.told, [])
        self.assertEqual(self.c.typed, [self.fresh_line(
            ledger, f"cos: fresh start; the conversation before this one is {sid}, transcript {log}: search it with "
                    f"grep for an id when you need its detail, never read it whole. Handoff: {HANDOFF}")])
        self.assertEqual(self.c.sid, FRESH)
        self.assertFalse(self.path().exists())

    def another_process(self, stack, ledger):
        """Record a second live process on the ledger's chief, as a `cos chief` that joined it in pane block:c does."""
        rec = json.loads((ledger / "chief.json").read_text())
        (ledger / "chief.json").write_text(json.dumps(dict(rec, procs=[*rec["procs"], {
            "pid": 202, "start": "t", "pane": "block:c", "session": None, "config": str(self.home)}])))
        stack.enter_context(mock.patch.object(restart, "alive", lambda pid, start: pid == 202 or self.up(pid)))

    def test_a_fresh_request_while_another_process_holds_the_ledger_leaves_the_chief_running_and_names_it(self):
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            self.another_process(stack, self.fresh(stack))
            self.ask("--fresh", HANDOFF)
            code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertEqual((self.c.keys, self.c.state, self.told), ([], "claude", []))
        (text,) = self.popped
        self.assertEqual(text, f"cos restart-me: lead-a ({CONV}) asked to restart and cos could not: pid 202, in pane "
                               "block:c, holds its ledger too, and `cos chief --fresh` refuses to start while it runs, "
                               "so cos typed nothing and left it running; exit pid 202, then have it ask again.")
        self.assertFalse(self.path().exists())

    def test_a_plain_request_while_another_process_holds_the_ledger_resumes_it(self):
        self.ask(NOTE)
        with ExitStack() as stack:
            ledger = self.as_chief(stack)
            self.another_process(stack, ledger)
            code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.c.typed, ["cd / && " + shlex.join([
            "env", f"CLAUDE_CONFIG_DIR={self.home}", f"COS_CHIEF_PROMPT={LINE}", f"LEDGER_DIR={ledger}", "cos", "chief",
            "--resume", self.c.sid])])
        self.assertEqual((self.told, self.popped), ([], []))

    def test_a_fresh_chief_that_outlives_its_exit_pops_up_the_line_to_run_once_its_shell_shows(self):
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            ledger = self.fresh(stack)
            sid, log = self.c.sid, self.c.log
            self.c.on_exit = "claude"  # /exit entered, and its process runs on
            self.ask("--fresh", HANDOFF)
            code, out = self.run_main()
        self.assertEqual(code, 1, out)
        self.assertEqual((self.c.keys, self.c.typed), ([("send", "/exit"), ("key", "enter")], []))
        line = self.fresh_line(ledger, f"cos: fresh start; the conversation before this one is {sid}, transcript "
                                       f"{log}: search it with grep for an id when you need its detail, never read "
                                       f"it whole. Handoff: {HANDOFF}")
        (text,) = self.popped
        self.assertEqual(text, f"cos restart-me --fresh: lead-a ({CONV}) asked to start on a new conversation; cos "
                               f"typed /exit to start it anew, but it has not exited after {restart.EXIT_S} s; once its "
                               f"pane shows its shell, run by hand: {line}")

    def test_after_a_fresh_start_a_plain_ask_from_the_new_conversation_is_refused_until_forced(self):
        self.env["COS_ROLE"] = "chief"
        with ExitStack() as stack:
            self.fresh(stack)
            self.ask("--fresh", HANDOFF)
            self.assertEqual(self.run_main("--auto")[0], 0)
            self.env["CLAUDE_CODE_SESSION_ID"] = FRESH
            code, _, err = self.ask("again")
            self.assertEqual(code, 2)
            self.assertIn("nothing it reloads changed since", err)
            self.assertEqual(self.ask("--force", "again")[0], 0)
            self.assertEqual(self.request()["conv"], f"claude-code:{FRESH}")

    def test_a_request_reopens_an_idle_chief_on_its_conversation_with_its_note(self):
        self.assertEqual(self.ask(NOTE)[0], 0)
        with ExitStack() as stack:
            ledger = self.as_chief(stack)
            code, out = self.run_main("--auto")
            self.assertEqual(code, 0, out)
            line = "cd / && " + shlex.join(["env", f"CLAUDE_CONFIG_DIR={self.home}", f"COS_CHIEF_PROMPT={LINE}",
                                            f"LEDGER_DIR={ledger}", "cos", "chief", "--resume", self.c.sid])
            self.assertEqual(self.c.typed, [line])
            self.assertEqual(self.c.keys, [("send", "/exit"), ("key", "enter"), ("send", line), ("key", "enter")])
            self.assertIn("lead-a: restarted on request", out)
            self.assertFalse(self.path().exists())
            self.t += 60
            self.run_main("--auto")
        self.assertEqual((self.told, self.popped, len(self.c.keys)), ([], [], 4))
        (self.home / "sessions" / f"{self.c.pid}.json").write_text(json.dumps(self.c.registry()))  # its new process
        self.assertIn("nothing it reloads changed since", self.ask("again")[2])

    def test_a_chief_back_on_another_version_than_the_installed_one_is_done_and_says_so(self):
        self.ask(NOTE)
        with ExitStack() as stack:
            self.as_chief(stack)
            stack.enter_context(mock.patch.object(restart, "installed", lambda: "2.1.334"))  # it lands on NEW
            code, out = self.run_main("--auto")
        self.assertEqual(code, 0, out)
        self.assertIn(f"lead-a: restarted on request: it came back on Claude Code {NEW}, not 2.1.334", out)
        self.assertEqual((len(self.c.typed), self.popped), (1, []))
        self.assertFalse(self.path().exists())

    def test_a_busy_chief_with_a_request_gets_no_key(self):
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
        self.run_main("--auto")
        self.assertEqual((self.c.restarts, self.told), (1, [(CONV, LINE)]))
        self.assertFalse(self.path().exists())

    def test_on_the_installed_version_only_a_new_started_at_counts_as_restarted(self):
        self.c.version = NEW
        self.c.key = lambda name: self.c.keys.append(("key", name))  # /restart is never entered
        self.ask(NOTE)
        _, out = self.run_main("--auto")
        self.assertIn("not restarted on request: still not restarted after", out)
        self.assertEqual((self.told, len(self.request()["tries"])), ([], 1))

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

    def test_a_note_reason_does_not_take_is_sent_again_next_pass_and_alerts_at_the_ttl(self):
        self.ask(NOTE)
        self.run_main("--auto")
        with mock.patch.object(restart, "tell", lambda conv, text: (self.told.append((conv, text)), False)[1]):
            code, out = self.run_main("--auto")
            self.assertEqual((code, self.c.restarts, self.popped), (0, 1, []))
            self.assertIn("lead-a: its restart-me note did not go over Reason; the next pass tries again", out)
            self.assertLess(self.request()["started"], self.c.started)  # restarted, its request kept
            self.t += restart.REQUEST_TTL_S
            self.run_main("--auto")
        self.assertEqual((self.told, self.c.restarts), ([(CONV, LINE)] * 2, 1))
        self.assertEqual(len(self.popped), 1)
        self.assertIn("it restarted, but its note reached nobody over Reason", self.popped[0])
        self.assertFalse(self.path().exists())

    def test_no_note_sends_that_it_restarted(self):
        self.ask()
        self.run_main("--auto")
        self.run_main("--auto")
        self.assertEqual(self.told, [(CONV, f"cos: restarted onto {NEW}.")])

    def test_a_restart_that_landed_after_its_pass_stopped_waiting_gets_its_note_next_pass(self):
        self.ask(NOTE)
        self.c.started, self.c.version = self.c.started + 1, NEW  # /restart landed after the pass gave up waiting
        self.run_main("--auto")
        self.assertEqual((self.c.keys, self.told), ([], [(CONV, LINE)]))
        self.assertFalse(self.path().exists())

    def test_a_refusal_the_transcript_gains_once_the_restart_landed_is_no_reply(self):
        real = self.c.key

        def key(name):
            real(name)
            if self.c.restarts == 1 and PINNED[:20] not in self.c.log.read_text():  # an old reply written anew
                self.c.record({"type": "system", "content": PINNED})
        self.c.key = key
        self.ask(NOTE)
        _, out = self.run_main("--auto")
        self.assertEqual(self.c.restarts, 1)
        self.assertIn("lead-a: restarted on request", out)
        self.assertEqual(self.popped, [])

    def test_a_newer_prompt_drops_the_request_and_alerts_nobody(self):
        self.ask(NOTE)
        self.says({"type": "user", "timestamp": iso(self.t + 10), "message": {"role": "user", "content": "do Y now"},
                   "origin": {"kind": "human"}})
        _, out = self.run_main("--auto")
        self.assertIn(f"{CONV}: dropped its restart-me request: a newer prompt reached it after it asked: 'do Y now'",
                      out)
        self.assertEqual((self.c.keys, self.told, self.popped, self.chief), ([], [], [], []))
        self.assertFalse(self.path().exists())

    def test_lines_that_bring_no_new_prompt_leave_the_request(self):
        self.says({"type": "user", "timestamp": iso(self.t - 5), "message": {"role": "user", "content": "do X"}})
        self.ask(NOTE)
        later = iso(self.t + 10)
        for entry in (
                {"type": "user", "message": {"role": "user", "content": [  # its own restart-me's result
                    {"type": "tool_result", "tool_use_id": "t1", "content": "cos restart-me: asked."}]}},
                {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}},
                {"type": "user", "isMeta": True, "origin": {"kind": "peer"}, "message": {  # a Reason message
                    "role": "user", "content": "Another Claude session sent a message:\n<reason-message>hi"}},
                {"type": "user", "message": {"role": "user", "content": "<command-name>/remote-control</command-name>"}},
                {"type": "user", "message": {"role": "user", "content": "<local-command-stdout>Remote Control "
                                                                        "disconnected.</local-command-stdout>"}},
                {"type": "user", "message": {"role": "user", "content": "<task-notification>\n<task-id>b1</task-id>"}},
                {"type": "user", "timestamp": iso(self.t - 1), "message": {"role": "user", "content": "queued before"}}):
            self.says({"timestamp": later, **entry})
        _, out = self.run_main("--auto")
        self.assertIn("lead-a: restarted on request", out)
        self.assertEqual(self.c.restarts, 1)

    def test_its_own_failed_restart_is_no_newer_prompt(self):
        self.c.refusal = "Can't restart while a background shell runs."
        self.ask(NOTE)
        _, out = self.run_main("--auto")  # /restart entered and refused: the transcript gains <command-name>
        self.assertIn("not restarted on request: still not restarted after", out)
        self.assertIn("<command-name>/restart", self.c.log.read_text())
        self.c.refusal = None
        self.t += 60
        self.run_main("--auto")
        self.assertEqual((self.c.restarts, len(self.request()["tries"])), (1, 2))

    def test_a_lead_with_remote_control_or_no_folder_gets_no_key_and_its_chief_is_told_at_once(self):
        self.lead = ("/state/cos-x", {"id": "t1", "lead": "lead-a"})
        for case, want in (("remote", "Remote Control is connected, which /restart refuses"),
                           ("orphan", "is gone, so it is orphaned; close it")):
            with self.subTest(case):
                self.c.rc, self.c.cwd, self.chief = case == "remote", str(self.tmp / "gone") if case == "orphan" else None, []
                self.ask(NOTE)
                _, out = self.run_main("--auto")
                (ledger, text), = self.chief
                self.assertIn(f"cos restart-me: lead-a ({CONV}) asked to restart and cos could not: ", text)
                self.assertIn(want, text)
                self.assertEqual((self.c.keys, self.popped), ([], []))
                self.assertFalse(self.path().exists())

    def test_a_chief_with_remote_control_is_reopened_and_keeps_it(self):
        self.c.rc = True
        self.ask(NOTE)
        with ExitStack() as stack:
            self.as_chief(stack)
            _, out = self.run_main("--auto")
        self.assertIn("lead-a: restarted on request", out)
        self.assertEqual((len(self.c.typed), self.told), (1, []))
        self.assertNotIn(("send", "/remote-control"), self.c.keys)

    def test_a_chief_no_chief_json_names_waits_with_no_key_and_is_given_up_at_its_ttl(self):
        self.env["COS_ROLE"] = "chief"  # a ps that timed out, or a chief.lock chief
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []):
            _, out = self.run_main("--auto")
            self.assertIn("lead-a: restart-me waits: no ledger's chief.json names its process, so cos cannot reopen it",
                          out)
            self.t += restart.REQUEST_TTL_S
            self.run_main("--auto")
        self.assertEqual(self.c.keys, [])
        (text,) = self.popped
        self.assertIn("not restarted within 30 min", text)
        self.assertFalse(self.path().exists())

    def test_a_chief_whose_chief_json_records_no_pane_waits_with_no_key(self):
        self.ask(NOTE)
        with ExitStack() as stack:
            ledger = self.as_chief(stack)
            rec = json.loads((ledger / "chief.json").read_text())
            rec["procs"][0]["pane"] = rec["pane"] = None
            (ledger / "chief.json").write_text(json.dumps(rec))
            _, out = self.run_main("--auto")
        self.assertIn("lead-a: restart-me waits: its chief.json records no pane, so cos cannot reopen it", out)
        self.assertEqual((self.c.keys, self.popped), ([], []))
        self.assertTrue(self.path().exists())

    def test_a_launch_restart_cannot_carry_over_alerts_at_once(self):
        self.c.pinned = True
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []):
            for _ in range(2):
                self.run_main("--auto")
                self.t += 60
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])
        self.assertEqual(len(self.popped), 1)
        self.assertIn(f"asked to restart and cos could not: {restart.FLAGS}", self.popped[0])
        self.assertFalse(self.path().exists())

    def test_a_launch_restart_cannot_carry_over_is_not_tried_again_while_nobody_is_reached(self):
        self.c.pinned, self.popup_ok = True, False
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []):
            for reached in (False, False, True):
                self.popup_ok = reached
                self.run_main("--auto")
                self.t += 60
        self.assertEqual(self.c.keys, [("send", "/restart"), ("key", "enter")])
        self.assertEqual(len(self.popped), 3)
        for text in self.popped:
            self.assertIn(f"asked to restart and cos could not: {restart.FLAGS}", text)
        self.assertFalse(self.path().exists())

    def test_a_restart_that_left_nothing_to_reload_is_refused_until_something_changed(self):
        self.ask(NOTE)
        self.run_main("--auto")
        self.run_main("--auto")
        code, _, err = self.ask("again")
        self.assertEqual(code, 2)
        self.assertIn(f"already restarted onto {NEW} at ", err)
        self.assertIn("nothing it reloads changed since", err)
        self.assertFalse(self.path().exists())
        with mock.patch.object(restart, "installed", lambda: "2.1.334"):
            self.assertEqual(self.ask("again")[0], 0)
        self.path().unlink()
        settings = self.home / "settings.json"
        os.utime(settings, (settings.stat().st_atime, settings.stat().st_mtime + 1))
        self.assertEqual(self.ask("again")[0], 0)

    def test_force_asks_again_after_a_change_the_receipt_does_not_see(self):
        self.ask(NOTE)
        self.run_main("--auto")
        self.run_main("--auto")
        code, _, err = self.ask("again")  # a hook script edited, say
        self.assertEqual(code, 2)
        self.assertIn("`cos restart-me --force`", err)
        self.assertEqual(self.ask("--force", "again")[0], 0)
        self.assertEqual(self.request()["note"], "again")

    def test_a_request_asked_again_while_a_pass_sends_the_old_note_is_kept(self):
        self.ask(NOTE)
        self.run_main("--auto")

        def tell(conv, text):  # the session, back, asks again before the pass removes its old request
            self.told.append((conv, text))
            return self.ask("--force", "next")[0] == 0
        with mock.patch.object(restart, "tell", tell):
            _, out = self.run_main("--auto")
        self.assertEqual(self.told, [(CONV, LINE)])
        self.assertEqual((self.request()["note"], self.request()["started"]), ("next", self.c.started))
        self.assertIn(f"{CONV}: its restart-me request changed while this pass acted on it; the next pass takes it", out)

    def test_a_session_under_its_own_config_dir_is_restarted_by_a_pass_under_another(self):
        with ExitStack() as stack:
            self.own_config(stack)
            self.assertEqual(self.ask(NOTE)[0], 0)
            _, out = self.serve("--auto")
            self.assertIn("lead-a: restarted on request; its note goes over Reason on the next pass", out)
            self.serve("--auto")
            self.assertEqual((self.c.restarts, self.told), (1, [(CONV, LINE)]))
            self.assertIn("nothing it reloads changed since", self.ask("again")[2])

    def test_a_newer_prompt_in_its_own_config_dir_drops_the_request(self):
        with ExitStack() as stack:
            self.own_config(stack)
            self.ask(NOTE)
            self.says({"type": "user", "timestamp": iso(self.t + 10), "message": {"role": "user", "content": "do Y"}})
            _, out = self.serve("--auto")
        self.assertIn("dropped its restart-me request: a newer prompt reached it after it asked: 'do Y'", out)
        self.assertEqual(self.c.keys, [])

    def test_cap_failed_tries_clear_the_request_and_alert_once(self):
        self.c.key = lambda name: self.c.keys.append(("key", name))  # /restart is never entered
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []):  # no stale pass once it is dropped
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
                stack.enter_context(mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: []))
                self.ask(NOTE)
                path = self.path()
                if gone == "registry":
                    stack.enter_context(mock.patch.object(restart, "registry", lambda pid, config=None: None))
                else:
                    stack.callback(setattr, self.c, "sid", self.c.sid)
                    self.c.sid = "5e551011-0000-4000-8000-00000000c1ea"  # a /clear
                _, out = self.run_main("--auto")
                self.assertIn("dropped its restart-me request: its session is gone", out)
                self.assertFalse(path.exists())
        self.assertEqual(self.c.keys, [])

    def test_dry_run_and_another_name_type_and_write_nothing(self):
        self.ask(NOTE)
        before = self.path().read_text()
        _, out = self.run_main("--dry-run")
        self.assertIn("lead-a: would restart on request", out)
        _, out = self.run_main("--name", "someone-else")
        self.assertEqual((self.c.keys, self.path().read_text()), ([], before))

    def test_name_takes_the_request_from_its_workers_pane(self):
        self.pane["name"] = "w1"  # rex-agents' name for it; its registry's is lead-a
        self.ask(NOTE)
        self.run_main("--name", "w1")
        self.assertEqual(self.c.restarts, 1)

    def test_without_rex_agents_requests_are_still_answered(self):
        self.ask(NOTE)
        with mock.patch.object(effects, "live_workers", lambda env=None, timeout=None: None), mock.patch("sys.stderr", io.StringIO()):
            code, _ = self.run_main("--auto")
        self.assertEqual((code, self.c.restarts), (1, 1))


class Killed(BaseException):
    """What ends a pass where a SIGKILL would, past every handler cos has."""


class Down(Chiefs):
    """A pass killed while it reopens a chief, then later passes, a minute apart."""
    CASES = {"fresh": ("--fresh", HANDOFF), "plain": (NOTE,), "stale": None}
    WANT = {"fresh": HANDOFF, "plain": LINE, "stale": f"cos: restarted onto {NEW}."}

    def begin(self, case, pane="shell"):
        """The pane's chief with case's request, if any, on a machine where a chief that exits leaves the registry and
        cos chief records the process it starts. pane: what its /exit leaves there: "shell", "gone", "claude" (its own
        process, still exiting), "slow" (the same, gone 2 sleeps later), or "fails", a shell where the line brings no
        chief back."""
        self.doCleanups()
        self.setUp()
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.env["COS_ROLE"] = "chief"
        self.ledger = self.fresh(stack)
        self.fails, self.slow = pane == "fails", 2 if pane == "slow" else None
        self.c.on_exit = {"fails": "shell", "slow": "claude"}.get(pane, pane)
        self.owed = self.ledger / "chief.reopen.json"
        self.chief_json(procs=[{"pid": self.c.pid, "start": "s", "pane": "block:b", "session": "session:s",
                                "config": str(self.home)}])
        kept, real = restart.registry, self.c.key
        stack.enter_context(mock.patch.object(
            restart, "registry", lambda pid, config=None: kept(pid, config) if self.up(pid) else None))

        def key(name):
            if self.fails and self.c.state == "shell":
                self.c.keys.append(("key", name))
                self.c.typed.append(self.c.shell)
                self.c.shell = ""
                return
            pid = self.c.pid
            real(name)
            if self.c.pid != pid:
                self.chief_json(procs=[{"pid": self.c.pid, "start": "s", "pane": "block:b", "config": str(self.home)}])
        self.c.key = key
        self.panes, self.steps, self.die = [], [], set()
        for where, name in ((restart, "sleep"), (restart, "rex_send"), (restart, "rex_key"), (restart, "popup"),
                            (restart, "store"), (effects, "husk"), (Path, "unlink")):
            stack.enter_context(mock.patch.object(where, name, self.step(name, getattr(where, name))))
        if self.CASES[case]:
            self.assertEqual(self.ask(*self.CASES[case])[0], 0)
        self.steps.clear()

    def step(self, name, real):
        """real, which ends the pass instead when its place among the steps taken is in self.die."""
        def run(*args, **kwargs):
            self.steps.append(name)
            if len(self.steps) - 1 in self.die:
                raise Killed
            if name in ("husk", "rex_send", "rex_key"):
                self.panes.append(args[0])
            if name == "sleep" and self.slow and ("key", "enter") in self.c.keys:
                self.slow -= 1
                self.c.state = self.c.state if self.slow else "shell"
            return real(*args, **kwargs)
        return run

    def chief_json(self, **fields):
        path = self.ledger / "chief.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **fields}))

    def run_pass(self):
        """The output of one pass, or None when it was killed."""
        try:
            return self.run_main("--auto")[1]
        except Killed:
            return None
        finally:
            self.t += 60

    def kill_after_exit(self, case="fresh", pane="shell"):
        """begin(case, pane), and its pass killed at the first step after it entered /exit."""
        self.begin(case, pane)
        real = self.c.key

        def key(name):
            real(name)
            if name == "enter" and not self.c.typed:
                self.die = {len(self.steps)}
        self.c.key = key
        with mock.patch.object(restart, "alive", lambda pid, start: self.step("alive", self.up)(pid)):
            self.assertIsNone(self.run_pass())
        self.c.key, self.die = real, set()
        self.assertEqual((self.c.keys, self.popped), ([("send", "/exit"), ("key", "enter")], []))

    def assert_told(self, why):
        """One pop-up with why and the line, no key after /exit's, and the record gone, on every pass after."""
        for _ in range(3):
            self.run_pass()
        (text,) = self.popped
        self.assertIn(why, text)
        self.assertIn(f"By hand: cd {shlex.quote(str(self.tmp / 'my repo'))} && env ", text)
        self.assertIn(HANDOFF, text)
        self.assertEqual((len(self.c.keys), self.c.typed, self.owed.exists()), (2, [], False))

    def test_the_pass_after_one_killed_once_exit_was_entered_brings_the_chief_back_with_its_prompt(self):
        for case, want in self.WANT.items():
            with self.subTest(case):
                self.kill_after_exit(case)
                self.assertEqual(self.c.state, "shell")
                self.chief_json(pane="block:z", procs=[{"pid": self.c.pid, "start": "s", "pane": "block:y"}])

                self.assertIn("cos-x: the chief an earlier pass was restarting is back", self.run_pass())
                (line,) = self.c.typed
                self.assertIn(want, line)
                self.assertTrue(line.endswith(" --fresh" if case == "fresh" else f" --resume {CONV.split(':')[1]}"))
                self.assertEqual([p for p in self.panes if p != self.here], [])
                self.run_pass()
                self.assertEqual((self.c.state, len(self.c.keys), self.popped, self.owed.exists()),
                                 ("claude", 4, [], False))

    def settle(self, case, pane, die):
        """begin(case, pane), then 16 passes, the steps in die killing theirs; how often the human may be told: twice
        when a kill fell between a pop-up and its record's removal."""
        self.begin(case, pane)
        self.die, most, kills = die, 1, 0
        for _ in range(16):
            told = len(self.popped)
            if self.run_pass() is None:
                kills += 1
                most += self.steps[-1] == "unlink" and len(self.popped) > told
        self.assertEqual(kills, len(die))
        return most

    def test_killed_at_each_step_the_chief_is_back_or_the_human_has_the_line(self):
        with mock.patch.multiple(restart, EXIT_S=2, START_S=2):  # fewer steps to kill at
            for case, pane in itertools.product(self.WANT, ("shell", "slow", "gone", "fails")):
                self.begin(case, pane)
                self.run_pass()
                self.assertFalse(self.owed.exists())  # a pass that was not killed leaves no record
                entered, count = self.steps.index("rex_key") + 1, len(self.steps)
                self.settle(case, pane, {entered})
                both = len(self.steps)  # those of the killed pass, then of the ones that finish it
                for die in [{n} for n in range(count)] + [{entered, n} for n in range(entered + 1, both)]:
                    with self.subTest(case=case, pane=pane, die=sorted(die)):
                        most = self.settle(case, pane, die)
                        lines = [text for what, text in self.c.keys if what == "send" and text != "/exit"]
                        self.assertFalse(self.owed.exists())
                        self.assertLessEqual(len(lines), 1)
                        self.assertIn(self.c.typed, ([], lines))
                        if self.c.state == "claude":
                            self.assertEqual((self.popped, len(lines)), ([], 1))
                            self.assertIn(self.WANT[case], lines[0])
                        else:
                            self.assertIn(len(self.popped), range(1, most + 1))
                            self.assertIn(self.WANT[case], self.popped[0])

    def test_a_pane_that_shows_no_shell_or_is_gone_gets_no_key(self):
        for case, husk in (("another program in front", False), ("a pane Rex cannot read", None)):
            with self.subTest(case):
                self.kill_after_exit()
                with mock.patch.object(effects, "husk", lambda pane: husk):
                    self.assert_told("its pane shows no shell to reopen it in")

    def test_a_line_rex_could_not_type_gets_no_enter(self):
        with mock.patch.object(effects, "run", lambda *argv, **kw: (True, "", "")):
            self.assertTrue(REAL_REX_SEND(self.pane, "x"))
        self.kill_after_exit()
        with mock.patch.object(restart, "rex_send", REAL_REX_SEND), mock.patch.object(
                effects, "run", lambda *argv, **kw: (False, "", "no such block")):
            self.assert_told("cos chief --fresh did not bring it back on a new conversation")

    def test_another_claude_code_in_its_pane_gets_no_key(self):
        self.kill_after_exit()
        self.c.state, self.c.pid, self.c.sid = "claude", 303, "5e551011-0000-4000-8000-0000000000ff"
        self.assert_told("its pane shows no shell to reopen it in")

    def test_the_line_is_typed_until_the_limit_and_never_after(self):
        self.kill_after_exit()
        self.t = json.loads(self.owed.read_text())["at"] + restart.OWED_S - 1
        self.run_pass()
        self.assertEqual((self.c.state, self.popped), ("claude", []))
        self.kill_after_exit()
        self.t = json.loads(self.owed.read_text())["at"] + restart.OWED_S + 1
        self.assert_told("that was over 5 min ago")

    def test_a_shell_that_shows_after_the_limit_gets_no_line(self):
        self.kill_after_exit(pane="gone")
        written = json.loads(self.owed.read_text())["at"]
        self.t = written + restart.OWED_S - 5
        with mock.patch.object(effects, "husk", lambda pane: self.t > written + restart.OWED_S):
            self.assert_told("that was over 5 min ago")

    def test_a_chief_already_running_again_elsewhere_is_left_alone_and_nobody_is_told(self):
        self.kill_after_exit()
        self.chief_json(procs=[{"pid": 202, "start": "t", "pane": "block:c", "config": str(self.home)}])
        kept = restart.registry
        with mock.patch.object(restart, "alive", lambda pid, start: pid == 202), mock.patch.object(
                restart, "registry", lambda pid, config=None: dict(
                    self.c.registry(), pid=202, version=NEW) if pid == 202 else kept(pid, config)):
            self.run_pass()
        self.assertEqual((len(self.c.keys), self.popped, self.owed.exists()), (2, [], False))

    def test_a_line_already_typed_is_waited_on_and_then_the_human_has_it(self):
        for comes_up in (True, False):
            with self.subTest(comes_up=comes_up):
                self.begin("fresh", "fails")
                self.run_pass()
                after_line = [n for n, step in enumerate(self.steps) if step == "rex_key"][1] + 1
                self.begin("fresh", "fails")
                self.die = {after_line}
                self.assertIsNone(self.run_pass())
                self.assertEqual(len(self.c.typed), 1)
                slept = restart.sleep

                def sleep(s):
                    slept(s)
                    if comes_up and self.c.state == "shell":
                        self.c.state, self.c.pid = "claude", 404
                        self.chief_json(procs=[{"pid": 404, "start": "s", "pane": "block:b", "config": str(self.home)}])
                with mock.patch.object(restart, "sleep", sleep):
                    self.run_pass()
                self.assertEqual((len(self.c.typed), self.owed.exists()), (1, False))
                self.assertEqual(["a pass typed its line, maybe still on its prompt, and ended before it was back. "
                                  "By hand: " in text for text in self.popped], [] if comes_up else [True])

    def test_a_chief_starting_elsewhere_is_waited_on_before_its_registry_lists_it(self):
        self.kill_after_exit()
        self.chief_json(procs=[{"pid": 202, "start": "t", "pane": "block:c", "config": str(self.home)}])
        listed, kept = self.t + 5, restart.registry
        with mock.patch.object(restart, "alive", lambda pid, start: pid == 202), mock.patch.object(
                restart, "registry", lambda pid, config=None: dict(self.c.registry(), pid=202, version=NEW)
                if pid == 202 and self.t > listed else kept(pid, config)):
            self.run_pass()
        self.assertEqual((len(self.c.keys), self.popped, self.owed.exists()), (2, [], False))

    def test_a_chief_still_exiting_is_left_to_the_next_pass_and_gets_no_second_exit(self):
        self.kill_after_exit(pane="claude")
        self.assertIn("it has not exited yet, so the next pass looks again", self.run_pass())
        self.assertEqual((len(self.c.keys), self.popped, self.owed.exists()), (2, [], True))
        self.c.state = "shell"
        self.run_pass()
        self.assertEqual((self.c.state, len(self.c.typed), self.popped), ("claude", 1, []))

    def test_a_chief_another_pass_is_bringing_back_gets_its_line_once(self):
        self.kill_after_exit()
        with open(self.ledger / "chief.reopen.lock", "a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.run_pass()
            self.assertEqual((len(self.c.keys), self.popped, self.owed.exists()), (2, [], True))
        real, seen = self.c.send, []

        def send(text):
            real(text)
            seen.append(restart.finish(str(self.ledger), NEW))
        self.c.send = send
        self.run_pass()
        self.assertEqual((seen, len(self.c.typed), self.popped, self.owed.exists()), ([False], 1, [], False))

    def test_a_record_that_does_not_parse_gets_the_pop_up_and_no_key(self):
        for cut in (lambda text: text[:len(text) // 2], lambda text: "[]",
                    lambda text: json.dumps({"line": json.loads(text)["line"]})):
            self.kill_after_exit()
            self.owed.write_text(cut(self.owed.read_text()))
            torn = self.owed.read_bytes()
            with self.subTest(torn[:20]):
                self.run_pass()
                self.run_pass()
                (text,) = self.popped
                self.assertIn(f"its record does not parse: {torn!r}. If it is down, by hand: "
                              f"cd {shlex.quote(str(self.tmp / 'my repo'))} && env CLAUDE_CONFIG_DIR={self.home} "
                              f"COS_CHIEF_PROMPT= LEDGER_DIR={self.ledger} cos chief --model opus --resume {self.c.sid}",
                              text)
                self.assertEqual((len(self.c.keys), self.owed.exists()), (2, False))

    def test_no_pass_types_the_line_once_the_human_was_told_to(self):
        self.kill_after_exit(pane="gone")
        real = restart.popup

        def popup(text):
            self.die = {len(self.steps) + 1}  # the record's removal
            return real(text)
        with mock.patch.object(restart, "popup", popup):
            self.assertIsNone(self.run_pass())
        self.c.state = "shell"
        self.run_pass()
        self.assertEqual((len(self.popped), self.c.typed, self.owed.exists()), (2, [], False))
        self.assertEqual(*self.popped)

    def full(self, when=lambda rec: True):
        """The ledger's disk full for each record when() picks."""
        real = restart.store

        def store(path, rec):
            if path == self.owed and when(rec):
                raise OSError(errno.ENOSPC, "No space left on device")
            real(path, rec)
        return mock.patch.object(restart, "store", store)

    def test_an_exit_whose_record_cannot_be_written_gets_no_key_and_the_human_the_line(self):
        for case, want in self.WANT.items():
            with self.subTest(case):
                self.begin(case)
                with self.full():
                    self.run_pass()
                self.assertEqual((self.c.keys, self.c.composer, self.c.state), ([], "", "claude"))
                (text,) = self.popped
                self.assertIn("cos could not write its record in the ledger, so it went no further. Exit it, then run by "
                              "hand: cd ", text)
                self.assertIn(want, text)
                self.assertFalse(self.owed.exists())

    def test_a_line_whose_mark_cannot_be_written_is_not_typed_then_or_later(self):
        for case, want in self.WANT.items():
            with self.subTest(case):
                self.begin(case, "fails")
                self.popup_ok = False
                with self.full(lambda rec: rec["why"]):
                    self.run_pass()
                (text,) = self.popped
                self.assertIn("so it went no further. By hand: cd ", text)
                self.assertIn(want, text)
                self.popup_ok = True
                self.run_pass()
                self.assertEqual((self.c.keys, self.c.typed), ([("send", "/exit"), ("key", "enter")], []))
                self.assertFalse(self.owed.exists())

    def test_a_pop_up_whose_mark_cannot_be_written_leaves_nothing_to_type_after_a_kill(self):
        self.kill_after_exit(pane="gone")
        real = restart.popup

        def popup(text):
            real(text)
            raise Killed
        with self.full(), mock.patch.object(restart, "popup", popup):
            self.assertIsNone(self.run_pass())
        self.assertFalse(self.owed.exists())
        self.c.state = "shell"
        self.run_pass()
        self.assertEqual((len(self.popped), len(self.c.keys)), (1, 2))

    def test_a_chief_still_exiting_after_the_limit_gives_the_human_the_line(self):
        self.kill_after_exit("plain", pane="claude")
        self.t += restart.OWED_S
        with mock.patch.object(restart, "registry", lambda pid, config=None: None):  # it left the registry
            self.run_pass()
        (text,) = self.popped
        self.assertIn(f"it has not exited after {restart.EXIT_S} s; once its pane shows its shell, run by hand: cd ", text)
        self.assertIn(LINE, text)
        self.assertEqual((len(self.c.keys), self.owed.exists()), (2, False))

    def test_a_pop_up_that_reaches_nobody_is_sent_again_on_the_next_pass(self):
        self.kill_after_exit(pane="gone")
        self.popup_ok = False
        self.run_pass()
        self.assertTrue(self.owed.exists())
        self.popped.clear()
        self.popup_ok = True
        self.assert_told("its pane shows no shell to reopen it in")

    def test_an_exit_that_was_not_entered_leaves_no_record(self):
        self.begin("fresh")
        self.c.after_type = lambda c: setattr(c, "status", "busy")
        self.assertIn("not restarted on request: after typing /exit, it is busy", self.run_pass())
        self.assertFalse(self.owed.exists())
        self.begin("fresh")
        self.c.composer = "half a thought"  # refused before any key, so no step of it writes a record
        self.run_pass()
        self.assertEqual(self.c.keys, [])
        for n in range(len(self.steps)):
            self.begin("fresh")
            self.c.composer, self.die = "half a thought", {n}
            self.run_pass()
            self.assertFalse(self.owed.exists(), n)


if __name__ == "__main__":
    import unittest
    unittest.main()
