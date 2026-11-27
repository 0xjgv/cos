import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cos" / "bin"))
import effects  # noqa: E402

AT = 1767225600  # 2026-01-01T00:00:00Z


def records(state, *extra):
    return [{"state": state, "updated_at": "2026-01-01T00:00:00Z"}, *extra]


class Classify(unittest.TestCase):
    def test_states_on_a_fixed_clock(self):
        self.assertEqual(effects.classify(records("blocked"), AT + 10 ** 6), "waiting_input")
        self.assertEqual(effects.classify(records("working"), AT + effects.HUNG_S - 1), "working")
        self.assertEqual(effects.classify(records("working"), AT + effects.HUNG_S), "hung")
        self.assertEqual(effects.classify(records("done"), AT), "idle")
        self.assertEqual(effects.classify(records("error"), AT), "error")
        self.assertEqual(effects.classify(records("odd"), AT), "unknown")

    def test_the_newest_record_dates_the_work(self):
        later = {"id": "sub", "state": "working", "updated_at": "2026-01-01T00:20:00Z"}
        self.assertEqual(effects.classify(records("working", later), AT + effects.HUNG_S), "working")


class RootLock(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def git(self, *args, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd or self.tmp,
                       check=True, capture_output=True)

    def commit(self, seed, name):
        (seed / name).write_text(name)
        self.git("add", name, cwd=seed)
        self.git("commit", "-qm", name, cwd=seed)
        self.git("push", "-q", "origin", "main", cwd=seed)

    def test_two_fast_forwards_at_once_take_turns(self):
        self.git("init", "-q", "--bare", "--initial-branch=main", "origin.git")
        self.git("clone", "-q", "origin.git", "seed")
        seed = self.tmp / "seed"
        self.git("checkout", "-qb", "main", cwd=seed)
        self.commit(seed, "a")
        self.git("clone", "-q", "origin.git", "root")
        self.commit(seed, "b")
        # A git that holds each fetch for half a second and logs its start and end.
        log, bin_dir = self.tmp / "fetches.log", self.tmp / "bin"
        bin_dir.mkdir()
        (bin_dir / "git").write_text(
            f'#!/bin/sh\ncase " $* " in *" fetch "*) echo start >> {log}; sleep 0.5; "{shutil.which("git")}" "$@"; '
            f'rc=$?; echo end >> {log}; exit $rc;; esac\nexec "{shutil.which("git")}" "$@"\n')
        (bin_dir / "git").chmod(0o755)
        got = []
        with mock.patch.dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}"):
            runs = [threading.Thread(target=lambda: got.append(effects.fast_forward(str(self.tmp / "root"))))
                    for _ in range(2)]
            for t in runs:
                t.start()
            for t in runs:
                t.join()
        self.assertEqual(got, ["", ""])
        self.assertEqual(log.read_text().split(), ["start", "end", "start", "end"])
        heads = [subprocess.run(["git", "-C", str(self.tmp / where), "rev-parse", "main"], capture_output=True,
                                text=True).stdout for where in ("root", "origin.git")]
        self.assertEqual(heads[0], heads[1])


def task(name, state="active", owner="claude-code:c1", **more):
    return {"id": name, "lead": name, "state": state, "title": name, "updated": "2026-01-01T00:00:00Z",
            "fields": {"owner": owner} if owner else {}, **more}


def pane(name, owner="claude-code:c1"):
    return {"name": name, "owner": effects.owner_hash(owner), "session": "s1", "block": f"p-{name}"}


class LeadRules(unittest.TestCase):
    def test_gone_together_needs_more_than_half_of_the_resumable_leads_and_two(self):
        rows = [[task(n), "-", "-", "none"] for n in ("a", "b", "c")]
        self.assertEqual(effects.gone_together(rows, [], lambda t: False), {"a", "b", "c"})
        self.assertEqual(effects.gone_together(rows, [pane("c")], lambda t: False), {"a", "b"})
        self.assertEqual(effects.gone_together(rows, [pane("b"), pane("c")], lambda t: False), set())
        self.assertEqual(effects.gone_together(rows[:1], [], lambda t: False), set())
        # A task already resumed, waiting, with no owner, not active, or on another conversation's pane is not counted.
        self.assertEqual(effects.gone_together(rows, [pane("c")], lambda t: t["id"] == "a"), set())
        held = [[task("a"), "-", "b", "waiting"], [task("b", owner=None), "-", "-", "none"],
                [task("c", state="todo"), "-", "-", "none"], [task("d"), "-", "-", "none"], [task("e"), "-", "-", "none"]]
        self.assertEqual(effects.gone_together(held, [pane("d", "claude-code:other")], lambda t: False), set())
        self.assertEqual(effects.gone_together(held, [], lambda t: False), {"d", "e"})

    def test_lead_panes_match_the_lead_name_then_the_owner(self):
        t = task("a")
        self.assertEqual(effects.lead_panes(t, [pane("a"), pane("a", "claude-code:x"), pane("b")]),
                         ([pane("a"), pane("a", "claude-code:x")], [pane("a")]))
        self.assertEqual(effects.lead_panes(task("a", owner=None), [pane("a")]), ([pane("a")], []))

    def test_due_reminders_skip_the_sent_and_the_future(self):
        t = task("a", reminders=[{"n": 1, "due": "2026-01-01T00:00:00Z", "text": "now"},
                                 {"n": 2, "due": "2026-01-01T01:00:00Z", "text": "later"},
                                 {"n": 3, "due": "2025-12-31T00:00:00Z", "text": "sent"}])
        self.assertEqual(effects.due_reminders(t, AT, lambda n: n == 3), [(1, "now")])
        with self.assertRaises(ValueError):
            effects.due_reminders(task("a", reminders=[{"n": 1, "due": "junk", "text": "x"}]), AT, lambda n: False)

    def test_row_problem_names_what_the_tick_cannot_read(self):
        self.assertIsNone(effects.row_problem(task("a")))
        self.assertIsNone(effects.row_problem(task("a", state="todo", updated="junk")))
        self.assertEqual(effects.row_problem(task("a", updated="garbage")), "updated 'garbage' is not a time")
        self.assertEqual(effects.row_problem(dict(task("a"), fields=["x"])), "fields is not an object")
        self.assertEqual(effects.row_problem(dict(task("a"), fields={"owner": 1})), "a field is not text")
        for bad in ([{"n": 1, "due": "junk", "text": "x"}], [{"due": "2026-01-01T00:00:00Z", "text": "x"}], "x"):
            with self.subTest(reminders=bad):
                self.assertEqual(effects.row_problem(task("a", reminders=bad)), "a reminder is not {n, due, text}")

    def test_alert_line_puts_decisions_first(self):
        self.assertEqual(effects.alert_line({"owner:a", "waiting:b", "evidence:c", "silent:a"}),
                         "decision: evidence:c waiting:b ops: owner:a silent:a")
        self.assertEqual(effects.alert_line({"owner:a"}), "ops: owner:a")


if __name__ == "__main__":
    unittest.main()
