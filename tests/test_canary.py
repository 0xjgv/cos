"""Covers the canary (cos/canary.py), the installed `cos check` run on the cos repo's main once per installed version
and main SHA, against a temp state root and a temp COS_SRC whose origin is a temp bare repo."""

import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cos import __version__, canary, cli  # noqa: E402


def git(*args, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


class CanaryTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="cos canary "))
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.dir)])
        self.state, self.src = self.dir / "state", self.dir / "src"
        self.repo, self.logs = self.state / ".canary/repo", self.state / ".canary/logs"
        self.state.mkdir()
        git("init", "-q", "--bare", "-b", "main", str(self.dir / "origin.git"), cwd=self.dir)
        git("clone", "-q", str(self.dir / "origin.git"), str(self.src), cwd=self.dir)
        (self.dir / "bin").mkdir()
        # cos check reads its task with `ledger` from PATH: this checkout's.
        ledger = self.dir / "bin/ledger"
        ledger.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m cos.cli ledger "$@"\n')
        ledger.chmod(0o755)
        self.reason = self.dir / "reason-network"
        self.reason.write_text(f'#!/bin/sh\necho "$*" >>"{self.dir}/reason.log"\n'
                               'case $1 in who) echo \'{"person": "the-human"}\';; esac\n')
        self.reason.chmod(0o755)
        env = {"COS_STATE": str(self.state), "COS_SRC": str(self.src), "PYTHONPATH": str(ROOT),
               "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "REASON_NETWORK": str(self.reason)}
        self.checks, self.exit = [], 0
        self.fake = mock.patch.object(canary, "check", side_effect=self.check)
        for patch in (mock.patch.dict(os.environ, env), self.fake):
            patch.start()
        self.addCleanup(mock.patch.stopall)
        # A chief's LEDGER_DIR names the real state root to machine.json's readers.
        for key in ("LEDGER_DIR", "LEDGER_AS"):
            os.environ.pop(key, None)

    def commit(self, makefile="test:\n\t@echo canary-ran\n"):
        """A commit on origin's main, its Makefile holding makefile; its SHA."""
        (self.src / "Makefile").write_text(makefile)
        git("add", "Makefile", cwd=self.src)
        git("commit", "-q", "--allow-empty", "-m", "x", cwd=self.src)
        git("push", "-q", "origin", "HEAD:main", cwd=self.src)
        return git("rev-parse", "HEAD", cwd=self.src)

    def check(self, env, end):
        """The installed `cos check canary`, faked: it notes the checkout's HEAD and the task the ledger holds, then
        writes the log the real one would and exits self.exit."""
        task = json.loads(subprocess.run([sys.executable, "-m", "cos.cli", "ledger", "show", "--json", "canary"],
                                         env=env, capture_output=True, text=True, check=True).stdout)
        sha = git("rev-parse", "HEAD", cwd=self.repo)
        self.checks.append((sha, task["fields"]["check"], task["fields"]["worktree"], env["LEDGER_AS"]))
        log = self.repo / ".cos/check" / f"{sha}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"# sha: {sha}\n# exit: {self.exit}\n")
        return self.exit, f"exit {self.exit} at {sha[:7]} in 0s: {log}\n"

    def run_pass(self):
        """One pass; what it printed."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            canary.run()
        return err.getvalue()

    def pops(self):
        log = self.dir / "reason.log"
        return [line for line in log.read_text().splitlines() if line.startswith("send ")] if log.exists() else []

    def test_a_failing_check_is_recorded_and_doctor_alert_pops_it_up_once(self):
        sha, self.exit = self.commit(), 1
        log = self.logs / f"{__version__}-{sha[:7]}.log"
        self.assertEqual(self.run_pass(), f"canary: cos check {__version__} on main @ {sha[:7]}: exit 1; log {log}\n")
        self.assertEqual(self.checks, [(sha, "make test", str(self.repo), "canary")])
        record = canary.result()
        self.assertEqual({k: v for k, v in record.items() if k != "at"},
                         {"version": __version__, "sha": sha, "exit": 1, "log": str(log)})
        self.assertIn(f"exit 1 at {sha[:7]}", log.read_text())
        self.assertIn("# exit: 1\n", log.read_text(), "the check's own log follows what cos check printed")
        problem = f"the installed cos check ({__version__}) fails on main @ {sha[:7]}; log {log}"
        self.assertEqual(cli._canary_problems(), {"canary": problem})
        for _ in range(2):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(cli._alert(cli._canary_problems()), 1)
            self.assertEqual(out.getvalue(), f"PROBLEM {problem}\n")
        self.assertEqual(self.pops(), [f"send --notify the-human cos doctor: {problem}"])

    def test_a_pass_is_no_problem_and_runs_again_only_for_a_new_main_or_version(self):
        first = self.commit()
        self.run_pass()
        self.assertEqual(cli._canary_problems(), {})
        self.assertEqual(cli._canary(), (f"canary: the installed cos check ({__version__}) passes on main @ "
                                         f"{first[:7]}", False))
        self.assertEqual(self.run_pass(), "", "the same main and version run nothing")
        second = self.commit("test:\n\t@true\n")
        self.run_pass()
        with mock.patch.object(canary, "__version__", "9.9.9"):
            self.run_pass()
            self.assertEqual(canary.result()["version"], "9.9.9")
        self.assertEqual([sha for sha, *_ in self.checks], [first, second, second])
        self.assertEqual(cli._canary(), None, "a record from another version says nothing")

    def test_a_held_lock_skips_the_pass(self):
        self.commit()
        lock = self.state / ".canary/lock"
        lock.parent.mkdir()
        with lock.open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual(self.run_pass(), f"canary: another pass holds {lock}\n")
        self.assertEqual((self.checks, canary.result()), ([], None))

    def test_a_failed_fetch_records_nothing_and_a_failed_setup_is_recorded_with_its_output(self):
        sha = self.commit()
        self.run_pass()
        was = canary.result()
        git("remote", "set-url", "origin", str(self.dir / "gone.git"), cwd=self.src)
        self.assertTrue(self.run_pass().startswith(f"canary: no main from {self.src}: "))
        self.assertEqual((len(self.checks), canary.result()), (1, was))
        git("remote", "set-url", "origin", str(self.dir / "origin.git"), cwd=self.src)
        new = self.commit()
        shutil.rmtree(self.state / ".canary/ledger")
        (self.state / ".canary/ledger").write_text("not a directory")
        self.assertIn(f"on main @ {new[:7]}: exit 1;", self.run_pass())
        record = canary.result()
        self.assertEqual((len(self.checks), record["sha"], record["exit"]), (1, new, 1))
        self.assertIn("ledger new canary", Path(record["log"]).read_text())
        self.assertNotEqual(sha, new)

    def test_a_check_an_earlier_pass_left_running_skips_the_pass_until_its_deadline_kills_it(self):
        """A `cos serve` killed mid-pass leaves its `cos check` running in its own session: the next pass, with the lock
        free, leaves the clone and the ledger under it alone while that process group lives, until the killed pass's
        deadline, when it kills the group and runs."""
        started = self.state / ".canary/started"
        self.commit(f"test:\n\t@touch '{started}'; sleep 300\n")
        killed = subprocess.Popen([sys.executable, "-c", "from cos import canary; canary.run()"],
                                  stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: killed.poll() is None and (killed.kill(), killed.wait()))
        deadline = time.monotonic() + 60
        while not started.exists():
            self.assertLess(time.monotonic(), deadline, "the killed pass's check never started")
            time.sleep(0.1)
        killed.kill()
        killed.wait()
        running = self.state / ".canary/running"
        pgid = int(running.read_text().split()[0])
        self.addCleanup(subprocess.run, ["kill", "-KILL", f"-{pgid}"], capture_output=True)
        self.assertEqual(self.run_pass(), f"canary: process group {pgid}, an earlier pass's command, still runs; "
                                          "skipping this pass\n")
        self.assertEqual((self.checks, canary.result()), ([], None))
        running.write_text(f"{pgid} {int(time.time()) - 1}\n")
        self.run_pass()
        self.assertEqual(len(self.checks), 1, "past the killed pass's deadline, the next pass runs")
        self.assertFalse(running.exists())
        deadline = time.monotonic() + 10
        while True:
            try:
                os.killpg(pgid, 0)
            except ProcessLookupError:
                break
            self.assertLess(time.monotonic(), deadline, "the orphan check was not killed")
            time.sleep(0.1)

    def test_a_command_records_its_process_group_while_it_runs(self):
        root = canary.home()
        root.mkdir(parents=True)
        code, out = canary.command(["sh", "-c", 'echo $$; until [ -s running ]; do sleep 0.05; done; cat running'], root, time.monotonic() + 30)
        pid, recorded, until = out.split()
        self.assertEqual((code, recorded), (0, pid))
        self.assertAlmostEqual(int(until), time.time() + 30, delta=5, msg="the pass's deadline, on the wall clock")
        self.assertFalse((root / "running").exists(), "it goes when the command ends")
        (root / "running").write_text(f"{pid} {int(time.time()) + 30}\n")
        self.assertIsNone(canary.orphan(), "a group that ended is no orphan")
        self.assertFalse((root / "running").exists())
        # init's group (1) is never the canary's: another user's group is no orphan, and 0 or 1 is never signalled.
        for pgid in (1, 0):
            (root / "running").write_text(f"{pgid} {int(time.time()) + 30}\n")
            self.assertIsNone(canary.orphan(), pgid)
            self.assertFalse((root / "running").exists(), pgid)

    def test_a_canary_that_has_not_fetched_main_for_an_hour_is_a_problem_until_a_fetch(self):
        self.commit()
        unfetched = self.state / ".canary/unfetched"
        git("remote", "set-url", "origin", str(self.dir / "gone.git"), cwd=self.src)
        out = self.run_pass()
        line = unfetched.read_text().strip()
        self.assertEqual(out, f"canary: no main from {self.src}: {line}\n")
        self.assertTrue(line.startswith("git fetch -q origin main: exit "), line)
        self.assertEqual(cli._canary_problems(), {}, "an hour's grace")
        first = int(time.time()) - 3601
        os.utime(unfetched, (first, first))
        self.run_pass()
        self.assertEqual(unfetched.stat().st_mtime, first, "the first failure's time stays")
        since = time.strftime("%Y-%m-%d %H:%M", time.localtime(first))
        self.assertEqual(cli._canary_problems(),
                         {"canary": f"the canary has not fetched main from {self.src} since {since}: {line}"})
        git("remote", "set-url", "origin", str(self.dir / "origin.git"), cwd=self.src)
        self.exit = 1
        self.run_pass()
        self.assertFalse(unfetched.exists(), "a fetch clears it")
        failing = cli._canary_problems()
        self.assertTrue(failing["canary"].startswith("the installed cos check"), failing)
        git("remote", "set-url", "origin", str(self.dir / "gone.git"), cwd=self.src)
        self.run_pass()
        os.utime(unfetched, (first, first))
        self.assertEqual(cli._canary_problems(), failing, "a failing check wins")

    def test_the_installed_cos_check_runs_make_test_on_mains_sha(self):
        """No fake: the canary's ledger task and checkout are what `cos check` needs, and its log is the check's."""
        self.fake.stop()
        failing = self.commit("test:\n\t@echo canary-ran; exit 1\n")
        self.run_pass()
        record = canary.result()
        self.assertEqual((record["sha"], record["exit"]), (failing, 2), "make exits 2 when its recipe fails")
        text = Path(record["log"]).read_text()
        for want in (f"exit 2 at {failing[:7]}", f"# sha: {failing}", "# command: make test", "canary-ran"):
            self.assertIn(want, text)
        passing = self.commit("test:\n\t@echo canary-ran\n")
        self.run_pass()
        self.assertEqual((canary.result()["sha"], canary.result()["exit"]), (passing, 0))


if __name__ == "__main__":
    unittest.main()
