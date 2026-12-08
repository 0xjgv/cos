"""Covers cos verify (cos/bin/verify.py) on a scratch repo: its record, its unit audit by the base's runner, judge."""
import errno
import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
import test_land  # noqa: E402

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
# A class main adds to tests/test_b.py after the lead branched.
B3 = """

class B3(unittest.TestCase):
    def test_three(self):
        pass
"""
# The trees the base's runner lists, in the order a failure to list each is told.
WHOSE = ("the merge-base's", "the head's", "the base's")
# A runner that predates --list, as every base before cos verify has: argparse refuses it, though its text names it.
PREDATES_LIST = "import argparse\n\n# --list is no option here.\nargparse.ArgumentParser().parse_args()\n"


class Verify(unittest.TestCase):
    """A bare origin whose main holds this checkout's scripts/test.py, a Makefile running it, tests/a.sh and
    tests/test_b.py; the lead's worktree a clone of it on a branch; ledger a stub that shows task a, but under a
    GIT_DIR, where a ledger with no LEDGER_DIR is that other repo's."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        (t / "bin").mkdir()
        ledger = t / "bin/ledger"
        ledger.write_text(f'#!/bin/sh\n[ -z "$GIT_DIR" ] && [ "$1 $2 $3" = "show --json a" ] && '
                          f'exec cat {t}/task.json\necho \'{{"error": "unknown_task"}}\'; exit 1\n')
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

    def verify(self, *args, env=None):
        """cos verify run as cos runs it: the file itself, under its shebang's python3, from a directory of the
        caller's own."""
        return subprocess.run([str(VERIFY), *args], env=env or self.env, cwd=self.tmp, capture_output=True, text=True,
                              timeout=300)

    def injected(self, fault):
        """cos verify a, run in a python3 that first runs fault, Python patching its own process."""
        code = (f"import runpy, sys\n{fault}\nsys.path.insert(0, {str(VERIFY.parent)!r})\n"
                f"sys.argv = [{str(VERIFY)!r}, 'a']\nrunpy.run_path(sys.argv[0], run_name='__main__')\n")
        return subprocess.run(["python3", "-c", code], env=self.env, cwd=self.tmp, capture_output=True, text=True,
                              timeout=300)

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
        # The head holds main's tip, so the check ran on the head itself.
        self.assertEqual({k: rec[k] for k in ("sha", "base", "default_branch", "merge_base", "merged", "verifier",
                                              "command", "exit", "verdict", "why", "units")},
                         {"sha": sha, "base": base, "default_branch": "main", "merge_base": base, "merged": sha,
                          "verifier": "0.0.0@", "command": "make test", "exit": 0, "verdict": "pass", "why": [],
                          "units": {"required": 3, "listed": 3, "ok": 3, "not_run": [], "dropped": [], "removed": []}})
        self.assertEqual(len(rec["load"]), 2)
        # The log is this attempt's own: its SHA, the UTC time and the pid.
        self.assertRegex(rec["log"], rf"/{sha}\.\d{{8}}T\d{{6}}Z-\d+\.log$")
        self.assertIn("ok", Path(rec["log"]).read_text())
        # Its own worktrees and the ref it fetched the base into are gone; the lead's worktree is as it was, its
        # FETCH_HEAD (none) too.
        self.assertEqual(self.git(self.wt, "worktree", "list", "--porcelain").count("worktree "), 1)
        self.assertEqual(list((self.tmp / "state/verify/work").iterdir()), [])
        self.assertEqual(self.git(self.wt, "for-each-ref", "refs/cos-verify"), "")
        self.assertEqual(self.git(self.wt, "status", "--porcelain"), "")
        self.assertFalse((self.wt / ".git/FETCH_HEAD").exists())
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
                         (0, ["removed in diff: a.sh, test_b.B1, test_b.B2"]))
        self.assertEqual(self.record(sha)["units"]["listed"], 2)

    def test_a_deleted_unit_file_whose_name_is_not_ascii_passes_as_removed(self):
        # Without -z, git diff quotes the name ("tests/caf\303\251.sh"), which matches no unit's file.
        self.main_moves_on({"tests/café.sh": "echo café.sh: ok\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit(delete=["tests/café.sh"])
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, ["removed in diff: café.sh"]), r.stderr)
        self.assertEqual(self.record(sha)["units"]["removed"], ["café.sh"])

    def test_a_test_the_head_skips_passes_and_is_counted_over_every_runner_the_check_ran(self):
        skip = TEST_B.replace("    def test_one", "    @unittest.skip('x')\n    def test_one")
        # Two shards, the skip in the first: its summary is not the log's last.
        sha = self.commit({"tests/test_b.py": skip,
                           "Makefile": "test:\n\tpython3 scripts/test.py test_b\n\tpython3 scripts/test.py a.sh\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, ["1 tests skipped"]))
        self.assertEqual(self.record(sha)["skipped"], 1)
        self.assertTrue(self.judge(sha)[1].endswith(f"{sha}.json; 1 tests skipped"), self.judge(sha))

    def test_a_unit_gone_while_the_diff_leaves_its_file_alone_fails_as_dropped(self):
        sha = self.commit({"tests/skip_b2": ""})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["dropped: test_b.B2"]))
        self.assertEqual(self.record(sha)["units"]["dropped"], ["test_b.B2"])

    def main_moves_on(self, files):
        """main's new tip, after a commit of files the lead's branch does not have (None deletes one)."""
        self.write(self.seed, {k: v for k, v in files.items() if v is not None})
        for name in (k for k, v in files.items() if v is None):
            (self.seed / name).unlink()
        self.git(self.seed, "add", "-A")
        self.git(self.seed, "commit", "-qm", "main moves on")
        self.git(self.seed, "push", "-q", str(self.tmp / "origin.git"), "main")
        return self.git(self.seed, "rev-parse", "HEAD")

    def test_the_check_runs_on_the_head_merged_onto_mains_tip_where_a_unit_main_adds_runs_unrequired(self):
        fork = self.git(self.wt, "rev-parse", "HEAD")
        tip = self.main_moves_on({"tests/c.sh": "echo c: ok\n"})
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)
        rec = self.record(sha)
        # The merge is a commit of main's tip and the head, in that order, as GitHub merges the head into main; main's
        # c.sh is in it and ran.
        self.assertEqual(self.git(self.wt, "rev-list", "--parents", "-n", "1", rec["merged"]).split()[1:], [tip, sha])
        self.assertIn("c.sh", Path(rec["log"]).read_text())
        self.assertEqual((rec["sha"], rec["base"], rec["default_branch"], rec["merge_base"], rec["units"]),
                         (sha, tip, "main", fork, {"required": 3, "listed": 4, "ok": 4, "not_run": [], "dropped": [],
                                                   "removed": []}))
        # The same head and base make the same merge.
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual(self.record(sha)["merged"], rec["merged"])
        self.assertEqual(self.judge(sha), (0, str(self.tmp / "state/verify" / f"{sha}.json")))

    def test_a_head_that_passes_alone_fails_once_main_moves_to_break_it(self):
        # The head's new unit reads a.sh's text, which main changes after the lead branched: each side alone passes.
        sha = self.commit({"tests/d.sh": "grep -qx 'echo a: ok' tests/a.sh\n"})
        tip = self.main_moves_on({"tests/a.sh": "echo a: still ok\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["the check exited 2", "not run or failed: d.sh"]))
        rec = self.record(sha)
        self.assertEqual((rec["base"], rec["units"]["listed"]), (tip, 4))
        self.assertEqual(self.judge(sha), (1, "the check exited 2"))
        # Merged with main, the head passes again.
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit({"tests/d.sh": "grep -qx 'echo a: still ok' tests/a.sh\n"})
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual(self.record(sha)["merged"], sha)

    def test_a_head_main_already_holds_runs_on_mains_tip(self):
        # main takes the head, then adds a unit that fails: what lands is main's tip, not the head alone.
        sha = self.commit({"tests/d.sh": "exit 0\n"})
        self.git(self.wt, "push", "-q", "origin", f"{sha}:refs/heads/main")
        self.git(self.seed, "pull", "-q", "--ff-only", str(self.tmp / "origin.git"), "main")
        tip = self.main_moves_on({"tests/e.sh": "exit 1\n"})
        r = self.verify("a")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.record(sha)["merged"], tip)
        self.assertIn("not run or failed: e.sh", r.stdout.splitlines())

    def test_a_head_that_conflicts_with_mains_tip_fails_and_runs_nothing(self):
        # main and the head each append to tests/test_b.py.
        tip = self.main_moves_on({"tests/test_b.py": TEST_B + B3})
        sha = self.commit({"tests/test_b.py": TEST_B + "\n\n# edited\n"})
        r = self.verify("a")
        why = f"conflicts with main@{tip[:7]}: tests/test_b.py"
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [why]))
        rec = self.record(sha)
        self.assertEqual({k: rec[k] for k in ("sha", "base", "merged", "exit", "verdict", "why", "units", "log")},
                         {"sha": sha, "base": tip, "merged": None, "exit": None, "verdict": "fail", "why": [why],
                          "units": None, "log": None})
        self.assertEqual(list((self.tmp / "state/verify").glob("*.log")), [])
        self.assertEqual(self.judge(sha), (1, why))

    def test_the_head_merges_into_mains_tip_as_github_merges_it(self):
        # u.txt merges by union on both sides, which keeps the first side's line first: main's, then the head's.
        self.main_moves_on({".gitattributes": "u.txt merge=union\n", "u.txt": "x\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        tip = self.main_moves_on({"u.txt": "x\nmain\n"})
        self.task(check=f"printf 'x\\nmain\\nhead\\n' | cmp - u.txt && test \"$(git rev-parse HEAD^1)\" = {tip} "
                        "&& make test")
        sha = self.commit({"u.txt": "x\nhead\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)
        self.assertEqual(self.git(self.wt, "rev-list", "--parents", "-n", "1", self.record(sha)["merged"]).split()[1:],
                         [tip, sha])

    def test_the_merge_reads_merge_attributes_from_mains_tip_not_the_leads_checkout(self):
        # The head alone marks tests/test_b.py merge=union, which would keep both appends: main's tip does not.
        tip = self.main_moves_on({"tests/test_b.py": TEST_B + B3})
        sha = self.commit({"tests/test_b.py": TEST_B + "\n\n# edited\n",
                           ".gitattributes": "tests/test_b.py merge=union\n"})
        r = self.verify("a")
        why = f"conflicts with main@{tip[:7]}: tests/test_b.py"
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [why]))
        self.assertEqual(self.record(sha)["merged"], None)

    def test_the_merge_is_dated_a_second_after_its_newer_parent(self):
        # A check that reads recent history (git log --since) finds the merge as new as what it merges: main's tip
        # newer than the head, then the head newer than main's tip.
        with mock.patch.dict(self.env, GIT_COMMITTER_DATE="@2000000000 +0000"):
            self.main_moves_on({"tests/c.sh": "echo c: ok\n"})
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual(self.git(self.wt, "show", "-s", "--format=%at %ct", self.record(sha)["merged"]),
                         "2000000001 2000000001")
        with mock.patch.dict(self.env, GIT_COMMITTER_DATE="@2100000000 +0000"):
            sha = self.commit({"y.txt": "y\n"})
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual(self.git(self.wt, "show", "-s", "--format=%at %ct", self.record(sha)["merged"]),
                         "2100000001 2100000001")

    def test_a_conflict_on_a_path_the_locale_cannot_decode_fails_the_record_an_earlier_pass_stood_on(self):
        self.main_moves_on({"café.txt": "x\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit({"café.txt": "head\n"})
        self.assertEqual(self.verify("a").returncode, 0)
        tip = self.main_moves_on({"café.txt": "main\n"})
        # ASCII is this locale's encoding, with Python's UTF-8 mode off: git's path bytes are no text here.
        r = self.verify("a", env=dict(self.env, LC_ALL="C", PYTHONUTF8="0"))
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:], r.stderr),
                         (1, [f"conflicts with main@{tip[:7]}: caf\\xe9.txt"], ""))
        why = f"conflicts with main@{tip[:7]}: café.txt"
        self.assertEqual(self.record(sha)["why"], [why])
        self.assertEqual(self.judge(sha), (1, why))

    def test_a_unit_the_head_drops_from_a_file_only_main_changed_fails_as_dropped(self):
        # main adds a comment to tests/test_b.py and keeps B2; the head drops B2 by adding tests/skip_b2.
        self.main_moves_on({"tests/test_b.py": "# main's comment\n" + TEST_B})
        sha = self.commit({"tests/skip_b2": ""})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["dropped: test_b.B2"]))
        self.assertEqual(self.record(sha)["units"],
                         {"required": 3, "listed": 2, "ok": 2, "not_run": [], "dropped": ["test_b.B2"], "removed": []})

    def test_a_head_that_holds_mains_tip_runs_alone_and_one_main_holds_runs_on_mains_tip(self):
        self.main_moves_on({"tests/c.sh": "echo c: ok\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual((self.record(sha)["merged"], self.record(sha)["units"]["listed"]), (sha, 4))
        # main takes the head, then moves on with d.sh: what lands is main's tip, so the check runs there.
        self.git(self.wt, "push", "-q", "origin", "HEAD:main")
        self.git(self.seed, "pull", "-q", "--no-rebase", str(self.tmp / "origin.git"), "main")
        tip = self.main_moves_on({"tests/d.sh": "echo d: ok\n"})
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec = self.record(sha)
        self.assertEqual((rec["base"], rec["merge_base"], rec["merged"], rec["units"]["listed"]), (tip, sha, tip, 5))

    def test_a_unit_main_deletes_after_the_branch_point_is_neither_dropped_nor_removed(self):
        self.main_moves_on({"tests/a.sh": None})
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["units"],
                         {"required": 3, "listed": 2, "ok": 2, "not_run": [], "dropped": [], "removed": []})

    def test_a_class_main_adds_to_a_file_the_head_changes_is_not_removed_in_diff(self):
        self.main_moves_on({"tests/test_b.py": TEST_B + B3})
        sha = self.commit({"tests/test_b.py": "# edited\n" + TEST_B})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["units"],
                         {"required": 3, "listed": 4, "ok": 4, "not_run": [], "dropped": [], "removed": []})

    def test_a_base_whose_runner_predates_list_or_has_none_judges_by_the_exit_alone(self):
        self.main_moves_on({"scripts/test.py": PREDATES_LIST})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual((self.record(sha)["units"], self.record(sha)["verdict"]), (None, "pass"))
        sha = self.commit({"Makefile": "test:\n\texit 1\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["the check exited 2"]))
        self.assertIsNone(self.record(sha)["units"])
        # main with no runner at all.
        (self.seed / "scripts/test.py").unlink()
        self.main_moves_on({})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit({"Makefile": "test:\n\ttrue\n"})
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIsNone(self.record(sha)["units"])

    def test_a_head_forked_before_main_took_list_is_audited_by_mains_runner(self):
        # The lead forked from a main whose runner predates --list, as every PR open at the rollout did, and main took
        # it after: main's runner lists the merge-base's tree, so a head whose make test runs a.sh alone fails.
        runner = (ROOT / "scripts/test.py").read_text()
        fork = self.main_moves_on({"scripts/test.py": PREDATES_LIST})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        self.main_moves_on({"scripts/test.py": runner})
        sha = self.commit({"scripts/test.py": runner, "Makefile": "test:\n\tpython3 scripts/test.py a.sh\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["not run or failed: test_b.B1", "not run or failed: test_b.B2"]))
        self.assertEqual((self.record(sha)["merge_base"], self.record(sha)["units"]["required"]), (fork, 3))

    def test_mains_runner_lists_from_its_own_checkout_wherever_cos_verify_runs(self):
        # main's runner loads its work from a path relative to the cwd; cos verify runs from a directory with no such
        # file.
        self.main_moves_on({"scripts/impl.py": (ROOT / "scripts/test.py").read_text(),
                            "scripts/test.py": "import runpy\n\n"
                                               "runpy.run_path('scripts/impl.py', run_name='__main__')\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["units"],
                         {"required": 3, "listed": 3, "ok": 3, "not_run": [], "dropped": [], "removed": []})

    def test_only_argparse_refusing_list_itself_leaves_the_exit_alone_to_judge(self):
        # main's runner takes --list, but the helper it lists through refuses --list-classes as argparse does, exit 2.
        self.main_moves_on({
            "scripts/helper.py": "import argparse\n\nargparse.ArgumentParser().parse_args()\n",
            "scripts/test.py": "import argparse, subprocess, sys\nfrom pathlib import Path\n\n"
                               "p = argparse.ArgumentParser()\np.add_argument('--list', action='store_true')\n"
                               "p.add_argument('--root')\np.parse_args()\n"
                               "sys.exit(subprocess.run([sys.executable, str(Path(__file__).with_name('helper.py')), "
                               "'--list-classes']).returncode)\n"})
        # The head's make test runs a.sh alone, so the check passes on the merge with main's runner.
        self.commit({"Makefile": "test:\n\tsh tests/a.sh\n"})
        r = self.verify("a")
        refused = "helper.py: error: unrecognized arguments: --list-classes"
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, [f"the base's runner could not list {whose} units: {refused}" for whose in WHOSE]))
        # argparse's own refusal of --list, word for word, from a runner that exits 1.
        refused = "test.py: error: unrecognized arguments: --list --root"
        self.main_moves_on({"scripts/test.py": f"import sys\n\nsys.exit({refused!r})\n"})
        self.commit({"y.txt": "y\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, [f"the base's runner could not list {whose} units: {refused}" for whose in WHOSE]))

    def test_the_base_runner_lists_beside_its_modules_and_a_listing_that_fails_fails_the_head(self):
        # main's runner hands its work to a module beside it, so its own text never names --list: run from its own
        # checkout, it lists all the same, and a head whose make test runs a.sh alone fails.
        runner = (ROOT / "scripts/test.py").read_text()
        self.main_moves_on({"scripts/impl.py": runner, "scripts/test.py": "import impl\n\nimpl.main()\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit({"Makefile": "test:\n\tpython3 scripts/test.py a.sh\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["not run or failed: test_b.B1", "not run or failed: test_b.B2"]))
        # git failing to read main's tree is no runner absent: the run refuses, and the record stays failed.
        fails = self.tmp / "gitfails"
        fails.mkdir()
        (fails / "git").write_text(f'#!/bin/sh\ncase " $* " in *" ls-tree "*) echo "fatal: injected" >&2; exit 128 ;; '
                                   f'esac\nexec {shutil.which("git")} "$@"\n')
        (fails / "git").chmod(0o755)
        r = self.verify("a", env=dict(self.env, PATH=f"{fails}:{self.env['PATH']}"))
        self.assertEqual((r.returncode, r.stderr), (2, "cos verify: git ls-tree --name-only failed: fatal: injected\n"))
        self.assertEqual(self.judge(sha), (1, "not run or failed: test_b.B1"))
        # A runner that lists, but not here: with no audit, no pass, though the check, its own run, passes.
        anchor = "    if args.list:\n        print("
        self.assertIn(anchor, runner)
        self.main_moves_on({"scripts/impl.py": runner.replace(anchor, "    if args.list:\n"
                                                                      "        sys.exit('cannot list here')\n"
                                                                      "        print(")})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit({"Makefile": "test:\n\tpython3 scripts/test.py\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, [f"the base's runner could not list {whose} units: cannot list here" for whose in WHOSE]))
        self.assertEqual((self.record(sha)["exit"], self.record(sha)["units"]), (0, None))

    def test_a_check_that_changes_a_tracked_file_or_moves_head_fails(self):
        # It regenerates x.txt, then runs every unit.
        self.commit({"x.txt": "x\n", "Makefile": "test:\n\techo regenerated >x.txt\n\tpython3 scripts/test.py\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["the check changed tracked files"]))
        parent = self.git(self.wt, "rev-parse", "HEAD")
        sha = self.commit({"Makefile": "test:\n\tgit checkout -q --detach HEAD^\n\tpython3 scripts/test.py\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, [f"the check moved HEAD from {sha[:7]} to {parent[:7]}"]))

    def test_a_check_that_leaves_head_unreadable_fails_the_record_an_earlier_pass_stood_on(self):
        # Once flag exists, the check puts its checkout on an orphan branch, with no HEAD commit, and fails.
        flag = self.tmp / "flag"
        sha = self.commit({"Makefile": f"test:\n\t[ ! -e {flag} ] || {{ git checkout -q --orphan gone; exit 1; }}\n"
                                       "\tpython3 scripts/test.py\n"})
        self.assertEqual(self.verify("a").returncode, 0)
        flag.touch()
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:3]),
                         (1, ["the check exited 2", "could not read the checkout after the check: git rev-parse "
                                                    "--verify failed: fatal: Needed a single revision"]))
        self.assertEqual(self.judge(sha), (1, "the check exited 2"))
        self.assertEqual(list((self.tmp / "state/verify/work").iterdir()), [])

    def test_a_git_that_cannot_be_started_after_the_check_fails_the_record_an_earlier_pass_stood_on(self):
        flag = self.tmp / "flag"
        sha = self.commit({"Makefile": f"test:\n\t[ ! -e {flag} ]\n\tpython3 scripts/test.py\n"})
        self.assertEqual(self.verify("a").returncode, 0)
        flag.touch()
        # The rerun's check exits 2, and the git status after it cannot start: fork fails, EAGAIN.
        r = self.injected("import errno, subprocess\nrun = subprocess.run\n\n"
                          "def fails(args, *a, **k):\n"
                          "    if '--untracked-files=no' in args:\n"
                          "        raise BlockingIOError(errno.EAGAIN, 'Resource temporarily unavailable')\n"
                          "    return run(args, *a, **k)\n\n"
                          "subprocess.run = fails\n")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:3]),
                         (1, ["the check exited 2", "could not read the checkout after the check: "
                                                    f"[Errno {errno.EAGAIN}] Resource temporarily unavailable"]))
        self.assertEqual(self.judge(sha), (1, "the check exited 2"))

    def test_what_discovery_writes_never_reaches_the_checkout_the_check_runs_in(self):
        # A test module writes a cache when imported, and the check wants it before it runs a unit: in a fresh checkout
        # of the head the check fails, so under cos verify, whose discovery imported that module, it fails too.
        sha = self.commit({"tests/test_d.py": "import pathlib\nimport unittest\n\n"
                                              "(pathlib.Path(__file__).parent / 'schema.cache').touch()\n\n\n"
                                              "class D(unittest.TestCase):\n    def test_d(self):\n        pass\n",
                           "Makefile": "test:\n\ttest -e tests/schema.cache\n\tpython3 scripts/test.py\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:2]), (1, ["the check exited 2"]))
        self.assertEqual(self.record(sha)["units"]["listed"], 4)

    def test_no_command_of_its_own_reads_a_callers_git_variables_or_a_replace_object(self):
        sha = self.commit()
        # A caller's own index, clean at the head, named by GIT_INDEX_FILE as a hook may: no checkout writes it.
        index = self.tmp / "index"
        shutil.copy(self.wt / ".git/index", index)
        env = dict(self.env, GIT_INDEX_FILE=str(index))
        r = self.verify("a", env=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(subprocess.run(["git", "-C", str(self.wt), "status", "--porcelain"], env=env,
                                        capture_output=True, text=True, check=True).stdout, "")
        # A GIT_DIR naming another repo reaches no ledger show, and a GIT_SHALLOW_FILE that cuts the head off its
        # parents, which leaves the merge-base none, reaches no git command.
        shallow = self.tmp / "shallow"
        shallow.write_text(sha + "\n")
        r = self.verify("a", env=dict(self.env, GIT_DIR=str(self.tmp / "origin.git"), GIT_SHALLOW_FILE=str(shallow)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # A replace object for the head, a commit whose make test fails: the head's own commit is the one judged.
        bad = self.commit({"Makefile": "test:\n\texit 1\n"})
        self.git(self.wt, "reset", "-q", "--hard", sha)
        self.git(self.wt, "replace", sha, bad)
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["units"]["ok"], 3)

    def test_a_lead_whose_checkout_is_sparse_runs_every_unit_all_the_same(self):
        self.git(self.wt, "sparse-checkout", "set", "scripts")
        self.assertFalse((self.wt / "tests").exists())
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["units"],
                         {"required": 3, "listed": 3, "ok": 3, "not_run": [], "dropped": [], "removed": []})

    def test_an_interrupted_rerun_leaves_the_records_log_as_it_was(self):
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        log = Path(self.record(sha)["log"])
        before = log.read_text()
        started = self.tmp / "started"
        self.task(check=f"touch {started}; sleep 60")
        run = subprocess.Popen([str(VERIFY), "a"], env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True)
        for _ in range(1200):
            if started.exists() or run.poll() is not None:
                break
            time.sleep(0.05)
        run.send_signal(signal.SIGTERM)
        out, err = run.communicate(timeout=60)
        self.assertEqual((run.returncode, out, err), (130, "", "cos verify: a: interrupted; no record written\n"))
        self.assertEqual(log.read_text(), before)
        self.assertEqual(self.judge(sha), (0, str(self.tmp / "state/verify" / f"{sha}.json")))
        self.assertEqual([p.name for p in log.parent.iterdir() if p.name.startswith(".")], [], "no temp file left")
        self.assertEqual(sorted(p.name for p in log.parent.glob("*.log")), [log.name], "no log of the rerun's")
        self.assertEqual(list((self.tmp / "state/verify/work").iterdir()), [])

    def test_a_rerun_that_cannot_write_its_record_leaves_the_records_log_as_it_was(self):
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        log = Path(self.record(sha)["log"])
        before = log.read_text()
        # The rerun's check takes the name cos verify writes its record through, by its pid, the check's parent's.
        root = self.tmp / "state/verify"
        self.task(check=f'echo the rerun; mkdir "{root}/.{sha}.json.$PPID"')
        r = self.verify("a")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("IsADirectoryError", r.stderr)
        self.assertEqual(log.read_text(), before)
        self.assertEqual(sorted(p.name for p in root.glob("*.log")), [log.name], "no log of the rerun's")
        self.assertEqual(self.judge(sha), (0, str(root / f"{sha}.json")))

    def test_a_run_interrupted_right_after_it_publishes_its_record_leaves_the_log_that_record_names(self):
        sha = self.commit()
        r = self.injected("import os, signal\nreplace = os.replace\n\n"
                          "def interrupted(src, dst):\n"
                          "    replace(src, dst)\n"
                          "    os.kill(os.getpid(), signal.SIGTERM)\n\n"
                          "os.replace = interrupted\n")
        self.assertEqual(r.returncode, 130, r.stdout + r.stderr)
        self.assertTrue(Path(self.record(sha)["log"]).exists())
        self.assertEqual(self.judge(sha), (0, str(self.tmp / "state/verify" / f"{sha}.json")))

    def test_judge_passes_only_a_record_that_is_a_pass_throughout(self):
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        path, rec = self.tmp / "state/verify" / f"{sha}.json", self.record(sha)
        for over, why in (({"exit": 2}, "not a consistent pass"), ({"why": None}, "not a consistent pass"),
                          ({"units": dict(rec["units"], not_run=["a.sh"])}, "not a consistent pass"),
                          ({"units": dict(rec["units"], dropped=["a.sh"])}, "not a consistent pass"),
                          ({"why": ["the check exited 2"]}, "the check exited 2"), ({"verdict": "fail"}, "failed"),
                          ({"why": [""], "verdict": "fail", "exit": 2}, "failed")):
            path.write_text(json.dumps(dict(rec, **over)))
            self.assertEqual(self.judge(sha), (1, why), over)

    def test_a_run_holds_its_sha_by_a_lock_on_its_marker_and_a_marker_no_one_locks_is_no_run(self):
        sha = self.commit()
        marker = self.tmp / "state/verify" / f"{sha}.running"
        marker.parent.mkdir(parents=True)
        # A marker left behind (a SIGKILLed run's) is no run, even one holding a live pid this user cannot signal.
        marker.write_text("1")
        self.assertEqual(self.judge(sha), (1, "no record"))
        with marker.open() as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.judge(sha), (1, "running"))
            r = self.verify("a")
            self.assertEqual((r.returncode, r.stderr), (2, f"cos verify: a: a run at {sha[:7]} is in progress\n"))
        self.assertEqual(self.verify("a").returncode, 0)
        # The run let go of it; a run that takes it again reads running, though the record there passed.
        with marker.open() as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.judge(sha), (1, "running"))
        # A record copied to another SHA's name is no record, and beside a marker there, for another head.
        other = self.commit({"y.txt": "y\n"})
        shutil.copy(self.tmp / "state/verify" / f"{sha}.json", self.tmp / "state/verify" / f"{other}.json")
        self.assertEqual(self.judge(other), (1, "no record"))
        (self.tmp / "state/verify" / f"{other}.running").touch()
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
        # A staged name that is not UTF-8, which git prints raw under core.quotePath=false, is dirt too.
        oid = self.git(self.wt, "hash-object", "-w", "x.txt")
        subprocess.run(["git", "-C", str(self.wt), "-c", "core.quotePath=false", "update-index", "--add", "--cacheinfo",
                        f"100644,{oid},".encode() + b"bad\xff.bin"], env=self.env, check=True)
        self.git(self.wt, "config", "core.quotePath", "false")
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stderr),
                         (2, f"cos verify: a: {self.wt} has uncommitted changes: commit first\n"))
        self.git(self.wt, "config", "--unset", "core.quotePath")
        self.git(self.wt, "rm", "-q", "--cached", "--", b"bad\xff.bin".decode("utf-8", "surrogateescape"))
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


class Marker(unittest.TestCase):
    """verify.judge and verify.claim in this process, on a marker and record in a temp COS_STATE."""

    def test_judge_reads_under_a_lock_no_run_takes_meanwhile_and_a_run_outwaits_it(self):
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import verify
        state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, state, True)
        sha = "1" * 40
        (state / "verify").mkdir()
        marker, path = state / "verify" / f"{sha}.running", state / "verify" / f"{sha}.json"
        failed = {"sha": sha, "command": "make test", "exit": 2, "verdict": "fail", "why": ["the check exited 2"],
                  "units": None}
        real, took = verify.read, []

        def racing(s):
            # A run makes the marker, takes it and publishes a pass, keeping its lock, right as judge reads.
            fd = os.open(marker, os.O_RDWR | os.O_CREAT)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                os.close(fd)
            else:
                took.append(fd)
                self.addCleanup(os.close, fd)
                path.write_text(json.dumps(dict(failed, exit=0, verdict="pass", why=[])))
            return real(s)

        with mock.patch.dict(os.environ, COS_STATE=str(state)), mock.patch.object(verify, "read", racing):
            # The first judge at sha, before any run made its marker, reads no record at all.
            self.assertEqual(verify.judge(sha, "make test"), ("no record", None))
            self.assertEqual(took, [], "judge read a record with no marker beside it")
            marker.touch()
            path.write_text(json.dumps(failed))
            self.assertEqual(verify.judge(sha, "make test"), ("the check exited 2", None))
        self.assertEqual(took, [], "a run took the marker while judge read")
        # A judge's shared lock, let go 0.2 s later, does not refuse a run that starts meanwhile.
        reader = os.open(marker, os.O_RDONLY)
        fcntl.flock(reader, fcntl.LOCK_SH)
        threading.Timer(0.2, os.close, [reader]).start()
        held = verify.claim(marker)
        self.assertIsNotNone(held)
        os.close(held)


# verify.run_at in a python3 of its own: argv repo, sha, check, checkout, minutes; started records the leader in
# leader.json, then runs the code in argv[6]; it prints the record.
RUN_AT = """import json, sys
from pathlib import Path
sys.path.insert(0, %r)
import verify
def started(leader):
    Path(sys.argv[4]).parent.joinpath("leader.json").write_text(json.dumps(leader))
    exec(sys.argv[6])
record, path = verify.run_at(sys.argv[1], sys.argv[2], sys.argv[2], "main", sys.argv[3], Path(sys.argv[4]),
                             float(sys.argv[5]), started, verify.records())
print(json.dumps(record))
""" % str(ROOT / "cos/bin")


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class RunAt(unittest.TestCase):
    """verify.run_at, cos land's check, on a scratch repo of one commit, COS_STATE in a temp dir."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        self.env = test_land.git_env({k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS")},
                                      t / "gitconfig")
        self.env.update(COS_STATE=str(t / "state"))
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n")
        subprocess.run(["git", "init", "-q", str(t / "repo")], env=self.env, check=True)
        (t / "repo/a.txt").write_text("a\n")
        subprocess.run(["git", "-C", str(t / "repo"), "add", "-A"], env=self.env, check=True)
        subprocess.run(["git", "-C", str(t / "repo"), "commit", "-qm", "a"], env=self.env, check=True)
        self.sha = subprocess.run(["git", "-C", str(t / "repo"), "rev-parse", "HEAD"], env=self.env, check=True,
                                  capture_output=True, text=True).stdout.strip()
        self.work = t / "work/check"
        self.addCleanup(self.reap)

    def reap(self):
        for name in ("leader", "child"):
            try:
                os.killpg(int((self.tmp / name).read_text()), signal.SIGKILL)
            except (OSError, ValueError):
                pass

    def run_at(self, check, minutes="1", on_started="", **env):
        return subprocess.run(["python3", "-c", RUN_AT, str(self.tmp / "repo"), self.sha, check, str(self.work),
                               minutes, on_started], env=dict(self.env, **env), capture_output=True, text=True,
                              timeout=120)

    def test_the_check_runs_in_a_checkout_of_the_commit_in_its_own_group_without_tokens_and_is_recorded(self):
        t = self.tmp
        check = (f'pwd >"{t}/pwd"; env >"{t}/env"; echo "$$ $(ps -o pgid= -p $$)" >"{t}/group"; '
                 f'git rev-parse HEAD >"{t}/at"; if read x; then echo "$x"; else echo eof; fi >"{t}/stdin"; echo done')
        done = self.run_at(check, GH_TOKEN="t1", GITHUB_TOKEN="t2", SSH_AUTH_SOCK="/s", GIT_ASKPASS="/a", KEEP="1")
        self.assertEqual(done.returncode, 0, done.stderr)
        record = json.loads(done.stdout)
        self.assertEqual({k: record[k] for k in ("sha", "base", "merged", "default_branch", "command", "exit",
                                                 "verdict", "why")},
                         {"sha": self.sha, "base": self.sha, "merged": self.sha, "default_branch": "main",
                          "command": check, "exit": 0, "verdict": "pass", "why": []})
        self.assertEqual(Path(record["log"]).read_text(), "done\n")
        env = dict(line.split("=", 1) for line in (t / "env").read_text().splitlines() if "=" in line)
        self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "GIT_ASKPASS"} & set(env))
        self.assertEqual(env["KEEP"], "1")
        self.assertEqual(Path((t / "pwd").read_text().strip()), self.work.resolve())
        self.assertFalse(self.work.exists(), "its checkout goes once the check ends")
        leader = json.loads((t / "work/leader.json").read_text())
        pid, group = map(int, (t / "group").read_text().split())
        self.assertEqual((leader["pid"], leader["group"], pid, group), (pid, pid, pid, pid))
        self.assertTrue(leader["start"])
        self.assertEqual(((t / "at").read_text().strip(), (t / "stdin").read_text()), (self.sha, "eof\n"))
        sys.path.insert(0, str(ROOT / "cos/bin"))
        import verify
        with mock.patch.dict(os.environ, COS_STATE=str(t / "state")):
            self.assertEqual(verify.judge(self.sha, check), (None, record))

    def test_a_check_past_its_bound_is_killed_with_its_group_and_fails(self):
        t = self.tmp
        start = time.monotonic()
        done = self.run_at(f'echo $$ >"{t}/leader"; sleep 60 & echo $! >"{t}/child"; wait', minutes="0.02")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertLess(time.monotonic() - start, 30)
        record = json.loads(done.stdout)
        self.assertEqual((record["exit"], record["verdict"], record["why"]),
                         (None, "fail", ["the check ran past 0.02 min"]))
        self.assertFalse(alive(int((t / "leader").read_text())) or alive(int((t / "child").read_text())))

    def test_a_child_the_leader_leaves_dies_once_the_leader_exits_and_a_failing_exit_fails(self):
        t = self.tmp
        for code, verdict, why in ((0, "pass", []), (4, "fail", ["the check exited 4"])):
            with self.subTest(code=code):
                done = self.run_at(f'sleep 60 & echo $! >"{t}/child"; exit {code}')
                self.assertEqual(done.returncode, 0, done.stderr)
                record = json.loads(done.stdout)
                self.assertEqual((record["exit"], record["verdict"], record["why"]), (code, verdict, why))
                self.assertFalse(alive(int((t / "child").read_text())))

    def test_a_check_that_exits_0_but_moves_head_or_changes_a_tracked_file_fails(self):
        repo = self.tmp / "repo"
        parent = self.sha
        (repo / "a.txt").write_text("b\n")
        subprocess.run(["git", "-C", str(repo), "commit", "-qam", "b"], env=self.env, check=True)
        self.sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], env=self.env, check=True,
                                  capture_output=True, text=True).stdout.strip()
        for check, why in (("git checkout -q --detach HEAD^", f"the check moved HEAD from {self.sha[:7]} to "
                                                              f"{parent[:7]}"),
                           ("echo c >a.txt", "the check changed tracked files")):
            with self.subTest(check=check):
                done = self.run_at(check)
                self.assertEqual(done.returncode, 0, done.stderr)
                record = json.loads(done.stdout)
                self.assertEqual((record["exit"], record["verdict"], record["why"]), (0, "fail", [why]))
                self.assertFalse(self.work.exists())

    def test_its_checkout_goes_only_once_its_group_reads_gone_and_stays_while_the_group_outlives_the_bound(self):
        # In run_at's process, os.killpg answers signal 0 for the check's group as if it were alive, for `alive` polls,
        # each noting whether the checkout is still there, then asks the OS; GONE_S is the bound.
        t = self.tmp
        stub = ("import os, verify\n"
                "def fake(group, sig, real=os.killpg, exists=os.path.exists, polls=[]):\n"
                "    if sig == 0 and len(polls) < %d:\n"
                "        polls.append(exists(%r))\n"
                "        open(%r, 'a').write(str(polls[-1]) + '\\n')\n"
                "        return\n"
                "    real(group, sig)\n"
                "os.killpg = fake\n"
                "verify.GONE_S = %s\n")
        polls = t / "polls"
        for alive, bound, left in ((3, 10, False), (10 ** 6, 0.5, True)):
            with self.subTest(alive=alive):
                polls.unlink(missing_ok=True)
                done = self.run_at("exit 0", on_started=stub % (alive, str(self.work), str(polls), bound))
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(json.loads(done.stdout)["verdict"], "pass")
                self.assertEqual(self.work.exists(), left, "the checkout went while the group read alive")
                group = json.loads((t / "work/leader.json").read_text())["group"]
                said = f"cos verify: the check's group {group} outlived SIGKILL; {self.work} is left\n"
                self.assertEqual(done.stderr, said if left else "")
                seen = polls.read_text().splitlines() if polls.exists() else []
                self.assertTrue(seen, "nothing asked whether the group was gone")
                self.assertEqual(set(seen), {"True"}, "the checkout went while the group read alive")
                if not left:
                    self.assertEqual(len(seen), alive)

    def test_a_caller_that_dies_before_it_releases_the_check_runs_nothing(self):
        t = self.tmp
        done = self.run_at(f'touch "{t}/ran"', on_started="import os, signal; os.kill(os.getpid(), signal.SIGKILL)")
        self.assertEqual(done.returncode, -signal.SIGKILL)
        leader = json.loads((t / "work/leader.json").read_text())["pid"]
        end = time.monotonic() + 10
        while alive(leader) and time.monotonic() < end:
            time.sleep(0.05)
        self.assertFalse(alive(leader))
        time.sleep(0.5)
        self.assertFalse((t / "ran").exists())


if __name__ == "__main__":
    unittest.main()
