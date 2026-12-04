"""Covers the canary (cos/canary.py), the installed `cos check` run on the cos repo's main once per installed version
and main SHA, against a temp state root and a temp COS_SRC whose origin is a temp bare repo."""

import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import shlex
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


# The last line of the 0.16.0 canary's `make test` at 1351dbf, under a load of 84 to 100 on 12 cores: 25 units.
TODAY = ("FAILED: test_durable_pr.StopGateTests test_durable_pr.BackoffTests test_durable_pr.PRWakeTests "
         "test_durable_pr.DeliverTests test_durable_two_machines.TwoMachineTests test_durable_pr.AckTests "
         "test_durable_two_machines.AutoCloseTests test_durable_cutover.CutoverTests test_durable_pr.SettleTests "
         "test_durable_pr.BackoffFailoverTests test_durable_harness.HarnessPortTests test_durable_pr.PRAckTests "
         "test_durable_pr.StopRecordTests test_durable_cutover.DrainTests test_durable_pr.BranchPushTests "
         "test_durable_decide.DecideTests test_durable_poller.PollerTests claim.sh test_serve.ServeTests "
         "test_harness_contract.Contract test_directory.DirectoryTests test_board.Board test_queue.Keystroke "
         "test_side.Pane test_queue.Queue")
# make test, as a unit rerun alone runs it: each unit prints its name and scripts/test.py's summary of one unit, and
# claim.sh fails while the file fails exists.
RERUN = ('test:\n\t@echo "rerun $(UNITS)"; if [ "$(UNITS)" = claim.sh ] && [ -e "{}" ]; then echo "AssertionError: '
         'boom"; echo "1 units, 1 failed"; exit 1; fi; echo "1 units, 0 failed"\n')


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
        # The cos ledger, which `cos flag cos` names, its chief working in COS_SRC.
        self.cos_ledger = self.state / "cos-cos"
        self.cos_ledger.mkdir()
        (self.cos_ledger / "events.jsonl").write_text("")
        (self.cos_ledger / "chief.json").write_text(json.dumps({"cwd": str(self.src), "procs": []}))
        self.checks, self.exit, self.output = [], 0, ""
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
        writes the log the real one would, holding self.output, and exits self.exit."""
        task = json.loads(subprocess.run([sys.executable, "-m", "cos.cli", "ledger", "show", "--json", "canary"],
                                         env=env, capture_output=True, text=True, check=True).stdout)
        sha = git("rev-parse", "HEAD", cwd=self.repo)
        self.checks.append((sha, task["fields"]["check"], task["fields"]["worktree"], env["LEDGER_AS"]))
        log = self.repo / ".cos/check" / f"{sha}.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(f"# sha: {sha}\n{self.output}# exit: {self.exit}\n")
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

    def items(self):
        """The cos chief's inbox."""
        got = subprocess.run([sys.executable, "-m", "cos.cli", "ledger", "inbox", "--all", "--json"],
                             env=dict(os.environ, LEDGER_DIR=str(self.cos_ledger)), capture_output=True, text=True,
                             check=True)
        return json.loads(got.stdout)

    def alert(self):
        """One `cos doctor --alert` of the canary's problem: its exit and what it printed."""
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = cli._alert({}, cli._canary_problems())
        return code, out.getvalue()

    def test_a_failing_check_is_recorded_and_doctor_alert_files_it_once_for_the_cos_chief(self):
        sha, self.exit = self.commit(), 1
        log = self.logs / f"{__version__}-{sha[:7]}.log"
        self.assertEqual(self.run_pass(), f"canary: cos check {__version__} on main @ {sha[:7]}: exit 1; log {log}\n")
        self.assertEqual(self.checks, [(sha, "make test", str(self.repo), "canary")])
        record = canary.result()
        self.assertEqual({k: v for k, v in record.items() if k not in ("at", "load")},
                         {"version": __version__, "sha": sha, "exit": 1, "log": str(log), "triage": []})
        self.assertIsInstance(record["load"], float, "the load when the check started")
        self.assertIn(f"exit 1 at {sha[:7]}", log.read_text())
        self.assertIn("# exit: 1\n", log.read_text(), "the check's own log follows what cos check printed")
        problem = f"the installed cos check ({__version__}) fails on main @ {sha[:7]}; log {log}"
        self.assertEqual(cli._canary_problems(), {f"canary:{sha[:7]}:unknown": ("cos", problem, str(log))})
        for _ in range(2):
            self.assertEqual(self.alert(), (1, f"PROBLEM {problem}\n"))
        [item] = self.items()
        self.assertEqual((item["status"], item["to"], item["from"], item["key"]),
                         ("open", "driver", "flag", f"canary:{sha[:7]}:unknown"))
        self.assertTrue(item["text"].startswith("FLAG from -/cos-doctor "), item["text"])
        self.assertIn(f": {problem}\nevidence: {shlex.quote(str(log))}", item["text"])
        self.assertEqual(self.pops(), [], "the chief owns it: no pop-up for the human")

    def test_a_failed_check_whose_units_all_pass_alone_is_load_or_a_flake(self):
        """Today's canary: 25 units failed under load and each passes rerun alone."""
        sha = self.commit(RERUN.format(self.dir / "fails"))
        self.exit, self.output = 2, f"FAIL test_queue.Queue\n{TODAY}\nmake: *** [test] Error 1\n"
        self.run_pass()
        record, units = canary.result(), TODAY.split()[1:]
        self.assertEqual([e["unit"] for e in record["triage"]], units, "each failed unit, in order, one at a time")
        for e in record["triage"]:
            self.assertEqual((e["exit"], e["exits"], e["log"]),
                             (0, [0], str(self.logs / f"{__version__}-{sha[:7]}.{e['unit']}.log")),
                             "no rerun after a pass")
            self.assertIn(f"rerun {e['unit']}\n", Path(e["log"]).read_text(), "make test with UNITS=<unit>")
            self.assertIsInstance(e["load"], float)
        [(key, (target, text, _))] = cli._canary_problems().items()
        self.assertEqual((key, target), (f"canary:{sha[:7]}:load", "cos"))
        self.assertTrue(text.startswith(f"the installed cos check ({__version__}) fails on main @ {sha[:7]}, but "
                                        "load or a flake, not a defect: each of its 25 failed units passes run alone; "
                                        f"load {record['load']} on {os.cpu_count()} cores when the check started, "
                                        f"{', '.join(str(e['load']) for e in record['triage'])} before each rerun; "),
                        text)
        for want in ("nothing to fix in cos", f"rm {self.state}/.canary/result.json"):
            self.assertIn(want, text)

    def test_an_interrupted_check_whose_failed_units_pass_alone_may_still_be_a_defect(self):
        """The 0.16.0 canary at b6f9bf5: interrupted after 33 of its units, so the rest never ran."""
        sha = self.commit(RERUN.format(self.dir / "fails"))
        self.exit, self.output = 2, ("33 units (interrupted), 11 failed, 0 tests skipped, 681.1s wall; slowest:\n"
                                     "FAILED: test_durable_pr.StopGateTests claim.sh\nmake: *** [test] Error 130\n")
        self.run_pass()
        [text] = [t for _, t, _ in cli._canary_problems().values()]
        self.assertEqual(text, f"the installed cos check ({__version__}) fails on main @ {sha[:7]}; 2 of its 2 failed "
                               "units pass run alone (test_durable_pr.StopGateTests, claim.sh), and the check was interrupted before it ran "
                               f"every unit, so it may still be a defect; load {canary.result()['load']} on "
                               f"{os.cpu_count()} cores when the check started; `rm {self.state}/.canary/result.json` "
                               f"reruns the pass; log {canary.result()['log']}, and a unit that fails again run alone "
                               "is the defect")

    def test_a_unit_that_fails_alone_is_a_defect_shown_with_its_output(self):
        (self.dir / "fails").touch()
        sha = self.commit(RERUN.format(self.dir / "fails"))
        self.exit, self.output = 2, "FAILED: test_durable_pr.AckTests claim.sh\n"
        self.run_pass()
        triage = canary.result()["triage"]
        self.assertEqual([(e["unit"], e["exit"], e["exits"]) for e in triage],
                         [("test_durable_pr.AckTests", 0, [0]), ("claim.sh", 2, [2, 2, 2])])
        self.assertEqual(Path(triage[1]["log"]).read_text().count("rerun claim.sh\n"), 3, "each rerun's output kept")
        [(key, (_, text, _))] = cli._canary_problems().items()
        first, *rest = text.splitlines()
        self.assertEqual(first, f"the installed cos check ({__version__}) fails on main @ {sha[:7]}: a defect: "
                                f"claim.sh fails run alone 3 of 3 times; reproduce it with `make test UNITS=claim.sh` "
                                f"in a cos checkout at {sha[:7]} and fix it on main; its rerun's log "
                                f"{triage[1]['log']}, the pass's {canary.result()['log']}; its rerun ends:")
        self.assertIn("  AssertionError: boom", rest)
        self.assertEqual(self.alert()[0], 1)
        self.assertEqual([i["key"] for i in self.items()], [key])

    def test_a_unit_that_fails_alone_then_passes_is_a_flake_not_a_defect(self):
        """test_teammate.OverReasonTest's case: its first two reruns alone fail and its third passes."""
        count = self.dir / "reruns"
        sha = self.commit(f'test:\n\t@echo "rerun $(UNITS)"; echo x >>"{count}"; if [ $$(wc -l <"{count}") -lt 3 ]; '
                          'then echo "1 units, 1 failed"; exit 1; fi; echo "1 units, 0 failed"\n')
        self.exit, self.output = 2, "FAILED: test_teammate.OverReasonTest\n"
        self.run_pass()
        [(key, (_, text, _))] = cli._canary_problems().items()
        self.assertEqual(key, f"canary:{sha[:7]}:load")
        self.assertIn("load or a flake, not a defect", text)
        [entry] = canary.result()["triage"]
        self.assertEqual((entry["exits"], entry["exit"]), ([2, 2, 0], 0))
        self.assertEqual(Path(entry["log"]).read_text().count("rerun test_teammate.OverReasonTest\n"), 3)

    def test_a_rerun_interrupted_or_ended_before_its_unit_did_is_no_verdict(self):
        """claim.sh's rerun interrupted (scripts/test.py's summary says so) and test_board.Board's killed before any
        summary: neither fails alone, so the pass may still be a defect."""
        sha = self.commit('test:\n\t@case "$(UNITS)" in claim.sh) echo "0 units (interrupted), 0 failed"; exit 130;; '
                          'test_board.Board) echo Killed; exit 137;; esac; echo "1 units, 0 failed"\n')
        self.exit, self.output = 2, "FAILED: claim.sh test_board.Board test_queue.Queue\n"
        self.run_pass()
        triage = canary.result()["triage"]
        self.assertEqual([(e["unit"], e["exit"]) for e in triage],
                         [("claim.sh", None), ("test_board.Board", None), ("test_queue.Queue", 0)])
        self.assertIn("0 units (interrupted)", Path(triage[0]["log"]).read_text(), "its output kept")
        [(key, (_, text, _))] = cli._canary_problems().items()
        self.assertEqual(key, f"canary:{sha[:7]}:unknown")
        self.assertEqual(text, f"the installed cos check ({__version__}) fails on main @ {sha[:7]}; 1 of its 3 failed "
                               "units passes run alone (test_queue.Queue), and claim.sh, test_board.Board were not "
                               "run alone to the end 3 times, so it may still be a defect; load "
                               f"{canary.result()['load']} on {os.cpu_count()} cores when the check started; `rm "
                               f"{self.state}/.canary/result.json` reruns the pass; log {canary.result()['log']}, and "
                               "a unit that fails again run alone is the defect")

    def test_a_new_verdict_at_the_same_sha_is_filed_again(self):
        """Load or a flake, then the pass rerun (`rm result.json`) at the same SHA finds a defect: a second item."""
        sha = self.commit(RERUN.format(self.dir / "fails"))
        self.exit, self.output = 2, "FAILED: claim.sh\n"
        self.run_pass()
        self.assertEqual(self.alert()[0], 1)
        (self.dir / "fails").touch()
        (self.state / ".canary/result.json").unlink()
        self.run_pass()
        self.assertEqual(self.alert()[0], 1)
        self.assertEqual([i["key"] for i in self.items()], [f"canary:{sha[:7]}:load", f"canary:{sha[:7]}:defect"])

    def test_a_unit_past_the_passs_deadline_or_not_a_unit_name_is_not_rerun(self):
        sha = self.commit(RERUN.format(self.dir / "fails"))
        self.run_pass()
        log, left = self.logs / "x.log", {"load": None, "exit": None, "exits": [], "log": None}
        self.assertEqual(canary.triage("FAILED: test_board.Board claim.sh\n", self.repo, dict(os.environ),
                                       time.monotonic(), log),
                         [dict(left, unit="test_board.Board"), dict(left, unit="claim.sh")], "no time left")
        # Each name reaches make: one that is not a unit's never does.
        got = canary.triage("FAILED: -j9 $(touch${IFS}x) a;b claim.sh\n", self.repo, dict(os.environ),
                            time.monotonic() + 60, log)
        self.assertEqual([(e["unit"], e["exit"]) for e in got],
                         [("-j9", None), ("$(touch${IFS}x)", None), ("a;b", None), ("claim.sh", 0)])
        self.assertFalse((self.repo / "x").exists())
        # test_queue.Queue failed the 2 reruns the pass's limit left time for.
        twice = {"unit": "test_queue.Queue", "load": 1.5, "exit": None, "exits": [1, 1], "log": str(log)}
        record = dict(canary.result(), exit=2, triage=[dict(left, unit="test_board.Board"), twice,
                                                       {"unit": "claim.sh", "load": 1.5, "exit": 0, "log": str(log)}])
        (self.state / ".canary/result.json").write_text(json.dumps(record))
        [text] = [t for _, t, _ in cli._canary_problems().values()]
        self.assertEqual(text, f"the installed cos check ({__version__}) fails on main @ {sha[:7]}; 1 of its 3 failed "
                               "units passes run alone (claim.sh), and test_board.Board, test_queue.Queue were not run "
                               f"alone to the end 3 times, so it may still be a defect; load {record['load']} on "
                               f"{os.cpu_count()} cores when the check started; `rm {self.state}/.canary/result.json` "
                               f"reruns the pass; log {record['log']}, and a unit that fails again run alone is the "
                               "defect")

    def test_a_unit_that_failed_fewer_than_three_reruns_alone_is_no_defect(self):
        """An entry from before reruns came in threes (its one failed exit, no exits), as a reinstall of the same tag
        reads it, and one whose exits hold a single failed rerun: each may still be a defect, never is one."""
        sha = self.commit()
        self.run_pass()
        log = self.logs / "x.log"
        for entry in ({"unit": "claim.sh", "load": 1.5, "exit": 1, "log": str(log)},
                      {"unit": "claim.sh", "load": 1.5, "exit": 1, "exits": [1], "log": str(log)}):
            with self.subTest(entry):
                record = dict(canary.result(), exit=2, triage=[entry])
                (self.state / ".canary/result.json").write_text(json.dumps(record))
                [(key, (_, text, _))] = cli._canary_problems().items()
                self.assertEqual(key, f"canary:{sha[:7]}:unknown")
                self.assertIn("claim.sh was not run alone to the end 3 times, so it may still be a defect", text)
                self.assertIn(f"`rm {self.state}/.canary/result.json` reruns the pass", text)

    def test_a_pass_is_no_problem_and_runs_again_only_for_a_new_main_or_version(self):
        first = self.commit()
        self.run_pass()
        self.assertEqual(cli._canary_problems(), {})
        self.assertEqual(cli._canary(), (None, f"canary: the installed cos check ({__version__}) passes on main @ "
                                               f"{first[:7]}", str(self.logs / f"{__version__}-{first[:7]}.log")))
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
        self.assertEqual(cli._canary_problems(), {"canary:unfetched": (
            "cos", f"the canary has not fetched main from {self.src} since {since}: {line}", None)})
        git("remote", "set-url", "origin", str(self.dir / "origin.git"), cwd=self.src)
        self.exit = 1
        self.run_pass()
        self.assertFalse(unfetched.exists(), "a fetch clears it")
        failing = cli._canary_problems()
        [(key, (_, text, _))] = failing.items()
        self.assertTrue(key.startswith("canary:") and text.startswith("the installed cos check"), failing)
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
