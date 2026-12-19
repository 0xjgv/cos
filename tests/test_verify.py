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
import prstate  # noqa: E402
import verify  # noqa: E402

sys.path.insert(0, str(ROOT / "tests"))
from wake_harness import Moving  # noqa: E402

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


# A ledger show that fails, as the stub's show file runs it, and the cause cos verify and cos evidence name: the message
# of its JSON error on stderr, where the ledger prints it (a corrupt log's, escaped where it cannot be shown), else on
# stdout, else its stderr's last line, else its exit.
FAILED_SHOWS = (
    ("""printf '%s\\n' '{"error": "corrupt_log", "message": "/l/events.jsonl: malformed line 3\\u001b[2J"}' >&2; exit 1""",
     "ledger show failed: /l/events.jsonl: malformed line 3\\x1b[2J"),
    ("""printf '%s\\n' '{"error": "locked", "message": "the ledger is busy"}'; exit 1""",
     "ledger show failed: the ledger is busy"),
    ("printf 'Traceback\\nledger: cannot read /l\\n' >&2; exit 1", "ledger show failed: ledger: cannot read /l"),
    ("printf 'not json'; exit 3", "ledger show failed: exit 3"),
)
# Tasks of no lead, each refused by one rule alone: the chief's own (ledger new with no --lead) by its lead, and a
# request the chief gave a lead (ledger set <req> lead=a) by its kind.
UNLED = {"id": "a", "state": "todo", "lead": None, "fields": {}}
REQUEST = {"id": "a", "state": "todo", "lead": "a", "fields": {"kind": "request", "from": "human", "text": "do x"}}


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
                          f'printf \'{{"error": "unknown_task", "message": "Unknown task: %s"}}\\n\' "$3" >&2; exit 1\n')
        ledger.chmod(0o755)
        stub(t / "bin/gh", "exit 1")  # GitHub reads no PR, so a run posts no status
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
        (self.tmp / "task.json").write_text(json.dumps({"id": "a", "state": fields.pop("state", "active"), "lead": "a",
                                                        "fields": {"check": "make test", "worktree": str(self.wt),
                                                                   "pr": "https://github.com/o/r/pull/1", **fields}}))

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
        self.assertTrue(os.path.samefile(rec["clone"], self.wt / ".git"))  # the repo's git dir, which outlives a worktree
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
        # The run leaves its marker behind, unlocked, which reads as no run.
        self.assertTrue((self.tmp / "state/verify" / f"{sha}.running").exists())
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

    def test_a_failed_ledger_show_names_its_cause_and_a_task_of_no_lead_is_refused(self):
        for show, why in FAILED_SHOWS:
            (self.tmp / "show").write_text(show + "\n")
            with self.subTest(show):
                r = self.verify("a")
                self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", f"cos verify: a: {why}\n"))
        (self.tmp / "show").unlink()
        for t, why in ((UNLED, "not a lead's task"), (REQUEST, "a request, not a lead's task")):
            (self.tmp / "task.json").write_text(json.dumps(dict(t, fields=dict(  # with what a run needs
                t["fields"], check="make test", worktree=str(self.wt)))))
            r = self.verify("a")
            self.assertEqual((r.returncode, r.stdout, r.stderr), (2, "", f"cos verify: a: {why}\n"), t)
        self.assertFalse((self.tmp / "state/verify").exists())

    def proofs(self, *criteria, **fields):
        """Task a as cos start now makes it (evidence_shape=2), its check `true` unless fields name another, and its
        lead's evidence file, its evidence field, listing criteria at the head."""
        self.task(evidence_shape="2", **{"check": "true", "evidence": ".cos/evidence.json", **fields})
        (self.wt / ".cos").mkdir(exist_ok=True)
        (self.wt / ".cos/evidence.json").write_text(json.dumps({
            "pr": "https://github.com/o/r/pull/1", "sha": self.git(self.wt, "rev-parse", "HEAD"),
            "criteria": list(criteria), "assumptions": [], "open_risks": []}))

    def verdict(self, sha):
        """(exit, the lines after cos verify's first) of a run, and the proofs its record at sha holds."""
        r = self.verify("a")
        return (r.returncode, r.stdout.splitlines()[1:]), self.record(sha)["proofs"]

    def test_each_proof_runs_after_the_check_in_the_merged_checkout_and_is_recorded(self):
        # main's c.sh is in the merged checkout alone, not at the head.
        self.main_moves_on({"tests/c.sh": "echo c: ok\n"})
        sha = self.commit()
        claimed = {"criterion": "seen live", "command": "", "run": False, "claimed": {"exit": 0, "tail": "it showed"}}
        self.proofs({"criterion": "main's c.sh is there", "command": "cat tests/c.sh\nseq 30"},
                    {"criterion": "the check passes", "command": "true"}, claimed)
        got, proofs = self.verdict(sha)
        self.assertEqual(got, (0, []))
        self.assertEqual((type(proofs[0].pop("wall_s")), proofs[1].pop("wall_s")), (int, 0))
        # Its last 20 lines; a command that is the check takes the check's run; a claimed one is copied.
        self.assertEqual(proofs, [
            {"criterion": "main's c.sh is there", "command": "cat tests/c.sh\nseq 30", "tests": [], "exit": 0,
             "tail": "\n".join(str(n) for n in range(11, 31))},
            {"criterion": "the check passes", "command": "true", "tests": [], "exit": 0, "tail": "the check's run"},
            {"criterion": "seen live", "command": "", "claimed": {"exit": 0, "tail": "it showed"}}])
        log = Path(self.record(sha)["log"]).read_text()  # the header one line, its command escaped
        self.assertIn("### proof 1 at the head: cat tests/c.sh\\x0aseq 30\necho c: ok\n1\n2\n", log)
        self.assertNotIn("### proof 2", log)

    def test_a_proof_that_exits_non_zero_moves_head_or_changes_a_tracked_file_fails_naming_its_criterion(self):
        sha = self.commit()
        parent = self.git(self.wt, "rev-parse", "HEAD^")
        lacks = "which the merged checkout lacks: write it to run in a clean checkout, or mark it run: false"
        # One naming the lead's worktree fails unrun, though it would pass.
        self.proofs({"criterion": "exits", "command": "exit 3"},
                    {"criterion": "reads the lead's worktree", "command": f"test -d {self.wt}"},
                    {"criterion": "reads .cos", "command": "cat .cos/evidence.json"},
                    {"criterion": "moves", "command": "git checkout -q --detach HEAD^"},
                    {"criterion": "after it", "command": f"touch {self.tmp}/ran"})
        got, proofs = self.verdict(sha)
        self.assertEqual(got, (1, ["proof 1 (exits): exited 3",
                                   f"proof 2 (reads the lead's worktree): names the lead's worktree {self.wt}, {lacks}",
                                   f"proof 3 (reads .cos): exited 1 (it names .cos/, {lacks})",
                                   f"proof 4 (moves) moved HEAD from {sha[:7]} to {parent[:7]}"]))
        # A moved HEAD runs no later proof in that checkout.
        self.assertEqual(([p["criterion"] for p in proofs], (self.tmp / "ran").exists()),
                         (["exits", "reads the lead's worktree", "reads .cos", "moves"], False))
        self.assertEqual({k: proofs[1][k] for k in ("exit", "tail", "wall_s")},
                         {"exit": None, "tail": "not run: it names the lead's worktree", "wall_s": 0})
        self.assertEqual(self.judge(sha, "true"), "proof 1 (exits): exited 3")
        self.proofs({"criterion": "writes", "command": "echo x >tests/a.sh"})
        self.assertEqual(self.verdict(sha)[0], (1, ["proof 1 (writes) changed tracked files"]))

    def test_a_proof_naming_a_sibling_of_the_lead_worktree_runs(self):
        sha = self.commit()
        self.proofs({"criterion": "a sibling", "command": f"test ! -e {self.wt}-old"})
        self.assertEqual(self.verdict(sha)[0], (0, []))

    def test_a_proof_past_its_limit_is_ended_and_fails(self):
        sha = self.commit()
        self.proofs({"criterion": "slow", "command": "echo started; sleep 60"})
        start, run = time.monotonic(), (f"sys.path.insert(0, {str(VERIFY.parent)!r})\nimport verify\nverify.PROOF_S = 1"
                                        "\nsys.exit(verify.main(['a']))")
        r = self.injected(run)
        self.assertLess(time.monotonic() - start, 30)
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (1, ["proof 1 (slow): ran past 1 s"]), r.stderr)
        self.assertEqual({k: self.record(sha)["proofs"][0][k] for k in ("exit", "tail")}, {"exit": None,
                                                                                           "tail": "started"})
        # Past the limit on the base, its test never failed there.
        sha = self.commit({"feature.txt": "on\n", "tests/r.sh": "test -e feature.txt || sleep 60\n"})
        self.proofs({"criterion": "slow on the base", "command": "bash tests/r.sh", "tests": ["tests/r.sh"]})
        r = self.injected(run)
        self.assertEqual((r.returncode, r.stdout.splitlines()[1:]),
                         (1, ["proof 1 (slow on the base): ran past 1 s on the base"]), r.stderr)

    def test_a_proof_with_tests_goes_red_on_the_base_with_its_tests_laid_over(self):
        # tests/r.sh, which the head adds, passes once the head's feature.txt is there.
        test = "test -e feature.txt || { echo no feature; exit 1; }\n"
        sha = self.commit({"feature.txt": "on\n", "tests/r.sh": test, "tests/a.sh": "echo a: ok again\n"})
        fork = self.git(self.wt, "rev-parse", "HEAD^")
        red = {"criterion": "the feature", "command": "bash tests/r.sh", "tests": ["tests/r.sh"]}
        self.proofs(red)
        got, proofs = self.verdict(sha)
        self.assertEqual(got, (0, []))
        self.assertEqual((proofs[0]["exit"], proofs[0]["base"]["exit"], proofs[0]["base"]["tail"]), (0, 1, "no feature"))
        self.assertIn("### proof 1 on the base: bash tests/r.sh\nno feature\n", Path(self.record(sha)["log"]).read_text())
        # A path the PR leaves as it was, or one outside the repo, is no test of it; a test that passes on the base
        # proves nothing, its own laid over alone, not another proof's that fails there.
        every = {"criterion": "every test", "command": "for t in tests/*.sh; do bash \"$t\" || exit; done",
                 "tests": ["tests/a.sh"]}
        self.proofs(dict(red, tests=["tests/r.sh", "tests/test_b.py", "../x", "/etc/hosts"]), red, every)
        self.assertEqual(self.verdict(sha)[0], (1, [
            "proof 1 (the feature): tests/test_b.py is unchanged in the PR",
            "proof 1 (the feature): ../x is no repo-relative path", "proof 1 (the feature): /etc/hosts is no "
            "repo-relative path",
            f"proof 3 (every test): passed on the base {fork[:7]} with its tests laid over: a: ok again"]))
        # A run on the base that changes a tracked file fails; a launcher the head adds cannot run there.
        sha = self.commit({"tests/r.sh": test.replace("echo no feature", "echo dirt >tests/a.sh"),
                           "run.sh": "bash tests/r.sh\n"})
        self.proofs(red, dict(red, criterion="launched", command="bash run.sh"))
        self.assertEqual(self.verdict(sha)[0], (1, [
            "proof 1 (the feature) on the base changed tracked files",
            "proof 2 (launched): could not run on the base (exit 127): bash: run.sh: No such file or directory"]))
        # A path the head deletes cannot be laid over the base, in a locale that cannot decode git's message (ASCII,
        # Python's UTF-8 mode off) too.
        self.main_moves_on({"tests/café.sh": "echo café\n"})
        self.git(self.wt, "pull", "-q", "--no-rebase", "origin", "main")
        sha = self.commit(delete=["tests/café.sh"])
        self.proofs(dict(red, tests=["tests/r.sh", "tests/café.sh"]))
        r = self.verify("a", env=dict(self.env, LC_ALL="C", PYTHONUTF8="0"))
        self.assertEqual((r.returncode, self.record(sha)["why"]), (1, [
            f"proof 1 (the feature): its tests could not be laid over the base: git checkout {sha} failed: error: "
            "pathspec 'tests/caf��.sh' did not match any file(s) known to git"]), r.stderr)

    def test_each_proofs_base_checkout_is_gone_before_the_next_runs(self):
        test = "test -e feature.txt || { echo no feature; exit 1; }\n"
        sha = self.commit({"feature.txt": "on\n", "tests/r.sh": test})
        red = {"criterion": "the feature", "command": "bash tests/r.sh", "tests": ["tests/r.sh"]}
        # The second lists the folders beside its checkout, its run on the base last.
        self.proofs(red, dict(red, criterion="again", command=f"ls .. >{self.tmp}/seen; bash tests/r.sh"))
        got, proofs = self.verdict(sha)
        self.assertEqual((got, [p["base"]["exit"] for p in proofs]), ((0, []), [1, 1]))
        seen = (self.tmp / "seen").read_text().split()
        work = min(seen, key=len)
        self.assertEqual((work[:7], sorted(seen)), (sha[:7], [work, f"{work}-base2"]))

    def test_cos_goes_in_the_exclude_of_a_worktree_whose_path_the_locale_cannot_decode(self):
        # ASCII is this locale's encoding, with Python's UTF-8 mode off. macOS names a file in UTF-8 whatever the
        # locale; Linux in the locale's encoding, where a byte that is no UTF-8 is the path no decode keeps.
        name = "café" if sys.platform == "darwin" else os.fsdecode(b"caf\xff")
        self.wt = self.wt.rename(self.tmp / name)
        self.task()
        sha = self.commit()
        self.proofs({"criterion": "runs", "command": "true"})
        r = self.verify("a", env=dict(self.env, LC_ALL="C", PYTHONUTF8="0"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.record(sha)["verdict"], "pass")
        self.assertIn(".cos/", (self.wt / ".git/info/exclude").read_text().splitlines())
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir() if p.name.startswith("caf")), [name])

    def test_a_test_path_is_its_bytes(self):
        test = "test -e feature.txt || { echo no feature; exit 1; }\n"
        sha = self.commit({"feature.txt": "on\n", "tests/new\nline.sh": test})
        self.proofs({"criterion": "newline", "command": "bash \"$(printf 'tests/new\\nline.sh')\"",
                     "tests": ["tests/new\nline.sh"]})
        got, proofs = self.verdict(sha)
        self.assertEqual((got, proofs[0]["base"]["exit"]), ((0, []), 1))
        # One holding a newline and a byte that is no UTF-8, which the PR does not change, prints escaped.
        self.proofs({"criterion": "bytes", "command": "true", "tests": ["tests/x\n\udcff.sh"]})
        self.assertEqual(self.verdict(sha)[0], (1, ["proof 1 (bytes): tests/x\\x0a\\udcff.sh is unchanged in the PR"]))

    def test_an_evidence_file_it_cannot_read_fails_only_a_task_that_asks_for_proofs(self):
        sha = self.commit()
        parent, ran = self.git(self.wt, "rev-parse", "HEAD^"), {"criterion": "ran", "command": f"touch {self.tmp}/ran"}
        self.proofs(ran)
        ev = self.wt / ".cos/evidence.json"
        ev.unlink()
        self.assertEqual(self.verdict(sha), ((1, [f"evidence: no evidence file {ev}; write it before cos verify"]), []))
        # A file no evidence field names runs nothing, nor does one written at another head.
        self.proofs(ran, evidence="")
        self.assertEqual(self.verdict(sha), ((1, ["evidence: no evidence field: ledger set a evidence=.cos/evidence.json"
                                                  ", then cos verify"]), []))
        self.proofs(ran)
        ev.write_text(ev.read_text().replace(sha, parent))
        self.assertEqual(self.verdict(sha), ((1, [f"evidence: at {parent}, head {sha[:7]}: write it for this head"]), []))
        # A lead started before cos ran proofs writes its evidence later, in the shape it knows: copied as claimed
        # once its evidence field names it at the head.
        for fields in ({}, {"evidence": ".cos/evidence.json"}):
            self.task(check="true", **fields)
            self.assertEqual(self.verdict(sha), ((0, []), []))
        ev.write_text(json.dumps({"pr": "x", "sha": sha, "assumptions": [], "open_risks": [], "criteria": [
            {"criterion": "c", "command": "make test", "exit_code": 0, "output_tail": "ok", "pass": True}]}))
        self.assertEqual(self.verdict(sha), ((0, []), [{"criterion": "c", "command": "make test",
                                                       "claimed": {"exit": 0, "tail": "ok"}}]))
        # A check that fails runs no proof.
        self.proofs(ran, check="exit 1")
        self.assertEqual(self.verdict(sha), ((1, ["the check exited 1"]), []))
        self.assertFalse((self.tmp / "ran").exists())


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
# The rows of a reviewer's ## Rules section as cos teammate ask logs them.
R1 = {"id": "R1", "rule": "a retry waits 2s", "kind": "asked"}
R2 = {"id": "R2", "rule": "a 404 drops the row", "kind": "unasked"}
R3 = {"id": "R3", "rule": "a rerun overwrites the cache", "kind": "deletes data"}
# The evidence's criteria: one cos verify runs, one on the lead's word.
CRITERIA = [{"criterion": "suite passes", "command": "bash test/x.sh"},
            {"criterion": "syntax", "command": "bash -n bin/x", "run": False, "claimed": {"exit": 0, "tail": ""}}]
# The first criterion as cos verify records it, run at the head.
PROVEN = dict(CRITERIA[0], tests=[], exit=0, tail="x: ok", wall_s=1)
# cos evidence's first line and its label for them on a task with no check, where nothing ran.
OK, WORD = f"ok a: 2 criteria at {HEAD} (2 on the lead's word)", "2 criteria on the lead's word: suite passes; syntax"
LACKS = ("cos-evidence: a: {} lacks pr, sha, criteria[{{criterion, command, optional tests}} or {{criterion, command, "
         "run: false, claimed: {{exit, tail}}}}], assumptions or open_risks")
# The criteria a lead wrote before cos ran proofs, the second passing by its own word though it exited 1.
OLD = [{"criterion": "suite passes", "command": "bash test/x.sh", "exit_code": 0, "output_tail": "x: ok", "pass": True},
       {"criterion": "syntax", "command": "bash -n bin/x", "exit_code": 1, "output_tail": "", "pass": True}]
# A pass as main's cos verify wrote it, before it ran proofs.
MAIN_RECORD = {"sha": HEAD, "base": BASE, "default_branch": "main", "merge_base": BASE, "merged": HEAD,
               "verifier": "0.4.0@abc", "command": "make test", "exit": 0, "verdict": "pass", "why": [], "units": None,
               "skipped": None, "wall_s": 9, "load": [1.0, 1.5], "log": "/x.log", "at": "2026-12-01T12:00:00Z"}
BRIEF = "## Goal\nx\n## Done criteria\n- it works proof: make test\n"
# What cos start stores for a brief that asks for an independent review, and the line of a pass on a task with none.
ASKS = {"needs_review": "it moves a merge gate"}
UNASKED = "independent review: not required: no needs_review on the task"
RED_GREEN = ("red-green: no proof went red on the base and green at the head; give a criterion that proves the change "
             "its tests (cos help evidence), or the brief states red-green: none, <reason> under ## Done criteria")
REVIEW = ("review: needs 1 to 3 {where: <file:line>, why: <what to check there>}, the places a reviewer should read "
          "first")


def stub(path, body):
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)


def none(family, head7):
    """cos evidence's refusal with no independent review on a task that needs one."""
    return (f"cos-evidence: a: independent review: none at {head7}: no reviewer (a teammate named reviewer or "
            f"reviewer-<x>) of another model family than {family} answered a consult in this machine's teammate log, "
            "at that head or at an earlier one whose diff on the base has its patch id; ask one here "
            "(cos teammate ask reviewer, or reviewer-<x>) with the diff")


def unparsed(why):
    """cos evidence's refusal when the counted review, reviewer's on th-9 at the head, logged no rules."""
    return ("cos-evidence: a: rules: ask reviewer --thread th-9 per cos help teammate (new thread: full review, add to "
            "consults) to end its answer with <<<cos-rules>>>, ## Rules, ## Writers, ## Deleting paths and "
            f"<<<end-cos-rules>>>; its answer at 1111111 parsed none: {why}")


class Fixture:
    """cos evidence a, run as cos runs it (verify.py under its shebang, COS_INVOKED_AS=cos evidence), on task a: a
    claude lead's task in review, with no brief, its worktree `<tmp>/work tree` (no repo yet), its evidence file there
    at the PR head. ledger is a stub that shows task.json; gh one that answers cos-gh's
    token ask for owner o, runs hosts for gh auth status (hosts), logs each status post to posts (posts), then runs
    on-post if there is one, and reads PR 1 as reply.json holds it (open at head on base), first running on-view
    once."""

    def setUp(self):
        self.tmp = t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, t, True)
        (t / "bin").mkdir()
        stub(t / "bin/ledger", '[ -e "$STUB/show" ] && exec sh "$STUB/show"\n'
                               '[ "$1 $2 $3" = "show --json a" ] && [ -e "$STUB/task.json" ] && exec cat "$STUB/task.json"\n'
                               'printf \'{"error": "unknown_task", "message": "Unknown task: %s"}\\n\' "$3" >&2; exit 1')
        stub(t / "bin/gh", '[ "$1 $2 $3 $4" = "auth token --user o" ] && echo tok-o && exit\n'
                           '[ "$*" = "auth status --hostname github.com --json hosts" ] && exec sh "$STUB/hosts"\n'
                           '[ "$1 $2 $3" = "api -X POST" ] && { printf "%s\\t" "${GH_TOKEN-}" "$@" >>"$STUB/posts"; '
                           'echo >>"$STUB/posts"; [ -e "$STUB/on-post" ] && exec sh "$STUB/on-post"; exit 0; }\n'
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
        self.hosts(someone="success")
        self.task()
        self.evidence()

    def hosts(self, **states):
        """gh auth status lists each login on github.com in its state."""
        (self.tmp / "hosts").write_text("echo '" + json.dumps({"hosts": {"github.com": [
            {"login": login, "state": state, "active": False, "host": "github.com"}
            for login, state in states.items()]}}) + "'\n")

    def posts(self):
        """Each status post gh got: its GH_TOKEN, then its arguments."""
        log = self.tmp / "posts"
        return [line.split("\t")[:-1] for line in log.read_text().splitlines()] if log.exists() else []

    def on(self, head, base, url=PR):
        """GitHub reads PR 1 open at head, on base commit base, its URL url."""
        (self.tmp / "reply.json").write_text(json.dumps({"data": {"p0": {"pullRequest": {
            "state": "OPEN", "headRefOid": head, "url": url, "baseRefOid": base}}}}))

    def task(self, evidence=".cos/evidence.json", pr=PR, state="review", **fields):
        f = {"pr": pr, "worktree": str(self.wt), "model": "claude-opus-5-5",
             "evidence": evidence, "evidence_shape": "2", **fields}
        self.t = {"id": "a", "state": state, "lead": "a", "fields": {k: v for k, v in f.items() if v is not DROP},
                  "history": []}
        self.save()

    def save(self):
        (self.tmp / "task.json").write_text(json.dumps(self.t))

    def retask(self, drop=(), **fields):
        for k in drop:
            self.t["fields"].pop(k, None)
        self.t["fields"].update(fields)
        self.save()

    def briefed(self, text="## Scope\nThis repo.\n", **fields):
        """Task a's brief, holding text, and its other fields."""
        brief = self.tmp / "brief a.md"
        brief.write_text(text)
        self.retask(brief=str(brief), **fields)
        return brief

    def evidence(self, **over):
        doc = {"pr": PR, "sha": self.sha,
               "criteria": CRITERIA,
               "review": [{"where": "bin/x:12", "why": "the retry loop\nends on the first error"}],
               "assumptions": ["none"], "open_risks": ["not run on Linux"], **over}
        self.ev.write_text(json.dumps({k: v for k, v in doc.items() if v is not DROP}))

    def passed(self, **fields):
        """cos verify's pass of make test at the PR head, with fields, beside the marker a run makes first."""
        rec = self.tmp / "state/verify" / f"{HEAD}.json"
        rec.parent.mkdir(parents=True, exist_ok=True)
        rec.with_suffix(".running").touch()
        rec.write_text(json.dumps({"sha": HEAD, "command": "make test", "verdict": "pass", "exit": 0, "why": [],
                                   **fields}))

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
            OK, UNASKED, "unverified: rules: a has no brief", WORD,
            "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        self.assertEqual((self.tmp / "token").read_text(), "tok-o\n")

    def test_each_new_verdict_at_a_head_posts_the_status_cos_as_the_owner_in_a_repo_the_human_owns(self):
        lines = self.passes()
        # o listed but not logged in owns nothing: no call, nothing said.
        self.hosts(someone="success", o="error")
        self.assertEqual((self.passes(), self.posts()), (lines, []))
        self.hosts(someone="success", O="success")  # the owner, in any case
        desc = "no check · 2 claimed · no review"
        self.assertEqual(self.passes(), lines + [f"status: posted success: {desc}"])
        call = ["tok-o", "api", "-X", "POST", f"repos/o/r/statuses/{HEAD}", "-f", "state=success", "-f", "context=cos",
                "-f", f"description={desc}"]
        self.assertEqual(self.posts(), [call])
        # The same verdict again posts nothing and says nothing of it.
        self.assertEqual((self.passes(), len(self.posts())), (lines, 1))
        # A fail posts failure, described by its first problem cut to 139 characters.
        self.briefed(**ASKS)
        refusal = none("claude", "1111111")
        failed = f"failed: {refusal[len('cos-evidence: a: '):]}"[:138] + "…"
        self.assertEqual(self.cos(), (1, f"status: posted failure: {failed}\n", f"{refusal}\n"))
        self.assertEqual(self.posts()[1], call[:6] + ["state=failure", "-f", "context=cos", "-f",
                                                      f"description={failed}"])
        # A post gh refuses is said, the verdict and exit standing, and the next judge posts it again.
        self.retask(drop=["brief", "needs_review"])
        (self.tmp / "on-post").write_text("echo 'gh: Resource not accessible by integration (HTTP 403)' >&2; exit 1\n")
        self.assertEqual(self.passes(), lines + [
            "status: not posted: gh exited 1: gh: Resource not accessible by integration (HTTP 403)"])
        # gh's reply to the post, a byte in it no UTF-8, read in the C locale.
        (self.tmp / "on-post").write_text("printf '\\377\\n'\n")
        with mock.patch.dict(self.env, LC_ALL="C"):
            self.assertEqual(self.passes(), lines + [f"status: posted success: {desc}"])
        self.assertEqual(self.posts()[2:], [call, call])

    def test_the_owner_github_names_matches_a_login_in_another_case(self):
        self.on(HEAD, BASE, "https://github.com/O/r/pull/1")
        self.hosts(o="success")
        self.assertEqual(self.passes()[-1], "status: posted success: no check · 2 claimed · no review")
        self.assertEqual(self.posts()[0][4], f"repos/o/r/statuses/{HEAD}")

    def test_one_head_in_two_repos_the_human_owns_posts_in_each(self):
        self.hosts(o="success")
        for repo in ("r", "s"):
            self.on(HEAD, BASE, f"https://github.com/o/{repo}/pull/1")
            self.assertEqual(self.passes()[-1], "status: posted success: no check · 2 claimed · no review")
        self.assertEqual([p[4] for p in self.posts()], [f"repos/o/{repo}/statuses/{HEAD}" for repo in "rs"])

    def test_a_status_file_it_cannot_keep_is_said_after_what_came_of_the_post(self):
        self.hosts(o="success")
        lines, kept = self.passes()[:-1], self.tmp / f"state/verify/{HEAD}.o.r.status"
        kept.unlink()
        kept.mkdir()  # it cannot be opened: no post
        self.assertEqual(self.passes(), lines + [f"status: not posted: [Errno {errno.EISDIR}] "
                                                 f"{os.strerror(errno.EISDIR)}: '{kept}'"])
        kept.rmdir()
        # Once gh posted, no file may grow: its write fails (EFBIG, as Python ignores SIGXFSZ).
        posted = (f"import resource, runpy, sys\nsys.path.insert(0, {str(VERIFY.parent)!r})\nimport prstate\n"
                  "gh = prstate.gh\nprstate.gh = lambda *a, **k: (gh(*a, **k), 'POST' in a and resource.setrlimit("
                  f"resource.RLIMIT_FSIZE, (0, resource.getrlimit(resource.RLIMIT_FSIZE)[1])))[0]\nsys.argv = [{str(VERIFY)!r}, 'a']\n"
                  "runpy.run_path(sys.argv[0], run_name='__main__')\n")
        r = subprocess.run(["python3", "-c", posted], env=self.env, cwd=self.tmp, capture_output=True, text=True,
                           timeout=120)
        self.assertEqual((r.returncode, r.stdout.splitlines()), (0, lines + [
            "status: posted success: no check · 2 claimed · no review (not kept: "
            f"[Errno {errno.EFBIG}] {os.strerror(errno.EFBIG)})"]), r.stderr)
        self.assertEqual(len(self.posts()), 2)

    def test_a_gh_auth_status_that_fails_is_said_escaped_and_nothing_posts(self):
        lines = self.passes()
        (self.tmp / "hosts").write_text("printf 'gh: no token\\033[2J\\n' >&2; exit 1\n")
        self.assertEqual(self.passes(), lines + ["status: not posted: gh auth status failed: gh: no token\\x1b[2J"])
        (self.tmp / "hosts").write_text("echo '{\"hosts\": []}'\n")  # JSON of another shape
        self.assertEqual(self.passes()[-1], "status: not posted: gh auth status failed: list indices must be integers "
                                            "or slices, not str")
        self.assertEqual(self.posts(), [])

    def test_a_description_from_outside_text_is_one_escaped_line_of_at_most_139_characters(self):
        self.hosts(o="success")
        self.evidence(pr="https://github.com/o/r/pull/9\x1b[2J\n\u061c" + "x" * 200)
        code, out, _ = self.cos()
        desc = self.posts()[0][-1][len("description="):]
        self.assertEqual((code, out, len(desc), desc[-1]), (1, f"status: posted failure: {desc}\n", 139, "…"))
        self.assertTrue(desc.startswith("failed: evidence is for https://github.com/o/r/pull/9\\x1b[2J\\x0a\\u061cxx"),
                        desc)

    def test_two_judges_at_once_post_once(self):
        # The first holds the head's status file while gh posts; the second waits, then reads the first's post.
        self.hosts(o="success")
        (self.tmp / "on-post").write_text("sleep 1\n")
        runs = [subprocess.Popen([str(VERIFY), "a"], env=self.env, cwd=self.tmp, stdout=subprocess.PIPE, text=True)
                for _ in range(2)]
        said = sorted(r.communicate(timeout=120)[0].count("status: ") for r in runs)
        self.assertEqual((said, len(self.posts())), ([0, 1], 1))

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
            OK, UNASKED, "consult: reviewer th-1: fixed the retry",
            f"unverified: consult: reviewer th-2: declined {unanswered}",
            f"unverified: consult: reviewer th-3: copied {unanswered}", "consult: reviewer th-4: hosted",
            f"unverified: consult: design-advisor th-1: kept {unanswered}",
            f"unverified: consult: ../teammates/reviewer th-1: x {unanswered}", "unverified: rules: a has no brief",
            WORD, "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        self.evidence(consults=[])
        self.assertNotIn("consult", "\n".join(self.passes()))
        for bad in ({}, [1], [{"teammate": "reviewer", "thread": "th-1", "question": "q"}],
                    [{"teammate": "reviewer", "thread": 1, "question": "q", "outcome": "o"}], None):
            self.evidence(consults=bad)
            self.refuses("cos-evidence: a: consults: needs a list of {teammate, thread, question, outcome}, each a "
                         "string: the teammates the lead asked")

    def test_an_independent_review_is_a_reviewers_answer_here_by_another_family_at_the_head(self):
        self.briefed(**ASKS)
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
        self.reviewed(model="gpt-6.2-astra", head=HEAD, rules=[])
        self.assertEqual(self.passes(), [
            OK, "independent review: reviewer th-9 (gpt-6.2-astra) at 1111111", "consult: reviewer th-9: fixed one",
            "rules: 0 asked, 0 unasked", WORD, "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        # A record another ask is still writing (no newline, cut short) leaves the earlier answers readable.
        with (self.teammates / "reviewer/requests.jsonl").open("a") as log:
            log.write('{"time": "t", "from": "b", "outco')
        self.assertEqual(self.passes()[1], "independent review: reviewer th-9 (gpt-6.2-astra) at 1111111")
        # A line cos teammate skips, the answer behind a BOM, is no answer here either.
        self.reviewed(model="gpt-6.2-astra", head=HEAD, rules=[])
        log = self.teammates / "reviewer/requests.jsonl"
        log.write_bytes(b"\xef\xbb\xbf" + log.read_bytes())
        self.refuses(none("claude", "1111111"))

    def test_a_model_of_no_family_takes_its_harnesss(self):
        self.briefed(**ASKS)
        self.evidence(consults=CITES)
        # claude:opus is claude, so claude-opus-5-5 is no review.
        self.retask(model="opus", harness="claude:opus:high")
        self.reviewed(model="claude-opus-5-5", head=HEAD)
        self.refuses(none("claude", "1111111"))
        # A task with no model: codex is gpt.
        self.retask(drop=["model"], harness="codex:gpt-6.2-astra:high")
        self.reviewed(model="gpt-6.2-astra", head=HEAD)
        self.refuses(none("gpt", "1111111"))
        self.reviewed("reviewer-claude", model="claude-opus-5-5", head=HEAD, rules=[])
        self.evidence(consults=[dict(CITES[0], teammate="reviewer-claude")])
        self.assertEqual(self.passes()[1], "independent review: reviewer-claude th-9 (claude-opus-5-5) at 1111111")
        self.evidence(consults=CITES)
        # agy's family is its model's, gemini's in each spelling, and none for another model.
        for harness in ("agy:gemini-4-neon-xhigh", "agy:gemini", "agy:gemini:x"):
            self.retask(harness=harness)
            self.reviewed(model="gemini-4-neon-xhigh", head=HEAD)
            self.refuses(none("gemini", "1111111"))
        self.retask(harness="agy:claude-opus-5-5:high")
        self.refuses("cos-evidence: a: independent review: a's model and harness name no family (claude, gpt or "
                     "gemini) to tell another by")

    def test_a_review_is_required_only_when_the_task_has_needs_review(self):
        self.hosts(o="success")
        # Without the field a head with no review passes, saying so here and in the status, whatever the brief says now.
        for text in ("## Scope\nThis repo.\n", "## Scope\nreview: it moves a merge gate\n"):
            self.briefed(text)
            self.assertEqual(self.passes()[:3], [OK, UNASKED, WORD], text)
        self.assertEqual(self.posts()[-1][-1], "description=no check · 2 claimed · no review")
        # With it a head with none is refused, the brief saying nothing of a review or gone.
        self.briefed(**ASKS)
        for change in (lambda: None, (self.tmp / "brief a.md").unlink):
            change()
            code, _, err = self.cos()
            self.assertEqual((code, err), (1, none("claude", "1111111") + "\n"))

    def test_a_review_waived_an_older_cos_stored_changes_nothing(self):
        for actor, reason in (("driver", "doc-only"), ("a", "mine"), ("driver", " ")):
            self.task(review_waived=reason)
            self.t["history"] = [{"actor": actor, "kind": "set", "task": "a", "fields": {"review_waived": reason}}]
            self.briefed()
            self.assertEqual(self.passes()[1], UNASKED)
            self.briefed(**ASKS)
            self.refuses(none("claude", "1111111"))

    def test_an_evidence_file_with_fewer_criteria_than_done_items_and_requires_is_refused(self):
        def few(asked, done, skills):
            return (f"cos-evidence: a: criteria: 2 in {self.ev}, fewer than the {asked} asked: one per done criterion, in "
                    f"order ({done}, done_items), then one skill <name> per skill ({skills}, requires)")

        # The count is the task's, whatever the brief holds now; as many pass, and so do more.
        self.briefed("## Done criteria\n- it works proof: make test\n", done_items="3")
        self.refuses(few(3, 3, 0))
        for n in ("2", "1"):
            self.briefed("## Done criteria\n" + "- it works proof: make test\n" * 3, done_items=n)
            self.assertEqual(self.passes()[0], OK)
        # One more per skill the task requires.
        self.retask(requires="blast-radius")
        self.assertEqual(self.passes()[0], OK)
        self.retask(requires="blast-radius,deslop")
        self.refuses(few(3, 1, 2))
        self.retask(done_items="0", requires="blast-radius,deslop,no-comments")
        self.refuses(few(3, 0, 3))
        self.retask(done_items="3\x1b[2J", requires="")
        self.refuses("cos-evidence: a: done_items is 3\\x1b[2J, not a number")
        # A task an older cos started holds no count, so none of its brief's items or skills is counted.
        self.retask(drop=["done_items"], requires="blast-radius,deslop,no-comments")
        self.assertEqual(self.passes()[0], OK)

    def test_the_evidence_file_is_judged_whole_from_one_read(self):
        # A file at another head whose criteria pass, put in place while GitHub is read: every field is judged from
        # the one read after it, none from the file it replaced.
        self.reviewed(model="gpt-6.2-astra", head=HEAD)
        self.evidence(consults=CITES, sha=OTHER)
        os.replace(self.ev, self.tmp / "other.json")
        self.evidence(consults=CITES, review=[])
        (self.tmp / "on-view").write_text(f"cp '{self.tmp}/other.json' '{self.ev}'\n")
        self.refuses(f"cos-evidence: a: stale: evidence at {OTHER}, PR head {HEAD}")
        self.assertFalse((self.tmp / "on-view").exists())

    def test_the_evidence_sha_is_7_or_more_characters_of_the_head(self):
        self.evidence(consults=CITES, sha=HEAD[:7])
        self.assertEqual(self.passes()[0], "ok a: 2 criteria at 1111111 (2 on the lead's word)")
        self.evidence(sha="111111")
        self.refuses(f"cos-evidence: a: stale: evidence at 111111, PR head {HEAD}")
        self.on(OTHER, BASE)
        self.evidence()
        self.refuses(f"cos-evidence: a: stale: evidence at {HEAD}, PR head {OTHER}")
        self.evidence(review=[])
        self.refuses(f"cos-evidence: a: stale: evidence at {HEAD}, PR head {OTHER}", f"cos-evidence: a: {REVIEW}")

    def test_an_absolute_evidence_path_is_read_as_is(self):
        self.task(evidence=str(self.ev))
        self.assertEqual(self.passes()[0], OK)

    def test_with_a_check_field_it_needs_cos_verifys_pass_at_the_head(self):
        self.retask(check="make test")
        rec = self.tmp / "state/verify" / f"{HEAD}.json"

        def record(command, verdict, sha=HEAD, **more):
            rec.parent.mkdir(parents=True, exist_ok=True)
            rec.with_suffix(".running").touch()  # the marker a run makes before its record
            rec.write_text(json.dumps({"sha": sha, "command": command, "verdict": verdict,
                                       "exit": 0 if verdict == "pass" else 2,
                                       "why": [] if verdict == "pass" else ["not run or failed: a.sh"], "units": None,
                                       **more}))

        self.refuses("cos-evidence: a: verify: no record; run cos verify")
        for args, why in ((("make test", "fail"), "not run or failed: a.sh"),
                          (("make ci", "pass"), "for another command"), (("make test", "pass", OTHER), "for another head")):
            record(*args)
            self.refuses(f"cos-evidence: a: verify: {why}; run cos verify")
        record("make test", "pass", proofs=[PROVEN, CRITERIA[1]])
        with rec.with_suffix(".running").open() as held:  # a run at the head holds its marker's lock
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.refuses("cos-evidence: a: verify: running; run cos verify")
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria at {HEAD} (1 run, 1 on the lead's word)", f"verify: make test passed at 1111111 ({rec})",
            "ran: suite passes: bash test/x.sh", UNASKED, "unverified: rules: a has no brief",
            "1 criterion on the lead's word: syntax", "review: bin/x:12: the retry loop ends on the first error",
            "unproven: not run on Linux"])
        # The record's run proofs must be the evidence's runnable criteria: another command, other tests, or none, as
        # a record cos wrote before it ran proofs holds.
        other = f"cos-evidence: a: verify: the record at 1111111 ran other criteria than {self.ev} lists; run cos verify"
        for proofs in ([dict(PROVEN, command="bash test/y.sh")], [dict(PROVEN, tests=["t.sh"])], DROP):
            record("make test", "pass", **({} if proofs is DROP else {"proofs": proofs}))
            self.refuses(other)
        # Such a record still judges a task whose criteria are all on the lead's word.
        self.evidence(criteria=[CRITERIA[1]])
        self.assertEqual(self.passes()[:3], [f"ok a: 1 criterion at {HEAD} (1 on the lead's word)",
                                             f"verify: make test passed at 1111111 ({rec})",
                                             UNASKED])
        self.evidence()
        self.on(OTHER, BASE)
        self.refuses(f"cos-evidence: a: stale: evidence at {HEAD}, PR head {OTHER}",
                     "cos-evidence: a: verify: no record; run cos verify")

    def test_it_refuses_evidence_it_cannot_read_as_the_tasks(self):
        for over in ({"review": []}, {"review": DROP}, {"review": [{"where": "a:1", "why": "b"}] * 4},
                     {"review": [{"where": "bin/x:12", "why": ""}]}):
            self.evidence(**over)
            self.refuses(f"cos-evidence: a: {REVIEW}")
        self.ev.unlink()
        self.refuses(f"cos-evidence: a: no evidence file {self.ev}")
        self.ev.write_text('{"pr": ')
        self.refuses(f"cos-evidence: a: {self.ev} is not one JSON object")
        self.evidence()
        self.ev.write_text(self.ev.read_text() * 2)
        self.refuses(f"cos-evidence: a: {self.ev} is not one JSON object")
        for over in ({"criteria": []}, {"criteria": DROP}, {"assumptions": DROP}, {"sha": 1}):
            self.evidence(**over)
            self.refuses(LACKS.format(self.ev))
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
        self.evidence(sha=OTHER, review=[])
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

    def test_a_failed_ledger_show_names_its_cause_and_a_task_of_no_lead_is_refused(self):
        for show, why in FAILED_SHOWS:
            (self.tmp / "show").write_text(show + "\n")
            with self.subTest(show):
                self.refuses(f"cos-evidence: a: {why}")
        (self.tmp / "show").unlink()
        self.assertEqual(self.cos()[0], 0)  # the task as Fixture sets it passes
        for t, why in ((UNLED, "not a lead's task"), (REQUEST, "a request, not a lead's task")):
            self.t = dict(t, fields=dict(t["fields"], **self.t["fields"]), history=self.t["history"])
            self.save()
            self.refuses(f"cos-evidence: a: {why}")

    def test_a_claimed_criterion_is_on_the_leads_word_and_never_fails(self):
        # The lead's own exit 1 stands as its word; a criterion's text is shown escaped.
        self.evidence(criteria=[CRITERIA[0], dict(CRITERIA[1], criterion="syntax\x1b[2J", claimed={"exit": 1,
                                                                                                  "tail": "boom"})])
        self.assertEqual(self.passes(), [
            OK, UNASKED, "unverified: rules: a has no brief",
            "2 criteria on the lead's word: suite passes; syntax\\x1b[2J",
            "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])

    def test_each_criterion_fits_one_shape_and_todays_only_on_a_task_started_before_proofs(self):
        self.evidence(criteria=[dict(OLD[0], exit_code=0.0), OLD[1]])  # an exit of 0.0, as main read it
        self.refuses(LACKS.format(self.ev))
        self.retask(drop=["evidence_shape"])
        self.assertEqual(self.passes()[3], WORD)
        claimed = CRITERIA[1]
        for bad in ({"criterion": " ", "command": "x"}, {"criterion": "c"}, {"criterion": "c", "command": " "},
                    {"criterion": "c", "command": "x", "tests": "t.sh"}, {"criterion": "c", "command": "x", "tests": [""]},
                    dict(claimed, run=True), {k: v for k, v in claimed.items() if k != "run"},
                    {k: v for k, v in claimed.items() if k != "claimed"}, dict(claimed, claimed={"exit": True, "tail": ""}),
                    dict(claimed, claimed={"exit": 0}), dict(OLD[0], output_tail=None),
                    {k: v for k, v in OLD[0].items() if k != "pass"}, "c"):
            for shape in ("2", DROP):
                self.task(evidence_shape=shape)
                self.evidence(criteria=[CRITERIA[0], bad])
                self.refuses(LACKS.format(self.ev))

    def test_a_lead_started_before_cos_ran_proofs_is_judged_on_its_word_and_needs_no_red_green_proof(self):
        brief = self.tmp / "brief a.md"
        brief.write_text(BRIEF)
        self.task(evidence_shape=DROP, check="make test", brief=str(brief))
        self.evidence(criteria=OLD)
        rec = self.tmp / "state/verify" / f"{HEAD}.json"
        # Records as main's cos verify wrote them: no proofs, and before that units and skipped.
        for record in (MAIN_RECORD, dict(MAIN_RECORD, units={"required": 3, "listed": 3, "ok": 3}, skipped=2)):
            self.passed(**record)
            self.assertEqual(self.passes(), [
                OK, f"verify: make test passed at 1111111 ({rec})", UNASKED,
                WORD, "red-green: not required: a was started before cos ran proofs",
                "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        # One its lead said fails fails the verdict, as main's cos evidence failed it.
        self.evidence(criteria=[OLD[0], dict(OLD[1], **{"pass": False})])
        self.refuses("cos-evidence: a: fails: syntax (exit 1): bash -n bin/x")
        self.retask(evidence_shape="2")
        self.refuses(LACKS.format(self.ev))

    def test_on_a_task_with_a_brief_and_a_check_a_proof_goes_red_green_or_the_brief_says_why_none(self):
        brief = self.tmp / "brief a.md"
        brief.write_text(BRIEF)
        self.retask(check="make test", brief=str(brief))
        self.evidence(criteria=[dict(CRITERIA[0], tests=["test/x.sh"]), CRITERIA[1]])
        green = dict(PROVEN, tests=["test/x.sh"])
        self.passed(proofs=[green, CRITERIA[1]])
        self.refuses(f"cos-evidence: a: {RED_GREEN}")
        rec = self.tmp / "state/verify" / f"{HEAD}.json"
        self.passed(proofs=[dict(green, base={"exit": 1, "tail": "x: missing", "wall_s": 0}), CRITERIA[1]])
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria at {HEAD} (1 red-green, 1 on the lead's word)",
            f"verify: make test passed at 1111111 ({rec})",
            "red-green: suite passes: exit 0 at the head, exit 1 on the base: bash test/x.sh",
            UNASKED,
            "1 criterion on the lead's word: syntax", "review: bin/x:12: the retry loop ends on the first error",
            "unproven: not run on Linux"])
        self.passed(proofs=[green, CRITERIA[1]])
        brief.write_text(BRIEF + "red-green: none, a docs-only change\n")
        self.assertEqual(self.passes(), [
            f"ok a: 2 criteria at {HEAD} (1 run, 1 on the lead's word)", f"verify: make test passed at 1111111 ({rec})",
            "ran: suite passes: bash test/x.sh", UNASKED,
            "1 criterion on the lead's word: syntax", "red-green: none, a docs-only change",
            "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux"])
        # A reason inside a fenced block, or a blank one, is none.
        for text in ("```\nred-green: none, a docs-only change\n```\n", "red-green: none,  \n"):
            brief.write_text(BRIEF + text)
            self.refuses(f"cos-evidence: a: {RED_GREEN}")
        # With no check nothing ran, so no proof is required.
        self.retask(drop=["check"])
        self.assertEqual(self.passes()[0], OK)


class EvidenceRules(Fixture, unittest.TestCase):
    """The rules: for a task with a brief, the rows the counted review logged (the rules field of its answer in the
    teammate log, which cos teammate ask writes). Task a has a brief that asks for a review; reviewer answers on th-9 by
    gpt-6.2-astra at the PR head unless a case says otherwise."""

    def setUp(self):
        super().setUp()
        self.briefed(**ASKS)
        self.evidence(consults=CITES)

    def answers(self, *entries, teammate="reviewer"):
        """teammate's log holds these answers to a, in this order, each at 10:00 unless it says its time."""
        log = self.teammates / teammate / "requests.jsonl"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("".join(json.dumps({"time": "2026-12-09T10:00:00Z", "from": "a", "outcome": "answered",
                                           "session": "th-9", "model": "gpt-6.2-astra", "head": HEAD, **e}) + "\n"
                               for e in entries))

    def judged(self, *rules, first=("independent review: reviewer th-9 (gpt-6.2-astra) at 1111111",),
               consults=("consult: reviewer th-9: fixed one",)):
        """cos evidence's whole result on a pass that prints these rules lines."""
        return 0, "".join(f"{x}\n" for x in (OK, *first, *consults, *rules, WORD,
                                             "review: bin/x:12: the retry loop ends on the first error",
                                             "unproven: not run on Linux")), ""

    def test_the_counted_reviews_rows_print_each_unasked_rule_in_order(self):
        self.answers({"rules": [R1, R2, R3]})
        self.assertEqual(self.cos(), self.judged("rules: 1 asked, 2 unasked", "unasked: R2: a 404 drops the row",
                                                 "unasked: R3 (deletes data): a rerun overwrites the cache"))
        self.answers({"rules": []})  # (none)
        self.assertEqual(self.cos(), self.judged("rules: 0 asked, 0 unasked"))
        # Rule text is shown escaped, as every line cos evidence prints.
        self.answers({"rules": [dict(R2, rule="a 404 drops the row\x1b[2J‮")]})
        self.assertEqual(self.cos(), self.judged("rules: 0 asked, 1 unasked",
                                                 "unasked: R2: a 404 drops the row\\x1b[2J\\u202e"))

    def test_the_latest_answer_that_keeps_the_head_counts(self):
        # A second round at the same head, on the thread: its answer counts, not the first.
        self.answers({"rules": [R1]}, {"time": "2026-12-09T11:00:00Z", "rules": [R1, R2]})
        self.assertEqual(self.cos(), self.judged("rules: 1 asked, 1 unasked", "unasked: R2: a 404 drops the row"))
        # By its time, whatever its place in the log, and the later in the log of two at one time.
        self.answers({"time": "2026-12-09T11:00:00Z", "rules": [R1, R2]}, {"rules": [R1]})
        self.assertEqual(self.cos(), self.judged("rules: 1 asked, 1 unasked", "unasked: R2: a 404 drops the row"))
        self.answers({"rules": [R1]}, {"rules": [R1, R3]})
        self.assertEqual(self.cos(), self.judged(
            "rules: 1 asked, 1 unasked", "unasked: R3 (deletes data): a rerun overwrites the cache"))
        # Across reviewers: a later answer of reviewer-gemini on its own thread counts, and names it.
        self.answers({"session": "th-5", "model": "gemini-4-neon-xhigh", "time": "2026-12-09T12:00:00Z",
                      "rules": [R1]}, teammate="reviewer-gemini")
        self.evidence(consults=[*CITES, dict(CITES[0], teammate="reviewer-gemini", thread="th-5")])
        self.assertEqual(self.cos(), self.judged(
            "rules: 1 asked, 0 unasked", first=("independent review: reviewer-gemini th-5 (gemini-4-neon-xhigh) at "
                                                "1111111",),
            consults=("consult: reviewer th-9: fixed one", "consult: reviewer-gemini th-5: fixed one")))
        # A later answer by the lead's own family is no review, so the earlier one still counts.
        self.evidence(consults=CITES)
        self.answers({"rules": [R1, R2]}, {"time": "2026-12-09T11:00:00Z", "model": "claude-fable-5-2", "rules": []})
        self.assertEqual(self.cos(), self.judged("rules: 1 asked, 1 unasked", "unasked: R2: a 404 drops the row"))

    def test_answers_in_one_second_count_by_their_place_in_the_log_then_teammate_whatever_the_consults_order(self):
        # Two threads of one reviewer answer in the same second: the later line of its log counts.
        self.answers({"rules": [R1]}, {"session": "th-7", "rules": [R1, R2]})
        th7 = dict(CITES[0], thread="th-7")
        for cited in ((CITES[0], th7), (th7, CITES[0])):
            self.evidence(consults=list(cited))
            self.assertEqual(self.cos(), self.judged(
                "rules: 1 asked, 1 unasked", "unasked: R2: a 404 drops the row",
                first=("independent review: reviewer th-7 (gpt-6.2-astra) at 1111111",),
                consults=tuple(f"consult: reviewer {c['thread']}: fixed one" for c in cited)), cited)
        # Two reviewers' answers in one second, each the first line of its own log: the teammate name decides.
        self.answers({"rules": [R1, R2]})
        self.answers({"session": "th-5", "model": "gemini-4-neon-xhigh", "rules": [R1]}, teammate="reviewer-gemini")
        gemini = dict(CITES[0], teammate="reviewer-gemini", thread="th-5")
        for cited in ((CITES[0], gemini), (gemini, CITES[0])):
            self.evidence(consults=list(cited))
            self.assertEqual(self.cos(), self.judged(
                "rules: 1 asked, 0 unasked",
                first=("independent review: reviewer-gemini th-5 (gemini-4-neon-xhigh) at 1111111",),
                consults=tuple(f"consult: {c['teammate']} {c['thread']}: fixed one" for c in cited)), cited)

    def test_on_a_task_with_a_brief_no_earlier_answer_counts_past_a_later_one_it_cannot_judge(self):
        # The later answer is at an earlier commit, judged by patch ids git cannot give in a worktree that is no repo:
        # the earlier answer at the head does not stand in for it.
        later = {"time": "2026-12-09T11:00:00Z", "head": OTHER, "rules": [R1, R2]}
        self.answers({"rules": [R1]}, later)
        self.unjudged("2222222", "merge-base")
        # An answer at the head later still is judged first, and counts.
        self.answers({"rules": [R1]}, later, {"time": "2026-12-09T12:00:00Z", "rules": [R1, R3]})
        self.assertEqual(self.cos(), self.judged(
            "rules: 1 asked, 1 unasked", "unasked: R3 (deletes data): a rerun overwrites the cache"))

    def test_on_a_task_with_no_brief_an_earlier_answer_at_the_head_counts_past_a_later_one_it_cannot_judge(self):
        # No rules hang on which answer counts: the PR names no base commit to judge the later answer by, and the
        # earlier one, at the head, proves the review.
        self.on(HEAD, None)
        self.answers({"rules": [R1]}, {"time": "2026-12-09T11:00:00Z", "head": OTHER, "rules": [R1, R2]})
        self.retask(drop=["brief"])
        self.assertEqual(self.cos(), self.judged("unverified: rules: a has no brief"))
        # The same answers on a task with a brief: the later one stops it.
        self.retask(brief=str(self.tmp / "brief a.md"))
        self.refuses("cos-evidence: a: independent review: could not judge the answer at 2222222: the PR names no "
                     "base commit")

    def test_an_answer_with_no_rules_that_parse_is_refused_with_the_one_step_that_gets_it_through(self):
        self.answers({})  # logged before cos read a ## Rules section
        self.refuses(unparsed("it was logged before cos read one"))
        self.answers({"rules_error": "the answer's Rules headings are none, not one ## Rules"})
        self.refuses(unparsed("the answer's Rules headings are none, not one ## Rules"))
        self.answers({"rules_error": "R2 is on more than one Rules line\x1b[2J"})
        self.refuses(unparsed("R2 is on more than one Rules line\\x1b[2J"))
        # No counted review: the review is missing, and that alone is the problem.
        (self.teammates / "reviewer/requests.jsonl").unlink()
        self.refuses(none("claude", "1111111"))

    def test_a_review_the_task_did_not_need_counts_and_one_with_no_rules_passes_unverified(self):
        self.retask(drop=["needs_review"])
        self.answers({"rules": [R1, R2]})
        self.assertEqual(self.cos(), self.judged("rules: 1 asked, 1 unasked", "unasked: R2: a 404 drops the row"))
        for logged, why in (({}, "it was logged before cos read one"), ({"rules_error": "no end\x1b[2J"}, "no end\\x1b[2J")):
            self.answers(logged)
            self.assertEqual(self.cos(), self.judged(f"unverified: rules: reviewer's answer at 1111111 parsed none: {why}"))
        # One git cannot judge (the worktree is no repo) leaves a pass with no review, naming why.
        self.answers({"head": OTHER, "rules": [R2]})
        line = self.passes()[1]
        self.assertTrue(line.startswith(f"{UNASKED}; could not judge the answer at 2222222: git merge-base failed: "), line)

    def test_a_task_with_no_brief_is_held_to_no_rules(self):
        # The rows logged are not read; a brief stored as a number is none.
        self.answers({"rules": [R2]})
        for brief in (DROP, 0, ""):
            self.retask(drop=["brief"]) if brief is DROP else self.retask(brief=brief)
            self.assertEqual(self.cos(), self.judged("unverified: rules: a has no brief"))
        self.answers({})
        self.assertEqual(self.cos(), self.judged("unverified: rules: a has no brief"))
        # A brief of one newline holds the task.
        self.retask(brief="\n")
        self.refuses(unparsed("it was logged before cos read one"))

    def test_a_codex_leads_rules_are_checked_as_a_claude_leads(self):
        self.retask(model="gpt-6.2-astra", harness="codex:gpt-6.2-astra",
                    lead_conversation="codex:0b7e3c1a-1111-2222-3333-444455556666")
        self.answers({"model": "claude-opus-5-5"})
        self.refuses(unparsed("it was logged before cos read one"))
        self.answers({"model": "claude-opus-5-5", "rules": [R1]})
        self.assertEqual(self.cos(), self.judged(
            "rules: 1 asked, 0 unasked", first=("independent review: reviewer th-9 (claude-opus-5-5) at 1111111",)))

    def test_a_lead_started_before_the_review_logged_rules_passes_once_it_asks_again(self):
        # What a lead on older terms writes: the evidence's rules decisions and a brief check's file at the head; its
        # reviewer, asked in the old words, logged no rules. The evidence is read, its rules member and the brief
        # check's file are not. The file's folder is the old lead's name, built from parts so a search for that name
        # finds no reader of it in cos.
        self.evidence(consults=CITES, rules=[{"id": "R2", "rule": "a 404 drops the row", "decision": "assumption"}])
        check = self.wt / ".cos" / "-".join(("brief", "check")) / f"{HEAD}.md"
        check.parent.mkdir()
        check.write_text(f"# sha: {HEAD}\n## Rules\n- R2: a 404 drops the row | UNASKED\n## Writers\n(none)\n"
                         "## Deleting paths\n(none)\n")
        self.answers({})
        self.refuses(unparsed("it was logged before cos read one"))
        # It asks its reviewer again on th-9 for the section, which logs the rows.
        self.answers({}, {"time": "2026-12-09T11:00:00Z", "rules": [R1, R3]})
        self.assertEqual(self.cos(), self.judged(
            "rules: 1 asked, 1 unasked", "unasked: R3 (deletes data): a rerun overwrites the cache"))


class EvidenceGit(Fixture, unittest.TestCase):
    """The worktree a repo: a fix-delta round's rules, cos verify's record end to end, and an answer at an earlier
    head judged by its patch id against the PR's base commit."""

    def setUp(self):
        super().setUp()
        self.git("init", "-q")
        self.git("commit", "-q", "--allow-empty", "-m", "change")
        self.sha = self.git("rev-parse", "HEAD")
        self.on(self.sha, BASE)
        self.evidence()

    def git(self, *args, data=None):
        return subprocess.run(["git", "-C", str(self.wt), *args], env=self.env, check=True, capture_output=True,
                              input=data, text=True).stdout.strip()

    def test_a_head_whose_base_moved_over_its_files_is_refused_until_cos_verify_passes_it_there(self):
        repo = Moving(self.tmp)
        sha = repo.head({"a.py": "mine", "b.py": "mine"})
        repo.verified(sha, proofs=[PROVEN])
        self.evidence(sha=sha)
        self.retask(check="make test")

        def cos(tip):
            (self.tmp / "reply.json").write_text(json.dumps({"data": {"p0": {"pullRequest": {
                "state": "OPEN", "headRefOid": sha, "url": PR, "baseRefOid": repo.base, "baseRefName": "main",
                "baseRef": {"target": {"oid": tip}}}}}}))
            return self.cos()

        ready = cos(repo.base)
        self.assertEqual((ready[0], ready[2]), (0, ""), ready)
        self.assertEqual(cos(repo.land({"c.py": "theirs"})), ready, "no shared path")
        tip = repo.land({"b.py": "theirs"})
        self.assertEqual(cos(tip), (1, "", f"cos-evidence: a: base moved: main @ {tip[:7]} changed 1 file this PR changes "
                                           f"since cos verify ran on {repo.base[:7]}: b.py; run cos verify; if it fails, "
                                           "merge origin/main, fix, push\n"))
        repo.verified(sha, base=tip, proofs=[PROVEN])
        self.assertEqual(cos(tip), ready)
        # A check that could not run says so on a line of its own, and refuses nothing.
        repo.origin.rename(self.tmp / "away")
        code, out, err = cos("d" * 40)
        self.assertEqual((code, err), (0, ""))
        mine, = set(out.splitlines()) - set(ready[1].splitlines())
        self.assertTrue(mine.startswith("base check could not run: git fetch -q failed: fatal: "), mine)

    def test_a_rule_a_fix_delta_round_adds_is_read_from_that_rounds_answer(self):
        # The full review at the first head lists R1; a fix moves the head, and the fix-delta round on the thread
        # lists the whole PR's rules again, with R2 the fix added. The first answer keeps no head with the fix.
        self.briefed(**ASKS)
        heads = []
        for text in ("first\n", "fixed\n"):
            (self.wt / "f").write_text(text)
            self.git("add", "f")
            self.git("commit", "-q", "-m", text)
            heads.append(self.git("rev-parse", "HEAD"))
        self.on(heads[1], self.sha)
        self.evidence(consults=CITES, sha=heads[1])
        log = self.teammates / "reviewer/requests.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("".join(json.dumps({"time": at, "from": "a", "outcome": "answered", "session": "th-9",
                                           "model": "gpt-6.2-astra", "head": head, "rules": rules}) + "\n"
                               for at, head, rules in (("2026-12-09T10:00:00Z", heads[0], [R1]),
                                                       ("2026-12-09T11:00:00Z", heads[1], [R1, R2]))))
        self.assertEqual(self.cos(), (0, "".join(f"{x}\n" for x in (
            f"ok a: 2 criteria at {heads[1]} (2 on the lead's word)",
            f"independent review: reviewer th-9 (gpt-6.2-astra) at {heads[1][:7]}",
            "consult: reviewer th-9: fixed one", "rules: 1 asked, 1 unasked", "unasked: R2: a 404 drops the row", WORD,
            "review: bin/x:12: the retry loop ends on the first error", "unproven: not run on Linux")), ""))
        # The first answer alone is no review of the fixed head, so its rules never stand for the fix's.
        log.write_text(log.read_text().split("\n")[0] + "\n")
        self.refuses(none("claude", heads[1][:7]))

    def test_the_record_cos_verify_writes_at_the_head_passes(self):
        # It fetches the base from origin, here for this alone. The criterion it runs is the check, so the check's
        # run proves it.
        self.retask(check="echo checked")
        self.evidence(criteria=[dict(CRITERIA[0], command="echo checked"), CRITERIA[1]])
        subprocess.run(["git", "init", "-q", "--bare", str(self.tmp / "origin.git")], check=True, env=self.env)
        self.git("push", "-q", str(self.tmp / "origin.git"), "HEAD:refs/heads/main")
        self.git("remote", "add", "origin", str(self.tmp / "origin.git"))
        env = {k: v for k, v in self.env.items() if k != "COS_INVOKED_AS"}
        self.hosts(o="success")
        # It posts its judge's verdict only while GitHub reads the PR at the head it ran.
        posted = "status: posted success: check ok · 1 run · 1 claimed · no review"
        for head, said in ((OTHER, []), (self.sha, [posted])):
            self.on(head, BASE)
            r = subprocess.run([str(VERIFY), "a"], env=env, cwd=self.tmp, capture_output=True, text=True, timeout=120)
            self.assertEqual((r.returncode, r.stdout.splitlines()[1:]), (0, said), r.stderr)
        self.git("remote", "remove", "origin")
        lines = self.passes()
        self.assertEqual(lines[1], f"verify: echo checked passed at {self.sha[:7]} "
                                   f"({self.tmp / 'state/verify' / self.sha}.json)")
        self.assertEqual((lines[-1], len(self.posts())), ("unproven: not run on Linux", 1))

    def test_an_answer_at_an_earlier_head_stands_while_the_heads_change_on_the_base_keeps_its_patch_id(self):
        self.briefed(**ASKS)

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
        self.reviewed(model="gpt-6.2-astra", head=change, rules=[])
        keep = f"independent review: reviewer th-9 (gpt-6.2-astra) at {change[:7]}"
        # A base merge since the answer, one of an older base commit, keeps; the PR head, cos verify's merge too.
        for head, on in ((merged, base), (merged, nxt), (change, base)):
            at(head, on)
            self.assertEqual(self.passes()[1], keep, (head, on))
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

    def test_a_scratch_repo_it_cannot_make_judges_no_earlier_answer_while_one_at_the_head_stands(self):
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

        tree = self.git("rev-parse", f"{self.sha}^{{tree}}")
        answered, head = (self.git("commit-tree", "-p", self.sha, "-m", m, tree) for m in ("answered", "head"))
        self.on(head, self.sha)
        self.evidence(consults=CITES, sha=head)
        self.reviewed(model="gpt-6.2-astra", head=answered)
        code, out, err = cos()
        self.assertEqual((code, err), (0, ""), out)
        self.assertTrue(out.splitlines()[1].startswith(f"{UNASKED}; could not judge the answer at {answered[:7]}: [Errno 20] "), out)
        # In a brief that asks for a review, the answer alone is no verdict, naming why.
        self.briefed(**ASKS)
        code, out, err = cos()
        self.assertEqual((code, out), (1, ""), err)
        self.assertTrue(err.startswith(f"cos-evidence: a: independent review: could not judge the answer at "
                                       f"{answered[:7]}: [Errno 20] Not a directory: "), err)
        # A later answer at the head stands.
        with (self.teammates / "reviewer/requests.jsonl").open("a") as log:
            log.write(json.dumps({"time": "t", "from": "a", "outcome": "answered", "session": "th-9",
                                  "model": "gpt-6.2-astra", "head": head, "rules": []}) + "\n")
        code, out, err = cos()
        self.assertEqual((code, err), (0, ""), out)
        self.assertEqual(out.splitlines()[1], f"independent review: reviewer th-9 (gpt-6.2-astra) at {head[:7]}")


class Moved(unittest.TestCase):
    """verify.moved on a real repo: the head changes a.py, b.py and two paths of odd bytes; main then moves on."""
    ODD = (b"a\nb", b"c\xff", b'q"q')

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = Moving(self.tmp)
        self.sha = self.repo.head({"a.py": "mine", "b.py": "mine", **dict.fromkeys(self.ODD, "mine")})
        self.r = self.repo.verified(self.sha)

    def moved(self, tip, r=None, fetch=True, **pr):
        return verify.moved(r or self.r, {"sha": self.sha, "base": "main", "base_sha": tip, **pr}, fetch)

    def test_it_names_the_paths_both_sides_change_and_the_bases_newest_commit_to_one_of_them(self):
        self.repo.git(self.repo.origin, "tag", "v1", self.repo.base)
        self.repo.git(self.repo.clone, "config", "remote.origin.tagOpt", "--tags")
        refs = self.repo.git(self.repo.clone, "for-each-ref")
        one = self.repo.land({"a.py": "theirs", "c.py": "theirs"})
        m = self.moved(one)
        self.assertEqual({k: m[k] for k in m if k != "change"}, {
            "sha": self.sha, "base": self.repo.base, "branch": "main", "tip": one, "paths": ["a.py"], "why": ""})
        self.assertEqual(self.repo.git(self.repo.clone, "for-each-ref"), refs, "the fetch of the tip moved no ref")
        self.assertFalse((self.repo.clone / "FETCH_HEAD").exists())
        self.assertEqual(m["change"], one[:12])
        self.assertEqual(self.moved(self.repo.land({"c.py": "again"}))["change"], one[:12])
        # An older record's base, so the same newest change: cos verify finished on a tip main has left since.
        later = self.repo.verified(self.sha, base=self.repo.land({"b.py": "theirs"}))
        two = self.repo.land({"a.py": "again"})
        self.assertEqual([self.moved(two)["paths"], self.moved(two, later)["paths"]], [["a.py", "b.py"], ["a.py"]])
        self.assertEqual([self.moved(two)["change"], self.moved(two, later)["change"]], [two[:12]] * 2)
        both = self.moved(self.repo.land({"b.py": None}))
        self.assertEqual(both["paths"], ["a.py", "b.py"], "a path main deletes is one it changes")
        # A file main puts back is no path it changes since base, yet a newer change than the last, from either base.
        three = self.repo.land({"a.py": "1"})
        self.assertEqual([(m["paths"], m["change"]) for m in (self.moved(three), self.moved(three, later))],
                         [(["b.py"], three[:12]), (["a.py", "b.py"], three[:12])])

    def test_shared_paths_stand_when_the_newest_commit_to_one_cannot_be_asked(self):
        tip, real = self.repo.land({"a.py": "theirs"}), verify.git

        def git(*args, **kw):
            if "rev-list" in args:
                raise OSError(7, "Argument list too long")  # a PR of some 10,000 files
            return real(*args, **kw)
        with mock.patch.object(verify, "git", git):
            m = self.moved(tip)
        self.assertEqual((m["paths"], m["change"], m["why"]), (["a.py"], tip[:12], ""))

    def test_no_path_is_shared_by_a_tip_that_changes_other_files_or_one_older_than_the_base(self):
        self.assertEqual(self.moved(self.repo.land({"c.py": "theirs"}))["paths"], [])
        # GitHub's read of main came before cos verify's fetch of it: a.py changed between, under the record's base.
        old, new = (self.repo.land({"a.py": text}) for text in ("one", "two"))
        self.repo.git(self.repo.clone, "fetch", "-q", "origin", new)
        m = self.moved(old, self.repo.verified(self.sha, base=new))
        self.assertEqual((m["paths"], m["why"]), ([], ""))

    def test_paths_are_compared_as_bytes_and_shown_escaped_on_one_line(self):
        m = self.moved(self.repo.land({**dict.fromkeys(self.ODD, "theirs"), b"c\xfe": "theirs"}))
        self.assertEqual(m["paths"], ["a\\x0ab", "c\\xff", 'q"q'])  # c\\xfe is no path of the head's
        line = prstate.moved_line(m)
        self.assertTrue(line.isprintable(), line)
        self.assertTrue(line.endswith(f'changed 3 files this PR changes since cos verify ran on {self.repo.base[:7]}: a\\x0ab, '
                                      'c\\xff, q"q; run cos verify; if it fails, merge origin/main, fix, push'), line)
        self.assertTrue(prstate.moved_line(m, 1).endswith(": a\\x0ab and 2 more"))
        self.assertIn("base moved: main @", prstate.moved_line(dict(m, branch="ma\u061cin")))

    def test_no_rule_holds_for_the_records_own_base_another_branch_or_a_record_with_no_clone(self):
        tip = self.repo.land({"a.py": "theirs"})
        self.assertIsNone(self.moved(self.repo.base))
        self.assertIsNone(self.moved(tip, base="feat/below"))
        self.assertIsNone(self.moved(tip, {k: v for k, v in self.r.items() if k != "clone"}))
        self.assertIsNone(self.moved(tip, dict(self.r, verdict="fail")))
        self.assertIsNone(self.moved(tip, {"sha": self.sha}))

    def test_each_source_that_cannot_be_read_is_named_with_its_cause_and_no_path(self):
        tip, r = self.repo.land({"a.py": "theirs"}), self.r
        self.assertTrue(self.moved(tip, fetch=False)["why"].startswith("git cat-file -e failed: fatal: "))
        stub(self.tmp / "ssh", "echo 'ssh: Could not resolve hostname github.com' >&2; exit 255")
        stub(self.tmp / "slow", "exec sleep 20")
        self.repo.git(self.repo.clone, "config", "remote.origin.url", "git@github.com:o/r.git")
        self.addCleanup(verify.env.cache_clear)
        for command, limit, why in (
                ("ssh", 30, "git fetch -q failed: ssh: Could not resolve hostname github.com; fatal: Could not read from "
                            "remote repository."), ("slow", 1, "git fetch ran past 1 s")):
            verify.env.cache_clear()
            verify.fetched.cache_clear()
            with mock.patch.dict(os.environ, GIT_SSH=str(self.tmp / command)), mock.patch.object(verify, "FETCH_S", limit):
                self.assertEqual((self.moved(tip)["why"], self.moved(tip)["paths"]), (why, []))
                (self.tmp / command).rename(self.tmp / "gone")  # a second PR of the clone and tip asks for no second fetch
                self.assertEqual(self.moved(tip)["why"], why)
        self.repo.git(self.repo.clone, "fetch", "-q", str(self.repo.origin), tip)
        for what, why, to, record in (
                ("GitHub names no tip", "GitHub named no tip of main", "", r),
                ("the clone is gone", "git fetch -q failed: fatal: cannot change to ", tip, dict(r, clone=str(self.tmp / "x"))),
                ("the clone lacks the head", "git diff-tree -r failed: fatal: ", tip, dict(r, sha="e" * 40))):
            with self.subTest(what):
                m = self.moved(to, record)
                self.assertTrue(m["why"].startswith(why), m["why"])
                self.assertEqual(m["paths"], [])

    def test_a_prs_own_result_for_the_same_commits_stands_and_one_for_others_is_made_again(self):
        tip = self.repo.land({"a.py": "theirs"})
        had = dict(self.moved(tip), paths=[], why="git fetch ran past 30 s")
        # A failed one is tried again in the clone, its own cause kept while the clone still lacks the tip.
        self.assertEqual(self.moved(tip, moved=had)["paths"], ["a.py"])
        lacks = self.repo.land({"a.py": "again"})
        self.assertEqual(self.moved(lacks, fetch=False, moved=dict(had, tip=lacks))["why"], had["why"])
        gone = self.moved(tip, dict(self.r, merge_base="e" * 40), fetch=False, moved=had)
        self.assertTrue(gone["why"].startswith("git diff-tree -r failed: fatal: "), gone["why"])
        done = dict(had, why="")
        self.assertEqual(self.moved(tip, moved=done), done)
        self.assertEqual(self.moved(tip, moved=dict(had, tip="f" * 40))["paths"], ["a.py"])
        self.assertEqual(self.moved(tip, moved=dict(had, base="f" * 40))["paths"], ["a.py"])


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
