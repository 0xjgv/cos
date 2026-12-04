"""cos/bin/waiting.py: a `cos teammate ask` in flight is a live wait for as long as its process runs, and no longer."""
import contextlib
import errno
import fcntl
import io
import json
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

    def hold(self, stack, lead, name="reviewer", at=None, ledger=None):
        """Enter a wait of lead on name, started at at (now by default), in stack."""
        with mock.patch("time.time", return_value=at) if at else contextlib.nullcontext():
            stack.enter_context(waiting.hold(ledger or self.ledger, name, lead))

    def files(self):
        return sorted(p.name for p in self.root.glob("*/teammate-waits/*/*"))

    def test_a_held_wait_is_live_in_its_ledger_with_its_lead_and_start_and_gone_once_it_ends(self):
        with contextlib.ExitStack() as stack:
            self.hold(stack, "ana", at=AT)
            self.assertEqual(waiting.live(self.root), [{"teammate": "reviewer", "ledger": "cos-x", "lead": "ana",
                                                        "since": AT, "queue": 0}])
            [record] = (self.ledger / "teammate-waits/reviewer").iterdir()
            self.assertEqual(json.loads(record.read_text()), {"lead": "ana", "since": AT})
        self.assertEqual((waiting.live(self.root), self.files()), ([], []))

    def test_a_wait_moves_with_its_ledger(self):
        with contextlib.ExitStack() as stack:
            self.hold(stack, "ana", at=AT)
            self.ledger.rename(self.root / "cos-z")
            self.assertEqual([(w["ledger"], w["lead"]) for w in waiting.live(self.root)], [("cos-z", "ana")])
        self.assertEqual(waiting.live(self.root), [], "its file is left where it moved, and no one holds its lock")

    def test_queue_counts_the_live_waits_on_the_same_teammate_from_any_ledger_that_started_earlier(self):
        other = self.root / "cos-y"
        other.mkdir()
        with contextlib.ExitStack() as stack:
            self.hold(stack, "t2", at=AT + 60)
            self.hold(stack, "t1", at=AT, ledger=other)
            self.hold(stack, "t3", name="optimizer", at=AT + 30)
            self.hold(stack, "t4", at=AT + 90)
            got = {w["lead"]: (w["teammate"], w["ledger"], w["queue"]) for w in waiting.live(self.root)}
        self.assertEqual(got, {"t1": ("reviewer", "cos-y", 0), "t2": ("reviewer", "cos-x", 1),
                               "t3": ("optimizer", "cos-x", 0), "t4": ("reviewer", "cos-x", 2)})

    def test_a_ledger_reached_twice_lists_its_waits_under_both_names_and_queues_each_once(self):
        (self.root / "cos-link").symlink_to(self.ledger)
        with contextlib.ExitStack() as stack:
            self.hold(stack, "ana", at=AT)
            self.hold(stack, "bea", at=AT + 60)
            got = sorted((w["ledger"], w["lead"], w["queue"]) for w in waiting.live(self.root))
        self.assertEqual(got, [("cos-link", "ana", 0), ("cos-link", "bea", 1), ("cos-x", "ana", 0), ("cos-x", "bea", 1)])

    def test_a_ledger_that_cannot_be_listed_drops_only_its_own_waits(self):
        bad, glob = self.root / "cos-bad", Path.glob

        def failing(path, pattern, **kw):
            for found in glob(path, pattern, **kw):
                if bad in found.parents:
                    raise OSError(errno.EIO, "Input/output error")
                yield found
        bad.mkdir()
        with contextlib.ExitStack() as stack:
            self.hold(stack, "ana")
            self.hold(stack, "bea", ledger=bad)
            with mock.patch.object(Path, "glob", failing):
                self.assertEqual([w["lead"] for w in waiting.live(self.root)], ["ana"])

    def test_a_staging_file_swept_before_its_lock_is_made_again_and_the_wait_recorded(self):
        flock, swept = fcntl.flock, []

        def stalled(f, op):
            if op == fcntl.LOCK_EX and not swept:  # another ask's sweep removes it between its open and its lock
                swept.append(Path(f.name))
                swept[0].unlink()
            return flock(f, op)
        with contextlib.ExitStack() as stack:
            with mock.patch.object(fcntl, "flock", stalled):
                self.hold(stack, "ana", at=AT)
            self.assertEqual([p.suffix for p in swept], [".tmp"])
            self.assertEqual([(w["lead"], w["since"]) for w in waiting.live(self.root)], [("ana", AT)])
        self.assertEqual(self.files(), [])

    def test_a_killed_ask_leaves_no_live_wait_and_the_next_ask_removes_its_file(self):
        code = (f"import sys, time; sys.path.insert(0, {str(ROOT / 'cos/bin')!r}); import waiting\n"
                f"with waiting.hold({str(self.ledger)!r}, 'reviewer', 'ana'):\n"
                "    print('held', flush=True); time.sleep(60)")
        with subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True) as child:
            try:
                self.assertEqual(child.stdout.readline(), "held\n")
                self.assertEqual([w["lead"] for w in waiting.live(self.root)], ["ana"])
            finally:
                child.send_signal(signal.SIGKILL)
        [dead] = self.files()
        self.assertEqual(waiting.live(self.root), [], "its file stays, and no one holds its lock")
        with contextlib.ExitStack() as stack:
            self.hold(stack, "bea")
            self.assertEqual([w["lead"] for w in waiting.live(self.root)], ["bea"])
            self.assertNotIn(dead, self.files())
        self.assertEqual(self.files(), [])

    def test_the_next_ask_removes_a_staging_file_no_one_holds_once_it_is_a_minute_old(self):
        waits = self.ledger / "teammate-waits/reviewer"
        waits.mkdir(parents=True)
        now = time.time()
        for name, age_s in (("dead.tmp", 61), ("new.tmp", 30), ("held.tmp", 600)):
            (waits / name).write_text("")
            os.utime(waits / name, (now - age_s, now - age_s))
        with (waits / "held.tmp").open() as writer, contextlib.ExitStack() as stack:
            fcntl.flock(writer, fcntl.LOCK_EX)  # a live ask between making its staging file and naming it
            self.hold(stack, "ana")
            self.assertEqual(sorted(p.suffix for p in waits.iterdir()), [".json", ".tmp", ".tmp"])
            self.assertEqual(sorted(p.name for p in waits.glob("*.tmp")), ["held.tmp", "new.tmp"])

    def test_no_lead_or_ledger_or_a_ledger_it_cannot_write_records_nothing_and_never_fails_the_ask(self):
        ran = []
        for lead, ledger in ((None, self.ledger), ("ana", None), ("", self.ledger), ("ana", "")):
            with waiting.hold(ledger, "reviewer", lead):
                ran.append(lead)
        self.assertFalse((self.ledger / "teammate-waits").exists())
        gone, a_file = self.root / "gone", self.root / "a-file"
        a_file.write_text("")
        for ledger in (gone, a_file):
            with waiting.hold(ledger, "reviewer", "ana"):
                ran.append(ledger)
        self.assertFalse(gone.exists(), "a ledger whose folder is gone is not made again")
        self.assertEqual((len(ran), waiting.live(self.root)), (6, []))

    def test_current_is_the_newest_wait_of_the_lead_in_the_ledger_started_under_an_hour_ago(self):
        other = self.root / "cos-y"
        other.mkdir()
        now = AT + waiting.WAIT_S
        with contextlib.ExitStack() as stack:
            self.hold(stack, "ana", at=AT)  # an hour old
            self.hold(stack, "bea", at=AT + 1)
            self.hold(stack, "bea", at=AT + 120)
            self.hold(stack, "cy", ledger=other, at=AT + 60)
            found = waiting.live(self.root)
        self.assertIsNone(waiting.current(found, self.ledger, "ana", now))
        self.assertEqual(waiting.current(found, self.ledger, "ana", now - 1)["since"], AT)
        self.assertEqual(waiting.current(found, self.ledger, "bea", now)["since"], AT + 120)
        self.assertIsNone(waiting.current(found, self.ledger, "cy", now), "cy waits in another ledger")
        self.assertEqual(waiting.current(found, other, "cy", now)["lead"], "cy")
        self.assertEqual(waiting.current(found, f"{other}/", "cy", now)["lead"], "cy", "matched by its folder's name")
        self.assertIsNone(waiting.current(found, self.ledger, "dee", now))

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
                              LEDGER_AS="ana", LEDGER_DIR=str(self.ledger))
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
        self.assertEqual((w["teammate"], w["ledger"], w["lead"], w["queue"]), ("reviewer", "cos-x", "ana", 0))
        self.assertGreaterEqual(w["since"], began)
        self.assertEqual(waiting.live(self.tmp / "state"), [])

    def test_a_wait_that_cannot_be_written_changes_nothing_of_the_ask(self):
        def full(obj, f):
            f.write(json.dumps(obj))  # held in the file's buffer
            with open(os.devnull) as read_only:  # so each flush fails, as on a full disk: close() writes again, raises
                os.dup2(read_only.fileno(), f.fileno())
            raise OSError(errno.ENOSPC, "No space left on device")
        answered = []
        with mock.patch.object(teammate, "answer_here", side_effect=lambda *args: answered.append(1) or 0), \
                mock.patch("json.dump", side_effect=full), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(teammate.ask("reviewer", "q?"), 0)
        self.assertEqual((answered, err.getvalue()), ([1], ""))
        self.assertEqual(list((self.ledger / "teammate-waits/reviewer").iterdir()), [], "its staging file removed")

    def test_an_ask_of_no_teammate_records_nothing(self):
        with mock.patch("sys.stderr"):
            self.assertEqual(teammate.ask("nobody", "q?"), 1)
        self.assertFalse((self.ledger / "teammate-waits").exists())


if __name__ == "__main__":
    unittest.main()
