"""Covers cos verify and cos evidence (cos/bin/verify.py) on scratch repos: the record, checked, judge."""
import errno
import fcntl
import json
import os
import re
import shlex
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
sys.path.insert(0, str(ROOT / "cos/bin"))
import verify  # noqa: E402

# The scratch repo's one Python test file.
TEST_B = """import unittest


class B1(unittest.TestCase):
    def test_one(self):
        pass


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


# A ledger show that fails, as the stub's show file runs it, and the cause cos verify and cos evidence name: its JSON
# message (a corrupt log's, escaped where it cannot be shown), else its stderr's last line, else its exit.
FAILED_SHOWS = (
    ("""printf '%s\\n' '{"error": "corrupt_log", "message": "/l/events.jsonl: malformed line 3\\u001b[2J"}'; exit 1""",
     "ledger show failed: /l/events.jsonl: malformed line 3\\x1b[2J"),
    ("printf 'Traceback\\nledger: cannot read /l\\n' >&2; exit 1", "ledger show failed: ledger: cannot read /l"),
    ("printf 'not json'; exit 3", "ledger show failed: exit 3"),
)
REQUEST = {"id": "a", "state": "todo", "fields": {"kind": "request", "from": "human", "text": "do x"}}


class Verify(unittest.TestCase):
    """A bare origin whose main holds this checkout's scripts/test.py, a Makefile running it, tests/a.sh and
    tests/test_b.py; the lead's worktree a clone of it on a branch; ledger a stub that shows task a, but under a
    GIT_DIR, where a ledger with no LEDGER_DIR is that other repo's."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t, True)
        (t / "bin").mkdir()
        ledger = t / "bin/ledger"
        ledger.write_text(f'#!/bin/sh\n[ -e {t}/show ] && exec sh {t}/show\n'
                          f'[ -z "$GIT_DIR" ] && [ "$1 $2 $3" = "show --json a" ] && exec cat {t}/task.json\n'
                          f'printf \'{{"error": "unknown_task", "message": "Unknown task: %s"}}\\n\' "$3"; exit 1\n')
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
        """verify.checked's why at sha, None for a pass, read in this process from the run's state root."""
        with mock.patch.dict(os.environ, COS_STATE=str(self.tmp / "state")):
            return verify.checked(sha, command)[0]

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
                                              "command", "exit", "verdict", "why")},
                         {"sha": sha, "base": base, "default_branch": "main", "merge_base": base, "merged": sha,
                          "verifier": "0.0.0@", "command": "make test", "exit": 0, "verdict": "pass", "why": []})
        self.assertEqual((rec["units"], rec["skipped"]), (None, None))  # the shape an older cos read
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
        self.assertIsNone(self.judge(sha))
        # A record binds its SHA and command: a later commit has none, and another command is not this one.
        self.assertEqual(self.judge(self.commit({"y.txt": "y\n"})), "no record")
        self.assertEqual(self.judge(sha, "make ci"), "for another command")

    def test_a_unit_the_head_fails_fails_with_the_checks_exit(self):
        sha = self.commit({"tests/a.sh": "echo a: broken; exit 1\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["the check exited 2"]))
        self.assertEqual(self.judge(sha), "the check exited 2")

    def main_moves_on(self, files):
        """main's new tip, after a commit of files the lead's branch does not have (None deletes one)."""
        self.write(self.seed, {k: v for k, v in files.items() if v is not None})
        for name in (k for k, v in files.items() if v is None):
            (self.seed / name).unlink()
        self.git(self.seed, "add", "-A")
        self.git(self.seed, "commit", "-qm", "main moves on")
        self.git(self.seed, "push", "-q", str(self.tmp / "origin.git"), "main")
        return self.git(self.seed, "rev-parse", "HEAD")

    def test_the_check_runs_on_the_head_merged_onto_mains_tip_where_a_unit_main_adds_runs(self):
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
        self.assertEqual((rec["sha"], rec["base"], rec["default_branch"], rec["merge_base"]), (sha, tip, "main", fork))
        # The same head and base make the same merge.
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual(self.record(sha)["merged"], rec["merged"])
        self.assertIsNone(self.judge(sha))

    def test_a_head_that_passes_alone_fails_once_main_moves_to_break_it(self):
        # The head's new unit reads a.sh's text, which main changes after the lead branched: each side alone passes.
        sha = self.commit({"tests/d.sh": "grep -qx 'echo a: ok' tests/a.sh\n"})
        tip = self.main_moves_on({"tests/a.sh": "echo a: still ok\n"})
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["the check exited 2"]))
        self.assertEqual(self.record(sha)["base"], tip)
        self.assertEqual(self.judge(sha), "the check exited 2")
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
        self.assertIn("e.sh", Path(self.record(sha)["log"]).read_text())

    def test_a_head_that_conflicts_with_mains_tip_fails_and_runs_nothing(self):
        # main and the head each append to tests/test_b.py.
        tip = self.main_moves_on({"tests/test_b.py": TEST_B + B3})
        sha = self.commit({"tests/test_b.py": TEST_B + "\n\n# edited\n"})
        r = self.verify("a")
        why = f"conflicts with main@{tip[:7]}: tests/test_b.py"
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, [why]))
        rec = self.record(sha)
        self.assertEqual({k: rec[k] for k in ("sha", "base", "merged", "exit", "verdict", "why", "log", "units",
                                              "skipped")},
                         {"sha": sha, "base": tip, "merged": None, "exit": None, "verdict": "fail", "why": [why],
                          "log": None, "units": None, "skipped": None})
        self.assertEqual(list((self.tmp / "state/verify").glob("*.log")), [])
        self.assertEqual(self.judge(sha), why)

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
        self.assertEqual(self.judge(sha), why)

    def test_a_head_that_holds_mains_tip_runs_alone_and_one_main_holds_runs_on_mains_tip(self):
        self.main_moves_on({"tests/c.sh": "echo c: ok\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        self.assertEqual(self.record(sha)["merged"], sha)
        # main takes the head, then moves on with d.sh: what lands is main's tip, so the check runs there.
        self.git(self.wt, "push", "-q", "origin", "HEAD:main")
        self.git(self.seed, "pull", "-q", "--no-rebase", str(self.tmp / "origin.git"), "main")
        tip = self.main_moves_on({"tests/d.sh": "echo d: ok\n"})
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rec = self.record(sha)
        self.assertEqual((rec["base"], rec["merge_base"], rec["merged"]), (tip, sha, tip))
        self.assertIn("d.sh", Path(rec["log"]).read_text())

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
        self.assertEqual(self.judge(sha), "the check exited 2")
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
        self.assertEqual(self.judge(sha), "the check exited 2")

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

    def test_a_lead_whose_checkout_is_sparse_runs_every_unit_all_the_same(self):
        self.git(self.wt, "sparse-checkout", "set", "scripts")
        self.assertFalse((self.wt / "tests").exists())
        sha = self.commit()
        r = self.verify("a")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        log = Path(self.record(sha)["log"]).read_text()
        for unit in UNITS:
            self.assertRegex(log, rf"(?m)^ok\s+[0-9.]+s {unit}$")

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
        self.assertIsNone(self.judge(sha))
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
        self.assertIsNone(self.judge(sha))

    def test_a_run_interrupted_right_after_it_publishes_its_record_leaves_the_log_that_record_names(self):
        sha = self.commit()
        r = self.injected("import os, signal\nreplace = os.replace\n\n"
                          "def interrupted(src, dst):\n"
                          "    replace(src, dst)\n"
                          "    os.kill(os.getpid(), signal.SIGTERM)\n\n"
                          "os.replace = interrupted\n")
        self.assertEqual(r.returncode, 130, r.stdout + r.stderr)
        self.assertTrue(Path(self.record(sha)["log"]).exists())
        self.assertIsNone(self.judge(sha))

    def test_judge_passes_only_a_record_that_is_a_pass_throughout(self):
        sha = self.commit()
        self.assertEqual(self.verify("a").returncode, 0)
        path, rec = self.tmp / "state/verify" / f"{sha}.json", self.record(sha)
        for over, why in (({"exit": 2}, "not a consistent pass"), ({"why": None}, "not a consistent pass"),
                          ({"why": ["the check exited 2"]}, "the check exited 2"), ({"verdict": "fail"}, "failed"),
                          ({"why": [""], "verdict": "fail", "exit": 2}, "failed")):
            path.write_text(json.dumps(dict(rec, **over)))
            self.assertEqual(self.judge(sha), why, over)

    def test_a_run_holds_its_sha_by_a_lock_on_its_marker_and_a_marker_no_one_locks_is_no_run(self):
        sha = self.commit()
        marker = self.tmp / "state/verify" / f"{sha}.running"
        marker.parent.mkdir(parents=True)
        # A marker left behind (a SIGKILLed run's) is no run, even one holding a live pid this user cannot signal.
        marker.write_text("1")
        self.assertEqual(self.judge(sha), "no record")
        with marker.open() as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.judge(sha), "running")
            r = self.verify("a")
            self.assertEqual((r.returncode, r.stderr), (2, f"cos verify: a: a run at {sha[:7]} is in progress\n"))
        self.assertEqual(self.verify("a").returncode, 0)
        # The run let go of it; a run that takes it again reads running, though the record there passed.
        with marker.open() as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(self.judge(sha), "running")
        # A record copied to another SHA's name is no record, and beside a marker there, for another head.
        other = self.commit({"y.txt": "y\n"})
        shutil.copy(self.tmp / "state/verify" / f"{sha}.json", self.tmp / "state/verify" / f"{other}.json")
        self.assertEqual(self.judge(other), "no record")
        (self.tmp / "state/verify" / f"{other}.running").touch()
        self.assertEqual(self.judge(other), "for another head")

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
        self.assertEqual((r.returncode, r.stderr), (2, "cos verify: b: ledger show failed: Unknown task: b\n"))
        r = self.verify("a", "b")
        self.assertEqual((r.returncode, r.stderr), (2, "usage: cos verify [<task>]\n"))
        self.assertFalse((self.tmp / "state/verify").exists() and any((self.tmp / "state/verify").glob("*.json")))

    def test_a_failed_ledger_show_names_its_cause_and_a_request_is_no_leads_task(self):
        for show, why in FAILED_SHOWS:
            (self.tmp / "show").write_text(show + "\n")
            with self.subTest(show):
                r = self.verify("a")
                self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", f"cos verify: a: {why}\n"))
        (self.tmp / "show").unlink()
        (self.tmp / "task.json").write_text(json.dumps(REQUEST))
        r = self.verify("a")
        self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", "cos verify: a: a request, not a lead's task\n"))


class Marker(unittest.TestCase):
    """verify.checked and verify.claim in this process, on a marker and record in a temp COS_STATE."""

    def test_checked_reads_under_a_lock_no_run_takes_meanwhile_and_a_run_outwaits_it(self):
        state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, state, True)
        sha = "1" * 40
        (state / "verify").mkdir()
        marker, path = state / "verify" / f"{sha}.running", state / "verify" / f"{sha}.json"
        failed = {"sha": sha, "command": "make test", "exit": 2, "verdict": "fail", "why": ["the check exited 2"],
                  "units": None}
        real, took = verify.read, []

        def racing(s):
            # A run makes the marker, takes it and publishes a pass, keeping its lock, right as checked reads.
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
            # The first checked at sha, before any run made its marker, reads no record at all.
            self.assertEqual(verify.checked(sha, "make test"), ("no record", None))
            self.assertEqual(took, [], "checked read a record with no marker beside it")
            marker.touch()
            path.write_text(json.dumps(failed))
            self.assertEqual(verify.checked(sha, "make test"), ("the check exited 2", None))
        self.assertEqual(took, [], "a run took the marker while checked read")
        # A checked's shared lock, let go 0.2 s later, does not refuse a run that starts meanwhile.
        reader = os.open(marker, os.O_RDONLY)
        fcntl.flock(reader, fcntl.LOCK_SH)
        threading.Timer(0.2, os.close, [reader]).start()
        held = verify.claim(marker)
        self.assertIsNotNone(held)
        os.close(held)

    def test_a_record_an_older_cos_wrote_with_its_units_and_skipped_still_judges(self):
        # As main's cos verify wrote them: a pass with units removed in diff and tests skipped passes; a fail whose
        # units hold one not run fails by its first why.
        state = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, state, True)
        sha = "1" * 40
        (state / "verify").mkdir()
        (state / "verify" / f"{sha}.running").touch()
        passed = {"sha": sha, "base": "2" * 40, "default_branch": "main", "merge_base": "2" * 40, "merged": sha,
                  "verifier": "0.4.0@abc", "command": "make test", "exit": 0, "verdict": "pass", "why": [],
                  "units": {"required": 3, "listed": 2, "ok": 2, "not_run": [], "dropped": [], "removed": ["c.sh"]},
                  "skipped": 2, "wall_s": 9, "load": [1.0, 1.5], "log": "/x.log", "at": "2026-12-01T12:00:00Z"}
        failed = dict(passed, verdict="fail", why=["not run or failed: a.sh"],
                      units=dict(passed["units"], not_run=["a.sh"]))
        with mock.patch.dict(os.environ, COS_STATE=str(state)):
            (state / "verify" / f"{sha}.json").write_text(json.dumps(passed, indent=1))
            self.assertEqual(verify.checked(sha, "make test"), (None, passed))
            self.assertEqual(verify.read(sha)["wall_s"], 9)
            (state / "verify" / f"{sha}.json").write_text(json.dumps(failed, indent=1))
            self.assertEqual(verify.checked(sha, "make test"), ("not run or failed: a.sh", None))


PR = "https://github.com/o/r/pull/1"
HEAD, OTHER, BASE = "1" * 40, "2" * 40, "3" * 40
DROP = object()  # an evidence or task field left out
CITES = [{"teammate": "reviewer", "thread": "th-9", "question": "review the diff", "outcome": "fixed one"}]
SHAPE = ('has a Rules line that is neither (none), - R<n>: <rule> | asked by: "<line>" nor - R<n>: <rule> | '
         'UNASKED[, deletes data]: ')
RULES = ("rules: needs a list of {id, rule, decision}, each a string, its id R<n>, its decision asked <item>, "
         "assumption or removed")
REVIEW = ("review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer should read "
          "first")


def stub(path, body):
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def none(family, head7):
    """cos evidence's refusal with neither an independent review nor a waiver."""
    return (f"cos-evidence: a: independent review: none at {head7}: no reviewer (a teammate named reviewer or "
            f"reviewer-<x>) of another model family than {family} answered a consult in this machine's teammate log, "
            "at that head or at an earlier one whose diff on the base has its patch id; ask one here "
            "(cos teammate ask reviewer, or reviewer-<x>) with the diff, or the chief sets review_waived=<reason>")


class Fixture:
    """cos evidence a, run as cos runs it (verify.py under its shebang, COS_INVOKED_AS=cos evidence), on task a: a
    claude lead's task in review, its review waived by the chief (driver), its worktree `<tmp>/work tree` (no repo
    yet), its evidence file there at the PR head. ledger is a stub that shows task.json; gh one that answers cos-gh's
    token ask for owner o and reads PR 1 as reply.json holds it (open at head on base), first running on-view once."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, t, True)
        (t / "bin").mkdir()
        stub(t / "bin/ledger", '[ -e "$STUB/show" ] && exec sh "$STUB/show"\n'
                               '[ "$1 $2 $3" = "show --json a" ] && [ -e "$STUB/task.json" ] && exec cat "$STUB/task.json"\n'
                               'printf \'{"error": "unknown_task", "message": "Unknown task: %s"}\\n\' "$3"; exit 1')
        stub(t / "bin/gh", '[ "$1 $2 $3 $4" = "auth token --user o" ] && echo tok-o && exit\n'
                           '[ "$1 $2" = "api graphql" ] || exit 1\n'
                           '[ -e "$STUB/on-view" ] && { sh "$STUB/on-view"; rm "$STUB/on-view"; }\n'
                           'echo "${GH_TOKEN-}" >"$STUB/token"\n'
                           '[ -e "$STUB/reply.json" ] && exec cat "$STUB/reply.json"\nexit 1')
        self.env = {k: v for k, v in os.environ.items() if k not in ("LEDGER_DIR", "LEDGER_AS", "COS_STATE")}
        self.env.update(PATH=f"{t / 'bin'}:{os.environ['PATH']}", STUB=str(t), COS_STATE=str(t / "state"),
                        COS_INVOKED_AS="cos evidence", HOME=str(t / "home"), XDG_STATE_HOME=str(t / "xdg"),
                        CLAUDE_CONFIG_DIR=str(t / "claude"), COS_LEAD_CONFIG="", GIT_CONFIG_NOSYSTEM="1",
                        GIT_CONFIG_GLOBAL=str(t / "gitconfig"))
        (t / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n[commit]\n\tgpgsign = false\n")
        self.wt = t / "work tree"
        self.ev = self.wt / ".cos/evidence.json"
        self.ev.parent.mkdir(parents=True)
        self.teammates = t / "state/teammates"
        self.sha = HEAD
        self.on(HEAD, BASE)
        self.task()
        self.evidence()

    def on(self, head, base):
        """GitHub reads PR 1 open at head, on base commit base."""
        (self.tmp / "reply.json").write_text(json.dumps({"data": {"p0": {"pullRequest": {
            "state": "OPEN", "headRefOid": head, "url": PR, "baseRefOid": base}}}}))

    def task(self, evidence=".cos/evidence.json", pr=PR, state="review", **fields):
        f = {"pr": pr, "worktree": str(self.wt), "model": "claude-opus-5-5", "review_waived": "doc-only",
             "evidence": evidence, **fields}
        self.t = {"id": "a", "state": state, "fields": {k: v for k, v in f.items() if v is not DROP},
                  "history": [{"actor": "driver", "kind": "set", "task": "a", "fields": {"review_waived": "doc-only"}}]}
        self.save()

    def save(self):
        (self.tmp / "task.json").write_text(json.dumps(self.t))

    def retask(self, drop=(), **fields):
        for k in drop:
            self.t["fields"].pop(k, None)
        self.t["fields"].update(fields)
        self.save()

    def unwaive(self):
        self.retask(drop=["review_waived"])
        self.t["history"] = []
        self.save()

    def waive(self, actor, reason):
        self.t["fields"]["review_waived"] = reason
        self.t["history"].append({"actor": actor, "kind": "set", "task": "a", "fields": {"review_waived": reason}})
        self.save()

    def evidence(self, **over):
        doc = {"pr": PR, "sha": self.sha,
               "criteria": [{"criterion": "suite passes", "command": "bash test/x.sh", "exit_code": 0,
                             "output_tail": "x: ok", "pass": True},
                            {"criterion": "syntax", "command": "bash -n bin/x", "exit_code": 0, "output_tail": "",
                             "pass": True}],
               "review": [{"where": "bin/x:12", "why": "the retry loop\nends on the first error"}],
               "assumptions": ["none"], "open_risks": ["not run on Linux"], **over}
        self.ev.write_text(json.dumps({k: v for k, v in doc.items() if v is not DROP}))

    def failing(self):
        """The default criteria, the second failing with exit 1."""
        return [{"criterion": "suite passes", "command": "bash test/x.sh", "exit_code": 0, "output_tail": "x: ok",
                 "pass": True},
                {"criterion": "syntax", "command": "bash -n bin/x", "exit_code": 1, "output_tail": "", "pass": False}]

    def reviewed(self, teammate="reviewer", **fields):
        """teammate's log holds one answer to a on thread th-9, with fields."""
        log = self.teammates / teammate / "requests.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(json.dumps({"time": "t", "from": "a", "outcome": "answered", "session": "th-9", **fields}) + "\n")

    def cos(self, *args):
        """(exit, stdout, stderr) of cos evidence, args `a` by default."""
        r = subprocess.run([str(VERIFY), *(args or ["a"])], env=self.env, cwd=self.tmp, capture_output=True, text=True,
                           timeout=120)
        return r.returncode, r.stdout, r.stderr

    def refuses(self, *lines, env=None):
        if env is not None:
            with mock.patch.dict(self.env, env):
                self.refuses(*lines)
            return
        self.assertEqual(self.cos(), (1, "", "".join(f"{x}\n" for x in lines)))

    def passes(self):
        code, out, err = self.cos()
        self.assertEqual((code, err), (0, ""), out)
        return out.splitlines()

    def unjudged(self, at7, step):
        code, out, err = self.cos()
        self.assertEqual((code, out, len(err.splitlines())), (1, "", 1), err)
        self.assertTrue(err.startswith(f"cos-evidence: a: independent review: could not judge the answer at {at7}: "
                                       f"git {step} failed: "), err)


class Evidence(Fixture, unittest.TestCase):
    def test_a_valid_file_at_the_head_passes_and_gh_reads_as_the_owner(self):
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria pass at {HEAD}", f"unverified: brief check: {HEAD} is not a commit in {self.wt}",
            "review waived by driver: doc-only", "unverified: rules: a has no brief",
            "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        self.assertEqual((self.tmp / "token").read_text(), "tok-o\n")

    def test_each_consult_prints_and_one_this_machines_log_never_answered_for_the_task_is_unverified(self):
        # A teammate hosted here logs a remote asker as "<task> via <sender>".
        (self.teammates / "reviewer").mkdir(parents=True)
        (self.teammates / "reviewer/requests.jsonl").write_text("".join(json.dumps(e) + "\n" for e in (
            {"time": "t", "from": "a", "outcome": "answered", "session": "th-1"},
            {"time": "t", "from": "a", "outcome": "error", "session": "th-2"},
            {"time": "t", "from": "b", "outcome": "answered", "session": "th-3"},
            {"time": "t", "from": "ab via lp/teammate-reply-1", "outcome": "answered", "session": "th-3"},
            {"time": "t", "from": "a via lp/teammate-reply-2", "outcome": "answered", "session": "th-4"})))
        self.evidence(consults=[
            {"teammate": "reviewer", "thread": "th-1", "question": "is the retry safe?", "outcome": "fixed the\nretry"},
            {"teammate": "reviewer", "thread": "th-2", "question": "q", "outcome": "declined"},
            {"teammate": "reviewer", "thread": "th-3", "question": "q", "outcome": "copied"},
            {"teammate": "reviewer", "thread": "th-4", "question": "q", "outcome": "hosted"},
            {"teammate": "design-advisor", "thread": "th-1", "question": "q", "outcome": "kept"},
            {"teammate": "../teammates/reviewer", "thread": "th-1", "question": "q", "outcome": "x"}])
        unanswered = "(no answer to a on that thread in this machine's teammate log)"
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria pass at {HEAD}", f"unverified: brief check: {HEAD} is not a commit in {self.wt}",
            "review waived by driver: doc-only", "consult: reviewer th-1: fixed the retry",
            f"unverified: consult: reviewer th-2: declined {unanswered}",
            f"unverified: consult: reviewer th-3: copied {unanswered}", "consult: reviewer th-4: hosted",
            f"unverified: consult: design-advisor th-1: kept {unanswered}",
            f"unverified: consult: ../teammates/reviewer th-1: x {unanswered}", "unverified: rules: a has no brief",
            "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        self.evidence(consults=[])
        self.assertNotIn("consult", "\n".join(self.passes()))
        for bad in ({}, [1], [{"teammate": "reviewer", "thread": "th-1", "question": "q"}],
                    [{"teammate": "reviewer", "thread": 1, "question": "q", "outcome": "o"}], None):
            self.evidence(consults=bad)
            self.refuses("cos-evidence: a: consults: needs a list of {teammate, thread, question, outcome}, each a "
                         "string: the teammates the lead asked")

    def test_an_independent_review_is_a_reviewers_answer_here_by_another_family_at_the_head(self):
        self.unwaive()
        self.refuses(none("claude", "1111111"))
        self.evidence(consults=CITES)
        for fields in ({"model": "claude-fable-5-2", "head": HEAD}, {},
                       {"model": "gpt-6.2-astra", "head": HEAD, "from": "b"}, {"model": "auto", "head": HEAD}):
            self.reviewed(**fields)
            self.refuses(none("claude", "1111111"))
        # An answer at another head, the worktree no repo yet: git fails, so no verdict.
        self.reviewed(model="gpt-6.2-astra", head=OTHER)
        self.unjudged("2222222", "merge-base")
        # Only a reviewer's answer is a review: a design-advisor's, by another family at the head, is a consult alone.
        self.reviewed("design-advisor", model="gpt-6.2-astra", head=HEAD)
        self.evidence(consults=[dict(CITES[0], teammate="design-advisor")])
        self.refuses(none("claude", "1111111"))
        self.evidence(consults=CITES)
        self.reviewed(model="gpt-6.2-astra", head=HEAD)
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria pass at {HEAD}", f"unverified: brief check: {HEAD} is not a commit in {self.wt}",
            "independent review: reviewer th-9 (gpt-6.2-astra) at 1111111", "consult: reviewer th-9: fixed one",
            "unverified: rules: a has no brief", "review: bin/x:12: the retry loop ends on the first error",
            "unproven: not run on Linux"])
        # A record another ask is still writing (no newline, cut short) leaves the earlier answers readable.
        with (self.teammates / "reviewer/requests.jsonl").open("a") as log:
            log.write('{"time": "t", "from": "b", "outco')
        self.assertEqual(self.passes()[2], "independent review: reviewer th-9 (gpt-6.2-astra) at 1111111")
        # A line cos teammate skips, the answer behind a BOM, is no answer here either.
        self.reviewed(model="gpt-6.2-astra", head=HEAD)
        log = self.teammates / "reviewer/requests.jsonl"
        log.write_bytes(b"\xef\xbb\xbf" + log.read_bytes())
        self.refuses(none("claude", "1111111"))

    def test_a_model_of_no_family_takes_its_harnesss(self):
        self.unwaive()
        self.evidence(consults=CITES)
        # claude:opus is claude, so claude-opus-5-5 is no review.
        self.retask(model="opus", harness="claude:opus:high")
        self.reviewed(model="claude-opus-5-5", head=HEAD)
        self.refuses(none("claude", "1111111"))
        # A task with no model: codex is gpt.
        self.retask(drop=["model"], harness="codex:gpt-6.2-astra:high")
        self.reviewed(model="gpt-6.2-astra", head=HEAD)
        self.refuses(none("gpt", "1111111"))
        self.reviewed("reviewer-claude", model="claude-opus-5-5", head=HEAD)
        self.evidence(consults=[dict(CITES[0], teammate="reviewer-claude")])
        self.assertEqual(self.passes()[2], "independent review: reviewer-claude th-9 (claude-opus-5-5) at 1111111")
        self.evidence(consults=CITES)
        # agy's family is its model's, gemini's in each spelling, and none for another model.
        for harness in ("agy:gemini-4-neon-xhigh", "agy:gemini", "agy:gemini:x"):
            self.retask(harness=harness)
            self.reviewed(model="gemini-4-neon-xhigh", head=HEAD)
            self.refuses(none("gemini", "1111111"))
        self.retask(harness="agy:claude-opus-5-5:high")
        self.refuses("cos-evidence: a: independent review: a's model and harness name no family (claude, gpt or "
                     "gemini) to tell another by; the chief sets review_waived=<reason>")

    def test_only_the_chiefs_waiver_with_a_reason_stands_in_for_the_review(self):
        self.waive("driver", "doc-only: a README line")
        self.assertEqual(self.passes()[2], "review waived by driver: doc-only: a README line")
        # Any other actor set it last, one that names no task too, or the chief left it blank.
        for actor, reason, why in (("a", "mine", "review_waived set by a; only the chief (driver) may waive"),
                                   ("ana", "doc-only", "review_waived set by ana; only the chief (driver) may waive"),
                                   ("driver", " ", "review_waived is blank; the chief waives with a reason"),
                                   ("driver", "\n", "review_waived is blank; the chief waives with a reason")):
            self.waive(actor, reason)
            self.refuses(f"cos-evidence: a: {why}", none("claude", "1111111"))

    def test_the_evidence_file_is_judged_whole_from_one_read(self):
        # A file at another head whose criteria pass, put in place while GitHub is read: every field is judged from
        # the one read after it, none from the file it replaced.
        self.reviewed(model="gpt-6.2-astra", head=HEAD)
        self.evidence(consults=CITES, sha=OTHER)
        os.replace(self.ev, self.tmp / "other.json")
        self.evidence(consults=CITES, criteria=self.failing())
        (self.tmp / "on-view").write_text(f"cp '{self.tmp}/other.json' '{self.ev}'\n")
        self.refuses(f"cos-evidence: a: stale: evidence at {OTHER}, PR head {HEAD}")
        self.assertFalse((self.tmp / "on-view").exists())

    def test_the_evidence_sha_is_7_or_more_characters_of_the_head(self):
        self.evidence(consults=CITES, sha=HEAD[:7])
        self.assertEqual(self.passes()[0], "ok a: 2 criteria pass at 1111111")
        self.evidence(sha="111111")
        self.refuses(f"cos-evidence: a: stale: evidence at 111111, PR head {HEAD}")
        self.on(OTHER, BASE)
        self.evidence()
        self.refuses(f"cos-evidence: a: stale: evidence at {HEAD}, PR head {OTHER}")
        self.evidence(criteria=self.failing())
        self.refuses(f"cos-evidence: a: stale: evidence at {HEAD}, PR head {OTHER}",
                     "cos-evidence: a: fails: syntax (exit 1): bash -n bin/x")

    def test_an_absolute_evidence_path_is_read_as_is(self):
        self.task(evidence=str(self.ev))
        self.assertEqual(self.passes()[0], f"ok a: 2 criteria pass at {HEAD}")

    def test_with_a_check_field_it_needs_cos_verifys_pass_at_the_head(self):
        self.retask(check="make test")
        rec = self.tmp / "state/verify" / f"{HEAD}.json"

        def record(command, verdict, sha=HEAD):
            rec.parent.mkdir(parents=True, exist_ok=True)
            rec.with_suffix(".running").touch()  # the marker a run makes before its record
            rec.write_text(json.dumps({"sha": sha, "command": command, "verdict": verdict,
                                       "exit": 0 if verdict == "pass" else 2,
                                       "why": [] if verdict == "pass" else ["not run or failed: a.sh"], "units": None}))

        self.refuses("cos-evidence: a: verify: no record; run cos verify")
        for args, why in ((("make test", "fail"), "not run or failed: a.sh"),
                          (("make ci", "pass"), "for another command"), (("make test", "pass", OTHER), "for another head")):
            record(*args)
            self.refuses(f"cos-evidence: a: verify: {why}; run cos verify")
        record("make test", "pass")
        with rec.with_suffix(".running").open() as held:  # a run at the head holds its marker's lock
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.refuses("cos-evidence: a: verify: running; run cos verify")
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria pass at {HEAD}", f"verify: make test passed at 1111111 ({rec})",
            f"unverified: brief check: {HEAD} is not a commit in {self.wt}", "review waived by driver: doc-only",
            "unverified: rules: a has no brief", "review: bin/x:12: the retry loop ends on the first error",
            "unproven: not run on Linux"])
        self.on(OTHER, BASE)
        self.refuses(f"cos-evidence: a: stale: evidence at {HEAD}, PR head {OTHER}",
                     "cos-evidence: a: verify: no record; run cos verify")

    def test_it_refuses_evidence_it_cannot_read_as_the_tasks(self):
        for over in ({"review": []}, {"review": DROP}, {"review": [{"where": "a:1", "why": "b"}] * 4},
                     {"review": [{"where": "bin/x:12", "why": ""}]}):
            self.evidence(**over)
            self.refuses(f"cos-evidence: a: {REVIEW}")
        self.evidence(criteria=self.failing())
        self.refuses("cos-evidence: a: fails: syntax (exit 1): bash -n bin/x")
        self.ev.unlink()
        self.refuses(f"cos-evidence: a: no evidence file {self.ev}")
        self.ev.write_text('{"pr": ')
        self.refuses(f"cos-evidence: a: {self.ev} is not one JSON object")
        self.evidence()
        self.ev.write_text(self.ev.read_text() * 2)
        self.refuses(f"cos-evidence: a: {self.ev} is not one JSON object")
        lacks = (f"cos-evidence: a: {self.ev} lacks pr, sha, criteria[{{criterion, command, exit_code, output_tail, "
                 "pass}], assumptions or open_risks")
        criterion = {"criterion": "suite passes", "command": "bash test/x.sh", "exit_code": 0, "pass": True}
        for over in ({"criteria": [criterion]}, {"criteria": []}):
            self.evidence(**over)
            self.refuses(lacks)
        self.evidence(pr="https://github.com/o/r/pull/2")
        self.refuses(f"cos-evidence: a: evidence is for https://github.com/o/r/pull/2, task PR is {PR}")
        # Any spelling of the task PR's key names it, as the exact URL does.
        self.evidence()
        want = self.cos()
        for spelled in ("https://github.com/O/R/pull/1", "https://github.com/o/r/pull/1/"):
            self.evidence(pr=spelled)
            self.assertEqual(self.cos(), want, spelled)

    def test_an_evidence_file_over_the_limit_or_no_regular_file_is_refused_as_such_and_a_missing_one_as_missing(self):
        self.ev.write_bytes(b" " * verify.EVIDENCE_MAX + b"{}")
        self.refuses(f"cos-evidence: a: {self.ev}: not a regular file of at most 1048576 bytes")
        self.ev.unlink()
        self.ev.mkdir()
        self.refuses(f"cos-evidence: a: {self.ev}: not a regular file of at most 1048576 bytes")
        self.ev.rmdir()
        self.refuses(f"cos-evidence: a: no evidence file {self.ev}")

    def test_a_git_that_fails_to_read_the_head_is_no_verdict_and_one_that_finds_no_commit_leaves_it_unverified(self):
        def log_fails(line):  # git log alone fails, with line its last; the rest run the git after its own directory
            stub(self.tmp / "bin/git", f'for a; do [ "$a" = log ] && {{ echo "{line}" >&2; exit 128; }}; done\n'
                                       f'. {shlex.quote(str(ROOT / "cos/shims/next-path.sh"))}\nexec "$bin" "$@"')

        log_fails("fatal: unable to read 1234: Permission denied")
        failed = "git log failed: fatal: unable to read 1234: Permission denied"
        with mock.patch.dict(os.environ, PATH=self.env["PATH"]):
            with self.assertRaisesRegex(verify.Refused, f"^{failed}$"):
                verify.committed(str(self.wt), HEAD)
            self.refuses(f"cos-evidence: a: could not judge: Refused: {failed}")
            # A Code Mode lead's brief check is never read, so git is never asked.
            self.retask(mode="codemode")
            self.assertEqual(self.passes()[1], "unverified: brief check: a Code Mode lead's subagent calls are not read")
            log_fails("fatal: bad revision 'x'")
            self.assertIsNone(verify.committed(str(self.wt), HEAD))
            # A line no absent commit explains, beside one that would, is a failure.
            log_fails("error: unable to open .git/objects/pack: Permission denied\nfatal: bad object 1234")
            with self.assertRaisesRegex(verify.Refused, "^git log failed: fatal: bad object 1234$"):
                verify.committed(str(self.wt), HEAD)

    def test_a_reader_that_closed_stdout_or_stderr_fails_it_at_the_first_write_without_a_traceback(self):
        def closed(*args, out=None):
            """cos evidence args with fd out (1 or 2) a pipe whose read end is closed, the other captured."""
            r, w = os.pipe()
            os.close(r)
            try:
                return subprocess.run([str(VERIFY), *args], env=self.env, cwd=self.tmp, text=True, timeout=120,
                                      **{"stdout": w, "stderr": subprocess.PIPE} if out == 1 else
                                      {"stdout": subprocess.PIPE, "stderr": w})
            finally:
                os.close(w)

        done = closed("a", out=1)
        self.assertEqual((done.returncode, done.stderr), (1, "[Errno 32] Broken pipe\n"))
        # The usage line, and a report of two problems, to a reader gone (cos evidence a 2>&1 | head -n 1).
        self.evidence(sha=OTHER, criteria=self.failing())
        for args in ((), ("a",)):
            done = closed(*args, out=2)
            self.assertEqual((done.returncode, done.stdout), (1, ""), args)

    def test_it_refuses_a_task_it_cannot_judge(self):
        # An old ledger's bare PR number names no PR: GitHub is never asked which repository's it is.
        self.task(pr="1")
        self.refuses("cos-evidence: a: change: 1 is no change key")
        self.task()
        (self.tmp / "reply.json").unlink()
        self.refuses(f"cos-evidence: a: change: no read of {PR}")
        for fields in ({"evidence": DROP}, {"worktree": 7}):  # a worktree stored as no string is none
            self.task(**fields)
            self.refuses("cos-evidence: a: needs fields pr, worktree and evidence")
        self.task(evidence=DROP, state="done")
        self.refuses("cos-evidence: a: no open task")
        (self.tmp / "task.json").unlink()
        self.refuses("cos-evidence: a: ledger show failed: Unknown task: a")
        for args in ([], ["a", "b"], ["--strict", "a"], ["--x", "a"]):
            r = subprocess.run([str(VERIFY), *args], env=self.env, capture_output=True, text=True, timeout=60)
            self.assertEqual((r.returncode, r.stdout, r.stderr),
                             (1, "", "cos-evidence: usage: cos evidence <task>\n"), args)

    def test_a_failed_ledger_show_names_its_cause_and_a_request_is_no_leads_task(self):
        for show, why in FAILED_SHOWS:
            (self.tmp / "show").write_text(show + "\n")
            with self.subTest(show):
                self.refuses(f"cos-evidence: a: {why}")
        (self.tmp / "show").unlink()
        self.t = dict(REQUEST, fields=dict(REQUEST["fields"], pr=PR, worktree=str(self.wt),
                                           evidence=".cos/evidence.json"))
        self.save()
        self.refuses("cos-evidence: a: a request, not a lead's task")


class EvidenceRules(Fixture, unittest.TestCase):
    """The rules list: for a task with a brief, the brief check's file at the PR head names each rule the diff adds or
    changes, and the evidence carries each UNASKED one by its id."""

    def setUp(self):
        super().setUp()
        self.retask(brief=str(self.tmp / "brief a.md"))
        self.bcf = self.wt / f".cos/brief-check/{HEAD}.md"
        self.bcn = f".cos/brief-check/{HEAD}.md"  # how a problem names it
        self.bcf.parent.mkdir(parents=True)

    def brief_check(self, *rows):
        """The brief check's file at the PR head, with those lines under Rules."""
        self.write("# sha: " + HEAD, "", "## Rules", *rows, "", "## Writers", "- .fields.state: bin/x:9 now sets done",
                   "## Deleting paths", "(none)")

    def write(self, *lines):
        self.bcf.write_bytes("".join(f"{x}\n" for x in lines).encode(errors="surrogateescape"))

    def rules(self):
        """The rules lines of a run that passes."""
        return [x for x in self.passes() if re.match(r"(unverified: )?(rules|unasked): ", x)]

    def malformed(self, row):
        return f"cos-evidence: a: rules: {self.bcn} {SHAPE}{row}"

    def test_each_unasked_rule_is_carried_by_its_id(self):
        self.brief_check('- R1: a retry waits 2s | asked by: "retry a 503 | once"', "- R2: a 404 drops the row | UNASKED")
        lack = "cos-evidence: a: rules: the evidence's rules lack UNASKED R2: a 404 drops the row"
        self.refuses(lack)
        # Matched by id, never by text.
        self.evidence(rules=[{"id": "R1", "rule": "a 404 drops the row", "decision": "assumption"}])
        self.refuses(lack)
        self.evidence(rules=[{"id": "R2", "rule": "a 404 drops the row", "decision": "assumption"}])
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria pass at {HEAD}", f"unverified: brief check: {HEAD} is not a commit in {self.wt}",
            "review waived by driver: doc-only", "rules: 1 asked, 1 unasked", "unasked: R2 (assumption): a 404 drops "
            "the row", "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        self.brief_check(*(f"- R{i}: rule number {i} of a long brief check | UNASKED" for i in range(1, 201)))
        self.evidence(rules=[{"id": f"R{i}", "rule": "x", "decision": "assumption"} for i in range(1, 201)])
        self.assertIn("rules: 0 asked, 200 unasked", self.passes())

    def test_a_removed_rule_the_brief_check_still_names_is_refused(self):
        self.brief_check("- R2: a 404 from the API drops the row | UNASKED", "- R3: an empty page ends the sync | UNASKED")
        self.evidence(rules=[{"id": "R2", "rule": "a 404 drops the row", "decision": "asked #12"},
                             {"id": "R3", "rule": "an empty page ends the sync", "decision": "removed"}])
        self.refuses("cos-evidence: a: rules: R3 is removed in the evidence, yet the brief check at 1111111 still "
                     "names it UNASKED: an empty page ends the sync")
        # The brief check rewords R2: the evidence keeps its id, and the rule prints as the file words it.
        self.brief_check("- R2: a 404 from the API drops the row | UNASKED")
        want = ["rules: 0 asked, 1 unasked", "unasked: R2 (asked #12): a 404 from the API drops the row"]
        self.assertEqual(self.rules(), want)
        # The deletes data mark is no part of the rule's text, and ends an UNASKED line alone.
        self.brief_check("- R2: a 404 from the API drops the row | UNASKED, deletes data")
        self.assertEqual(self.rules(), want)
        for row in ("- R2: a 404 drops the row | UNASKED, deletes", "- R2: a 404 drops the row | UNASKED,deletes data",
                    '- R2: a 404 drops the row | asked by: "retry a 503", deletes data'):
            self.brief_check(row)
            self.refuses(self.malformed(row))
        self.brief_check('- R1: a retry waits 2s | asked by: "retry a 503"')
        self.evidence(rules=[{"id": "R1", "rule": "a retry waits 2s", "decision": "removed"}])
        self.refuses("cos-evidence: a: rules: R1 is removed in the evidence, yet the brief check at 1111111 still "
                     "names it")

    def test_a_file_of_no_rule_and_one_of_its_trailing_blanks(self):
        self.brief_check("(none)")
        self.assertEqual(self.rules(), ["rules: 0 asked, 0 unasked"])
        self.brief_check("- R2: a 404 drops the row | UNASKED \r")
        self.evidence(rules=[{"id": "R2", "rule": "a 404 drops the row", "decision": "assumption"}])
        self.assertEqual(self.rules(), ["rules: 0 asked, 1 unasked", "unasked: R2 (assumption): a 404 drops the row"])

    def test_the_file_holds_one_rules_heading_first_and_writers_alone_ends_it(self):
        bcn = self.bcn
        more = f"cos-evidence: a: rules: {bcn} holds more than one ## Rules line"
        self.write(f"# sha: {HEAD}", "## Rules", "(none)", "## Writers", "```", "## Rules",
                   "- R9: an example | UNASKED", "```", "## Deleting paths", "(none)")
        self.refuses(more)
        after = f"cos-evidence: a: rules: {bcn}'s heading after Rules is ## Rules, not ## Writers"
        self.write(f"# sha: {HEAD}", "## Rules", "(none)", "## Rules", "- R2: a 404 drops the row | UNASKED",
                   "## Writers", "(none)", "## Deleting paths", "(none)")
        self.refuses(more, after)
        self.write(f"# sha: {HEAD}", "## Rules ", "(none)", "## Rules", "- R2: a 404 drops the row | UNASKED",
                   "## Writers", "(none)", "## Deleting paths\r", "(none)")
        self.refuses(more, after)
        self.write(f"# sha: {HEAD}", "## Writers", "```", "## Rules", "(none)", "## Writers", "```",
                   "## Deleting paths", "(none)", "## Rules", "- R2: a 404 drops the row | UNASKED")
        self.refuses(more, f"cos-evidence: a: rules: {bcn}'s first heading is ## Writers, not ## Rules",
                     f"cos-evidence: a: rules: {bcn}'s Rules hold neither (none) nor a rule line")
        self.write(f"# sha: {HEAD}", "## Rules", "(none)", "## Writers\0", "- R2: a 404 drops the row | UNASKED",
                   "## Writers", "(none)", "## Deleting paths", "(none)")
        self.refuses(f"cos-evidence: a: rules: {bcn}'s heading after Rules is ## Writers\\x00, not ## Writers")
        for header in ("## Rules", "## Writers", "## Deleting paths"):
            self.brief_check("(none)")
            self.bcf.write_text("".join(x + "\n" for x in self.bcf.read_text().splitlines() if x != header))
            want = [f"cos-evidence: a: rules: {bcn} lacks its {header} line"]
            if header == "## Writers":  # with no Writers header, the Writers lines read as more Rules lines
                want += [self.malformed("- .fields.state: bin/x:9 now sets done"),
                         f"cos-evidence: a: rules: {bcn}'s heading after Rules is ## Deleting paths, not ## Writers"]
            self.refuses(*want)

    def test_a_rules_line_that_shows_nothing_or_hides_a_control_character_is_refused_and_shown_escaped(self):
        # A no-break space or a zero-width space is no text; a NUL or a terminal escape is no text either, and each
        # character that cannot be shown prints escaped.
        for row, shown in (('- R2: a 404 drops the row | asked by: "\xa0"', '- R2: a 404 drops the row | asked by: "\\xa0"'),
                           ("- R2: \xa0 | UNASKED", "- R2: \\xa0 | UNASKED"),
                           ('- R2: a 404 drops the row | asked by: "\0"', '- R2: a 404 drops the row | asked by: "\\x00"'),
                           ("- R2: a 404\0 drops the row | UNASKED", "- R2: a 404\\x00 drops the row | UNASKED"),
                           ('- R2: a 404 drops the row | asked by: "\x1b[0m"',
                            '- R2: a 404 drops the row | asked by: "\\x1b[0m"'),
                           ("- R2: \x1b[0m | UNASKED", "- R2: \\x1b[0m | UNASKED"),
                           ("- R2: ​ | UNASKED", "- R2: \\u200b | UNASKED")):
            self.brief_check(row)
            self.refuses(self.malformed(shown))
        # A citation is a quoted line of the brief or ticket with something in it.
        for row in ("- R3 an empty page ends the sync | UNASKED", "- R3: an empty page ends the sync", "- R3: | UNASKED",
                    "- 3: an empty page ends the sync | UNASKED", "none", '- R1: a retry waits 2s | asked by: ""',
                    '- R1: a retry waits 2s | asked by: " "', "- R1: a retry waits 2s | asked by: intended",
                    "- R2:    | UNASKED"):
            self.brief_check(row)
            self.refuses(self.malformed(row))
        self.brief_check("- R1: a retry waits 2s | asked by:   ")
        self.refuses(self.malformed("- R1: a retry waits 2s | asked by:"))

    def test_the_file_is_read_as_utf_8_bytes_in_any_locale(self):
        bcn = self.bcn
        self.write(f"# sha: {HEAD}", "## Rules", "- R2: a 404 drops the row | UNASKED", "## Writers", "(none)",
                   "## Deleting paths\xa0", "(none)")
        self.evidence(rules=[{"id": "R2", "rule": "x", "decision": "assumption"}])
        saved, self.env = self.env, dict({k: v for k, v in self.env.items() if k != "LC_ALL"}, LANG="en_US.UTF-8")
        self.refuses(f"cos-evidence: a: rules: {bcn} lacks its ## Deleting paths line")
        self.env = saved
        self.evidence()
        for lc in ("C", "en_US.UTF-8"):  # a no-break space is no blank, in any locale
            self.write(f"# sha: {HEAD}", "## Rules", "(none)", "## Rules\xa0", "- R2: a 404 drops the row | UNASKED",
                       "## Writers", "(none)", "## Deleting paths", "(none)")
            self.refuses(f"cos-evidence: a: rules: {bcn}'s heading after Rules is ## Rules\\xa0, not ## Writers",
                         env={"LC_ALL": lc})
        self.brief_check("(none)")
        with self.bcf.open("ab") as f:
            f.write(b"## Writers\n- caf\xe9.py:1 now x\n")
        self.refuses(f"cos-evidence: a: rules: {bcn} is not UTF-8", env={"LC_ALL": "C"})
        self.brief_check("- R2: a 404 drops the row \udcf4\udc90\udc80\udc80 | UNASKED")  # past U+10FFFF
        self.evidence(rules=[{"id": "R2", "rule": "x", "decision": "assumption"}])
        self.refuses(f"cos-evidence: a: rules: {bcn} is not UTF-8",
                     self.malformed("- R2: a 404 drops the row \\udcf4\\udc90\\udc80\\udc80 | UNASKED"),
                     env={"LC_ALL": "C"})

    def test_a_file_for_another_head_or_none_at_all_holds_no_rule(self):
        self.bcf.unlink(missing_ok=True)
        self.refuses(f"cos-evidence: a: rules: {self.bcn} is missing")
        # A worktree that is gone holds no brief check; the evidence, kept outside it, is still read.
        shutil.copy(self.ev, self.tmp / "evidence.json")
        self.retask(worktree=str(self.tmp / "gone"), evidence=str(self.tmp / "evidence.json"))
        self.refuses(f"cos-evidence: a: rules: worktree {self.tmp / 'gone'} is gone")
        # A worktree that ends in a newline is read whole: never the sibling without it, which holds the file here.
        self.brief_check("(none)")
        self.retask(worktree=f"{self.wt}\n", evidence=str(self.ev))
        self.refuses(f"cos-evidence: a: rules: worktree {self.wt}\\x0a is gone")
        self.retask(worktree=str(self.wt), evidence=".cos/evidence.json")
        self.write("# sha: " + OTHER, "", "## Rules", "(none)", "", "## Writers", "## Deleting paths", "(none)")
        self.refuses(f"cos-evidence: a: rules: {self.bcn} is for another head, not 1111111; rerun the brief check")

    def test_a_rules_section_with_no_line_none_beside_a_rule_or_an_id_twice_is_refused(self):
        self.brief_check()
        self.refuses(f"cos-evidence: a: rules: {self.bcn}'s Rules hold neither (none) nor a rule line")
        self.brief_check("(none)", '- R1: a retry waits 2s | asked by: "retry a 503"')
        self.refuses(f"cos-evidence: a: rules: {self.bcn}'s Rules hold (none) beside rule lines")
        self.brief_check('- R1: a retry waits 2s | asked by: "retry a 503 | once"', "- R1: a 404 drops the row | UNASKED")
        self.evidence(rules=[{"id": "R1", "rule": "a 404 drops the row", "decision": "assumption"}])
        self.refuses(f"cos-evidence: a: rules: {self.bcn} names R1 on more than one Rules line")
        self.brief_check("- R2: a 404 drops the row | UNASKED")
        self.evidence(rules=[{"id": "R2", "rule": "a 404 drops the row", "decision": "assumption"},
                             {"id": "R2", "rule": "a 404 drops the row", "decision": "removed"}])
        self.refuses("cos-evidence: a: rules: the evidence's rules hold R2 more than once")

    def test_a_held_tasks_rules_list_is_checked_for_its_shape(self):
        self.brief_check("(none)")
        for bad in ({}, [1], [{"id": "R2", "rule": "x"}], [{"id": 2, "rule": "x", "decision": "assumption"}],
                    [{"id": "R2", "rule": "x", "decision": "maybe"}], [{"id": "R2", "rule": "x", "decision": "asked"}],
                    [{"id": "R2", "rule": "x", "decision": "assumption\n"}],
                    [{"id": "", "rule": "x", "decision": "assumption"}],
                    [{"id": "r2", "rule": "x", "decision": "assumption"}], None):
            self.evidence(rules=bad)
            self.refuses(f"cos-evidence: a: {RULES}")

    def test_a_task_with_no_brief_is_held_to_no_brief_check(self):
        # No file is read, nor the evidence's rules, which may hold anything; a brief stored as a number is none.
        self.brief_check("- R2: a 404 drops the row | UNASKED")
        self.evidence(rules=["legacy note"])
        for brief in (DROP, 0):
            self.retask(drop=["brief"]) if brief is DROP else self.retask(brief=brief)
            self.assertEqual(self.rules(), ["unverified: rules: a has no brief"])
        # A brief of one newline holds the task.
        self.evidence()
        self.retask(brief="\n")
        self.refuses("cos-evidence: a: rules: the evidence's rules lack UNASKED R2: a 404 drops the row")


class EvidenceGit(Fixture, unittest.TestCase):
    """The worktree a repo: the brief check read from the lead's transcript, cos verify's record end to end, and an
    answer at an earlier head judged by its patch id against the PR's base commit."""

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        with mock.patch.dict(self.env, GIT_COMMITTER_DATE="@1796126400 +0000"):
            self.git("commit", "-q", "--allow-empty", "-m", "change")
        self.sha = self.git("rev-parse", "HEAD")
        self.on(self.sha, BASE)
        self.conv = "0b7e3c1a-1111-2222-3333-444455556666"
        self.transcript = self.tmp / f"claude/projects/-w/{self.conv}.jsonl"
        self.transcript.parent.mkdir(parents=True)
        self.task(lead_conversation=f"claude-code:{self.conv}")
        self.evidence()

    def git(self, *args, data=None):
        return subprocess.run(["git", "-C", str(self.wt), *args], env=self.env, check=True, capture_output=True,
                              input=data, text=True).stdout.strip()

    def calls(self, *records):
        """The lead's transcript: an Agent call (<time>, <subagent_type>) or a Bash call (<time>,) per record."""
        def one(at, kind=None):
            use = {"type": "tool_use", "id": f"{at}{kind}", "name": "Agent",
                   "input": {"subagent_type": kind, "prompt": "Read the brief"}} if kind else \
                {"type": "tool_use", "id": at, "name": "Bash", "input": {"command": "git commit -m change"}}
            return json.dumps({"type": "assistant", "timestamp": at, "message": {"role": "assistant", "content": [use]}})
        return "".join(one(*r) + "\n" for r in records)

    def test_the_brief_check_is_a_fresh_context_agent_call_in_the_leads_transcript_after_the_commit(self):
        refused = (f"cos-evidence: a: brief check: no fresh-context Agent call in {self.transcript} after {self.sha} "
                   "was committed (2026-12-01T12:00:00Z)")
        bash = ("2026-12-01T11:59:58.000Z",)
        # None; one only before the change; a fork, which has its parent's context; one within the commit's second.
        for records in ([bash], [("2026-12-01T11:30:00.000Z", "general-purpose"), bash],
                        [bash, ("2026-12-01T12:05:00.000Z", "fork")], [bash, ("2026-12-01T12:00:00.900Z", "general-purpose")]):
            self.transcript.write_text(self.calls(*records))
            self.refuses(refused)
        self.transcript.write_text(self.calls(("2026-12-01T11:30:00.000Z", "Explore"), bash,
                                              ("2026-12-01T12:05:00.123Z", "general-purpose")))
        self.assertEqual(self.passes()[1], f"brief check: general-purpose {self.transcript}:3")
        # One only in a subagent's transcript (a review skill's reviewer) is not the lead's.
        subagents = self.transcript.with_suffix("") / "subagents"
        subagents.mkdir(parents=True)
        self.transcript.write_text(self.calls(bash))
        (subagents / "agent-a1.jsonl").write_text(self.calls(("2026-12-01T12:05:00.000Z", "general-purpose")))
        self.refuses(refused)

    def test_a_brief_check_it_cannot_read_is_unverified(self):
        self.transcript.write_text(self.calls(("2026-12-01T11:59:58.000Z",)))
        self.retask(mode="codemode")
        self.assertEqual(self.passes()[1], "unverified: brief check: a Code Mode lead's subagent calls are not read")
        self.retask(drop=["mode"])
        self.transcript.unlink()
        self.transcript.mkdir()
        self.assertTrue(self.passes()[1].startswith("unverified: brief check: cos audit failed: IsADirectoryError:"))
        self.transcript.rmdir()
        self.transcript.write_text(self.calls(("2026-12-01T11:59:58.000Z",)))
        for lead in (f"claude-code:{self.conv.replace('1111', '9999')}", f"codex:{self.conv}"):
            self.retask(lead_conversation=lead)
            self.assertEqual(self.passes()[1], "unverified: brief check: no Claude Code transcript of a's lead on this "
                                               "machine")

    def test_the_record_cos_verify_writes_at_the_head_passes(self):
        # It fetches the base from origin, here for this alone.
        self.retask(check="echo checked")
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "origin.git")], check=True, env=self.env)
        self.git("push", "-q", str(self.tmp / "origin.git"), "HEAD:refs/heads/main")
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        env = {k: v for k, v in self.env.items() if k != "COS_INVOKED_AS"}
        r = subprocess.run([str(VERIFY), "a"], env=env, cwd=self.tmp, capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.git("remote", "remove", "origin")
        self.assertEqual(self.passes()[1], f"verify: echo checked passed at {self.sha[:7]} "
                                           f"({self.tmp / 'state/verify' / self.sha}.json)")

    def test_an_answer_at_an_earlier_head_stands_while_the_heads_change_on_the_base_keeps_its_patch_id(self):
        self.unwaive()
        self.retask(drop=["lead_conversation"])

        def tree(f, g):
            entries = "".join(f"100644 blob {self.git('hash-object', '-w', '--stdin', data=text)}\t{name}\n"
                              for name, text in (("f", f), ("g", g)))
            return self.git("mktree", data=entries)

        def commit(message, files, *parents):
            return self.git("commit-tree", *(a for p in parents for a in ("-p", p)), "-m", message, files)

        def at(head, base):
            self.on(head, base)
            self.evidence(consults=CITES, sha=head)

        fork = commit("fork", tree("1\n2\n3\n4\n5\n", "x\n"))
        change = commit("change", tree("1\nA B\n3\n4\n5\n", "x\n"), fork)
        base = commit("main moves", tree("1\n2\n3\n4\n5\n", "y\n"), fork)
        merged = commit("merge main", tree("1\nA B\n3\n4\n5\n", "y\n"), change, base)
        nxt = commit("main edits two lines below the change", tree("1\n2\n3\nFOUR\n5\n", "y\n"), base)
        merged2 = commit("merge main", tree("1\nA B\n3\nFOUR\n5\n", "y\n"), merged, nxt)
        below = commit("main edits the line below the change", tree("1\n2\nTHREE\n4\n5\n", "x\n"), fork)
        resolved = commit("merge main", tree("1\nA B\nTHREE\n4\n5\n", "x\n"), change, below)
        evil = commit("merge main", tree("1\nA B\n3\n4\n5\n", "y\nan edit\n"), change, base)
        spaced = commit("merge main", tree("1\nAB\n3\n4\n5\n", "y\n"), change, base)
        clash = commit("main edits the changed line", tree("1\nTWO\n3\n4\n5\n", "x\n"), fork)
        conflicted = subprocess.run(["git", "-C", str(self.wt), "merge-tree", "--write-tree", change, clash],
                                    env=self.env, capture_output=True, text=True).stdout.split("\n")[0]
        marked = commit("merge main", conflicted, change, clash)
        other = commit("another branch", tree("1\n2\n3\n4\n5\n", "z\n"), fork)
        mixed = commit("merge it", tree("1\nA B\n3\n4\n5\n", "z\n"), change, other)
        own = commit("fix", tree("1\nA B\nTHREE\n4\n5\n", "x\n"), change)
        buried = commit("merge main", tree("1\nA B\nTHREE\n4\n5\n", "y\n"), own, base)
        onbase = commit("main takes the change", tree("1\nA B\n3\n4\n5\n", "x\n"), change)
        second = commit("merge it", tree("1\nA B\n3\n4\n5\n", "x\n"), fork, change)
        dropped = commit("a fix the head lacks", tree("1\nA B\n3\n4\n5\n6\n", "x\n"), change)
        self.reviewed(model="gpt-6.2-astra", head=change)
        keep = f"independent review: reviewer th-9 (gpt-6.2-astra) at {change[:7]}"
        # A base merge since the answer, one of an older base commit, keeps; the PR head, cos verify's merge too.
        for head, on in ((merged, base), (merged, nxt), (change, base)):
            at(head, on)
            self.assertEqual(self.passes()[2], keep, (head, on))
        # A base line now inside the change's 3 lines of context: two lines below it, or a conflict resolved beside it.
        self.assertNotEqual(subprocess.run(["git", "-C", str(self.wt), "merge-tree", "--write-tree", change, below],
                                           env=self.env, capture_output=True).returncode, 0)
        for head, on in ((merged2, nxt), (resolved, below), (evil, base), (spaced, base), (marked, clash),
                         (own, base), (buried, base), (second, onbase), (merged, clash)):
            at(head, on)
            self.refuses(none("claude", head[:7]))
        # A merge of a branch the base lacks, whatever the local origin/main holds.
        self.git("update-ref", "refs/remotes/origin/main", other)
        at(mixed, base)
        self.refuses(none("claude", mixed[:7]))
        # A base commit the worktree lacks fails git: no verdict.
        at(merged, OTHER)
        self.unjudged(change[:7], "merge-base")
        # An answer at a commit the head dropped voids; one at a commit the worktree lacks is no verdict.
        self.reviewed(model="gpt-6.2-astra", head=dropped)
        at(merged, base)
        self.refuses(none("claude", merged[:7]))
        self.reviewed(model="gpt-6.2-astra", head=OTHER)
        self.unjudged("2222222", "merge-base")

    def test_a_scratch_repo_it_cannot_make_judges_no_earlier_answer_and_a_waiver_or_an_answer_at_the_head_stands(self):
        # cos evidence in a python3 whose temp dir is a file, where the patch id's scratch repo would go.
        notdir = self.tmp / "notdir"
        notdir.write_text("")
        script = (f"import runpy, sys, tempfile\ntempfile.tempdir = {str(notdir)!r}\n"
                  f"sys.path.insert(0, {str(VERIFY.parent)!r})\nsys.argv = [{str(VERIFY)!r}, 'a']\n"
                  "runpy.run_path(sys.argv[0], run_name='__main__')\n")

        def cos():
            r = subprocess.run(["python3", "-c", script], env=self.env, cwd=self.tmp, capture_output=True, text=True,
                               timeout=120)
            return r.returncode, r.stdout, r.stderr

        self.retask(drop=["lead_conversation"])
        tree = self.git("rev-parse", f"{self.sha}^{{tree}}")
        answered, head = (self.git("commit-tree", "-p", self.sha, "-m", m, tree) for m in ("answered", "head"))
        self.on(head, self.sha)
        self.evidence(consults=CITES, sha=head)
        self.reviewed(model="gpt-6.2-astra", head=answered)
        code, out, err = cos()
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(out.splitlines()[2], "review waived by driver: doc-only")
        # With no waiver, the answer alone is no verdict, naming why.
        self.unwaive()
        code, out, err = cos()
        self.assertEqual((code, out), (1, ""), err)
        self.assertTrue(err.startswith(f"cos-evidence: a: independent review: could not judge the answer at "
                                       f"{answered[:7]}: [Errno 20] Not a directory: "), err)
        # A later answer at the head stands.
        with (self.teammates / "reviewer/requests.jsonl").open("a") as log:
            log.write(json.dumps({"time": "t", "from": "a", "outcome": "answered", "session": "th-9",
                                  "model": "gpt-6.2-astra", "head": head}) + "\n")
        code, out, err = cos()
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(out.splitlines()[2], f"independent review: reviewer th-9 (gpt-6.2-astra) at {head[:7]}")


class PatchId(unittest.TestCase):
    """verify.keeps in this process, on commits made with plumbing in a scratch repo: f holds 20 lines, the PR edits
    line 5 (head H), and main moves as each case says."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(self.tmp / "gitconfig"))
        (self.tmp / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@t\n")
        self.repo = str(self.tmp / "repo")
        subprocess.run(["git", "init", "-q", self.repo], check=True, env=self.env)
        self.lines = [f"line {n}\n" for n in range(1, 21)]
        self.fork = self.commit({b"f": self.text()})
        self.head = self.commit({b"f": self.text({5: "the change\n"})}, self.fork)

    def git(self, *args, data=b""):
        return subprocess.run(["git", "-C", self.repo, *args], env=self.env, check=True, capture_output=True,
                              input=data).stdout.strip().decode()

    def text(self, edits=None):
        return "".join((edits or {}).get(n, x) for n, x in enumerate(self.lines, 1)).encode()

    def commit(self, files, *parents):
        """A commit of files, {path bytes: text bytes}, made with git mktree -z, so a path is any bytes."""
        entries = b"".join(b"100644 blob %s\t%s\0" % (self.git("hash-object", "-w", "--stdin", data=text).encode(), path)
                           for path, text in files.items())
        return self.git("commit-tree", *(a for p in parents for a in ("-p", p)), "-m", "x",
                        self.git("mktree", "-z", data=entries))

    def keeps(self, base, head, at=None):
        return verify.keeps(self.repo, base, at or self.head, head)

    def environ(self, **values):
        """os.environ with values for the rest of the test, verify.env's cache emptied, which would keep the
        environment an earlier test read."""
        patch = mock.patch.dict(os.environ, values)
        patch.start()
        verify.env.cache_clear()
        self.addCleanup(verify.env.cache_clear)
        self.addCleanup(patch.stop)

    def test_a_partial_clone_fetches_no_object_to_judge_and_cannot_say(self):
        # The lead's repo holds no blob of these commits: a judge that fetched them would write to it from cos queue.
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        later = self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})}, self.head, base)
        self.git("update-ref", "refs/heads/main", later)
        self.git("config", "uploadpack.allowFilter", "true")
        clone = self.tmp / "clone"
        subprocess.run(["git", "clone", "-q", "--no-checkout", "--filter=blob:none", f"file://{self.repo}", str(clone)],
                       check=True, env=self.env, capture_output=True)
        packs = sorted((clone / ".git/objects/pack").iterdir())
        with self.assertRaisesRegex(verify.Refused, "^git diff failed: "):
            verify.keeps(str(clone), base, self.head, later)
        self.assertEqual(sorted((clone / ".git/objects/pack").iterdir()), packs)

    def test_a_merge_of_a_base_change_far_from_the_change_keeps(self):
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        self.assertTrue(self.keeps(base, self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})},
                                                     self.head, base)))

    def test_a_repo_whose_path_holds_a_newline_keeps_a_far_merge(self):
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        merged = self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})}, self.head, base)
        os.rename(self.repo, self.tmp / "re\npo")
        self.repo = str(self.tmp / "re\npo")
        self.assertTrue(self.keeps(base, merged))

    def test_the_sixth_of_a_chain_of_shared_clones_keeps_a_far_merge(self):
        # Each clone reads the one before it through its alternates, six deep in all: git's limit, which leaves the
        # diff no level of its own.
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        merged = self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})}, self.head, base)
        self.git("update-ref", "refs/heads/main", merged)
        for n in range(1, 7):
            clone = str(self.tmp / f"clone{n}")
            subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", self.repo, clone], check=True,
                           env=self.env, capture_output=True)
            self.repo = clone
        self.assertTrue(self.keeps(base, merged))

    def test_a_repo_another_user_owns_keeps_a_far_merge_by_the_callers_global_safe_directory(self):
        # The stub git reads the repo as another user's wherever -C names it; the scratch repo the diff runs in is the
        # caller's own, as a real temp dir is.
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        merged = self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})}, self.head, base)
        (self.tmp / "bin").mkdir()
        stub(self.tmp / "bin/git", 'prev=\nfor a; do\n'
                                   '  [ "$prev" = -C ] && [ "$a" = "$OWNED" ] && export GIT_TEST_ASSUME_DIFFERENT_OWNER=1\n'
                                   '  prev=$a\ndone\n'
                                   f'. {shlex.quote(str(ROOT / "cos/shims/next-path.sh"))}\nexec "$bin" "$@"')
        (self.tmp / "global").write_text("[safe]\n\tdirectory = *\n")
        self.environ(PATH=f"{self.tmp / 'bin'}:{os.environ['PATH']}", OWNED=self.repo,
                     GIT_CONFIG_GLOBAL=str(self.tmp / "global"), GIT_CONFIG_NOSYSTEM="1")
        self.assertTrue(self.keeps(base, merged))
        # Without the line git refuses the repo: the stub does read it as another user's.
        (self.tmp / "global").write_text("")
        with self.assertRaisesRegex(verify.Refused, "^git merge-base failed: .*safe.directory"):
            self.keeps(base, merged)

    def test_the_scratch_repo_reads_no_init_setting_of_the_callers(self):
        # A global init.defaultBranch git refuses as a branch name would fail the scratch repo's git init.
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        merged = self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})}, self.head, base)
        (self.tmp / "global").write_text('[init]\n\tdefaultBranch = "main "\n')
        self.environ(GIT_CONFIG_GLOBAL=str(self.tmp / "global"))
        self.assertTrue(self.keeps(base, merged))

    def test_a_sha_256_repo_keeps_a_far_merge(self):
        self.repo = str(self.tmp / "repo256")
        done = subprocess.run(["git", "init", "-q", "--object-format=sha256", self.repo], env=self.env,
                              capture_output=True, text=True)
        if done.returncode and re.search(r"unknown hash algorithm|unknown option .object-format", done.stderr):
            self.skipTest(f"this git makes no SHA-256 repo: {done.stderr.strip()}")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.fork = self.commit({b"f": self.text()})
        self.head = self.commit({b"f": self.text({5: "the change\n"})}, self.fork)
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        self.assertEqual(len(base), 64)
        self.assertTrue(self.keeps(base, self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})},
                                                     self.head, base)))

    def binary(self, last):
        """A one-pixel PPM image, binary to git by its NULs, its last byte last."""
        return b"P6\n1 1\n255\n\0\0" + last

    def test_a_binary_edit_after_a_nul_voids_and_the_unchanged_binary_keeps_a_far_merge(self):
        # git patch-id reads a text diff's line only up to a NUL: the image must diff as a binary patch.
        fork = self.commit({b"f": self.text(), b"p": self.binary(b"\0")})
        head = self.commit({b"f": self.text({5: "the change\n"}), b"p": self.binary(b"\x7f")}, fork)
        base = self.commit({b"f": self.text({18: "main's\n"}), b"p": self.binary(b"\0")}, fork)
        self.assertTrue(verify.keeps(self.repo, base, head, self.commit(
            {b"f": self.text({5: "the change\n", 18: "main's\n"}), b"p": self.binary(b"\x7f")}, head, base)))
        self.assertFalse(verify.keeps(self.repo, fork, head, self.commit(
            {b"f": self.text({5: "the change\n"}), b"p": self.binary(b"\xff")}, head)))

    def test_a_text_diff_that_holds_a_nul_keeps_nothing(self):
        # git calls a file binary by its first 8000 bytes alone, so one whose first NUL comes later diffs as text, and
        # patch-id reads none of a line past its NUL: such a diff has no id, and so keeps no review, a far merge's
        # included.
        late = b"x" * 9000 + b"\0"
        fork = self.commit({b"f": self.text(), b"l": late + b"a\n"})
        head = self.commit({b"f": self.text({5: "the change\n"}), b"l": late + b"b\n"}, fork)
        base = self.commit({b"f": self.text({18: "main's\n"}), b"l": late + b"a\n"}, fork)
        self.assertFalse(verify.keeps(self.repo, base, head, self.commit(
            {b"f": self.text({5: "the change\n", 18: "main's\n"}), b"l": late + b"b\n"}, head, base)))
        self.assertFalse(verify.keeps(self.repo, fork, head, self.commit(
            {b"f": self.text({5: "the change\n"}), b"l": late + b"c\n"}, head)))

    def test_no_diff_driver_or_attribute_of_the_repos_own_makes_an_image_text(self):
        # Diffed as text, an image whose NUL lies outside the hunks would keep an edit moved to another row of the same
        # bytes, since a patch id reads no line number: neither the repo's info/attributes nor a diff driver its config
        # names diffs it as text.
        def image(row):
            return b"P5\n\0\n" + b"".join(b"b\n" if n == row else b"a\n" for n in range(40))

        self.git("config", "diff.images.binary", "false")
        (self.tmp / "repo/.git/info").mkdir(exist_ok=True)
        for said in ("p diff\n", "p diff=images\n"):
            (self.tmp / "repo/.git/info/attributes").write_text(said)
            fork = self.commit({b"f": self.text(), b"p": image(None)})
            head = self.commit({b"f": self.text({5: "the change\n"}), b"p": image(20)}, fork)
            self.assertFalse(verify.keeps(self.repo, fork, head, self.commit(
                {b"f": self.text({5: "the change\n"}), b"p": image(30)}, head)), said)

    def test_no_tree_and_no_global_attributes_file_change_the_verdict(self):
        # Read, f -diff or f binary would diff f whole as a binary patch and void the far merge, and p diff would diff
        # the image as text and keep the edit after its NUL. The base commits each; none is read wherever it is: in
        # the lead's worktree, the tree attr.tree names, the attributes file the repo's config names or the default one
        # under XDG_CONFIG_HOME.
        def files(edits, last, said=None):
            found = {b"f": self.text(edits), b"p": self.binary(last)}
            return found if said is None else {**found, b".gitattributes": said.encode()}

        fork = self.commit(files({}, b"\0"))
        head = self.commit(files({5: "the change\n"}, b"\x7f"), fork)
        xdg = self.tmp / "xdg"
        (xdg / "git").mkdir(parents=True)
        self.environ(XDG_CONFIG_HOME=str(xdg))
        for said in ("f -diff\n", "f binary\n", "p diff\n"):
            base = self.commit(files({18: "main's\n"}, b"\0", said), fork)
            merged = self.commit(files({5: "the change\n", 18: "main's\n"}, b"\x7f", said), head, base)
            edited = self.commit(files({5: "the change\n", 18: "main's\n"}, b"\xff", said), merged)
            for where in ("nowhere", "worktree", "attr.tree", "core.attributesFile", "XDG_CONFIG_HOME"):
                if where == "worktree":
                    (self.tmp / "repo/.gitattributes").write_text(said)
                elif where == "attr.tree":
                    self.git("config", "attr.tree", base)
                elif where == "core.attributesFile":
                    (self.tmp / "attributes").write_text(said)
                    self.git("config", "core.attributesFile", str(self.tmp / "attributes"))
                elif where == "XDG_CONFIG_HOME":
                    (xdg / "git/attributes").write_text(said)
                with self.subTest(said=said, where=where):
                    self.assertTrue(verify.keeps(self.repo, base, head, merged))
                    self.assertFalse(verify.keeps(self.repo, base, head, edited))
                (self.tmp / "repo/.gitattributes").unlink(missing_ok=True)
                (xdg / "git/attributes").unlink(missing_ok=True)
                if where in ("attr.tree", "core.attributesFile"):
                    self.git("config", "--unset", where)
        # Nor does the repo's own info/attributes: one that says nothing of f, or that f diffs as text, keeps.
        info = self.tmp / "repo/.git/info/attributes"
        info.parent.mkdir(exist_ok=True)
        for said in ("", "f diff\n"):
            info.write_text(said)
            self.assertTrue(verify.keeps(self.repo, base, head, merged), said)

    def test_a_callers_attr_source_does_not_reach_git(self):
        # GIT_ATTR_SOURCE naming a branch the repo lacks fails every git that reads attributes.
        base = self.commit({b"f": self.text({18: "main's\n"})}, self.fork)
        merged = self.commit({b"f": self.text({5: "the change\n", 18: "main's\n"})}, self.head, base)
        self.environ(GIT_ATTR_SOURCE="refs/heads/gone")
        self.assertTrue(self.keeps(base, merged))

    def test_a_base_change_inside_the_changes_context_voids_though_git_merges_it_cleanly(self):
        base = self.commit({b"f": self.text({7: "main's\n"})}, self.fork)
        merged = self.commit({b"f": self.text({5: "the change\n", 7: "main's\n"})}, self.head, base)
        self.assertFalse(self.keeps(base, merged))

    def test_an_edit_by_the_lead_voids_and_a_reindent_of_the_changes_line_too(self):
        self.assertFalse(self.keeps(self.fork, self.commit({b"f": self.text({5: "the change\n", 12: "mine\n"})},
                                                           self.head)))
        # Whitespace inside a line counts: git patch-id --stable would keep it.
        self.assertFalse(self.keeps(self.fork, self.commit({b"f": self.text({5: "    the change\n"})}, self.head)))

    def test_a_path_is_its_bytes_a_newline_and_a_byte_no_utf_8_included(self):
        def files(edited, g=b"1\n"):
            found = {b"a\nb": b"x\n", b"a\nc": b"x\n", b"c\xff": b"y2\n", b"g": g}
            found[edited] = b"x2\n"
            return found

        fork = self.commit({b"a\nb": b"x\n", b"a\nc": b"x\n", b"c\xff": b"y\n", b"g": b"1\n"})
        head = self.commit(files(b"a\nb"), fork)
        base = self.commit({b"a\nb": b"x\n", b"a\nc": b"x\n", b"c\xff": b"y\n", b"g": b"2\n"}, fork)
        self.assertTrue(verify.keeps(self.repo, base, head, self.commit(files(b"a\nb", b"2\n"), head, base)))
        # The same edit to a\nc, one byte off a\nb, is another change.
        self.assertFalse(verify.keeps(self.repo, base, head, self.commit(files(b"a\nc"), fork)))

    def test_once_the_base_holds_the_head_only_an_answer_at_that_head_stands(self):
        # main merges the PR: the head and an earlier one each diff empty against it, and an empty id keeps nothing.
        later = self.commit({b"f": self.text({5: "the change\n", 18: "more\n"})}, self.head)
        main = self.commit({b"f": self.text({5: "the change\n", 18: "more\n"})}, self.fork, later)
        self.assertFalse(self.keeps(main, later))
        self.assertTrue(self.keeps(main, later, at=later))

    def test_an_answer_at_no_commit_voids_and_a_base_git_cannot_read_is_no_verdict(self):
        self.assertFalse(self.keeps(self.fork, self.head, at="2222222"))
        for base, why in ((None, "the PR names no base commit"), ("", "the PR names no base commit"),
                          ("2" * 40, "git merge-base failed: fatal: Not a valid commit name " + "2" * 40)):
            with self.assertRaisesRegex(verify.Refused, f"^{re.escape(why)}$"):
                self.keeps(base, self.commit({b"f": self.text({9: "x\n"})}, self.head))


if __name__ == "__main__":
    unittest.main()
