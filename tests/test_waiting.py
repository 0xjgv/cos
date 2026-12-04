"""cos/bin/waiting.py: a `cos teammate ask` in flight is a live wait for as long as its process runs, and no longer."""
import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import teammate  # noqa: E402
from cos.bin import waiting  # noqa: E402

AT = 1_796_389_530.0  # 2026-12-04T13:05:30Z


class Waiting(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        self.root = self.tmp / "state"
        self.ledger = self.root / "cos-x"
        self.ledger.mkdir(parents=True)

    def hold(self, stack, task, name="reviewer", at=None, ledger=None):
        """Enter a wait of task on name, started at at (now by default), in stack."""
        with mock.patch("time.time", return_value=at) if at else contextlib.nullcontext():
            stack.enter_context(waiting.hold(self.root, name, task, ledger or self.ledger))

    def files(self):
        return sorted(p.name for p in self.root.glob(".teammate-waits/*/*"))

    def test_a_held_wait_is_live_with_its_task_ledger_and_start_and_gone_once_it_ends(self):
        link = self.tmp / "link"
        link.symlink_to(self.ledger)
        with contextlib.ExitStack() as stack:
            self.hold(stack, "t1", at=AT, ledger=link)
            self.assertEqual(waiting.live(self.root), [{"teammate": "reviewer", "task": "t1", "ledger": str(self.ledger),
                                                        "since": AT, "queue": 0}])
        self.assertEqual((waiting.live(self.root), self.files()), ([], []))

    def test_queue_counts_the_live_waits_on_the_same_teammate_that_started_earlier(self):
        with contextlib.ExitStack() as stack:
            self.hold(stack, "t2", at=AT + 60)
            self.hold(stack, "t1", at=AT)
            self.hold(stack, "t3", name="optimizer", at=AT + 30)
            self.hold(stack, "t4", at=AT + 90)
            got = {w["task"]: (w["teammate"], w["queue"]) for w in waiting.live(self.root)}
        self.assertEqual(got, {"t1": ("reviewer", 0), "t2": ("reviewer", 1), "t3": ("optimizer", 0),
                               "t4": ("reviewer", 2)})

    def test_a_killed_ask_leaves_no_live_wait_and_the_next_ask_removes_its_file(self):
        code = (f"import sys, time; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import waiting\n"
                f"with waiting.hold({str(self.root)!r}, 'reviewer', 't1', {str(self.ledger)!r}):\n"
                "    print('held', flush=True); time.sleep(60)")
        with subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True) as child:
            try:
                self.assertEqual(child.stdout.readline(), "held\n")
                self.assertEqual([w["task"] for w in waiting.live(self.root)], ["t1"])
            finally:
                child.send_signal(signal.SIGKILL)
        [dead] = self.files()
        self.assertEqual(waiting.live(self.root), [], "its file stays, and no one holds its lock")
        with contextlib.ExitStack() as stack:
            self.hold(stack, "t2")
            self.assertEqual([w["task"] for w in waiting.live(self.root)], ["t2"])
            self.assertNotIn(dead, self.files())
        self.assertEqual(self.files(), [])

    def test_no_task_or_ledger_or_a_state_root_it_cannot_write_records_nothing_and_never_fails_the_ask(self):
        ran = []
        for task, ledger in ((None, self.ledger), ("t1", None), ("", self.ledger), ("t1", "")):
            with waiting.hold(self.root, "reviewer", task, ledger):
                ran.append(task)
        self.assertFalse((self.root / ".teammate-waits").exists())
        unwritable = self.tmp / "a-file"
        unwritable.write_text("")
        with waiting.hold(unwritable, "reviewer", "t1", self.ledger):
            ran.append("unwritable")
        self.assertEqual(len(ran), 5)
        self.assertEqual(waiting.live(unwritable), [])

    def test_current_is_the_newest_wait_of_the_task_in_the_ledger_started_under_an_hour_ago(self):
        other = self.root / "cos-y"
        other.mkdir()
        now = AT + waiting.WAIT_S
        with contextlib.ExitStack() as stack:
            self.hold(stack, "t1", at=AT)  # an hour old
            self.hold(stack, "t2", at=AT + 1)
            self.hold(stack, "t2", at=AT + 120)
            self.hold(stack, "t3", ledger=other, at=AT + 60)
            found = waiting.live(self.root)
        self.assertIsNone(waiting.current(found, self.ledger, "t1", now))
        self.assertEqual(waiting.current(found, self.ledger, "t1", now - 1)["since"], AT)
        self.assertEqual(waiting.current(found, self.ledger, "t2", now)["since"], AT + 120)
        self.assertIsNone(waiting.current(found, self.ledger, "t3", now), "t3 waits in another ledger")
        self.assertEqual(waiting.current(found, other, "t3", now)["task"], "t3")
        self.assertIsNone(waiting.current(found, self.ledger, "t9", now))

    def test_line_names_the_teammate_its_start_in_utc_and_the_queue(self):
        self.assertEqual(waiting.line({"teammate": "reviewer", "since": AT, "queue": 2}),
                         "waiting on reviewer since 13:05Z (queue 2)")


class Ask(unittest.TestCase):
    """cos teammate ask holds its wait for as long as it answers."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name).resolve()
        (self.tmp / "teammates/reviewer").mkdir(parents=True)
        (self.tmp / "teammates/reviewer/PROFILE.md").write_text("---\ndescription: d\n---\n## Role\n")
        self.ledger = self.tmp / "state/cos-x"
        self.ledger.mkdir(parents=True)
        env = mock.patch.dict(os.environ, COS_STATE=str(self.tmp / "state"), XDG_CONFIG_HOME=str(self.tmp / "config"),
                              LEDGER_AS="t1", LEDGER_DIR=str(self.ledger))
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

    def test_an_ask_holds_its_wait_while_it_answers_and_none_after(self):
        seen = []

        def answering(*args):
            seen.extend(waiting.live(self.tmp / "state"))
            return 0
        began = time.time()
        with mock.patch.object(teammate, "answer_here", side_effect=answering):
            self.assertEqual(teammate.ask("reviewer", "q?"), 0)
        [w] = seen
        self.assertEqual((w["teammate"], w["task"], w["ledger"], w["queue"]), ("reviewer", "t1", str(self.ledger), 0))
        self.assertGreaterEqual(w["since"], began)
        self.assertEqual(waiting.live(self.tmp / "state"), [])

    def test_an_ask_of_no_teammate_records_nothing(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(teammate.ask("nobody", "q?"), 1)
        self.assertFalse((self.tmp / "state/.teammate-waits").exists())


if __name__ == "__main__":
    unittest.main()
