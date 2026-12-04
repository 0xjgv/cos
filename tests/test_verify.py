"""Covers cos verify (cos/bin/verify.py) on a scratch repo: its record, its unit audit by the base's runner, judge."""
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
        """cos verify run as cos runs it: the file itself, under its shebang's python3."""
        return subprocess.run([str(VERIFY), *args], env=env or self.env, capture_output=True, text=True, timeout=300)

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
        self.assertEqual({k: rec[k] for k in ("sha", "base", "merge_base", "verifier", "command", "exit", "verdict",
                                              "why", "units")},
                         {"sha": sha, "base": base, "merge_base": base, "verifier": "0.0.0@", "command": "make test",
                          "exit": 0, "verdict": "pass", "why": [],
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
        """main's new tip, after a commit of files the lead's branch does not have."""
        self.write(self.seed, files)
        self.git(self.seed, "add", "-A")
        self.git(self.seed, "commit", "-qm", "main moves on")
        self.git(self.seed, "push", "-q", str(self.tmp / "origin.git"), "main")
        return self.git(self.seed, "rev-parse", "HEAD")

    def test_a_unit_main_adds_after_the_branch_point_is_not_required(self):
        fork = self.git(self.wt, "rev-parse", "HEAD")
        tip = self.main_moves_on({"tests/c.sh": "echo c: ok\n"})
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)
        rec = self.record(sha)
        self.assertEqual((rec["base"], rec["merge_base"], rec["units"]),
                         (tip, fork, {"required": 3, "listed": 3, "ok": 3, "not_run": [], "dropped": [],
                                      "removed": []}))

    def test_a_class_main_adds_to_a_file_the_head_changes_is_not_removed_in_diff(self):
        self.main_moves_on({"tests/test_b.py": TEST_B + B3})
        sha = self.commit({"tests/test_b.py": TEST_B + "\n\n# edited\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["units"]["removed"], [])

    def test_a_base_whose_runner_predates_list_or_has_none_judges_by_the_exit_alone(self):
        # main moves to a runner that predates --list, as every base before cos verify has: argparse rejects it, though
        # the runner's text names it.
        self.main_moves_on({"scripts/test.py": "import argparse\n\n# --list is no option here.\n"
                                               "argparse.ArgumentParser().parse_args()\n"})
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

    def test_the_merge_bases_runner_lists_beside_its_modules_and_a_listing_that_fails_fails_the_head(self):
        # main's runner hands its work to a module beside it, so its own text never names --list: run in the
        # merge-base's checkout, it lists all the same, and a head whose make test runs a.sh alone fails.
        runner = (ROOT / "scripts/test.py").read_text()
        self.main_moves_on({"scripts/impl.py": runner, "scripts/test.py": "import impl\n\nimpl.main()\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit({"Makefile": "test:\n\tpython3 scripts/test.py a.sh\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["not run or failed: test_b.B1", "not run or failed: test_b.B2"]))
        # git failing to read the merge-base's tree is no runner absent: the run refuses, and the record stays failed.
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
                         (1, ["the base's runner could not list the merge-base's units: cannot list here",
                              "the base's runner could not list the head's units: cannot list here"]))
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

    def test_listing_the_units_leaves_the_heads_checkout_as_clean_as_a_fresh_one(self):
        # A check that wants no untracked file before it runs a unit: discovery's imports write no bytecode there.
        self.commit({"Makefile": 'test:\n\ttest -z "$$(git status --porcelain --untracked-files=all)"\n'
                                 "\tpython3 scripts/test.py\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, []), r.stdout + r.stderr)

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
        marker.touch()
        failed = {"sha": sha, "command": "make test", "exit": 2, "verdict": "fail", "why": ["the check exited 2"],
                  "units": None}
        path.write_text(json.dumps(failed))
        real, took = verify.read, []

        def racing(s):
            # A run takes the marker and publishes a pass, keeping its lock, right as judge reads.
            fd = os.open(marker, os.O_RDWR)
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
            self.assertEqual(verify.judge(sha, "make test"), ("the check exited 2", []))
        self.assertEqual(took, [], "a run took the marker while judge read")
        # A judge's shared lock, let go 0.2 s later, does not refuse a run that starts meanwhile.
        reader = os.open(marker, os.O_RDONLY)
        fcntl.flock(reader, fcntl.LOCK_SH)
        threading.Timer(0.2, os.close, [reader]).start()
        held = verify.claim(marker)
        self.assertIsNotNone(held)
        os.close(held)


if __name__ == "__main__":
    unittest.main()
