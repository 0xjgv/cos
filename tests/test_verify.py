"""Covers cos verify (cos/bin/verify.py) on a scratch repo: its record, its unit audit by the base's runner, judge."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERIFY = ROOT / "cos/bin/verify.py"
# The scratch repo's one Python test file: B2 runs unless tests/skip_b2 exists, so a head can drop B2 by adding a file
# and leave this one untouched.
TEST_B = """import os
import unittest


class B1(unittest.TestCase):
    def test_one(self):
        pass


if not os.path.exists(os.path.join(os.path.dirname(__file__), "skip_b2")):
    class B2(unittest.TestCase):
        def test_two(self):
            pass
"""
UNITS = ["a.sh", "test_b.B1", "test_b.B2"]


class Verify(unittest.TestCase):
    """A bare origin whose main holds this checkout's scripts/test.py, a Makefile running it, tests/a.sh and
    tests/test_b.py; the lead's worktree a clone of it on a branch; ledger a stub that shows task a."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        (t / "bin").mkdir()
        ledger = t / "bin/ledger"
        ledger.write_text(f'#!/bin/sh\n[ "$1 $2 $3" = "show --json a" ] && exec cat {t}/task.json\n'
                          'echo \'{"error": "unknown_task"}\'; exit 1\n')
        ledger.chmod(0o755)
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "COS_STATE")}
        # HOME of its own: the scratch runner takes its slots there, not beside a runner this one runs under.
        self.env.update(PATH=f"{t / 'bin'}:{os.environ['PATH']}", COS_STATE=str(t / "state"), HOME=str(t / "home"),
                        GIT_CONFIG_GLOBAL=str(t / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n"
                                     "[init]\n\tdefaultBranch = main\n[advice]\n\tdetachedHead = false\n")
        self.seed = t / "seed"
        self.git(t, "init", "-q", "seed")
        self.write(self.seed, {"scripts/test.py": (ROOT / "scripts/test.py").read_text(),
                               "Makefile": "test:\n\tpython3 scripts/test.py\n",
                               "tests/a.sh": "echo a: ok\n", "tests/test_b.py": TEST_B})
        self.git(self.seed, "add", "-A")
        self.git(self.seed, "commit", "-qm", "base")
        self.git(t, "init", "-q", "--bare", "origin.git")
        self.git(self.seed, "push", "-q", str(t / "origin.git"), "main")
        self.wt = t / "lead"
        self.git(t, "clone", "-q", str(t / "origin.git"), "lead")
        self.git(self.wt, "checkout", "-qb", "feat")
        self.task()

    def git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], env=self.env, check=True, capture_output=True,
                              text=True).stdout.strip()

    def write(self, repo, files):
        for name, text in files.items():
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            (repo / name).write_text(text)

    def task(self, **fields):
        (self.tmp / "task.json").write_text(json.dumps({"id": "a", "state": fields.pop("state", "active"), "fields": {
            "check": "make test", "worktree": str(self.wt), "pr": "https://github.com/o/r/pull/1", **fields}}))

    def commit(self, files=None, delete=()):
        """The lead's head after a commit of files written and paths deleted."""
        self.write(self.wt, files or {"x.txt": "x\n"})
        for name in delete:
            (self.wt / name).unlink()
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-qm", "change")
        return self.git(self.wt, "rev-parse", "HEAD")

    def verify(self, *args):
        """cos verify run as cos runs it: the file itself, under its shebang's python3."""
        return subprocess.run([str(VERIFY), *args], env=self.env, capture_output=True, text=True, timeout=300)

    def record(self, sha):
        return json.loads((self.tmp / "state/verify" / f"{sha}.json").read_text())

    def judge(self, sha, command="make test"):
        r = self.verify("--judge", sha, command)
        return r.returncode, r.stdout.strip()

    def test_a_good_head_passes_and_its_record_binds_that_commit_alone(self):
        sha = self.commit()
        r = self.verify("a")
        path = self.tmp / "state/verify" / f"{sha}.json"
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertRegex(r.stdout, rf"^verify: pass at {sha[:7]} in \d+s: {path}\n$")
        rec = self.record(sha)
        base = self.git(self.tmp / "origin.git", "rev-parse", "main")
        self.assertEqual({k: rec[k] for k in ("sha", "base", "verifier", "command", "exit", "verdict", "why", "units")},
                         {"sha": sha, "base": base, "verifier": "0.0.0@", "command": "make test", "exit": 0,
                          "verdict": "pass", "why": [],
                          "units": {"required": 3, "listed": 3, "ok": 3, "not_run": [], "dropped": [], "removed": []}})
        self.assertEqual(len(rec["load"]), 2)
        self.assertIn("ok", Path(rec["log"]).read_text())
        # Its own worktrees and marker are gone; the lead's is as it was.
        self.assertEqual(self.git(self.wt, "worktree", "list", "--porcelain").count("worktree "), 1)
        self.assertEqual(list((self.tmp / "state/verify/work").iterdir()), [])
        self.assertFalse((self.tmp / "state/verify" / f"{sha}.running").exists())
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")
        self.assertEqual(self.judge(sha), (0, str(path)))
        # A record binds its SHA and command: a later commit has none, and another command is not this one.
        self.assertEqual(self.judge(self.commit({"y.txt": "y\n"})), (1, "no record"))
        self.assertEqual(self.judge(sha, "make ci"), (1, "for another command"))

    def test_a_unit_the_head_fails_fails_with_the_checks_exit(self):
        sha = self.commit({"tests/a.sh": "echo a: broken; exit 1\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["the check exited 2", "not run or failed: a.sh"]))
        self.assertEqual(self.judge(sha), (1, "the check exited 2"))

    def test_a_head_whose_runner_skips_a_units_run_fails(self):
        # Tamper 1: the head's runner leaves a.sh out of its run, keeping a.sh: make test exits 0.
        runner = (self.wt / "scripts/test.py").read_text()
        anchor = "    names = {name for name, _ in found}\n"
        self.assertIn(anchor, runner)
        skip = '    found = [u for u in found if u[0] != "a.sh"]\n'
        sha = self.commit({"scripts/test.py": runner.replace(anchor, skip + anchor)})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["not run or failed: a.sh"]))
        rec = self.record(sha)
        self.assertEqual((rec["exit"], rec["verdict"], rec["units"]["not_run"]), (0, "fail", ["a.sh"]))
        self.assertEqual(self.judge(sha), (1, "not run or failed: a.sh"))

    def test_a_head_whose_make_test_runs_no_unit_fails(self):
        # Tamper 2: make test exits 0 and runs nothing.
        sha = self.commit({"Makefile": "test:\n\t@echo all tests passed\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["no unit ran, and the base requires 3", *(f"not run or failed: {u}" for u in UNITS)]))
        self.assertEqual(self.record(sha)["exit"], 0)

    def test_a_class_the_head_deletes_from_a_file_it_changes_passes_as_removed(self):
        sha = self.commit({"tests/test_b.py": TEST_B.split("\n\nif not")[0] + "\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, ["removed in diff: test_b.B2"]))
        self.assertEqual(self.record(sha)["units"],
                         {"required": 3, "listed": 2, "ok": 2, "not_run": [], "dropped": [], "removed": ["test_b.B2"]})
        self.assertEqual(self.judge(sha)[0], 0)

    def test_a_deleted_or_renamed_unit_file_passes_as_removed(self):
        sha = self.commit(delete=["tests/a.sh"])
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, ["removed in diff: a.sh"]))
        self.assertEqual(self.record(sha)["units"]["removed"], ["a.sh"])
        # A rename is the old file's delete: its units are removed, the new file's run.
        sha = self.commit({"tests/test_c.py": TEST_B}, delete=["tests/test_b.py"])
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (0, ["removed in diff: a.sh", "removed in diff: test_b.B1", "removed in diff: test_b.B2"]))
        self.assertEqual(self.record(sha)["units"]["listed"], 2)

    def test_a_unit_gone_while_the_diff_leaves_its_file_alone_fails_as_dropped(self):
        sha = self.commit({"tests/skip_b2": ""})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["dropped: test_b.B2"]))
        self.assertEqual(self.record(sha)["units"]["dropped"], ["test_b.B2"])

    def test_a_base_whose_runner_lists_nothing_judges_by_the_exit_alone(self):
        # main moves to a runner with no --list, as every base before cos verify has.
        self.write(self.seed, {"scripts/test.py": 'import sys\nsys.exit(2 if "--list" in sys.argv else 0)\n'})
        self.git(self.seed, "commit", "-qam", "a runner with no --list")
        self.git(self.seed, "push", "-q", str(self.tmp / "origin.git"), "main")
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.record(sha)["units"], self.record(sha)["verdict"]), (None, "pass"))
        sha = self.commit({"Makefile": "test:\n\texit 1\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["the check exited 2"]))
        self.assertIsNone(self.record(sha)["units"])

    def test_a_live_run_holds_its_sha_and_a_dead_ones_marker_is_replaced(self):
        sha = self.commit()
        marker = self.tmp / "state/verify" / f"{sha}.running"
        marker.parent.mkdir(parents=True)
        marker.write_text(str(os.getpid()))
        self.assertEqual(self.judge(sha), (1, "running"))
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stderr), (2, f"cos verify: a: a run at {sha[:7]} is in progress\n"))
        dead = subprocess.run([sys.executable, "-c", "import os; print(os.getpid())"], capture_output=True, text=True)
        marker.write_text(dead.stdout.strip())
        self.assertEqual(self.judge(sha), (1, "no record"))
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertFalse(marker.exists())
        # A record copied to another SHA's name is for another head.
        other = self.commit({"y.txt": "y\n"})
        shutil.copy(self.tmp / "state/verify" / f"{sha}.json", self.tmp / "state/verify" / f"{other}.json")
        self.assertEqual(self.judge(other), (1, "for another head"))

    def test_it_refuses_a_task_it_cannot_verify(self):
        self.commit()
        (self.wt / ".cos").mkdir()
        (self.wt / ".cos/evidence.json").write_text("{}")  # the lead's evidence is no dirt
        (self.wt / "x.txt").write_text("edited\n")
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stderr),
                         (2, f"cos verify: a: {self.wt} has uncommitted changes: commit first\n"))
        self.git(self.wt, "checkout", "x.txt")
        for fields, why in (({"check": ""}, "a: no check field, so nothing to verify: cos evidence stays its gate"),
                            ({"state": "done"}, "a: no open task"),
                            ({"worktree": str(self.tmp / "gone")}, f"a: {self.tmp / 'gone'} is not a git worktree "
                                                                     "with a commit")):
            self.task(**fields)
            r = self.verify("a")
            self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", f"cos verify: {why}\n"), fields)
        r = self.verify("b")
        self.assertEqual((r.returncode, r.stderr), (2, "cos verify: b: no open task\n"))
        r = self.verify("a", "b")
        self.assertEqual((r.returncode, r.stderr), (2, "usage: cos verify [<task>]\n"))
        self.assertFalse((self.tmp / "state/verify").exists() and any((self.tmp / "state/verify").glob("*.json")))


if __name__ == "__main__":
    unittest.main()
