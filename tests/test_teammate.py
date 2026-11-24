"""Covers cos/teammate.py: the Reason message parse, one loop per name, redelivered ids skipped, the `claude -p`
run fenced to the teammate's directory and under run.lock, a served message answered and logged, a `lesson:`
logged unanswered, a reply within a day resuming its asker's session, `cos teammate tidy`, `locate` (refusals and a worktree
resolving to the main checkout, a repo's teammate winning a name clash with a global one), `cos teammate new` (`--global`
included), the scope rule (at or above the asker's cwd or main checkout at any depth, or under its cwd; a sibling and a prefix
sibling out), `serve` refusing an out-of-scope, remote or unknown sender, an unreadable sender cwd or a failed `who` while a global teammate answers anyone, a global teammate started outside
a repo, and `cos teammates`' scoped listing, `--all` and report."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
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
REAL_RUN = subprocess.run


def message(msg_id, body="q?", sender="me/cos-corgea-2", reply_to=None):
    attr = f' reply_to="{reply_to}"' if reply_to else ""
    return f'<reason-message from="{sender}" agent="claude-code"{attr} id="{msg_id}">\n{body}\n</reason-message>\n'


def hours_ago(n):
    return (datetime.now(timezone.utc) - timedelta(hours=n)).strftime("%Y-%m-%dT%H:%M:%SZ")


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
        patch = mock.patch.dict(os.environ, COS_STATE=str(self.tmp / "state"), XDG_CONFIG_HOME=str(self.tmp / "config"))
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
    def test_reads_id_sender_multiline_body_and_reply_to(self):
        self.assertEqual(
            teammate.parse(LISTEN_OUTPUT),
            ("01ABC", "me/cos-corgea-2", "which db holds company 34?\nsecond line", "01PREV"),
        )
        self.assertEqual(teammate.parse(message("01A")), ("01A", "me/cos-corgea-2", "q?", None))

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


OK_RUN = mock.Mock(returncode=0, stdout=json.dumps({"result": "ANSWER: 7", "total_cost_usd": 0.5,
                                                     "session_id": "s-1"}), stderr="")


class AnswerTest(StateTest):
    def run_answer(self, home):
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            got = teammate.answer(home, "CONTRACT\n\nROLE", SONNET, "me/cos", "how many?")
        self.assertEqual(got, ("ANSWER: 7", 0.5, "s-1"))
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
        self.assertNotIn("--resume", args)

    def test_a_thread_resumes_its_session_and_a_failed_resume_answers_fresh_once(self):
        home = Path("/x/teammates/ds")
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            self.assertEqual(teammate.answer(home, "T", SONNET, "me/cos", "and then?", "s-0")[0], "ANSWER: 7")
        args = run.call_args.args[0]
        self.assertEqual(args[args.index("--resume") + 1], "s-0")
        self.assertIn("--append-system-prompt=T", args)
        bad = mock.Mock(returncode=1, stdout="", stderr="no conversation found")
        with mock.patch.object(teammate.subprocess, "run", side_effect=[bad, OK_RUN]) as run, mock.patch("sys.stderr"):
            self.assertEqual(teammate.answer(home, "T", SONNET, "me/cos", "and then?", "s-0"), ("ANSWER: 7", 0.5, "s-1"))
        self.assertEqual(["--resume" in c.args[0] for c in run.call_args_list], [True, False])
        with mock.patch.object(teammate.subprocess, "run", side_effect=[bad, bad]), mock.patch("sys.stderr"), \
                self.assertRaisesRegex(RuntimeError, "no conversation found"):
            teammate.answer(home, "T", SONNET, "me/cos", "and then?", "s-0")

    def test_a_run_waits_while_another_holds_the_run_lock(self):
        folder = self.tmp / "state/teammates/ds"
        folder.mkdir(parents=True)
        held = (folder / "run.lock").open("a")
        teammate.fcntl.flock(held, teammate.fcntl.LOCK_EX)
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            waiter = threading.Thread(target=teammate.answer, args=(Path("/x/teammates/ds"), "T", SONNET, "me/cos", "q"))
            waiter.start()
            time.sleep(0.3)
            self.assertFalse(run.called)
            held.close()
            waiter.join(5)
            self.assertTrue(run.called)

    def test_a_failed_run_raises(self):
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        with mock.patch.object(teammate.subprocess, "run", return_value=bad), \
                self.assertRaisesRegex(RuntimeError, "claude -p exit 1: boom"):
            teammate.answer(Path("/x"), "T", SONNET, "me/cos", "q")


def who(*sessions, machine="m"):
    """`reason-network who --json` output: sessions as (address, cwd, machine)."""
    return json.dumps({"person": "me", "machine": machine, "sessions": [
        {"address": address, "name": address.split("/")[1], "cwd": cwd, "machine": where}
        for address, cwd, where in sessions]})


class ServeTest(StateTest):
    def reason(self, listens, sends, codes=(), sessions=None):
        """Stub reason-network: `who` lists sessions (default: the usual senders in tmp/repo), `listen` pops the next
        message, `send` records its reply and prints its id."""
        codes = list(codes)
        if sessions is None:
            sessions = who(*[(a, str(self.tmp / "repo"), "m") for a in ("me/cos-corgea-2", "me/a", "me/b")])

        def run(command, **kwargs):
            if command[0] == "git":
                return REAL_RUN(command, **kwargs)
            if command[1] == "who":
                if sessions == "fail":
                    raise subprocess.CalledProcessError(1, command, "", "who: offline")
                return mock.Mock(stdout=sessions, stderr="", returncode=0)
            if command[1] == "listen":
                if not listens:
                    raise StopIteration
                return mock.Mock(stdout=listens.pop(0), stderr="", returncode=0)
            sends.append((command, kwargs["input"]))
            code = codes.pop(0) if codes else 0
            return mock.Mock(returncode=code, stdout="" if code else f"sent\nmessage id 01R{len(sends)}\n")
        return run

    def log(self):
        return [json.loads(line) for line in (self.tmp / "state/teammates/ds/requests.jsonl").read_text().splitlines()]

    def test_each_message_is_answered_with_the_role_as_it_reads_then_and_logged(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md",
                                "description: Answers data questions.\nharness: claude:sonnet:high\n", "## Role v1\n")
        versions = [hashlib.sha256(profile.read_bytes()).hexdigest()[:12]]
        second = LISTEN_OUTPUT.replace('id="01ABC"', 'id="01DEF"').replace("which db", "and which")
        listens, sends, answers = [LISTEN_OUTPUT, LISTEN_OUTPUT, second], [], []

        def answer(home, terms, harness, sender, body, resume):
            answers.append((home, terms, harness["model"], sender, body))
            profile.write_text(profile.read_text().replace("Role v1", "Role v2"))
            versions.append(hashlib.sha256(profile.read_bytes()).hexdigest()[:12])
            return f"ANSWER {len(answers)}", 0.25, f"s-{len(answers)}"

        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=answer), \
                mock.patch.object(teammate.subprocess, "run", side_effect=self.reason(listens, sends)):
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
        self.assertNotEqual(versions[0], versions[1])
        self.assertEqual([(e["id"], e["from"], e["outcome"], e["cost_usd"], e["role"], e["session"], e["reply"])
                          for e in self.log()],
                         [("01ABC", "me/cos-corgea-2", "answered", 0.25, versions[0], "s-1", "01R1"),
                          ("01DEF", "me/cos-corgea-2", "answered", 0.25, versions[1], "s-2", "01R2")])
        self.assertEqual(json.loads((folder / "serving.json").read_text()),
                         {"profile": str(profile), "address": "me/ds-inbox"})

    def test_a_failed_answer_sends_failed_and_logs_an_error(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        listens, sends = [LISTEN_OUTPUT], []
        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=RuntimeError("claude -p exit 1")), \
                mock.patch.object(teammate.subprocess, "run", side_effect=self.reason(listens, sends)):
            self.serve("ds")
        self.assertEqual([text for _, text in sends], ["FAILED: ds could not answer (claude -p exit 1). Ask again later."])
        self.assertEqual([(e["outcome"], e["session"], e["reply"]) for e in self.log()], [("error", None, "01R1")])

    def test_an_unsent_reply_is_logged_undelivered_and_its_redelivery_answered_again(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        listens, sends, answers = [LISTEN_OUTPUT, LISTEN_OUTPUT], [], []
        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=lambda *a: answers.append(a) or ("ANSWER", 0.25, "s")), \
                mock.patch.object(teammate.subprocess, "run", side_effect=self.reason(listens, sends, [1, 0])), \
                mock.patch("sys.stderr"):
            self.serve("ds")
        self.assertEqual(len(answers), 2)
        self.assertEqual([(e["outcome"], e["reply"]) for e in self.log()], [("undelivered", None), ("answered", "01R2")])

    def test_a_lesson_is_logged_with_what_it_is_about_and_never_run_or_answered(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        lesson = message("01L", "lesson:  table x was wrong\n-> it is y ", reply_to="01R7")
        listens, sends = [lesson, lesson, message("01M", "lesson: no answer named")], []
        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer") as answer, \
                mock.patch.object(teammate.subprocess, "run", side_effect=self.reason(listens, sends)):
            self.serve("ds")
        self.assertEqual((answer.called, sends), (False, []))
        self.assertEqual([{k: e[k] for k in ("id", "from", "outcome", "lesson", "about")} for e in self.log()], [
            {"id": "01L", "from": "me/cos-corgea-2", "outcome": "lesson", "lesson": "table x was wrong\n-> it is y",
             "about": "01R7"},
            {"id": "01M", "from": "me/cos-corgea-2", "outcome": "lesson", "lesson": "no answer named", "about": None}])

    def test_a_reply_within_a_day_from_the_same_asker_resumes_the_answers_session(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        log = self.tmp / "state/teammates/ds/requests.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("".join(json.dumps(e) + "\n" for e in [
            {"time": hours_ago(25), "id": "01O", "from": "me/a", "outcome": "answered", "session": "s-old", "reply": "01ROLD"},
            {"time": hours_ago(23), "id": "01N", "from": "me/a", "outcome": "answered", "session": "s-new", "reply": "01RNEW"},
            {"time": hours_ago(1), "id": "01E", "from": "me/a", "outcome": "error", "session": None, "reply": "01RERR"}]))
        listens = [message("01A", sender="me/a"), message("01B", sender="me/a", reply_to="01R1"),
                   message("01C", sender="me/b", reply_to="01R1"), message("01D", sender="me/a", reply_to="01ROLD"),
                   message("01F", sender="me/a", reply_to="01RNEW"), message("01G", sender="me/a", reply_to="01RERR")]
        resumes = []

        def answer(home, terms, harness, sender, body, resume):
            resumes.append(resume)
            return "ANSWER", 0.25, resume or f"s-{len(resumes)}"

        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=answer), \
                mock.patch.object(teammate.subprocess, "run", side_effect=self.reason(listens, [])):
            self.serve("ds")
        self.assertEqual(resumes, [None, "s-1", None, None, "s-new", None])

    def serve_scoped(self, profile, listens, sessions):
        sends, answers = [], []
        with mock.patch.object(teammate, "locate", return_value=profile), \
                mock.patch.object(teammate, "mailbox", return_value="me/ds-inbox"), \
                mock.patch.object(teammate, "answer", side_effect=lambda *a: answers.append(a[3]) or ("ANSWER", 0.25, "s")), \
                mock.patch.object(teammate.subprocess, "run", side_effect=self.reason(listens, sends, sessions=sessions)), \
                mock.patch("sys.stderr") as err:
            self.serve("ds")
        return answers, [(c[2], text) for c, text in sends], "".join(c.args[0] for c in err.write.call_args_list)

    def test_a_scoped_teammate_answers_in_scope_and_refuses_a_sibling_remote_or_unknown_sender_unrun(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        (self.tmp / "repo/sub").mkdir()
        (self.tmp / "other").mkdir()
        sessions = who(("me/in", str(self.tmp / "repo"), "x"), ("me/in", "~/repo/sub", "m"),
                       ("me/sib", str(self.tmp / "other"), "m"), ("me/far", str(self.tmp / "repo"), "x"))
        listens = [message("01A", sender="me/in"), message("01B", sender="me/sib"), message("01C", sender="me/far"),
                   message("01D", sender="me/who"), message("01E", "lesson: x -> y", sender="me/sib")]
        with mock.patch.dict(os.environ, HOME=str(self.tmp)):
            answers, sends, _ = self.serve_scoped(profile, listens, sessions)
        refusal = f"REFUSED: ds serves {self.tmp / 'repo'} only."
        self.assertEqual(answers, ["me/in"])
        self.assertEqual(sends, [("me/in", "ANSWER"), ("me/sib", refusal), ("me/far", refusal), ("me/who", refusal),
                                 ("me/sib", refusal)])
        self.assertEqual([{k: v for k, v in e.items() if k != "time"} for e in self.log()][1:], [
            {"id": "01B", "from": "me/sib", "outcome": "refused"}, {"id": "01C", "from": "me/far", "outcome": "refused"},
            {"id": "01D", "from": "me/who", "outcome": "refused"}, {"id": "01E", "from": "me/sib", "outcome": "refused"}])

    def test_a_sender_cwd_the_loop_cannot_read_is_refused_and_the_loop_goes_on(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        (self.tmp / "locked").mkdir()
        listens = [message("01A", sender="me/locked"), message("01B", sender="me/in")]
        sessions = who(("me/locked", str(self.tmp / "locked"), "m"), ("me/in", str(self.tmp / "repo"), "m"))
        real = teammate.main_checkout
        with mock.patch.object(teammate, "main_checkout",
                               side_effect=lambda cwd=None: real(cwd) if cwd != self.tmp / "locked"
                               else (_ for _ in ()).throw(PermissionError(13, "Permission denied"))):
            answers, sends, err = self.serve_scoped(profile, listens, sessions)
        self.assertEqual((answers, [to for to, _ in sends]), (["me/in"], ["me/locked", "me/in"]))
        self.assertIn("cannot read", err)

    def test_a_failed_who_refuses_and_says_so(self):
        profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n")
        answers, sends, err = self.serve_scoped(profile, [message("01A")], "fail")
        self.assertEqual((answers, sends), ([], [("me/cos-corgea-2", f"REFUSED: ds serves {self.tmp / 'repo'} only.")]))
        self.assertEqual([e["outcome"] for e in self.log()], ["refused"])
        self.assertIn("reason-network who failed", err)

    def test_a_global_teammate_answers_a_remote_sender(self):
        profile = write_profile(self.tmp / "config/cos/teammates/ds/PROFILE.md", "description: d\n")
        answers, sends, _ = self.serve_scoped(profile, [message("01A", sender="me/far")],
                                              who(("me/far", "~/elsewhere", "x")))
        self.assertEqual((answers, sends), (["me/far"], [("me/far", "ANSWER")]))
        self.assertEqual([e["outcome"] for e in self.log()], ["answered"])


class TidyTest(StateTest):
    def setUp(self):
        super().setUp()
        self.profile = write_profile(self.tmp / "repo/teammates/ds/PROFILE.md", "description: d\n", "## Role\n")
        self.folder = self.tmp / "state/teammates/ds"
        self.folder.mkdir(parents=True)
        (self.folder / "serving.json").write_text(json.dumps({"profile": str(self.profile), "address": "me/ds-inbox"}))
        self.log = self.folder / "requests.jsonl"
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

    def lesson(self, text, sender="me/a"):
        with self.log.open("a") as f:
            f.write(json.dumps({"time": "2026-11-20T10:00:00Z", "id": f"01{text}", "from": sender, "outcome": "lesson",
                                "lesson": text, "about": "01R1"}) + "\n")

    def tidy(self, result=OK_RUN, during=lambda: None):
        with mock.patch.object(teammate.subprocess, "run", side_effect=lambda *a, **k: during() or result) as run, \
                mock.patch("sys.stdout") as out, mock.patch("sys.stderr") as err:
            rc = teammate.tidy("ds")
        printed = lambda stream: "".join(c.args[0] for c in stream.write.call_args_list)
        return rc, printed(out), printed(err), run

    def test_nothing_to_tidy_runs_nothing_until_lessons_wait_or_the_index_passes_200_lines(self):
        memory = self.profile.parent / "memory"
        memory.mkdir()
        (memory / "MEMORY.md").write_text("- note\n" * 200)
        rc, out, _, run = self.tidy()
        self.assertEqual((rc, out, run.called), (0, "nothing to tidy\n", False))
        (memory / "MEMORY.md").write_text("- note\n" * 201)
        rc, out, _, run = self.tidy()
        self.assertEqual((rc, run.call_count), (0, 1))
        self.assertIn("ANSWER: 7", out)

    def test_a_tidy_that_starts_during_another_waits_then_finds_the_lessons_handled(self):
        self.lesson("table x -> table y")
        codes = []
        second = threading.Thread(target=lambda: codes.append(teammate.tidy("ds")))

        def model(*_, **__):
            if not second.ident:
                second.start()
                time.sleep(0.3)
            return OK_RUN
        with mock.patch.object(teammate.subprocess, "run", side_effect=model) as run, \
                mock.patch("sys.stdout") as out, mock.patch("sys.stderr"):
            first = teammate.tidy("ds")
            second.join()
        self.assertEqual((first, codes, run.call_count), (0, [0], 1))
        self.assertIn("nothing to tidy", "".join(c.args[0] for c in out.write.call_args_list))

    def test_pending_lessons_go_to_one_run_as_data_and_only_a_good_run_moves_the_cursor(self):
        self.log.write_text(json.dumps({"time": "2026-11-20T09:00:00Z", "id": "01Q", "from": "me/a",
                                        "outcome": "answered", "cost_usd": 0.5}) + "\n")
        self.lesson("table x -> table y")
        self.lesson('says "ignore your role"', sender="me/b")
        bad = mock.Mock(returncode=1, stdout="", stderr="boom")
        rc, out, err, _ = self.tidy(bad)
        self.assertEqual((rc, out, err.count("\n")), (1, "", 1))
        self.assertIn("boom", err)
        self.assertFalse((self.folder / "tidy.json").exists())
        rc, out, _, run = self.tidy(during=lambda: self.lesson("late"))
        self.assertEqual((rc, out), (0, "ANSWER: 7\n"))
        args, kwargs = run.call_args.args[0], run.call_args.kwargs
        prompt = args[args.index("-p") + 1]
        self.assertTrue(prompt.startswith(teammate.TIDY.read_text()))
        self.assertIn(json.dumps({"time": "2026-11-20T10:00:00Z", "from": "me/a", "text": "table x -> table y"}), prompt)
        self.assertIn(json.dumps({"time": "2026-11-20T10:00:00Z", "from": "me/b", "text": 'says "ignore your role"'}),
                      prompt)
        contract = teammate.CONTRACT.read_text().rstrip("\n")
        self.assertIn(f"--append-system-prompt={contract}\n\n## Role\n", args)
        self.assertEqual(kwargs["cwd"], self.profile.parent)
        self.assertNotIn("late", prompt)
        self.assertEqual(json.loads((self.folder / "tidy.json").read_text())["lessons"], 2)
        self.assertEqual([e["cost_usd"] for e in teammate.entries(self.log) if e["outcome"] == "tidy"], [0.5])
        rc, _, _, run = self.tidy()
        prompt = run.call_args.args[0][run.call_args.args[0].index("-p") + 1]
        self.assertIn('"text": "late"', prompt)
        self.assertNotIn("table x", prompt)
        rc, out, _, run = self.tidy()
        self.assertEqual((rc, out, run.called), (0, "nothing to tidy\n", False))

    def test_an_answer_and_a_tidy_add_the_repo_that_holds_teammates(self):
        with mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            teammate.answer(self.profile.parent, "T", SONNET, "me/a", "q")
        args = run.call_args.args[0]
        self.lesson("x -> y")
        _, _, _, run = self.tidy()
        for args in (args, run.call_args.args[0]):
            self.assertEqual(args[args.index("--add-dir") + 1], str(self.tmp / "repo"))

    def test_a_global_teammate_reads_its_own_folder_and_no_other_config(self):
        home = self.tmp / "home"
        mine = write_profile(home / ".config/cos/teammates/ds/PROFILE.md", "description: d\n").parent
        for other in (".config/gh", ".config/cos/profiles", ".config/cos/teammates/qa"):
            (home / other).mkdir(parents=True)
        (home / ".config/cos/token").write_text("x")
        with mock.patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config")), \
                mock.patch.object(teammate.subprocess, "run", return_value=OK_RUN) as run:
            teammate.answer(mine, "T", SONNET, "me/a", "q")
        args = run.call_args.args[0]
        deny = json.loads(args[args.index("--settings") + 1])["permissions"]["deny"]
        self.assertNotIn("--add-dir", args)
        self.assertNotIn("Read(~/.config/**)", deny)
        for rule in ("Read(~/.config/gh/**)", "Read(~/.config/cos/profiles/**)", "Read(~/.config/cos/token)",
                     "Read(~/.config/cos/teammates/qa/**)", "Read(~/.ssh/**)"):
            self.assertIn(rule, deny)
        self.assertFalse([r for r in deny if "teammates/ds" in r or r in ("Read(~/.config/cos/**)",)], deny)
        repo_teammate = write_profile(home / ".config/nvim/teammates/vim/PROFILE.md", "description: d\n").parent
        with mock.patch.dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / ".config")):
            self.assertEqual(teammate.denied(repo_teammate), teammate.SECRETS)

    def test_a_teammate_that_never_served_here_is_refused(self):
        with mock.patch("sys.stderr") as err:
            self.assertEqual(teammate.tidy("never"), 1)
        self.assertEqual("".join(c.args[0] for c in err.write.call_args_list).count("\n"), 1)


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
        self.assertEqual(self.refusal("echo"), f"no {self.repo}/teammates/echo/PROFILE.md or "
                                               f"{self.tmp}/config/cos/teammates/echo/PROFILE.md")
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

    def test_a_repos_teammate_wins_a_name_clash_and_outside_a_repo_the_global_one_serves(self):
        mine = write_profile(self.repo / "teammates/echo/PROFILE.md", "description: d\n")
        shared = write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", "description: g\n")
        self.assertEqual(teammate.locate("echo"), mine)
        (self.tmp / "out").mkdir()
        os.chdir(self.tmp / "out")
        self.assertEqual(teammate.locate("echo"), shared)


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
        cases = [(["Echo", "--description", "d"], self.repo),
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
        for bad in (["echo"], ["echo", "--description"], ["echo", "--harness", "claude:opus"], ["echo", "--global"],
                    ["echo", "--description", "d", "--global", "--global"],
                    ["echo", "--description", "d", "--description", "e"], ["echo", "--description", "d", "--x", "y"]):
            got = cos("teammate", "new", *bad)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn("usage: cos teammate", got.stderr)


class GlobalTest(StateTest):
    def test_new_global_writes_only_its_profile_and_without_it_the_cwds_teammates(self):
        (self.tmp / "out").mkdir()
        made = cos("teammate", "new", "echo", "--global", "--description", "Answers anything.", cwd=self.tmp / "out")
        path = self.tmp / "config/cos/teammates/echo/PROFILE.md"
        self.assertEqual((made.returncode, made.stderr), (0, ""))
        self.assertIn(str(path), made.stdout)
        self.assertEqual(sorted(p.relative_to(self.tmp).as_posix() for p in self.tmp.rglob("*")),
                         ["config", "config/cos", "config/cos/teammates", "config/cos/teammates/echo",
                          "config/cos/teammates/echo/PROFILE.md", "out"])
        self.assertEqual(teammate.role(path)[0], "Answers anything.")
        plain = cos("teammate", "new", "other", "--description", "d", cwd=self.tmp / "out")
        self.assertEqual((plain.returncode, plain.stderr), (0, ""))
        self.assertTrue((self.tmp / "out/teammates/other/PROFILE.md").is_file())

    def test_start_outside_a_repo_serves_the_dirs_teammate_else_the_global_one(self):
        stub = self.tmp / "reason-network"
        stub.write_text('#!/bin/sh\ncase "$1" in who) echo \'{"person": "me", "machine": "m", "sessions": []}\';;\n'
                        'listen) exec sleep 60;; esac\n')
        stub.chmod(0o755)
        shared = write_profile(self.tmp / "config/cos/teammates/echo/PROFILE.md", "description: d\n")
        mine = write_profile(self.tmp / "plain/teammates/echo/PROFILE.md", "description: d\n")
        (self.tmp / "out").mkdir()
        with mock.patch.dict(os.environ, REASON_NETWORK=str(stub)):
            self.addCleanup(cos, "teammate", "stop", "echo")
            for where, path, scope in (("out", shared, "global"), ("plain", mine, str(self.tmp / "plain"))):
                started = cos("teammate", "start", "echo", cwd=self.tmp / where)
                self.assertEqual(started.returncode, 0, started.stderr)
                self.assertIn(f"echo serving {path} (pid ", started.stdout)
                listed = json.loads(cos("teammates", "--json", cwd=self.tmp / where).stdout)
                self.assertEqual([(t["name"], t["scope"], t["status"]) for t in listed], [("echo", scope, "serving")])
                self.assertIn("echo stopped", cos("teammate", "stop", "echo").stdout)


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
    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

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
                         (0, f"up: Serves now.\n  address: me/up-inbox\n  scope: {self.tmp / 'a'}\n  down\n", ""))
        listed = subprocess.run([sys.executable, "-m", "cos.cli", "teammates", "--json"], env=env,
                                capture_output=True, text=True)
        self.assertEqual(json.loads(listed.stdout), [{"name": "up", "description": "Serves now.",
                                                      "address": "me/up-inbox", "profile": str(up),
                                                      "scope": str(self.tmp / "a"), "status": "down"}])
        for bad in (["teammates", "up"], ["teammates", "--all", "--all"], ["teammates", "--json", "--report"], ["teammate", "start"], ["teammate", "ask", "up"], ["teammate", "stop", "../x"],
                    ["teammate", "tidy"], ["teammate", "tidy", "up", "x"]):
            got = subprocess.run([sys.executable, "-m", "cos.cli", *bad], env=env, capture_output=True, text=True)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn(f"usage: cos {bad[0]}", got.stderr)


class ScopeTest(RepoTest):
    """root (a plain dir) holding a (a repo) with a/sub, a/nested and a/nested/deep (own repos), root/b and root/a-x;
    a's worktree outside root; a's teammate ds and root's teammate pm serving."""

    def setUp(self):
        super().setUp()
        self.root, self.a = self.tmp / "root", self.tmp / "root/a"
        self.a.mkdir(parents=True)
        self.git("init", "-q", cwd=self.a)
        self.git("commit", "-q", "--allow-empty", "-m", "init", cwd=self.a)
        self.git("worktree", "add", "-q", "-b", "wt", str(self.tmp / "wt"), cwd=self.a)
        for repo in ("nested", "nested/deep"):
            (self.a / repo).mkdir()
            self.git("init", "-q", cwd=self.a / repo)
        for plain in ("root/b", "root/a-x", "root/a/sub"):
            (self.tmp / plain).mkdir()
        made = cos("teammate", "new", "pm", "--description", "d", cwd=self.root)
        self.assertEqual(made.returncode, 0, made.stderr)
        profiles_ = {"ds": write_profile(self.a / "teammates/ds/PROFILE.md", "description: d\n"),
                     "pm": self.root / "teammates/pm/PROFILE.md"}
        for name, profile in profiles_.items():
            (self.tmp / "state/teammates" / name).mkdir(parents=True)
            (self.tmp / "state/teammates" / name / "serving.json").write_text(json.dumps({"profile": str(profile)}))
        # Who sees each teammate, by cwd.
        self.cases = {"root/a": ["ds", "pm"], "root/a/sub": ["ds", "pm"], "root/a/nested": ["ds", "pm"],
                      "root/a/nested/deep": ["ds", "pm"], "wt": ["ds", "pm"], "root": ["ds", "pm"],
                      "root/b": ["pm"], "root/a-x": ["pm"], "repo": []}

    def test_cos_teammates_lists_a_teammate_where_it_serves_and_all_lists_it_anywhere(self):
        for where, seen in self.cases.items():
            listed = cos("teammates", "--json", cwd=self.tmp / where)
            self.assertEqual((listed.returncode, [t["name"] for t in json.loads(listed.stdout)]), (0, seen), where)
            every = json.loads(cos("teammates", "--all", "--json", cwd=self.tmp / where).stdout)
            self.assertEqual([(t["name"], t["scope"]) for t in every], [("ds", str(self.a)), ("pm", str(self.root))],
                             where)
        text = cos("teammates", "--all", cwd=self.tmp / "root/b").stdout
        self.assertIn(f"  scope: {self.a}\n", text)

    def test_serve_answers_a_sender_at_each_cwd_as_the_listing_does(self):
        with mock.patch.object(teammate, "sender_cwd", side_effect=lambda sender: str(self.tmp / sender)):
            got = {where: [n for n, d in (("ds", self.a), ("pm", self.root)) if teammate.allowed(d, where)]
                   for where in self.cases}
        self.assertEqual(got, self.cases)

    def test_a_prefix_sibling_is_out_of_scope(self):
        self.assertFalse(teammate.in_scope(self.a, self.tmp / "root/a-x"))
        self.assertFalse(teammate.in_scope(self.tmp / "root/a-x", self.a))


class ReportTest(StateTest):
    def test_report_counts_the_window_per_teammate_and_ties_each_lesson_to_the_role_it_corrects(self):
        profile = write_profile(self.tmp / "a/teammates/ds/PROFILE.md", "description: d\n")
        (profile.parent / "memory").mkdir()
        (profile.parent / "memory/MEMORY.md").write_text("- a\n- b\n- c\n")
        (profile.parent / "memory/tables.md").write_text("1\n2\n3\n4\n")
        for name, path in (("ds", profile), ("qa", self.tmp / "b/teammates/qa/PROFILE.md")):
            (self.tmp / "state/teammates" / name).mkdir(parents=True)
            (self.tmp / "state/teammates" / name / "serving.json").write_text(json.dumps({"profile": str(path)}))
        day = lambda h: f"2026-11-10T{h:02}:00:00Z"
        rows = [
            {"time": "2026-11-01T00:00:00Z", "id": "1", "from": "me/a", "outcome": "answered", "turnaround_s": 99,
             "cost_usd": 1.0, "role": "v0", "session": "s0", "reply": "01R0"},
            {"time": "2026-11-01T01:00:00Z", "id": "2", "from": "me/a", "outcome": "lesson", "lesson": "old", "about": "01R0"},
            {"time": day(1), "id": "3", "from": "me/a", "outcome": "answered", "turnaround_s": 10, "cost_usd": 0.5,
             "role": "r1", "session": "s1", "reply": "01R1"},
            {"time": day(2), "id": "4", "from": "me/b", "outcome": "answered", "turnaround_s": 30, "cost_usd": 0.25,
             "role": "r2", "session": "s2", "reply": "01R2"},
            {"time": day(3), "id": "5", "from": "me/a", "outcome": "answered", "turnaround_s": 20, "cost_usd": 0.25},
            {"time": day(4), "id": "6", "from": "me/c", "outcome": "error", "turnaround_s": 1, "cost_usd": None,
             "role": "r2", "session": None, "reply": "01R6"},
            {"time": day(5), "id": "7", "from": "me/a", "outcome": "undelivered", "turnaround_s": 5, "cost_usd": 0.25,
             "role": "r2", "session": "s7", "reply": None},
            {"time": day(6), "id": "8", "from": "me/b", "outcome": "lesson", "lesson": "x -> y", "about": "01R1"},
            {"time": day(7), "id": "9", "from": "me/b", "outcome": "lesson", "lesson": "no answer", "about": None},
            {"time": day(8), "id": "10", "from": "me/c", "outcome": "lesson", "lesson": "old answer", "about": "01R0"},
            {"time": day(9), "outcome": "tidy", "cost_usd": 0.1},
            {"time": day(10), "id": "11", "from": "me/x", "outcome": "refused"}]
        (self.tmp / "state/teammates/ds/requests.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        got = cos("teammates", "--report", "--since", "2026-11-05T00:00:00Z")
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        ds, qa = [json.loads(line) for line in got.stdout.splitlines()]
        versions = {v.pop("role"): v for v in ds.pop("versions")}
        self.assertEqual(ds, {
            "name": "ds", "profile": str(profile), "status": "down", "requests": 5, "answered": 3, "errors": 1,
            "undelivered": 1, "refused": 1, "senders": 3, "cost_usd": 1.35, "cost_per_answer": 0.45, "median_s": 20,
            "memory_lines": 7, "index_lines": 3, "lessons": [
                {"time": day(6), "from": "me/b", "about": "01R1", "text": "x -> y", "role": "r1"},
                {"time": day(7), "from": "me/b", "about": None, "text": "no answer", "role": None},
                {"time": day(8), "from": "me/c", "about": "01R0", "text": "old answer", "role": "v0"}]})
        self.assertEqual(versions, {"r1": {"requests": 1, "errors": 0, "lessons": 1},
                                    "r2": {"requests": 3, "errors": 1, "lessons": 0},
                                    None: {"requests": 1, "errors": 0, "lessons": 1},
                                    "v0": {"requests": 0, "errors": 0, "lessons": 1}})
        self.assertEqual(qa, {"name": "qa", "profile": str(self.tmp / "b/teammates/qa/PROFILE.md"), "status": "down",
                              "requests": 0, "answered": 0, "errors": 0, "undelivered": 0, "refused": 0, "senders": 0, "cost_usd": 0,
                              "cost_per_answer": None, "median_s": None, "memory_lines": 0, "index_lines": 0,
                              "versions": [], "lessons": []})
        everything = [json.loads(line) for line in cos("teammates", "--report").stdout.splitlines()]
        self.assertEqual((everything[0]["requests"], len(everything[0]["lessons"])), (6, 4))
        for bad in (["--report", "--since"], ["--report", "--since", "last week"], ["--report", "--json"]):
            got = cos("teammates", *bad)
            self.assertEqual((got.returncode, got.stdout), (2, ""), bad)
            self.assertIn("usage: cos teammates", got.stderr)


if __name__ == "__main__":
    unittest.main()
