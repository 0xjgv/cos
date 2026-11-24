"""Covers cos/teammate.py: the Reason message parse, one loop per name, redelivered ids skipped, the `claude -p`
run fenced to the teammate's directory, a served message answered and logged, `locate` (refusals and a worktree
resolving to the main checkout), `cos teammate new` and `cos teammates`' listing."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import teammate  # noqa: E402
from cos.bin import profiles  # noqa: E402

LISTEN_OUTPUT = """<reason-message from="me/cos-corgea-2" agent="claude-code" repo="x/y" reply_to="01PREV" id="01ABC">
which db holds company 34?
second line
</reason-message>
From me's agent. Reply if useful with send_message to "me/cos-corgea-2".
"""
SONNET = profiles.parse_harness("claude:sonnet:high")


def write_profile(path, frontmatter, body="## Role\n"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{frontmatter}---\n{body}")
    return path


class StateTest(unittest.TestCase):
    """A temp state root for the test."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        patch = mock.patch.dict(os.environ, COS_STATE=str(self.tmp / "state"))
        patch.start()
        self.addCleanup(patch.stop)

    def serve(self, name):
        """Run serve until the stubs stop it, closing the lock it took as its exit would."""
        locks, acquire = [], teammate.acquire
        with mock.patch.object(teammate, "acquire", side_effect=lambda n: locks.append(acquire(n)) or locks[-1]), \
                mock.patch.object(teammate.signal, "signal"), self.assertRaises(StopIteration):
            try:
                teammate.serve(name)
            finally:
                for lock in locks:
                    lock.close()


class ParseTest(unittest.TestCase):
    def test_reads_id_sender_and_multiline_body(self):
        self.assertEqual(
            teammate.parse(LISTEN_OUTPUT),
            ("01ABC", "me/cos-corgea-2", "which db holds company 34?\nsecond line"),
        )

    def test_timeout_prints_no_message(self):
        self.assertIsNone(teammate.parse("no message within 3000 s\n"))


class LockTest(StateTest):
    def test_one_loop_per_name_and_release_on_close(self):
        self.assertIsNone(teammate.pid_of("ds"))
        first = teammate.acquire("ds")
        self.assertIsNotNone(first)
        self.assertIsNone(teammate.acquire("ds"))
        self.assertIsNotNone(teammate.acquire("ds-old"))
        self.assertEqual(teammate.pid_of("ds"), os.getpid())
        self.assertTrue((self.tmp / "state/teammates/ds/serve.lock").is_file())
        first.close()
        self.assertIsNone(teammate.pid_of("ds"))
        self.assertIsNotNone(teammate.acquire("ds"))


class HandledTest(unittest.TestCase):
    def test_redelivered_id_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "requests.jsonl"
            self.assertFalse(teammate.handled(log, "01ABC"))
            log.write_text(json.dumps({"id": "01ABC", "outcome": "answered"}) + "\n")
            self.assertTrue(teammate.handled(log, "01ABC"))
            self.assertFalse(teammate.handled(log, "01XYZ"))
            log.write_text(json.dumps({"id": "01ABC", "outcome": "undelivered"}) + "\n")
            self.assertFalse(teammate.handled(log, "01ABC"))


class AnswerTest(unittest.TestCase):
    def run_answer(self, home):
        ok = mock.Mock(returncode=0, stdout=json.dumps({"result": "ANSWER: 7", "total_cost_usd": 0.5}), stderr="")
        with mock.patch.object(teammate.subprocess, "run", return_value=ok) as run:
            got = teammate.answer(home, "CONTRACT\n\nROLE", SONNET, "me/cos", "how many?")
        self.assertEqual(got, ("ANSWER: 7", 0.5))
        return run.call_args.args[0], run.call_args.kwargs

    def test_run_loads_only_the_teammates_mcp_servers(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".mcp.json").write_text("{}")
            args, _ = self.run_answer(home)
            self.assertEqual(args[args.index("--mcp-config") + 1], str(home / ".mcp.json"))
            self.assertIn("--strict-mcp-config", args)

    def test_run_is_fenced_to_its_memory_directory_with_the_profiles_harness_and_terms(self):
        home = Path("/x/teammates/data-scientist")
        args, kwargs = self.run_answer(home)
        flag = lambda name: args[args.index(name) + 1]
        settings = json.loads(flag("--settings"))
        self.assertEqual(settings["autoMemoryDirectory"], str(home / "memory"))
        self.assertIn("Read(~/.config/**)", settings["permissions"]["deny"])
        self.assertIn("--strict-mcp-config", args)
        self.assertNotIn("--mcp-config", args)
        self.assertEqual(flag("--permission-mode"), "dontAsk")
        self.assertEqual(settings["permissions"]["allow"], ["Edit(./memory/**)"])
        self.assertNotIn("--allowedTools", args)
        self.assertEqual(kwargs["cwd"], home)
        self.assertEqual((flag("--model"), flag("--effort")), ("claude-sonnet-5-5", "high"))
        self.assertIn("--append-system-prompt=CONTRACT\n\nROLE", args)
        self.assertIn("as your role says", flag("-p"))

    def test_a_failed_run_raises(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(teammate.subprocess, "run", return_value=bad), \
                self.assertRaisesRegex(RuntimeError, "claude -p exit 1: boom"):
            teammate.answer(Path("/x"), "T", SONNET, "me/cos", "q")


class ServeTest(StateTest):
    def test_each_message_is_answered_with_the_role_as_it_reads_then_and_logged(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md",
                                "description: Answers data questions.\nharness: claude:sonnet:high\n", "## Role v1\n")
        second = LISTEN_OUTPUT.replace('id="01ABC"', 'id="01DEF"').replace("which db", "and which")
        listens, sends, answers = [LISTEN_OUTPUT, LISTEN_OUTPUT, second], [], []

        def run(command, **kwargs):
            if command[1] == "listen":
                if not listens:
                    raise StopIteration
                return mock.Mock(stdout=listens.pop(0), stderr="", returncode=0)
            sends.append((command, kwargs["input"]))
            return mock.Mock(returncode=0)

        def answer(home, terms, harness, sender, body):
            answers.append((home, terms, harness["model"], sender, body))
            profile.write_text(profile.read_text().replace("Role v1", "Role v2"))
            return f"ANSWER {len(answers)}", 0.25

        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=answer), \
                mock.patch.object(teammate.subprocess, "run", side_effect=run):
            self.serve("ds")

        contract = teammate.CONTRACT.read_text().rstrip("\n")
        self.assertEqual(answers, [
            (profile.parent, f"{contract}\n\n## Role v1\n", "claude-sonnet-5-5", "me/cos-corgea-2",
             "which db holds company 34?\nsecond line"),
            (profile.parent, f"{contract}\n\n## Role v2\n", "claude-sonnet-5-5", "me/cos-corgea-2",
             "and which holds company 34?\nsecond line")])
        self.assertEqual([(c[1:], text) for c, text in sends], [
            (["send", "me/cos-corgea-2", "--reply-to", "01ABC", "--from", "ds-inbox", "-"], "ANSWER 1"),
            (["send", "me/cos-corgea-2", "--reply-to", "01DEF", "--from", "ds-inbox", "-"], "ANSWER 2")])
        folder = self.tmp / "state/teammates/ds"
        log = [json.loads(line) for line in (folder / "requests.jsonl").read_text().splitlines()]
        self.assertEqual([(e["id"], e["from"], e["outcome"], e["cost_usd"]) for e in log],
                         [("01ABC", "me/cos-corgea-2", "answered", 0.25), ("01DEF", "me/cos-corgea-2", "answered", 0.25)])
        self.assertEqual(json.loads((folder / "serving.json").read_text()),
                         {"profile": str(profile), "address": "me/ds-inbox"})

    def test_a_failed_answer_sends_failed_and_logs_an_error(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        listens, sends = [LISTEN_OUTPUT], []

        def run(command, **kwargs):
            if command[1] == "listen":
                if not listens:
                    raise StopIteration
                return mock.Mock(stdout=listens.pop(0), stderr="", returncode=0)
            sends.append(kwargs["input"])
            return mock.Mock(returncode=0)

        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=RuntimeError("claude -p exit 1")), \
                mock.patch.object(teammate.subprocess, "run", side_effect=run):
            self.serve("ds")
        self.assertEqual(sends, ["FAILED: ds could not answer (claude -p exit 1). Ask again later."])
        log = json.loads((self.tmp / "state/teammates/ds/requests.jsonl").read_text())
        self.assertEqual(log["outcome"], "error")

    def test_an_unsent_reply_is_logged_undelivered_and_its_redelivery_answered_again(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        listens, send_codes, answers = [LISTEN_OUTPUT, LISTEN_OUTPUT], [1, 0], []

        def run(command, **kwargs):
            if command[1] == "listen":
                if not listens:
                    raise StopIteration
                return mock.Mock(stdout=listens.pop(0), stderr="", returncode=0)
            return mock.Mock(returncode=send_codes.pop(0))

        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=lambda *a: answers.append(a) or ("ANSWER", 0.25)), \
                mock.patch.object(teammate.subprocess, "run", side_effect=run), mock.patch("sys.stderr"):
            self.serve("ds")
        self.assertEqual(len(answers), 2)
        log = (self.tmp / "state/teammates/ds/requests.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(line)["outcome"] for line in log], ["undelivered", "answered"])


class RepoTest(StateTest):
    """A temp git repo as the working directory."""

    def git(self, *args, cwd):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                       capture_output=True)

    def setUp(self):
        super().setUp()
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        self.git("init", "-q", cwd=self.repo)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)


class LocateTest(RepoTest):
    def refusal(self, name):
        with self.assertRaises(profiles.Error) as caught:
            teammate.locate(name)
        return str(caught.exception)

    def test_bad_name_missing_description_and_codex_harness_are_refused(self):
        self.assertIn("bad teammate name '../x'", self.refusal("../x"))
        self.assertIn("bad teammate name 'Echo'", self.refusal("Echo"))
        self.assertEqual(self.refusal("echo"), f"no {self.repo}/teammates/echo/PROFILE.md")
        path = write_profile(self.repo / "teammates/echo/PROFILE.md", "harness: claude:sonnet\n")
        self.assertEqual(self.refusal("echo"), f"no description in {path}")
        write_profile(path, "description: d\nharness: codex:gpt-6.1-sol\n")
        self.assertEqual(self.refusal("echo"), f"{path}: teammates run on claude only, not codex:gpt-6.1-sol:medium")

    def test_a_worktree_resolves_to_the_main_checkouts_teammate(self):
        path = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.repo)
        self.git("worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), cwd=self.repo)
        write_profile(self.tmp / "wt/teammates/echo/PROFILE.md", "description: the worktree's copy\n")
        (self.tmp / "wt/sub").mkdir()
        os.chdir(self.tmp / "wt/sub")
        self.assertEqual(teammate.locate("echo"), path)


def cos(*args, cwd=None):
    return subprocess.run([sys.executable, "-m", "cos.cli", *args], env=dict(os.environ, PYTHONPATH=str(ROOT)),
                          cwd=cwd, capture_output=True, text=True)


class NewTest(RepoTest):
    def test_new_writes_only_a_profile_that_reads_back_and_serves_from_the_main_checkout(self):
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.repo)
        self.git("worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), cwd=self.repo)
        description = "Which table holds <name>'s data: ask here."
        made = cos("teammate", "new", "echo", "--description", description, cwd=self.tmp / "wt")
        path = self.repo / "teammates/echo/PROFILE.md"
        self.assertEqual((made.returncode, made.stderr), (0, ""))
        self.assertIn(str(path), made.stdout)
        self.assertIn("cos teammate start echo", made.stdout)
        self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ["PROFILE.md"])
        self.assertEqual(sorted(p.name for p in (self.repo / "teammates").iterdir()), ["echo"])
        got, terms, harness = teammate.role(path)
        self.assertEqual((got, harness["harness"]), (description, "claude:opus:medium"))
        self.assertIn(f"You are `echo`. You answer: {description}", terms)
        self.assertEqual(teammate.locate("echo"), path)
        cos("teammate", "new", "fast", "--harness", "claude:sonnet:high", "--description", "d")
        self.assertEqual(teammate.role(self.repo / "teammates/fast/PROFILE.md")[2]["model"], "claude-sonnet-5-5")

    def test_each_refusal_is_one_line_and_writes_nothing(self):
        existing = write_profile(self.repo / "teammates/taken/PROFILE.md", "description: d\n")
        cases = [(["Echo", "--description", "d"], self.repo), (["echo", "--description", "d"], self.tmp),
                 (["taken", "--description", "other"], self.repo), (["echo", "--description", " "], self.repo),
                 (["echo", "--description", "one\ntwo"], self.repo),
                 (["echo", "--description", "d", "--harness", "claude"], self.repo),
                 (["echo", "--description", "d", "--harness", "codex:gpt-6.1-sol"], self.repo),
                 (["echo", "--description", " padded"], self.repo)]
        for args, cwd in cases:
            got = cos("teammate", "new", *args, cwd=cwd)
            self.assertEqual((got.returncode, got.stdout, got.stderr.count("\n")), (1, "", 1), (args, got.stderr))
            self.assertTrue(got.stderr.startswith("cos teammate: "), got.stderr)
            self.assertEqual([p.name for p in (self.repo / "teammates").iterdir()], ["taken"], args)
            self.assertEqual(existing.read_text(), "---\ndescription: d\n---\n## Role\n")
        for bad in (["echo"], ["echo", "--description"], ["echo", "--harness", "claude:opus"],
                    ["echo", "--description", "d", "--description", "e"], ["echo", "--description", "d", "--x", "y"]):
            got = cos("teammate", "new", *bad)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn("usage: cos teammate", got.stderr)


class StartTest(RepoTest):
    def test_a_held_lock_names_the_profile_serving_and_refuses_another(self):
        path = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        lock = teammate.acquire("echo")
        self.addCleanup(lock.close)
        record = self.tmp / "state/teammates/echo/serving.json"
        record.write_text(json.dumps({"profile": "/other/repo/teammates/echo/PROFILE.md"}))
        with mock.patch("sys.stderr") as err:
            self.assertEqual(teammate.start("echo"), 1)
        printed = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertIn("echo already serving from /other/repo/teammates/echo/PROFILE.md", printed)
        record.write_text(json.dumps({"profile": str(path)}))
        self.assertEqual(teammate.start("echo"), 0)


LOOP_WITH_A_TOOL_CHILD = """import signal, subprocess, sys, time
from cos import teammate
lock = teammate.acquire("echo")
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
print(subprocess.Popen(["sleep", "60"]).pid, flush=True)
time.sleep(60)
"""


class StopTest(StateTest):
    def test_stop_ends_the_tool_processes_the_loop_left_behind(self):
        loop = subprocess.Popen([sys.executable, "-c", LOOP_WITH_A_TOOL_CHILD], stdout=subprocess.PIPE, text=True,
                                start_new_session=True)
        self.addCleanup(loop.wait)
        tool = int(loop.stdout.readline())
        loop.stdout.close()
        self.addCleanup(lambda: subprocess.run(["kill", "-9", str(tool)], capture_output=True))
        with mock.patch("sys.stdout"):
            self.assertEqual(teammate.stop("echo"), 0)
        for _ in range(50):
            if subprocess.run(["kill", "-0", str(tool)], capture_output=True).returncode:
                break
            time.sleep(0.1)
        else:
            self.fail(f"tool process {tool} outlived stop")


class ListingTest(StateTest):
    def record(self, name, profile):
        folder = self.tmp / "state/teammates" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "serving.json").write_text(json.dumps({"profile": str(profile), "address": f"me/{name}-inbox"}))

    def test_serving_down_and_an_unreadable_profile(self):
        up = write_profile(self.tmp / "a/teammates/up/PROFILE.md", "description: Serves now.\n")
        gone = write_profile(self.tmp / "b/teammates/gone/PROFILE.md", "description: Served once.\n")
        self.record("up", up)
        self.record("gone", gone)
        self.record("broken", self.tmp / "c/teammates/broken/PROFILE.md")
        (self.tmp / "state/teammates/never").mkdir()
        lock = teammate.acquire("up")
        self.addCleanup(lock.close)
        teammate.acquire("gone").close()
        with mock.patch("sys.stderr") as err:
            found, rc = teammate.listing()
        self.assertEqual(rc, 1)
        printed = "".join(c.args[0] for c in err.write.call_args_list)
        self.assertEqual(printed.count("\n"), 1, printed)
        self.assertIn("cos teammates: broken: ", printed)
        self.assertIn(str(self.tmp / "c/teammates/broken/PROFILE.md"), printed)
        self.assertEqual([(t["name"], t["description"], t["address"], t["status"]) for t in found],
                         [("gone", "Served once.", "me/gone-inbox", "down"),
                          ("up", "Serves now.", "me/up-inbox", "serving")])

    def test_cos_teammates_prints_each_with_its_address_and_status(self):
        up = write_profile(self.tmp / "a/teammates/up/PROFILE.md", "description: Serves now.\n")
        self.record("up", up)
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        text = subprocess.run([sys.executable, "-m", "cos.cli", "teammates"], env=env, capture_output=True, text=True)
        self.assertEqual((text.returncode, text.stdout, text.stderr),
                         (0, "up: Serves now.\n  address: me/up-inbox\n  down\n", ""))
        listed = subprocess.run([sys.executable, "-m", "cos.cli", "teammates", "--json"], env=env,
                                capture_output=True, text=True)
        self.assertEqual(json.loads(listed.stdout), [{"name": "up", "description": "Serves now.",
                                                      "address": "me/up-inbox", "profile": str(up), "status": "down"}])
        for bad in (["teammates", "up"], ["teammate", "start"], ["teammate", "ask", "up"], ["teammate", "stop", "../x"]):
            got = subprocess.run([sys.executable, "-m", "cos.cli", *bad], env=env, capture_output=True, text=True)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn(f"usage: cos {bad[0]}", got.stderr)


if __name__ == "__main__":
    unittest.main()
